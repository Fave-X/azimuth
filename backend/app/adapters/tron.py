"""TRON adapter -- TronGrid v1 (free tier).

Capabilities: address overview, native + TRC-20 transfers, token balances,
tx event lookup, and heuristic approvals (decoded approve/increaseAllowance
selectors from the account's contract calls).

Known limitation, surfaced in coverage notes: TronGrid has no first-class
approval feed, so approvals are a heuristic and no claim may depend on their
completeness.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Iterable

from app.adapters.base import (
    AddressOverview,
    AdapterError,
    AdapterResult,
    Approval,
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
from app.adapters.http import HttpSource, result_from_error
from app.config import settings

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SUN = Decimal(10) ** 6

KNOWN_TOKENS: dict[str, tuple[str, int]] = {
    "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t": ("USDT", 6),
    "TSUYvQ5tdd3DijCD1uGunGLpftHuSZ12sQ": ("USDD", 18),
    "TEkxiTehnzSmSe2XqrBj4w32RUN966rdz8": ("USDC", 6),
}

APPROVE_SELECTORS = {
    "095ea7b3": "approve",
    "39509351": "increaseAllowance",
}


def _b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, rem = divmod(n, 58)
        out = B58_ALPHABET[rem] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * pad + (out or "")


def _b58decode(text: str) -> bytes:
    n = 0
    for ch in text:
        n = n * 58 + B58_ALPHABET.index(ch)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    pad = len(text) - len(text.lstrip("1"))
    return b"\x00" * pad + body


def hex41_to_base58(value: str) -> str:
    """Convert TronGrid's hex address (41...) to base58check (T...)."""
    if not value:
        return ""
    raw = bytes.fromhex(value[2:] if value.startswith("0x") else value)
    payload = raw[1:] if raw[:1] == b"\x41" else raw
    if len(payload) != 20:
        return value
    body = b"\x41" + payload
    checksum = hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4]
    return _b58encode(body + checksum)


def base58_to_hex41(value: str) -> str:
    try:
        raw = _b58decode(value)
    except ValueError:
        return ""
    return raw[:21].hex()


def _ts(ms: int | None) -> datetime:
    if not ms:
        return datetime(1970, 1, 1, tzinfo=UTC)
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _dec(raw: str | int, decimals: int) -> Decimal:
    return Decimal(int(raw)) / (Decimal(10) ** decimals)


