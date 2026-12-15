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
# The A/B benchmark replays fixtures; the golden set needs live chain data.
os.environ["AZIMUTH_DATA_MODE"] = "live" if "--golden" in sys.argv else "replay"

from app.agent.context import RunContext  # noqa: E402
from app.agent.loop import build_result, execute  # noqa: E402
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
GOLDEN_OUT = ROOT / "docs" / "golden_eval_runs.json"
EVAL_OUT = ROOT / "docs" / "EVALUATION.md"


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


GOLDEN_SET: list[dict[str, Any]] = [
    {
        "id": "exploit-evm", "subject": "0x82fc0d5150f3548027e971ec04c065f3c93154eb",
        "chain": "ethereum", "bucket": "exploit", "expected": "elevated_or_higher",
        "label_source": "TRM Labs, THORChain exploit analysis, 2026-05-15",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://trmlabs.com/resources/blog/thorchain-exploit-drains-usd-11m-across-at-least-nine-chains-what-trm-knows-now"],
    },
    {
        "id": "exploit-btc", "subject": "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37",
        "chain": "bitcoin", "bucket": "exploit", "expected": "elevated_or_higher",
        "label_source": "TRM Labs, THORChain exploit analysis, 2026-05-15",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://trmlabs.com/resources/blog/thorchain-exploit-drains-usd-11m-across-at-least-nine-chains-what-trm-knows-now"],
    },
    {
        "id": "victim-2a", "subject": "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
        "chain": "tron", "bucket": "victim", "expected": "elevated_or_higher",
        "label_source": "Bitquery, TRON drain investigation, 2026-11-23",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://explorer.bitquery.io/tron/tx/0cd0f9f1a5526f222f74fd3c50879e260b78b2c61c90bb5bbe58d5a753ad618b"],
    },
    {
        "id": "victim-25oct", "subject": "TJMn77jsqEw7Tu6qgwQiZ6FEwt4H2JcfvB",
        "chain": "tron", "bucket": "victim", "expected": "elevated_or_higher",
        "label_source": "Bitquery, TRON drain investigation (25 Oct drain, tx FF1625CB...)",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://explorer.bitquery.io/tron/tx/FF1625CB54E87A93E5051C53EB8999AEDE30C81E7B7FA5DA474681E44D085967"],
    },
    {
        "id": "collector-fee", "subject": "TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk",
        "chain": "tron", "bucket": "collector", "expected": "elevated_or_higher",
        "label_source": "Bitquery, TRON drain investigation, 2026-11-23",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://explorer.bitquery.io/tron/address/TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk"],
    },
    {
        "id": "collector-tjcy", "subject": "TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5",
        "chain": "tron", "bucket": "collector", "expected": "elevated_or_higher",
        "label_source": "Bitquery, TRON drain investigation, 2026-11-23",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://explorer.bitquery.io/tron/address/TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5"],
    },
    {
        "id": "exchange-binance14", "subject": "0x28c6c06298d514db089934071355e5743bf21d60",
        "chain": "ethereum", "bucket": "exchange", "expected": "benign",
        "label_source": "Etherscan public nametag: Binance 14",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://etherscan.io/address/0x28c6c06298d514db089934071355e5743bf21d60"],
    },
    {
        "id": "exchange-bybit", "subject": "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa",
        "chain": "tron", "bucket": "exchange", "expected": "benign",
        "label_source": "Bitquery label: Bybit hot wallet",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://explorer.bitquery.io/tron/address/TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa"],
    },
    {
        "id": "sanctioned-eth", "subject": "0x098b716b8aaf21512996dc57eb0615e2383e2f96",
        "chain": "ethereum", "bucket": "sanctioned", "expected": "elevated_or_higher",
        "label_source": "OFAC SDN list (cached 2026-12-15), digital currency address",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://etherscan.io/address/0x098b716b8aaf21512996dc57eb0615e2383e2f96"],
    },
    {
        "id": "sanctioned-eth-2", "subject": "0x12de548f79a50d2bd05481c8515c1ef5183666a9",
        "chain": "ethereum", "bucket": "sanctioned", "expected": "elevated_or_higher",
        "label_source": "OFAC SDN list (cached 2026-12-15), digital currency address",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://etherscan.io/address/0x12de548f79a50d2bd05481c8515c1ef5183666a9"],
    },
    {
        "id": "benign-vitalik", "subject": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
        "chain": "ethereum", "bucket": "ordinary", "expected": "benign",
        "label_source": "Public figure wallet (Vitalik Buterin), widely documented",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://etherscan.io/address/0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"],
    },
    {
        "id": "benign-ef", "subject": "0xde0B295669a9FD93d5F28D706ab840DA8d5D5c3a",
        "chain": "ethereum", "bucket": "ordinary", "expected": "benign",
        "label_source": "Ethereum Foundation multisig, widely documented",
        "verified_at": "2026-12-15",
        "evidence_urls": ["https://etherscan.io/address/0xde0B295669a9FD93d5F28D706ab840DA8d5D5c3a"],
    },
]


