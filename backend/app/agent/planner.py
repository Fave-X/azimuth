"""PLAN + query generation.

The model proposes; the registry disposes. Anything that fails schema validation
falls back to a deterministic plan so the run never stalls on a bad completion.
"""

from __future__ import annotations

from typing import Any

from app.agent import llm
from app.agent.context import RunContext
from app.agent.facts import render_digest
from app.agent.prompts import PLAN_INSTRUCTION, QUERY_INSTRUCTION
from app.agent.tools import DEFAULT_PLAN, DEFAULT_QUERIES, validate_plan, validate_queries


async def plan(ctx: RunContext) -> dict[str, Any]:
    if ctx.eval_mode:
        ctx.note("plan", "frozen for benchmark (deterministic defaults)")
        return dict(DEFAULT_PLAN)
    body = "FACT SHEET\n" + render_digest(ctx.facts)
    payload = await llm.call_json(ctx, task="plan", instruction=PLAN_INSTRUCTION,
                                 body=body, max_tokens=700)
    if payload is None:
        ctx.note("plan", "deterministic fallback")
        return dict(DEFAULT_PLAN)
    plan_out = validate_plan(payload)
    await ctx.emit("state_detail", {"stage": "plan", "plan": plan_out})
    return plan_out


async def queries(ctx: RunContext) -> dict[str, Any]:
    if ctx.eval_mode:
        ctx.note("query_gen", "frozen for benchmark (deterministic defaults)")
        return dict(DEFAULT_QUERIES)
    body = (
        "PLAN\n"
        + f"focus={ctx.plan.get('focus')} window_days={ctx.plan.get('window_days')} "
          f"max_pages={ctx.plan.get('max_pages')}\n"
        + "FACT SHEET\n" + render_digest(ctx.facts)
    )
    payload = await llm.call_json(ctx, task="query_gen", instruction=QUERY_INSTRUCTION,
                                 body=body, max_tokens=500)
    if payload is None:
        ctx.note("query_gen", "deterministic fallback")
        return dict(DEFAULT_QUERIES)
    out = validate_queries(payload)
    if not out["queries"]:
        out = dict(DEFAULT_QUERIES)
    await ctx.emit("state_detail", {"stage": "query_gen", "queries": out})
    return out
