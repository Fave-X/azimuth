"""Run the Phase 2a gate directly against the loop (no HTTP).

Usage:  python run_gate.py [address]
"""

from __future__ import annotations

import asyncio
import json
import sys
import time as _time  # noqa: F401

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from app.agent.context import RunContext
from app.agent.loop import build_result, execute
from app.agent.states import Budget, utcnow
from app.config import settings
from app.nexus.client import NexusClient
from app.store.db import Store

SUBJECT = sys.argv[1] if len(sys.argv) > 1 else "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"


async def main() -> None:
    store = Store(settings.db_path)
    await store.init()
    nexus = NexusClient()
    inv_id = "inv_gate_" + utcnow().replace(":", "").replace("-", "")[:14]
    await store.create_investigation(inv_id, SUBJECT, "tron", utcnow())

    async def emit(event: str, data: dict) -> None:
        if event == "state":
            print(f"  [state] {data['state']}  ({data['budget']['elapsed_ms']} ms)")
        elif event == "routing":
            print(f"  [routing] turn {data['turn']} {data['task']:10s} "
                  f"lane={data['lane_requested']:9s} model={data['model_served']} "
                  f"in={data['tokens_in']} out={data['tokens_out']} "
                  f"cached={data['tokens_cached']} ms={data['latency_ms']}")
        elif event == "tool_call":
            print(f"  [tool] {data['tool']} {data.get('args')}")

    ctx = RunContext(
        id=inv_id, subject_raw=SUBJECT, mode="live" if nexus.enabled else "replay",
        budget=Budget(max_llm_turns=settings.max_llm_turns,
                      max_tool_calls=settings.max_tool_calls,
                      soft_seconds=settings.soft_seconds,
                      hard_seconds=settings.hard_seconds,
                      synthesis_reserve_seconds=settings.synthesis_reserve_seconds),
        store=store, nexus=nexus, emit=emit,
    )
    await execute(ctx)
    result = build_result(ctx, ctx.facts.get("summary_text", ""))

    print("\n=== RESULT ===")
    print("status:", result["status"])
    if ctx.error:
        print("error:", json.dumps(ctx.error, indent=2))
    print("verdict:", result["verdict"].get("band"), result["verdict"].get("score"),
          result["verdict"].get("confidence"),
          "| fired:", [f["id"] for f in result["verdict"].get("fired", [])])
    print("coverage:", json.dumps(result["coverage"], default=str))
    print("metrics:", json.dumps(result["metrics"], default=str))
    print("summary:", result["summary"])
    print("\nclaims:")
    for c in result["claims"]:
        print(f"  {c['claim_id']} [{c['claim_type']}/{c['confidence']}] {c['text']}")
        print(f"      evidence={c['evidence_ids']} rubric={c['rubric_refs']}")
    print("\ndropped:", json.dumps(result["validation"]["dropped"], indent=2, default=str))
    print("\nrouting_log:")
    print(json.dumps(result["routing_log"], indent=2, default=str))

    await store.close()
    await nexus.aclose()


asyncio.run(main())