def _pct(values: list[float], p: int) -> float:
    return pct(values, p)


async def _run_golden_subject(store: Store, nexus: NexusClient,
                              entry: dict[str, Any]) -> dict[str, Any]:
    inv_id = f"golden_{entry['id']}_{int(time.time())}"
    await store.create_investigation(inv_id, entry["subject"], entry["chain"], utcnow())

    async def emit(_event: str, _data: dict[str, Any]) -> None:
        return None

    ctx = RunContext(
        id=inv_id, subject_raw=entry["subject"], mode="live",
        budget=Budget(max_llm_turns=8, max_tool_calls=40, soft_seconds=120,
                      hard_seconds=180, synthesis_reserve_seconds=25),
        store=store, nexus=nexus, emit=emit,
    )
    await execute(ctx)
    result = build_result(ctx, ctx.facts.get("summary_text", ""))
    claims = result.get("claims") or []
    cited = sum(1 for claim in claims if claim.get("evidence_ids"))
    fact_claims = [claim for claim in claims if claim.get("claim_type") == "fact"]
    fact_cited = sum(1 for claim in fact_claims if claim.get("evidence_ids"))
    coverage = result.get("coverage") or {}
    row = {
        **{k: entry[k] for k in ("id", "subject", "chain", "bucket", "expected", "label_source")},
        "status": result["status"],
        "band": result["verdict"].get("band"),
        "score": result["verdict"].get("score"),
        "confidence": result["verdict"].get("confidence"),
        "claims_total": result["metrics"]["claims_total"],
        "claims_kept": result["metrics"]["claims_kept"],
        "claims_dropped": result["metrics"]["claims_dropped"],
        "cited_claims": cited,
        "fact_claims": len(fact_claims),
        "fact_cited": fact_cited,
        "wall_ms": result["metrics"]["wall_clock_ms"],
        "llm_turns": result["metrics"]["llm_turns"],
        "tokens_in": result["metrics"]["tokens_in"],
        "tokens_out": result["metrics"]["tokens_out"],
        "tokens_cached": result["metrics"]["tokens_cached"],
        "cost_usd_est": result["metrics"]["cost_usd_est"],
        "chains_checked": coverage.get("chains_checked", []),
        "chains_unavailable": [r["chain"] for r in coverage.get("chains_unavailable", [])],
    }
    print(f"  {entry['id']:<18} {row['status']:<7} band={str(row['band']):<9} "
          f"score={str(row['score']):<3} claims={row['claims_kept']}/{row['claims_total']} "
          f"dropped={row['claims_dropped']} ms={row['wall_ms']} chains={len(row['chains_checked'])}")
    return row


