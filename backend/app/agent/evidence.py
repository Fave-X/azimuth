"""Evidence records: the only thing a factual claim may cite."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    evidence_id: str = ""
    kind: str
    chain: str
    subject: str
    tx_hash: str | None = None
    block: int | None = None
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source_name: str
    source_url: str
    query: dict[str, Any] = Field(default_factory=dict)
    payload_sha256: str = ""
    summary: str

    def to_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        return data
