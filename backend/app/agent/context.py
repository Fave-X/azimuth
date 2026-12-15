"""Per-investigation mutable context.

Kept separate from the loop so every stage imports one object instead of a
growing list of arguments.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.adapters.base import AddressOverview, Approval, Transfer
from app.agent.evidence import Evidence
from app.agent.states import Budget, StepRecord
from app.nexus.client import NexusClient
from app.nexus.telemetry import RoutingLogEntry
from app.store.db import Store


@dataclass(slots=True)
class Subject:
    raw: str
    address: str
    chain: str
    kind: str = "address"
    family: str = "tron"  # tron | evm | bitcoin | solana
    evm_chains: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RunContext:
    id: str
    subject_raw: str
    mode: str
    budget: Budget
    store: Store
    nexus: NexusClient
    emit: Callable[[str, dict[str, Any]], Awaitable[None]]
    started: float = field(default_factory=time.monotonic)

    subject: Subject | None = None
    overview: AddressOverview | None = None
    overviews: dict[str, AddressOverview] = field(default_factory=dict)
    approvals: list[Approval] = field(default_factory=list)
    transfers: dict[str, Transfer] = field(default_factory=dict)
    frontier: dict[str, dict[str, Any]] = field(default_factory=dict)
    bridge_actions: list[Any] = field(default_factory=list)
    bridge_checked: bool = False
    tx_info: dict[str, Any] | None = None
    pivots: list[dict[str, Any]] = field(default_factory=list)
    labels: dict[tuple[str, str], Any] = field(default_factory=dict)
    evidence: dict[str, Evidence] = field(default_factory=dict)
    evidence_seq: int = 0

    plan: dict[str, Any] = field(default_factory=dict)
    queries: dict[str, Any] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    signals: list[dict[str, Any]] = field(default_factory=list)
    verdict: dict[str, Any] = field(default_factory=dict)
    claims: list[dict[str, Any]] = field(default_factory=list)
    validation: dict[str, Any] = field(default_factory=dict)
    coverage: dict[str, Any] = field(default_factory=dict)

    routing: list[RoutingLogEntry] = field(default_factory=list)
    steps: list[StepRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    status: str = "running"
    error: dict[str, Any] | None = None
    expanded: bool = False
    # Benchmark hooks: pin a task to a lane and skip planning calls so the
    # synthesize prompt is byte-identical across runs.
    lane_overrides: dict[str, Any] = field(default_factory=dict)
    eval_mode: bool = False

    # ---------------------------------------------------------------- helpers
    def add_evidence(self, ev: Evidence) -> str:
        self.evidence_seq += 1
        ev.evidence_id = f"ev_{self.evidence_seq:04d}"
        self.evidence[ev.evidence_id] = ev
        return ev.evidence_id

    def add_transfer(self, transfer: Transfer) -> None:
        if transfer.key in self.transfers:
            return
        self.transfers[transfer.key] = transfer

    def sorted_transfers(self) -> list[Transfer]:
        return sorted(self.transfers.values(), key=lambda t: t.timestamp)

    def transfers_on(self, chain: str) -> list[Transfer]:
        return [t for t in self.transfers.values() if t.chain.value == chain]

    def note(self, key: str, value: str) -> None:
        self.notes.append(f"{key}: {value}")

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self.started) * 1000)
