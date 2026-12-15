"""DECIDE: rules first. The model is not consulted unless a rule is ambiguous."""

from __future__ import annotations

from app.agent.context import RunContext


def run(ctx: RunContext) -> str:
    if not ctx.transfers and not ctx.expanded:
        ctx.expanded = True
        ctx.note("decide", "no transfers on the first pass; widening the window once")
        return "expand"
    if ctx.coverage.get("degraded") and not ctx.transfers:
        ctx.note("decide", "adapter degraded and no data; synthesising a gap report")
        return "synthesize"
    if ctx.budget.exhausted()[0]:
        reason = ctx.budget.exhausted()[1]
        ctx.note("decide", f"budget exhausted ({reason}); synthesising")
        return "synthesize"
    return "synthesize"
