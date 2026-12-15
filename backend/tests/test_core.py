"""Unit tests for the pieces that must never drift: address codec, validator gate,
risk bands. Network-free by design.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from app.adapters.tron import base58_to_hex41, hex41_to_base58
from app.agent import validate
from app.agent.risk import band_for

SUBJECT = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"


def _ctx(evidence_ids: tuple[str, ...] = ("ev_0001",), coverage: dict | None = None):
    return SimpleNamespace(
        facts={},
        evidence={eid: None for eid in evidence_ids},
        coverage=coverage or {"chains_unavailable": [], "chains_checked": ["tron"],
                              "degraded": False, "truncated": {}},
    )


def _claim(text: str, ctype: str = "fact", evidence=("ev_0001",)) -> dict:
    return {"claim_id": "c1", "text": text, "claim_type": ctype,
            "evidence_ids": list(evidence), "confidence": "confirmed", "rubric_refs": []}


def test_tron_address_roundtrip() -> None:
    assert hex41_to_base58(base58_to_hex41(SUBJECT)) == SUBJECT


def test_number_grounding_is_exact() -> None:
    allowed = {Decimal("601751.597")}
    assert validate._number_grounded("601751.597", allowed)
    assert not validate._number_grounded("601752", allowed)


def test_fact_without_evidence_is_rejected() -> None:
    ctx = _ctx(evidence_ids=())
    assert validate.check_claim(_claim("A fact."), ctx, {Decimal(1)}) == "no_evidence"


def test_accusatory_language_is_rejected() -> None:
    ctx = _ctx()
    assert validate.check_claim(_claim("The thief moved the funds."), ctx,
                                {Decimal(1)}) == "accusatory_language"


def test_ungrounded_number_is_rejected() -> None:
    ctx = _ctx()
    claim = _claim("601752 USDT left the address.")
    assert validate.check_claim(claim, ctx, {Decimal("601751.597")}).startswith("numeric_grounding")


def test_absence_claim_on_unqueried_chain_is_rejected() -> None:
    ctx = _ctx(coverage={"chains_unavailable": [{"chain": "ethereum", "reason": "missing_credentials"}],
                         "chains_checked": ["tron"], "degraded": True, "truncated": {}})
    claim = _claim("There was no activity on ethereum.")
    assert validate.check_claim(claim, ctx, {Decimal(1)}) == "unsupported_absence"


def test_risk_bands() -> None:
    assert band_for(0) == "low"
    assert band_for(19) == "low"
    assert band_for(40) == "elevated"
    assert band_for(60) == "high"
    assert band_for(90) == "critical"
