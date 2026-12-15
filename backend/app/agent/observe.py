"""Turn adapter results into evidence + normalized transfers."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.adapters.base import AdapterResult, BridgeAction, Direction, Transfer
from app.adapters.links import tx_url
from app.agent.context import RunContext
from app.agent.evidence import Evidence

MAX_EVIDENCE = 900


def fmt_amount(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _summary(t: Transfer) -> str:
    when = t.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"{when} {t.chain.value} {t.direction.value} {fmt_amount(t.amount)} {t.asset.symbol} "
            f"from {t.from_addr} to {t.to_addr} in {t.tx_hash}")


def record_overview(ctx: RunContext, result: AdapterResult, address: str) -> None:
    if not result.ok or result.data is None:
        return
    ov = result.data
    ctx.overview = ov
    ctx.overviews[ov.chain.value] = ov
    balances = ", ".join(
        f"{b.asset.symbol}={fmt_amount(b.amount)}" for b in ov.token_balances
    ) or "none"
    ctx.add_evidence(Evidence(
        kind="account",
        chain=ov.chain.value,
        subject=address,
        source_name=result.source.name if result.source else "adapter",
        source_url=result.source.url if result.source else "",
        query={"path": "account-overview", "chain": ov.chain.value},
        payload_sha256=result.source.payload_sha256 if result.source else "",
        summary=(f"account {address} on {ov.chain.value} activated={ov.activated} "
                 f"native={fmt_amount(ov.native_balance)} {ov.native_symbol} "
                 f"tokens=[{balances}]"),
    ))


def record_transfers(ctx: RunContext, result: AdapterResult, address: str,
                     query: dict[str, Any]) -> int:
    if not result.ok or result.data is None:
        return 0
    page = result.data
    added = 0
    for t in page.transfers:
        if len(ctx.evidence) >= MAX_EVIDENCE:
            ctx.warn("evidence cap reached; older transfers may be missing from the report")
            break
        if t.key in ctx.transfers and ctx.transfers[t.key].evidence_id:
            continue
        eid = ctx.add_evidence(Evidence(
            kind="transfer",
            chain=t.chain.value,
            subject=address,
            tx_hash=t.tx_hash,
            block=t.block,
            source_name=result.source.name if result.source else "adapter",
            source_url=tx_url(t.chain.value, t.tx_hash),
            query=query,
            payload_sha256=result.source.payload_sha256 if result.source else "",
            summary=_summary(t),
        ))
        t.evidence_id = eid
        ctx.add_transfer(t)
        added += 1
    return added


def record_approvals(ctx: RunContext, result: AdapterResult, address: str) -> None:
    if not result.ok or not result.data:
        return
    ctx.approvals = list(result.data)
    for ap in ctx.approvals[:50]:
        ctx.add_evidence(Evidence(
            kind="approval",
            chain=ap.asset.chain.value,
            subject=address,
            tx_hash=ap.tx_hash,
            source_name=result.source.name if result.source else "adapter",
            source_url=tx_url(ap.asset.chain.value, ap.tx_hash),
            query={"path": "approvals", "decoder": "approve-selector"},
            payload_sha256=result.source.payload_sha256 if result.source else "",
            summary=(f"approval owner={ap.owner} spender={ap.spender} "
                     f"asset={ap.asset.symbol} amount_raw={ap.amount_raw} "
                     f"unlimited={ap.unlimited} tx={ap.tx_hash}"),
        ))


def record_tx(ctx: RunContext, result: AdapterResult, tx_hash: str, chain: str) -> None:
    if not result.ok or result.data is None:
        return
    tx = result.data
    events = "; ".join(str(e.get("name")) for e in tx.events[:6]) or "no events"
    ctx.add_evidence(Evidence(
        kind="tx",
        chain=chain,
        subject=ctx.subject.address if ctx.subject else "",
        tx_hash=tx_hash,
        block=tx.block,
        source_name=result.source.name if result.source else "adapter",
        source_url=tx.explorer_url or tx_url(chain, tx_hash),
        query={"path": "tx", "chain": chain},
        payload_sha256=result.source.payload_sha256 if result.source else "",
        summary=f"tx {tx_hash} on {chain} block={tx.block} events=[{events}]",
    ))


def record_bridge_action(ctx: RunContext, action: BridgeAction, source_url: str = "",
                         payload_sha256: str = "") -> str | None:
    if not action.source_tx:
        return None
    eid = ctx.add_evidence(Evidence(
        kind="bridge_action",
        chain="thorchain",
        subject=ctx.subject.address if ctx.subject else "",
        tx_hash=action.dest_tx or action.source_tx,
        source_name="Midgard v2",
        source_url=source_url or f"https://thorchain.net/tx/{action.source_tx}",
        query={"path": "/v2/actions", "txid": action.source_tx},
        payload_sha256=payload_sha256,
        summary=(f"THORChain action status={action.status} from "
                 f"{action.source_chain or '?'} tx={action.source_tx} to "
                 f"{action.dest_chain or '?'} address={action.dest_address} "
                 f"tx={action.dest_tx}"),
    ))
    return eid


def coverage_for(ctx: RunContext, adapter_results: list[tuple[str, AdapterResult]],
                 chains_checked: list[str], notes: list[str] | None = None,
                 unsupported: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    unavailable: list[dict[str, str]] = []
    degraded = False
    truncated = False
    soft = {"plan_not_supported", "adapter_not_supported"}
    for chain, result in adapter_results:
        if not result.ok:
            kind = result.error.kind if result.error else "unknown"
            unavailable.append({"chain": chain, "reason": kind})
            if kind not in soft:
                degraded = True
        if result.partial:
            truncated = True
    for chain, reason in unsupported or []:
        unavailable.append({"chain": chain, "reason": reason})
    return {
        "chains_checked": chains_checked,
        "chains_attempted": sorted({c for c, _ in adapter_results}),
        "chains_unavailable": unavailable,
        "truncated": {"transfers": truncated},
        "degraded": degraded,
        "notes": notes or [],
    }


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