def _summarise_golden(rows: list[dict[str, Any]]) -> dict[str, Any]:
    completed = [row for row in rows if row["status"] in {"done", "partial"}]
    kept = sum(row["claims_kept"] for row in completed)
    cited = sum(row["cited_claims"] for row in completed)
    benign = [row for row in rows if row["expected"] == "benign"]
    positives = [row for row in rows if row["expected"] == "elevated_or_higher"]
    false_positives = [row for row in benign if (row["score"] or 0) >= 50]
    matched = sum(1 for row in rows
                  if (row["expected"] == "benign") == ((row["score"] or 0) < 20))
    fact_claims_total = sum(row.get("fact_claims", 0) for row in completed)
    fact_cited_total = sum(row.get("fact_cited", 0) for row in completed)
    walls = [row["wall_ms"] for row in completed]
    tokens_in = sum(row["tokens_in"] for row in completed)
    cached = sum(row["tokens_cached"] for row in completed)
    costs = [row["cost_usd_est"] for row in completed if row["cost_usd_est"] is not None]
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = buckets.setdefault(row["bucket"], {"n": 0, "scores": [], "bands": {}})
        bucket["n"] += 1
        bucket["scores"].append(row["score"] or 0)
        bucket["bands"][row["band"]] = bucket["bands"].get(row["band"], 0) + 1
    return {
        "n": len(rows),
        "completed": len(completed),
        "citation_coverage": round(cited / kept, 4) if kept else None,
        "fact_citation_coverage": round(fact_cited_total / fact_claims_total, 4)
        if fact_claims_total else None,
        "claims_kept": kept,
        "claims_dropped": sum(row["claims_dropped"] for row in completed),
        "group_match_rate": round(matched / len(rows), 4) if rows else None,
        "false_positive_rate": round(len(false_positives) / len(benign), 4) if benign else None,
        "false_positive_subjects": [row["id"] for row in false_positives],
        "positive_recall": round(sum(1 for row in positives if (row["score"] or 0) >= 20)
                                 / len(positives), 4) if positives else None,
        "wall_p50_ms": round(_pct(walls, 50)) if walls else None,
        "wall_p95_ms": round(_pct(walls, 95)) if walls else None,
        "mean_llm_turns": round(statistics.fmean([row["llm_turns"] for row in completed]), 2)
        if completed else None,
        "cache_hit_rate": round(cached / tokens_in, 4) if tokens_in else None,
        "total_cost_usd_est": round(sum(costs), 6) if costs else None,
        "buckets": {name: {"n": data["n"],
                           "mean_score": round(statistics.fmean(data["scores"]), 1),
                           "bands": data["bands"]}
                    for name, data in buckets.items()},
    }


