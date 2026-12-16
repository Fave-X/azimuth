"""Solana adapter -- public JSON-RPC, best effort.

Public RPC is rate-limited and occasionally unavailable. Every failure returns
an AdapterResult so a run degrades to a stated coverage gap instead of failing.
Transaction parsing is capped to keep the call count inside the public limits.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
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
SIGNATURE_LIMIT = 50
MAX_TX_LOOKUPS = 30
TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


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

    def _parse_token_balances(self, result: Any) -> list[TokenBalance]:
        rows = (result or {}).get("value") or []
        balances: list[TokenBalance] = []
        for row in rows:
            try:
                info = (((row or {}).get("account") or {}).get("data") or {}).get(
                    "parsed", {}).get("info") or {}
                mint = info.get("mint")
                token_amount = info.get("tokenAmount") or {}
                amount = Decimal(str(
                    token_amount.get("uiAmountString")
                    or token_amount.get("uiAmount")
                    or "0"
                ))
                if not mint or amount <= 0:
                    continue
                decimals = int(token_amount.get("decimals") or 0)
                balances.append(TokenBalance(
                    asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.SPL,
                                   contract=str(mint), symbol=str(mint)[:6],
                                   decimals=decimals),
                    amount=amount,
                ))
            except (TypeError, ValueError, InvalidOperation):
                continue
        return balances

    async def address_overview(self, address: str) -> AdapterResult:
        raw = await asyncio.gather(
            self._rpc("getBalance", [address]),
            self._rpc(
                "getTokenAccountsByOwner",
                [address, {"programId": TOKEN_PROGRAM_ID}, {"encoding": "jsonParsed"}],
            ),
            return_exceptions=True,
        )
        balance_result = raw[0]
        if isinstance(balance_result, Exception):
            return result_from_error(balance_result, source="solana")
        result, meta = balance_result
        lamports = int((result or {}).get("value") or 0)

        token_balances: list[TokenBalance] = []
        warnings: list[str] = []
        token_result = raw[1]
        if isinstance(token_result, Exception):
            kind = token_result.error.kind if isinstance(token_result, SourceFailure) else "rpc"
            warnings.append(f"Solana token balances unavailable: {kind}")
        else:
            payload, _ = token_result
            token_balances = self._parse_token_balances(payload)

        return AdapterResult(ok=True, source=meta, data=AddressOverview(
            address=address, chain=Chain.SOLANA, native_symbol="SOL",
            native_balance=Decimal(lamports) / LAMPORTS,
            activated=lamports > 0 or bool(token_balances),
            created_at=None, token_balances=token_balances,
        ), warnings=warnings)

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
        requested = min(max(limit, 1), SIGNATURE_LIMIT)
        try:
            signatures, meta = await self._rpc(
                "getSignaturesForAddress", [address, {"limit": requested}])
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="solana")

        signature_rows = list(signatures or [])
        transfers: list[Transfer] = []
        truncated = len(signature_rows) >= requested
        inspected = 0
        rate_limited = False
        for entry in signature_rows[:MAX_TX_LOOKUPS]:
            if entry.get("err"):
                continue
            signature = entry.get("signature")
            if not signature:
                continue
            try:
                tx, _ = await self._rpc(
                    "getTransaction",
                    [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
            except SourceFailure as exc:
                if exc.error.kind == "rate_limit":
                    rate_limited = True
                    break
                continue
            except Exception:  # noqa: BLE001
                continue
            if not tx:
                continue
            inspected += 1
            transfers.extend(self._deltas(address, tx, signature))

        if since:
            transfers = [t for t in transfers if t.timestamp >= since]
        if until:
            transfers = [t for t in transfers if t.timestamp <= until]
        if symbol:
            transfers = [t for t in transfers if t.asset.symbol.upper() == symbol.upper()]
        transfers.sort(key=lambda t: t.timestamp, reverse=True)
        page = TransferPage(transfers=transfers[:limit], truncated=truncated)
        eligible = sum(
            1 for entry in signature_rows
            if not entry.get("err") and entry.get("signature")
        )
        warnings = [
            f"Solana public RPC: inspected {inspected} transaction(s) out of "
            f"{len(signature_rows)} signature(s); lookup cap {MAX_TX_LOOKUPS}"
        ]
        if rate_limited:
            warnings.append(
                f"Solana public RPC: stopped early on rate limit after inspecting "
                f"{inspected} transaction(s)"
            )
        partial = truncated or rate_limited or inspected < eligible
        return AdapterResult(ok=True, data=page, partial=partial, source=meta,
                             warnings=warnings)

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

        pre_tokens = {
            (b.get("accountIndex"), b.get("mint")): b
            for b in meta.get("preTokenBalances") or []
        }
        post_tokens = {
            (b.get("accountIndex"), b.get("mint")): b
            for b in meta.get("postTokenBalances") or []
        }
        for key in set(pre_tokens) | set(post_tokens):
            pre_balance = pre_tokens.get(key)
            post_balance = post_tokens.get(key)
            owner = (post_balance or pre_balance or {}).get("owner")
            if owner != address:
                continue
            pre_amount = Decimal(str(
                ((pre_balance or {}).get("uiTokenAmount") or {}).get("uiAmountString") or "0"
            ))
            post_amount = Decimal(str(
                ((post_balance or {}).get("uiTokenAmount") or {}).get("uiAmountString") or "0"
            ))
            delta = post_amount - pre_amount
            if delta == 0:
                continue
            token_amount = (post_balance or pre_balance or {}).get("uiTokenAmount") or {}
            decimals = int(token_amount.get("decimals") or 0)
            mint = (post_balance or pre_balance or {}).get("mint") or key[1]
            out.append(Transfer(
                chain=Chain.SOLANA, tx_hash=signature,
                block=block, timestamp=timestamp,
                from_addr=address if delta < 0 else "multiple-accounts",
                to_addr=address if delta > 0 else "multiple-accounts",
                asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.SPL,
                               contract=mint,
                               symbol=(mint or "SPL")[:6], decimals=decimals),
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
