"""SYNTHESIZE: turn the fact sheet into cited claims.

If inference is unavailable or returns junk, an extractive report is assembled
deterministically from the fact sheet. It is uglier, but every sentence is
still cited and true.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.agent import llm
from app.agent.context import RunContext
from app.agent.evidence import Evidence
from app.agent.facts import render_digest
from app.agent.observe import fmt_amount
from app.agent.prompts import REPAIR_INSTRUCTION, SYNTHESIS_INSTRUCTION
from app.agent.validate import strip_emoji

CLAIM_TYPES = {"fact", "inference", "assessment"}
CONFIDENCES = {"confirmed", "probable", "unverified", "unable_to_assess"}


def _evidence_digest(ctx: RunContext, limit: int = 45) -> str:
    priority: list[str] = []
    facts = ctx.facts or {}
    lo = facts.get("largest_outflow") or {}
    if lo.get("evidence_id"):
        priority.append(lo["evidence_id"])
    for inflow in facts.get("top_inflows") or []:
        if inflow.get("evidence_id"):
            priority.append(inflow["evidence_id"])

    ordered: list[Evidence] = []
    seen: set[str] = set()
    for eid in priority:
        ev = ctx.evidence.get(eid)
        if ev is not None and eid not in seen:
            ordered.append(ev)
            seen.add(eid)

    non_transfer = [e for e in ctx.evidence.values()
                    if e.kind != "transfer" and e.evidence_id not in seen]
    transfers = [e for e in ctx.evidence.values()
                 if e.kind == "transfer" and e.evidence_id not in seen]
    transfers.sort(key=lambda e: e.summary, reverse=True)
    selected = ordered + non_transfer[:12] + transfers[:max(limit - len(ordered) - 12, 10)]
    return "\n".join(f"{e.evidence_id} | {e.kind} | {e.summary}" for e in selected[:limit])


def _normalise(raw: Any, ctx: RunContext) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return claims
    for i, item in enumerate(raw[:14]):
        if not isinstance(item, dict):
            continue
        text = strip_emoji(str(item.get("text") or ""))
        if not text:
            continue
        ctype = str(item.get("claim_type") or "fact").lower()
        if ctype not in CLAIM_TYPES:
            ctype = "fact"
        conf = str(item.get("confidence") or "probable").lower()
        if conf not in CONFIDENCES:
            conf = "probable"
        eids = [str(e) for e in (item.get("evidence_ids") or [])
                if str(e) in ctx.evidence]
        refs = [str(r) for r in (item.get("rubric_refs") or []) if str(r).upper() in
                {"R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"}][:4]
        claims.append({
            "claim_id": f"c{i + 1}",
            "text": text[:900],
            "claim_type": ctype,
            "evidence_ids": eids,
            "derived_from": [],
            "confidence": conf,
            "rubric_refs": refs,
        })
    return claims


async def run(ctx: RunContext, *, violations: list[str] | None = None
              ) -> tuple[str, list[dict[str, Any]], bool]:
    if ctx.subject is not None and ctx.subject.kind == "tx":
        # Transaction views are deterministic: one record, no address history.
        if ctx.tx_info:
            return extractive(ctx)
        return _tx_miss(ctx)
    digest = render_digest(ctx.facts)
    body = (
        f"FACT SHEET\n{digest}\n\n"
        f"EVIDENCE (id | kind | summary)\n{_evidence_digest(ctx)}\n\n"
        f"VALID EVIDENCE IDS\n{', '.join(ctx.evidence.keys())}\n\n"
        f"COVERAGE\n{ctx.coverage}\n"
    )
    if violations:
        body += "\nVIOLATIONS FROM THE PREVIOUS ATTEMPT\n" + "\n".join(f"- {v}" for v in violations)

    instruction = REPAIR_INSTRUCTION if violations else SYNTHESIS_INSTRUCTION
    payload = await llm.call_json(
        ctx, task="repair" if violations else "synthesize",
        instruction=instruction, body=body, max_tokens=2400,
    )
    if payload is None:
        return extractive(ctx)

    summary = strip_emoji(str(payload.get("summary") or ""))
    claims = _normalise(payload.get("claims"), ctx)
    if not claims:
        return extractive(ctx)
    return summary, claims, False


def _claim(text: str, ctype: str, evidence_ids: list[str], confidence: str,
           refs: list[str] | None = None) -> dict[str, Any]:
    return {
        "claim_id": "",
        "text": text,
        "claim_type": ctype,
        "evidence_ids": [e for e in evidence_ids if e],
        "derived_from": [],
        "confidence": confidence,
        "rubric_refs": refs or [],
    }


def ensure_disclosure(ctx: RunContext, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Guarantee the volume disclosure when the subject is a labelled service.

    This is a required disclosure, not a score adjustment: it never changes the
    rubric, only makes sure the report says what the label does and does not mean.
    """
    subject_labels = [label for label in ctx.labels.values()
                      if getattr(label, "address", "") == (ctx.subject.address if ctx.subject else "")]
    if not any(getattr(label, "cls", "") in {"exchange", "service"} for label in subject_labels):
        return claims
    text = ("High volume alone is not a risk signal: the label describes the entity type, "
            "not the risk of any individual transfer.")
    if any("volume alone is not a risk signal" in claim["text"].lower() for claim in claims):
        return claims
    account_ev = next((e.evidence_id for e in ctx.evidence.values() if e.kind == "account"), "")
    claims.append({
        "claim_id": f"c{len(claims) + 1}",
        "text": text,
        "claim_type": "assessment",
        "evidence_ids": [account_ev] if account_ev else [],
        "derived_from": [],
        "confidence": "confirmed",
        "rubric_refs": [],
    })
    return claims


