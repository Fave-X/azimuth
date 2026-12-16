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


def _label_for(labels_map: dict[tuple[str, str], Any] | None, chain: str,
               address: str) -> tuple[str, str, str]:
    if not labels_map:
        return "counterparty", "counterparty", ""
    norm = address.lower() if chain in {"ethereum", "bsc", "base", "arbitrum", "optimism",
                                        "polygon", "avalanche"} else address
    label = labels_map.get((chain, norm))
    if label is None:
        return "counterparty", "counterparty", ""
    return (getattr(label, "label", "counterparty"),
            getattr(label, "cls", "counterparty"),
            getattr(label, "source", ""))


def build_graph(subject: str, transfers: list[Transfer],
                labels_map: dict[tuple[str, str], Any] | None = None,
                limit: int = 18) -> dict[str, Any]:
    totals: dict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "amount": 0.0, "usd": 0.0, "has_usd": False, "tx": [],
                 "priority": 9})
    for t in transfers:
        if t.direction == Direction.SELF or t.asset.kind.value == "trc10":
            continue
        key = (t.from_addr, t.to_addr, t.asset.symbol, t.chain.value)
        row = totals[key]
        row["count"] += 1
        row["amount"] += float(t.amount)
        row["priority"] = min(row["priority"], _asset_priority(t))
        if t.usd_value is not None:
            row["usd"] += float(t.usd_value)
            row["has_usd"] = True
        if len(row["tx"]) < 5:
            row["tx"].append({"tx_hash": t.tx_hash, "evidence_id": t.evidence_id})

    ranked = sorted(
        totals.items(),
        key=lambda kv: (
            1 if kv[1]["has_usd"] else 0,
            kv[1]["usd"] if kv[1]["has_usd"] else 0.0,
            -kv[1]["priority"],
            kv[1]["amount"],
        ),
        reverse=True,
    )[:limit]
    nodes: dict[str, dict[str, Any]] = {}
    subject_label, subject_class, subject_source = "subject", "subject", ""
    if labels_map:
        for (_chain, address), label in labels_map.items():
            if address.lower() == subject.lower():
                subject_label = getattr(label, "label", "subject")
                subject_class = getattr(label, "cls", "subject")
                subject_source = getattr(label, "source", "")
                break
    nodes[subject] = {"id": subject, "address": subject, "hop": 0, "kind": "subject",
                      "label": subject_label, "label_class": subject_class,
                      "label_source": subject_source, "chain": ""}

    edges: list[dict[str, Any]] = []
    for (src, dst, symbol, chain), row in ranked:
        for address in (src, dst):
            if address in nodes:
                continue
            label, cls, source = _label_for(labels_map, chain, address)
            nodes[address] = {"id": address, "address": address, "hop": 1,
                              "kind": "counterparty", "label": label,
                              "label_class": cls, "label_source": source, "chain": chain}
        edges.append({
            "from": src, "to": dst, "symbol": symbol, "chain": chain,
            "count": row["count"], "amount": row["amount"],
            "usd_value": row["usd"] if row["has_usd"] else None,
            "usd_basis": "current" if row["has_usd"] else "none",
            "tx_hashes": [x["tx_hash"] for x in row["tx"]],
            "evidence_ids": [x["evidence_id"] for x in row["tx"]],
        })
    return {"nodes": list(nodes.values()), "edges": edges}


def build_timeline(transfers: list[Transfer]) -> dict[str, Any]:
    meaningful = [t for t in transfers if t.asset.kind.value != "trc10"]
    if not meaningful:
        return {"symbol": None, "basis": "none", "buckets": []}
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
    has_usd = False
    for t in meaningful:
        day = t.timestamp.astimezone(UTC).strftime("%Y-%m-%d")
        row = buckets.setdefault(day, {"date": day, "in": 0.0, "out": 0.0,
                                       "usd_in": 0.0, "usd_out": 0.0, "count": 0})
        row["count"] += 1
        if t.direction == Direction.IN:
            row["in"] += float(t.amount)
            if t.usd_value is not None:
                row["usd_in"] += float(t.usd_value)
                has_usd = True
        elif t.direction == Direction.OUT:
            row["out"] += float(t.amount)
            if t.usd_value is not None:
                row["usd_out"] += float(t.usd_value)
                has_usd = True
    return {"symbol": symbol, "basis": "current" if has_usd else "none",
            "buckets": [buckets[k] for k in sorted(buckets)]}


def describe_flow(transfers: list[Transfer]) -> list[dict[str, Any]]:
    meaningful = [t for t in transfers if t.asset.kind.value != "trc10"]
    ranked = sorted(meaningful, key=lambda t: (_asset_priority(t), -float(t.amount)))[:8]
    rows = []
    for t in ranked:
        rows.append({
            "direction": t.direction.value,
            "chain": t.chain.value,
            "symbol": t.asset.symbol,
            "amount": float(t.amount),
            "amount_text": fmt_amount(t.amount),
            "usd_value": float(t.usd_value) if t.usd_value is not None else None,
            "usd_basis": t.usd_basis,
            "counterparty": t.to_addr if t.direction == Direction.OUT else t.from_addr,
            "at": t.timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "tx_hash": t.tx_hash,
            "evidence_id": t.evidence_id,
        })
    return rows
