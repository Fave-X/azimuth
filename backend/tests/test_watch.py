"""Wallet Watchlist tests: baseline, new alerts, dedupe, SSRF guard, test ping."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.adapters.base import AssetKind, AssetRef, Chain, Direction, Transfer, TransferPage
from app.adapters.base import AdapterResult
from app.agent import watch
from app.api import routes
from app.config import settings
from app.store.db import Store

SUBJECT = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"
OTHER = "TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5"


class FakeAdapter:
    def __init__(self, transfers: list[Transfer] | None = None) -> None:
        self.rows = list(transfers or [])
        self.calls = 0

    async def transfers(self, address: str, **_: Any) -> AdapterResult:
        self.calls += 1
        return AdapterResult(ok=True, data=TransferPage(transfers=list(self.rows)))


class FakeRegistry:
    def __init__(self, adapter: FakeAdapter) -> None:
        self.adapter = adapter

    def get(self, chain: Chain) -> FakeAdapter:
        assert chain == Chain.TRON
        return self.adapter


def _transfer(tx_hash: str, when: datetime, direction: Direction = Direction.OUT,
              amount: str = "100", symbol: str = "USDT") -> Transfer:
    outbound = direction == Direction.OUT
    return Transfer(
        chain=Chain.TRON,
        tx_hash=tx_hash,
        timestamp=when,
        from_addr=SUBJECT if outbound else OTHER,
        to_addr=OTHER if outbound else SUBJECT,
        asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, symbol=symbol, decimals=6),
        amount_raw=str(int(Decimal(amount) * 1_000_000)),
        amount=Decimal(amount),
        direction=direction,
    )


async def _fake_annotate(transfers: list[Transfer]) -> None:
    for transfer in transfers:
        if transfer.usd_value is None:
            transfer.usd_value = transfer.amount
            transfer.usd_basis = "current"


@pytest.mark.asyncio
async def test_register_watch_baselines_without_emitting_old_alerts(tmp_path, monkeypatch) -> None:
    old = _transfer("oldtx", datetime(2026, 11, 1, tzinfo=UTC))
    newer = _transfer("newertx", datetime(2026, 11, 2, tzinfo=UTC))
    adapter = FakeAdapter([old, newer])
    monkeypatch.setattr(watch, "registry", FakeRegistry(adapter))
    monkeypatch.setattr(watch.prices, "annotate", _fake_annotate)
    store = Store(tmp_path / "watch.db")
    await store.init()

    record = await watch.register_watch(store, SUBJECT, label="My TRON wallet")
    assert record["address"] == SUBJECT
    assert record["chain"] == "tron"
    assert record["label"] == "My TRON wallet"
    assert record["last_tx_hash"] == "newertx"
    assert record["last_tx_at"].startswith("2026-11-02T00:00:00")
    assert await store.list_watch_alerts() == []

    checked = await watch.check_watches(store)
    assert checked == {"checked": 1, "new_alerts": []}
    assert await store.list_watch_alerts() == []
    await store.close()


@pytest.mark.asyncio
async def test_check_watch_emits_new_alert_updates_cursor_and_dedupes(tmp_path, monkeypatch) -> None:
    base = _transfer("basetx", datetime(2026, 11, 1, tzinfo=UTC))
    adapter = FakeAdapter([base])
    monkeypatch.setattr(watch, "registry", FakeRegistry(adapter))
    monkeypatch.setattr(watch.prices, "annotate", _fake_annotate)
    store = Store(tmp_path / "watch.db")
    await store.init()
    record = await watch.register_watch(store, SUBJECT)

    fresh = _transfer("freshtx", datetime(2026, 11, 3, tzinfo=UTC), amount="250.5")
    adapter.rows = [base, fresh]
    first = await watch.check_watches(store)
    assert first["checked"] == 1
    assert len(first["new_alerts"]) == 1
    alert = first["new_alerts"][0]
    assert alert["watch_id"] == record["id"]
    assert alert["tx_hash"] == "freshtx"
    assert alert["direction"] == "out"
    assert alert["symbol"] == "USDT"
    assert alert["amount"] == "250.5"
    assert alert["usd_value"] == "250.5"
    assert alert["counterparty"] == OTHER
    assert alert["explorer_url"] == "https://tronscan.org/#/transaction/freshtx"
    assert alert["seen"] is False

    updated = await store.get_watch(record["id"])
    assert updated is not None
    assert updated["last_tx_hash"] == "freshtx"
    assert updated["last_checked_at"] is not None

    repeat = await watch.check_watches(store)
    assert repeat == {"checked": 1, "new_alerts": []}
    assert len(await store.list_watch_alerts()) == 1

    assert await store.count_unread_alerts() == 1
    await store.mark_alerts_seen()
    assert await store.count_unread_alerts() == 0
    await store.close()


@pytest.mark.parametrize("url", [
    "http://discord.com/api/webhooks/123/token",
    "https://localhost/hook",
    "https://127.0.0.1/hook",
    "https://10.0.0.5/hook",
    "https://192.168.1.10/hook",
    "https://169.254.169.254/latest/meta-data",
    "https://[::1]/hook",
    "https://internal.local/hook",
])
def test_webhook_validation_rejects_non_https_and_private_targets(url: str) -> None:
    with pytest.raises(watch.WatchError):
        watch.validate_webhook_url(url)


def test_webhook_validation_accepts_public_https() -> None:
    url = "https://discord.com/api/webhooks/123456/abcdef"
    assert watch.validate_webhook_url(url) == url
    assert watch.validate_webhook_url(None) is None
    assert watch.validate_webhook_url("   ") is None


@pytest.mark.asyncio
async def test_test_ping_creates_labelled_alert_and_sends_webhook(tmp_path, monkeypatch) -> None:
    adapter = FakeAdapter([_transfer("basetx", datetime(2026, 11, 1, tzinfo=UTC))])
    monkeypatch.setattr(watch, "registry", FakeRegistry(adapter))
    store = Store(tmp_path / "watch.db")
    await store.init()
    record = await watch.register_watch(
        store,
        SUBJECT,
        label="Ping wallet",
        webhook_url="https://discord.com/api/webhooks/123/token",
    )

    sent: list[tuple[str, dict[str, Any]]] = []

    async def fake_post(url: str, payload: dict[str, Any]) -> bool:
        sent.append((url, payload))
        return True

    monkeypatch.setattr(watch, "_post_webhook", fake_post)
    result = await watch.send_test_ping(store, record["id"])
    assert result["ok"] is True
    assert result["webhook_sent"] is True
    alert = result["alert"]
    assert alert["direction"] == "test"
    assert alert["amount"] == "[TEST ALERT]"
    assert alert["symbol"] == "TEST"
    assert alert["counterparty"] == "Azimuth test ping"
    assert alert["explorer_url"] == f"https://tronscan.org/#/address/{SUBJECT}"
    assert alert["seen"] is False
    assert len(sent) == 1
    assert "[TEST ALERT]" in sent[0][1]["content"]
    assert "content" in sent[0][1] and "embeds" in sent[0][1]
    alerts = await store.list_watch_alerts()
    assert len(alerts) == 1 and alerts[0]["id"] == alert["id"]
    assert await store.count_unread_alerts() == 1
    await store.close()


@pytest.mark.asyncio
async def test_watch_api_round_trip_and_rejects_tx_hash(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "azimuth_rate_limit_per_hour", 0)
    routes.rate_limiter.reset()
    adapter = FakeAdapter([_transfer("basetx", datetime(2026, 11, 1, tzinfo=UTC))])
    monkeypatch.setattr(watch, "registry", FakeRegistry(adapter))
    store = Store(tmp_path / "watch-api.db")
    await store.init()
    app = FastAPI()
    app.include_router(routes.router)
    app.state.store = store
    app.state.nexus = None
    app.state.tasks = {}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        bad_tx = await client.post(
            "/api/watch",
            json={"address": "0x" + "a" * 64},
        )
        assert bad_tx.status_code == 400
        bad_hook = await client.post(
            "/api/watch",
            json={"address": SUBJECT, "webhook_url": "https://127.0.0.1/hook"},
        )
        assert bad_hook.status_code == 400

        created = await client.post(
            "/api/watch",
            json={"address": SUBJECT, "label": "API wallet"},
        )
        assert created.status_code == 201
        watch_id = created.json()["id"]

        listing = await client.get("/api/watch")
        assert listing.status_code == 200
        body = listing.json()
        assert len(body["watches"]) == 1
        assert body["alerts"] == []
        assert body["unread_count"] == 0

        ping = await client.post(f"/api/watch/{watch_id}/test-ping")
        assert ping.status_code == 200
        assert ping.json()["ok"] is True
        assert ping.json()["alert"]["amount"] == "[TEST ALERT]"

        listing = await client.get("/api/watch")
        assert listing.json()["unread_count"] == 1
        read = await client.post("/api/watch/alerts/read")
        assert read.status_code == 200 and read.json() == {"ok": True}
        listing = await client.get("/api/watch")
        assert listing.json()["unread_count"] == 0

        checked = await client.post("/api/watch/check")
        assert checked.status_code == 200
        assert checked.json()["checked"] == 1

        deleted = await client.delete(f"/api/watch/{watch_id}")
        assert deleted.status_code == 200 and deleted.json() == {"deleted": True}
        assert (await client.get("/api/watch")).json()["watches"] == []
    await store.close()
