"""Deterministic risk rubric.

No model output feeds the score. Every fired signal carries the inputs that
fired it, so a reviewer can recompute the score by hand.

R5 is deliberately conservative: a 10-minute fan-out burst is only meaningful
for an address that does not fan out all day. Sustained exchange volume is
suppressed rather than scored, because volume alone is not a risk signal.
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

FANOUT_SUPPRESS_ABOVE = 50  # outbound transfers; above this the address is high-volume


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
    for i, start in enumerate(ordered):
        window_end = start.timestamp + timedelta(minutes=10)
        addrs = {t.to_addr for t in ordered[i:] if t.timestamp <= window_end}
        if len(addrs) >= 10:
            return {"count": len(addrs), "window_start": start.timestamp}
    return None


def _bridge_roundtrip(transfers: list[Transfer], bridge_addrs: set[str]) -> dict[str, Any] | None:
    outs = [t for t in transfers if t.direction == Direction.OUT and t.to_addr in bridge_addrs]
    ins = [t for t in transfers if t.direction == Direction.IN and t.from_addr in bridge_addrs]
    for out in outs:
        for back in ins:
            delta = back.timestamp - out.timestamp
            if timedelta(0) <= delta <= timedelta(days=7):
                return {"days": delta.total_seconds() / 86400,
                        "out_tx": out.tx_hash, "in_tx": back.tx_hash}
    return None


def evaluate(facts: dict[str, Any], transfers: list[Transfer], approvals: list[Approval],
             labels_map: dict[tuple[str, str], Any] | None = None,
             sanctions_available: bool = True) -> dict[str, Any]:
    fired: list[dict[str, Any]] = []
    checked: list[dict[str, Any]] = []
    positives = 0
    labels = list((labels_map or {}).values())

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

    sanctioned = [label for label in labels if getattr(label, "cls", "") == "sanctioned"]
    if sanctioned:
        first = sanctioned[0]
        record("R1", True,
               f"counterparty {first.address} on {first.chain} matches the OFAC SDN list "
               f"(address match, not a compliance determination)",
               {"addresses": [label.address for label in sanctioned][:5]})
    else:
        record("R1", False,
               "no OFAC SDN address match among labelled counterparties"
               if sanctions_available else "sanctions screening unavailable in this run")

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
                   else "balance share not computable (token balance unavailable)")

    mixers = {label.address for label in labels if getattr(label, "cls", "") == "mixer"}
    mixer_hits = [t for t in transfers
                  if t.direction == Direction.OUT and t.to_addr in mixers]
    if mixer_hits:
        record("R3", True,
               f"outflow to labelled mixer/privacy bridge {mixer_hits[0].to_addr}",
               {"count": len(mixer_hits)})
    else:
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
    if len(outs) > FANOUT_SUPPRESS_ABOVE:
        record("R5", False,
               f"{len(outs)} outbound transfers: sustained volume, burst signal suppressed")
    else:
        burst = _fanout_burst(outs)
        if burst:
            record("R5", True, f"{burst['count']} distinct recipients within 10 minutes",
                   {"count": burst["count"]})
        else:
            record("R5", False,
                   f"{len(outs)} outbound transfers; no 10-minute burst of 10+ recipients")

    unlimited = [a for a in approvals if a.unlimited]
    if unlimited:
        record("R6", True, f"{len(unlimited)} unlimited token approval(s) present",
               {"count": len(unlimited), "spenders": [a.spender for a in unlimited][:5]})
    else:
        record("R6", False, f"{len(approvals)} approval(s) decoded, none unlimited")

    bridges = {label.address for label in labels if getattr(label, "cls", "") == "bridge"}
    roundtrip = _bridge_roundtrip(transfers, bridges) if bridges else None
    if roundtrip:
        record("R7", True,
               f"funds left through a bridge and returned within {roundtrip['days']:.1f} days",
               roundtrip)
    else:
        record("R7", False, "no bridge round-trip within 7 days")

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
    elif (coverage.get("degraded") or coverage.get("truncated", {}).get("transfers")
          or not sanctions_available):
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
