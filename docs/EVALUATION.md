# Evaluation — latency A/B (synthesize lane)

Run date: **2026-12-15T12:01:30+00:00** · subject `TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73` · 5 runs per arm, alternating A,B,A,B,…

## Protocol

| Item | Value |
|---|---|
| Arm A | `synthesize` lane = `auto` |
| Arm B | `synthesize` lane = `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Chain data | replayed from recorded TronGrid fixtures (identical bytes for both arms) |
| Planning | frozen (`DEFAULT_PLAN` / `DEFAULT_QUERIES`), so no model call can change the synthesize prompt |
| Prompt fingerprint | `0e68e8b09a0dab42` (system prompt + tool schemas, identical in every run) |
| Generation settings | temperature 0.2, max_tokens 1600, `reasoning_effort=none` |
| Streaming | enabled, `stream_options.include_usage=true`; TTFT = first content delta |
| Fixtures | 4 files recorded 2026-12-15T11:54:30Z |

## Per-run results

| arm | run | lane requested | model served | wall ms | TTFT ms | tokens in | tokens out | cached | cache status | cost est. | total ms | claims |
|---|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| A | 1 | `auto` | `glm-5p3-flash` | 8,160 | 2,838 | 7,488 | 1,287 | 7484 | provider_reported | $0.000869 | 9,256 | 14 |
| A | 2 | `auto` | `deepseek-v4p1-flash-1017-ultrafast` | 2,780 | 1,786 | 7,107 | 1,395 | 6978 | provider_reported | $0.007018 | 3,923 | 13 |
| A | 3 | `auto` | `deepseek-v4p1-flash-1017-ultrafast` | 3,113 | 2,177 | 7,107 | 1,458 | 6978 | provider_reported | $0.007321 | 4,231 | 13 |
| A | 4 | `auto` | `deepseek-v4p1-flash-1017-ultrafast` | 3,147 | 2,127 | 7,107 | 1,262 | 6978 | provider_reported | $0.006380 | 4,334 | 13 |
| A | 5 | `auto` | `glm-5p3-flash` | 8,632 | 2,545 | 7,488 | 1,523 | 7484 | provider_reported | $0.000987 | 12,237 | 13 |
| B | 1 | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 1,537 | 554 | 7,107 | 1,341 | 6978 | provider_reported | $0.006759 | 2,638 | 13 |
| B | 2 | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 1,584 | 550 | 7,107 | 1,279 | 6978 | provider_reported | $0.006462 | 2,651 | 12 |
| B | 3 | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 1,816 | 714 | 7,107 | 1,360 | 6978 | provider_reported | $0.006850 | 2,913 | 13 |
| B | 4 | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 1,483 | 581 | 7,107 | 1,340 | 6978 | provider_reported | $0.006754 | 2,644 | 13 |
| B | 5 | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 2,195 | 915 | 7,107 | 1,443 | 6978 | provider_reported | $0.007249 | 3,258 | 13 |

Wall clock, TTFT, tokens, cache status and served model are **measured**. `cost est.` is **estimated** from the price table; it is not a provider invoice.

## Per-arm summary

| arm | lane | models served | p50 wall ms | p95 wall ms | p50 TTFT ms | p95 TTFT ms | mean tokens in | mean tokens out | mean cached | mean cost est. |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | `auto` | `deepseek-v4p1-flash-1017-ultrafast`, `glm-5p3-flash` | 3,147 | 8,632 | 2,177 | 2,838 | 7,259 | 1,385 | 7,180 | $0.004515 |
| B | `ultrafast` | `deepseek-v4p1-flash-1017-ultrafast` | 1,584 | 2,195 | 581 | 915 | 7,107 | 1,353 | 6,978 | $0.006815 |

## Result

Arm B (Ultra-fast pin) was faster on wall clock: p50 1,584 ms vs 3,147 ms (-49.7%).
TTFT also favoured Arm B: p50 581 ms vs 2,177 ms (-73.3%).
Estimated cost per run: A $0.004515, B $0.006815 (+50.9%, 1.5×). Ultra-fast is a premium mode: the speed comes at a per-token price.

### By served model

| arm | model | runs | p50 wall ms | p50 TTFT ms | median output tokens | mean cost est. | median ms per 1k output tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| A | `deepseek-v4p1-flash-1017-ultrafast` | 3 | 3,113 | 2,127 | 1,395 | $0.006906 | 2,135 |
| A | `glm-5p3-flash` | 2 | 8,160 | 2,545 | 1,405 | $0.000928 | 5,668 |
| B | `deepseek-v4p1-flash-1017-ultrafast` | 5 | 1,584 | 581 | 1,341 | $0.006815 | 1,238 |

Arm A is bimodal: `auto` selected 2 different models across 5 runs, so its arm-level p50 is a mixture. Against A's fastest auto-selected model (`deepseek-v4p1-flash-1017-ultrafast`, p50 3,113 ms), Arm B is still 49.1% faster on p50 wall clock.

On `deepseek-v4p1-flash-1017-ultrafast` both arms were served by the same model id, yet auto measured p50 3,113 ms against 1,584 ms for the pin (49.1% lower). We do not attribute the cause: router/dispatch overhead and a different serving path are both consistent with the data, and n=3 cannot separate them.

If cost is the binding constraint rather than latency, auto's `glm-5p3-flash` path averaged $0.000928 per run against $0.006815 for the pin: about 7× cheaper for roughly 5× the wall clock.

## Measured vs estimated

| Field | Provenance |
|---|---|
| wall ms, TTFT ms | **measured** — monotonic clock around the HTTP call / first content delta |
| tokens in/out/cached, cache status, model served | **measured** — provider `usage` and `response.model` |
| cost est. | **estimated** — token counts × price table verified 2026-12-15 |

## Limits of this benchmark

- Chain-data latency is excluded: both arms replay the same fixtures, so this isolates the synthesis call rather than a full investigation.
- Planning and query generation are frozen to keep the synthesize prompt byte-identical; the Phase 2a gate run remains the end-to-end timing reference.
- n = 5 per arm. p95 with n=5 is the maximum observation, not a tail estimate.
- `auto` may select different models between runs; the per-run table shows what actually served each turn. In this run auto also selected the pinned model on some turns, and the pin was still faster; the by-model table isolates that comparison rather than hiding it in the arm average.
- Input token counts differ between models for the same prompt text (different tokenizers). Costs are computed per served model, so this is a billing difference, not a prompt difference; the prompt fingerprint is identical.
- The Ultra-fast pin is a premium mode: it is faster per token but priced higher. The cost column is the trade, not a footnote.
- Provider queueing and warm-up still contribute variance; alternating order reduces but does not remove it.
