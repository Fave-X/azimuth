"""Per-IP live rate limit tests. Network-free: Nexus and the loop are stubbed."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes
from app.config import settings

SUBJECT = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"


class FakeNexus:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled


class FakeStore:
    def __init__(self) -> None:
        self.created: list[str] = []

    async def create_investigation(self, inv_id: str, address: str, chain: str,
                                   created_at: Any) -> None:
        self.created.append(inv_id)

    async def save_evidence(self, inv_id: str, evidence_id: str, payload: dict) -> None:
        return None

    async def save_routing(self, inv_id: str, turn: int, payload: dict) -> None:
        return None

    async def save_claim(self, inv_id: str, claim_id: str, payload: dict) -> None:
        return None

    async def save_result(self, inv_id: str, result: dict, status: str,
                          updated_at: Any) -> None:
        return None

    async def get_investigation(self, inv_id: str) -> dict[str, Any] | None:
        if inv_id == "inv_test":
            return {"id": inv_id, "status": "done", "result": {}}
        return None


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    routes.rate_limiter.reset()
    yield
    routes.rate_limiter.reset()


def _app(enabled: bool) -> FastAPI:
    app = FastAPI()
    app.include_router(routes.router)
    app.state.nexus = FakeNexus(enabled)
    app.state.store = FakeStore()
    app.state.tasks = {}
    return app


def test_live_requests_above_hourly_cap_return_429(monkeypatch) -> None:
    monkeypatch.setattr(settings, "azimuth_rate_limit_per_hour", 2)

    async def noop(_ctx: Any) -> None:
        return None

    monkeypatch.setattr(routes.loop, "execute", noop)
    headers = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}

    with TestClient(_app(enabled=True)) as client:
        for _ in range(2):
            response = client.post(
                "/api/investigate",
                json={"subject": SUBJECT, "mode": "live"},
                headers=headers,
            )
            assert response.status_code == 202

        blocked = client.post(
            "/api/investigate",
            json={"subject": SUBJECT, "mode": "live"},
            headers=headers,
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == routes.RATE_LIMIT_DETAIL

        blocked_ask = client.post(
            "/api/investigations/inv_test/ask",
            json={"question": "What moved the balance?"},
            headers=headers,
        )
        assert blocked_ask.status_code == 429
        assert blocked_ask.json()["detail"] == routes.RATE_LIMIT_DETAIL

        other_ip = client.post(
            "/api/investigate",
            json={"subject": SUBJECT, "mode": "live"},
            headers={"X-Forwarded-For": "203.0.113.8, 10.0.0.1"},
        )
        assert other_ip.status_code == 202


def test_replay_mode_is_not_rate_limited(monkeypatch) -> None:
    monkeypatch.setattr(settings, "azimuth_rate_limit_per_hour", 1)
    headers = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}

    with TestClient(_app(enabled=False)) as client:
        for _ in range(3):
            response = client.post(
                "/api/investigate",
                json={"subject": SUBJECT, "mode": "replay"},
                headers=headers,
            )
            assert response.status_code == 202
            assert response.json()["mode"] == "replay"
