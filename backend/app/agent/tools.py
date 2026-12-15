"""Frozen tool schemas (v1) and plan validation.

There is no free-form query tool: every call is typed, so a hallucinated chain
or parameter is rejected before it can cost a request.
"""

from __future__ import annotations

from typing import Any

TOOL_SCHEMAS_V1: list[dict[str, Any]] = [
    {
        "name": "get_transfers",
        "description": "List native and token transfers for an address on one chain.",
        "parameters": {
            "type": "object",
            "properties": {
                "chain": {"type": "string", "enum": ["tron"]},
                "address": {"type": "string"},
                "symbol": {"type": ["string", "null"]},
                "limit": {"type": "integer", "minimum": 50, "maximum": 200},
                "since_days": {"type": ["integer", "null"], "minimum": 1, "maximum": 3650},
            },
            "required": ["chain", "address"],
        },
    },
    {
        "name": "get_balances",
        "description": "Current native and token balances for an address.",
        "parameters": {
            "type": "object",
            "properties": {"chain": {"type": "string", "enum": ["tron"]}, "address": {"type": "string"}},
            "required": ["chain", "address"],
        },
    },
    {
        "name": "get_transaction",
        "description": "Fetch on-chain events for a single transaction hash.",
        "parameters": {
            "type": "object",
            "properties": {"chain": {"type": "string", "enum": ["tron"]}, "tx_hash": {"type": "string"}},
            "required": ["chain", "tx_hash"],
        },
    },
    {
        "name": "get_counterparties",
        "description": "Rank counterparties by number of transfers and total value.",
        "parameters": {
            "type": "object",
            "properties": {
                "chain": {"type": "string", "enum": ["tron"]},
                "address": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
            "required": ["chain", "address"],
        },
    },
    {
        "name": "resolve_bridge",
        "description": "Resolve the far side of a cross-chain swap (THORChain Midgard).",
        "parameters": {
            "type": "object",
            "properties": {"tx_hash": {"type": "string"}},
            "required": ["tx_hash"],
        },
    },
    {
        "name": "expand_address",
        "description": "Add a counterparty address to the investigation frontier.",
        "parameters": {
            "type": "object",
            "properties": {
                "address": {"type": "string"},
                "chain": {"type": "string", "enum": ["tron"]},
            },
            "required": ["address", "chain"],
        },
    },
]

TOOL_NAMES = {t["name"] for t in TOOL_SCHEMAS_V1}
ALLOWED_SYMBOLS = {"USDT", "USDD", "TRX", "USDC"}


def validate_plan(payload: dict[str, Any]) -> dict[str, Any]:
    focus = str(payload.get("focus") or "benign_activity")
    if focus not in {"drain", "counterparty_network", "dormancy", "dormancy", "benign_activity"}:
        focus = "benign_activity"
    if focus == "dormancy":
        focus = "dormancy"
    hypotheses = payload.get("hypotheses")
    if not isinstance(hypotheses, list):
        hypotheses = []
    hypotheses = [str(h)[:240] for h in hypotheses][:3]
    try:
        window = int(payload.get("window_days") or 3650)
    except (TypeError, ValueError):
        window = 3650
    window = max(30, min(3650, window))
    try:
        pages = int(payload.get("max_pages") or 1)
    except (TypeError, ValueError):
        pages = 1
    pages = max(1, min(3, pages))
    return {
        "hypotheses": hypotheses,
        "focus": focus,
        "window_days": window,
        "max_pages": pages,
        "rationale": str(payload.get("rationale") or "")[:400],
    }


def validate_queries(payload: dict[str, Any]) -> dict[str, Any]:
    queries_in = payload.get("queries")
    queries: list[dict[str, Any]] = []
    if isinstance(queries_in, list):
        for q in queries_in[:3]:
            if not isinstance(q, dict):
                continue
            tool = str(q.get("tool") or "")
            if tool not in {"get_transfers", "get_balances", "get_counterparties"}:
                continue
            symbol = q.get("symbol")
            symbol = str(symbol).upper() if symbol else None
            if symbol and symbol not in ALLOWED_SYMBOLS:
                symbol = None
            try:
                limit = int(q.get("limit") or 200)
            except (TypeError, ValueError):
                limit = 200
            queries.append({"tool": tool, "symbol": symbol, "limit": max(50, min(200, limit))})
    stops = payload.get("stop_conditions")
    if not isinstance(stops, list):
        stops = []
    return {"queries": queries, "stop_conditions": [str(s)[:200] for s in stops][:3]}


DEFAULT_PLAN = {
    "hypotheses": ["The address shows a large single-asset outflow consistent with a sweep."],
    "focus": "drain",
    "window_days": 3650,
    "max_pages": 2,
    "rationale": "Deterministic fallback plan: widest window, largest asset first.",
}

DEFAULT_QUERIES = {
    "queries": [{"tool": "get_transfers", "symbol": "USDT", "limit": 200}],
    "stop_conditions": ["transfer list exhausted", "budget reached"],
}
