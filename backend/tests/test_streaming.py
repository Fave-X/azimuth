"""Streaming TTFT tests for all routing tasks plus non-streaming fallback."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.config import settings
from app.nexus.client import NexusClient


class FakeStreamCompletions:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs.get("stream") is True
        assert kwargs.get("stream_options") == {"include_usage": True}

        async def chunks():
            await asyncio.sleep(0.02)
            yield SimpleNamespace(
                model="test-model",
                id="req-stream",
                usage=None,
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(content='{"answer":'),
                    finish_reason=None,
                )],
            )
            yield SimpleNamespace(
                model="test-model",
                id="req-stream",
                usage=SimpleNamespace(
                    prompt_tokens=12,
                    completion_tokens=4,
                    prompt_tokens_details=None,
                ),
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(content=' "ok"}'),
                    finish_reason="stop",
                )],
            )

        return chunks()


class FakeClient:
    def __init__(self, completions) -> None:
        self.chat = SimpleNamespace(completions=completions)


@pytest.mark.asyncio
@pytest.mark.parametrize("task", ["plan", "query_gen"])
async def test_streaming_records_ttft_for_plan_and_query_gen(monkeypatch, task) -> None:
    monkeypatch.setattr(settings, "azimuth_mode", "live")
    monkeypatch.setattr(settings, "reasoning_effort", "")
    completions = FakeStreamCompletions()
    nexus = NexusClient(api_key="test-key")
    nexus._client = FakeClient(completions)

    payload, entry = await nexus.complete_json(
        task=task,
        messages=[{"role": "user", "content": "Return JSON."}],
        prompt_fingerprint="fp",
    )

    assert payload == {"answer": "ok"}
    assert entry.ttft_ms is not None
    assert entry.ttft_ms >= 0
    assert entry.tokens_in == 12
    assert entry.tokens_out == 4
    assert entry.model_served == "test-model"


class RejectingStreamCompletions:
    def __init__(self) -> None:
        self.stream_attempts = 0
        self.non_stream_calls = 0

    async def create(self, **kwargs):
        if kwargs.get("stream"):
            self.stream_attempts += 1
            request = httpx.Request("POST", "https://example.invalid/chat/completions")
            response = httpx.Response(400, request=request)
            raise openai.APIStatusError("streaming not supported", response=response, body=None)
        self.non_stream_calls += 1
        return SimpleNamespace(
            model="test-model",
            id="req-fallback",
            usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3,
                                  prompt_tokens_details=None),
            choices=[SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content='{"answer": "fallback"}'),
            )],
        )


@pytest.mark.asyncio
async def test_streaming_rejection_falls_back_to_non_streaming(monkeypatch) -> None:
    monkeypatch.setattr(settings, "azimuth_mode", "live")
    monkeypatch.setattr(settings, "reasoning_effort", "")
    completions = RejectingStreamCompletions()
    nexus = NexusClient(api_key="test-key")
    nexus._client = FakeClient(completions)

    payload, entry = await nexus.complete_json(
        task="plan",
        messages=[{"role": "user", "content": "Return JSON."}],
        prompt_fingerprint="fp",
    )

    assert payload == {"answer": "fallback"}
    assert completions.stream_attempts == 1
    assert completions.non_stream_calls == 1
    assert entry.tokens_in == 7
    assert entry.tokens_out == 3
    assert entry.ttft_ms is None
