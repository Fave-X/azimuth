"""Routing telemetry: one entry per model call, rendered live in the UI."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.nexus.pricing import estimate_cost


@dataclass(slots=True)
class RoutingLogEntry:
    turn: int
    task: str
    lane_requested: str
    model_served: str
    prompt_fingerprint: str
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cached: int | None = None
    cache_status: str = "unknown"          # provider_reported | unknown
    latency_ms: int = 0
    ttft_ms: int | None = None
    cost_usd_est: Decimal | None = None
    request_id: str | None = None
    fallback: str | None = None
    error: str | None = None
    at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if isinstance(data.get("cost_usd_est"), Decimal):
            data["cost_usd_est"] = float(data["cost_usd_est"])
        return data


def build_entry(
    *,
    turn: int,
    task: str,
    lane_requested: str,
    model_served: str,
    prompt_fingerprint: str,
    tokens_in: int,
    tokens_out: int,
    tokens_cached: int | None,
    latency_ms: int,
    request_id: str | None,
    fallback: str | None = None,
    error: str | None = None,
) -> RoutingLogEntry:
    cache_status = "provider_reported" if tokens_cached is not None else "unknown"
    return RoutingLogEntry(
        turn=turn,
        task=task,
        lane_requested=lane_requested,
        model_served=model_served or "unknown",
        prompt_fingerprint=prompt_fingerprint,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        tokens_cached=tokens_cached,
        cache_status=cache_status,
        latency_ms=latency_ms,
        cost_usd_est=estimate_cost(model_served, tokens_in, tokens_out, tokens_cached),
        request_id=request_id,
        fallback=fallback,
        error=error,
    )


def fingerprint(system_prompt: str, tool_schemas: Any) -> str:
    blob = system_prompt + json.dumps(tool_schemas, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def summarise(entries: list[RoutingLogEntry]) -> dict[str, Any]:
    models = sorted({e.model_served for e in entries if e.model_served})
    reported = [e for e in entries if e.tokens_cached is not None and e.tokens_in > 0]
    cached_ratio = (
        sum(e.tokens_cached or 0 for e in reported) / sum(e.tokens_in for e in reported)
        if reported else None
    )
    costs = [e.cost_usd_est for e in entries if e.cost_usd_est is not None]
    return {
        "turns": len(entries),
        "models_used": models,
        "model_switches": sum(1 for a, b in zip(models, models[1:]) if a != b),
        "cached_input_ratio": round(cached_ratio, 4) if cached_ratio is not None else None,
        "cost_usd_est": float(sum(costs)) if costs else None,
        "cost_basis": "estimated" if costs else "unavailable",
        "measured": ["latency_ms", "tokens_in", "tokens_out", "model_served"],
    }
