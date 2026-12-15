"""Transaction lookup across candidate adapters.

A transaction hash has no chain prefix, so resolution is a bounded, ordered probe.
The first adapter that returns a normalized transaction wins; every attempt is
reported so a miss can state exactly which chains were checked.
"""

from __future__ import annotations

from typing import Iterable

from app.adapters.base import AdapterError, AdapterResult, Chain, ChainAdapter


async def resolve_tx(
    candidates: Iterable[tuple[Chain, ChainAdapter]],
    tx_hash: str,
) -> tuple[Chain | None, AdapterResult | None, list[tuple[str, AdapterResult]]]:
    attempts: list[tuple[str, AdapterResult]] = []
    for chain, adapter in candidates:
        try:
            result = await adapter.tx(tx_hash)
        except Exception as exc:  # noqa: BLE001 - an adapter bug must not fail the run
            result = AdapterResult(ok=False, error=AdapterError(
                kind="adapter_error", detail=f"{type(exc).__name__}: {str(exc)[:120]}"))
        attempts.append((chain.value, result))
        if result.ok and result.data is not None:
            return chain, result, attempts
    return None, None, attempts
