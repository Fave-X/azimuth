"""Stage 2b-1 unit tests: address intake, EVM normalization, Midgard parsing,
and absence-claim discipline on chains we cannot query.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.adapters.base import AdapterError, AssetKind, Chain, Direction, SourceMeta
from app.adapters.evm import EvmAdapter, EvmBackend
from app.adapters.http import HttpSource, SourceFailure
from app.adapters.registry import registry
from app.adapters.thorchain import _parse_actions
from app.agent import validate
from app.agent.intake import InputError, detect

EVM = "0x82fc0d5150f3548027e971ec04c065f3c93154eb"
TRON = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"
BTC = "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37"
SOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"


def test_intake_detects_four_families() -> None:
    assert detect(TRON).family == "tron"
    evm = detect(EVM.upper().replace("0X", "0x"))
    assert evm.family == "evm" and evm.address == EVM.lower()
    assert len(evm.evm_chains) == 7
    assert detect(BTC).family == "bitcoin"
    assert detect(SOL).family == "solana"


def test_intake_accepts_tx_hashes_and_rejects_garbage() -> None:
    evm_tx = detect("0x" + "ab" * 32)
    assert evm_tx.kind == "tx" and evm_tx.family == "evm" and evm_tx.chain == "ethereum"
    bare_tx = detect("AB" * 32)
    assert bare_tx.kind == "tx" and bare_tx.family == "tx"
    assert bare_tx.address == "ab" * 32
    with pytest.raises(InputError):
        detect("not-an-address")
    with pytest.raises(InputError):
        detect("0x" + "ab" * 31)


def _adapter() -> EvmAdapter:
    http = HttpSource(name="test", base_url="https://example.invalid")
    return EvmAdapter(Chain.ETHEREUM, EvmBackend(http, "Etherscan V2 (Ethereum)", keyed=True))


def test_evm_native_normalization() -> None:
    adapter = _adapter()
    subject = "0x82fc0d5150f3548027e971ec04c065f3c93154eb"
    row = {
        "hash": "0xabc", "blockNumber": "100", "timeStamp": "1700000000",
        "from": subject, "to": "0x00000000000000000000000000000000000000bb",
        "value": "1000000000000000000", "isError": "0", "functionName": "transfer",
    }
    transfer = adapter._native_transfer(subject, row)
    assert transfer is not None
    assert transfer.amount == Decimal(1)
    assert transfer.amount_raw == "1000000000000000000"
    assert transfer.asset.kind == AssetKind.NATIVE
    assert transfer.direction == Direction.OUT
    assert transfer.chain == Chain.ETHEREUM


def test_evm_token_normalization_uses_decimals() -> None:
    adapter = _adapter()
    subject = "0x82fc0d5150f3548027e971ec04c065f3c93154eb"
    row = {
        "hash": "0xdef", "blockNumber": "101", "timeStamp": "1700000100",
        "from": "0x00000000000000000000000000000000000000cc", "to": subject,
        "value": "1500000", "tokenDecimal": "6", "tokenSymbol": "usdt",
        "contractAddress": "0xdAC17F958D2ee523a2206206994597C4C231797f",
    }
    transfer = adapter._token_transfer(subject, row, 0)
    assert transfer is not None
    assert transfer.amount == Decimal("1.5")
    assert transfer.asset.symbol == "USDT"
    assert transfer.direction == Direction.IN
    assert transfer.asset.kind == AssetKind.ERC20


def test_evm_zero_value_contract_call_is_not_a_transfer() -> None:
    adapter = _adapter()
    subject = "0x82fc0d5150f3548027e971ec04c065f3c93154eb"
    row = {
        "hash": "0x1", "blockNumber": "1", "timeStamp": "1700000000",
        "from": subject, "to": "0x00000000000000000000000000000000000000bb",
        "value": "0", "isError": "0",
    }
    assert adapter._native_transfer(subject, row) is None


def test_midgard_action_parsing() -> None:
    actions = _parse_actions([{
        "type": "swap",
        "status": "success",
        "date": "1700000000000000000",
        "in": [{"txID": "0xIN", "address": "0xSENDER", "chain": "ETH",
                "coins": [{"asset": "ETH.ETH", "amount": "1000000000000000000"}]}],
        "out": [{"txID": "BTC_TX", "address": BTC, "chain": "BTC",
                 "coins": [{"asset": "BTC.BTC", "amount": "100000"}]}],
    }])
    assert len(actions) == 1
    action = actions[0]
    assert action.source_chain == "eth"
    assert action.source_tx == "0xIN"
    assert action.dest_chain == "btc"
    assert action.dest_address == BTC
    assert action.dest_tx == "BTC_TX"
    assert action.status == "success"


def test_absence_claim_on_unqueried_chain_is_rejected() -> None:
    ctx = SimpleNamespace(
        facts={},
        evidence={"ev_0001": None},
        coverage={"chains_unavailable": [{"chain": "xrp", "reason": "adapter_not_supported"}],
                  "chains_checked": ["ethereum"], "degraded": False, "truncated": {}},
    )
    claim = {
        "claim_id": "c1", "text": "There was no activity on xrp.",
        "claim_type": "fact", "evidence_ids": ["ev_0001"],
        "confidence": "confirmed", "rubric_refs": [],
    }
    assert validate.check_claim(claim, ctx, {Decimal(1)}) == "unsupported_absence"


def test_absence_claim_on_checked_chain_is_allowed() -> None:
    ctx = SimpleNamespace(
        facts={},
        evidence={"ev_0001": None},
        coverage={"chains_unavailable": [], "chains_checked": ["ethereum"],
                  "degraded": False, "truncated": {}},
    )
    claim = {
        "claim_id": "c1", "text": "There was no activity on ethereum.",
        "claim_type": "fact", "evidence_ids": ["ev_0001"],
        "confidence": "confirmed", "rubric_refs": [],
    }
    assert validate.check_claim(claim, ctx, {Decimal(1)}) is None

# ---------------------------------------------------------------- Routescan
def test_routescan_fallbacks_are_configured() -> None:
    base = registry.require(Chain.BASE)
    optimism = registry.require(Chain.OPTIMISM)
    bsc = registry.require(Chain.BSC)
    assert isinstance(base, EvmAdapter) and isinstance(optimism, EvmAdapter)
    assert base.fallbacks[0].label == "Routescan (Base)"
    assert "/8453/" in base.fallbacks[0].http.base_url
    assert [b.label for b in optimism.fallbacks] == [
        "Routescan (Optimism)", "Blockscout (Optimism)"]
    assert isinstance(bsc, EvmAdapter) and bsc.fallbacks == []


@pytest.mark.asyncio
async def test_plan_error_falls_back_and_attributes_source(monkeypatch) -> None:
    adapter = registry.require(Chain.AVALANCHE)
    assert isinstance(adapter, EvmAdapter)

    async def fake(backend, params):
        if backend is adapter.primary:
            raise SourceFailure(AdapterError(kind="plan_not_supported"))
        return [], SourceMeta(name=backend.label, url="https://example", fetched_at=datetime.now(UTC))

    monkeypatch.setattr(adapter, "_request_one", fake)
    _result, meta = await adapter._request({})
    assert meta.name == "Routescan (Avalanche)"


@pytest.mark.asyncio
async def test_all_providers_failing_degrades_without_raising(monkeypatch) -> None:
    adapter = registry.require(Chain.BASE)
    assert isinstance(adapter, EvmAdapter)

    async def fake(backend, params):
        raise SourceFailure(AdapterError(kind="plan_not_supported", detail=backend.label))

    monkeypatch.setattr(adapter, "_request_one", fake)
    result = await adapter.address_overview("0xabc")
    assert result.ok is False
    assert result.error is not None and result.error.kind == "plan_not_supported"


@pytest.mark.asyncio
async def test_routescan_rate_limit_degrades(monkeypatch) -> None:
    adapter = registry.require(Chain.AVALANCHE)
    assert isinstance(adapter, EvmAdapter)

    async def fake(backend, params):
        if backend is adapter.primary:
            raise SourceFailure(AdapterError(kind="plan_not_supported"))
        raise SourceFailure(AdapterError(kind="rate_limit", retryable=True))

    monkeypatch.setattr(adapter, "_request_one", fake)
    result = await adapter.address_overview("0xabc")
    assert result.ok is False
    assert result.error is not None and result.error.kind == "rate_limit"
