"""HTTP routes."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.adapters.registry import registry
from app.agent import intake, loop
from app.agent.context import RunContext
from app.agent.states import Budget, utcnow
from app.api.schemas import AskRequest, InvestigateRequest, InvestigateResponse
from app.api.sse import encode, hub
from app.config import settings

router = APIRouter(prefix="/api")

DEMO_CASES = [
    {
        "id": "thorchain-2026-05",
        "label": "THORChain nine-chain exploit (EVM leg)",
        "subject": "0x82fc0d5150f3548027e971ec04c065f3c93154eb",
        "chain": "ethereum",
        "available": False,
        "note": "requires the EVM adapter (Phase 2b)",
    },
    {
        "id": "tron-drain-2026-11",
        "label": "TRON USDT drain, November 2026",
        "subject": "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
        "chain": "tron",
        "available": True,
        "note": "live end-to-end in this build",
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
        "id": "benign-exchange",
        "label": "Benign exchange hot wallet (false-positive check)",
        "subject": "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa",
        "chain": "tron",
        "available": True,
        "note": "expected low risk",
    },
]


@router.post("/investigate", response_model=InvestigateResponse, status_code=202)
async def investigate(req: InvestigateRequest, request: Request) -> InvestigateResponse:
    try:
        intake.detect(req.subject)
    except intake.InputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    mode = req.mode or settings.azimuth_mode
    nexus = request.app.state.nexus
    if mode == "live" and not nexus.enabled:
        mode = "replay"

    inv_id = "inv_" + secrets.token_hex(8)
    store = request.app.state.store
    await store.create_investigation(inv_id, req.subject.strip(), "tron", utcnow())
    hub.create(inv_id)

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
async def ask(inv_id: str, req: AskRequest) -> dict[str, Any]:
    raise HTTPException(
        status_code=501,
        detail="follow-up questions land in Phase 2b; the evidence store is already in place",
    )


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
        "prompt_version": "v1",
    }


@router.get("/replay/cases")
async def replay_cases() -> list[dict[str, Any]]:
    return DEMO_CASES
