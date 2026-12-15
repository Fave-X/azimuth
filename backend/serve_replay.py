"""Serve the app in zero-key replay mode (no network, recorded bundles).

Run from the backend directory:
    .venv/Scripts/python.exe serve_replay.py
"""

from __future__ import annotations

import os

os.environ["AZIMUTH_MODE"] = "replay"
os.environ["AZIMUTH_DATA_MODE"] = "replay"
os.environ["FIREWORKS_API_KEY"] = ""

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001)
