"""Render-restart recovery: evidence snapshots and ask rehydration."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.adapters.base import AssetKind, AssetRef, Chain, Direction, Transfer
from app.agent.context import RunContext, Subject
from app.agent.evidence import Evidence
from app.agent.loop import build_result
from app.agent.states import Budget
from app.api import routes
from app.config import settings
from app.nexus.telemetry import build_entry
from app.store.db import Store

SUBJECT = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"


def test_build_result_evidence_index_has_full_proof_fields() -> None:
    async def noop(_event: str, _data: dict) -> None:
        return None

    ctx = RunContext(
        id="inv_test",
        subject_raw=SUBJECT,
        mode="replay",
        budget=Budget(
            max_llm_turns=8,
            max_tool_calls=40,
            soft_seconds=120,
            hard_seconds=180,
            synthesis_reserve_seconds=25,
        ),
        store=None,  # type: ignore[arg-type]
        nexus=None,  # type: ignore[arg-type]
        emit=noop,
    )
    ctx.subject = Subject(raw=SUBJECT, address=SUBJECT, chain="tron", family="tron")
    evidence = Evidence(
        evidence_id="ev_0001",
        kind="transfer",
        chain="tron",
        subject=SUBJECT,
        tx_hash="0xabc",
        block=123,
        observed_at=datetime(2026, 12, 16, tzinfo=UTC),
        source_name="TronGrid",
        source_url="https://tronscan.org/#/transaction/0xabc",
        query={"path": "transfers", "chain": "tron"},
        payload_sha256="deadbeef",
        summary="2026-11-07 tron out 100 USDT in 0xabc",
    )
    ctx.evidence["ev_0001"] = evidence
    ctx.add_transfer(Transfer(
        chain=Chain.TRON,
        tx_hash="0xabc",
        timestamp=datetime(2026, 11, 7, 17, 2, 27, tzinfo=UTC),
        from_addr=SUBJECT,
        to_addr="TCollector",
        asset=AssetRef(chain=Chain.TRON, kind=AssetKind.TRC20, symbol="USDT", decimals=6),
        amount_raw="100000000",
        amount=Decimal("100"),
        direction=Direction.OUT,
        evidence_id="ev_0001",
    ))
    ctx.claims = [{
        "claim_id": "c1",
        "text": "100 USDT left the address.",
        "claim_type": "fact",
        "evidence_ids": ["ev_0001"],
        "confidence": "confirmed",
        "rubric_refs": [],
    }]
    ctx.validation = {
        "claims_total": 1, "claims_kept": 1, "claims_dropped": 0,
        "drop_reasons": {}, "dropped": [],
    }
    ctx.facts = {}
    ctx.status = "done"

    result = build_result(ctx, "summary")
    entry = result["evidence_index"]["ev_0001"]
    assert entry["evidence_id"] == "ev_0001"
    assert entry["summary"] == evidence.summary
    assert entry["payload_sha256"] == "deadbeef"
    assert entry["source_name"] == "TronGrid"
    assert entry["source_url"] == "https://tronscan.org/#/transaction/0xabc"
    assert entry["observed_at"] == "2026-12-16T00:00:00Z"
    assert entry["tx_hash"] == "0xabc"
    assert entry["block"] == 123
    assert entry["query"] == {"path": "transfers", "chain": "tron"}


class FakeNexus:
    enabled = True

    def __init__(self) -> None:
        self.entry = build_entry(
            turn=0, task="followup", lane_requested="auto",
            model_served="test-model", prompt_fingerprint="fp",
            tokens_in=10, tokens_out=5, tokens_cached=0,
            latency_ms=5, request_id="req",
        )

    async def complete_json(self, **kwargs: Any):
        on_entry = kwargs.get("on_entry")
        if on_entry:
            await on_entry(self.entry)
        return {
            "answer": "100 USDT moved in 0xabc.",
            "claims": [{
                "text": "100 USDT moved in 0xabc.",
                "claim_type": "fact",
                "evidence_ids": ["ev_0001"],
                "confidence": "confirmed",
            }],
            "refused": False,
        }, self.entry


def _snapshot() -> dict[str, Any]:
    return {
        "investigation_id": "inv_wiped",
        "created_at": "2026-12-16T00:00:00Z",
        "status": "done",
        "subject": {"address": SUBJECT, "chain": "tron", "kind": "address"},
        "verdict": {"score": 40, "band": "elevated", "confidence": "confirmed"},
        "coverage": {
            "chains_checked": ["tron"], "chains_unavailable": [],
            "degraded": False, "truncated": {},
        },
        "claims": [{
            "claim_id": "c1",
            "text": "100 USDT left the address.",
            "claim_type": "fact",
            "evidence_ids": ["ev_0001"],
            "confidence": "confirmed",
            "rubric_refs": [],
        }],
        "fact_sheet": {
            "flows": [{
                "chain": "tron", "symbol": "USDT", "contract": "0xusdt",
                "in": 0.0, "out": 100.0, "net": -100.0,
                "count_in": 0, "count_out": 1,
                "usd_in": None, "usd_out": None, "balance_now": None,
            }],
            "largest_outflow": None,
            "top_inflows": [],
        },
        "transfers": [],
        "flows": [],
        "evidence_index": {
            "ev_0001": {
                "evidence_id": "ev_0001",
                "kind": "transfer",
                "chain": "tron",
                "subject": SUBJECT,
                "source_name": "TronGrid",
                "source_url": "https://tronscan.org/#/transaction/0xabc",
                "observed_at": "2026-12-16T00:00:00Z",
                "tx_hash": "0xabc",
                "block": 123,
                "payload_sha256": "deadbeef",
                "summary": "2026-11-07 tron out 100 USDT in 0xabc",
                "query": {"path": "transfers"},
            },
        },
        "routing_log": [{"turn": 1}],
    }


@pytest.mark.asyncio
async def test_ask_rehydrates_from_snapshot_after_sqlite_wipe(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "azimuth_rate_limit_per_hour", 0)
    routes.rate_limiter.reset()
    store = Store(tmp_path / "wiped.db")
    await store.init()
    app = FastAPI()
    app.include_router(routes.router)
    app.state.store = store
    app.state.nexus = FakeNexus()
    app.state.tasks = {}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/investigations/inv_wiped/ask",
            json={"question": "What moved the 100 USDT?", "result_snapshot": _snapshot()},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["refused"] is False
    assert "100 USDT" in body["answer"]
    assert body["evidence_ids"] == ["ev_0001"]

    row = await store.get_investigation("inv_wiped")
    assert row is not None
    assert row["result"]["subject"]["address"] == SUBJECT
    evidence = await store.get_evidence("inv_wiped", "ev_0001")
    assert evidence is not None
    assert evidence["summary"] == "2026-11-07 tron out 100 USDT in 0xabc"
    await store.close()
