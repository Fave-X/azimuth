"""Stage 2b-3 tests: evidence-scoped follow-up answers.

The model is stubbed; what is under test is the refusal and validation logic,
and the routing/persistence contract.
"""

from __future__ import annotations

import copy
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
    def __init__(self, result: dict | None = None,
                 evidence: list[dict] | None = None) -> None:
        self.result = copy.deepcopy(RESULT) if result is None else result
        self.evidence = copy.deepcopy(EVIDENCE) if evidence is None else evidence
        self.saved_routing: list[tuple[int, dict]] = []
        self.saved_result: dict | None = None

    async def get_investigation(self, inv_id: str) -> dict[str, Any]:
        return {"id": inv_id, "status": "done", "result": self.result}

    async def list_evidence(self, inv_id: str) -> list[dict[str, Any]]:
        return self.evidence

    async def save_routing(self, inv_id: str, turn: int, payload: dict) -> None:
        self.saved_routing.append((turn, payload))

    async def save_result(self, inv_id: str, result: dict, status: str,
                          updated_at: str) -> None:
        self.saved_result = result


class FakeNexus:
    enabled = True

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls: list[dict[str, Any]] = []
        self.entry = build_entry(
            turn=0, task="followup", lane_requested="auto",
            model_served="test-model", prompt_fingerprint="fp",
            tokens_in=100, tokens_out=50, tokens_cached=0,
            latency_ms=10, request_id="req")

    async def complete_json(self, **kwargs: Any):
        self.calls.append(kwargs)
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


WALLET = "0x" + "1" * 40
SOURCE = "0x" + "2" * 40
COUNTERPARTY = "0x" + "3" * 40
TX_IN = "0x" + "a" * 64
TX_OUT = "0x" + "b" * 64


def _adi_result() -> dict[str, Any]:
    return {
        "investigation_id": "inv_test",
        "subject": {"address": WALLET, "chain": "ethereum", "kind": "address"},
        "verdict": {"score": 0, "band": "low", "confidence": "probable"},
        "coverage": {
            "chains_checked": ["ethereum"],
            "chains_unavailable": [
                {"chain": "base", "reason": "plan_not_supported"},
                {"chain": "bsc", "reason": "plan_not_supported"},
            ],
            "degraded": False,
            "truncated": {},
        },
        "claims": [{"claim_id": "c1", "text": "The wallet moved 750 ADI.",
                    "claim_type": "fact", "evidence_ids": ["ev_0002"]}],
        "fact_sheet": {
            "flows": [{
                "chain": "ethereum", "symbol": "ADI", "contract": "0xadi",
                "in": 1000.0, "out": 750.0, "net": 250.0,
                "count_in": 1, "count_out": 1,
                "usd_in": None, "usd_out": None, "balance_now": None,
            }],
            "largest_outflow": None,
            "top_inflows": [],
        },
        "transfers": [
            {
                "chain": "ethereum", "tx_hash": TX_IN,
                "timestamp": "2026-01-01T10:00:00Z", "direction": "in",
                "symbol": "ADI", "contract": "0xadi", "amount": 1000.0,
                "amount_exact": "1000", "usd_value": None,
                "from_addr": SOURCE, "to_addr": WALLET, "method": "transfer",
                "explorer_url": f"https://etherscan.io/tx/{TX_IN}",
                "evidence_id": "ev_0001",
            },
            {
                "chain": "ethereum", "tx_hash": TX_OUT,
                "timestamp": "2026-01-02T11:30:00Z", "direction": "out",
                "symbol": "ADI", "contract": "0xadi", "amount": 750.0,
                "amount_exact": "750", "usd_value": None,
                "from_addr": WALLET, "to_addr": COUNTERPARTY, "method": "swap",
                "explorer_url": f"https://etherscan.io/tx/{TX_OUT}",
                "evidence_id": "ev_0002",
            },
        ],
        "flows": [{
            "direction": "out", "chain": "ethereum", "symbol": "ADI",
            "amount": 750.0, "amount_text": "750", "usd_value": None,
            "usd_basis": "none", "counterparty": COUNTERPARTY,
            "at": "2026-01-02T11:30:00Z", "tx_hash": TX_OUT,
            "evidence_id": "ev_0002",
        }],
        "routing_log": [{"turn": 1}],
    }


def _adi_evidence() -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": "ev_0001", "kind": "transfer", "chain": "ethereum",
            "subject": WALLET, "tx_hash": TX_IN, "block": 1,
            "observed_at": "2026-01-03T00:00:00Z", "source_name": "Etherscan",
            "source_url": f"https://etherscan.io/tx/{TX_IN}", "query": {},
            "payload_sha256": "",
            "summary": f"2026-01-01T10:00:00Z ethereum in 1000 ADI from {SOURCE} to {WALLET} in {TX_IN}",
        },
        {
            "evidence_id": "ev_0002", "kind": "transfer", "chain": "ethereum",
            "subject": WALLET, "tx_hash": TX_OUT, "block": 2,
            "observed_at": "2026-01-03T00:00:00Z", "source_name": "Etherscan",
            "source_url": f"https://etherscan.io/tx/{TX_OUT}", "query": {},
            "payload_sha256": "",
            "summary": f"2026-01-02T11:30:00Z ethereum out 750 ADI from {WALLET} to {COUNTERPARTY} in {TX_OUT}",
        },
    ]


