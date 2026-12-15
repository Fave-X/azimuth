"""Record live chain responses as replay fixtures.

The fixture key is the same sha256(source | path | params) the HTTP layer uses,
so a replay run issues byte-identical queries and reads identical payloads.

Usage:
    python scripts/record_fixtures.py [subject]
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

os.environ["AZIMUTH_DATA_MODE"] = "live"  # fixtures are recorded from the network

from app.adapters.tron import TronAdapter  # noqa: E402
from app.config import BACKEND_DIR, settings  # noqa: E402

SUBJECT = sys.argv[1] if len(sys.argv) > 1 else "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"


async def main() -> None:
    cache = settings.cache_dir / "trongrid"
    if cache.exists():
        shutil.rmtree(cache)

    adapter = TronAdapter()
    if adapter.http.mode != "live":
        raise SystemExit(f"expected live data mode, got {adapter.http.mode}")

    print(f"recording fixtures for {SUBJECT}")
    overview = await adapter.address_overview(SUBJECT)
    page = await adapter.transfers(SUBJECT, limit=200)
    await adapter.approvals(SUBJECT)

    if not page.ok or page.data is None:
        raise SystemExit(f"transfer fetch failed: {page.error}")

    usdt = [t for t in page.data.transfers if t.asset.symbol == "USDT" and t.direction.value == "out"]
    if not usdt:
        raise SystemExit("no USDT outflow found; nothing to anchor the tx fixture")
    largest = max(usdt, key=lambda t: t.amount)
    print(f"largest USDT outflow: {largest.amount} tx={largest.tx_hash}")
    tx_result = await adapter.tx(largest.tx_hash)
    if not tx_result.ok:
        print(f"warning: tx event lookup failed: {tx_result.error}")
    await adapter.http.aclose()

    fixtures = BACKEND_DIR / "tests" / "fixtures" / "trongrid"
    fixtures.mkdir(parents=True, exist_ok=True)
    for old in fixtures.glob("*.json"):
        old.unlink()

    files = []
    for cached in sorted(cache.glob("*.json")):
        blob = json.loads(cached.read_text(encoding="utf-8"))
        payload = blob["payload"]
        body = json.dumps(payload, indent=1, ensure_ascii=False)
        (fixtures / cached.name).write_text(body, encoding="utf-8")
        files.append({
            "file": cached.name,
            "bytes": len(body.encode("utf-8")),
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "fetched_at": datetime.fromtimestamp(blob["fetched_at"], tz=UTC).isoformat(),
        })

    manifest = {
        "subject": SUBJECT,
        "source": "TronGrid v1",
        "recorded_at": datetime.now(UTC).isoformat(),
        "fixture_key": "sha256(source|path|params)",
        "note": "payload-only snapshots; replay mode raises on a missing key",
        "files": files,
    }
    (fixtures / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {len(files)} fixtures to {fixtures}")
    for row in files:
        print(f"  {row['bytes']:>7} B  {row['file'][:16]}…")


asyncio.run(main())
