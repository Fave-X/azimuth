"""Request/response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class BudgetIn(BaseModel):
    max_seconds: int = Field(default=120, ge=10, le=300)


class InvestigateRequest(BaseModel):
    subject: str = Field(min_length=10, max_length=128)
    chains: list[str] | None = None
    depth: int = Field(default=1, ge=1, le=3)
    mode: Literal["live", "replay"] | None = None
    budget: BudgetIn | None = None


class InvestigateResponse(BaseModel):
    investigation_id: str
    stream: str
    mode: str


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    result_snapshot: dict[str, Any] | None = None


class WatchRequest(BaseModel):
    address: str = Field(min_length=10, max_length=128)
    label: str | None = Field(default=None, max_length=80)
    webhook_url: str | None = Field(default=None, max_length=500)
