"""EVM adapter -- Etherscan V2, one API key across chains.

One `EvmAdapter` instance per chain, all sharing a single `HttpSource` so the
2.5 req/s budget is global rather than per chain. Token balances are not fetched
(Etherscan has no free per-token balance feed), so token `pct_of_balance` stays
unknown instead of being guessed.
"""

from __future__ import annotations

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
    TokenBalance,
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

# Priority order for fan-out: where value usually is, first.
EVM_PRIORITY: list[Chain] = [
    Chain.ETHEREUM, Chain.BSC, Chain.BASE, Chain.AVALANCHE,
    Chain.ARBITRUM, Chain.OPTIMISM, Chain.POLYGON,
]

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

    def __init__(self, chain: Chain, http: HttpSource) -> None:
        self.chain = chain
        self.chain_id = EVM_CHAIN_IDS[chain]
        self.http = http
        self.symbol, self.decimals = NATIVE_ASSET[chain]

    # ------------------------------------------------------------------ urls
    def explorer_tx_url(self, tx_hash: str) -> str:
        return f"{EXPLORERS[self.chain]}/tx/{tx_hash}"

    def explorer_addr_url(self, address: str) -> str:
        return f"{EXPLORERS[self.chain]}/address/{address}"

    async def health(self) -> tuple[bool, str]:
        return True, "configured" if settings.etherscan_api_key else "missing_key"

    # --------------------------------------------------------------- helpers
    async def _call(self, params: dict[str, Any], ttl_s: int | None = None) -> Any:
        payload, meta = await self.http.get_json(
            "", {"chainid": self.chain_id, "apikey": settings.etherscan_api_key, **params},
            ttl_s=ttl_s)
        status = str(payload.get("status"))
        message = str(payload.get("message") or "")
        result = payload.get("result")
        if status == "0":
            if isinstance(result, list) or message.lower().startswith("no "):
                return []
            lowered = (message + " " + str(result)).lower()
            if "not supported for this chain" in lowered or "upgrade your api plan" in lowered:
                raise SourceFailure(AdapterError(kind="plan_not_supported",
                                                 detail="free Etherscan key does not cover this chain"))
            if "rate limit" in lowered or "too many" in lowered:
                raise SourceFailure(AdapterError(kind="rate_limit", retryable=True,
                                                 detail=message[:160]))
            if "invalid api" in lowered or "missing" in lowered:
                raise SourceFailure(AdapterError(kind="auth", detail=message[:160]))
            raise SourceFailure(AdapterError(kind="schema", detail=(message + str(result))[:200]))
        return result

    # -------------------------------------------------------------- overview
    async def address_overview(self, address: str) -> AdapterResult:
        try:
            result = await self._call({
                "module": "account", "action": "balance", "address": address, "tag": "latest"})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=f"etherscan:{self.chain.value}")
        balance = _dec(result, self.decimals)
        return AdapterResult(ok=True, data=AddressOverview(
            address=address, chain=self.chain, native_symbol=self.symbol,
            native_balance=balance, activated=balance > 0,
            created_at=None, token_balances=[],
        ), source=None)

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
            native_rows, token_rows = await self._two_calls(base)
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=f"etherscan:{self.chain.value}")

        transfers: list[Transfer] = []
        for row in native_rows or []:
            t = self._native_transfer(address, row)
            if t:
                transfers.append(t)
        for idx, row in enumerate(token_rows or []):
            t = self._token_transfer(address, row, idx)
            if t:
                transfers.append(t)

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
        return AdapterResult(ok=True, data=page, partial=truncated,
                             warnings=[f"transfer list capped at {limit}"] if truncated else [])

    async def _two_calls(self, base: dict[str, Any]) -> tuple[list, list]:
        import asyncio

        native, token = await asyncio.gather(
            self._call({"module": "account", "action": "txlist", **base}),
            self._call({"module": "account", "action": "tokentx", **base}),
        )
        return native or [], token or []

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
            result = await self._call({
                "module": "proxy", "action": "eth_getTransactionByHash", "txhash": tx_hash})
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=f"etherscan:{self.chain.value}")
        if not isinstance(result, dict):
            return AdapterResult(ok=False, error=AdapterError(kind="empty", detail="no tx"))
        block = result.get("blockNumber")
        return AdapterResult(ok=True, data=NormalizedTx(
            chain=self.chain, tx_hash=tx_hash,
            block=int(block, 16) if isinstance(block, str) else None,
            timestamp=None, success=None,
            method=result.get("input", "")[:10] or None,
            events=[], explorer_url=self.explorer_tx_url(tx_hash),
        ))

    # ------------------------------------------------------------ approvals
    async def approvals(self, address: str) -> AdapterResult:
        try:
            logs = await self._call({
                "module": "logs", "action": "getLogs",
                "fromBlock": 0, "toBlock": "latest",
                "address": address, "topic0": APPROVAL_TOPIC,
            })
        except Exception as exc:  # noqa: BLE001
            return result_from_error(exc, source=f"etherscan:{self.chain.value}")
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
        return AdapterResult(ok=True, data=out,
                             warnings=["ERC-20 approvals decoded from Approval logs"])
