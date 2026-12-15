"""Shared HTTP layer: pacing, retry, disk cache, and replay mode.

Every response is cached under a hash of (source, path, params) for GET and
(source, POST, path, body) for POST. In replay mode the same hash is looked up
in tests/fixtures and a miss is a hard error -- a demo must never silently
invent data.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.adapters.base import AdapterError, AdapterResult, SourceMeta
from app.config import BACKEND_DIR, settings

FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures"


class FixtureMiss(RuntimeError):
    pass


class SourceFailure(RuntimeError):
    def __init__(self, error: AdapterError):
        super().__init__(error.detail)
        self.error = error


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class HttpSource:
    name: str
    base_url: str
    cache_ttl_s: int = 600
    rate_per_s: float = 2.5
    timeout_s: float = field(default_factory=lambda: settings.http_timeout_s)
    attempts: int = 3
    headers: dict[str, str] = field(default_factory=dict)
    cache_dir: Path = field(default_factory=lambda: settings.cache_dir)
    mode: str = field(default_factory=lambda: settings.resolved_data_mode)
    _client: httpx.AsyncClient | None = None
    _sem: asyncio.Semaphore | None = None
    _last_call: float = 0.0
    _lock: asyncio.Lock | None = None

    def _ensure(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout_s,
                headers={"Accept": "application/json", **self.headers},
                follow_redirects=True,
            )
        if self._sem is None:
            self._sem = asyncio.Semaphore(4)
        if self._lock is None:
            self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _key(self, path: str, params: dict[str, Any]) -> str:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        blob = f"{self.name}|{path}|{json.dumps(clean, sort_keys=True, default=str)}"
        return hashlib.sha256(blob.encode()).hexdigest()

    def _post_key(self, path: str, body: dict[str, Any]) -> str:
        blob = f"{self.name}|POST|{path}|{json.dumps(body, sort_keys=True, default=str)}"
        return hashlib.sha256(blob.encode()).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / self.name / f"{key}.json"

    def _fixture_path(self, key: str) -> Path:
        return FIXTURES_DIR / self.name / f"{key}.json"

    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        ttl_s: int | None = None,
        absolute_url: str | None = None,
    ) -> tuple[dict[str, Any], SourceMeta]:
        return await self._request("GET", path, params=params, ttl_s=ttl_s,
                                   absolute_url=absolute_url)

    async def post_json(
        self,
        path: str,
        body: dict[str, Any],
        *,
        ttl_s: int | None = None,
    ) -> tuple[dict[str, Any], SourceMeta]:
        return await self._request("POST", path, body=body, ttl_s=ttl_s)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        ttl_s: int | None = None,
        absolute_url: str | None = None,
    ) -> tuple[dict[str, Any], SourceMeta]:
        params = params or {}
        key = self._key(path, params) if method == "GET" else self._post_key(path, body or {})
        ttl = self.cache_ttl_s if ttl_s is None else ttl_s
        url = absolute_url or f"{self.base_url}{path}"

        if self.mode == "replay":
            fixture = self._fixture_path(key)
            if not fixture.exists():
                raise FixtureMiss(f"no fixture for {self.name} {method} {path} {params or body}")
            payload = json.loads(fixture.read_text(encoding="utf-8"))
            return payload, SourceMeta(
                name=self.name, url=url, fetched_at=_now(), cache_hit=True,
                payload_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(),
            )

        cached = self._cache_path(key)
        if cached.exists():
            try:
                blob = json.loads(cached.read_text(encoding="utf-8"))
                age = time.time() - float(blob["fetched_at"])
                if age <= ttl:
                    payload = blob["payload"]
                    return payload, SourceMeta(
                        name=self.name, url=url, fetched_at=_now(), cache_hit=True,
                        payload_sha256=hashlib.sha256(
                            json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                    )
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                pass

        self._ensure()
        assert self._client is not None and self._sem is not None and self._lock is not None
        last_error: AdapterError | None = None

        for attempt in range(self.attempts):
            async with self._sem:
                async with self._lock:
                    wait = (1.0 / self.rate_per_s) - (time.monotonic() - self._last_call)
                    if wait > 0:
                        await asyncio.sleep(wait)
                    self._last_call = time.monotonic()
                try:
                    if method == "GET":
                        resp = await self._client.get(
                            path, params={k: v for k, v in params.items() if v is not None})
                    else:
                        resp = await self._client.post(path, json=body)
                except httpx.TimeoutException as exc:
                    last_error = AdapterError(kind="timeout", retryable=True, detail=str(exc))
                except httpx.HTTPError as exc:
                    last_error = AdapterError(kind="transient", retryable=True, detail=str(exc))
                else:
                    if resp.status_code == 200:
                        try:
                            payload = resp.json()
                        except ValueError:
                            last_error = AdapterError(kind="schema", detail="non-json response",
                                                      http_status=200)
                        else:
                            cached.parent.mkdir(parents=True, exist_ok=True)
                            cached.write_text(json.dumps(
                                {"fetched_at": time.time(), "payload": payload}), encoding="utf-8")
                            return payload, SourceMeta(
                                name=self.name, url=str(resp.url), fetched_at=_now(),
                                cache_hit=False,
                                payload_sha256=hashlib.sha256(resp.content).hexdigest(),
                            )
                    elif resp.status_code == 429:
                        last_error = AdapterError(kind="rate_limit", retryable=True,
                                                  detail=resp.text[:200], http_status=429)
                        retry_after = resp.headers.get("Retry-After")
                        delay = float(retry_after) if retry_after and retry_after.isdigit() else 1.5
                        await asyncio.sleep(delay * (attempt + 1))
                        continue
                    elif resp.status_code in (401, 403):
                        raise SourceFailure(AdapterError(kind="auth", detail="unauthorized",
                                                         http_status=resp.status_code))
                    elif 400 <= resp.status_code < 500:
                        raise SourceFailure(AdapterError(
                            kind="schema", detail=resp.text[:300], http_status=resp.status_code))
                    else:
                        last_error = AdapterError(kind="transient", retryable=True,
                                                  detail=resp.text[:200], http_status=resp.status_code)

            if last_error and last_error.retryable:
                await asyncio.sleep((0.4 * (2 ** attempt)) + random.uniform(0, 0.2))

        raise SourceFailure(last_error or AdapterError(kind="transient", detail="unknown"))


def result_from_error(exc: Exception, *, source: str = "") -> AdapterResult:
    if isinstance(exc, SourceFailure):
        return AdapterResult(ok=False, error=exc.error,
                             warnings=[f"{source}: {exc.error.kind}"])
    if isinstance(exc, FixtureMiss):
        return AdapterResult(ok=False, error=AdapterError(kind="replay_miss", detail=str(exc)),
                             warnings=[f"{source}: replay fixture missing"])
    return AdapterResult(ok=False, error=AdapterError(kind="adapter_error", detail=str(exc)[:300]),
                         warnings=[f"{source}: adapter error"])
