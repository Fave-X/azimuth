"""PREFETCH: the parallel first burst. No model calls.

Dispatch is by subject family:
- EVM: scan the configured chains in parallel under one shared rate limit;
  chains with no activity are recorded as checked, not as errors.
- TRON/Bitcoin/Solana: one adapter.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.adapters.base import AdapterResult, Capability, Chain
from app.adapters.links import tx_url
from app.adapters.registry import registry
from app.adapters.thorchain import THORCHAIN_UNSUPPORTED_CHAINS
from app.agent import observe
from app.agent.context import RunContext
from app.agent.txlookup import resolve_tx
from app.enrich import labels, prices


def _safe(result: Any) -> AdapterResult:
    if isinstance(result, AdapterResult):
        return result
    if isinstance(result, Exception):
        return AdapterResult(ok=False, warnings=[f"prefetch: {type(result).__name__}"])
    return AdapterResult(ok=False, warnings=["prefetch: unknown result"])


async def run(ctx: RunContext) -> None:
    assert ctx.subject is not None
    if ctx.subject.kind == "tx":
        await _prefetch_tx(ctx)
        await _enrich(ctx)
        return
    if ctx.subject.family == "evm":
        await _prefetch_evm(ctx)
    else:
        await _prefetch_single(ctx, Chain(ctx.subject.chain))
    await _enrich(ctx)


async def _prefetch_tx(ctx: RunContext) -> None:
    assert ctx.subject is not None
    tx_hash = ctx.subject.address
    if ctx.subject.family == "evm":
        candidates = [(Chain(c), registry.require(Chain(c)))
                      for c in ctx.subject.evm_chains if registry.get(Chain(c))]
    else:
        candidates = []
        for chain in (Chain.TRON, Chain.BITCOIN, Chain.THORCHAIN):
            adapter = registry.get(chain)
            if adapter is not None:
                candidates.append((chain, adapter))

    await ctx.emit("tool_call", {"tool": "get_transaction",
                                 "args": {"tx_hash": tx_hash,
                                          "candidates": [c.value for c, _ in candidates]},
                                 "task": "prefetch"})
    chain, result, attempts = await resolve_tx(candidates, tx_hash)
    ctx.budget.tool_calls += len(attempts)

    if chain is None or result is None or result.data is None:
        ctx.coverage = observe.coverage_for(
            ctx, attempts, chains_checked=[],
            notes=["transaction hash was not found on any supported chain"])
        ctx.coverage["degraded"] = True
        ctx.warn("transaction not found on any supported chain")
        await ctx.emit("tool_result", {"tool": "get_transaction", "ok": False,
                                       "attempts": [c for c, _ in attempts],
                                       "task": "prefetch"})
        return

    tx = result.data
    observe.record_tx(ctx, result, tx_hash, chain.value)
    ctx.coverage = observe.coverage_for(
        ctx, [(chain.value, result)], chains_checked=[chain.value],
        notes=[f"transaction resolved on {chain.value}"])
    tx_evidence = next((e.evidence_id for e in ctx.evidence.values() if e.kind == "tx"), "")
    ctx.tx_info = {
        "hash": tx_hash,
        "chain": chain.value,
        "block": tx.block,
        "timestamp": tx.timestamp,
        "success": tx.success,
        "method": tx.method,
        "from": tx.from_addr,
        "to": tx.to_addr,
        "value": tx.value,
        "symbol": tx.asset_symbol,
        "explorer_url": tx.explorer_url or tx_url(chain.value, tx_hash),
        "evidence_id": tx_evidence,
    }
    pivots: list[dict[str, Any]] = []
    if tx.from_addr:
        pivots.append({"address": tx.from_addr, "role": "sender", "chain": chain.value})
    if tx.to_addr and tx.to_addr != tx.from_addr:
        pivots.append({"address": tx.to_addr, "role": "recipient", "chain": chain.value})
    ctx.pivots = pivots
    await ctx.emit("tool_result", {"tool": "get_transaction", "ok": True,
                                   "chain": chain.value, "task": "prefetch"})


async def _enrich(ctx: RunContext) -> None:
    address = ctx.subject.address if ctx.subject else ""
    transfers = list(ctx.transfers.values())
    await labels.ensure_loaded()
    labels.annotate(ctx, transfers, address)
    await prices.annotate(transfers, list(ctx.overviews.values()))
    notes = ctx.coverage.setdefault("notes", [])
    if labels.available():
        notes.append("sanctions screening: OFAC SDN exact address match only")
    else:
        notes.append("sanctions screening unavailable: OFAC SDN could not be loaded")
    await ctx.emit("coverage", ctx.coverage)


async def _prefetch_single(ctx: RunContext, chain: Chain) -> None:
    address = ctx.subject.address
    adapter = registry.get(chain)
    if adapter is None:
        ctx.coverage = observe.coverage_for(
            ctx, [], chains_checked=[],
            unsupported=[(chain.value, "adapter_not_supported")],
            notes=[f"{chain.value} adapter is not registered in this build"])
        ctx.warn(f"no adapter for {chain.value}")
        return

    await ctx.emit("tool_call", {"tool": "get_transfers", "args": {"chain": chain.value,
                                                                 "address": address},
                                 "task": "prefetch"})
    tasks: list[Any] = [adapter.transfers(address, limit=200)]
    if Capability.ADDRESS_OVERVIEW in adapter.capabilities:
        tasks.append(adapter.address_overview(address))
    if Capability.APPROVALS in adapter.capabilities:
        tasks.append(adapter.approvals(address))

    raw = await asyncio.gather(*tasks, return_exceptions=True)
    transfers_res = _safe(raw[0])
    overview_res = _safe(raw[1]) if len(raw) > 1 else AdapterResult(ok=False)
    approvals_res = _safe(raw[2]) if len(raw) > 2 else AdapterResult(ok=False)
    ctx.budget.tool_calls += len(raw)

    observe.record_overview(ctx, overview_res, address)
    added = observe.record_transfers(ctx, transfers_res, address,
                                     {"path": "transfers", "chain": chain.value})
    observe.record_approvals(ctx, approvals_res, address)

    notes = []
    if chain == Chain.SOLANA:
        notes.extend(transfers_res.warnings or [])
    if chain == Chain.TRON:
        notes.append("TRON approvals are heuristic (decoded approve selectors)")
    if not approvals_res.ok and Capability.APPROVALS in adapter.capabilities:
        notes.append(f"approvals unavailable on {chain.value}: "
                     f"{approvals_res.error.kind if approvals_res.error else 'unknown'}")
    ctx.coverage = observe.coverage_for(
        ctx, [(chain.value, transfers_res)],
        chains_checked=[chain.value] if transfers_res.ok else [],
        notes=notes)
    if not transfers_res.ok:
        ctx.warn(f"{chain.value} transfer query failed; report will be based on partial data")
    if transfers_res.ok and transfers_res.data is not None and transfers_res.data.truncated:
        ctx.coverage["truncated"]["transfers"] = True

    await ctx.emit("tool_result", {
        "tool": "get_transfers", "ok": transfers_res.ok,
        "partial": transfers_res.partial, "count": added, "task": "prefetch",
        "error_kind": transfers_res.error.kind if transfers_res.error else None,
    })
    if added == 0 and transfers_res.ok:
        ctx.note("prefetch", f"no transfers returned on {chain.value}")


async def _prefetch_evm(ctx: RunContext) -> None:
    address = ctx.subject.address
    chains = [Chain(c) for c in (ctx.subject.evm_chains or []) if registry.get(Chain(c))]
    if not chains:
        ctx.coverage = observe.coverage_for(ctx, [], chains_checked=[])
        ctx.warn("no EVM chains configured")
        return

    await ctx.emit("tool_call", {
        "tool": "get_transfers",
        "args": {"chains": [c.value for c in chains], "address": address},
        "task": "prefetch"})

    raw = await asyncio.gather(
        *[registry.require(c).transfers(address, limit=500) for c in chains],
        return_exceptions=True)
    results = [_safe(r) for r in raw]
    ctx.budget.tool_calls += len(chains)

    active: list[Chain] = []
    for chain, result in zip(chains, results):
        added = observe.record_transfers(ctx, result, address,
                                         {"path": "transfers", "chain": chain.value})
        if result.ok:
            active.append(chain)
        await ctx.emit("tool_result", {
            "tool": "get_transfers", "chain": chain.value, "ok": result.ok,
            "count": added, "task": "prefetch",
            "error_kind": result.error.kind if result.error else None,
        })

    # Native balances only for chains that actually hold activity: one call each.
    balance_targets = [c for c in active if ctx.transfers_on(c.value)]
    overview_results: list[tuple[str, AdapterResult]] = []
    if balance_targets:
        overviews = await asyncio.gather(
            *[registry.require(c).address_overview(address) for c in balance_targets],
            return_exceptions=True)
        ctx.budget.tool_calls += len(balance_targets)
        for chain, result in zip(balance_targets, overviews):
            res = _safe(result)
            observe.record_overview(ctx, res, address)
            overview_results.append((chain.value, res))

    # Approvals are an extra call per chain; cap at the two busiest chains.
    approval_results: list[tuple[str, AdapterResult]] = []
    for chain in active[:2]:
        adapter = registry.require(chain)
        if Capability.APPROVALS not in adapter.capabilities:
            continue
        res = _safe(await adapter.approvals(address))
        ctx.budget.tool_calls += 1
        observe.record_approvals(ctx, res, address)
        approval_results.append((chain.value, res))

    checked = [c.value for c in active]
    notes = ["EVM token balances are not fetched; token balance share stays unknown"]
    failed_approvals = [c for c, r in approval_results if not r.ok]
    if failed_approvals:
        notes.append("approvals unavailable on " + ", ".join(failed_approvals))
    ctx.coverage = observe.coverage_for(
        ctx,
        [(c.value, r) for c, r in zip(chains, results)],
        chains_checked=checked,
        notes=notes,
        unsupported=[(c, "adapter_not_supported") for c in THORCHAIN_UNSUPPORTED_CHAINS],
    )
    if any(r.partial for r in results):
        ctx.coverage["truncated"]["transfers"] = True

    await ctx.emit("tool_result", {
        "tool": "get_transfers", "ok": bool(active), "count": len(ctx.transfers),
        "chains_checked": checked, "task": "prefetch"})
    if not ctx.transfers:
        ctx.note("prefetch", "no activity on any configured EVM chain")
