"""Nexus Auto client: two lanes, measured telemetry, explicit failure paths.

`auto` is sent verbatim. `response.model` is the proof of which model served the
turn and is recorded on every call, including failed attempts.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Awaitable, Callable

import openai
from openai import AsyncOpenAI

from app.config import settings
from app.nexus.policy import Lane, lane_for
from app.nexus.telemetry import RoutingLogEntry, build_entry

EntryHook = Callable[[RoutingLogEntry], Awaitable[None]]


class NexusError(RuntimeError):
    def __init__(self, message: str, entry: RoutingLogEntry | None = None) -> None:
        super().__init__(message)
        self.entry = entry


def extract_json(text: str) -> dict[str, Any]:
    """Lenient JSON extraction from a model response."""
    if not text:
        raise ValueError("empty response")
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no json object in response")
    return json.loads(cleaned[start:end + 1])


class NexusClient:
    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = settings.fireworks_api_key if api_key is None else api_key
        self.enabled = bool(self._api_key) and settings.azimuth_mode == "live"
        self.turn = 0
        self._client: AsyncOpenAI | None = None
        if self.enabled:
            self._client = AsyncOpenAI(
                api_key=self._api_key,
                base_url=settings.fireworks_base_url,
                timeout=settings.model_timeout_s,
                max_retries=0,
            )

    @property
    def mode(self) -> str:
        return "live" if self.enabled else "replay"

    def _model_for(self, lane: Lane) -> str:
        return settings.lane_fast if lane == Lane.FAST else settings.lane_auto

    async def complete(
        self,
        *,
        task: str,
        messages: list[dict[str, Any]],
        lane: Lane | None = None,
        max_tokens: int = 900,
        temperature: float = 0.2,
        prompt_fingerprint: str = "",
        on_entry: EntryHook | None = None,
    ) -> tuple[str, RoutingLogEntry]:
        if not self.enabled or self._client is None:
            raise NexusError("Nexus is not configured (FIREWORKS_API_KEY missing or mode=replay)")

        requested = lane or lane_for(task)
        other = Lane.AUTO if requested == Lane.FAST else Lane.FAST
        attempts: list[tuple[Lane, str, str | None]] = [
            (requested, self._model_for(requested), None),
            (other, self._model_for(other), f"{requested.value}->{other.value} after error"),
        ]

        last_error: NexusError | None = None

        extra: dict[str, Any] = {}
        if settings.reasoning_effort:
            extra["reasoning_effort"] = settings.reasoning_effort

        for lane_try, model, fallback in attempts:
            self.turn += 1
            started = time.perf_counter()
            try:
                response = await self._client.chat.completions.create(
                    model=model,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    **extra,
                )
            except (openai.APIStatusError, openai.APITimeoutError, openai.APIConnectionError) as exc:
                elapsed = int((time.perf_counter() - started) * 1000)
                status = getattr(exc, "status_code", None)
                entry = build_entry(
                    turn=self.turn, task=task, lane_requested=requested.value,
                    model_served=model, prompt_fingerprint=prompt_fingerprint,
                    tokens_in=0, tokens_out=0, tokens_cached=None,
                    latency_ms=elapsed, request_id=None, fallback=fallback,
                    error=f"{type(exc).__name__}:{status or ''} {str(exc)[:120]}",
                )
                if on_entry:
                    await on_entry(entry)
                last_error = NexusError(str(exc)[:300], entry)
                if status in (400, 401, 403, 404):
                    raise last_error from exc
                continue

            elapsed = int((time.perf_counter() - started) * 1000)
            usage = response.usage
            tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
            tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
            details = getattr(usage, "prompt_tokens_details", None)
            cached = getattr(details, "cached_tokens", None) if details is not None else None
            if cached is None:
                cached = getattr(usage, "cached_tokens", None)
            cached = int(cached) if isinstance(cached, int) else None

            entry = build_entry(
                turn=self.turn, task=task, lane_requested=requested.value,
                model_served=response.model or model,
                prompt_fingerprint=prompt_fingerprint,
                tokens_in=tokens_in, tokens_out=tokens_out, tokens_cached=cached,
                latency_ms=elapsed, request_id=getattr(response, "id", None),
                fallback=fallback,
            )
            if on_entry:
                await on_entry(entry)

            text = response.choices[0].message.content if response.choices else ""
            finish = response.choices[0].finish_reason if response.choices else None
            if finish == "length":
                last_error = NexusError("truncated by max_tokens", entry)
                continue
            if not text or not text.strip():
                last_error = NexusError("empty completion", entry)
                continue
            return text, entry

        raise last_error or NexusError("Nexus call failed")

    async def complete_json(
        self,
        *,
        task: str,
        messages: list[dict[str, Any]],
        lane: Lane | None = None,
        max_tokens: int = 900,
        temperature: float = 0.2,
        prompt_fingerprint: str = "",
        on_entry: EntryHook | None = None,
    ) -> tuple[dict[str, Any], RoutingLogEntry]:
        text, entry = await self.complete(
            task=task, messages=messages, lane=lane, max_tokens=max_tokens,
            temperature=temperature, prompt_fingerprint=prompt_fingerprint,
            on_entry=on_entry,
        )
        try:
            return extract_json(text), entry
        except (ValueError, json.JSONDecodeError) as exc:
            raise NexusError(f"model returned non-JSON: {exc}", entry) from exc

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.close()
