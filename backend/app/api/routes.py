"""HTTP routes."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import deque
from threading import Lock
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.adapters.registry import registry
from app.agent import followup, intake, loop, watch
from app.agent.context import RunContext
from app.agent.llm import PROMPT_FINGERPRINT
from app.agent.prompts import PROMPT_VERSION
from app.agent.states import Budget, utcnow
from app.api.schemas import AskRequest, InvestigateRequest, InvestigateResponse, WatchRequest
from app.api.sse import encode, hub
from app.config import settings
from app.enrich import labels as label_store
from app import replay as replay_store

router = APIRouter(prefix="/api")

RATE_LIMIT_DETAIL = (
    "Hourly live investigation limit reached for this IP. "
    "Try again shortly or use a built-in demo case."
)


class SlidingWindowRateLimiter:
    """Small in-memory per-key sliding window; adequate for a single instance."""

    def __init__(self, window_seconds: float = 3600.0) -> None:
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def allow(self, key: str, limit: int, now: float | None = None) -> bool:
        if limit <= 0:
            return True
        stamp = time.monotonic() if now is None else now
        cutoff = stamp - self.window_seconds
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(stamp)
            return True


rate_limiter = SlidingWindowRateLimiter()


def _client_ip(request: Request) -> str:
    """First X-Forwarded-For hop (Render/Railway proxy), then direct peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_live_rate_limit(request: Request) -> None:
    limit = settings.azimuth_rate_limit_per_hour
    if limit <= 0:
        return
    if not rate_limiter.allow(_client_ip(request), limit):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_DETAIL)


DEMO_CASES = [
    {
        "id": "thorchain-2026-05",
        "label": "THORChain Exploit (EVM Leg)",
        "subject": "0x82fc0d5150f3548027e971ec04c065f3c93154eb",
        "chain": "ethereum",
        "available": True,
        "note": "scans EVM chains; DOGE/LTC/BCH/XRP are not integrated",
    },
    {
        "id": "thorchain-btc-leg",
        "label": "THORChain exploit — BTC leg",
        "subject": "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37",
        "chain": "bitcoin",
        "available": True,
        "note": "Bitcoin leg via mempool.space",
    },
    {
        "id": "tron-drain-2026-11",
        "label": "TRON USDT drain, November 2026",
        "subject": "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
        "chain": "tron",
        "available": True,
        "note": "live end-to-end",
    },
    {
        "id": "tron-fee-wallet-2026-11",
        "label": "TRON drain network fee wallet",
        "subject": "TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk",
        "chain": "tron",
        "available": True,
        "note": "same network, wider fan-out",
    },
    {
        "id": "benign-binance14",
        "label": "Benign exchange hot wallet — Binance 14",
        "subject": "0x28c6c06298d514db089934071355e5743bf21d60",
        "chain": "ethereum",
        "available": True,
        "note": "expected low risk; label source Etherscan nametag",
    },
    {
        "id": "benign-bybit-tron",
        "label": "Benign exchange hot wallet — Bybit (TRON)",
        "subject": "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa",
        "chain": "tron",
        "available": True,
        "note": "expected low risk; label source Bitquery",
    },
]


@router.post("/investigate", response_model=InvestigateResponse, status_code=202)
async def investigate(req: InvestigateRequest, request: Request) -> InvestigateResponse:
    try:
        subject = intake.detect(req.subject)
    except intake.InputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    mode = req.mode or settings.azimuth_mode
    nexus = request.app.state.nexus
    if mode == "live" and not nexus.enabled:
        mode = "replay"
    if mode == "live":
        _enforce_live_rate_limit(request)

    inv_id = "inv_" + secrets.token_hex(8)
    store = request.app.state.store

    # Zero-key replay: serve the recorded bundle directly, no network at all.
    bundle = None
    if mode == "replay" and not nexus.enabled:
        bundle = replay_store.load(subject.address)
        if bundle is None:
            raise HTTPException(
                status_code=409,
                detail="replay mode has no recorded run for this subject; "
                       "use a demo case or run with a Fireworks key")

    await store.create_investigation(inv_id, subject.address, subject.chain, utcnow())
    hub.create(inv_id)

    if bundle is not None:
        result = replay_store.materialise(bundle, inv_id)
        for ev in bundle.get("evidence", []):
            if ev.get("evidence_id"):
                await store.save_evidence(inv_id, ev["evidence_id"], ev)
        for entry in result.get("routing_log", []):
            await store.save_routing(inv_id, int(entry.get("turn") or 0), entry)
        for claim in result.get("claims", []):
            await store.save_claim(inv_id, claim.get("claim_id", ""), claim)
        await store.save_result(inv_id, result, result.get("status", "done"), utcnow())
        await hub.publish(inv_id, "done", {
            "status": result.get("status", "done"),
            "metrics": result.get("metrics"),
            "investigation_id": inv_id,
            "replay": True,
        })
        return InvestigateResponse(
            investigation_id=inv_id,
            stream=f"/api/investigations/{inv_id}/stream",
            mode="replay",
        )

    budget = Budget(
        max_llm_turns=settings.max_llm_turns,
        max_tool_calls=settings.max_tool_calls,
        soft_seconds=req.budget.max_seconds if req.budget else settings.soft_seconds,
        hard_seconds=settings.hard_seconds,
        synthesis_reserve_seconds=settings.synthesis_reserve_seconds,
    )

    async def emit(event: str, data: dict[str, Any]) -> None:
        await hub.publish(inv_id, event, data)

    ctx = RunContext(
        id=inv_id,
        subject_raw=req.subject.strip(),
        mode=mode,
        budget=budget,
        store=store,
        nexus=nexus,
        emit=emit,
    )
    task = asyncio.create_task(loop.execute(ctx), name=inv_id)
    request.app.state.tasks[inv_id] = task
    return InvestigateResponse(
        investigation_id=inv_id,
        stream=f"/api/investigations/{inv_id}/stream",
        mode=mode,
    )


