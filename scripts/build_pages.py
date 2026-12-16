"""Build the static GitHub Pages demo from recorded replay bundles.

Usage:
    python scripts/build_pages.py

Outputs a self-contained site in frontend/dist with replay bundles copied to
frontend/dist/replay and an index.json the frontend loads at runtime.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
REPLAY_SRC = ROOT / "backend" / "tests" / "replay"
REPLAY_DST = FRONTEND / "dist" / "replay"
BASE = "/azimuth/"


def main() -> int:
    env = os.environ.copy()
    env["VITE_STATIC_REPLAY"] = "1"
    env["VITE_BASE"] = BASE

    npm = shutil.which("npm") or ("npm.cmd" if os.name == "nt" else "npm")
    result = subprocess.run([npm, "run", "build"], cwd=FRONTEND, env=env)
    if result.returncode != 0:
        return result.returncode

    REPLAY_DST.mkdir(parents=True, exist_ok=True)
    index: dict[str, str] = {}
    for path in sorted(REPLAY_SRC.glob("*.json")):
        shutil.copyfile(path, REPLAY_DST / path.name)
        data = json.loads(path.read_text(encoding="utf-8"))
        subject = str(data.get("subject", "")).strip()
        if subject:
            index[subject] = path.name
            index[subject.lower()] = path.name
    (REPLAY_DST / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(f"static demo built: {len(index)} replay bundles in {REPLAY_DST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
