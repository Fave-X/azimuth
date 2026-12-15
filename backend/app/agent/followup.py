"""Evidence-scoped follow-up Q&A.

The answer is generated from the stored investigation only: the fact sheet, the
claims that already passed validation, and the evidence summaries in SQLite.
It goes through the same V1-V6 checks as the report, and it refuses rather than
guessing when the stored evidence cannot support an answer.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.agent import validate
from app.agent.prompts import FOLLOWUP_INSTRUCTION, SYSTEM_PROMPT
from app.agent.states import utcnow
from app.agent.tools import TOOL_SCHEMAS
from app.nexus.client import NexusError
from app.nexus.telemetry import fingerprint
from app.store.db import Store

PROMPT_FINGERPRINT = fingerprint(SYSTEM_PROMPT, TOOL_SCHEMAS)

REFUSAL = ("The stored evidence for this investigation does not contain enough to answer "
           "that question.")


def _evidence_digest(evidence: list[dict[str, Any]], limit: int = 80) -> str:
    rows = [f"{e.get('evidence_id')} | {e.get('kind')} | {e.get('summary')}"
            for e in evidence[:limit]]
    return "\n".join(rows)


def _normalise_claims(raw: Any, valid_ids: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for index, item in enumerate(raw[:6]):
        if not isinstance(item, dict):
            continue
        text = validate.strip_emoji(str(item.get("text") or ""))
        if not text:
            continue
        ctype = str(item.get("claim_type") or "fact").lower()
        if ctype not in {"fact", "inference", "assessment"}:
            ctype = "fact"
        confidence = str(item.get("confidence") or "probable").lower()
        if confidence not in {"confirmed", "probable", "unverified", "unable_to_assess"}:
            confidence = "probable"
        out.append({
            "claim_id": f"q{index + 1}",
            "text": text[:700],
            "claim_type": ctype,
            "evidence_ids": [str(e) for e in (item.get("evidence_ids") or []) if str(e) in valid_ids],
            "derived_from": [],
            "confidence": confidence,
            "rubric_refs": [],
        })
    return out


def _ctx(result: dict[str, Any], evidence: list[dict[str, Any]]) -> SimpleNamespace:
    return SimpleNamespace(
        facts=result.get("fact_sheet") or {},
        evidence={e.get("evidence_id"): e for e in evidence},
        coverage=result.get("coverage") or {},
    )


def _allowed(ctx: SimpleNamespace, evidence: list[dict[str, Any]]) -> set[Any]:
    allowed = validate.numbers_from(ctx.facts)
    for row in evidence:
        allowed |= validate.numbers_from_text(str(row.get("summary") or ""))
    return allowed


async def answer(store: Store, inv_id: str, question: str, nexus: Any) -> dict[str, Any]:
    row = await store.get_investigation(inv_id)
    if row is None or row.get("result") is None:
        raise KeyError("unknown investigation")
    result: dict[str, Any] = row["result"]
    evidence = await store.list_evidence(inv_id)
    ctx = _ctx(result, evidence)
    allowed = _allowed(ctx, evidence)
    valid_ids = set(ctx.evidence)

    if not nexus.enabled:
        return {
            "investigation_id": inv_id,
            "answer": "Follow-up questions need live inference; this run has no model configured.",
            "claims": [], "evidence_ids": [], "refused": True,
            "refusal_reason": "inference_unavailable", "routing": None,
        }

    claims_text = "\n".join(f"- {claim.get('text')}" for claim in result.get("claims", [])[:14])
    body = (
        f"QUESTION\n{question}\n\n"
        f"SUBJECT\n{result.get('subject')}\n\n"
        f"VERDICT\n{result.get('verdict')}\n\n"
        f"COVERAGE\n{result.get('coverage')}\n\n"
        f"EXISTING CLAIMS\n{claims_text}\n\n"
        f"EVIDENCE (id | kind | summary)\n{_evidence_digest(evidence)}\n\n"
        f"VALID EVIDENCE IDS\n{', '.join(sorted(valid_ids))}\n"
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{FOLLOWUP_INSTRUCTION}\n\n{body}"},
    ]

    entries: list[Any] = []

    async def hook(entry: Any) -> None:
        entries.append(entry)

    try:
        payload, entry = await nexus.complete_json(
            task="followup", messages=messages, max_tokens=900,
            prompt_fingerprint=PROMPT_FINGERPRINT, on_entry=hook,
        )
    except NexusError as exc:
        return {
            "investigation_id": inv_id,
            "answer": "The follow-up model call failed; no answer was produced.",
            "claims": [], "evidence_ids": [], "refused": True,
            "refusal_reason": f"model_error: {str(exc)[:120]}", "routing": None,
        }

    text = validate.strip_emoji(str(payload.get("answer") or ""))
    raw_claims = _normalise_claims(payload.get("claims"), valid_ids)
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    for claim in raw_claims:
        reason = validate.check_claim(claim, ctx, allowed)
        if reason is None:
            kept.append(claim)
        else:
            dropped.append(reason)

    text_reason = validate.check_text(ctx, text, allowed) if text else "empty_answer"
    refused = bool(payload.get("refused")) or text_reason is not None
    refusal_reason: str | None = None
    if refused:
        refusal_reason = text_reason or ("model_refused" if payload.get("refused") else "validation")
        text = REFUSAL
        kept = []
    evidence_ids = sorted({eid for claim in kept for eid in claim["evidence_ids"]})

    entry.turn = len(result.get("routing_log") or []) + 1
    routing = entry.to_dict()
    result.setdefault("routing_log", []).append(routing)
    result.setdefault("followups", []).append({
        "question": question,
        "answer": text,
        "refused": refused,
        "at": utcnow(),
        "routing_turn": entry.turn,
        "dropped_claims": dropped,
    })
    await store.save_routing(inv_id, entry.turn, routing)
    await store.save_result(inv_id, result, row.get("status") or "done", utcnow())

    return {
        "investigation_id": inv_id,
        "answer": text,
        "claims": kept,
        "evidence_ids": evidence_ids,
        "refused": refused,
        "refusal_reason": refusal_reason,
        "routing": routing,
    }
