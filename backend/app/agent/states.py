"""Loop state, budgets, and run context primitives."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class State(StrEnum):
    INTAKE = "INTAKE"
    PREFETCH = "PREFETCH"
    PLAN = "PLAN"
    ACT = "ACT"
    OBSERVE = "OBSERVE"
    DECIDE = "DECIDE"
    SYNTHESIZE = "SYNTHESIZE"
    VALIDATE = "VALIDATE"
    DONE = "DONE"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


TERMINAL = {State.DONE, State.PARTIAL, State.FAILED}


@dataclass(slots=True)
class Budget:
    max_llm_turns: int
    max_tool_calls: int
    soft_seconds: int
    hard_seconds: int
    synthesis_reserve_seconds: int
    started: float = field(default_factory=time.monotonic)
    llm_turns: int = 0
    tool_calls: int = 0
    prompt_tokens: int = 0
    notes: list[str] = field(default_factory=list)

    def elapsed_s(self) -> float:
        return time.monotonic() - self.started

    def elapsed_ms(self) -> int:
        return int(self.elapsed_s() * 1000)

    def remaining_s(self) -> float:
        return self.hard_seconds - self.elapsed_s()

    def synthesis_deadline(self) -> float:
        return max(self.remaining_s() - self.synthesis_reserve_seconds, 5.0)

    def exhausted(self) -> tuple[bool, str]:
        if self.llm_turns >= self.max_llm_turns:
            return True, "max_llm_turns"
        if self.tool_calls >= self.max_tool_calls:
            return True, "max_tool_calls"
        if self.elapsed_s() >= self.soft_seconds:
            return True, "soft_seconds"
        if self.prompt_tokens >= 120_000:
            return True, "max_prompt_tokens"
        return False, ""

    def snapshot(self) -> dict[str, Any]:
        return {
            "llm_turns_used": self.llm_turns,
            "tool_calls_used": self.tool_calls,
            "elapsed_ms": self.elapsed_ms(),
            "max_llm_turns": self.max_llm_turns,
            "max_tool_calls": self.max_tool_calls,
        }


@dataclass(slots=True)
class StepRecord:
    seq: int
    state: str
    at: str
    detail: dict[str, Any] = field(default_factory=dict)


def utcnow() -> str:
    return datetime.now(UTC).isoformat()
