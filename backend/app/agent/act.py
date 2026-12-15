"""ACT: execute typed tool calls. Deterministic, budgeted, paginated."""

from __future__ import annotations

from typing import Any

from app.adapters.base import BridgeAction, Chain
from app.adapters.links import tx_url
from app.adapters.registry import registry
from app.agent import observe
from app.agent.context import RunContext
from app.agent.evidence import Evidence
from app.config import settings


def _default_chain(ctx: RunContext) -> Chain:
    if ctx.subject is None:
        return Chain.TRON
    try:
        return Chain(ctx.subject.chain)
    except ValueError:
        return Chain.TRON


async def run(ctx: RunContext) -> None:
    assert ctx.subject is not None
    address = ctx.subject.address
    queries = (ctx.queries.get("queries") or [])[:3]
    default = _default_chain(ctx)

    for query in queries:
        if ctx.budget.tool_calls >= ctx.budget.max_tool_calls:
            ctx.note("act", "tool call budget reached")
            break
        tool = query.get("tool")
        try:
            chain = Chain(query.get("chain") or default.value)
        except ValueError:
            chain = default
        adapter = registry.get(chain)
        if adapter is None:
            ctx.note("act", f"no adapter for {chain.value}; skipping query")
            continue

        if tool == "get_transfers":
            symbol = query.get("symbol")
            limit = int(query.get("limit") or 200)
            await ctx.emit("tool_call", {"tool": tool, "args": {"chain": chain.value,
                                                                "symbol": symbol, "limit": limit},
                                         "task": "act"})
            result = await adapter.transfers(address, symbol=symbol, limit=limit)
            ctx.budget.tool_calls += 1
            added = observe.record_transfers(
                ctx, result, address,
                {"path": "transfers", "chain": chain.value, "symbol": symbol})
            await ctx.emit("tool_result", {"tool": tool, "ok": result.ok, "added": added,
                                           "task": "act",
                                           "error_kind": result.error.kind if result.error else None})
            if not result.ok and result.error:
                _mark_unavailable(ctx, chain.value, result.error.kind)
        elif tool == "get_balances":
            await ctx.emit("tool_call", {"tool": tool, "args": {"chain": chain.value,
                                                                "address": address}, "task": "act"})
            result = await adapter.address_overview(address)
            ctx.budget.tool_calls += 1
            observe.record_overview(ctx, result, address)
            await ctx.emit("tool_result", {"tool": tool, "ok": result.ok, "task": "act"})
        elif tool == "get_counterparties":
            await ctx.emit("tool_result", {"tool": tool, "ok": True,
                                           "note": "computed locally from collected transfers",
                                           "task": "act"})

    # One tx lookup for the largest outflow, on the chain it happened on.
    largest = ctx.facts.get("largest_outflow") if ctx.facts else None
    if largest and ctx.budget.tool_calls < ctx.budget.max_tool_calls:
        tx_hash = largest.get("tx_hash")
        chain_name = largest.get("chain") or default.value
        adapter = registry.get(Chain(chain_name))
        if tx_hash and adapter is not None:
            await ctx.emit("tool_call", {"tool": "get_transaction",
                                         "args": {"chain": chain_name, "tx_hash": tx_hash},
                                         "task": "act"})
            result = await adapter.tx(tx_hash)
            ctx.budget.tool_calls += 1
            observe.record_tx(ctx, result, tx_hash, chain_name)
            await ctx.emit("tool_result", {"tool": "get_transaction", "ok": result.ok,
                                           "task": "act"})


def _mark_unavailable(ctx: RunContext, chain: str, reason: str) -> None:
    rows = ctx.coverage.setdefault("chains_unavailable", [])
    if not any(row.get("chain") == chain for row in rows):
        rows.append({"chain": chain, "reason": reason})
    ctx.coverage["degraded"] = True


async def resolve_bridge(ctx: RunContext, tx_hash: str) -> list[BridgeAction]:
    """Ask Midgard what this tx did on the other side of a THORChain swap."""
    adapter = registry.get(Chain.THORCHAIN)
    if adapter is None:
        return []
    await ctx.emit("tool_call", {"tool": "resolve_bridge", "args": {"tx_hash": tx_hash},
                                 "task": "act"})
    result = await adapter.bridge_actions(tx_hash)
    ctx.budget.tool_calls += 1
    if not result.ok:
        _mark_unavailable(ctx, "thorchain", result.error.kind if result.error else "unknown")
        ctx.note("bridge", f"Midgard lookup failed: {result.error.kind if result.error else 'unknown'}")
        return []
    actions: list[BridgeAction] = list(result.data or [])
    for action in actions:
        observe.record_bridge_action(
            ctx, action,
            source_url=result.source.url if result.source else "",
            payload_sha256=result.source.payload_sha256 if result.source else "")
        ctx.bridge_actions.append(action)
    await ctx.emit("tool_result", {"tool": "resolve_bridge", "ok": True,
                                   "actions": len(actions), "task": "act"})
    return actions


async def expand_address(ctx: RunContext, address: str, chain: str, depth: int) -> bool:
    """Add a counterparty to the frontier. Its transfers never enter subject flows."""
    if len(ctx.frontier) >= settings.max_fanout_addresses:
        ctx.note("frontier", "fan-out cap reached")
        return False
    if depth > settings.max_hop_depth:
        ctx.note("frontier", "hop depth cap reached")
        return False
    adapter = registry.get(Chain(chain))
    if adapter is None:
        return False
    await ctx.emit("tool_call", {"tool": "expand_address",
                                 "args": {"address": address, "chain": chain, "depth": depth},
                                 "task": "act"})
    result = await adapter.transfers(address, limit=100)
    ctx.budget.tool_calls += 1
    if not result.ok or result.data is None:
        await ctx.emit("tool_result", {"tool": "expand_address", "ok": False, "task": "act"})
        return False

    evidence_ids: list[str] = []
    for t in result.data.transfers[:60]:
        eid = ctx.add_evidence(Evidence(
            kind="transfer",
            chain=t.chain.value,
            subject=address,
            tx_hash=t.tx_hash,
            block=t.block,
            source_name=result.source.name if result.source else "adapter",
            source_url=tx_url(t.chain.value, t.tx_hash),
            query={"path": "frontier-transfers", "address": address, "chain": chain},
            payload_sha256=result.source.payload_sha256 if result.source else "",
            summary=(f"{t.chain.value} {t.direction.value} {t.amount} {t.asset.symbol} "
                     f"from {t.from_addr} to {t.to_addr} in {t.tx_hash}"),
        ))
        evidence_ids.append(eid)
    ctx.frontier[address] = {
        "address": address, "chain": chain, "depth": depth,
        "count": len(result.data.transfers), "evidence_ids": evidence_ids[:10],
    }
    await ctx.emit("tool_result", {"tool": "expand_address", "ok": True,
                                   "count": len(result.data.transfers), "task": "act"})
    return True
