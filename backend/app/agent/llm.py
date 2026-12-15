"""One place where the loop talks to Nexus.

Handles budget accounting, routing telemetry, SSE emission and persistence so
each stage stays readable.
"""

from __future__ import annotations

from typing import Any

from app.agent.context import RunContext
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import TOOL_SCHEMAS_V1
from app.nexus.client import NexusError
from app.nexus.telemetry import RoutingLogEntry, fingerprint

PROMPT_FINGERPRINT = fingerprint(SYSTEM_PROMPT, TOOL_SCHEMAS_V1)


async def _record(ctx: RunContext, entry: RoutingLogEntry) -> None:
    entry.turn = len(ctx.routing) + 1  # per-investigation numbering, not process-wide
    ctx.routing.append(entry)
    ctx.budget.llm_turns = len(ctx.routing)
    await ctx.store.save_routing(ctx.id, entry.turn, entry.to_dict())
    await ctx.emit("routing", entry.to_dict())


async def call_json(
    ctx: RunContext,
    *,
    task: str,
    instruction: str,
    body: str,
    max_tokens: int = 900,
) -> dict[str, Any] | None:
    """Call Nexus and return parsed JSON, or None when inference is unavailable."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{instruction}\n\n{body}"},
    ]
    lane = ctx.lane_overrides.get(task)
    try:
        payload, entry = await ctx.nexus.complete_json(
            task=task, messages=messages, max_tokens=max_tokens,
            prompt_fingerprint=PROMPT_FINGERPRINT,
            on_entry=lambda e: _record(ctx, e),
            lane=lane,
            stream=task in {"synthesize", "repair"},
        )
    except NexusError as exc:
        ctx.warn(f"{task}: model call failed ({str(exc)[:160]})")
        return None
    ctx.budget.prompt_tokens += entry.tokens_in
    return payload
