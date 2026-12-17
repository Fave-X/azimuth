"""The agent loop: INTAKE -> PREFETCH -> PLAN -> ACT -> OBSERVE -> DECIDE
-> SYNTHESIZE -> VALIDATE -> DONE | PARTIAL | FAILED.

Budget exhaustion and adapter failure are normal terminal paths, not exceptions.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

from app.adapters.links import tx_url
from app.agent import act, decide, facts, intake, observe, planner, prefetch, risk, synthesize, validate
from app.agent.context import RunContext
from app.agent.facts import to_jsonable
from app.agent.states import State, StepRecord, utcnow
from app.enrich import labels as label_store
from app.graph.builder import build_graph, build_timeline, describe_flow

MAX_RESULT_TRANSFERS = 500


async def _enter(ctx: RunContext, state: State) -> None:
    step = {"state": state.value, "budget": ctx.budget.snapshot()}
    record = StepRecord(seq=len(ctx.steps) + 1, state=state.value, at=utcnow(), detail=step)
    ctx.steps.append(record)
    await ctx.store.save_step(ctx.id, record.seq, record.state, record.at, step)
    await ctx.emit("state", step)


async def _persist_evidence(ctx: RunContext, saved: set[str]) -> None:
    for eid, ev in ctx.evidence.items():
        if eid in saved:
            continue
        await ctx.store.save_evidence(ctx.id, eid, ev.to_dict())
        saved.add(eid)


async def _observe(ctx: RunContext) -> None:
    ctx.facts = facts.build(ctx)
    ctx.verdict = risk.evaluate(ctx.facts, ctx.sorted_transfers(), ctx.approvals,
                                ctx.labels, label_store.available())
    ctx.signals = ctx.verdict["fired"] + ctx.verdict["checked"]
    ctx.facts["verdict"] = ctx.verdict
    await ctx.emit("coverage", ctx.coverage)
    await ctx.emit("state_detail", {"stage": "observe", "verdict": ctx.verdict})


async def _run(ctx: RunContext, saved: set[str]) -> None:
    await _enter(ctx, State.INTAKE)
    ctx.subject = intake.detect(ctx.subject_raw)
    from app.agent.prompts import PROMPT_VERSION
    ctx.note("prompt", f"{PROMPT_VERSION} (tool schemas changed, provider prompt cache reset)")

    await _enter(ctx, State.PREFETCH)
    await prefetch.run(ctx)
    ctx.facts = facts.build(ctx)
    await _persist_evidence(ctx, saved)

    if ctx.subject.kind != "tx":
        await _enter(ctx, State.PLAN)
        ctx.plan = await planner.plan(ctx)
        ctx.queries = await planner.queries(ctx)

        await _enter(ctx, State.ACT)
        await act.run(ctx)
        await _persist_evidence(ctx, saved)

    await _enter(ctx, State.OBSERVE)
    await _observe(ctx)

    await _enter(ctx, State.DECIDE)
    decision = await decide.run(ctx)
    if decision == "expand":
        ctx.queries = {"queries": [{"tool": "get_transfers", "symbol": None, "limit": 200}]}
        await _enter(ctx, State.ACT)
        await act.run(ctx)
        await _persist_evidence(ctx, saved)
        await _enter(ctx, State.OBSERVE)
        await _observe(ctx)

    await _enter(ctx, State.SYNTHESIZE)
    summary, claims, extractive = await synthesize.run(ctx)

    await _enter(ctx, State.VALIDATE)
    report = validate.run(ctx, claims)
    if report["claims_dropped"] and ctx.budget.llm_turns < ctx.budget.max_llm_turns:
        violations = validate.violations_for_repair(report)
        summary2, claims2, _ = await synthesize.run(ctx, violations=violations)
        report2 = validate.run(ctx, claims2)
        if report2["claims_kept"] >= report["claims_kept"]:
            summary, report = summary2, report2
    disclosed = synthesize.ensure_disclosure(ctx, report["kept"])
    if len(disclosed) != len(report["kept"]):
        report = validate.run(ctx, disclosed)
    ctx.claims = report["kept"]
    ctx.validation = report
    # Keep counters consistent with what actually ships (a required disclosure
    # can be appended after the model's claims were validated).
    ctx.validation["claims_kept"] = len(ctx.claims)
    ctx.validation["claims_total"] = len(ctx.claims) + ctx.validation.get("claims_dropped", 0)
    summary = validate.strip_emoji(summary)
    reason = validate.check_text(ctx, summary) if summary else "empty_summary"
    if reason is not None:
        ctx.note("summary", f"model summary replaced by deterministic summary ({reason})")
        summary = synthesize.fallback_summary(ctx)
    ctx.notes.append(f"summary_source={'extractive' if extractive else 'model'}")
    ctx.status = "done" if report["claims_kept"] > 0 else "partial"
    if ctx.subject and ctx.subject.kind == "tx" and not ctx.tx_info:
        ctx.status = "partial"
    if not ctx.claims:
        ctx.warn("no claim survived validation; the run is partial")

    for claim in ctx.claims:
        await ctx.store.save_claim(ctx.id, claim["claim_id"], claim)
        await ctx.emit("claim", claim)
    ctx.facts["summary"] = summary
    ctx.facts["summary_text"] = summary


def _metrics(ctx: RunContext) -> dict[str, Any]:
    costs = [e.cost_usd_est for e in ctx.routing if e.cost_usd_est is not None]
    cached_entries = [e for e in ctx.routing if e.tokens_cached is not None]
    return {
        "wall_clock_ms": ctx.elapsed_ms(),
        "llm_turns": ctx.budget.llm_turns,
        "tool_calls": ctx.budget.tool_calls,
        "claims_total": ctx.validation.get("claims_total", 0),
        "claims_kept": ctx.validation.get("claims_kept", 0),
        "claims_dropped": ctx.validation.get("claims_dropped", 0),
        "tokens_in": sum(e.tokens_in for e in ctx.routing),
        "tokens_out": sum(e.tokens_out for e in ctx.routing),
        "tokens_cached": sum(e.tokens_cached or 0 for e in cached_entries),
        "cache_reported_turns": len(cached_entries),
        "cost_usd_est": float(sum(costs)) if costs else None,
        "cost_basis": "estimated" if costs else "unavailable",
        "models_served": sorted({e.model_served for e in ctx.routing}),
    }


def _select_result_transfers(transfers: list[Any], limit: int = MAX_RESULT_TRANSFERS) -> list[Any]:
    """Keep every fetched transfer up to the cap; beyond it, mix recent and largest."""
    if len(transfers) <= limit:
        return transfers
    recent = transfers[-max(limit // 2, 1):]
    largest = sorted(
        transfers,
        key=lambda t: (t.usd_value or Decimal(0), t.amount),
        reverse=True,
    )
    selected = {t.key for t in recent}
    for transfer in largest:
        if len(selected) >= limit:
            break
        selected.add(transfer.key)
    if len(selected) < limit:
        for transfer in reversed(transfers):
            if len(selected) >= limit:
                break
            selected.add(transfer.key)
    return [transfer for transfer in transfers if transfer.key in selected]


def _serialize_transfers(transfers: list[Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    selected = sorted(
        _select_result_transfers(transfers),
        key=lambda t: (t.timestamp, t.tx_hash, t.evidence_id),
        reverse=True,
    )
    for t in selected:
        rows.append({
            "chain": t.chain.value,
            "tx_hash": t.tx_hash,
            "timestamp": t.timestamp,
            "direction": t.direction.value,
            "symbol": t.asset.symbol,
            "contract": t.asset.contract,
            "amount": t.amount,
            "amount_exact": format(t.amount, "f"),
            "usd_value": t.usd_value,
            "usd_basis": t.usd_basis,
            "from_addr": t.from_addr,
            "to_addr": t.to_addr,
            "method": t.method,
            "explorer_url": tx_url(t.chain.value, t.tx_hash),
            "evidence_id": t.evidence_id,
            "block": t.block,
            "counterparty_label": t.counterparty_label,
            "counterparty_label_source": t.counterparty_label_source,
        })
    return rows


def build_result(ctx: RunContext, summary: str) -> dict[str, Any]:
    subject = ctx.subject
    transfers = ctx.sorted_transfers()
    flows = describe_flow(transfers)
    graph = build_graph(subject.address if subject else "", transfers, ctx.labels)

    referenced: set[str] = set()
    for claim in ctx.claims:
        referenced.update(claim.get("evidence_ids") or [])
    for transfer in transfers:
        if transfer.evidence_id:
            referenced.add(transfer.evidence_id)
    for flow in flows:
        if flow.get("evidence_id"):
            referenced.add(flow["evidence_id"])
    for edge in graph["edges"]:
        referenced.update(edge.get("evidence_ids") or [])
    if ctx.tx_info and ctx.tx_info.get("evidence_id"):
        referenced.add(ctx.tx_info["evidence_id"])
    evidence_index = {
        eid: {
            "evidence_id": eid,
            "kind": ev.kind,
            "chain": ev.chain,
            "subject": ev.subject,
            "source_name": ev.source_name,
            "source_url": ev.source_url,
            "observed_at": ev.observed_at,
            "tx_hash": ev.tx_hash,
            "block": ev.block,
            "payload_sha256": ev.payload_sha256,
            "summary": ev.summary,
            "query": ev.query,
        }
        for eid, ev in ctx.evidence.items() if eid in referenced
    }

    result = {
        "investigation_id": ctx.id,
        "created_at": utcnow(),
        "provenance": {
            "mode": ctx.mode,
            "measured": ["wall_clock_ms", "latency_ms", "tokens_in", "tokens_out",
                         "model_served", "claims_total", "claims_dropped"],
            "estimated": ["cost_usd_est", "risk_score"],
            "prompt_fingerprint": ctx.routing[0].prompt_fingerprint if ctx.routing else None,
        },
        "subject": {
            "address": subject.address if subject else ctx.subject_raw,
            "chain": subject.chain if subject else "unknown",
            "kind": subject.kind if subject else "unknown",
        },
        "status": ctx.status,
        "error": ctx.error,
        "verdict": ctx.verdict,
        "summary": summary,
        "claims": ctx.claims,
        "validation": {
            "claims_total": ctx.validation.get("claims_total", 0),
            "claims_kept": ctx.validation.get("claims_kept", 0),
            "claims_dropped": ctx.validation.get("claims_dropped", 0),
            "drop_reasons": ctx.validation.get("drop_reasons", {}),
            "dropped": ctx.validation.get("dropped", []),
        },
        "flows": flows,
        "transfers": _serialize_transfers(transfers),
        "graph": graph,
        "timeline": build_timeline(transfers),
        "tx": ctx.tx_info,
        "pivots": ctx.pivots,
        "evidence_index": evidence_index,
        "coverage": ctx.coverage,
        "fact_sheet": to_jsonable(ctx.facts),
        "routing_log": [e.to_dict() for e in ctx.routing],
        "metrics": _metrics(ctx),
        "warnings": ctx.warnings,
        "notes": ctx.notes,
        "steps": [{"seq": s.seq, "state": s.state, "at": s.at} for s in ctx.steps],
    }
    return to_jsonable(result)


async def execute(ctx: RunContext) -> None:
    saved: set[str] = set()
    summary = ""
    try:
        async with asyncio.timeout(ctx.budget.hard_seconds):
            await _run(ctx, saved)
            summary = ctx.facts.get("summary_text", "")
    except TimeoutError:
        ctx.status = "partial"
        ctx.warn(f"hard timeout at {ctx.budget.hard_seconds}s")
        if not ctx.claims:
            summary, claims, _ = synthesize.extractive(ctx)
            report = validate.run(ctx, claims)
            ctx.claims, ctx.validation = report["kept"], report
    except intake.InputError as exc:
        ctx.status = "failed"
        ctx.error = {"kind": "INPUT", "detail": str(exc)}
    except Exception as exc:  # noqa: BLE001
        ctx.status = "failed"
        ctx.error = {"kind": "INTERNAL", "detail": f"{type(exc).__name__}: {exc}"[:400]}
        ctx.warn(f"internal error: {type(exc).__name__}")
        import os
        if os.environ.get("AZIMUTH_DEBUG"):
            import traceback
            ctx.note("traceback", traceback.format_exc()[-1800:])
    finally:
        await _persist_evidence(ctx, saved)
        result = build_result(ctx, summary)
        await ctx.store.save_result(ctx.id, result, ctx.status, utcnow())
        await ctx.emit("done", {"status": ctx.status,
                                "metrics": result["metrics"],
                                "investigation_id": ctx.id})
