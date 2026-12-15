"""Transaction-hash resolution: first hit wins, misses are enumerated, adapter
bugs cannot fail the run, and the extractive report for a tx is still cited.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.adapters.base import AdapterError, AdapterResult, Chain, ChainAdapter, NormalizedTx
from app.agent import synthesize
from app.agent.txlookup import resolve_tx

TX = "ab" * 32


class FakeAdapter(ChainAdapter):
    capabilities = frozenset()

    def __init__(self, chain: Chain, result: AdapterResult | None = None,
                 boom: bool = False) -> None:
        self.chain = chain
        self._result = result
        self._boom = boom
        self.calls = 0

    async def health(self) -> tuple[bool, str]:
        return True, "fake"

    async def address_overview(self, address: str) -> AdapterResult:
        return AdapterResult(ok=False)

    async def transfers(self, address: str, **_: Any) -> AdapterResult:
        return AdapterResult(ok=False)

    async def balances(self, address: str) -> AdapterResult:
        return AdapterResult(ok=False)

    async def tx(self, tx_hash: str) -> AdapterResult:
        self.calls += 1
        if self._boom:
            raise RuntimeError("adapter exploded")
        assert self._result is not None
        return self._result

    def explorer_tx_url(self, tx_hash: str) -> str:
        return ""

    def explorer_addr_url(self, address: str) -> str:
        return ""


def _miss(chain: Chain) -> AdapterResult:
    return AdapterResult(ok=False, error=AdapterError(kind="empty", detail=f"not on {chain.value}"))


def _hit(chain: Chain) -> AdapterResult:
    return AdapterResult(ok=True, data=NormalizedTx(
        chain=chain, tx_hash=TX, from_addr="from-addr", to_addr="to-addr"))


@pytest.mark.asyncio
async def test_first_hit_wins_and_attempts_are_recorded() -> None:
    tron = FakeAdapter(Chain.TRON, _miss(Chain.TRON))
    btc = FakeAdapter(Chain.BITCOIN, _hit(Chain.BITCOIN))
    thor = FakeAdapter(Chain.THORCHAIN, _miss(Chain.THORCHAIN))

    chain, result, attempts = await resolve_tx(
        [(Chain.TRON, tron), (Chain.BITCOIN, btc), (Chain.THORCHAIN, thor)], TX)
    assert chain == Chain.BITCOIN
    assert result is not None and result.data.from_addr == "from-addr"
    assert [name for name, _ in attempts] == ["tron", "bitcoin"]
    assert tron.calls == 1 and btc.calls == 1 and thor.calls == 0


@pytest.mark.asyncio
async def test_miss_returns_every_attempted_chain() -> None:
    adapters = [(Chain.TRON, FakeAdapter(Chain.TRON, _miss(Chain.TRON))),
                (Chain.BITCOIN, FakeAdapter(Chain.BITCOIN, _miss(Chain.BITCOIN))),
                (Chain.THORCHAIN, FakeAdapter(Chain.THORCHAIN, _miss(Chain.THORCHAIN)))]
    chain, result, attempts = await resolve_tx(adapters, TX)
    assert chain is None and result is None
    assert [name for name, _ in attempts] == ["tron", "bitcoin", "thorchain"]
    assert all(not r.ok for _, r in attempts)


@pytest.mark.asyncio
async def test_adapter_exception_degrades_and_continues() -> None:
    broken = FakeAdapter(Chain.TRON, boom=True)
    good = FakeAdapter(Chain.BITCOIN, _hit(Chain.BITCOIN))
    chain, result, attempts = await resolve_tx(
        [(Chain.TRON, broken), (Chain.BITCOIN, good)], TX)
    assert chain == Chain.BITCOIN and result is not None
    assert attempts[0][1].error is not None
    assert attempts[0][1].error.kind == "adapter_error"


def test_extractive_tx_report_is_cited_and_grounded() -> None:
    ctx = SimpleNamespace(
        tx_info={
            "hash": TX, "chain": "bitcoin", "block": 900001,
            "timestamp": None, "from": "bc1qfrom", "to": "bc1qto",
            "value": None, "symbol": "BTC", "evidence_id": "ev_0001",
        },
        facts={"gaps": ["transfer list truncated"], "counts": {}},
    )
    summary, claims, extractive = synthesize.extractive(ctx)
    assert extractive is True
    assert claims
    assert all(claim["evidence_ids"] == ["ev_0001"] for claim in claims)
    assert any(TX in claim["text"] for claim in claims)
    assert "bc1qfrom" in summary or "bc1qfrom" in claims[0]["text"]
