"""VALIDATE: the gate between a model's prose and the user.

V1 evidence exists and resolves
V2 evidence belongs to this investigation
V3 inferences rest on kept facts
V4 every number is grounded in the fact sheet
V5 no absence claim about a chain we could not query
V6 no accusatory identity or intent language
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any

from app.agent.context import RunContext

ADDRESS_RE = re.compile(
    r"(0x[a-fA-F0-9]{40,64}|\bT[1-9A-HJ-NP-Za-km-z]{33}\b|\bbc1[a-z0-9]{25,62}\b"
    r"|\b[a-fA-F0-9]{64}\b|\bev_\d{4}\b|\bR[1-8]\b)")
NUM_RE = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w])")

BLOCKLIST = re.compile(
    r"\b(thief|thieves|hacker|hackers|hacked|stole|stolen|steal|stealing|launderer|launderers"
    r"|launder|laundering|scammer|scammers|fraudster|fraudsters|criminal|criminals|guilty"
    r"|lazarus|north\s+korean)\b",
    re.IGNORECASE)

ABSENCE = re.compile(
    r"\b(no activity|no transactions|no transfers|nothing|clean|no funds|never used)\b",
    re.IGNORECASE)

# Decorative symbols are not part of a lab report.
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u2705\u274C\u26A0]")


def strip_emoji(text: str) -> str:
    return EMOJI.sub("", text or "").strip()

CHAIN_WORDS = {
    "ethereum": "ethereum", "eth": "ethereum", "base": "base", "bsc": "bsc",
    "bnb": "bsc", "arbitrum": "arbitrum", "optimism": "optimism", "polygon": "polygon",
    "avalanche": "avalanche", "bitcoin": "bitcoin", "btc": "bitcoin",
    "solana": "solana", "xrp": "xrp", "doge": "doge", "litecoin": "litecoin",
}


def _collect_numbers(value: Any, out: set[Decimal]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, Decimal):
        out.add(value)
    elif isinstance(value, (int, float)):
        out.add(Decimal(str(value)))
    elif isinstance(value, str):
        for match in re.finditer(r"\d+(?:\.\d+)?", value):
            try:
                out.add(Decimal(match.group()))
            except InvalidOperation:
                continue
    elif isinstance(value, dict):
        for item in value.values():
            _collect_numbers(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_numbers(item, out)


def allowed_numbers(ctx: RunContext) -> set[Decimal]:
    values: set[Decimal] = set()
    _collect_numbers(ctx.facts, values)
    from app.agent.facts import render_digest  # local import avoids a cycle at module load
    _collect_numbers(render_digest(ctx.facts), values)
    # Transfer amounts that did not make it into the fact sheet are still
    # chain-derived: they appear verbatim in the evidence summaries. Strip
    # addresses and hashes first so digit runs inside them cannot be reused.
    for ev in ctx.evidence.values():
        _collect_numbers(ADDRESS_RE.sub(" ", ev.summary), values)
    return values


def numbers_from(value: Any) -> set[Decimal]:
    out: set[Decimal] = set()
    _collect_numbers(value, out)
    return out


def numbers_from_text(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    _collect_numbers(ADDRESS_RE.sub(" ", text or ""), out)
    return out


def _number_grounded(token: str, allowed: set[Decimal]) -> bool:
    try:
        value = Decimal(token.replace(",", ""))
    except InvalidOperation:
        return False
    for candidate in allowed:
        if candidate == value:
            return True
        # Amounts are exact Decimals parsed from strings, so no float slop is
        # needed. Only a one-cent rounding tolerance is allowed.
        if abs(candidate - value) <= Decimal("0.01"):
            return True
    return False


def _numbers_in(text: str) -> list[str]:
    cleaned = ADDRESS_RE.sub(" ", text)
    return [m.group(1) for m in NUM_RE.finditer(cleaned)]


def check_claim(claim: dict[str, Any], ctx: RunContext, allowed: set[Decimal]) -> str | None:
    text = claim["text"]
    if BLOCKLIST.search(text):
        return "accusatory_language"
    valid_ids = set(ctx.evidence.keys())
    eids = [e for e in claim.get("evidence_ids") or [] if e in valid_ids]
    claim["evidence_ids"] = eids

    if claim["claim_type"] == "fact" and not eids:
        return "no_evidence"
    if claim["claim_type"] == "inference" and not eids:
        return "unsupported_inference"

    unavailable = {u.get("chain") for u in (ctx.coverage.get("chains_unavailable") or [])}
    if unavailable and ABSENCE.search(text):
        lowered = text.lower()
        for word, chain in CHAIN_WORDS.items():
            if chain in unavailable and word in lowered:
                return "unsupported_absence"

    for token in _numbers_in(text):
        if not _number_grounded(token, allowed):
            return f"numeric_grounding:{token}"
    return None


def check_text(ctx: RunContext, text: str, allowed: set[Decimal] | None = None) -> str | None:
    """Grounding check for free prose (the summary)."""
    if BLOCKLIST.search(text):
        return "accusatory_language"
    unavailable = {u.get("chain") for u in (ctx.coverage.get("chains_unavailable") or [])}
    if unavailable and ABSENCE.search(text):
        lowered = text.lower()
        for word, chain in CHAIN_WORDS.items():
            if chain in unavailable and word in lowered:
                return "unsupported_absence"
    allowed = allowed if allowed is not None else allowed_numbers(ctx)
    for token in _numbers_in(text):
        if not _number_grounded(token, allowed):
            return f"numeric_grounding:{token}"
    return None


def run(ctx: RunContext, claims: list[dict[str, Any]]) -> dict[str, Any]:
    allowed = allowed_numbers(ctx)
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for claim in claims:
        reason = check_claim(claim, ctx, allowed)
        if reason is None:
            kept.append(claim)
        else:
            dropped.append({"claim_id": claim.get("claim_id"), "reason": reason,
                            "text": claim.get("text", "")[:240]})

    for i, claim in enumerate(kept, start=1):
        claim["claim_id"] = f"c{i}"

    reasons = Counter(d["reason"].split(":")[0] for d in dropped)
    return {
        "claims_total": len(claims),
        "claims_kept": len(kept),
        "claims_dropped": len(dropped),
        "drop_reasons": dict(reasons),
        "dropped": dropped,
        "kept": kept,
        "allowed_numbers": len(allowed),
    }


def violations_for_repair(report: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for row in report.get("dropped", [])[:6]:
        reason = row["reason"]
        if reason == "no_evidence":
            out.append("a factual claim cited no valid evidence id; cite ev_#### ids from the list")
        elif reason == "unsupported_inference":
            out.append("an inference cited no evidence; either cite evidence or drop the claim")
        elif reason.startswith("numeric_grounding:"):
            out.append(f"the number {reason.split(':', 1)[1]} does not appear in the fact sheet")
        elif reason == "accusatory_language":
            out.append("accusatory wording was removed; describe behaviour, not identity")
        elif reason == "unsupported_absence":
            out.append("a claim asserted absence on a chain that was not queried")
        else:
            out.append(reason)
    return out
