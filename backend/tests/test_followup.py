"""Stage 2b-3 tests: evidence-scoped follow-up answers.

The model is stubbed; what is under test is the refusal and validation logic,
and the routing/persistence contract.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.agent import followup
from app.nexus.telemetry import build_entry

FACTS = {
    "subject": {"address": "TSubject", "chain": "tron"},
    "counts": {"transfers": 3, "in": 1, "out": 2, "unique_counterparties": 2},
    "largest_outflow": {
        "tx_hash": "0xabc", "chain": "tron", "symbol": "USDT",
        "amount": 601751.597, "pct_of_balance": 100.0, "balance_now": 0,
        "to": "TCounterparty", "at": "2026-11-07T17:02:27Z", "block": 1,
        "evidence_id": "ev_0001",
    },
    "timing": {}, "dormancy": {"gap_days": None},
    "dust": {"tiny_native_in": 0, "trc10_in": 0},
    "gaps": [], "labels": [],
}

EVIDENCE = [{
    "evidence_id": "ev_0001", "kind": "transfer", "chain": "tron",
    "subject": "TSubject", "tx_hash": "0xabc", "block": 1,
    "observed_at": "2026-12-15T00:00:00Z", "source_name": "TronGrid",
    "source_url": "https://tronscan.org/#/transaction/0xabc",
    "query": {}, "payload_sha256": "",
    "summary": "2026-11-07T17:02:27Z tron out 601751.597 USDT from TSubject to TCounterparty in 0xabc",
}]

RESULT = {
    "investigation_id": "inv_test",
    "subject": {"address": "TSubject", "chain": "tron", "kind": "address"},
    "verdict": {"score": 40, "band": "elevated", "confidence": "confirmed"},
    "coverage": {"chains_checked": ["tron"], "chains_unavailable": [],
                 "degraded": False, "truncated": {}},
    "claims": [{"claim_id": "c1", "text": "601751.597 USDT left in 0xabc.",
                "claim_type": "fact", "evidence_ids": ["ev_0001"]}],
    "fact_sheet": FACTS,
    "routing_log": [{"turn": 1}, {"turn": 2}, {"turn": 3}],
}


class FakeStore:
    def __init__(self) -> None:
        self.saved_routing: list[tuple[int, dict]] = []
        self.saved_result: dict | None = None

    async def get_investigation(self, inv_id: str) -> dict[str, Any]:
        return {"id": inv_id, "status": "done", "result": RESULT}

    async def list_evidence(self, inv_id: str) -> list[dict[str, Any]]:
        return EVIDENCE

    async def save_routing(self, inv_id: str, turn: int, payload: dict) -> None:
        self.saved_routing.append((turn, payload))

    async def save_result(self, inv_id: str, result: dict, status: str,
                          updated_at: str) -> None:
        self.saved_result = result


class FakeNexus:
    enabled = True

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.entry = build_entry(
            turn=0, task="followup", lane_requested="auto",
            model_served="test-model", prompt_fingerprint="fp",
            tokens_in=100, tokens_out=50, tokens_cached=0,
            latency_ms=10, request_id="req")

    async def complete_json(self, **kwargs: Any):
        on_entry = kwargs.get("on_entry")
        if on_entry:
            await on_entry(self.entry)
        return self.payload, self.entry


@pytest.mark.asyncio
async def test_supported_question_returns_cited_answer() -> None:
    store = FakeStore()
    nexus = FakeNexus({
        "answer": "The USDT balance left in 0xabc: 601751.597 USDT.",
        "claims": [{"text": "601751.597 USDT left in 0xabc.", "claim_type": "fact",
                    "evidence_ids": ["ev_0001"], "confidence": "confirmed"}],
        "refused": False,
    })
    response = await followup.answer(store, "inv_test", "which tx moved the balance?", nexus)
    assert response["refused"] is False
    assert response["evidence_ids"] == ["ev_0001"]
    assert len(response["claims"]) == 1
    assert response["routing"]["task"] == "followup"
    assert store.saved_routing and store.saved_routing[0][0] == 4


@pytest.mark.asyncio
async def test_out_of_scope_question_refuses() -> None:
    store = FakeStore()
    nexus = FakeNexus({"answer": "The owner is Alice.", "claims": [], "refused": True})
    response = await followup.answer(store, "inv_test", "who owns the address?", nexus)
    assert response["refused"] is True
    assert response["answer"] == followup.REFUSAL
    assert response["claims"] == []


@pytest.mark.asyncio
async def test_ungrounded_number_refuses() -> None:
    store = FakeStore()
    nexus = FakeNexus({
        "answer": "Exactly 999999 USDT left the address.",
        "claims": [{"text": "999999 USDT left.", "claim_type": "fact",
                    "evidence_ids": ["ev_0001"], "confidence": "confirmed"}],
        "refused": False,
    })
    response = await followup.answer(store, "inv_test", "how much left?", nexus)
    assert response["refused"] is True
    assert response["refusal_reason"].startswith("numeric_grounding")


@pytest.mark.asyncio
async def test_accusatory_answer_refuses() -> None:
    store = FakeStore()
    nexus = FakeNexus({
        "answer": "The thief stole 601751.597 USDT.",
        "claims": [], "refused": False,
    })
    response = await followup.answer(store, "inv_test", "what happened?", nexus)
    assert response["refused"] is True
    assert response["refusal_reason"] == "accusatory_language"


@pytest.mark.asyncio
async def test_answer_without_evidence_is_refused_but_kept_claims_are_filtered() -> None:
    store = FakeStore()
    nexus = FakeNexus({
        "answer": "601751.597 USDT left in 0xabc.",
        "claims": [{"text": "A claim with no evidence.", "claim_type": "fact",
                    "evidence_ids": [], "confidence": "confirmed"}],
        "refused": False,
    })
    response = await followup.answer(store, "inv_test", "what left?", nexus)
    assert response["refused"] is False
    assert response["claims"] == []
