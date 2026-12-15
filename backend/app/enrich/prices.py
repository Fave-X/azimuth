"""USD pricing: DefiLlama first, CoinGecko fallback.

Missing prices stay None with usd_basis="none". A stablecoin is never assumed to
be worth $1 without a price source.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

from app.adapters.base import AssetRef, Chain, Transfer
from app.adapters.http import HttpSource
from app.config import settings

DEFILLAMA = "https://coins.llama.fi"
COINGECKO = "https://api.coingecko.com/api/v3"

COINGECKO_IDS: dict[str, str] = {
    "ethereum": "ethereum",
    "bsc": "binancecoin",
    "base": "ethereum",
    "arbitrum": "ethereum",
    "optimism": "ethereum",
    "polygon": "matic-network",
    "avalanche": "avalanche-2",
    "bitcoin": "bitcoin",
    "solana": "solana",
    "tron": "tron",
}

DEFILLAMA_CHAIN: dict[str, str] = {
    "ethereum": "ethereum", "bsc": "bsc", "base": "base", "arbitrum": "arbitrum",
    "optimism": "optimism", "polygon": "polygon", "avalanche": "avalanche",
    "tron": "tron", "solana": "solana",
}


class PriceBook:
    def __init__(self) -> None:
        self.http = HttpSource(name="prices", base_url=DEFILLAMA, cache_ttl_s=60,
                               rate_per_s=2.0)
        self._cache: dict[str, tuple[Decimal | None, str]] = {}

    async def aclose(self) -> None:
        await self.http.aclose()

    def _key(self, asset: AssetRef) -> str:
        if asset.contract:
            chain = DEFILLAMA_CHAIN.get(asset.chain.value)
            if chain:
                return f"{chain}:{asset.contract}"
        cg = COINGECKO_IDS.get(asset.chain.value)
        return f"coingecko:{cg}" if cg else ""

    async def price(self, asset: AssetRef) -> tuple[Decimal | None, str]:
        key = self._key(asset)
        if not key:
            return None, "none"
        if key in self._cache:
            return self._cache[key]
        prices = await self._defillama([key])
        if key not in prices and key.startswith("coingecko:"):
            prices.update(await self._coingecko_batch([key.split(":", 1)[1]]))
        value = prices.get(key)
        result = (value, "current") if value is not None else (None, "none")
        self._cache[key] = result
        return result

    async def _defillama(self, keys: list[str]) -> dict[str, Decimal]:
        if not keys:
            return {}
        try:
            payload, _ = await self.http.get_json(f"/prices/current/{','.join(keys)}")
        except Exception:  # noqa: BLE001
            return {}
        out: dict[str, Decimal] = {}
        for key, row in (payload.get("coins") or {}).items():
            try:
                out[key] = Decimal(str(row["price"]))
            except (KeyError, TypeError, ValueError):
                continue
        return out

    async def _coingecko_batch(self, ids: list[str]) -> dict[str, Decimal]:
        if not ids:
            return {}
        headers = {}
        if settings.coingecko_api_key:
            headers["x-cg-demo-api-key"] = settings.coingecko_api_key
        try:
            import httpx
            async with httpx.AsyncClient(timeout=12, headers=headers) as client:
                response = await client.get(f"{COINGECKO}/simple/price",
                                            params={"ids": ",".join(ids[:20]),
                                                    "vs_currencies": "usd"})
                response.raise_for_status()
                data = response.json()
        except Exception:  # noqa: BLE001
            return {}
        out: dict[str, Decimal] = {}
        for cg_id, row in data.items():
            try:
                out[f"coingecko:{cg_id}"] = Decimal(str(row["usd"]))
            except (KeyError, TypeError, ValueError):
                continue
        return out


book = PriceBook()


async def annotate(transfers: list[Transfer]) -> None:
    """Set usd_value/usd_basis on transfers, batching distinct assets.

    Capped at 40 distinct assets: an exchange hot wallet can touch hundreds of
    tokens, and a pricing call per token is neither fast nor necessary.
    """
    assets: dict[str, AssetRef] = {}
    for t in transfers:
        key = book._key(t.asset)
        if key and key not in assets and len(assets) < 40:
            assets[key] = t.asset
    if not assets:
        return
    keys = list(assets)
    prices = await book._defillama(keys)
    missing_native = [key.split(":", 1)[1] for key in keys
                      if key.startswith("coingecko:") and key not in prices]
    if missing_native:
        prices.update(await book._coingecko_batch(missing_native))
    for t in transfers:
        key = book._key(t.asset)
        value = prices.get(key)
        if value is None:
            t.usd_value = None
            t.usd_basis = "none"
            continue
        try:
            t.usd_value = (t.amount * value).quantize(Decimal("0.01"))
            t.usd_basis = "current"
        except (InvalidOperation, OverflowError):
            # A pathological token amount must not fail the run.
            t.usd_value = None
            t.usd_basis = "none"


def total_usd(transfers: list[Transfer]) -> Decimal | None:
    values = [t.usd_value for t in transfers if t.usd_value is not None]
    return sum(values, Decimal(0)) if values else None
