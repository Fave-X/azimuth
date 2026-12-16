"""Stage 2b-2 unit tests: BTC UTXO deltas, OFAC parsing/matching, price
fallback semantics, and the risk signals that depend on labels.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.adapters.base import AssetKind, AssetRef, Chain, Direction, Transfer
from app.adapters.bitcoin import BitcoinAdapter
from app.agent import risk
from app.enrich import labels, prices
from app.enrich.labels import Label
from app.graph.builder import build_graph

SUBJECT = "bc1qsubject000000000000000000000000000000000"
SENDER = "bc1qsender00000000000000000000000000000000000"


def _btc_tx(*, inbound: bool) -> dict:
    if inbound:
        return {
            "txid": "tx-in", "status": {"block_height": 10, "block_time": 1700000000},
            "vin": [{"prevout": {"scriptpubkey_address": SENDER, "value": 100_000_000}}],
            "vout": [
                {"scriptpubkey_address": SUBJECT, "value": 60_000_000},
                {"scriptpubkey_address": "bc1qchange", "value": 39_000_000},
            ],
        }
    return {
        "txid": "tx-out", "status": {"block_height": 11, "block_time": 1700000100},
        "vin": [{"prevout": {"scriptpubkey_address": SUBJECT, "value": 100_000_000}}],
        "vout": [
            {"scriptpubkey_address": "bc1qrecipient", "value": 40_000_000},
            {"scriptpubkey_address": SUBJECT, "value": 59_900_000},
        ],
    }


def test_btc_inbound_delta_and_counterparty() -> None:
    adapter = BitcoinAdapter()
    transfer = adapter._delta(SUBJECT, _btc_tx(inbound=True))
    assert transfer is not None
    assert transfer.direction == Direction.IN
    assert transfer.amount == Decimal("0.6")
    assert transfer.from_addr == SENDER
    assert transfer.asset.kind == AssetKind.UTXO


def test_btc_outbound_delta_counts_change_as_inflow() -> None:
    adapter = BitcoinAdapter()
    transfer = adapter._delta(SUBJECT, _btc_tx(inbound=False))
    assert transfer is not None
    assert transfer.direction == Direction.OUT
    # Change to the subject (59,900,000) minus inputs (100,000,000) = -40,100,000 sats:
    # the recipient value plus the fee, which is the true balance delta.
    assert transfer.amount == Decimal("0.401")
    assert transfer.to_addr == "bc1qrecipient"


def test_ofac_parser_maps_chains_and_normalizes_evm() -> None:
    text = ('1,"X","Digital Currency Address - ETH 0xAbCdEf0000000000000000000000000000000001; '
            'Digital Currency Address - XBT bc1qxyz; Digital Currency Address - TRX TXYZ;"')
    parsed = labels._parse(text)
    assert "0xabcdef0000000000000000000000000000000001" in parsed["ethereum"]
    assert "bc1qxyz" in parsed["bitcoin"]
    assert "TXYZ" in parsed["tron"]


def test_ofac_lookup_marks_sanctioned_with_note(monkeypatch) -> None:
    monkeypatch.setitem(labels._ofac, "ethereum",
                        {"0xdead000000000000000000000000000000000001"})
    label = labels.lookup("ethereum", "0xDEAD000000000000000000000000000000000001")
    assert label is not None
    assert label.cls == "sanctioned"
    assert label.source == "OFAC SDN"
    assert "not a compliance determination" in label.note


def test_curated_label_carries_source() -> None:
    label = labels.lookup("ethereum", "0x28c6c06298d514db089934071355e5743bf21d60")
    assert label is not None and label.label == "Binance 14"
    assert label.source == "Etherscan public nametag"


@pytest.mark.asyncio
async def test_price_fallback_sets_basis(monkeypatch) -> None:
    async def no_llama(keys):
        return {}

    async def cg(ids):
        return {"coingecko:ethereum": Decimal("2000")}

    monkeypatch.setattr(prices.book, "_defillama", no_llama)
    monkeypatch.setattr(prices.book, "_coingecko_batch", cg)

    transfer = Transfer(
        chain=Chain.ETHEREUM, tx_hash="0x1",
        timestamp=datetime.now(UTC), from_addr="0xa", to_addr="0xb",
        asset=AssetRef(chain=Chain.ETHEREUM, kind=AssetKind.NATIVE, symbol="ETH", decimals=18),
        amount_raw="1000000000000000000", amount=Decimal("1"),
        direction=Direction.OUT,
    )
    await prices.annotate([transfer])
    assert transfer.usd_value == Decimal("2000.00")
    assert transfer.usd_basis == "current"


@pytest.mark.asyncio
async def test_missing_price_stays_none(monkeypatch) -> None:
    async def empty(keys):
        return {}

    monkeypatch.setattr(prices.book, "_defillama", empty)
    monkeypatch.setattr(prices.book, "_coingecko_batch", empty)

    transfer = Transfer(
        chain=Chain.ETHEREUM, tx_hash="0x2",
        timestamp=datetime.now(UTC), from_addr="0xa", to_addr="0xb",
        asset=AssetRef(chain=Chain.ETHEREUM, kind=AssetKind.ERC20,
                       contract="0xunknown", symbol="???", decimals=18),
        amount_raw="1", amount=Decimal("1"), direction=Direction.OUT,
    )
    await prices.annotate([transfer])
    assert transfer.usd_value is None
    assert transfer.usd_basis == "none"


def _facts() -> dict:
    return {
        "counts": {"transfers": 5, "in": 2, "out": 3, "unique_counterparties": 2},
        "largest_outflow": None,
        "timing": {},
        "dormancy": {"gap_days": None},
        "dust": {"tiny_native_in": 0, "trc10_in": 0},
        "coverage": {"degraded": False, "truncated": {}},
    }


def _transfer(to_addr: str, direction: Direction, ts: datetime,
              amount: str = "1") -> Transfer:
    return Transfer(
        chain=Chain.ETHEREUM, tx_hash=f"0x{to_addr[-4:]}",
        timestamp=ts, from_addr="0xsubject" if direction == Direction.OUT else to_addr,
        to_addr=to_addr if direction == Direction.OUT else "0xsubject",
        asset=AssetRef(chain=Chain.ETHEREUM, kind=AssetKind.NATIVE, symbol="ETH", decimals=18),
        amount_raw=amount, amount=Decimal(amount), direction=direction,
    )


def test_graph_ranks_usd_flows_and_excludes_trc10_spam() -> None:
    now = datetime.now(UTC)
    subject = "TSubject"
    collector = "TCollector"
    spam = "TSpam"
    usdt = Transfer(
        chain=Chain.TRON, tx_hash="0xusdt", timestamp=now,
        from_addr=subject, to_addr=collector,
        asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, symbol="USDT", decimals=6),
        amount_raw="601751597000", amount=Decimal("601751.597"),
        direction=Direction.OUT, usd_value=Decimal("601751.60"), usd_basis="current",
    )
    dust = Transfer(
        chain=Chain.TRON, tx_hash="0xspam", timestamp=now,
        from_addr=spam, to_addr=subject,
        asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC10, symbol="TRC10:1004295",
                       decimals=0),
        amount_raw="22417831544", amount=Decimal("22417831544"),
        direction=Direction.IN,
    )
    graph = build_graph(subject, [usdt, dust])
    assert [edge["tx_hashes"][0] for edge in graph["edges"]] == ["0xusdt"]
    assert collector in {node["address"] for node in graph["nodes"]}
    assert spam not in {node["address"] for node in graph["nodes"]}


def test_r1_fires_on_sanctioned_counterparty() -> None:
    label = Label(address="0xbad", chain="ethereum", label="OFAC SDN match",
                  cls="sanctioned", source="OFAC SDN", note="address match")
    verdict = risk.evaluate(_facts(), [], [], {("ethereum", "0xbad"): label})
    assert [row["id"] for row in verdict["fired"]] == ["R1"]
    assert verdict["band"] == "elevated"


def test_r3_fires_on_mixer_outflow() -> None:
    now = datetime.now(UTC)
    label = Label(address="0xmixer", chain="ethereum", label="Tornado Cash router",
                  cls="mixer", source="OFAC SDN / public record")
    transfer = _transfer("0xmixer", Direction.OUT, now)
    verdict = risk.evaluate(_facts(), [transfer], [], {("ethereum", "0xmixer"): label})
    assert "R3" in [row["id"] for row in verdict["fired"]]


def test_r7_fires_on_bridge_roundtrip() -> None:
    now = datetime.now(UTC)
    label = Label(address="0xbridge", chain="ethereum", label="THORChain router",
                  cls="bridge", source="THORChain documentation")
    out = _transfer("0xbridge", Direction.OUT, now)
    back = _transfer("0xbridge", Direction.IN, now + timedelta(days=1))
    verdict = risk.evaluate(_facts(), [out, back], [], {("ethereum", "0xbridge"): label})
    assert "R7" in [row["id"] for row in verdict["fired"]]


def test_r5_suppressed_for_sustained_exchange_volume() -> None:
    now = datetime.now(UTC)
    outs = [_transfer(f"0x{index:04d}", Direction.OUT, now + timedelta(seconds=index))
            for index in range(60)]
    verdict = risk.evaluate(_facts(), outs, [], {})
    r5 = next(row for row in verdict["checked"] if row["id"] == "R5")
    assert r5["fired"] is False
    assert "suppressed" in r5["detail"]


def test_r5_still_fires_for_a_small_wallet_burst() -> None:
    now = datetime.now(UTC)
    outs = [_transfer(f"0x{index:04d}", Direction.OUT, now + timedelta(seconds=index))
            for index in range(12)]
    verdict = risk.evaluate(_facts(), outs, [], {})
    assert "R5" in [row["id"] for row in verdict["fired"]]
