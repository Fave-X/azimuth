"""Turn adapter results into evidence + normalized transfers."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.adapters.base import AdapterResult, Direction, Transfer
from app.agent.context import RunContext
from app.agent.evidence import Evidence

MAX_EVIDENCE = 600


def fmt_amount(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _summary(t: Transfer) -> str:
    when = t.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"{when} {t.direction.value} {fmt_amount(t.amount)} {t.asset.symbol} "
            f"from {t.from_addr} to {t.to_addr} in {t.tx_hash}")


def record_overview(ctx: RunContext, result: AdapterResult, address: str) -> None:
    if not result.ok or result.data is None:
        return
    ov = result.data
    ctx.overview = ov
    balances = ", ".join(
        f"{b.asset.symbol}={fmt_amount(b.amount)}" for b in ov.token_balances
    ) or "none"
    ctx.add_evidence(Evidence(
        kind="account",
        chain=ov.chain.value,
        subject=address,
        source_name=result.source.name if result.source else "trongrid",
        source_url=result.source.url if result.source else "",
        query={"path": f"/v1/accounts/{address}"},
        payload_sha256=result.source.payload_sha256 if result.source else "",
        summary=(f"account {address} activated={ov.activated} "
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
            source_name=result.source.name if result.source else "trongrid",
            source_url=(f"https://tronscan.org/#/transaction/{t.tx_hash}"),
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
            source_name=result.source.name if result.source else "trongrid",
            source_url=f"https://tronscan.org/#/transaction/{ap.tx_hash}",
            query={"path": f"/v1/accounts/{address}/transactions", "decoder": "approve-selector"},
            payload_sha256=result.source.payload_sha256 if result.source else "",
            summary=(f"approval owner={ap.owner} spender={ap.spender} "
                     f"asset={ap.asset.symbol} amount_raw={ap.amount_raw} "
                     f"unlimited={ap.unlimited} tx={ap.tx_hash}"),
        ))


def record_tx(ctx: RunContext, result: AdapterResult, tx_hash: str) -> None:
    if not result.ok or result.data is None:
        return
    tx = result.data
    events = "; ".join(str(e.get("name")) for e in tx.events[:6]) or "no events"
    ctx.add_evidence(Evidence(
        kind="tx",
        chain=tx.chain.value,
        subject=ctx.subject.address if ctx.subject else "",
        tx_hash=tx_hash,
        block=tx.block,
        source_name=result.source.name if result.source else "trongrid",
        source_url=tx.explorer_url or f"https://tronscan.org/#/transaction/{tx_hash}",
        query={"path": f"/v1/transactions/{tx_hash}/events"},
        payload_sha256=result.source.payload_sha256 if result.source else "",
        summary=f"tx {tx_hash} block={tx.block} events=[{events}]",
    ))


def coverage_for(ctx: RunContext, adapter_results: list[tuple[str, AdapterResult]],
                 chains_checked: list[str], notes: list[str] | None = None) -> dict[str, Any]:
    unavailable: list[dict[str, str]] = []
    degraded = False
    truncated = False
    for chain, result in adapter_results:
        if not result.ok:
            degraded = True
            kind = result.error.kind if result.error else "unknown"
            unavailable.append({"chain": chain, "reason": kind})
        if result.partial:
            truncated = True
    return {
        "chains_checked": chains_checked,
        "chains_attempted": chains_checked,
        "chains_unavailable": unavailable,
        "truncated": {"transfers": truncated},
        "degraded": degraded,
        "notes": notes or [],
    }


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