@pytest.mark.asyncio
async def test_token_question_computes_pre_outflow_balance_and_passes_validation() -> None:
    store = FakeStore(result=_adi_result(), evidence=_adi_evidence())
    nexus = FakeNexus({
        "answer": (
            f"ADI entered the wallet on 2026-01-01 10:00:00 UTC. On 2026-01-02 11:30:00 UTC, "
            f"750 ADI left to {COUNTERPARTY} in transaction {TX_OUT}. The running ADI balance "
            "was 1000 ADI before that outflow and 250 ADI after it."
        ),
        "claims": [{
            "text": (
                f"On 2026-01-02 11:30:00 UTC, 750 ADI left the wallet to {COUNTERPARTY} "
                f"in transaction {TX_OUT}; the running ADI balance was 1000 ADI before the "
                "outflow and 250 ADI after it."
            ),
            "claim_type": "fact",
            "evidence_ids": ["ev_0002"],
            "confidence": "confirmed",
        }],
        "refused": False,
    })
    response = await followup.answer(store, "inv_test", "What happened to my $ADI?", nexus)

    assert response["refused"] is False
    assert response["evidence_ids"] == ["ev_0002"]
    assert len(response["claims"]) == 1
    assert "750 ADI" in response["answer"]
    assert TX_OUT in response["answer"]
    assert COUNTERPARTY in response["answer"]

    prompt = nexus.calls[0]["messages"][1]["content"]
    assert "MATCHED TOKEN & TRANSFER LEDGER" in prompt
    assert "TOKEN FLOW SUMMARY" in prompt
    assert "date=2026-01-02 time_utc=11:30:00 UTC" in prompt
    assert "balance_before=1000 ADI" in prompt
    assert "balance_after=250 ADI" in prompt
    assert f"counterparty={COUNTERPARTY}" in prompt
    assert f"tx_hash={TX_OUT}" in prompt
    assert "evidence_id=ev_0002" in prompt


@pytest.mark.asyncio
async def test_missing_token_refusal_names_found_tokens_and_coverage() -> None:
    result = {
        "investigation_id": "inv_test",
        "subject": {"address": WALLET, "chain": "ethereum", "kind": "address"},
        "verdict": {"score": 0, "band": "low", "confidence": "probable"},
        "coverage": {
            "chains_checked": ["ethereum", "arbitrum", "polygon"],
            "chains_unavailable": [
                {"chain": "base", "reason": "plan_not_supported"},
                {"chain": "bsc", "reason": "plan_not_supported"},
            ],
            "degraded": False,
            "truncated": {},
        },
        "claims": [],
        "fact_sheet": {
            "flows": [
                {"chain": "ethereum", "symbol": "USDT", "contract": "0xusdt",
                 "in": 100.0, "out": 0.0, "net": 100.0,
                 "count_in": 1, "count_out": 0,
                 "usd_in": 100.0, "usd_out": 0.0, "balance_now": None},
                {"chain": "ethereum", "symbol": "USDC", "contract": "0xusdc",
                 "in": 0.0, "out": 25.0, "net": -25.0,
                 "count_in": 0, "count_out": 1,
                 "usd_in": 0.0, "usd_out": 25.0, "balance_now": None},
            ],
            "largest_outflow": None,
            "top_inflows": [],
        },
        "transfers": [{
            "chain": "ethereum", "tx_hash": TX_IN,
            "timestamp": "2026-01-01T10:00:00Z", "direction": "in",
            "symbol": "USDT", "contract": "0xusdt", "amount": 100.0,
            "usd_value": 100.0, "from_addr": SOURCE, "to_addr": WALLET,
            "method": "transfer", "explorer_url": f"https://etherscan.io/tx/{TX_IN}",
            "evidence_id": "ev_0001",
        }],
        "flows": [],
        "routing_log": [{"turn": 1}],
    }
    store = FakeStore(result=result, evidence=[])
    nexus = FakeNexus({"answer": "should not be called", "claims": [], "refused": True})
    response = await followup.answer(store, "inv_test", "Where did my $ADI go?", nexus)

    assert response["refused"] is True
    assert response["routing"] is None
    assert nexus.calls == []
    answer = response["answer"]
    assert "ADI" in answer
    assert "USDT" in answer and "USDC" in answer
    assert "Ethereum" in answer and "Arbitrum" in answer and "Polygon" in answer
    assert "Base" in answer and "BSC" in answer
    assert "unavailable" in answer.lower()
    assert store.result["followups"][-1]["refused"] is True
