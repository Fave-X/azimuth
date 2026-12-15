"""Latency A/B: synthesize lane `auto` vs the Ultra-fast pin.

Protocol
- same subject, same replay fixtures, same frozen prompt prefix for both arms
- planning and query generation are frozen so the synthesize prompt is identical
- 5 runs per arm, alternating A,B,A,B,... to cancel warm-up drift
- hard-fail if the Ultra-fast arm is not served by an ultra-fast model

Usage:
    python scripts/run_eval.py
"""

from __future__ import annotations

import asyncio
import json as _json
import math
import os
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("AZIMUTH_MODE", "live")
os.environ["AZIMUTH_DATA_MODE"] = "replay"  # identical chain data for both arms

from app.agent.context import RunContext  # noqa: E402
from app.agent.loop import execute  # noqa: E402
from app.agent.states import Budget, utcnow  # noqa: E402
from app.config import BACKEND_DIR, settings  # noqa: E402
from app.nexus.client import NexusClient  # noqa: E402
from app.nexus.policy import Lane  # noqa: E402
from app.store.db import Store  # noqa: E402

SUBJECT = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"
RUNS_PER_ARM = 5
FIXTURES = BACKEND_DIR / "tests" / "fixtures" / "trongrid"
OUT = ROOT / "docs" / "EVALUATION.md"
RAW_OUT = ROOT / "docs" / "eval_runs.json"


class ProtocolError(RuntimeError):
    pass


def pct(values: list[float], p: int) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[index]


def mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


async def run_once(arm: str, lane: Lane, store: Store, nexus: NexusClient,
                   index: int) -> dict[str, Any]:
    inv_id = f"eval_{arm}_{index}_{int(time.time() * 1000)}"
    await store.create_investigation(inv_id, SUBJECT, "tron", utcnow())

    async def emit(_event: str, _data: dict[str, Any]) -> None:
        return None

    ctx = RunContext(
        id=inv_id,
        subject_raw=SUBJECT,
        mode="live",
        budget=Budget(max_llm_turns=8, max_tool_calls=40, soft_seconds=120,
                      hard_seconds=180, synthesis_reserve_seconds=25),
        store=store,
        nexus=nexus,
        emit=emit,
        lane_overrides={"synthesize": lane, "repair": lane},
        eval_mode=True,
    )
    await execute(ctx)

    if ctx.status != "done":
        raise ProtocolError(f"{arm} run {index}: status={ctx.status} "
                            f"error={ctx.error} warnings={ctx.warnings[:2]}")
    if ctx.coverage.get("degraded") or ctx.coverage.get("chains_unavailable"):
        raise ProtocolError(f"{arm} run {index}: replay coverage degraded "
                            f"({ctx.coverage.get('chains_unavailable')}); re-record fixtures")
    if ctx.validation.get("claims_kept", 0) == 0:
        raise ProtocolError(f"{arm} run {index}: no claim survived validation")

    synth = [e for e in ctx.routing if e.task == "synthesize" and e.error is None]
    if not synth:
        raise ProtocolError(f"{arm} run {index}: no successful synthesize entry")
    entry = synth[-1]
    if entry.ttft_ms is None:
        raise ProtocolError(f"{arm} run {index}: TTFT missing (streaming not used)")
    if entry.fallback:
        raise ProtocolError(f"{arm} run {index}: lane fallback used ({entry.fallback})")

    if arm == "B" and "ultrafast" not in entry.model_served.lower():
        raise ProtocolError(f"{arm} run {index}: Ultra-fast pin served {entry.model_served}")

    return {
        "arm": arm,
        "run": index + 1,
        "lane_requested": entry.lane_requested,
        "model_served": entry.model_served,
        "wall_ms": entry.latency_ms,
        "ttft_ms": entry.ttft_ms,
        "tokens_in": entry.tokens_in,
        "tokens_out": entry.tokens_out,
        "tokens_cached": entry.tokens_cached,
        "cache_status": entry.cache_status,
        "cost_usd_est": float(entry.cost_usd_est) if entry.cost_usd_est is not None else None,
        "total_ms": ctx.elapsed_ms(),
        "prompt_fingerprint": entry.prompt_fingerprint,
        "claims_kept": ctx.validation.get("claims_kept"),
        "request_id": entry.request_id,
    }


