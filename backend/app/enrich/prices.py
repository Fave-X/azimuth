"""USD pricing: DefiLlama first, CoinGecko fallback.

Missing prices stay None with usd_basis="none". A stablecoin is never assumed to
be worth $1 without a price source.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

from app.adapters.base import AddressOverview, AssetKind, AssetRef, Chain, TokenBalance, Transfer
from app.adapters.http import HttpSource
from app.config import settings

DEFILLAMA = "https://coins.llama.fi"
COINGECKO = "https://api.coingecko.com/api/v3"
MAX_PRICE_ASSETS = 80
PRICE_BATCH_SIZE = 40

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

# DefiLlama sometimes returns a display name in `symbol`; map known names to tickers.
SYMBOL_ALIASES: dict[str, str] = {
    "PUDGY PENGUINS": "PENGU",
}


def _normalise_symbol(symbol: str) -> str:
    cleaned = symbol.strip()
    return SYMBOL_ALIASES.get(cleaned.upper(), cleaned)


class PriceQuotes(dict[str, Decimal]):
    """Price map with optional DefiLlama symbol metadata per key."""

    def __init__(self, *args: Any, symbols: dict[str, str] | None = None,
                 **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.symbols: dict[str, str] = dict(symbols or {})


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

    async def _defillama(self, keys: list[str]) -> PriceQuotes:
        if not keys:
            return PriceQuotes()
        try:
            payload, _ = await self.http.get_json(f"/prices/current/{','.join(keys)}")
        except Exception:  # noqa: BLE001
            return PriceQuotes()
        out = PriceQuotes()
        for key, row in (payload.get("coins") or {}).items():
            if not isinstance(row, dict):
                continue
            symbol = row.get("symbol")
            if symbol:
                out.symbols[key] = _normalise_symbol(str(symbol))
            try:
                out[key] = Decimal(str(row["price"]))
            except (KeyError, TypeError, ValueError, InvalidOperation):
                continue
        return out

    async def _quotes(self, keys: list[str]) -> PriceQuotes:
        quotes = PriceQuotes()
        for start in range(0, len(keys), PRICE_BATCH_SIZE):
            chunk = keys[start:start + PRICE_BATCH_SIZE]
            part = await self._defillama(chunk)
            if not part:
                continue
            quotes.update(part)
            symbols = getattr(part, "symbols", None)
            if symbols:
                quotes.symbols.update(symbols)
        return quotes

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


def _is_solana_mint_prefix(asset: AssetRef) -> bool:
    return (
        asset.chain == Chain.SOLANA
        and asset.kind == AssetKind.SPL
        and bool(asset.contract)
        and asset.symbol == asset.contract[:6]
    )


def _usd_value(amount: Decimal, price: Decimal | None) -> Decimal | None:
    if price is None:
        return None
    try:
        return (amount * price).quantize(Decimal("0.01"))
    except (InvalidOperation, OverflowError):
        return None


async def annotate(transfers: list[Transfer],
                   overviews: list[AddressOverview] | None = None) -> None:
    """Set USD values and resolve Solana SPL symbols via DefiLlama.

    Up to 80 distinct assets are priced, in batches of 40 per DefiLlama request.
    Missing prices stay None with usd_basis="none".
    """
    balances: list[TokenBalance] = [
        balance
        for overview in (overviews or [])
        for balance in overview.token_balances
    ]
    assets: dict[str, AssetRef] = {}
    for transfer in transfers:
        key = book._key(transfer.asset)
        if key and key not in assets and len(assets) < MAX_PRICE_ASSETS:
            assets[key] = transfer.asset
    for balance in balances:
        key = book._key(balance.asset)
        if key and key not in assets and len(assets) < MAX_PRICE_ASSETS:
            assets[key] = balance.asset
    for overview in overviews or []:
        native_asset = AssetRef(chain=overview.chain, kind=AssetKind.NATIVE,
                                symbol=overview.native_symbol)
        key = book._key(native_asset)
        if key and key not in assets and len(assets) < MAX_PRICE_ASSETS:
            assets[key] = native_asset
    if not assets:
        return

    keys = list(assets)
    quotes = await book._quotes(keys)
    missing_native = [
        key.split(":", 1)[1]
        for key in keys
        if key.startswith("coingecko:") and key not in quotes
    ]
    if missing_native:
        quotes.update(await book._coingecko_batch(missing_native))

    for transfer in transfers:
        key = book._key(transfer.asset)
        symbol = quotes.symbols.get(key)
        if symbol and _is_solana_mint_prefix(transfer.asset):
            transfer.asset.symbol = symbol
        value = quotes.get(key)
        if value is None:
            transfer.usd_value = None
            transfer.usd_basis = "none"
            continue
        usd = _usd_value(transfer.amount, value)
        if usd is None:
            transfer.usd_value = None
            transfer.usd_basis = "none"
        else:
            transfer.usd_value = usd
            transfer.usd_basis = "current"

    for balance in balances:
        key = book._key(balance.asset)
        symbol = quotes.symbols.get(key)
        if symbol and _is_solana_mint_prefix(balance.asset):
            balance.asset.symbol = symbol
        balance.usd_value = _usd_value(balance.amount, quotes.get(key))

    for overview in overviews or []:
        native_asset = AssetRef(chain=overview.chain, kind=AssetKind.NATIVE,
                                symbol=overview.native_symbol)
        key = book._key(native_asset)
        overview.native_usd_value = _usd_value(overview.native_balance, quotes.get(key))


def total_usd(transfers: list[Transfer]) -> Decimal | None:
    values = [t.usd_value for t in transfers if t.usd_value is not None]
    return sum(values, Decimal(0)) if values else None
