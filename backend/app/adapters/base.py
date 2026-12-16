"""Adapter contract shared by every chain integration.

An adapter never raises past its own boundary: every failure is returned as an
``AdapterResult(ok=False, error=...)`` so one broken source degrades coverage
instead of failing an investigation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Chain(StrEnum):
    TRON = "tron"
    ETHEREUM = "ethereum"
    BASE = "base"
    ARBITRUM = "arbitrum"
    OPTIMISM = "optimism"
    POLYGON = "polygon"
    BSC = "bsc"
    AVALANCHE = "avalanche"
    BITCOIN = "bitcoin"
    SOLANA = "solana"
    THORCHAIN = "thorchain"


class AssetKind(StrEnum):
    NATIVE = "native"
    TRC20 = "trc20"
    TRC10 = "trc10"
    ERC20 = "erc20"
    SPL = "spl"
    UTXO = "utxo"


class Direction(StrEnum):
    IN = "in"
    OUT = "out"
    SELF = "self"


class Capability(StrEnum):
    ADDRESS_OVERVIEW = "address_overview"
    NATIVE_TRANSFERS = "native_transfers"
    TOKEN_TRANSFERS = "token_transfers"
    TOKEN_BALANCES = "token_balances"
    TX_LOOKUP = "tx_lookup"
    APPROVALS = "approvals"
    BRIDGE_ACTIONS = "bridge_actions"


class AssetRef(BaseModel):
    chain: Chain
    kind: AssetKind
    contract: str | None = None
    symbol: str
    decimals: int = 0


class Transfer(BaseModel):
    chain: Chain
    tx_hash: str
    log_index: int | None = None
    block: int | None = None
    timestamp: datetime
    from_addr: str
    to_addr: str
    asset: AssetRef
    amount_raw: str
    amount: Decimal
    usd_value: Decimal | None = None
    usd_basis: str = "none"
    direction: Direction = Direction.OUT
    method: str | None = None
    fee_payer: str | None = None
    counterparty_label: str | None = None
    counterparty_label_source: str | None = None
    evidence_id: str = ""

    @property
    def key(self) -> str:
        return f"{self.tx_hash}:{self.log_index}:{self.asset.contract or 'native'}:{self.from_addr}:{self.to_addr}"


class TokenBalance(BaseModel):
    asset: AssetRef
    amount: Decimal
    usd_value: Decimal | None = None


class AddressOverview(BaseModel):
    address: str
    chain: Chain
    native_symbol: str = "TRX"
    native_balance: Decimal = Decimal(0)
    native_usd_value: Decimal | None = None
    activated: bool = False
    created_at: datetime | None = None
    token_balances: list[TokenBalance] = Field(default_factory=list)


class TransferPage(BaseModel):
    transfers: list[Transfer] = Field(default_factory=list)
    cursor: str | None = None
    truncated: bool = False
    window_start: datetime | None = None
    window_end: datetime | None = None


class Approval(BaseModel):
    owner: str
    spender: str
    asset: AssetRef
    amount_raw: str
    unlimited: bool
    tx_hash: str
    timestamp: datetime | None = None
    heuristic: bool = True


class NormalizedTx(BaseModel):
    chain: Chain
    tx_hash: str
    block: int | None = None
    timestamp: datetime | None = None
    success: bool | None = None
    method: str | None = None
    from_addr: str | None = None
    to_addr: str | None = None
    value: Decimal | None = None
    asset_symbol: str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    explorer_url: str = ""


class BridgeAction(BaseModel):
    source_chain: str
    source_tx: str
    dest_chain: str | None = None
    dest_address: str | None = None
    dest_tx: str | None = None
    status: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class SourceMeta(BaseModel):
    name: str
    url: str
    fetched_at: datetime
    cache_hit: bool = False
    payload_sha256: str = ""


class AdapterError(BaseModel):
    kind: str  # transient | rate_limit | auth | empty | schema | timeout
    retryable: bool = False
    detail: str = ""
    http_status: int | None = None


class AdapterResult(BaseModel):
    ok: bool
    data: Any = None
    error: AdapterError | None = None
    partial: bool = False
    cursor: str | None = None
    warnings: list[str] = Field(default_factory=list)
    source: SourceMeta | None = None


class ChainAdapter(ABC):
    chain: Chain
    capabilities: frozenset[Capability]

    @abstractmethod
    async def health(self) -> tuple[bool, str]:
        ...

    @abstractmethod
    async def address_overview(self, address: str) -> AdapterResult:
        ...

    @abstractmethod
    async def transfers(self, address: str, *, since: datetime | None = None,
                        until: datetime | None = None, symbol: str | None = None,
                        limit: int = 200, cursor: str | None = None) -> AdapterResult:
        ...

    @abstractmethod
    async def tx(self, tx_hash: str) -> AdapterResult:
        ...

    @abstractmethod
    async def balances(self, address: str) -> AdapterResult:
        ...

    async def approvals(self, address: str) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(kind="unsupported", detail="approvals not supported"))

    async def bridge_actions(self, tx_hash: str) -> AdapterResult:
        return AdapterResult(ok=False, error=AdapterError(kind="unsupported", detail="bridge actions not supported"))

    @abstractmethod
    def explorer_tx_url(self, tx_hash: str) -> str:
        ...

    @abstractmethod
    def explorer_addr_url(self, address: str) -> str:
        ...
