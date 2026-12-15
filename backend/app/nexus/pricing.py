"""Price table and cost estimation.

Prices are per 1M tokens, verified against
https://docs.fireworks.ai/serverless/pricing on 2026-12-15.
Unknown served models return None -- we never guess a price.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

PRICING_SOURCE = "https://docs.fireworks.ai/serverless/pricing"
VERIFIED_ON = "2026-12-15"


@dataclass(frozen=True, slots=True)
class ModelPrice:
    input: Decimal
    cached_input: Decimal
    output: Decimal
    label: str


def _p(inp: str, cached: str, out: str, label: str) -> ModelPrice:
    return ModelPrice(Decimal(inp), Decimal(cached), Decimal(out), label)


# Verified 2026-12-15. Standard serverless rates unless noted.
PRICES: dict[str, ModelPrice] = {
    "deepseek-v4p1-flash-1017-ultrafast": _p("1.20", "0.024", "4.80", "DeepSeek V4.1 Flash 1017 Ultra-fast"),
    "deepseek-v4p1-flash-1017": _p("0.30", "0.006", "1.20", "DeepSeek V4.1 Flash 1017"),
    "deepseek-v4p1-flash": _p("0.30", "0.006", "1.20", "DeepSeek V4.1 Flash"),
    "glm-5p3-flash": _p("0.15", "0.03", "0.50", "GLM 5.3 Flash"),
    "glm-5p3": _p("1.40", "0.26", "4.40", "GLM 5.3"),
    "kimi-k3": _p("3.00", "0.30", "15.00", "Kimi K3"),
    "kimi-k3-fast": _p("4.50", "0.45", "22.50", "Kimi K3 Fast"),
    "minimax-m3": _p("0.30", "0.06", "1.20", "MiniMax M3"),
    "qwen4-max": _p("1.50", "0.075", "4.50", "Qwen 4 Max"),
    "nemotron-lightning-3p5-30b-a3b": _p("0.05", "0.01", "0.20", "Nemotron 3.5 Lightning"),
}

_ALIASES: tuple[tuple[str, str], ...] = (
    ("deepseek-v4p1-flash-1017-ultrafast", "deepseek-v4p1-flash-1017-ultrafast"),
    ("deepseek-v4p1-flash-1017", "deepseek-v4p1-flash-1017"),
    ("deepseek-v4p1-flash", "deepseek-v4p1-flash"),
    ("glm-5p3-flash", "glm-5p3-flash"),
    ("glm-5p3", "glm-5p3"),
    ("kimi-k3-fast", "kimi-k3-fast"),
    ("kimi-k3", "kimi-k3"),
    ("minimax-m3", "minimax-m3"),
    ("qwen4-max", "qwen4-max"),
    ("nemotron-lightning-3p5-30b-a3b", "nemotron-lightning-3p5-30b-a3b"),
)


def lookup(model_served: str) -> ModelPrice | None:
    """Map a served model id (often a full accounts/... path) to a price row."""
    name = (model_served or "").lower().split("/")[-1]
    if name in PRICES:
        return PRICES[name]
    for needle, key in _ALIASES:
        if needle in name:
            return PRICES[key]
    return None


def estimate_cost(model_served: str, tokens_in: int, tokens_out: int,
                  tokens_cached: int | None) -> Decimal | None:
    price = lookup(model_served)
    if price is None:
        return None
    cached = tokens_cached or 0
    uncached = max(tokens_in - cached, 0)
    total = (Decimal(uncached) * price.input
             + Decimal(cached) * price.cached_input
             + Decimal(tokens_out) * price.output) / Decimal(1_000_000)
    return total.quantize(Decimal("0.0000001"))
