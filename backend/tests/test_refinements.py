"""Refinement tests: Solana closed accounts, SPL symbols/USD, newest-first ledger."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import main
from app.adapters.base import (
    AddressOverview,
    AssetKind,
    AssetRef,
    Chain,
    Direction,
    TokenBalance,
    Transfer,
)
from app.adapters.solana import SolanaAdapter
from app.agent.loop import _serialize_transfers
from app.enrich import prices

WALLET = "27bcoCR4viSQFfJqE3giWopgw1nGeiK7CkJH6ods7DGj"
MINT = "2zMMhcVQEXDtdE6vsFS7S7D5oUodfJHE8vd1gnBouauv"


def test_solana_closed_token_account_outflow_is_captured() -> None:
    adapter = SolanaAdapter()
    tx = {
        "slot": 123,
        "blockTime": 1700000000,
        "transaction": {"message": {"accountKeys": [WALLET, "other"]}},
        "meta": {
            "preBalances": [1000, 2000],
            "postBalances": [1000, 2000],
            "preTokenBalances": [{
                "accountIndex": 1,
                "mint": MINT,
                "owner": WALLET,
                "uiTokenAmount": {
                    "amount": "1000000000",
                    "decimals": 6,
                    "uiAmount": 1000.0,
                    "uiAmountString": "1000",
                },
            }],
            "postTokenBalances": [],
        },
    }
    transfers = adapter._deltas(WALLET, tx, "sig-closed")
    assert len(transfers) == 1
    transfer = transfers[0]
    assert transfer.direction == Direction.OUT
    assert transfer.asset.kind == AssetKind.SPL
    assert transfer.asset.contract == MINT
    assert transfer.asset.symbol == MINT[:6]
    assert transfer.amount == Decimal("1000")
    assert transfer.from_addr == WALLET


@pytest.mark.asyncio
async def test_defillama_resolves_pengu_symbol_and_usd(monkeypatch) -> None:
    key = f"solana:{MINT}"

    async def fake_defillama(keys: list[str]) -> prices.PriceQuotes:
        assert key in keys
        return prices.PriceQuotes(
            {key: Decimal("0.0123")},
            symbols={key: "PENGU"},
        )

    async def empty_coingecko(_ids: list[str]) -> dict[str, Decimal]:
        return {}

    monkeypatch.setattr(prices.book, "_defillama", fake_defillama)
    monkeypatch.setattr(prices.book, "_coingecko_batch", empty_coingecko)

    transfer = Transfer(
        chain=Chain.SOLANA, tx_hash="sig-pengu",
        timestamp=datetime.now(UTC), from_addr="multiple-accounts", to_addr=WALLET,
        asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.SPL,
                       contract=MINT, symbol=MINT[:6], decimals=6),
        amount_raw="1000000000", amount=Decimal("1000"),
        direction=Direction.IN, method="spl-transfer",
    )
    balance = TokenBalance(
        asset=AssetRef(chain=Chain.SOLANA, kind=AssetKind.SPL,
                       contract=MINT, symbol=MINT[:6], decimals=6),
        amount=Decimal("500"),
    )
    overview = AddressOverview(
        address=WALLET, chain=Chain.SOLANA, native_symbol="SOL",
        native_balance=Decimal("1"), activated=True, token_balances=[balance],
    )

    await prices.annotate([transfer], [overview])

    assert transfer.asset.symbol == "PENGU"
    assert balance.asset.symbol == "PENGU"
    assert transfer.usd_value == Decimal("12.30")
    assert transfer.usd_basis == "current"
    assert balance.usd_value == Decimal("6.15")


def test_result_transfers_are_newest_first() -> None:
    now = datetime.now(UTC)

    def transfer(tx_hash: str, minutes_ago: int) -> Transfer:
        return Transfer(
            chain=Chain.ETHEREUM, tx_hash=tx_hash,
            timestamp=now - timedelta(minutes=minutes_ago),
            from_addr="0xsubject", to_addr="0xcounterparty",
            asset=AssetRef(chain=Chain.ETHEREUM, kind=AssetKind.NATIVE,
                           symbol="ETH", decimals=18),
            amount_raw="1", amount=Decimal("1"), direction=Direction.OUT,
            evidence_id=f"ev_{minutes_ago:04d}",
        )

    rows = _serialize_transfers([
        transfer("oldest", 30),
        transfer("middle", 20),
        transfer("newest", 10),
    ])
    assert [row["tx_hash"] for row in rows] == ["newest", "middle", "oldest"]


def test_permalink_spa_route_serves_index(tmp_path, monkeypatch) -> None:
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body>Azimuth SPA</body></html>",
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "ROOT_DIR", tmp_path)

    client = TestClient(main.app)
    response = client.get("/i/inv_test123")
    assert response.status_code == 200
    assert "Azimuth SPA" in response.text
