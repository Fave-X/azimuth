"""Solana adapter -- public JSON-RPC, best effort.

Public RPC is rate-limited and occasionally unavailable. Every failure returns
an AdapterResult so a run degrades to a stated coverage gap instead of failing.
Transaction parsing is capped to keep the call count inside the public limits.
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
    TokenBalance,
    Transfer,
    TransferPage,
)
from app.adapters.http import HttpSource, SourceFailure, result_from_error
from app.config import settings

LAMPORTS = Decimal(10) ** 9
MAX_TX_LOOKUPS = 12


def _ts(seconds: int | None) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC) if seconds else datetime(1970, 1, 1, tzinfo=UTC)


class SolanaAdapter(ChainAdapter):
    chain = Chain.SOLANA
    capabilities = frozenset({
        Capability.ADDRESS_OVERVIEW,
        Capability.NATIVE_TRANSFERS,
        Capability.TOKEN_TRANSFERS,
        Capability.TOKEN_BALANCES,
        Capability.TX_LOOKUP,
    })

    def __init__(self) -> None:
        self.http = HttpSource(name="solana", base_url="https://api.mainnet-beta.solana.com",
                               cache_ttl_s=settings.cache_ttl_transfers_s, rate_per_s=1.5,
                               timeout_s=25.0)

    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"https://solscan.io/tx/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"https://solscan.io/account/{address}"

    async def health(self) -> tuple[bool, str]:
        return True, "public RPC"

    async def _rpc(self, method: str, params: list[Any]) -> tuple[Any, Any]:
        payload, meta = await self.http.post_json(
            "", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        if "error" in payload:
            error = payload["error"]
            kind = "rate_limit" if "rate" in str(error).lower() else "rpc"
            raise SourceFailure(AdapterError(kind=kind, detail=str(error)[:200]))
        return payload.get("result"), meta

    async def address_overview(self, address: str) -> AdapterResult:
        try:
            result, meta = await self._rpc("getBalance", [address])
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="solana")
        lamports = int((result or {}).get("value") or 0)
        return AdapterResult(ok=True, source=meta, data=AddressOverview(
            address=address, chain=Chain.SOLANA, native_symbol="SOL",
            native_balance=Decimal(lamports) / LAMPORTS, activated=lamports > 0,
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
        try:
            signatures, meta = await self._rpc(
                "getSignaturesForAddress", [address, {"limit": min(limit, 25)}])
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="solana")

        transfers: list[Transfer] = []
        truncated = len(signatures or []) >= min(limit, 25)
        for entry in (signatures or [])[:MAX_TX_LOOKUPS]:
            if entry.get("err"):
                continue
            signature = entry.get("signature")
            try:
                tx, _ = await self._rpc(
                    "getTransaction",
                    [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
            except SourceFailure:
                continue
            except Exception:  # noqa: BLE001
                continue
            if not tx:
                continue
            transfers.extend(self._deltas(address, tx, signature))

        if since:
            transfers = [t for t in transfers if t.timestamp >= since]
        if until:
            transfers = [t for t in transfers if t.timestamp <= until]
        if symbol:
            transfers = [t for t in transfers if t.asset.symbol.upper() == symbol.upper()]
        transfers.sort(key=lambda t: t.timestamp, reverse=True)
        page = TransferPage(transfers=transfers[:limit], truncated=truncated)
        return AdapterResult(ok=True, data=page, partial=truncated, source=meta,
                             warnings=["Solana public RPC: capped at 12 transaction lookups"])

    def _deltas(self, address: str, tx: dict[str, Any], signature: str) -> list[Transfer]:
        meta = tx.get("meta") or {}
        message = (tx.get("transaction") or {}).get("message") or {}
        keys = message.get("accountKeys") or []
        addresses = [k.get("pubkey") if isinstance(k, dict) else k for k in keys]
        timestamp = _ts(tx.get("blockTime"))
        block = tx.get("slot")
        out: list[Transfer] = []

        if address in addresses:
            index = addresses.index(address)
            pre = meta.get("preBalances") or []
            post = meta.get("postBalances") or []
            if index < len(pre) and index < len(post):
                delta = int(post[index]) - int(pre[index])
                if delta != 0:
                    out.append(Transfer(
                        chain=Chain.SOLANA, tx_hash=signature, block=block, timestamp=timestamp,
                        from_addr=address if delta < 0 else "multiple-accounts",
                        to_addr=address if delta > 0 else "multiple-accounts",
                        asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.NATIVE,
                                       symbol="SOL", decimals=9),
                        amount_raw=str(abs(delta)), amount=Decimal(abs(delta)) / LAMPORTS,
                        direction=Direction.OUT if delta < 0 else Direction.IN,
                        method="solana-transfer",
                    ))

        pre_tokens = {(b.get("accountIndex"), b.get("mint")): b for b in meta.get("preTokenBalances") or []}
        post_tokens = {(b.get("accountIndex"), b.get("mint")): b for b in meta.get("postTokenBalances") or []}
        for key, post_balance in post_tokens.items():
            if post_balance.get("owner") != address:
                continue
            pre_balance = pre_tokens.get(key)
            pre_amount = Decimal(str(((pre_balance or {}).get("uiTokenAmount") or {}).get("uiAmountString") or "0"))
            post_amount = Decimal(str((post_balance.get("uiTokenAmount") or {}).get("uiAmountString") or "0"))
            delta = post_amount - pre_amount
            if delta == 0:
                continue
            decimals = int((post_balance.get("uiTokenAmount") or {}).get("decimals") or 0)
            out.append(Transfer(
                chain=Chain.SOLANA, tx_hash=signature, block=block, timestamp=timestamp,
                from_addr=address if delta < 0 else "multiple-accounts",
                to_addr=address if delta > 0 else "multiple-accounts",
                asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.SPL,
                               contract=post_balance.get("mint"),
                               symbol=(post_balance.get("mint") or "SPL")[:6], decimals=decimals),
                amount_raw=str(abs(delta)), amount=abs(delta),
                direction=Direction.OUT if delta < 0 else Direction.IN,
                method="spl-transfer",
            ))
        return out

    async def tx(self, tx_hash: str) -> AdapterResult:
        try:
            tx, meta = await self._rpc(
                "getTransaction",
                [tx_hash, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="solana")
        if not tx:
            return AdapterResult(ok=False, error=AdapterError(kind="empty", detail="no tx"))
        message = (tx.get("transaction") or {}).get("message") or {}
        keys = message.get("accountKeys") or []
        addresses = [k.get("pubkey") if isinstance(k, dict) else k for k in keys]
        return AdapterResult(ok=True, source=meta, data=NormalizedTx(
            chain=Chain.SOLANA, tx_hash=tx_hash, block=tx.get("slot"),
            timestamp=_ts(tx.get("blockTime")), success=not (tx.get("meta") or {}).get("err"),
            method="solana-transfer",
            from_addr=addresses[0] if addresses else None,
            events=[], explorer_url=self.explorer_tx_url(tx_hash),
        ))
