"""THORChain adapter -- Midgard actions.

Endpoints are resolved at runtime from the THORChain developer docs, because the
old ninerealms hosts are dead (Nov 2026). If discovery and fallbacks both fail,
the adapter reports unavailable and the investigation degrades rather than
claiming anything about cross-chain movement.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.adapters.base import (
    AdapterError,
    AdapterResult,
    BridgeAction,
    Capability,
    Chain,
    ChainAdapter,
)
from app.adapters.http import HttpSource, result_from_error
from app.config import settings

DISCOVERY_URL = "https://dev.thorchain.org/concepts/connecting-to-thorchain.html"
FALLBACK_BASES = [
    "https://gateway.liquify.com/chain/thorchain_midgard",
    "https://midgard.thorchain.network",
]

# Chains THORChain can move value on that this build cannot query.
THORCHAIN_UNSUPPORTED_CHAINS = ["doge", "litecoin", "bitcoin-cash", "xrp"]

_cached_base: str | None = None


def _discover() -> str | None:
    """Find a live Midgard base URL from the docs page, then validate it."""
    candidates: list[str] = []
    try:
        page = httpx.get(DISCOVERY_URL, timeout=12, follow_redirects=True)
        if page.status_code == 200:
            for match in re.findall(
                    r"https://[a-zA-Z0-9.\-]+/[a-zA-Z0-9._\-/]*thorchain_midgard", page.text):
                base = match.split("/v2")[0].rstrip("/")
                if base not in candidates:
                    candidates.append(base)
    except httpx.HTTPError:
        pass
    for base in FALLBACK_BASES:
        if base not in candidates:
            candidates.append(base)
    for base in candidates:
        try:
            probe = httpx.get(base + "/v2/health", timeout=8)
            if probe.status_code == 200:
                return base
        except httpx.HTTPError:
            continue
    return None


def midgard_base() -> str | None:
    global _cached_base
    if _cached_base:
        return _cached_base
    if settings.resolved_data_mode == "replay":
        # Discovery is a live network call; replay must stay deterministic.
        _cached_base = FALLBACK_BASES[0]
        return _cached_base
    _cached_base = _discover()
    return _cached_base


def _ts(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value) / 1_000_000_000, tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _parse_actions(actions: list[dict[str, Any]]) -> list[BridgeAction]:
    out: list[BridgeAction] = []
    for action in actions:
        ins = action.get("in") or []
        outs = action.get("out") or []
        src = ins[0] if ins else {}
        dest = outs[0] if outs else {}
        out.append(BridgeAction(
            source_chain=(src.get("chain") or "").lower() or None,
            source_tx=src.get("txID") or "",
            dest_chain=(dest.get("chain") or "").lower() or None,
            dest_address=dest.get("address"),
            dest_tx=dest.get("txID"),
            status=action.get("status"),
            raw={
                "type": action.get("type"),
                "date": action.get("date"),
                "in": {"chain": src.get("chain"), "address": src.get("address"),
                       "txID": src.get("txID"), "coins": src.get("coins")},
                "out": {"chain": dest.get("chain"), "address": dest.get("address"),
                        "txID": dest.get("txID"), "coins": dest.get("coins")},
            },
        ))
    return out


class ThorchainAdapter(ChainAdapter):
    chain = Chain.THORCHAIN
    capabilities = frozenset({Capability.BRIDGE_ACTIONS})

    def __init__(self) -> None:
        self._http: HttpSource | None = None

    async def _source(self) -> HttpSource:
        global _cached_base
        if _cached_base is None:
            # Discovery uses blocking HTTP; keep it off the event loop.
            _cached_base = await asyncio.to_thread(_discover)
        base = _cached_base
        if base is None:
            raise RuntimeError("no reachable Midgard endpoint")
        if self._http is None or self._http.base_url != base:
            self._http = HttpSource(name="midgard", base_url=base, cache_ttl_s=600,
                                    rate_per_s=1.0)
        return self._http

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()

    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"https://thorchain.net/tx/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"https://thorchain.net/address/{address}"

    async def health(self) -> tuple[bool, str]:
        base = _cached_base
        return (base is not None, base or "not resolved yet")

    async def address_overview(self, address: str) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(
            kind="unsupported", detail="THORChain adapter exposes bridge actions only"))

    async def transfers(self, address: str, **_: Any) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(
            kind="unsupported", detail="THORChain adapter exposes bridge actions only"))

    async def tx(self, tx_hash: str) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(
            kind="unsupported", detail="use bridge_actions for THORChain"))

    async def balances(self, address: str) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(
            kind="unsupported", detail="THORChain adapter exposes bridge actions only"))

    async def bridge_actions(self, tx_hash: str) -> AdapterResult:
        try:
            source = await self._source()
            payload, meta = await source.get_json("/v2/actions", {"txid": tx_hash, "limit": 10})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="midgard")
        actions = payload.get("actions") or []
        return AdapterResult(ok=True, data=_parse_actions(actions), source=meta,
                             warnings=[] if actions else ["no THORChain action for this tx"])

    async def actions_for_address(self, address: str) -> AdapterResult:
        try:
            source = await self._source()
            payload, meta = await source.get_json("/v2/actions", {"address": address, "limit": 25})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="midgard")
        return AdapterResult(ok=True, data=_parse_actions(payload.get("actions") or []),
                             source=meta)
