"""Deterministic risk rubric.

No model output feeds the score. Every fired signal carries the inputs that
fired it, so a reviewer can recompute the score by hand.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.adapters.base import Approval, Direction, Transfer
from app.agent.observe import fmt_amount

WEIGHTS: dict[str, int] = {
    "R1": 40,  # sanctioned counterparty (1 hop)
    "R2": 30,  # drain pattern
    "R3": 15,  # privacy-bridge / mixer exit
    "R4": 10,  # dormancy break
    "R5": 10,  # fan-out burst
    "R6": 10,  # unlimited approval to unverified contract
    "R7": 5,   # bridge round-trip
    "R8": -5,  # address-poisoning dust
}

LABELS: dict[str, str] = {
    "R1": "sanctioned counterparty (1 hop)",
    "R2": "drain pattern",
    "R3": "privacy-bridge exit",
    "R4": "dormancy break",
    "R5": "fan-out burst",
    "R6": "unlimited approval",
    "R7": "bridge round-trip",
    "R8": "address-poisoning dust",
}


def band_for(score: int) -> str:
    if score < 20:
        return "low"
    if score < 50:
        return "elevated"
    if score < 75:
        return "high"
    return "critical"


def _fanout_burst(outs: list[Transfer]) -> dict[str, Any] | None:
    if len(outs) < 10:
        return None
    ordered = sorted(outs, key=lambda t: t.timestamp)
    best: tuple[int, Any] | None = None
    for i, start in enumerate(ordered):
        window_end = start.timestamp + timedelta(minutes=10)
        addrs = {t.to_addr for t in ordered[i:] if t.timestamp <= window_end}
        if best is None or len(addrs) > best[0]:
            best = (len(addrs), start)
        if len(addrs) >= 10:
            return {"count": len(addrs), "window_start": start.timestamp}
    return None


def evaluate(facts: dict[str, Any], transfers: list[Transfer],
             approvals: list[Approval]) -> dict[str, Any]:
    fired: list[dict[str, Any]] = []
    checked: list[dict[str, Any]] = []
    positives = 0

    def record(signal_id: str, is_fired: bool, detail: str,
               inputs: dict[str, Any] | None = None) -> None:
        nonlocal positives
        row = {"id": signal_id, "label": LABELS[signal_id], "weight": WEIGHTS[signal_id],
               "fired": is_fired, "detail": detail, "inputs": inputs or {}}
        if is_fired:
            fired.append(row)
            if WEIGHTS[signal_id] > 0:
                positives += 1
        else:
            checked.append(row)

    record("R1", False, "sanctions list not loaded in this build")

    lo = facts.get("largest_outflow")
    timing = facts.get("timing") or {}
    if not lo:
        record("R2", False, "no outbound transfer to evaluate")
    else:
        pct = lo.get("pct_of_balance")
        pct_ok = pct is not None and pct >= 90
        pre = timing.get("pre_topup_seconds")
        sweep = timing.get("co_sweep") or []
        if pct_ok and pre is not None:
            record("R2", True,
                   f"{fmt_amount(lo['amount'])} {lo['symbol']} ({pct:.2f}% of balance) left "
                   f"{pre}s after a native top-up",
                   {"variant": "pre_topup", "delta_seconds": pre, "pct": pct})
        elif pct_ok and sweep:
            record("R2", True,
                   f"{fmt_amount(lo['amount'])} {lo['symbol']} ({pct:.2f}% of balance) left in one "
                   f"transfer, followed by a coordinated sweep of "
                   f"{len(sweep)} other asset(s) to the same counterparty",
                   {"variant": "balance_sweep_only", "pct": pct, "co_sweep": len(sweep)})
        elif pct_ok:
            record("R2", True,
                   f"{fmt_amount(lo['amount'])} {lo['symbol']} ({pct:.2f}% of balance) left in one transfer",
                   {"variant": "balance_sweep_only", "pct": pct})
        else:
            record("R2", False,
                   f"largest outflow is {pct:.2f}% of balance" if pct is not None
                   else "balance share not computable")

    record("R3", False, "no labelled mixer or privacy bridge in the queried data")

    gap = (facts.get("dormancy") or {}).get("gap_days")
    if gap is not None and gap >= 180:
        record("R4", True, f"address idle for {gap:.1f} days before the largest outflow",
               {"gap_days": gap})
    else:
        record("R4", False,
               f"prior activity {gap:.1f} days before outflow" if gap is not None
               else "no prior activity")

    outs = [t for t in transfers if t.direction == Direction.OUT]
    burst = _fanout_burst(outs)
    if burst:
        record("R5", True, f"{burst['count']} distinct recipients within 10 minutes",
               {"count": burst["count"]})
    else:
        record("R5", False, f"{len(outs)} outbound transfers; no 10-minute burst of 10+ recipients")

    unlimited = [a for a in approvals if a.unlimited]
    if unlimited:
        record("R6", True, f"{len(unlimited)} unlimited token approval(s) present",
               {"count": len(unlimited), "spenders": [a.spender for a in unlimited][:5]})
    else:
        record("R6", False, f"{len(approvals)} approval(s) decoded, none unlimited")

    record("R7", False, "bridge adapter not enabled in this build")

    dust = facts.get("dust") or {}
    dust_total = int(dust.get("tiny_native_in") or 0) + int(dust.get("trc10_in") or 0)
    if dust_total >= 5 and positives == 0:
        record("R8", True, f"{dust_total} dust/spam inbound transfers, no other signal",
               {"count": dust_total})
    else:
        record("R8", False,
               f"{dust_total} dust inbound transfers"
               + ("; ignored because a substantive signal fired" if positives else ""))

    score = sum(row["weight"] for row in fired)
    score = max(0, min(100, score))

    coverage = facts.get("coverage") or {}
    if facts["counts"]["transfers"] == 0:
        confidence = "unable_to_assess"
    elif coverage.get("degraded") or coverage.get("truncated", {}).get("transfers"):
        confidence = "probable"
    elif lo and lo.get("pct_of_balance") is None:
        # The headline outflow cannot be expressed as a share of holdings.
        confidence = "probable"
    else:
        confidence = "confirmed"

    return {
        "score": score,
        "band": band_for(score),
        "confidence": confidence,
        "fired": fired,
        "checked": checked,
        "weights": WEIGHTS,
        "method": "deterministic weighted sum; no model output contributes to the score",
    }