@router.get("/investigations/{inv_id}/stream")
async def stream(inv_id: str, request: Request) -> StreamingResponse:
    store = request.app.state.store
    existing = await store.get_investigation(inv_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="unknown investigation")
    queue = hub.subscribe(inv_id)

    async def generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield encode(item["event"], item["data"])
                if item["event"] == "done":
                    break
        finally:
            hub.unsubscribe(inv_id, queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "Connection": "keep-alive"},
    )


@router.get("/investigations/{inv_id}")
async def get_investigation(inv_id: str, request: Request) -> dict[str, Any]:
    row = await request.app.state.store.get_investigation(inv_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown investigation")
    if row.get("result") is None:
        return {"investigation_id": inv_id, "status": row["status"], "result": None}
    return {"investigation_id": inv_id, "status": row["status"], "result": row["result"]}


@router.get("/investigations/{inv_id}/evidence/{evidence_id}")
async def get_evidence(inv_id: str, evidence_id: str, request: Request) -> dict[str, Any]:
    row = await request.app.state.store.get_evidence(inv_id, evidence_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown evidence")
    return row


@router.post("/investigations/{inv_id}/ask")
async def ask(inv_id: str, req: AskRequest, request: Request) -> dict[str, Any]:
    store = request.app.state.store
    if await store.get_investigation(inv_id) is None:
        if req.result_snapshot is None:
            raise HTTPException(status_code=404, detail="unknown investigation")
        try:
            await followup.rehydrate(store, inv_id, req.result_snapshot)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    nexus = request.app.state.nexus
    if getattr(nexus, "enabled", False):
        _enforce_live_rate_limit(request)
    try:
        return await followup.answer(store, inv_id, req.question, nexus)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown investigation") from exc


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    adapters = await registry.health()
    nexus = request.app.state.nexus
    return {
        "status": "ok",
        "mode": "live" if nexus.enabled else "replay",
        "adapters": adapters,
        "keys": {
            "fireworks": settings.has_key("fireworks_api_key"),
            "trongrid": settings.has_key("trongrid_api_key"),
            "etherscan": settings.has_key("etherscan_api_key"),
            "coingecko": settings.has_key("coingecko_api_key"),
        },
        "lanes": {"auto": settings.lane_auto, "fast": settings.lane_fast},
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
        "sanctions": label_store.status(),
    }


@router.get("/replay/cases")
async def replay_cases() -> list[dict[str, Any]]:
    return DEMO_CASES


@router.post("/watch", status_code=201)
async def create_watch(req: WatchRequest, request: Request) -> dict[str, Any]:
    try:
        return await watch.register_watch(
            request.app.state.store, req.address, req.label, req.webhook_url)
    except watch.WatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/watch")
async def get_watchlist(request: Request) -> dict[str, Any]:
    store = request.app.state.store
    return {
        "watches": await store.list_watches(),
        "alerts": await store.list_watch_alerts(),
        "unread_count": await store.count_unread_alerts(),
    }


@router.delete("/watch/{watch_id}")
async def remove_watch(watch_id: str, request: Request) -> dict[str, Any]:
    deleted = await request.app.state.store.delete_watch(watch_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="unknown watch")
    return {"deleted": True}


@router.post("/watch/check")
async def check_watch(request: Request, watch_id: str | None = None) -> dict[str, Any]:
    try:
        return await watch.check_watches(request.app.state.store, watch_id=watch_id)
    except watch.WatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/watch/{watch_id}/test-ping")
async def watch_test_ping(watch_id: str, request: Request) -> dict[str, Any]:
    try:
        return await watch.send_test_ping(request.app.state.store, watch_id)
    except watch.WatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/watch/alerts/read")
async def watch_alerts_read(request: Request) -> dict[str, Any]:
    await request.app.state.store.mark_alerts_seen()
    return {"ok": True}
