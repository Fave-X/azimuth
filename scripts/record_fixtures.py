"""Record replay fixtures and full replay bundles for the golden cases.

For each subject this runs one live investigation (live data, live inference),
then:
  1. writes a replay bundle to backend/tests/replay/{subject}.json
     (result + evidence + recorded routing log) for zero-key replay;
  2. copies every cached HTTP payload into backend/tests/fixtures/{source}/
     with large lists trimmed to 200 rows, for data replay;
  3. writes backend/tests/fixtures/MANIFEST.json with sha256 + fetch times.

Usage:  python scripts/record_fixtures.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

os.environ["AZIMUTH_DATA_MODE"] = "live"
os.environ["AZIMUTH_MODE"] = "live"

from app.agent.context import RunContext  # noqa: E402
from app.agent.loop import build_result, execute  # noqa: E402
from app.agent.prompts import PROMPT_VERSION  # noqa: E402
from app.agent.states import Budget, utcnow  # noqa: E402
from app.config import BACKEND_DIR, settings  # noqa: E402
from app.nexus.client import NexusClient  # noqa: E402
from app.replay import save_bundle  # noqa: E402
from app.store.db import Store  # noqa: E402

SUBJECTS = [
    ("case1-evm", "0x82fc0d5150f3548027e971ec04c065f3c93154eb"),
    ("case1-btc", "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37"),
    ("case2a", "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"),
    ("case2b", "TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk"),
    ("case3-binance", "0x28c6c06298d514db089934071355e5743bf21d60"),
    ("case3-bybit", "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa"),
]

FIXTURES = BACKEND_DIR / "tests" / "fixtures"


def trim(payload):
    """Cap long result lists so fixtures stay reviewable."""
    if isinstance(payload, dict):
        for key in ("result", "data"):
            rows = payload.get(key)
            if isinstance(rows, list) and len(rows) > 200:
                payload = dict(payload)
                payload[key] = rows[:200]
    return payload


async def record_one(store: Store, nexus: NexusClient, label: str, subject: str) -> dict:
    inv_id = f"rec_{label}_{int(datetime.now(UTC).timestamp())}"
    await store.create_investigation(inv_id, subject, "auto", utcnow())

    async def emit(_event: str, _data: dict) -> None:
        return None

    ctx = RunContext(
        id=inv_id, subject_raw=subject, mode="live",
        budget=Budget(max_llm_turns=8, max_tool_calls=40, soft_seconds=120,
                      hard_seconds=180, synthesis_reserve_seconds=25),
        store=store, nexus=nexus, emit=emit,
    )
    await execute(ctx)
    result = build_result(ctx, ctx.facts.get("summary_text", ""))
    evidence = [ev.to_dict() for ev in ctx.evidence.values()]
    path = save_bundle(subject, result, evidence, PROMPT_VERSION)
    print(f"  {label}: {result['status']} claims={result['metrics']['claims_total']}"
          f"/{result['metrics']['claims_kept']} -> {path.name}")
    return result


def copy_fixtures() -> dict:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    files = []
    for source_dir in sorted(settings.cache_dir.iterdir()):
        if not source_dir.is_dir() or source_dir.name == "ofac":
            continue
        target = FIXTURES / source_dir.name
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        for cached in sorted(source_dir.glob("*.json")):
            try:
                blob = json.loads(cached.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            body = json.dumps(trim(blob.get("payload")), ensure_ascii=False)
            (target / cached.name).write_text(body, encoding="utf-8")
            files.append({
                "source": source_dir.name,
                "file": f"{source_dir.name}/{cached.name}",
                "bytes": len(body.encode("utf-8")),
                "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "fetched_at": datetime.fromtimestamp(
                    float(blob.get("fetched_at") or 0), tz=UTC).isoformat(),
            })
    manifest = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "prompt_version": PROMPT_VERSION,
        "subjects": [{"label": label, "subject": subject} for label, subject in SUBJECTS],
        "note": "payloads trimmed to 200 rows; replay raises on a missing key",
        "files": files,
    }
    (FIXTURES / "MANIFEST.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


async def main() -> None:
    nexus = NexusClient()
    if not nexus.enabled:
        raise SystemExit("recording needs live inference (FIREWORKS_API_KEY)")
    store = Store(settings.db_path)
    await store.init()

    # Fresh cache so the fixture set contains only these runs.
    for child in settings.cache_dir.iterdir() if settings.cache_dir.exists() else []:
        if child.is_dir() and child.name != "ofac":
            shutil.rmtree(child)

    print(f"recording {len(SUBJECTS)} subjects (prompt {PROMPT_VERSION})")
    failures = []
    for label, subject in SUBJECTS:
        try:
            await record_one(store, nexus, label, subject)
        except Exception as exc:  # noqa: BLE001
            failures.append((label, str(exc)[:160]))
            print(f"  {label}: FAILED {type(exc).__name__}: {str(exc)[:120]}")

    manifest = copy_fixtures()
    print(f"fixtures: {len(manifest['files'])} files, "
          f"{sum(f['bytes'] for f in manifest['files']) / 1_000_000:.1f} MB")
    if failures:
        print("failures:", failures)

    await store.close()
    await nexus.aclose()


asyncio.run(main())
