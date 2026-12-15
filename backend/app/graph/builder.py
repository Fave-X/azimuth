"""Graph and timeline projections of collected evidence."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC
from typing import Any

from app.adapters.base import Direction, Transfer
from app.agent.observe import fmt_amount

STABLE_SYMBOLS = {"USDT", "USDD", "USDC", "DAI", "TUSD"}


def _asset_priority(t: Transfer) -> int:
    """Stablecoins first, then native, then other tokens. TRC-10 spam is excluded."""
    if t.asset.symbol.upper() in STABLE_SYMBOLS:
        return 0
    if t.asset.kind.value == "native":
        return 1
    return 2


def build_graph(subject: str, transfers: list[Transfer], limit: int = 14) -> dict[str, Any]:
    totals: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "amount": 0.0, "tx": []})
    for t in transfers:
        if t.direction == Direction.SELF:
            continue
        src, dst = t.from_addr, t.to_addr
        key = (src, dst, t.asset.symbol)
        row = totals[key]
        row["count"] += 1
        row["amount"] += float(t.amount)
        if len(row["tx"]) < 5:
            row["tx"].append({"tx_hash": t.tx_hash, "evidence_id": t.evidence_id})

    ranked = sorted(totals.items(), key=lambda kv: kv[1]["amount"], reverse=True)[:limit]
    nodes: dict[str, dict[str, Any]] = {
        subject: {"id": subject, "hop": 0, "kind": "subject", "label": "subject"},
    }
    edges: list[dict[str, Any]] = []
    for (src, dst, symbol), row in ranked:
        for addr in (src, dst):
            if addr not in nodes:
                nodes[addr] = {"id": addr, "hop": 1, "kind": "counterparty", "label": "counterparty"}
        edges.append({
            "from": src, "to": dst, "symbol": symbol,
            "count": row["count"], "amount": row["amount"],
            "tx_hashes": [x["tx_hash"] for x in row["tx"]],
            "evidence_ids": [x["evidence_id"] for x in row["tx"]],
        })
    return {"nodes": list(nodes.values()), "edges": edges}


def build_timeline(transfers: list[Transfer]) -> dict[str, Any]:
    meaningful = [t for t in transfers if t.asset.kind.value != "trc10"]
    if not meaningful:
        return {"symbol": None, "buckets": []}
    by_symbol: dict[str, float] = defaultdict(float)
    for t in meaningful:
        if t.direction == Direction.OUT:
            by_symbol[t.asset.symbol] += float(t.amount)
    if by_symbol:
        stable = {s: v for s, v in by_symbol.items() if s.upper() in STABLE_SYMBOLS}
        pool = stable or by_symbol
        symbol = max(pool, key=pool.get)
    else:
        symbol = meaningful[-1].asset.symbol

    buckets: dict[str, dict[str, Any]] = {}
    for t in meaningful:
        if t.asset.symbol != symbol:
            continue
        day = t.timestamp.astimezone(UTC).strftime("%Y-%m-%d")
        row = buckets.setdefault(day, {"date": day, "in": 0.0, "out": 0.0, "count": 0})
        row["count"] += 1
        if t.direction == Direction.IN:
            row["in"] += float(t.amount)
        elif t.direction == Direction.OUT:
            row["out"] += float(t.amount)
    return {"symbol": symbol, "buckets": [buckets[k] for k in sorted(buckets)]}


def describe_flow(transfers: list[Transfer]) -> list[dict[str, Any]]:
    meaningful = [t for t in transfers if t.asset.kind.value != "trc10"]
    ranked = sorted(meaningful, key=lambda t: (_asset_priority(t), -float(t.amount)))[:8]
    rows = []
    for t in ranked:
        rows.append({
            "direction": t.direction.value,
            "symbol": t.asset.symbol,
            "amount": float(t.amount),
            "amount_text": fmt_amount(t.amount),
            "counterparty": t.to_addr if t.direction == Direction.OUT else t.from_addr,
            "at": t.timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "tx_hash": t.tx_hash,
            "evidence_id": t.evidence_id,
        })
    return rows
