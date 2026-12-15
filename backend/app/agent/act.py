"""ACT: execute typed tool calls. Deterministic, budgeted, paginated."""

from __future__ import annotations

from app.adapters.base import Chain
from app.adapters.registry import registry
from app.agent import observe
from app.agent.context import RunContext


async def run(ctx: RunContext) -> None:
    assert ctx.subject is not None
    adapter = registry.require(Chain.TRON)
    address = ctx.subject.address
    queries = (ctx.queries.get("queries") or [])[:3]

    for query in queries:
        if ctx.budget.tool_calls >= ctx.budget.max_tool_calls:
            ctx.note("act", "tool call budget reached")
            break
        tool = query.get("tool")
        if tool == "get_transfers":
            symbol = query.get("symbol")
            limit = int(query.get("limit") or 200)
            await ctx.emit("tool_call", {"tool": tool, "args": {"symbol": symbol, "limit": limit},
                                         "task": "act"})
            result = await adapter.transfers(address, symbol=symbol, limit=limit)
            ctx.budget.tool_calls += 1
            added = observe.record_transfers(
                ctx, result, address,
                {"path": f"/v1/accounts/{address}/transactions/trc20", "symbol": symbol})
            await ctx.emit("tool_result", {"tool": tool, "ok": result.ok, "added": added,
                                           "task": "act",
                                           "error_kind": result.error.kind if result.error else None})
            if not result.ok and result.error:
                ctx.coverage.setdefault("chains_unavailable", []).append(
                    {"chain": "tron", "reason": result.error.kind})
                ctx.coverage["degraded"] = True
        elif tool == "get_balances":
            await ctx.emit("tool_call", {"tool": tool, "args": {"address": address}, "task": "act"})
            result = await adapter.address_overview(address)
            ctx.budget.tool_calls += 1
            observe.record_overview(ctx, result, address)
            await ctx.emit("tool_result", {"tool": tool, "ok": result.ok, "task": "act"})
        elif tool == "get_counterparties":
            await ctx.emit("tool_result", {"tool": tool, "ok": True,
                                           "note": "computed locally from collected transfers",
                                           "task": "act"})

    # One tx-event lookup for the largest outflow, if it exists and is cheap.
    largest = ctx.facts.get("largest_outflow") if ctx.facts else None
    if largest and ctx.budget.tool_calls < ctx.budget.max_tool_calls:
        tx_hash = largest.get("tx_hash")
        if tx_hash:
            await ctx.emit("tool_call", {"tool": "get_transaction",
                                         "args": {"tx_hash": tx_hash}, "task": "act"})
            result = await adapter.tx(tx_hash)
            ctx.budget.tool_calls += 1
            observe.record_tx(ctx, result, tx_hash)
            await ctx.emit("tool_result", {"tool": "get_transaction", "ok": result.ok,
                                           "task": "act"})