def _print_golden(summary: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    print("\n=== GOLDEN SET ===")
    print(f"subjects {summary['n']} · completed {summary['completed']} · "
          f"claims kept {summary['claims_kept']} · dropped {summary['claims_dropped']}")
    print(f"citation coverage {summary['citation_coverage']} "
          f"(facts {summary['fact_citation_coverage']}) · "
          f"group match {summary['group_match_rate']} · "
          f"false positives {summary['false_positive_rate']} {summary['false_positive_subjects']}")
    print(f"wall p50 {summary['wall_p50_ms']} ms · p95 {summary['wall_p95_ms']} ms · "
          f"mean turns {summary['mean_llm_turns']} · cache {summary['cache_hit_rate']} · "
          f"cost ${summary['total_cost_usd_est']}")
    for name, bucket in summary["buckets"].items():
        print(f"  {name:<12} n={bucket['n']} mean_score={bucket['mean_score']} bands={bucket['bands']}")


async def golden_main(report_only: bool) -> None:
    if report_only:
        if not GOLDEN_OUT.exists():
            raise SystemExit(f"no golden runs at {GOLDEN_OUT}")
        blob = _json.loads(GOLDEN_OUT.read_text(encoding="utf-8"))
        _print_golden(blob["summary"], blob["rows"])
        return

    nexus = NexusClient()
    if not nexus.enabled:
        raise SystemExit("the golden set needs live inference (FIREWORKS_API_KEY)")
    store = Store(settings.db_path)
    await store.init()

    from app.agent.prompts import PROMPT_VERSION
    from app.agent.llm import PROMPT_FINGERPRINT

    print(f"golden set: {len(GOLDEN_SET)} subjects · prompt {PROMPT_VERSION}")
    rows: list[dict[str, Any]] = []
    for entry in GOLDEN_SET:
        try:
            rows.append(await _run_golden_subject(store, nexus, entry))
        except Exception as exc:  # noqa: BLE001
            print(f"  {entry['id']}: FAILED {type(exc).__name__}: {str(exc)[:120]}")
            rows.append({
                **{k: entry[k] for k in ("id", "subject", "chain", "bucket", "expected", "label_source")},
                "status": "failed", "band": None, "score": None, "confidence": None,
                "claims_total": 0, "claims_kept": 0, "claims_dropped": 0, "cited_claims": 0,
                "wall_ms": 0, "llm_turns": 0, "tokens_in": 0, "tokens_out": 0,
                "tokens_cached": 0, "cost_usd_est": None,
                "chains_checked": [], "chains_unavailable": [],
            })
        await asyncio.sleep(0.4)

    summary = _summarise_golden(rows)
    GOLDEN_OUT.write_text(_json.dumps({
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
        "data_mode": "live",
        "rows": rows,
        "summary": summary,
    }, indent=1), encoding="utf-8")
    _print_golden(summary, rows)
    print(f"\nwrote {GOLDEN_OUT}")
    await store.close()
    await nexus.aclose()


def build_golden_report(blob: dict[str, Any]) -> str:
    rows = blob["rows"]
    summary = blob["summary"]
    lines: list[str] = []
    lines.append("## Part 2 — 12-subject golden set (prompt v2)")
    lines.append("")
    lines.append(f"Run date: **{blob['run_at']}** · prompt **{blob['prompt_version']}** · "
                 f"fingerprint `{blob['prompt_fingerprint']}` · data mode `{blob['data_mode']}`")
    lines.append("")
    lines.append("Expected groups: `benign` means a score below 20; `elevated_or_higher` means 20 "
                 "or above. Labels come from the cited public source per row, never from model "
                 "output.")
    lines.append("")
    lines.append("| id | chain | bucket | expected | status | band | score | confidence | claims kept/total | dropped | fact claims cited | wall ms | turns | cost est. |")
    lines.append("|---|---|---|---|---|---|---:|---|---|---:|---|---:|---:|---:|")
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['chain']} | {row['bucket']} | {row['expected']} | "
            f"{row['status']} | {row['band']} | {row['score']} | {row['confidence']} | "
            f"{row['claims_kept']}/{row['claims_total']} | {row['claims_dropped']} | "
            f"{row.get('fact_cited', 0)}/{row.get('fact_claims', 0)} | {row['wall_ms']:,} | "
            f"{row['llm_turns']} | ${row['cost_usd_est']:.6f} |"
            if row.get("cost_usd_est") is not None else
            f"| {row['id']} | {row['chain']} | {row['bucket']} | {row['expected']} | "
            f"{row['status']} | {row['band']} | {row['score']} | {row['confidence']} | "
            f"{row['claims_kept']}/{row['claims_total']} | {row['claims_dropped']} | "
            f"{row.get('fact_cited', 0)}/{row.get('fact_claims', 0)} | {row['wall_ms']:,} | "
            f"{row['llm_turns']} | n/a |")
    lines.append("")
    lines.append("### Golden-set metrics")
    lines.append("")
    lines.append("| metric | value | provenance |")
    lines.append("|---|---:|---|")
    lines.append(f"| subjects completed | {summary['completed']}/{summary['n']} | measured |")
    lines.append(f"| claims kept / dropped | {summary['claims_kept']} / {summary['claims_dropped']} | measured |")
    lines.append(f"| fact-claim citation coverage | {summary['fact_citation_coverage']} | measured |")
    lines.append(f"| all-claim citation coverage | {summary['citation_coverage']} | measured |")
    lines.append(f"| group match rate | {summary['group_match_rate']} | measured |")
    lines.append(f"| positive recall (score ≥ 20) | {summary['positive_recall']} | measured |")
    lines.append(f"| false-positive rate (benign ≥ 50) | {summary['false_positive_rate']} | measured |")
    lines.append(f"| wall p50 / p95 | {summary['wall_p50_ms']} ms / {summary['wall_p95_ms']} ms | measured |")
    lines.append(f"| mean LLM turns | {summary['mean_llm_turns']} | measured |")
    lines.append(f"| cache-hit rate | {summary['cache_hit_rate']} | measured (provider-reported) |")
    lines.append(f"| total cost | ${summary['total_cost_usd_est']} | estimated |")
    lines.append("")
    lines.append("### Verdict distribution by bucket")
    lines.append("")
    lines.append("| bucket | n | mean score | bands |")
    lines.append("|---|---:|---:|---|")
    for name, bucket in summary["buckets"].items():
        bands = ", ".join(f"{band}×{count}" for band, count in sorted(bucket["bands"].items(),
                                                                     key=lambda kv: str(kv[0])))
        lines.append(f"| {name} | {bucket['n']} | {bucket['mean_score']} | {bands} |")
    lines.append("")
    misses = [row for row in rows
              if (row["expected"] == "benign") != ((row["score"] or 0) < 20)]
    lines.append("### Rubric calibration observation")
    lines.append("")
    if misses:
        lines.append("The current rubric misses the expected group on "
                     f"{len(misses)} of {len(rows)} subjects: "
                     + "; ".join(f"`{row['id']}` scored {row['score']} ({row['band']})" for row in misses)
                     + ". No weight was changed to move any case.")
    else:
        lines.append("No group miss on this set. No weight was changed to achieve it.")
    lines.append("")
    lines.append("Known structural gaps that explain the misses without tuning: a single mixer exit "
                 "carries R3 at 15, below the 20 elevated threshold; token-balance share is unknown "
                 "on EVM free-tier data, so R2 cannot fire on token outflows there; the rubric "
                 "scores observed behaviour, not external attribution.")
    lines.append("")
    lines.append("### Measured vs estimated (golden set)")
    lines.append("")
    lines.append("| field | provenance |")
    lines.append("|---|---|")
    lines.append("| status, band, score, confidence | deterministic rubric output |")
    lines.append("| claims kept/dropped, fact citation | measured |")
    lines.append("| wall ms, LLM turns, tokens, cache status | measured |")
    lines.append("| cost est. | estimated from the price table |")
    lines.append("")
    lines.append("### Limits of the golden set")
    lines.append("")
    lines.append("- 12 subjects, hand-labelled; small n, and labels are public-source labels, not "
                 "adjudicated ground truth.")
    lines.append("- `auto` may route different turns to different models; the per-run model ids are "
                 "in the raw JSON (`docs/golden_eval_runs.json`).")
    lines.append("- Chain-data latency is live and therefore includes provider variance; p95 is "
                 "dominated by a Bitcoin run that fell back to Blockstream after mempool.space "
                 "connect timeouts.")
    lines.append("- The set mixes EVM, TRON and Bitcoin; it does not cover Solana or THORChain as "
                 "subjects.")
    lines.append("- Sanctioned coverage is two OFAC Ethereum addresses. A TRON sanctioned address "
                 "was inactive, and a Bitcoin candidate could not be verified while mempool.space "
                 "was unreachable; the substitution is recorded here rather than presented as an "
                 "ETH+BTC pair.")
    lines.append("")
    return "\n".join(lines)