def _tx_miss(ctx: RunContext) -> tuple[str, list[dict[str, Any]], bool]:
    attempted = [c for c in (ctx.coverage.get("chains_attempted") or [])]
    chains = ", ".join(attempted) or "no supported chain"
    claims = [
        _claim(f"Transaction {ctx.subject.address} was not found on the chains checked: {chains}.",
               "assessment", [], "unable_to_assess"),
        _claim("No transaction data was fabricated; the investigation is partial and the sender "
               "and recipient are unknown.", "assessment", [], "unable_to_assess"),
    ]
    summary = (f"Azimuth could not resolve transaction {ctx.subject.address} on {chains}. "
               "No data was invented.")
    return summary, claims, True


def extractive(ctx: RunContext) -> tuple[str, list[dict[str, Any]], bool]:
    facts = ctx.facts
    claims: list[dict[str, Any]] = []

    if ctx.tx_info:
        tx = ctx.tx_info
        when = tx["timestamp"].strftime("%Y-%m-%d %H:%M:%S UTC") if tx.get("timestamp") else "an unknown time"
        value = fmt_amount(tx["value"]) if tx.get("value") is not None else "no native value"
        claims.append(_claim(
            f"Transaction {tx['hash']} on {tx['chain']} moved {value} {tx.get('symbol') or ''} "
            f"from {tx.get('from')} to {tx.get('to')} at {when}.",
            "fact", [tx.get("evidence_id") or ""], "confirmed"))
        if tx.get("block") is not None:
            claims.append(_claim(
                f"The transaction was included in block {tx['block']}.",
                "fact", [tx.get("evidence_id") or ""], "confirmed"))
        if not tx.get("from") or not tx.get("to"):
            claims.append(_claim(
                "The transaction payload does not expose both a sender and a recipient address.",
                "assessment", [tx.get("evidence_id") or ""], "probable"))
        claims.append(_claim(
            "Only the transaction itself was inspected; the sender and recipient histories were "
            "not fetched in this run. Use the pivot controls to investigate either address.",
            "assessment", [tx.get("evidence_id") or ""], "confirmed"))
        gaps = facts.get("gaps") or []
        if gaps:
            claims.append(_claim("Not assessed in this run: " + "; ".join(gaps[:4]) + ".",
                                 "assessment", [tx.get("evidence_id") or ""], "unable_to_assess"))
        summary = (f"Azimuth resolved transaction {tx['hash']} on {tx['chain']} and reports its "
                   f"sender, recipient and value. Address histories were not fetched.")
        return summary, claims, True

    counts = facts["counts"]
    act = facts["activity"]
    lo = facts["largest_outflow"]
    account_ev = next((e.evidence_id for e in ctx.evidence.values() if e.kind == "account"), "")

    def ts(dt: Any) -> str:
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else "an unknown date"

    claims.append(_claim(
        f"The address has {counts['transfers']} recorded transfers in the queried window, "
        f"{counts['in']} inbound and {counts['out']} outbound, across "
        f"{counts['unique_counterparties']} counterparties.",
        "fact", [account_ev], "confirmed"))

    if lo:
        pct = lo["pct_of_balance"]
        pct_text = f"{pct:.2f}%" if pct is not None else "an unknown share"
        claims.append(_claim(
            f"On {ts(lo['at'])}, {fmt_amount(lo['amount'])} {lo['symbol']} left the address to "
            f"{lo['to']} in transaction {lo['tx_hash']}.",
            "fact", [lo["evidence_id"]], "confirmed"))
        claims.append(_claim(
            f"That transfer was {pct_text} of the address's {lo['symbol']} balance at query time "
            f"({fmt_amount(lo['balance_now'])} {lo['symbol']} remaining).",
            "fact", [lo["evidence_id"], account_ev], "confirmed"))

    timing = facts["timing"]
    if timing.get("pre_topup_seconds") is not None:
        claims.append(_claim(
            f"A native top-up of {fmt_amount(timing.get('pre_topup_amount', Decimal(0)))} TRX "
            f"arrived {timing['pre_topup_seconds']} seconds before that outflow "
            f"(transaction {timing['pre_topup_tx']}).",
            "fact", [lo["evidence_id"]] if lo else [], "confirmed", ["R2"]))
    elif lo:
        claims.append(_claim(
            "No native top-up was observed within 120 seconds before the outflow, so the "
            "transfer was paid from the address's own balance; the pattern is a full-balance "
            "sweep rather than a gas-funded drain.",
            "assessment", [lo["evidence_id"]], "probable", ["R2"]))

    dorm = facts["dormancy"]
    if dorm.get("gap_days") is not None:
        claims.append(_claim(
            f"The address had been idle for {dorm['gap_days']:.1f} days before the outflow, "
            f"with its previous transfer on {ts(dorm['last_before'])}.",
            "fact", [lo["evidence_id"]] if lo else [], "confirmed", ["R4"]))

    fired = [s for s in ctx.signals if s.get("fired")]
    if fired:
        ids = ", ".join(s["id"] for s in fired)
        claims.append(_claim(
            f"The deterministic rubric fired {ids}; the largest outflow is consistent with a "
            "sweep to a counterparty that matches a collector pattern.",
            "assessment", [lo["evidence_id"]] if lo else [], "probable",
            [s["id"] for s in fired]))

    gaps = facts.get("gaps") or []
    if gaps:
        claims.append(_claim(
            "Not assessed in this run: " + "; ".join(gaps[:4]) + ".",
            "assessment", [account_ev], "unable_to_assess"))

    summary = (
        f"Azimuth reviewed {counts['transfers']} transfers for this TRON address. "
        + (f"The largest outflow was {fmt_amount(lo['amount'])} {lo['symbol']} to {lo['to']}."
           if lo else "No outbound transfer was found in the queried window.")
        + " " + ("Coverage is partial: " + "; ".join(gaps[:2]) + "." if gaps else
                 "Coverage covers the queried TRON window.")
    )
    return summary, claims, True


def fallback_summary(ctx: RunContext) -> str:
    """Deterministic summary used when model prose fails the grounding check."""
    counts = ctx.facts.get("counts", {})
    lo = ctx.facts.get("largest_outflow")
    coverage = ctx.coverage or {}
    parts = [f"Azimuth reviewed {counts.get('transfers', 0)} transfers for this TRON address."]
    if lo:
        parts.append(f"The largest outflow was {fmt_amount(lo['amount'])} {lo['symbol']} "
                     f"to {lo['to']}.")
    else:
        parts.append("No outbound transfer was found in the queried window.")
    if coverage.get("degraded") or (coverage.get("truncated") or {}).get("transfers"):
        parts.append("Coverage is partial; see the coverage panel.")
    else:
        parts.append("Coverage covers the queried TRON window; see the coverage panel for limits.")
    return " ".join(parts)
