"""Deterministic fact sheet.

Every number the report may use is computed here, from chain data. The model
receives a compact digest of this structure and nothing else numeric.

Multi-chain rules:
- flows are keyed by (chain, symbol, contract);
- a token balance is only used for `pct_of_balance` when the adapter actually
  returned balances (TRON); otherwise the share stays unknown rather than guessed;
- dormancy and counterparties aggregate across chains, with the chain named.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.adapters.base import Direction, Transfer
from app.agent.context import RunContext
from app.agent.observe import fmt_amount
from app.enrich.labels import heuristic_label

STABLES = {"USDT", "USDD", "USDC", "DAI", "TUSD"}
DUST_NATIVE = Decimal("0.001")


def _is_dust(t: Transfer) -> bool:
    if t.asset.kind.value == "trc10":
        return True
    return t.asset.kind.value == "native" and t.amount < DUST_NATIVE


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z") if dt else None


def _balance_for(ctx: RunContext, chain: str, symbol: str,
                 contract: str | None) -> Decimal | None:
    ov = ctx.overviews.get(chain)
    if ov is None:
        return None
    if symbol == ov.native_symbol:
        return ov.native_balance
    for b in ov.token_balances:
        if contract and b.asset.contract == contract:
            return b.amount
        if not contract and b.asset.symbol == symbol:
            return b.amount
    # A TRON overview lists every TRC-20 balance, so a missing token is a real
    # zero. Other adapters do not enumerate token balances, so it is unknown.
    if ov.chain.value == "tron" or ov.token_balances:
        return Decimal(0)
    return None


def _balance_usd_for(ctx: RunContext, chain: str, symbol: str,
                     contract: str | None) -> Decimal | None:
    ov = ctx.overviews.get(chain)
    if ov is None:
        return None
    if symbol == ov.native_symbol:
        return ov.native_usd_value
    for b in ov.token_balances:
        if contract and b.asset.contract == contract:
            return b.usd_value
        if not contract and b.asset.symbol == symbol:
            return b.usd_value
    return None


def _pick_largest_outflow(outs: list[Transfer]) -> Transfer | None:
    if not outs:
        return None

    priced = [t for t in outs if t.usd_value is not None]
    if len(priced) >= max(3, len(outs) // 2):
        return max(priced, key=lambda t: t.usd_value or Decimal(0))

    def priority(t: Transfer) -> int:
        if t.asset.symbol.upper() in STABLES:
            return 0
        if t.asset.kind.value == "native":
            return 1
        return 2

    # Stablecoin, then native, then other tokens; amount breaks ties inside a
    # class. Without USD pricing this is a nominal choice, not a value ranking.
    return sorted(outs, key=lambda t: (priority(t), -t.amount))[0]


def build(ctx: RunContext) -> dict[str, Any]:
    subject = ctx.subject.address if ctx.subject else ""
    transfers = ctx.sorted_transfers()
    ins = [t for t in transfers if t.direction == Direction.IN]
    outs = [t for t in transfers if t.direction == Direction.OUT]

    flows: dict[tuple[str, str, str | None], dict[str, Any]] = defaultdict(
        lambda: {"in": Decimal(0), "out": Decimal(0), "count_in": 0, "count_out": 0,
                 "usd_in": Decimal(0), "usd_out": Decimal(0), "has_usd": False})
    for t in transfers:
        if t.direction == Direction.SELF:
            continue
        row = flows[(t.chain.value, t.asset.symbol, t.asset.contract)]
        if t.direction == Direction.IN:
            row["in"] += t.amount
            row["count_in"] += 1
            if t.usd_value is not None:
                row["usd_in"] += t.usd_value
                row["has_usd"] = True
        else:
            row["out"] += t.amount
            row["count_out"] += 1
            if t.usd_value is not None:
                row["usd_out"] += t.usd_value
                row["has_usd"] = True

    flow_rows = []
    for (chain, symbol, contract), row in sorted(
            flows.items(), key=lambda kv: kv[1]["out"], reverse=True):
        has_usd = row["has_usd"]
        balance_now = _balance_for(ctx, chain, symbol, contract)
        balance_usd = _balance_usd_for(ctx, chain, symbol, contract)
        if balance_usd is None and balance_now is not None and has_usd:
            if balance_now == 0:
                balance_usd = Decimal("0.00")
            else:
                unit_price = None
                if row["in"] > 0 and row["usd_in"] > 0:
                    unit_price = row["usd_in"] / row["in"]
                elif row["out"] > 0 and row["usd_out"] > 0:
                    unit_price = row["usd_out"] / row["out"]
                if unit_price is not None:
                    balance_usd = (balance_now * unit_price).quantize(Decimal("0.01"))
        flow_rows.append({
            "chain": chain,
            "symbol": symbol,
            "contract": contract,
            "in": row["in"],
            "out": row["out"],
            "net": row["in"] - row["out"],
            "count_in": row["count_in"],
            "count_out": row["count_out"],
            "usd_in": row["usd_in"] if has_usd else None,
            "usd_out": row["usd_out"] if has_usd else None,
            "usd_net": (row["usd_in"] - row["usd_out"]) if has_usd else None,
            "usd_basis": "current" if has_usd else "none",
            "balance_now": balance_now,
            "usd_balance_now": balance_usd,
        })

    largest = _pick_largest_outflow(outs)
    largest_block: dict[str, Any] | None = None
    timing: dict[str, Any] = {"pre_topup_seconds": None, "pre_topup_tx": None,
                              "co_sweep": [], "same_counterparty_seconds": None}
    dormancy: dict[str, Any] = {"gap_days": None, "last_before": None}
    sequence: list[dict[str, Any]] = []

    if largest is not None:
        chain = largest.chain.value
        balance_now = _balance_for(ctx, chain, largest.asset.symbol, largest.asset.contract)
        pct = None
        if balance_now is not None:
            denom = balance_now + largest.amount
            pct = (largest.amount / denom * 100) if denom > 0 else None
        largest_block = {
            "tx_hash": largest.tx_hash,
            "chain": chain,
            "block": largest.block,
            "symbol": largest.asset.symbol,
            "contract": largest.asset.contract,
            "amount": largest.amount,
            "to": largest.to_addr,
            "from": largest.from_addr,
            "at": largest.timestamp,
            "pct_of_balance": pct,
            "balance_now": balance_now,
            "usd_value": largest.usd_value,
            "usd_basis": largest.usd_basis,
            "evidence_id": largest.evidence_id,
        }

        window_start = largest.timestamp.timestamp() - 120
        pre = [t for t in ins
               if t.chain.value == chain and t.asset.kind.value == "native"
               and window_start <= t.timestamp.timestamp() < largest.timestamp.timestamp()]
        if pre:
            top = max(pre, key=lambda t: t.timestamp)
            timing["pre_topup_seconds"] = int(
                largest.timestamp.timestamp() - top.timestamp.timestamp())
            timing["pre_topup_tx"] = top.tx_hash
            timing["pre_topup_amount"] = top.amount
            timing["pre_topup_from"] = top.from_addr

        sweep = [t for t in outs
                 if t.chain.value == chain and t.to_addr == largest.to_addr
                 and t.key != largest.key
                 and abs(t.timestamp.timestamp() - largest.timestamp.timestamp()) <= 60]
        timing["co_sweep"] = [{
            "tx_hash": t.tx_hash, "chain": t.chain.value, "symbol": t.asset.symbol,
            "amount": t.amount, "at": t.timestamp, "seconds": int(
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
                        "last_before_chain": last_before.chain.value,
                        "ignores_dust": True}

        near = [t for t in transfers
                if t.chain.value == chain
                and abs(t.timestamp.timestamp() - largest.timestamp.timestamp()) <= 600
                and t.key != largest.key]
        for t in sorted(near, key=lambda x: x.timestamp)[:8]:
            sequence.append({
                "rel_seconds": int(t.timestamp.timestamp() - largest.timestamp.timestamp()),
                "direction": t.direction.value,
                "amount": t.amount,
                "symbol": t.asset.symbol,
                "tx_hash": t.tx_hash,
            })

    counterparties: dict[tuple[str, str], dict[str, Any]] = {}
    for t in transfers:
        other = t.to_addr if t.direction == Direction.OUT else t.from_addr
        if t.direction == Direction.SELF or other == subject:
            continue
        key = (t.chain.value, other)
        row = counterparties.setdefault(key, {
            "address": other, "chain": t.chain.value, "count": 0,
            "in_count": 0, "out_count": 0,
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
            "chain": row["chain"],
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

    # Largest inbound per chain: the evidence anchors a cross-chain report.
    per_chain_in: dict[str, Transfer] = {}
    for t in ins:
        current = per_chain_in.get(t.chain.value)
        if current is None or t.amount > current.amount:
            per_chain_in[t.chain.value] = t
    top_inflows = [{
        "chain": t.chain.value,
        "tx_hash": t.tx_hash,
        "amount": t.amount,
        "symbol": t.asset.symbol,
        "from": t.from_addr,
        "at": t.timestamp,
        "evidence_id": t.evidence_id,
    } for t in sorted(per_chain_in.values(), key=lambda x: x.amount, reverse=True)[:5]]

    gaps = list(ctx.coverage.get("notes") or [])
    if not ctx.coverage.get("chains_checked"):
        gaps.append("no chain was queried")
    if ctx.coverage.get("truncated", {}).get("transfers"):
        gaps.append("transfer list truncated at the page cap")
    for row in ctx.coverage.get("chains_unavailable", []):
        if row.get("reason") == "adapter_not_supported":
            gaps.append(f"{row['chain']} is referenced but not integrated in this build")

    facts = {
        "subject": {
            "address": subject,
            "chain": ctx.subject.chain if ctx.subject else "unknown",
            "family": ctx.subject.family if ctx.subject else "unknown",
            "activated": bool(ctx.overview.activated) if ctx.overview else None,
            "created_at": ctx.overview.created_at if ctx.overview else None,
            "native_balance": ctx.overview.native_balance if ctx.overview else Decimal(0),
            "native_symbol": ctx.overview.native_symbol if ctx.overview else "?",
        },
        "coverage": ctx.coverage,
        "counts": {
            "transfers": len(transfers),
            "in": len(ins),
            "out": len(outs),
            "unique_counterparties": len(counterparties),
            "assets": len(flows),
            "chains_active": len({t.chain.value for t in transfers}),
        },
        "activity": {
            "first": transfers[0].timestamp if transfers else None,
            "last": transfers[-1].timestamp if transfers else None,
        },
        "flows": flow_rows,
        "largest_outflow": largest_block,
        "top_inflows": top_inflows,
        "tx": ctx.tx_info,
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
        "frontier": list(ctx.frontier.values()),
        "gaps": gaps,
    }
    facts["labels"] = [label.to_dict() for label in ctx.labels.values()]
    if not any(row.get("address") == subject for row in facts["labels"]):
        heuristic = heuristic_label(facts["counts"]["unique_counterparties"],
                                    facts["counts"]["transfers"])
        if heuristic is not None:
            facts["labels"].append(heuristic.to_dict())
    return facts


def render_digest(facts: dict[str, Any]) -> str:
    """Compact, typed lines. ~1-3 KB, replaces raw JSON in the prompt."""
    lines: list[str] = []
    s = facts["subject"]
    created = _iso(s.get("created_at")) or "unknown"
    lines.append(
        f"SUBJECT chain={s['chain']} family={s.get('family')} address={s['address']} "
        f"activated={s['activated']} created_at={created} "
        f"native_balance={fmt_amount(s['native_balance'])} {s['native_symbol']}")

    cov = facts["coverage"]
    unavailable = ",".join(
        u["chain"] + ":" + u["reason"] for u in cov.get("chains_unavailable", [])) or "none"
    lines.append(
        f"COVERAGE checked={','.join(cov.get('chains_checked') or []) or 'none'} "
        f"unavailable={unavailable} degraded={cov.get('degraded')} "
        f"truncated={cov.get('truncated', {}).get('transfers')}")

    act = facts["activity"]
    lines.append(f"ACTIVITY first={_iso(act['first'])} last={_iso(act['last'])}")

    c = facts["counts"]
    lines.append(
        f"COUNTS transfers={c['transfers']} in={c['in']} out={c['out']} "
        f"unique_counterparties={c['unique_counterparties']} assets={c['assets']} "
        f"chains_active={c['chains_active']}")

    for row in (facts.get("labels") or [])[:6]:
        lines.append(
            f"LABEL chain={row.get('chain')} address={row.get('address')} "
            f"label={row.get('label')} class={row.get('class')} source={row.get('source')}")

    tx = facts.get("tx")
    if tx:
        value = fmt_amount(tx["value"]) if tx.get("value") is not None else "unknown"
        lines.append(
            f"TX hash={tx['hash']} chain={tx['chain']} block={tx.get('block')} "
            f"at={_iso(tx.get('timestamp'))} from={tx.get('from')} to={tx.get('to')} "
            f"value={value} {tx.get('symbol') or ''} success={tx.get('success')} "
            f"evidence={tx.get('evidence_id')}")

    for f in facts["flows"][:8]:
        balance = "unknown" if f["balance_now"] is None else fmt_amount(f["balance_now"])
        usd = ""
        if f.get("usd_out") is not None:
            usd = (
                f" usd_out={f['usd_out']:.2f} usd_in={(f.get('usd_in') or 0):.2f}"
                f" usd_net={(f.get('usd_net') or 0):.2f}"
            )
        if f.get("usd_balance_now") is not None:
            usd += f" usd_balance_now={f['usd_balance_now']:.2f}"
        lines.append(
            f"FLOW chain={f['chain']} {f['symbol']} in={fmt_amount(f['in'])} "
            f"out={fmt_amount(f['out'])} net={fmt_amount(f['net'])} "
            f"count_in={f['count_in']} count_out={f['count_out']} balance_now={balance}{usd}")

    lo = facts["largest_outflow"]
    if lo:
        pct = f"{lo['pct_of_balance']:.2f}" if lo["pct_of_balance"] is not None else "unknown"
        balance = "unknown" if lo["balance_now"] is None else fmt_amount(lo["balance_now"])
        usd = f" usd={lo['usd_value']:.2f}" if lo.get("usd_value") is not None else ""
        lines.append(
            f"LARGEST_OUTFLOW chain={lo['chain']} amount={fmt_amount(lo['amount'])} {lo['symbol']} "
            f"to={lo['to']} at={_iso(lo['at'])} block={lo['block']} "
            f"share_of_balance_pct={pct} balance_now={balance}{usd} "
            f"tx={lo['tx_hash']} evidence={lo['evidence_id']}")

    t = facts["timing"]
    for inflow in (facts.get("top_inflows") or [])[:4]:
        lines.append(
            f"TOP_INFLOW chain={inflow['chain']} amount={fmt_amount(inflow['amount'])} "
            f"{inflow['symbol']} from={inflow['from']} at={_iso(inflow['at'])} "
            f"tx={inflow['tx_hash']} evidence={inflow['evidence_id']}")
    if t["pre_topup_seconds"] is not None:        lines.append(
            f"PRE_TOPUP seconds_before={t['pre_topup_seconds']} "
            f"amount={fmt_amount(t.get('pre_topup_amount', Decimal(0)))} native "
            f"from={t.get('pre_topup_from')} tx={t['pre_topup_tx']}")
    else:
        lines.append("PRE_TOPUP none_within_120s")
    for cs in t["co_sweep"][:3]:
        lines.append(
            f"CO_SWEEP chain={cs['chain']} amount={fmt_amount(cs['amount'])} {cs['symbol']} "
            f"seconds_from_largest={cs['seconds']} tx={cs['tx_hash']}")
    if not t["co_sweep"]:
        lines.append("CO_SWEEP none")

    d = facts["dormancy"]
    if d["gap_days"] is not None:
        lines.append(
            f"DORMANCY gap_days={d['gap_days']:.1f} last_before={_iso(d['last_before'])} "
            f"chain={d.get('last_before_chain')} tx={d.get('last_before_tx')}")
    else:
        lines.append("DORMANCY no_prior_activity")

    if facts.get("sequence"):
        lines.append("SEQUENCE offsets in seconds relative to the largest outflow "
                     "(negative = before, positive = after):")
        for row in facts["sequence"]:
            lines.append(
                f"  {row['rel_seconds']:+d}s {row['direction'].upper()} "
                f"{fmt_amount(row['amount'])} {row['symbol']} tx={row['tx_hash']}")

    for cp in facts["counterparties"][:6]:
        totals = ",".join(f"{k}={fmt_amount(v)}" for k, v in cp["totals"].items())
        lines.append(
            f"COUNTERPARTY chain={cp['chain']} address={cp['address']} count={cp['count']} "
            f"in={cp['in_count']} out={cp['out_count']} totals={totals} "
            f"first={_iso(cp['first_seen'])} last={_iso(cp['last_seen'])}")

    a = facts["approvals"]
    lines.append(f"APPROVALS count={a['count']} unlimited={a['unlimited']}")
    for node in (facts.get("frontier") or [])[:5]:
        lines.append(
            f"FRONTIER chain={node['chain']} address={node['address']} depth={node['depth']} "
            f"transfers={node['count']}")
    dust = facts["dust"]
    lines.append(f"DUST tiny_native_in={dust['tiny_native_in']} trc10_in={dust['trc10_in']}")
    verdict = facts.get("verdict")
    if verdict:
        fired = ",".join(row["id"] for row in verdict.get("fired", [])) or "none"
        lines.append(f"RISK score={verdict.get('score')} band={verdict.get('band')} "
                     f"fired={fired} confidence={verdict.get('confidence')}")
    lines.append("GAPS " + "; ".join(facts["gaps"][:8]))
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