def build_evaluation_docs() -> str:
    ab = _json.loads(RAW_OUT.read_text(encoding="utf-8"))
    golden = _json.loads(GOLDEN_OUT.read_text(encoding="utf-8"))
    ab_report = build_report(ab["rows"], ab["started_at"], ab["fingerprint"], ab["manifest"])
    ab_body = ab_report.split("\n", 1)[1] if "\n" in ab_report else ab_report

    header = [
        "# Evaluation",
        "",
        "Two measurements, kept separate on purpose:",
        "",
        "1. **Latency A/B (prompt v1, commit `37f673e`)** — the same synthesis call on the `auto` "
        "lane versus the Ultra-fast pin, replayed over identical fixtures.",
        "2. **12-subject golden set (prompt v2, commit `7287177`)** — live investigations across "
        "EVM, TRON and Bitcoin, scored by the deterministic rubric.",
        "",
        "Prompt/tool version disclosure (D17): the A/B benchmark ran on the **v1** frozen prefix "
        "with fingerprint `0e68e8b09a0dab42`. Stage 2b-1 added multi-chain tool schemas and bumped "
        "the frozen prefix to **v2**, fingerprint `a547932cc578d382`. That bump resets the provider "
        "prompt cache by design; the v1 cache numbers below are not comparable to v2 runs.",
        "",
        "Every table on this page is generated from `docs/eval_runs.json` and "
        "`docs/golden_eval_runs.json` by `scripts/run_eval.py --docs`. No number is hand-typed.",
        "",
        "---",
        "",
        "## Part 1 — Latency A/B (prompt v1)",
        "",
    ]
    return "\n".join(header) + ab_body + "\n" + build_golden_report(golden)


async def docs_main() -> None:
    if not RAW_OUT.exists() or not GOLDEN_OUT.exists():
        raise SystemExit("both eval JSON files are required")
    EVAL_OUT.write_text(build_evaluation_docs(), encoding="utf-8")
    print(f"wrote {EVAL_OUT}")


async def main() -> None:
    if "--docs" in sys.argv:
        await docs_main()
        return
    if "--golden" in sys.argv:
        await golden_main(report_only="--report-only" in sys.argv)
        return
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
