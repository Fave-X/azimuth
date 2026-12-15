"""DECIDE: rules first. The model is not consulted unless a rule is ambiguous."""

from __future__ import annotations

from app.adapters.base import Chain
from app.adapters.registry import registry
from app.agent import act
from app.agent.context import RunContext

# Known THORChain entry points. A transfer touching one is a bridge hint, not proof.
THORCHAIN_ROUTERS = {
    "0xd37bbe5744d730a1d98d8dc97c42f0ca46ad7146",  # THORChain router, Ethereum
}

SUPPORTED_DEST = {
    "ETH": Chain.ETHEREUM, "BTC": Chain.BITCOIN, "BSC": Chain.BSC,
    "BASE": Chain.BASE, "AVAX": Chain.AVALANCHE, "ARB": Chain.ARBITRUM,
    "OP": Chain.OPTIMISM, "POL": Chain.POLYGON,
}


async def run(ctx: RunContext) -> str:
    if ctx.subject is not None and ctx.subject.kind == "tx":
        ctx.note("decide", "transaction view: synthesising without address expansion")
        return "synthesize"
    if not ctx.bridge_checked and ctx.transfers:
        ctx.bridge_checked = True
        hits = [
            t for t in ctx.transfers.values()
            if t.to_addr.lower() in THORCHAIN_ROUTERS or t.from_addr.lower() in THORCHAIN_ROUTERS
        ]
        if hits:
            tx_hash = max(hits, key=lambda t: t.timestamp).tx_hash
            actions = await act.resolve_bridge(ctx, tx_hash)
            for action in actions:
                chain = SUPPORTED_DEST.get((action.dest_chain or "").upper())
                if action.dest_address and chain and registry.get(chain):
                    await act.expand_address(ctx, action.dest_address, chain.value, depth=1)

    if not ctx.transfers and not ctx.expanded:
        ctx.expanded = True
        ctx.note("decide", "no transfers on the first pass; widening once")
        return "expand"
    if ctx.coverage.get("degraded") and not ctx.transfers:
        ctx.note("decide", "adapter degraded and no data; synthesising a gap report")
        return "synthesize"
    if ctx.budget.exhausted()[0]:
        reason = ctx.budget.exhausted()[1]
        ctx.note("decide", f"budget exhausted ({reason}); synthesising")
        return "synthesize"
    return "synthesize"
