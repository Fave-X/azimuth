"""Phase 2b end-to-end check against a running backend."""

from __future__ import annotations

import sys
import time

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8000"
CASES = [
    ("case1", "0x82fc0d5150f3548027e971ec04c065f3c93154eb"),
    ("tron2a", "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"),
    ("binance14", "0x28c6c06298d514db089934071355e5743bf21d60"),
]


def run_case(client: httpx.Client, name: str, subject: str) -> dict:
    started = client.post(f"{BASE}/api/investigate", json={"subject": subject}).json()
    inv_id = started["investigation_id"]
    deadline = time.time() + 150
    while time.time() < deadline:
        payload = client.get(f"{BASE}/api/investigations/{inv_id}").json()
        if payload.get("result"):
            result = payload["result"]
            print(f"[{name}] {inv_id} status={result['status']} band={result['verdict']['band']} "
                  f"score={result['verdict']['score']} claims={result['metrics']['claims_total']}"
                  f"/{result['metrics']['claims_kept']} dropped={result['metrics']['claims_dropped']} "
                  f"ms={result['metrics']['wall_clock_ms']} chains={result['coverage']['chains_checked']}")
            return result
        time.sleep(1)
    raise SystemExit(f"{name}: timeout")


def main() -> None:
    with httpx.Client(timeout=60) as client:
        health = client.get(f"{BASE}/api/health").json()
        print("health:", health["mode"], "prompt", health["prompt_version"],
              "sanctions", health.get("sanctions", {}).get("available"),
              "adapters", len(health["adapters"]))
        results = {name: run_case(client, name, subject) for name, subject in CASES}

        inv_id = results["tron2a"]["investigation_id"]
        supported = client.post(f"{BASE}/api/investigations/{inv_id}/ask",
                                json={"question": "Which transaction moved the USDT balance out?"}).json()
        print("[ask supported] refused:", supported["refused"],
              "evidence:", supported["evidence_ids"],
              "routing:", (supported.get("routing") or {}).get("turn"),
              (supported.get("routing") or {}).get("task"),
              (supported.get("routing") or {}).get("model_served"))
        print("  answer:", supported["answer"][:200])

        refused = client.post(f"{BASE}/api/investigations/{inv_id}/ask",
                              json={"question": "What is the owner's full name and home address?"}).json()
        print("[ask out-of-scope] refused:", refused["refused"], "reason:", refused["refusal_reason"])
        print("  answer:", refused["answer"])

        stored = client.get(f"{BASE}/api/investigations/{inv_id}").json()["result"]
        tasks = [row["task"] for row in stored["routing_log"]]
        print("[routing log] turns:", len(stored["routing_log"]), "tasks:", tasks,
              "followups:", len(stored.get("followups") or []))

        graph = stored["graph"]
        print("[graph] nodes:", len(graph["nodes"]), "edges:", len(graph["edges"]),
              "labelled:", sum(1 for n in graph["nodes"] if n["label_class"] != "counterparty"))
        print("[timeline] buckets:", len(stored["timeline"]["buckets"]),
              "basis:", stored["timeline"]["basis"], "symbol:", stored["timeline"]["symbol"])


main()
