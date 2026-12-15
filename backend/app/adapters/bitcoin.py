"""Bitcoin adapter -- mempool.space, keyless.

D13: one normalized Transfer per (tx, subject, direction), derived from net
satoshi deltas against the subject. UTXO arithmetic happens here, never in the
model.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.adapters.base import (
    AddressOverview,
    AdapterError,
    AdapterResult,
    AssetKind,
    AssetRef,
    Capability,
    Chain,
    ChainAdapter,
    Direction,
    NormalizedTx,
    SourceMeta,
    Transfer,
    TransferPage,
)
from app.adapters.http import HttpSource, result_from_error
from app.config import settings

SATS = Decimal(10) ** 8


def _ts(seconds: int | None) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC) if seconds else datetime(1970, 1, 1, tzinfo=UTC)


def _btc(sats: int | Decimal) -> Decimal:
    return Decimal(sats) / SATS


class BitcoinAdapter(ChainAdapter):
    chain = Chain.BITCOIN
    capabilities = frozenset({
        Capability.ADDRESS_OVERVIEW,
        Capability.NATIVE_TRANSFERS,
        Capability.TOKEN_BALANCES,
        Capability.TX_LOOKUP,
    })

    def __init__(self) -> None:
        self.http = HttpSource(name="mempool", base_url="https://mempool.space",
                               cache_ttl_s=settings.cache_ttl_transfers_s, rate_per_s=2.0,
                               timeout_s=8.0, attempts=2)
        # Esplora-compatible fallback: mempool.space has been unreachable from
        # some networks, and Blockstream serves the same paths.
        self.fallback = HttpSource(name="blockstream", base_url="https://blockstream.info",
                                   cache_ttl_s=settings.cache_ttl_transfers_s, rate_per_s=1.5,
                                   timeout_s=12.0, attempts=2)

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.fallback.aclose()

    async def _get(self, path: str, ttl_s: int | None = None):
        try:
            return await self.http.get_json(path, ttl_s=ttl_s)
        except Exception:  # noqa: BLE001
            payload, meta = await self.fallback.get_json(path, ttl_s=ttl_s)
            return payload, SourceMeta(
                name="Blockstream (esplora)", url=meta.url, fetched_at=meta.fetched_at,
                cache_hit=meta.cache_hit, payload_sha256=meta.payload_sha256)

    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"https://mempool.space/tx/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"https://mempool.space/address/{address}"

    async def health(self) -> tuple[bool, str]:
        return True, "keyless"

    async def address_overview(self, address: str) -> AdapterResult:
        try:
            payload, meta = await self._get(f"/api/address/{address}",
                                            ttl_s=settings.cache_ttl_account_s)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="bitcoin")
        stats = payload.get("chain_stats") or {}
        funded = int(stats.get("funded_txo_sum") or 0)
        spent = int(stats.get("spent_txo_sum") or 0)
        tx_count = int(stats.get("tx_count") or 0)
        return AdapterResult(ok=True, source=meta, data=AddressOverview(
            address=address, chain=Chain.BITCOIN, native_symbol="BTC",
            native_balance=_btc(funded - spent), activated=tx_count > 0,
            created_at=None, token_balances=[],
        ))

    async def balances(self, address: str) -> AdapterResult:
        return await self.address_overview(address)

    async def transfers(
        self,
        address: str,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        symbol: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> AdapterResult:
        path = f"/api/address/{address}/txs/chain"
        if cursor:
            path += f"/{cursor}"
        try:
            rows, meta = await self._get(path)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="bitcoin")

        transfers: list[Transfer] = []
        for tx in rows or []:
            transfer = self._delta(address, tx)
            if transfer is not None:
                transfers.append(transfer)
        if since:
            transfers = [t for t in transfers if t.timestamp >= since]
        if until:
            transfers = [t for t in transfers if t.timestamp <= until]
        transfers.sort(key=lambda t: t.timestamp, reverse=True)

        next_cursor = (rows[-1].get("txid") if rows and len(rows) >= 25 else None)
        page = TransferPage(transfers=transfers[:limit], cursor=next_cursor,
                            truncated=len(rows) >= 25)
        return AdapterResult(ok=True, data=page, cursor=next_cursor,
                             partial=len(rows) >= 25, source=meta)

    def _delta(self, address: str, tx: dict[str, Any]) -> Transfer | None:
        vouts = tx.get("vout") or []
        incoming = sum(int(v.get("value") or 0) for v in vouts
                       if v.get("scriptpubkey_address") == address)
        outgoing = 0
        input_owners: set[str] = set()
        for vin in tx.get("vin") or []:
            prev = vin.get("prevout") or {}
            owner = prev.get("scriptpubkey_address")
            if owner:
                input_owners.add(owner)
            if owner == address:
                outgoing += int(prev.get("value") or 0)

        net = incoming - outgoing
        if net == 0:
            return None
        direction = Direction.IN if net > 0 else Direction.OUT

        others_in = sorted(owner for owner in input_owners if owner != address)
        others_out = sorted(
            ((int(v.get("value") or 0), v.get("scriptpubkey_address"))
             for v in vouts if v.get("scriptpubkey_address") and v.get("scriptpubkey_address") != address),
            reverse=True)
        if direction == Direction.IN:
            from_addr = others_in[0] if len(others_in) == 1 else (
                others_in[0] if others_in else "coinbase")
            to_addr = address
        else:
            from_addr = address
            to_addr = others_out[0][1] if others_out else "multiple-outputs"

        status = tx.get("status") or {}
        return Transfer(
            chain=Chain.BITCOIN,
            tx_hash=tx.get("txid", ""),
            log_index=None,
            block=status.get("block_height"),
            timestamp=_ts(status.get("block_time") or tx.get("first_seen")),
            from_addr=from_addr,
            to_addr=to_addr,
            asset=AssetRef(chain=Chain.BITCOIN, kind=AssetKind.UTXO, symbol="BTC", decimals=8),
            amount_raw=str(abs(net)),
            amount=_btc(abs(net)),
            direction=direction,
            method="utxo-transfer",
            fee_payer=address if direction == Direction.OUT and input_owners == {address} else None,
        )

    async def tx(self, tx_hash: str) -> AdapterResult:
        try:
            payload, meta = await self._get(f"/api/tx/{tx_hash}")
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="bitcoin")
        status = payload.get("status") or {}
        vins = payload.get("vin") or []
        vouts = payload.get("vout") or []
        from_addr = next((v.get("prevout", {}).get("scriptpubkey_address")
                          for v in vins if v.get("prevout")), None)
        outputs = sorted(
            ((int(v.get("value") or 0), v.get("scriptpubkey_address"))
             for v in vouts if v.get("scriptpubkey_address")), reverse=True)
        to_addr = outputs[0][1] if outputs else None
        value = _btc(outputs[0][0]) if outputs else None
        return AdapterResult(ok=True, source=meta, data=NormalizedTx(
            chain=Chain.BITCOIN, tx_hash=tx_hash,
            block=status.get("block_height"),
            timestamp=_ts(status.get("block_time")),
            success=bool(status.get("confirmed")),
            method="utxo-transfer",
            from_addr=from_addr, to_addr=to_addr, value=value, asset_symbol="BTC",
            events=[], explorer_url=self.explorer_tx_url(tx_hash),
        ))
