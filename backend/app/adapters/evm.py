"""EVM adapter -- Etherscan V2 with a keyless Routescan fallback.

Etherscan V2's free tier covers Ethereum, Arbitrum and Polygon. Base, Avalanche
and Optimism are answered through Routescan's Etherscan-compatible endpoint
instead; BSC stays unavailable on a free key.

One `EvmAdapter` per chain. All Etherscan calls share one `HttpSource` so the
2.5 req/s budget is global. Token balances are not fetched (no free per-token
balance feed), so a token `pct_of_balance` stays unknown instead of guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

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
    SourceMeta,
    Transfer,
    TransferPage,
)
from app.adapters.http import HttpSource, SourceFailure, result_from_error
from app.config import settings

EVM_CHAIN_IDS: dict[Chain, int] = {
    Chain.ETHEREUM: 1,
    Chain.BSC: 56,
    Chain.BASE: 8453,
    Chain.AVALANCHE: 43114,
    Chain.ARBITRUM: 42161,
    Chain.OPTIMISM: 10,
    Chain.POLYGON: 137,
}

EVM_PRIORITY: list[Chain] = [
    Chain.ETHEREUM, Chain.BSC, Chain.BASE, Chain.AVALANCHE,
    Chain.ARBITRUM, Chain.OPTIMISM, Chain.POLYGON,
]

# Chains the free Etherscan key cannot answer, served by Routescan instead.
ROUTESCAN_CHAINS: set[Chain] = {Chain.BASE, Chain.AVALANCHE, Chain.OPTIMISM}

DISPLAY: dict[Chain, str] = {
    Chain.ETHEREUM: "Ethereum", Chain.BSC: "BSC", Chain.BASE: "Base",
    Chain.AVALANCHE: "Avalanche", Chain.ARBITRUM: "Arbitrum",
    Chain.OPTIMISM: "Optimism", Chain.POLYGON: "Polygon",
}

NATIVE_ASSET: dict[Chain, tuple[str, int]] = {
    Chain.ETHEREUM: ("ETH", 18),
    Chain.BSC: ("BNB", 18),
    Chain.BASE: ("ETH", 18),
    Chain.AVALANCHE: ("AVAX", 18),
    Chain.ARBITRUM: ("ETH", 18),
    Chain.OPTIMISM: ("ETH", 18),
    Chain.POLYGON: ("POL", 18),
}

EXPLORERS: dict[Chain, str] = {
    Chain.ETHEREUM: "https://etherscan.io",
    Chain.BSC: "https://bscscan.com",
    Chain.BASE: "https://basescan.org",
    Chain.AVALANCHE: "https://snowtrace.io",
    Chain.ARBITRUM: "https://arbiscan.io",
    Chain.OPTIMISM: "https://optimistic.etherscan.io",
    Chain.POLYGON: "https://polygonscan.com",
}

APPROVAL_TOPIC = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
MAX_APPROVAL = 2 ** 255


@dataclass(slots=True)
class EvmBackend:
    http: HttpSource
    label: str  # exact source name recorded on evidence
    keyed: bool  # Etherscan needs apikey; Routescan ignores it


def _ts(seconds: str | int | None) -> datetime:
    try:
        return datetime.fromtimestamp(int(seconds or 0), tz=UTC)
    except (TypeError, ValueError, OSError):
        return datetime(1970, 1, 1, tzinfo=UTC)


def _dec(raw: str | int | None, decimals: int) -> Decimal:
    try:
        return Decimal(int(raw or 0)) / (Decimal(10) ** decimals)
    except (ValueError, TypeError):
        return Decimal(0)


def _short(address: str) -> str:
    return address.lower()


class EvmAdapter(ChainAdapter):
    capabilities = frozenset({
        Capability.ADDRESS_OVERVIEW,
        Capability.NATIVE_TRANSFERS,
        Capability.TOKEN_TRANSFERS,
        Capability.TOKEN_BALANCES,
        Capability.TX_LOOKUP,
        Capability.APPROVALS,
    })

    def __init__(self, chain: Chain, primary: EvmBackend,
                 fallbacks: list[EvmBackend] | None = None) -> None:
        self.chain = chain
        self.chain_id = EVM_CHAIN_IDS[chain]
        self.primary = primary
        self.fallbacks = fallbacks or []
        self.http = primary.http
        self.symbol, self.decimals = NATIVE_ASSET[chain]

    # ------------------------------------------------------------------ urls
    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"{EXPLORERS[self.chain]}/tx/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"{EXPLORERS[self.chain]}/address/{address}"

    async def health(self) -> tuple[bool, str]:
        label = self.primary.label
        for backend in self.fallbacks:
            label += f" + {backend.label}"
        return True, label if settings.etherscan_api_key else f"{label} (no key)"

    # --------------------------------------------------------------- helpers
    async def _request(self, params: dict[str, Any]) -> tuple[Any, SourceMeta]:
        last: SourceFailure | None = None
        try:
            return await self._request_one(self.primary, params)
        except SourceFailure as exc:
            last = exc
            if exc.error.kind != "plan_not_supported":
                raise
        for backend in self.fallbacks:
            try:
                return await self._request_one(backend, params)
            except SourceFailure as exc:
                last = exc
                if exc.error.kind != "plan_not_supported":
                    raise
        raise last or SourceFailure(AdapterError(kind="plan_not_supported",
                                                 detail="no provider covers this chain"))

    async def _request_one(self, backend: EvmBackend,
                           params: dict[str, Any]) -> tuple[Any, SourceMeta]:
        query = {"chainid": self.chain_id, **params}
        if backend.keyed:
            query["apikey"] = settings.etherscan_api_key
        payload, meta = await backend.http.get_json("", query)
        result = payload.get("result")
        status = str(payload.get("status"))
        message = str(payload.get("message") or "")

        if status == "0":
            if isinstance(result, list) or message.lower().startswith("no "):
                result = []
            else:
                lowered = (message + " " + str(result)).lower()
                if ("not supported for this chain" in lowered or "upgrade your api plan" in lowered
                        or "chain not supported" in lowered):
                    raise SourceFailure(AdapterError(
                        kind="plan_not_supported",
                        detail=f"{backend.label}: free provider does not cover this chain"))
                if "rate limit" in lowered or "too many" in lowered:
                    raise SourceFailure(AdapterError(
                        kind="rate_limit", retryable=True,
                        detail=f"{backend.label}: {message[:120]}"))
                if "invalid api" in lowered or "missing" in lowered:
                    raise SourceFailure(AdapterError(kind="auth",
                                                     detail=f"{backend.label}: {message[:120]}"))
                raise SourceFailure(AdapterError(
                    kind="schema", detail=f"{backend.label}: {(message + str(result))[:160]}"))

        return result, SourceMeta(
            name=backend.label, url=meta.url, fetched_at=meta.fetched_at,
            cache_hit=meta.cache_hit, payload_sha256=meta.payload_sha256,
        )

    # -------------------------------------------------------------- overview
    async def address_overview(self, address: str) -> AdapterResult:
        try:
            result, meta = await self._request({
                "module": "account", "action": "balance", "address": address, "tag": "latest"})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=self.chain.value)
        balance = _dec(result, self.decimals)
        return AdapterResult(ok=True, data=AddressOverview(
            address=address, chain=self.chain, native_symbol=self.symbol,
            native_balance=balance, activated=balance > 0,
            created_at=None, token_balances=[],
        ), source=meta)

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
        base = {
            "address": address, "startblock": 0, "endblock": 99999999,
            "page": 1, "offset": min(max(limit, 200), 1000), "sort": "desc",
        }
        try:
            native_rows, token_rows, meta = await self._two_calls(base)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=self.chain.value)

        transfers: list[Transfer] = []
        for row in native_rows or []:
            item = self._native_transfer(address, row)
            if item:
                transfers.append(item)
        for idx, row in enumerate(token_rows or []):
            item = self._token_transfer(address, row, idx)
            if item:
                transfers.append(item)

        if since:
            transfers = [t for t in transfers if t.timestamp >= since]
        if until:
            transfers = [t for t in transfers if t.timestamp <= until]
        if symbol:
            wanted = symbol.upper()
            transfers = [t for t in transfers if t.asset.symbol.upper() == wanted]

        transfers.sort(key=lambda t: t.timestamp, reverse=True)
        truncated = len(transfers) > limit
        page = TransferPage(transfers=transfers[:limit], truncated=truncated)
        return AdapterResult(ok=True, data=page, partial=truncated, source=meta,
                             warnings=[f"transfer list capped at {limit}"] if truncated else [])

    async def _two_calls(self, base: dict[str, Any]) -> tuple[list, list, SourceMeta | None]:
        import asyncio

        (native, native_meta), (token, _token_meta) = await asyncio.gather(
            self._request({"module": "account", "action": "txlist", **base}),
            self._request({"module": "account", "action": "tokentx", **base}),
        )
        return native or [], token or [], native_meta

    def _native_transfer(self, subject: str, row: dict[str, Any]) -> Transfer | None:
        value = int(row.get("value") or 0)
        if value <= 0:
            return None
        frm = _short(row.get("from", ""))
        to = _short(row.get("to", ""))
        subj = _short(subject)
        if frm != subj and to != subj:
            return None
        failed = str(row.get("isError")) == "1"
        return Transfer(
            chain=self.chain,
            tx_hash=row.get("hash", ""),
            log_index=None,
            block=int(row["blockNumber"]) if row.get("blockNumber") else None,
            timestamp=_ts(row.get("timeStamp")),
            from_addr=frm, to_addr=to,
            asset=AssetRef(chain=self.chain, kind=AssetKind.NATIVE, symbol=self.symbol,
                           decimals=self.decimals),
            amount_raw=str(value), amount=_dec(value, self.decimals),
            direction=Direction.OUT if frm == subj else Direction.IN,
            method=(row.get("functionName") or row.get("methodId") or "transfer")
                   + (":failed" if failed else ""),
            fee_payer=frm,
        )

    def _token_transfer(self, subject: str, row: dict[str, Any], index: int) -> Transfer | None:
        frm = _short(row.get("from", ""))
        to = _short(row.get("to", ""))
        subj = _short(subject)
        if frm != subj and to != subj:
            return None
        decimals = int(row.get("tokenDecimal") or 0)
        raw = str(row.get("value") or "0")
        return Transfer(
            chain=self.chain,
            tx_hash=row.get("hash", ""),
            log_index=index,
            block=int(row["blockNumber"]) if row.get("blockNumber") else None,
            timestamp=_ts(row.get("timeStamp")),
            from_addr=frm, to_addr=to,
            asset=AssetRef(chain=self.chain, kind=AssetKind.ERC20,
                           contract=row.get("contractAddress", ""),
                           symbol=(row.get("tokenSymbol") or "?").upper(), decimals=decimals),
            amount_raw=raw, amount=_dec(raw, decimals),
            direction=Direction.OUT if frm == subj else Direction.IN,
            method="erc20-transfer",
        )

    # ------------------------------------------------------------------- tx
    async def tx(self, tx_hash: str) -> AdapterResult:
        try:
            result, meta = await self._request({
                "module": "proxy", "action": "eth_getTransactionByHash", "txhash": tx_hash})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=self.chain.value)
        if not isinstance(result, dict):
            return AdapterResult(ok=False, error=AdapterError(kind="empty", detail="no tx"))
        block = result.get("blockNumber")
        try:
            value = Decimal(int(str(result.get("value") or "0x0"), 16)) / (Decimal(10) ** self.decimals)
        except (ValueError, TypeError):
            value = None
        return AdapterResult(ok=True, source=meta, data=NormalizedTx(
            chain=self.chain, tx_hash=tx_hash,
            block=int(block, 16) if isinstance(block, str) else None,
            timestamp=None, success=None,
            method=result.get("input", "")[:10] or None,
            from_addr=(result.get("from") or "").lower() or None,
            to_addr=(result.get("to") or "").lower() or None,
            value=value, asset_symbol=self.symbol,
            events=[], explorer_url=self.explorer_tx_url(tx_hash),
        ))

    # ------------------------------------------------------------ approvals
    async def approvals(self, address: str) -> AdapterResult:
        try:
            logs, meta = await self._request({
                "module": "logs", "action": "getLogs",
                "fromBlock": 0, "toBlock": "latest",
                "address": address, "topic0": APPROVAL_TOPIC,
            })
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=self.chain.value)
        out: list[Approval] = []
        for log in logs or []:
            topics = log.get("topics") or []
            if len(topics) < 3:
                continue
            owner = "0x" + topics[1][-40:]
            spender = "0x" + topics[2][-40:]
            amount_raw = str(int(log.get("data", "0x0"), 16))
            token = log.get("address", "")
            out.append(Approval(
                owner=owner.lower(), spender=spender.lower(),
                asset=AssetRef(chain=self.chain, kind=AssetKind.ERC20, contract=token,
                               symbol=token[:8], decimals=18),
                amount_raw=amount_raw, unlimited=int(amount_raw) >= MAX_APPROVAL,
                tx_hash=log.get("transactionHash", ""), timestamp=None, heuristic=False,
            ))
        return AdapterResult(ok=True, data=out, source=meta,
                             warnings=["ERC-20 approvals decoded from Approval logs"])