class TronAdapter(ChainAdapter):
    chain = Chain.TRON
    capabilities = frozenset({
        Capability.ADDRESS_OVERVIEW,
        Capability.NATIVE_TRANSFERS,
        Capability.TOKEN_TRANSFERS,
        Capability.TOKEN_BALANCES,
        Capability.TX_LOOKUP,
        Capability.APPROVALS,
    })

    def __init__(self) -> None:
        headers = {"TRON-PRO-API-KEY": settings.trongrid_api_key} if settings.trongrid_api_key else {}
        self.http = HttpSource(
            name="trongrid",
            base_url="https://api.trongrid.io",
            cache_ttl_s=settings.cache_ttl_transfers_s,
            rate_per_s=4.0 if settings.trongrid_api_key else 1.0,
            headers=headers,
        )

    # ------------------------------------------------------------------ urls
    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"https://tronscan.org/#/transaction/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"https://tronscan.org/#/address/{address}"

    async def health(self) -> tuple[bool, str]:
        return True, "configured" if settings.trongrid_api_key else "keyless"

    # -------------------------------------------------------------- overview
    async def address_overview(self, address: str) -> AdapterResult:
        try:
            payload, meta = await self.http.get_json(
                f"/v1/accounts/{address}", ttl_s=settings.cache_ttl_account_s)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="trongrid")

        rows = payload.get("data") or []
        if not rows:
            return AdapterResult(
                ok=True, source=meta,
                data=AddressOverview(address=address, chain=Chain.TRON, activated=False),
                warnings=["account not activated on TRON"],
            )

        row = rows[0]
        balances: list[TokenBalance] = []
        for entry in row.get("trc20") or []:
            for contract, raw in entry.items():
                symbol, decimals = KNOWN_TOKENS.get(contract, (contract[:8], 6))
                balances.append(TokenBalance(
                    asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, contract=contract,
                                   symbol=symbol, decimals=decimals),
                    amount=_dec(raw, decimals),
                ))

        overview = AddressOverview(
            address=address,
            chain=Chain.TRON,
            native_symbol="TRX",
            native_balance=_dec(row.get("balance") or 0, 6),
            activated=bool(row.get("address")),
            created_at=_ts(row.get("create_time")) if row.get("create_time") else None,
            token_balances=balances,
        )
        return AdapterResult(ok=True, data=overview, source=meta)

    async def balances(self, address: str) -> AdapterResult:
        return await self.address_overview(address)

    # ------------------------------------------------------------- transfers
    async def transfers(
        self,
        address: str,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        symbol: str | None = None,
        limit: int = 200,
        cursor: str | None = None,
    ) -> AdapterResult:
        try:
            native, meta_native = await self.http.get_json(
                f"/v1/accounts/{address}/transactions",
                {"only_confirmed": "true", "limit": min(limit, 200)},
            )
            trc20, meta_trc20 = await self._trc20_pages(address, min(limit, 200), cursor)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="trongrid")

        transfers: list[Transfer] = []
        warnings: list[str] = []
        for tx in native.get("data") or []:
            transfers.extend(self._parse_native(address, tx))

        trc20_truncated = False
        for page in trc20:
            for row in page.get("data") or []:
                transfers.extend(self._parse_trc20(address, row))
            if page.get("meta", {}).get("fingerprint"):
                trc20_truncated = True

        if since:
            transfers = [t for t in transfers if t.timestamp >= since]
        if until:
            transfers = [t for t in transfers if t.timestamp <= until]
        if symbol:
            wanted = symbol.upper()
            transfers = [t for t in transfers if t.asset.symbol.upper() == wanted]

        seen: set[str] = set()
        deduped: list[Transfer] = []
        for t in sorted(transfers, key=lambda x: x.timestamp, reverse=True):
            if t.key in seen:
                continue
            seen.add(t.key)
            deduped.append(t)

        page_out = TransferPage(
            transfers=deduped[:limit],
            cursor=None,
            truncated=trc20_truncated or len(deduped) > limit,
            window_start=since,
            window_end=until,
        )
        if page_out.truncated:
            warnings.append("transfer list truncated at the page cap")
        return AdapterResult(
            ok=True, data=page_out, partial=page_out.truncated,
            warnings=warnings,
            source=meta_trc20 or meta_native,
        )

    async def _trc20_pages(self, address: str, limit: int,
                           cursor: str | None) -> tuple[list[dict[str, Any]], Any]:
        pages: list[dict[str, Any]] = []
        fingerprint = cursor
        meta = None
        for _ in range(3):
            params: dict[str, Any] = {"only_confirmed": "true", "limit": limit}
            if fingerprint:
                params["fingerprint"] = fingerprint
            payload, meta = await self.http.get_json(
                f"/v1/accounts/{address}/transactions/trc20", params)
            pages.append(payload)
            fingerprint = (payload.get("meta") or {}).get("fingerprint")
            if not fingerprint or len(payload.get("data") or []) < limit:
                break
        return pages, meta

    def _parse_native(self, subject: str, tx: dict[str, Any]) -> Iterable[Transfer]:
        raw = tx.get("raw_data") or {}
        block = tx.get("blockNumber")
        ts = _ts(tx.get("block_timestamp"))
        txid = tx.get("txID", "")
        success = True
        ret = tx.get("ret") or []
        if ret:
            success = ret[0].get("contractRet") in (None, "SUCCESS")

        for contract in raw.get("contract") or []:
            ctype = contract.get("type")
            value = ((contract.get("parameter") or {}).get("value") or {})
            owner = hex41_to_base58(value.get("owner_address", ""))
            if not owner:
                continue
            if ctype == "TransferContract":
                to_addr = hex41_to_base58(value.get("to_address", ""))
                amount = _dec(value.get("amount") or 0, 6)
                yield self._transfer(
                    subject, txid, block, ts, owner, to_addr,
                    AssetRef(chain=Chain.TRON, kind=AssetKind.NATIVE, symbol="TRX", decimals=6),
                    str(value.get("amount") or 0), amount,
                    method="TransferContract", success=success, fee_payer=owner,
                )
            elif ctype == "TransferAssetContract":
                asset_id = str(value.get("asset_name") or "")
                to_addr = hex41_to_base58(value.get("to_address", ""))
                amount = _dec(value.get("amount") or 0, 0)
                yield self._transfer(
                    subject, txid, block, ts, owner, to_addr,
                    AssetRef(chain=Chain.TRON, kind=AssetKind.TRC10,
                             contract=asset_id, symbol=f"TRC10:{asset_id}", decimals=0),
                    str(value.get("amount") or 0), amount,
                    method="TransferAssetContract", success=success, fee_payer=owner,
                )

    def _transfer(self, subject: str, txid: str, block: int | None, ts: datetime,
                  frm: str, to: str, asset: AssetRef, raw: str, amount: Decimal,
                  *, method: str, success: bool, fee_payer: str | None) -> Transfer:
        if frm == subject and to == subject:
            direction = Direction.SELF
        elif frm == subject:
            direction = Direction.OUT
        elif to == subject:
            direction = Direction.IN
        else:
            direction = Direction.OUT
        return Transfer(
            chain=Chain.TRON, tx_hash=txid, block=block, timestamp=ts,
            from_addr=frm, to_addr=to, asset=asset, amount_raw=raw, amount=amount,
            direction=direction, method=method + ("" if success else ":failed"),
            fee_payer=fee_payer,
        )

    def _parse_trc20(self, subject: str, row: dict[str, Any]) -> Iterable[Transfer]:
        info = row.get("token_info") or {}
        contract = info.get("address") or ""
        symbol = info.get("symbol") or KNOWN_TOKENS.get(contract, ("?", 6))[0]
        decimals = int(info.get("decimals") or 0)
        raw = str(row.get("value") or "0")
        ts = _ts(row.get("block_timestamp"))
        frm = row.get("from") or ""
        to = row.get("to") or ""
        if frm != subject and to != subject:
            return
        direction = Direction.SELF if frm == subject and to == subject else (
            Direction.OUT if frm == subject else Direction.IN)
        yield Transfer(
            chain=Chain.TRON,
            tx_hash=row.get("transaction_id", ""),
            block=row.get("block"),
            timestamp=ts,
            from_addr=frm, to_addr=to,
            asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, contract=contract,
                           symbol=symbol, decimals=decimals),
            amount_raw=raw, amount=_dec(raw, decimals),
            direction=direction, method=row.get("type") or "Transfer",
            fee_payer=frm if direction == Direction.IN else None,
        )

    # ------------------------------------------------------------------- tx
    async def tx(self, tx_hash: str) -> AdapterResult:
        """Single transaction lookup via TronGrid's POST endpoint."""
        try:
            payload, meta = await self.http.post_json(
                "/wallet/gettransactionbyid", {"value": tx_hash})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="trongrid")
        if not payload or not payload.get("txID"):
            return AdapterResult(ok=False, error=AdapterError(kind="empty", detail="no tx"),
                                 source=meta)

        raw = payload.get("raw_data") or {}
        contracts = raw.get("contract") or []
        ret = payload.get("ret") or []
        success = (ret[0].get("contractRet") == "SUCCESS") if ret else None
        from_addr = to_addr = None
        value = None
        symbol = "TRX"
        method = None
        if contracts:
            contract = contracts[0]
            ctype = contract.get("type")
            body = ((contract.get("parameter") or {}).get("value") or {})
            owner = hex41_to_base58(body.get("owner_address", ""))
            if ctype == "TransferContract":
                from_addr = owner
                to_addr = hex41_to_base58(body.get("to_address", ""))
                value = _dec(body.get("amount") or 0, 6)
                method = "TransferContract"
            elif ctype == "TriggerSmartContract":
                from_addr = owner
                to_addr = hex41_to_base58(body.get("contract_address", ""))
                value = _dec(body.get("amount") or 0, 6)
                method = "TriggerSmartContract"
            elif ctype == "TransferAssetContract":
                from_addr = owner
                to_addr = hex41_to_base58(body.get("to_address", ""))
                value = _dec(body.get("amount") or 0, 0)
                symbol = str(body.get("asset_name") or "TRC10")
                method = "TransferAssetContract"

        block = payload.get("blockNumber")
        timestamp = _ts(raw.get("timestamp"))
        if block is None or timestamp.year <= 1970:
            # The POST payload omits block metadata; the events endpoint has it.
            try:
                events_payload, _ = await self.http.get_json(
                    f"/v1/transactions/{tx_hash}/events")
                rows = events_payload.get("data") or []
                if rows:
                    block = block or rows[0].get("block_number")
                    if timestamp.year <= 1970:
                        timestamp = _ts(rows[0].get("block_timestamp"))
            except Exception:  # noqa: BLE001
                pass

        return AdapterResult(ok=True, source=meta, data=NormalizedTx(
            chain=Chain.TRON, tx_hash=tx_hash,
            block=block,
            timestamp=timestamp,
            success=success, method=method,
            from_addr=from_addr, to_addr=to_addr, value=value, asset_symbol=symbol,
            events=[], explorer_url=self.explorer_tx_url(tx_hash),
        ))

    # ------------------------------------------------------------ approvals
    async def approvals(self, address: str) -> AdapterResult:
        try:
            payload, meta = await self.http.get_json(
                f"/v1/accounts/{address}/transactions",
                {"only_confirmed": "true", "limit": 200},
            )
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source="trongrid")

        out: list[Approval] = []
        for tx in payload.get("data") or []:
            for contract in (tx.get("raw_data") or {}).get("contract") or []:
                if contract.get("type") != "TriggerSmartContract":
                    continue
                value = ((contract.get("parameter") or {}).get("value") or {})
                owner = hex41_to_base58(value.get("owner_address", ""))
                if owner != address:
                    continue
                data = (value.get("data") or "").lower()
                if data.startswith("0x"):
                    data = data[2:]
                selector = data[:8]
                if selector not in APPROVE_SELECTORS:
                    continue
                body = data[8:]
                if len(body) < 128:
                    continue
                spender_hex = "41" + body[24:64]
                amount_raw = str(int(body[64:128], 16))
                token = hex41_to_base58(value.get("contract_address", ""))
                symbol, decimals = KNOWN_TOKENS.get(token, (token[:8], 6))
                out.append(Approval(
                    owner=owner,
                    spender=hex41_to_base58(spender_hex),
                    asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, contract=token,
                                   symbol=symbol, decimals=decimals),
                    amount_raw=amount_raw,
                    unlimited=int(amount_raw) >= 2 ** 255,
                    tx_hash=tx.get("txID", ""),
                    timestamp=_ts(tx.get("block_timestamp")),
                    heuristic=True,
                ))
        return AdapterResult(
            ok=True, data=out, source=meta,
            warnings=["approvals decoded heuristically from approve() selectors"],
        )
