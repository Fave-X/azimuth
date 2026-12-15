"""Deterministic fact sheet.

Every number the report may use is computed here, from chain data. The model
receives a compact digest of this structure and nothing else numeric.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.adapters.base import Direction, Transfer
from app.agent.context import RunContext
from app.agent.observe import fmt_amount

STABLES = {"USDT", "USDD", "USDC", "DAI", "TUSD"}
DUST_NATIVE = Decimal("0.001")


def _is_dust(t: Transfer) -> bool:
    if t.asset.kind.value == "trc10":
        return True
    return t.asset.kind.value == "native" and t.amount < DUST_NATIVE


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z") if dt else None


def _balance_for(ctx: RunContext, symbol: str, contract: str | None) -> Decimal:
    if ctx.overview is None:
        return Decimal(0)
    if symbol == ctx.overview.native_symbol:
        return ctx.overview.native_balance
    for b in ctx.overview.token_balances:
        if contract and b.asset.contract == contract:
            return b.amount
        if b.asset.symbol == symbol:
            return b.amount
    return Decimal(0)


def _pick_largest_outflow(outs: list[Transfer]) -> Transfer | None:
    if not outs:
        return None
    stable = [t for t in outs if t.asset.symbol.upper() in STABLES]
    pool = stable or outs
    return max(pool, key=lambda t: t.amount)


def build(ctx: RunContext) -> dict[str, Any]:
    subject = ctx.subject.address if ctx.subject else ""
    transfers = ctx.sorted_transfers()
    ins = [t for t in transfers if t.direction == Direction.IN]
    outs = [t for t in transfers if t.direction == Direction.OUT]

    flows: dict[tuple[str, str | None], dict[str, Any]] = defaultdict(
        lambda: {"in": Decimal(0), "out": Decimal(0), "count_in": 0, "count_out": 0})
    for t in transfers:
        if t.direction == Direction.SELF:
            continue
        key = (t.asset.symbol, t.asset.contract)
        row = flows[key]
        if t.direction == Direction.IN:
            row["in"] += t.amount
            row["count_in"] += 1
        else:
            row["out"] += t.amount
            row["count_out"] += 1

    flow_rows = []
    for (symbol, contract), row in sorted(flows.items(), key=lambda kv: kv[1]["out"], reverse=True):
        flow_rows.append({
            "symbol": symbol,
            "contract": contract,
            "in": row["in"],
            "out": row["out"],
            "net": row["in"] - row["out"],
            "count_in": row["count_in"],
            "count_out": row["count_out"],
            "balance_now": _balance_for(ctx, symbol, contract),
        })

    largest = _pick_largest_outflow(outs)
    largest_block: dict[str, Any] | None = None
    timing: dict[str, Any] = {"pre_topup_seconds": None, "pre_topup_tx": None,
                              "co_sweep": [], "same_counterparty_seconds": None}
    dormancy: dict[str, Any] = {"gap_days": None, "last_before": None}

    if largest is not None:
        balance_now = _balance_for(ctx, largest.asset.symbol, largest.asset.contract)
        denom = balance_now + largest.amount
        pct = (largest.amount / denom * 100) if denom > 0 else None
        largest_block = {
            "tx_hash": largest.tx_hash,
            "block": largest.block,
            "symbol": largest.asset.symbol,
            "contract": largest.asset.contract,
            "amount": largest.amount,
            "to": largest.to_addr,
            "from": largest.from_addr,
            "at": largest.timestamp,
            "pct_of_balance": pct,
            "balance_now": balance_now,
            "evidence_id": largest.evidence_id,
        }

        window_start = largest.timestamp.timestamp() - 120
        pre = [t for t in ins
               if t.asset.kind.value == "native"
               and window_start <= t.timestamp.timestamp() < largest.timestamp.timestamp()]
        if pre:
            top = max(pre, key=lambda t: t.timestamp)
            timing["pre_topup_seconds"] = int(
                largest.timestamp.timestamp() - top.timestamp.timestamp())
            timing["pre_topup_tx"] = top.tx_hash
            timing["pre_topup_amount"] = top.amount
            timing["pre_topup_from"] = top.from_addr

        sweep = [t for t in outs
                 if t.to_addr == largest.to_addr and t.key != largest.key
                 and abs(t.timestamp.timestamp() - largest.timestamp.timestamp()) <= 60]
        timing["co_sweep"] = [{
            "tx_hash": t.tx_hash, "symbol": t.asset.symbol, "amount": t.amount,
            "at": t.timestamp, "seconds": int(
                t.timestamp.timestamp() - largest.timestamp.timestamp()),
        } for t in sweep]

        prior = [t for t in transfers if t.timestamp < largest.timestamp
                 and abs(t.timestamp.timestamp() - largest.timestamp.timestamp()) > 60
                 and not _is_dust(t)]
        if prior:
            last_before = max(prior, key=lambda t: t.timestamp)
            gap = (largest.timestamp - last_before.timestamp).total_seconds() / 86400
            dormancy = {"gap_days": gap, "last_before": last_before.timestamp,
                        "last_before_tx": last_before.tx_hash,
                        "ignores_dust": True}

    counterparties: dict[str, dict[str, Any]] = {}
    for t in transfers:
        other = t.to_addr if t.direction == Direction.OUT else t.from_addr
        if t.direction == Direction.SELF or other == subject:
            continue
        row = counterparties.setdefault(other, {
            "address": other, "count": 0, "in_count": 0, "out_count": 0,
            "totals": defaultdict(lambda: Decimal(0)),
            "first_seen": t.timestamp, "last_seen": t.timestamp,
        })
        row["count"] += 1
        if t.direction == Direction.IN:
            row["in_count"] += 1
        else:
            row["out_count"] += 1
        row["totals"][t.asset.symbol] += t.amount
        row["first_seen"] = min(row["first_seen"], t.timestamp)
        row["last_seen"] = max(row["last_seen"], t.timestamp)

    cp_rows = []
    for row in sorted(counterparties.values(), key=lambda r: r["count"], reverse=True)[:12]:
        cp_rows.append({
            "address": row["address"],
            "count": row["count"],
            "in_count": row["in_count"],
            "out_count": row["out_count"],
            "totals": dict(row["totals"]),
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
        })

    dust_native = [t for t in ins
                   if t.asset.kind.value == "native" and t.amount < DUST_NATIVE]
    dust_trc10 = [t for t in ins if t.asset.kind.value == "trc10"]

    sequence: list[dict[str, Any]] = []
    if largest is not None:
        near = [t for t in transfers
                if abs(t.timestamp.timestamp() - largest.timestamp.timestamp()) <= 600
                and t.key != largest.key]
        for t in sorted(near, key=lambda x: x.timestamp)[:8]:
            sequence.append({
                "rel_seconds": int(t.timestamp.timestamp() - largest.timestamp.timestamp()),
                "direction": t.direction.value,
                "amount": t.amount,
                "symbol": t.asset.symbol,
                "tx_hash": t.tx_hash,
            })

    gaps = list(ctx.coverage.get("notes") or [])
    if not ctx.coverage.get("chains_checked"):
        gaps.append("no chain was queried")
    if ctx.coverage.get("truncated", {}).get("transfers"):
        gaps.append("transfer list truncated at the page cap")
    gaps.append("sanctions screening not enabled in this build")
    gaps.append("USD pricing not enabled in this build")

    facts = {
        "subject": {
            "address": subject,
            "chain": "tron",
            "activated": bool(ctx.overview.activated) if ctx.overview else None,
            "created_at": ctx.overview.created_at if ctx.overview else None,
            "native_balance": ctx.overview.native_balance if ctx.overview else Decimal(0),
            "native_symbol": ctx.overview.native_symbol if ctx.overview else "TRX",
        },
        "coverage": ctx.coverage,
        "counts": {
            "transfers": len(transfers),
            "in": len(ins),
            "out": len(outs),
            "unique_counterparties": len(counterparties),
            "assets": len(flows),
        },
        "activity": {
            "first": transfers[0].timestamp if transfers else None,
            "last": transfers[-1].timestamp if transfers else None,
        },
        "flows": flow_rows,
        "largest_outflow": largest_block,
        "timing": timing,
        "sequence": sequence,
        "dormancy": dormancy,
        "counterparties": cp_rows,
        "approvals": {
            "count": len(ctx.approvals),
            "unlimited": sum(1 for a in ctx.approvals if a.unlimited),
            "spenders": sorted({a.spender for a in ctx.approvals})[:10],
        },
        "dust": {"tiny_native_in": len(dust_native), "trc10_in": len(dust_trc10)},
        "gaps": gaps,
    }
    return facts


def render_digest(facts: dict[str, Any]) -> str:
    """Compact, typed lines. ~1-2 KB, replaces raw JSON in the prompt."""
    lines: list[str] = []
    s = facts["subject"]
    created = _iso(s.get("created_at")) or "unknown"
    lines.append(
        f"SUBJECT chain={s['chain']} address={s['address']} activated={s['activated']} "
        f"created_at={created} native_balance={fmt_amount(s['native_balance'])} {s['native_symbol']}")

    cov = facts["coverage"]
    unavailable = ",".join(u["chain"] + ":" + u["reason"] for u in cov.get("chains_unavailable", [])) or "none"
    lines.append(
        f"COVERAGE checked={','.join(cov.get('chains_checked') or []) or 'none'} "
        f"unavailable={unavailable} degraded={cov.get('degraded')} "
        f"truncated={cov.get('truncated', {}).get('transfers')}")

    act = facts["activity"]
    lines.append(f"ACTIVITY first={_iso(act['first'])} last={_iso(act['last'])}")

    c = facts["counts"]
    lines.append(
        f"COUNTS transfers={c['transfers']} in={c['in']} out={c['out']} "
        f"unique_counterparties={c['unique_counterparties']} assets={c['assets']}")

    for f in facts["flows"][:6]:
        lines.append(
            f"FLOW {f['symbol']} in={fmt_amount(f['in'])} out={fmt_amount(f['out'])} "
            f"net={fmt_amount(f['net'])} count_in={f['count_in']} count_out={f['count_out']} "
            f"balance_now={fmt_amount(f['balance_now'])}")

    lo = facts["largest_outflow"]
    if lo:
        pct = f"{lo['pct_of_balance']:.2f}" if lo["pct_of_balance"] is not None else "unknown"
        lines.append(
            f"LARGEST_OUTFLOW amount={fmt_amount(lo['amount'])} {lo['symbol']} "
            f"to={lo['to']} at={_iso(lo['at'])} block={lo['block']} "
            f"pct_of_balance={pct} balance_now={fmt_amount(lo['balance_now'])} "
            f"tx={lo['tx_hash']} evidence={lo['evidence_id']}")

    t = facts["timing"]
    if t["pre_topup_seconds"] is not None:
        lines.append(
            f"PRE_TOPUP seconds_before={t['pre_topup_seconds']} "
            f"amount={fmt_amount(t.get('pre_topup_amount', Decimal(0)))} TRX "
            f"from={t.get('pre_topup_from')} tx={t['pre_topup_tx']}")
    else:
        lines.append("PRE_TOPUP none_within_120s")
    for cs in t["co_sweep"][:3]:
        lines.append(
            f"CO_SWEEP amount={fmt_amount(cs['amount'])} {cs['symbol']} "
            f"seconds_from_largest={cs['seconds']} tx={cs['tx_hash']}")
    if not t["co_sweep"]:
        lines.append("CO_SWEEP none")

    d = facts["dormancy"]
    if d["gap_days"] is not None:
        lines.append(
            f"DORMANCY gap_days={d['gap_days']:.1f} last_before={_iso(d['last_before'])} "
            f"tx={d.get('last_before_tx')}")
    else:
        lines.append("DORMANCY no_prior_activity")

    if facts.get("sequence"):
        lines.append("SEQUENCE offsets in seconds relative to the largest outflow "
                     "(negative = before, positive = after):")
        for row in facts["sequence"]:
            lines.append(
                f"  {row['rel_seconds']:+d}s {row['direction'].upper()} "
                f"{fmt_amount(row['amount'])} {row['symbol']} tx={row['tx_hash']}")

    for cp in facts["counterparties"][:5]:
        totals = ",".join(f"{k}={fmt_amount(v)}" for k, v in cp["totals"].items())
        lines.append(
            f"COUNTERPARTY address={cp['address']} count={cp['count']} "
            f"in={cp['in_count']} out={cp['out_count']} totals={totals} "
            f"first={_iso(cp['first_seen'])} last={_iso(cp['last_seen'])}")

    a = facts["approvals"]
    lines.append(f"APPROVALS count={a['count']} unlimited={a['unlimited']}")
    dust = facts["dust"]
    lines.append(f"DUST tiny_native_in={dust['tiny_native_in']} trc10_in={dust['trc10_in']}")
    lines.append("GAPS " + "; ".join(facts["gaps"][:6]))
    return "\n".join(lines)


def to_jsonable(value: Any) -> Any:
    """Recursively convert Decimal/datetime for JSON transport."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value
