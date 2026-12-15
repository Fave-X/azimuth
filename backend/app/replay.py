"""Recorded replay bundles.

A bundle is a full investigation captured live (result + evidence rows). When the
app runs with `AZIMUTH_MODE=replay` and no Fireworks key, the API serves the
bundle directly: zero network calls, the recorded routing log on screen, and a
loud failure for any subject that was never recorded (I7).
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import BACKEND_DIR

REPLAY_DIR = BACKEND_DIR / "tests" / "replay"


def _path(subject: str) -> Path:
    safe = "".join(ch if ch.isalnum() else "_" for ch in subject)[:80]
    return REPLAY_DIR / f"{safe}.json"


def load(subject: str) -> dict[str, Any] | None:
    path = _path(subject)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def subjects() -> list[str]:
    if not REPLAY_DIR.exists():
        return []
    out = []
    for path in sorted(REPLAY_DIR.glob("*.json")):
        try:
            blob = json.loads(path.read_text(encoding="utf-8"))
            out.append(blob.get("subject", path.stem))
        except (json.JSONDecodeError, OSError):
            continue
    return out


def materialise(bundle: dict[str, Any], inv_id: str) -> dict[str, Any]:
    result = copy.deepcopy(bundle.get("result") or {})
    result["investigation_id"] = inv_id
    provenance = result.setdefault("provenance", {})
    provenance["mode"] = "replay"
    provenance["recorded_at"] = bundle.get("recorded_at")
    provenance["recorded_prompt_version"] = bundle.get("prompt_version")
    notes = result.setdefault("notes", [])
    notes.append("recorded replay bundle: no network calls were made for this run")
    return result


def save_bundle(subject: str, result: dict[str, Any], evidence: list[dict[str, Any]],
                prompt_version: str) -> Path:
    REPLAY_DIR.mkdir(parents=True, exist_ok=True)
    path = _path(subject)
    path.write_text(json.dumps({
        "subject": subject,
        "recorded_at": datetime.now(UTC).isoformat(),
        "prompt_version": prompt_version,
        "result": result,
        "evidence": evidence,
    }, indent=1, default=str), encoding="utf-8")
    return path