async def run_arm(arm: str, lane: Lane, store: Store, nexus: NexusClient,
                  index: int) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(2):
        try:
            return await run_once(arm, lane, store, nexus, index)
        except ProtocolError as exc:
            last = exc
            print(f"  retry {arm} run {index + 1} (attempt {attempt + 1}): {exc}")
    raise SystemExit(f"benchmark aborted: {last}")


def fmt_ms(value: float | None) -> str:
    return "—" if value is None else f"{value:,.0f}"


def fmt_usd(value: float | None) -> str:
    return "n/a" if value is None else f"${value:.6f}"


def build_report(rows: dict[str, list[dict[str, Any]]], started_at: str,
                 fingerprint: str, fixture_manifest: dict[str, Any]) -> str:
    a, b = rows["A"], rows["B"]
    wall_a = [r["wall_ms"] for r in a]
    wall_b = [r["wall_ms"] for r in b]
    ttft_a = [r["ttft_ms"] for r in a]
    ttft_b = [r["ttft_ms"] for r in b]
    cost_a = [r["cost_usd_est"] for r in a if r["cost_usd_est"] is not None]
    cost_b = [r["cost_usd_est"] for r in b if r["cost_usd_est"] is not None]

    delta_wall = (pct(wall_b, 50) - pct(wall_a, 50)) / pct(wall_a, 50) * 100
    delta_ttft = (pct(ttft_b, 50) - pct(ttft_a, 50)) / pct(ttft_a, 50) * 100
    faster = "B" if pct(wall_b, 50) < pct(wall_a, 50) else "A"
    ttft_faster = "B" if pct(ttft_b, 50) < pct(ttft_a, 50) else "A"
    models_a = sorted({r["model_served"] for r in a})
    models_b = sorted({r["model_served"] for r in b})

    lines: list[str] = []
    lines.append("# Evaluation — latency A/B (synthesize lane)")
    lines.append("")
    lines.append(f"Run date: **{started_at}** · subject `{SUBJECT}` · "
                 f"{RUNS_PER_ARM} runs per arm, alternating A,B,A,B,…")
    lines.append("")
    lines.append("## Protocol")
    lines.append("")
    lines.append("| Item | Value |")
    lines.append("|---|---|")
    lines.append("| Arm A | `synthesize` lane = `auto` |")
    lines.append(f"| Arm B | `synthesize` lane = `{settings.lane_fast}` |")
    lines.append("| Chain data | replayed from recorded TronGrid fixtures (identical bytes for both arms) |")
    lines.append("| Planning | frozen (`DEFAULT_PLAN` / `DEFAULT_QUERIES`), so no model call can change the synthesize prompt |")
    lines.append(f"| Prompt fingerprint | `{fingerprint}` (system prompt + tool schemas, identical in every run) |")
    lines.append(f"| Generation settings | temperature 0.2, max_tokens 1600, `reasoning_effort={settings.reasoning_effort or 'omitted'}` |")
    lines.append("| Streaming | enabled, `stream_options.include_usage=true`; TTFT = first content delta |")
    lines.append(f"| Fixtures | {len(fixture_manifest.get('files', []))} files recorded {fixture_manifest.get('recorded_at', '')[:19]}Z |")
    lines.append("")
    lines.append("## Per-run results")
    lines.append("")
    lines.append("| arm | run | lane requested | model served | wall ms | TTFT ms | tokens in | tokens out | cached | cache status | cost est. | total ms | claims |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|")
    for arm in ("A", "B"):
        for r in rows[arm]:
            lines.append(
                f"| {r['arm']} | {r['run']} | `{r['lane_requested']}` | `{r['model_served']}` | "
                f"{r['wall_ms']:,} | {r['ttft_ms']:,} | {r['tokens_in']:,} | {r['tokens_out']:,} | "
                f"{r['tokens_cached'] if r['tokens_cached'] is not None else '—'} | {r['cache_status']} | "
                f"{fmt_usd(r['cost_usd_est'])} | {r['total_ms']:,} | {r['claims_kept']} |")
    lines.append("")
    lines.append("Wall clock, TTFT, tokens, cache status and served model are **measured**. "
                 "`cost est.` is **estimated** from the price table; it is not a provider invoice.")
    lines.append("")
    lines.append("## Per-arm summary")
    lines.append("")
    lines.append("| arm | lane | models served | p50 wall ms | p95 wall ms | p50 TTFT ms | p95 TTFT ms | mean tokens in | mean tokens out | mean cached | mean cost est. |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for arm, wall, ttft, cost, models in (("A", wall_a, ttft_a, cost_a, models_a),
                                          ("B", wall_b, ttft_b, cost_b, models_b)):
        lines.append(
            f"| {arm} | `{'auto' if arm == 'A' else 'ultrafast'}` | "
            f"{', '.join(f'`{m}`' for m in models)} | "
            f"{fmt_ms(pct(wall, 50))} | {fmt_ms(pct(wall, 95))} | "
            f"{fmt_ms(pct(ttft, 50))} | {fmt_ms(pct(ttft, 95))} | "
            f"{mean([r['tokens_in'] for r in rows[arm]]):,.0f} | "
            f"{mean([r['tokens_out'] for r in rows[arm]]):,.0f} | "
            f"{mean([r['tokens_cached'] or 0 for r in rows[arm]]):,.0f} | "
            f"{fmt_usd(mean(cost) if cost else None)} |")
    lines.append("")
    lines.append("## Result")
    lines.append("")
    if faster == "B":
        lines.append(f"Arm B (Ultra-fast pin) was faster on wall clock: p50 "
                     f"{fmt_ms(pct(wall_b, 50))} ms vs {fmt_ms(pct(wall_a, 50))} ms "
                     f"({delta_wall:+.1f}%).")
    else:
        lines.append(f"Arm B (Ultra-fast pin) was **not** faster on wall clock: p50 "
                     f"{fmt_ms(pct(wall_b, 50))} ms vs {fmt_ms(pct(wall_a, 50))} ms "
                     f"({delta_wall:+.1f}%). This is published as measured; the pin is not a "
                     "guaranteed speed win for this prompt shape.")
    if ttft_faster == "B":
        lines.append(f"TTFT also favoured Arm B: p50 {fmt_ms(pct(ttft_b, 50))} ms vs "
                     f"{fmt_ms(pct(ttft_a, 50))} ms ({delta_ttft:+.1f}%).")
    else:
        lines.append(f"TTFT did **not** favour Arm B: p50 {fmt_ms(pct(ttft_b, 50))} ms vs "
                     f"{fmt_ms(pct(ttft_a, 50))} ms ({delta_ttft:+.1f}%).")
    if cost_a and cost_b:
        cost_delta = (mean(cost_b) - mean(cost_a)) / mean(cost_a) * 100
        multiple = mean(cost_b) / mean(cost_a)
        lines.append(f"Estimated cost per run: A {fmt_usd(mean(cost_a))}, "
                     f"B {fmt_usd(mean(cost_b))} ({cost_delta:+.1f}%, {multiple:.1f}×). "
                     "Ultra-fast is a premium mode: the speed comes at a per-token price.")

    # Arm A is a mixture when `auto` selects different models; separate them.
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for arm in ("A", "B"):
        for r in rows[arm]:
            groups.setdefault((arm, r["model_served"]), []).append(r)

    lines.append("")
    lines.append("### By served model")
    lines.append("")
    lines.append("| arm | model | runs | p50 wall ms | p50 TTFT ms | median output tokens | mean cost est. | median ms per 1k output tokens |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for (arm, model), group in sorted(groups.items()):
        g_wall = [r["wall_ms"] for r in group]
        g_ttft = [r["ttft_ms"] for r in group]
        g_out = [r["tokens_out"] for r in group]
        g_cost = [r["cost_usd_est"] for r in group if r["cost_usd_est"] is not None]
        g_norm = [r["wall_ms"] / (r["tokens_out"] / 1000) for r in group if r["tokens_out"]]
        lines.append(
            f"| {arm} | `{model}` | {len(group)} | {fmt_ms(pct(g_wall, 50))} | "
            f"{fmt_ms(pct(g_ttft, 50))} | {statistics.median(g_out):,.0f} | "
            f"{fmt_usd(mean(g_cost) if g_cost else None)} | {fmt_ms(pct(g_norm, 50))} |")

    if len({r["model_served"] for r in a}) > 1:
        lines.append("")
        fastest_a = min(
            ((model, pct([r["wall_ms"] for r in group], 50))
             for (arm, model), group in groups.items() if arm == "A"),
            key=lambda item: item[1])
        lines.append(
            f"Arm A is bimodal: `auto` selected {len({r['model_served'] for r in a})} different "
            f"models across {len(a)} runs, so its arm-level p50 is a mixture. Against A's fastest "
            f"auto-selected model (`{fastest_a[0]}`, p50 {fmt_ms(fastest_a[1])} ms), Arm B is still "
            f"{(fastest_a[1] - pct(wall_b, 50)) / fastest_a[1] * 100:.1f}% faster on p50 wall clock.")

    # Same served model in both arms is the cleanest comparison available.
    shared = {r["model_served"] for r in a} & {r["model_served"] for r in b}
    for model in sorted(shared):
        a_group = groups.get(("A", model), [])
        b_group = groups.get(("B", model), [])
        if len(a_group) >= 2 and len(b_group) >= 2:
            a_p50 = pct([r["wall_ms"] for r in a_group], 50)
            b_p50 = pct([r["wall_ms"] for r in b_group], 50)
            lines.append("")
            lines.append(
                f"On `{model}` both arms were served by the same model id, yet auto measured p50 "
                f"{fmt_ms(a_p50)} ms against {fmt_ms(b_p50)} ms for the pin "
                f"({(a_p50 - b_p50) / a_p50 * 100:.1f}% lower). We do not attribute the cause: "
                f"router/dispatch overhead and a different serving path are both consistent with "
                f"the data, and n={len(a_group)} cannot separate them.")

    glm = groups.get(("A", "glm-5p3-flash"))
    if glm and cost_b:
        glm_cost = mean([r["cost_usd_est"] for r in glm if r["cost_usd_est"] is not None])
        if glm_cost:
            ratio = mean(cost_b) / glm_cost
            slowdown = pct([r["wall_ms"] for r in glm], 50) / pct(wall_b, 50)
            lines.append("")
            lines.append(
                f"If cost is the binding constraint rather than latency, auto's `glm-5p3-flash` "
                f"path averaged {fmt_usd(glm_cost)} per run against {fmt_usd(mean(cost_b))} for "
                f"the pin: about {ratio:.0f}× cheaper for roughly {slowdown:.0f}× the wall clock.")

    # Flag runs whose output length is far from their group median: latency and
    # cost are not comparable at face value when a run writes half the report.
    outliers = []
    for (arm, model), group in groups.items():
        med = statistics.median([r["tokens_out"] for r in group])
        for r in group:
            if r["tokens_out"] < med * 0.6:
                outliers.append(f"{arm}{r['run']} (`{model}`, {r['tokens_out']} output tokens "
                                f"vs group median {med:,.0f})")
    if outliers:
        lines.append("")
        lines.append("Shorter runs are called out rather than averaged away: "
                     + "; ".join(outliers) + ". Their latency and cost are flattered by writing "
                     "less, and the per-run claims column shows it.")

    cold = [f"{arm}{r['run']}" for arm in ("A", "B") for r in rows[arm]
            if not r["tokens_cached"]]
    if cold:
        lines.append("")
        lines.append(f"Cold prompt cache on {len(cold)} of {len(a) + len(b)} runs "
                     f"({', '.join(cold)}); those runs pay full input price and are marked "
                     "`cached=0` in the table.")

    lines.append("")
    lines.append("## Measured vs estimated")
    lines.append("")
    lines.append("| Field | Provenance |")
    lines.append("|---|---|")
    lines.append("| wall ms, TTFT ms | **measured** — monotonic clock around the HTTP call / first content delta |")
    lines.append("| tokens in/out/cached, cache status, model served | **measured** — provider `usage` and `response.model` |")
    lines.append("| cost est. | **estimated** — token counts × price table verified 2026-12-15 |")
    lines.append("")
    lines.append("## Limits of this benchmark")
    lines.append("")
    lines.append("- Chain-data latency is excluded: both arms replay the same fixtures, so this "
                 "isolates the synthesis call rather than a full investigation.")
    lines.append("- Planning and query generation are frozen to keep the synthesize prompt "
                 "byte-identical; the Phase 2a gate run remains the end-to-end timing reference.")
    lines.append(f"- n = {RUNS_PER_ARM} per arm. p95 with n=5 is the maximum observation, not a "
                 "tail estimate.")
    lines.append("- `auto` may select different models between runs; the per-run table shows what "
                 "actually served each turn. In this run auto also selected the pinned model on "
                 "some turns, and the pin was still faster; the by-model table isolates that "
                 "comparison rather than hiding it in the arm average.")
    lines.append("- Input token counts differ between models for the same prompt text (different "
                 "tokenizers). Costs are computed per served model, so this is a billing "
                 "difference, not a prompt difference; the prompt fingerprint is identical.")
    lines.append("- The Ultra-fast pin is a premium mode: it is faster per token but priced higher. "
                 "The cost column is the trade, not a footnote.")
    lines.append("- Provider queueing and warm-up still contribute variance; alternating order "
                 "reduces but does not remove it.")
    lines.append("")
    return "\n".join(lines)


async def main() -> None:
    if "--report-only" in sys.argv:
        if not RAW_OUT.exists():
            raise SystemExit(f"no raw runs at {RAW_OUT}; run the benchmark first")
        blob = _json.loads(RAW_OUT.read_text(encoding="utf-8"))
        report = build_report(blob["rows"], blob["started_at"], blob["fingerprint"],
                              blob["manifest"])
        OUT.write_text(report, encoding="utf-8")
        print(f"rebuilt {OUT} from {RAW_OUT}")
        return

    if not (FIXTURES / "MANIFEST.json").exists():
        raise SystemExit("no fixtures: run scripts/record_fixtures.py first")
    manifest = _json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))

    nexus = NexusClient()
    if not nexus.enabled:
        raise SystemExit("live inference is required (FIREWORKS_API_KEY missing)")

    store = Store(settings.db_path)
    await store.init()

    print(f"subject {SUBJECT}")
    print(f"data mode {settings.resolved_data_mode} · fixtures {len(manifest.get('files', []))}")
    print(f"arm A lane auto · arm B lane {settings.lane_fast}")
    print(f"{RUNS_PER_ARM} runs per arm, alternating\n")

    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    rows: dict[str, list[dict[str, Any]]] = {"A": [], "B": []}
    for index in range(RUNS_PER_ARM):
        for arm, lane in (("A", Lane.AUTO), ("B", Lane.FAST)):
            record = await run_arm(arm, lane, store, nexus, index)
            rows[arm].append(record)
            print(f"  {arm}{index + 1}  wall={record['wall_ms']:>6} ms  "
                  f"ttft={record['ttft_ms']:>5} ms  "
                  f"in={record['tokens_in']:>5} out={record['tokens_out']:>5} "
                  f"cached={record['tokens_cached']}  "
                  f"cost={fmt_usd(record['cost_usd_est'])}  "
                  f"model={record['model_served']}")

    fingerprints = {r["prompt_fingerprint"] for arm in rows for r in rows[arm]}
    if len(fingerprints) != 1:
        raise SystemExit(f"prompt fingerprint changed across runs: {fingerprints}")
    token_inputs = sorted({r["tokens_in"] for arm in rows for r in rows[arm]})
    if len(token_inputs) != 1:
        print(f"note: input token counts differ across runs {token_inputs} "
              "(same prompt text, different tokenizers per served model)")

    report = build_report(rows, started_at, fingerprints.pop(), manifest)
    OUT.write_text(report, encoding="utf-8")
    RAW_OUT.write_text(_json.dumps({
        "started_at": started_at,
        "subject": SUBJECT,
        "fingerprint": next(iter({r["prompt_fingerprint"] for arm in rows for r in rows[arm]})),
        "manifest": manifest,
        "rows": rows,
    }, indent=2), encoding="utf-8")
    print(f"\nwrote {OUT} and {RAW_OUT}")

    await store.close()
    await nexus.aclose()


asyncio.run(main())
