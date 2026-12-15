"""Golden replay: recorded bundles, structural assertions, and fixture replay
without any network access.
"""

from __future__ import annotations

import re

import pytest

from app.adapters.http import FixtureMiss, HttpSource
from app.adapters.registry import registry
from app.agent.context import RunContext
from app.agent.loop import execute
from app.agent.states import Budget
from app.config import settings
from app.enrich import labels
from app.nexus.client import NexusClient
from app.replay import load, subjects
from app.store.db import Store

GOLDEN = [
    "0x82fc0d5150f3548027e971ec04c065f3c93154eb",
    "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37",
    "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
    "TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk",
    "0x28c6c06298d514db089934071355e5743bf21d60",
    "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa",
]

BLOCKLIST = re.compile(r"\b(thief|thieves|hacker|stole|stolen|launderer|scammer|criminal)\b",
                       re.IGNORECASE)


def test_all_golden_bundles_exist() -> None:
    recorded = set(subjects())
    missing = [subject for subject in GOLDEN if subject not in recorded]
    assert not missing, f"missing replay bundles: {missing}"


@pytest.mark.parametrize("subject", GOLDEN)
def test_bundle_is_self_consistent(subject: str) -> None:
    bundle = load(subject)
    assert bundle is not None
    result = bundle["result"]
    assert result["status"] in {"done", "partial"}
    assert result["claims"], "a bundle with no claims is not a usable demo"
    for claim in result["claims"]:
        if claim["claim_type"] == "fact":
            assert claim["evidence_ids"], f"uncited fact claim: {claim['text'][:60]}"
        assert not BLOCKLIST.search(claim["text"])
    assert not BLOCKLIST.search(result["summary"])
    assert result["routing_log"], "routing log must be recorded"
    assert all(row.get("model_served") for row in result["routing_log"])
    assert bundle["evidence"], "evidence rows must be bundled for the drawer"


def test_case1_bundle_states_unchecked_chains() -> None:
    result = load(GOLDEN[0])["result"]
    unavailable = {row["chain"] for row in result["coverage"]["chains_unavailable"]}
    assert {"doge", "litecoin", "bitcoin-cash", "xrp"} <= unavailable
    assert "ethereum" in result["coverage"]["chains_checked"]


def test_case3_bundles_are_low_and_disclose_volume() -> None:
    for subject in (GOLDEN[4], GOLDEN[5]):
        result = load(subject)["result"]
        assert result["verdict"]["band"] == "low"
        assert any("volume alone is not a risk signal" in claim["text"].lower()
                   for claim in result["claims"])


@pytest.mark.asyncio
async def test_replay_miss_fails_loudly() -> None:
    source = HttpSource(name="unrecorded", base_url="https://example.invalid", mode="replay")
    with pytest.raises(FixtureMiss):
        await source.get_json("/not-recorded")


@pytest.mark.asyncio
async def test_fixture_replay_runs_without_network(tmp_path, monkeypatch) -> None:
    # Put every adapter source and the price book into replay mode.
    sources = list(registry._sources)  # noqa: SLF001
    for adapter in registry._adapters.values():
        http = getattr(adapter, "http", None)
        if http is not None:
            sources.append(http)
    for source in {id(s): s for s in sources}.values():
        source.mode = "replay"

    from app.enrich.prices import book
    book.http.mode = "replay"

    async def no_ofac() -> bool:
        return True

    monkeypatch.setattr(labels, "ensure_loaded", no_ofac)
    monkeypatch.setattr(settings, "azimuth_mode", "replay")

    import httpx

    def blocked(*_args, **_kwargs):
        raise AssertionError("network access during replay")

    monkeypatch.setattr(httpx.AsyncClient, "get", blocked)
    monkeypatch.setattr(httpx.AsyncClient, "post", blocked)

    store = Store(tmp_path / "replay.db")
    await store.init()
    nexus = NexusClient(api_key="")

    async def emit(_event: str, _data: dict) -> None:
        return None

    ctx = RunContext(
        id="replay_test", subject_raw=GOLDEN[2], mode="replay",
        budget=Budget(max_llm_turns=8, max_tool_calls=40, soft_seconds=120,
                      hard_seconds=180, synthesis_reserve_seconds=25),
        store=store, nexus=nexus, emit=emit,
    )
    await execute(ctx)
    assert ctx.status in {"done", "partial"}
    assert ctx.claims, "extractive replay should still produce cited claims"
    assert ctx.coverage["chains_checked"] == ["tron"]
    await store.close()
