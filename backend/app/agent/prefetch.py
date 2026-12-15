"""PREFETCH: the parallel first burst. No model calls."""

from __future__ import annotations

import asyncio
from typing import Any

from app.adapters.base import AdapterResult, Chain
from app.adapters.registry import registry
from app.agent import observe
from app.agent.context import RunContext


async def run(ctx: RunContext) -> None:
    assert ctx.subject is not None
    adapter = registry.require(Chain.TRON)
    address = ctx.subject.address

    for tool, args in (
        ("get_balances", {"chain": "tron", "address": address}),
        ("get_transfers", {"chain": "tron", "address": address, "limit": 200}),
        ("get_approvals", {"chain": "tron", "address": address}),
    ):
        await ctx.emit("tool_call", {"tool": tool, "args": args, "task": "prefetch"})

    raw = await asyncio.gather(
        adapter.address_overview(address),
        adapter.transfers(address, limit=200),
        adapter.approvals(address),
        return_exceptions=True,
    )
    results: list[AdapterResult] = []
    for item in raw:
        if isinstance(item, AdapterResult):
            results.append(item)
        elif isinstance(item, Exception):
            results.append(AdapterResult(ok=False, error=None,
                                         warnings=[f"prefetch: {type(item).__name__}"]))
        else:  # pragma: no cover - defensive
            results.append(AdapterResult(ok=False, warnings=["prefetch: unknown result"]))
    overview_res, transfers_res, approvals_res = results
    ctx.budget.tool_calls += 3

    observe.record_overview(ctx, overview_res, address)
    added = observe.record_transfers(ctx, transfers_res, address,
                                     {"path": f"/v1/accounts/{address}/transactions/trc20"})
    observe.record_approvals(ctx, approvals_res, address)

    ctx.coverage = observe.coverage_for(
        ctx, [("tron", overview_res), ("tron", transfers_res), ("tron", approvals_res)],
        chains_checked=["tron"],
        notes=["TRON approvals are heuristic (decoded approve selectors)"],
    )
    if not transfers_res.ok:
        ctx.warn("TRON transfer query failed; report will be based on partial data")
    if transfers_res.ok and transfers_res.data is not None and transfers_res.data.truncated:
        ctx.coverage["truncated"]["transfers"] = True

    for tool, result in (("get_balances", overview_res), ("get_transfers", transfers_res),
                         ("get_approvals", approvals_res)):
        await ctx.emit("tool_result", {
            "tool": tool, "ok": result.ok, "partial": result.partial,
            "error_kind": result.error.kind if result.error else None,
            "count": len(getattr(result.data, "transfers", []) or []) if result.data else 0,
            "task": "prefetch",
        })

    if added == 0 and transfers_res.ok:
        ctx.note("prefetch", "no transfers returned for the widest window")
