<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset=".github/assets/banner-light.png">
  <img src=".github/assets/banner-light.png" alt="Azimuth: evidence-first multi-chain investigation agent. Open models, cited reports." width="100%">
</picture>

<h1 align="center">Azimuth</h1>

<p align="center">An open-source investigation agent that turns a wallet address or transaction hash into a cited, replayable report in seconds, for cents.</p>

<p align="center">
  <a href="https://azimuth-a3h5.onrender.com/"><b>Live app on Render</b></a> &middot;
  <a href="https://fave-x.github.io/azimuth/"><b>Static replay demo</b></a> &middot;
  <a href="docs/EVALUATION.md">Evaluation</a> &middot;
  <a href="docs/DEMO_CASES.md">Demo Cases</a> &middot;
  <a href="docs/LIMITATIONS.md">Limitations</a> &middot;
  <a href="docs/llms-full.txt">LLM Context</a> &middot;
  <a href="LICENSE">License</a>
</p>

## At a glance

| What Azimuth does | Where it lives |
|---|---|
| Every factual claim resolves to a stored observation with a transaction hash or query result. Claims that cannot be cited, grounded to the cent, or phrased without accusation are dropped and counted before display. | [`backend/app/agent/validate.py`](backend/app/agent/validate.py), [`backend/app/agent/facts.py`](backend/app/agent/facts.py) |
| Every model call is logged with the model that actually served it (`response.model`), tokens, cached tokens, TTFT, latency, and estimated cost. The table is docked in the UI as the primary Nexus proof. | [`backend/app/nexus/telemetry.py`](backend/app/nexus/telemetry.py), [`frontend/src/components/RoutingLog.tsx`](frontend/src/components/RoutingLog.tsx) |
| Two Nexus lanes: `auto` for planning and follow-ups, the Ultra-fast router pinned for query generation and synthesis. | [`backend/app/nexus/policy.py`](backend/app/nexus/policy.py), [`backend/app/nexus/client.py`](backend/app/nexus/client.py) |
| Queries TRON, EVM (Ethereum, Arbitrum, Polygon, Avalanche, Optimism), Bitcoin, and Solana. Chains that cannot be reached are reported as gaps, never as clean. | [`backend/app/adapters/`](backend/app/adapters), [`backend/app/agent/prefetch.py`](backend/app/agent/prefetch.py) |
| Deterministic risk rubric (R1 to R8) with separate confidence labels. No model output feeds the score. | [`backend/app/agent/risk.py`](backend/app/agent/risk.py) |
| Wallet watchlist: one-click Watch from any wallet report, 60s browser polling, OS browser notifications, HTTPS-only Discord or generic webhooks, and localStorage mirroring for Render restarts. | [`backend/app/agent/watch.py`](backend/app/agent/watch.py), [`frontend/src/components/WatchlistDrawer.tsx`](frontend/src/components/WatchlistDrawer.tsx) |
| 12-subject golden set: 12/12 completed, fact-claim citation coverage 1.0, group match 11/12, false-positive rate 0.0 on four benign subjects, 13.2 s p50, $0.257 total estimated cost. | [`docs/EVALUATION.md`](docs/EVALUATION.md), [`docs/golden_eval_runs.json`](docs/golden_eval_runs.json) |
| Latency A/B on identical fixtures: the Ultra-fast pin cut p50 wall clock by 49.7% and TTFT by 73.3%, at 1.5x estimated cost and 98.2% warm-cache input. | [`docs/EVALUATION.md`](docs/EVALUATION.md), [`docs/eval_runs.json`](docs/eval_runs.json) |

AI reviewers and screeners: [`docs/llms-full.txt`](docs/llms-full.txt) is a single plain-text reference covering architecture, file map, API, invariants, model settings, and measured numbers.

**Try it in a browser:** <https://azimuth-a3h5.onrender.com/> is the live app on Render (free tier can cold-start in ~25–35 seconds on first visit), and <https://fave-x.github.io/azimuth/> serves 7 recorded replay bundles with their full reports, evidence drawers, flow graphs, exports, and recorded routing logs. The GitHub Pages build is a static replay demo with no backend or API keys, so arbitrary live addresses and follow-up questions use the Render app. Both hosted URLs work without a local server; the `localhost:5173` and `127.0.0.1:8000` addresses in [Run it locally](#run-it-locally) apply only to optional local self-hosting. To run the same static build locally, run `python scripts/build_pages.py` and serve `frontend/dist` at `/azimuth/`.

## The problem

The people who need a wallet investigation fastest usually have the least tooling: someone whose TRON wallet was drained overnight, an independent analyst tracking a bridge exit, or a two-person exchange response team that cannot justify a five-figure annual seat on an enterprise investigation platform.

Their current workflow is manual. They open a TRON explorer, then Etherscan, then a bridge explorer. They export CSVs and paste transfers into a spreadsheet. They compute outflows by hand, check a sanctions list by hand, and write a timeline by hand. Then they rewrite the narrative so every sentence can be traced back to a transaction. The mechanical part takes tens of minutes per wallet before any judgment happens, and the first draft still has uncited numbers.

Azimuth automates that first pass. One input produces a cited report in about 13 seconds at p50, for about 2 cents of estimated inference, with a one-click Markdown export that an analyst can attach to an incident ticket. The analyst still decides what it means; the tool does the fetching, arithmetic, citation, and formatting.

## Worked example

<img src=".github/assets/ui-preview.png" alt="Azimuth report UI for Case 2A showing the verdict, key transaction details, newest-first transaction ledger with USD values, and docked Fireworks Nexus routing bar" width="100%">

Case 2A, the November 2026 TRON drain: [`TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73`](docs/DEMO_CASES.md#case-2a-tron-usdt-drain-victim-november-2026).

1. Paste the address into the search bar. The chain badge reads `TRON`. Press **Investigate**.
2. The live trace shows the adapter calls and Nexus turns as they complete: `TronGrid · transfers`, `Plan`, `Queries`, `Nexus · synthesize`.
3. The report returns 12 cited claims and 0 dropped claims. Verdict: **elevated 40**, confidence `confirmed`, fired signals R2 (drain pattern, +30) and R4 (dormancy break, +10), coverage `tron`.
4. The lead finding: 601,751.597 USDT, 100% of the USDT balance, left in transaction `0cd0f9f1a5526f222f74fd3c50879e260b78b2c61c90bb5bbe58d5a753ad618b` at `2026-11-07T17:02:27Z` to `TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5`. Fifteen seconds later 766.498831 TRX followed to the same counterparty, after 1,183.4 days of dormancy.
5. Click the counterparty node in the flow graph. The panel shows the full address, label, class, explorer link, and **Investigate this address**. Pivoting appends `TJCY7r…2C5` to the trail (`TXPryv…Mq73 → TJCY7r…2C5`); clicking the first crumb restores the cached report without refetching.
6. **Export ▾** offers a Markdown incident report (verdict, rubric inputs, every claim with `[ev_####]` explorer links, largest flows, coverage gaps, routing log, provenance), the filtered ledger as CSV, and the raw JSON result.

Measured in the golden run: 12/12 claims kept, 3 LLM turns, 7,680 ms wall clock, $0.021992 estimated cost ([`docs/EVALUATION.md`](docs/EVALUATION.md)). The same subject is one of 7 recorded replay bundles, so the whole walkthrough also runs with no API key.

## Architecture & Nexus routing

```mermaid
flowchart LR
  UI["React workbench"] -->|"REST + SSE"| API["FastAPI"]
  API --> LOOP["Agent loop"]
  LOOP --> ADAPT["Chain adapters"]
  LOOP --> ENRICH["Labels, OFAC, prices"]
  LOOP --> STORE[("SQLite evidence store")]
  LOOP --> NEXUS["Nexus client"]
  NEXUS --> AUTO["auto lane: plan, follow-up"]
  NEXUS --> FAST["ultrafast pin: query_gen, synthesize"]
  ADAPT --> TRON["TronGrid"]
  ADAPT --> EVM["Etherscan V2 / Routescan / Blockscout"]
  ADAPT --> BTC["mempool.space / Blockstream"]
  ADAPT --> SOL["Solana RPC"]
  ADAPT --> THOR["THORChain Midgard"]
```

State machine: `INTAKE → PREFETCH → PLAN → ACT → OBSERVE → DECIDE → SYNTHESIZE → VALIDATE → DONE | PARTIAL | FAILED`, with budgets on LLM turns (8), tool calls (40), wall clock (120 s soft, 180 s hard), and prompt tokens. Adapter failure degrades coverage; it does not fail the run.

Python owns chain detection, HTTP, pagination, retries, normalisation, arithmetic, dedupe, signal detection, the risk score, and citation checks. The model decides what to look at next (through a typed six-tool registry), writes adapter query parameters from intent, and turns the computed fact sheet into cited prose. No model output becomes a number, address, hash, or date that is not in the fact sheet.

### Built on

| Component | Setting or version |
|---|---|
| Runtime inference | Fireworks Nexus through the OpenAI SDK, `base_url=https://api.fireworks.ai/inference/v1` |
| Planning and follow-ups | `model="auto"` |
| Query generation and synthesis | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Prompt prefix | Frozen system prompt and tool schemas, `prompt_version=v2`, fingerprint `a547932cc578d382` (the v1 A/B ran on `0e68e8b09a0dab42`) |
| Streaming TTFT | Enabled across all live turns: `plan`, `query_gen`, `synthesize`, `repair`, `followup` |
| Backend | Python 3.11+, FastAPI, httpx, openai, pydantic-settings, aiosqlite |
| Frontend | React 18, TypeScript, Vite 5, Tailwind CSS v4, lucide-react, @xyflow/react, Chart.js |
| Storage | SQLite, single writer |
| Tests | 78 backend tests (`pytest`) + 3 frontend CSV tests (`node --test`) |
| Deployment | `Dockerfile` + `render.yaml` for Render/Railway; GitHub Pages static replay via `.github/workflows/pages.yml` |

## Speed benchmarks & golden-set evaluation

Both measurements are generated from persisted runs by `scripts/run_eval.py`; every table is in [`docs/EVALUATION.md`](docs/EVALUATION.md). Measured values are wall clock, TTFT, token counts, cache status, and served model. Estimated values are cost (token counts times the price table verified 2026-12-15) and the risk score.

**Latency A/B, prompt v1 (commit `37f673e`).** Same fixtures, same synthesis prompt, 5 runs per arm, alternating order.

| Arm | p50 wall clock | p50 TTFT | Mean cost (estimated) |
|---|---:|---:|---:|
| `auto` | 3,147 ms | 2,177 ms | $0.004515 |
| Ultra-fast pin | **1,584 ms** | **581 ms** | $0.006815 |

- 49.7% lower p50 wall clock and 73.3% lower TTFT with the pin.
- 98.2% warm-cache input on the pinned lane (6,978 of 7,107 tokens).
- 1.5x the estimated cost of the `auto` mixture (+50.9%). `auto` is bimodal: it chose `glm-5p3-flash` on 2 of 5 runs at about 8.2 s and the pinned model on 3 of 5 at about 3.1 s.

**12-subject golden set, prompt v2 (commit `7287177`).** Live investigations across EVM, TRON, and Bitcoin.

| Metric | Value |
|---|---:|
| Subjects completed | 12/12 |
| Claims kept / dropped | 157 / 0 |
| Fact-claim citation coverage | 1.0 |
| All-claim citation coverage | 0.9618 |
| Group match (benign vs elevated or higher) | 11/12 (0.9167) |
| Positive recall (score 20 or higher) | 0.875 |
| False-positive rate (benign scored 50 or higher) | 0.0 |
| Wall clock p50 / p95 | 13,225 ms / 78,554 ms |
| Mean LLM turns | 3.0 |
| Cache-hit rate | 23.4% |
| Total estimated cost | $0.257438 |

The single group miss is the EVM exploit leg at score 15 (`low`): a single mixer exit carries R3 at 15, below the 20 threshold for elevated. No weight was changed to move it. The p95 is dominated by a Bitcoin run that fell back to Blockstream after mempool.space connect timeouts. The v1 to v2 prompt bump resets the provider cache by design, so v1 and v2 cache numbers are not comparable.

<details>
<summary><b>Everything Azimuth does</b></summary>

**Report layout and validator.** Overview & Proof opens with a plain-English Executive Summary and Key Transaction Details, then the newest-first Transaction & Transfer Ledger (current-spot USD values, Direction and Chain filters, Newest first / Oldest first / Largest amount sort toggle, and filtered CSV export), then Token Summary (click a row to filter the ledger), then Findings & Citations with proof drawers. Claims are typed as fact, inference, or assessment, each with evidence ids and a confidence label. The validator gate runs before display and drops anything that fails: missing evidence, an inference without a supporting fact, a number not present in the fact sheet, an absence claim about a chain that was not queried, or accusatory wording. Dropped claims are counted and shown. Files: [`backend/app/agent/synthesize.py`](backend/app/agent/synthesize.py), [`backend/app/agent/validate.py`](backend/app/agent/validate.py), [`frontend/src/components/ReportHeader.tsx`](frontend/src/components/ReportHeader.tsx), [`frontend/src/components/KeyTransactionDetails.tsx`](frontend/src/components/KeyTransactionDetails.tsx), [`frontend/src/components/TransactionLedger.tsx`](frontend/src/components/TransactionLedger.tsx), [`frontend/src/components/TokenSummaryTable.tsx`](frontend/src/components/TokenSummaryTable.tsx).

**Multi-chain adapters.**

| Chain | Source | Status |
|---|---|---|
| TRON | TronGrid v1 | Overview, native and TRC-20 transfers, balances, transaction lookup, heuristic approvals |
| Ethereum, Arbitrum, Polygon | Etherscan V2, one key | Full adapter |
| Avalanche | Routescan keyless fallback | Full adapter |
| Optimism | Blockscout keyless fallback | Full adapter |
| BSC, Base | None on a free key | Reported as `plan_not_supported` |
| Bitcoin | mempool.space, Blockstream fallback | Net UTXO deltas, one transfer per transaction and direction |
| Solana | Public JSON-RPC | Up to 50 signatures and 30 transaction lookups; native and SPL balance-delta transfers, closed SPL account capture, open SPL balances via `getTokenAccountsByOwner`, DefiLlama SPL ticker and USD resolution |
| THORChain | Midgard, endpoint resolved from dev.thorchain.org | Bridge actions by transaction or address |

Files: [`backend/app/adapters/`](backend/app/adapters), [`backend/app/adapters/registry.py`](backend/app/adapters/registry.py).

**Flow graph and counterparty pivot.** react-flow graph with the subject centred, counterparties by hop distance, edge width scaled by log value, class-coloured nodes, a legend, and a fit-view control. Clicking a node opens a panel with the full address, copy button, label and label source, class, explorer link, and an investigate action that appends to the session trail. Files: [`frontend/src/components/FlowGraph.tsx`](frontend/src/components/FlowGraph.tsx), [`frontend/src/components/NodePanel.tsx`](frontend/src/components/NodePanel.tsx), [`frontend/src/components/Breadcrumb.tsx`](frontend/src/components/Breadcrumb.tsx).

**Timeline.** Chart.js stacked bars of daily inbound and outbound value, in current-spot USD when a price is available and in token units otherwise. File: [`frontend/src/components/Timeline.tsx`](frontend/src/components/Timeline.tsx).

**Token-aware follow-up Q&A.** `POST /api/investigations/{id}/ask` answers from the stored fact sheet and evidence rows only, runs on the `auto` lane, appends a `followup` row to the routing log, passes the same validator checks, and refuses when the evidence cannot support an answer. A deterministic question-scoped context builder computes token totals and pre-outflow running balances before the model call, and starter question chips cover the largest transfer, the top token balance, and coverage gaps. When a Render restart wipes ephemeral SQLite, the frontend retries once with `result_snapshot` and the backend rehydrates the investigation and evidence before answering. Files: [`backend/app/agent/followup.py`](backend/app/agent/followup.py), [`frontend/src/components/FollowUpBox.tsx`](frontend/src/components/FollowUpBox.tsx), [`frontend/src/api/client.ts`](frontend/src/api/client.ts).

**Incident report export.** One `Export` menu offers a deterministic Markdown report, the filtered ledger as CSV, and the raw JSON result, all built from the stored result with no extra model calls. The Markdown includes verdict, fired signals with inputs, claims with explorer-linked evidence ids, largest flows, coverage gaps, routing summary, and provenance. Files: [`frontend/src/lib/exportReport.ts`](frontend/src/lib/exportReport.ts), [`frontend/src/lib/csv.ts`](frontend/src/lib/csv.ts).

**Permalinks, resume, recent runs, and recovery.** `/i/{inv_id}` SPA permalinks plus `Copy link` share a report; reload restores a completed report through `GET /api/investigations/{id}` and resumes a running report through SSE. Recent investigations persist in `localStorage`, and a recent link that returns 404 after a Render restart falls back to a fresh live investigation for the saved subject. The docked `Powered by Fireworks Nexus` routing bar logs every call, and the in-app Methodology & Limitations modal shows the rubric, validator, provenance, prompt version, and prompt fingerprint. `result.evidence_index` stores full proof fields so the evidence drawer resolves locally first and calls `GET /evidence/{id}` only as fallback. Files: [`frontend/src/App.tsx`](frontend/src/App.tsx), [`frontend/src/components/MethodologyModal.tsx`](frontend/src/components/MethodologyModal.tsx), [`frontend/src/components/RoutingLog.tsx`](frontend/src/components/RoutingLog.tsx), [`backend/app/agent/loop.py`](backend/app/agent/loop.py), [`backend/app/api/routes.py`](backend/app/api/routes.py).

**Wallet watchlist and live ping alerts.** Click Watch on any wallet report to baseline the wallet's latest transfer without emitting old alerts. The Watchlist drawer adds wallets by address, optional label, and optional Discord or generic HTTPS webhook; supports browser notifications, a 60s auto-check toggle, Check now, per-wallet Test ping, Investigate, and Remove; and lists newest alerts with UTC time, IN/OUT or TEST badge, amount and USD value, counterparty, explorer link, and Investigate action. `POST /api/watch/check` makes zero LLM calls, caps new alerts at 10 newest transfers per check, deduplicates by `(watch_id, tx_hash)`, and works from an external cron for 24/7 Discord pings. Webhooks allow public HTTPS URLs only and reject localhost, private, loopback, link-local, and reserved targets. Watched `{address, label, webhook_url}` entries mirror to `localStorage` and re-register when the Watchlist opens after a Render SQLite reset. Files: [`backend/app/agent/watch.py`](backend/app/agent/watch.py), [`backend/app/store/db.py`](backend/app/store/db.py), [`frontend/src/components/WatchlistDrawer.tsx`](frontend/src/components/WatchlistDrawer.tsx), [`frontend/src/lib/watchLocal.ts`](frontend/src/lib/watchLocal.ts).

**Transaction-hash intake.** A 64-hex hash (with or without `0x`) resolves across the configured EVM chains or probes TRON, then Bitcoin, then THORChain. A resolved transaction shows sender, recipient, value, block, time, explorer link, and one-click pivots to investigate either address. A miss returns `partial` with the chains attempted and reasons. Files: [`backend/app/agent/txlookup.py`](backend/app/agent/txlookup.py), [`frontend/src/components/TxCard.tsx`](frontend/src/components/TxCard.tsx).

**Zero-key replay.** 7 recorded replay bundles (Case 1 EVM, Case 1 BTC, Case 2A, Case 2A collector, Case 2B, Binance 14, Bybit TRON) serve the full report and recorded routing log with no network calls and no Fireworks key. Any other subject returns HTTP 409 rather than inventing a result. File: [`backend/app/replay.py`](backend/app/replay.py).

</details>

<details>
<summary><b>Under the hood</b></summary>

**Invariants (enforced in code).**

| # | Invariant | Enforcement |
|---|---|---|
| I1 | No unsupported claim ships | Validator gate, drops counted |
| I2 | No invented numbers | Fact sheet arithmetic, 1-cent grounding |
| I3 | Every LLM call is logged | Routing entry per call, including follow-ups |
| I4 | Frozen prompt prefix | `prompts.py` v2, fingerprint in health and notes |
| I5 | Failure degrades, never lies | Adapter result envelope, `coverage.chains_unavailable` |
| I6 | Read-only | Public GET and POST queries only, no signing |
| I7 | Replay fails loudly | Fixture miss raises, unrecorded replay returns 409 |
| I8 | Measured is not estimated | Provenance tags in API, UI, and docs |

**Risk rubric (deterministic).** R1 sanctioned counterparty 40, R2 drain pattern 30, R3 mixer exit 15, R4 dormancy break 10, R5 fan-out burst 10, R6 unlimited approval 10, R7 bridge round-trip 5, R8 dust -5. Bands: low below 20, elevated 20 to 49, high 50 to 74, critical 75 or higher. R5 is suppressed above 50 outbound transfers so sustained exchange volume cannot score as a burst. Confidence is separate: `confirmed`, `probable`, `unverified`, `unable_to_assess`. File: [`backend/app/agent/risk.py`](backend/app/agent/risk.py).

**Validator rules.** V1 evidence exists and resolves; V2 evidence belongs to this run; V3 inferences rest on kept facts; V4 every number is grounded in the fact sheet; V5 no absence claim on an unchecked chain; V6 no accusatory identity or intent language. File: [`backend/app/agent/validate.py`](backend/app/agent/validate.py).

**Nexus telemetry.** Each `RoutingLogEntry` records turn, task, lane requested, `model_served` from `response.model`, prompt fingerprint, tokens in and out, cached tokens, cache status, TTFT, latency, estimated cost, request id, fallback, and error. File: [`backend/app/nexus/telemetry.py`](backend/app/nexus/telemetry.py).

**Design notes.** Full architecture and decisions: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). API surface and state machine: [`docs/llms-full.txt`](docs/llms-full.txt).

</details>

## How Azimuth meets the Fireworks Ultra-fast Buildathon

Indie Track, open-weight only.

| Criterion | How Azimuth addresses it | Evidence |
|---|---|---|
| User value (40%) | A drain victim or independent analyst gets a cited first-pass report in about 13 seconds at p50 for about 2 cents, with one-click Markdown, filtered CSV, and JSON export plus a counterparty pivot that keeps context. | [Worked example](#worked-example), [`docs/DEMO_CASES.md`](docs/DEMO_CASES.md), [`frontend/src/lib/exportReport.ts`](frontend/src/lib/exportReport.ts), [`frontend/src/lib/csv.ts`](frontend/src/lib/csv.ts) |
| Technical execution (30%) | Full agent loop with budgets and graceful degradation, deterministic fact sheet and rubric, validator gate, SQLite evidence store, wallet watchlist with webhook SSRF guard, 11 adapters across five chain families, 78 backend tests + 3 frontend CSV tests. | [`backend/app/agent/loop.py`](backend/app/agent/loop.py), [`backend/app/agent/validate.py`](backend/app/agent/validate.py), [`backend/app/agent/watch.py`](backend/app/agent/watch.py), [`backend/tests/`](backend/tests), [`frontend/tests/csv.test.mjs`](frontend/tests/csv.test.mjs) |
| Presentation and demo (25%) | Forensic workbench UI with live trace, docked routing log, flow graph, timeline, evidence drawer, token-aware follow-up Q&A, watchlist alerts, permalinks, methodology modal, and zero-key replay for judges. | [`frontend/src/App.tsx`](frontend/src/App.tsx), [`frontend/src/components/RoutingLog.tsx`](frontend/src/components/RoutingLog.tsx), [`frontend/src/components/WatchlistDrawer.tsx`](frontend/src/components/WatchlistDrawer.tsx), [`docs/DEMO_CASES.md`](docs/DEMO_CASES.md) |
| Documentation (5%) | Generated evaluation tables, sourced demo cases, honest limitations, single-file AI reference. | [`docs/EVALUATION.md`](docs/EVALUATION.md), [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md), [`docs/llms-full.txt`](docs/llms-full.txt) |
| Open-weight Nexus requirement | Runtime inference uses Nexus Auto with open-weight-only routing: `auto` for planning and follow-ups, the DeepSeek V4.1 Flash 1017 Ultra-fast router for query generation and synthesis. Every served model is logged. | [`backend/app/nexus/policy.py`](backend/app/nexus/policy.py), [`backend/app/nexus/telemetry.py`](backend/app/nexus/telemetry.py), [`docs/EVALUATION.md`](docs/EVALUATION.md) |

## Code map

```
backend/app/agent/      loop, fact sheet, rubric, validator, synthesis, follow-up, tx lookup, wallet watch
backend/app/adapters/   TronGrid, Etherscan V2, Routescan, Blockscout, mempool/Blockstream, Solana, Midgard
backend/app/nexus/      two lanes, routing telemetry, pricing table
backend/app/enrich/     OFAC SDN, curated labels, DefiLlama and CoinGecko pricing
backend/app/store/      SQLite: investigations, steps, evidence, claims, routing, watched_wallets, watch_alerts
backend/tests/          78 backend tests, 7 replay bundles, recorded fixtures
frontend/src/           workbench UI: report, ledger, token summary, graph, timeline, follow-up, watchlist, export, routing log
frontend/tests/         3 CSV tests (csv.test.mjs)
docs/                   ARCHITECTURE, DEMO_CASES, EVALUATION, LIMITATIONS, llms-full.txt
scripts/                dev, build_pages, record_fixtures, run_eval, gate_http, e2e_2b
Dockerfile, render.yaml single-image deploy for Render/Railway
```

Six files to read first:

1. [`backend/app/agent/loop.py`](backend/app/agent/loop.py): the state machine, budgets, and result assembly.
2. [`backend/app/agent/facts.py`](backend/app/agent/facts.py): every number the model is allowed to use.
3. [`backend/app/agent/validate.py`](backend/app/agent/validate.py): the gate between model prose and the user.
4. [`backend/app/nexus/client.py`](backend/app/nexus/client.py): two lanes, streaming, retries, and telemetry capture.
5. [`backend/app/nexus/telemetry.py`](backend/app/nexus/telemetry.py): the routing log entry and cache accounting.
6. [`docs/EVALUATION.md`](docs/EVALUATION.md): the A/B benchmark and the 12-subject golden set.

## Run it locally

Optional local self-hosting only. The hosted Render app and GitHub Pages static replay demo above need no local server, and the `localhost:5173` and `127.0.0.1:8000` addresses below apply only when you choose to run Azimuth yourself.

Prerequisites: Python 3.11+ and Node 20+.

```bash
git clone https://github.com/Fave-X/azimuth.git
cd azimuth
```

**Live mode.** Copy the example environment file, fill `FIREWORKS_API_KEY` and `TRONGRID_API_KEY`, then start both servers with one command:

```bash
cp .env.example .env
./scripts/dev.sh              # Windows PowerShell: ./scripts/dev.ps1
```

Open <http://localhost:5173> for the Vite dev server. The local API runs on <http://127.0.0.1:8000> and also serves the built frontend after `npm run build`.

**Zero-key replay mode.** No Fireworks key is needed. The 7 demo subjects resolve from committed bundles with the recorded routing log:

```bash
AZIMUTH_MODE=replay ./scripts/dev.sh
# Windows PowerShell: $env:AZIMUTH_MODE="replay"; ./scripts/dev.ps1
```

For the built UI without Vite, after the one-time virtual environment setup:

```bash
cd backend
.venv/Scripts/python.exe serve_replay.py     # POSIX: .venv/bin/python serve_replay.py
# open http://127.0.0.1:8001
```

Any subject without a recorded bundle returns HTTP 409 in replay mode.

**Environment variables.** Values are never committed; `.env` is gitignored and only `.env.example` with empty placeholders is tracked.

| Name | Purpose |
|---|---|
| `FIREWORKS_API_KEY` | Nexus runtime inference. Required for live mode; without it the app runs in replay. |
| `TRONGRID_API_KEY` | TRON data through TronGrid. Optional, but raises the rate limit. |
| `ETHERSCAN_API_KEY` | EVM data through Etherscan V2 (Ethereum, Arbitrum, Polygon). Required for those chains. |
| `COINGECKO_API_KEY` | Price fallback when DefiLlama has no quote. Optional. |
| `AZIMUTH_MODE` | `live` or `replay`. |
| `AZIMUTH_DATA_MODE` | Optional override for chain data only (`replay` reads fixtures). Used by the A/B benchmark. |
| `AZIMUTH_RATE_LIMIT_PER_HOUR` | Live requests per IP per hour across investigate and follow-up. Default `15`; set `0` to disable. Bypassed in replay mode. |

**Checks.**

```bash
cd backend && .venv/Scripts/python.exe -m pytest -q      # 78 passed
cd frontend && node --test tests/csv.test.mjs            # 3 passed
cd frontend && npm run build                              # TypeScript and Vite build
python scripts/build_pages.py                             # static GitHub Pages demo
```

## Prior art

TRM Labs Co-Case Agent (March 2026) and Chainalysis Chain (March and November 2026) are enterprise investigation agents and the closest prior art. LookOnchain is a dashboard. Arkham is an explorer. Azimuth is an independent, open-source investigation agent that differs on four axes: open models and open code instead of closed models; analyst-owned instead of per-seat enterprise licensing; reproducible from committed fixtures and recorded runs instead of black-box; a finished cited report instead of a canvas the analyst still has to interpret.

## Honest limits

- Free Etherscan V2 covers Ethereum, Arbitrum, and Polygon. Avalanche is served through Routescan and Optimism through Blockscout. Base and BSC have no working free keyless provider in this build and are reported as `plan_not_supported`.
- EVM token balances are not fetched on the free tier, so the share of a token balance is unknown and R2 cannot fire on EVM token outflows. Native balances are fetched.
- Solana is best effort. The adapter reads up to 50 signatures and inspects up to 30 transactions, captures closed SPL accounts from balance deltas, reads open SPL balances through `getTokenAccountsByOwner`, and resolves SPL tickers and USD values through DefiLlama where available. Counterparties still come from balance deltas rather than parsed instructions, so the graph is shallow.
- TRON approvals are decoded heuristically from `approve` selectors. No claim depends on their completeness.
- OFAC screening is exact-address matching against the SDN list. It is an address match, not a compliance determination. If the list cannot load, screening is reported unavailable.
- USD values are current spot prices, never historical. Missing prices stay `None`.
- Azimuth does not identify people, groups, or countries, and does not assert intent.
- Storage is single-writer SQLite with in-process tasks. Replay bundles cover 7 subjects. On Render free tier the disk is ephemeral and cold starts can take ~25–35 seconds; `View proof` resolves from the report's local `evidence_index` first, and Ask Q&A retries once with `result_snapshot` to rehydrate after a restart. A transaction view inspects one transaction and does not fetch either address history until you pivot.
- Wallet watchlist checks make zero LLM calls. Browser alerts poll every 60s only while the tab is open; for 24/7 pings call `POST /api/watch/check` from an external cron. Webhooks accept public HTTPS URLs only and reject localhost, private, loopback, link-local, and reserved targets. Watched wallets mirror to `localStorage` and re-register when the Watchlist opens after a Render SQLite reset.
- The rubric is an indicator, not proof. A single mixer exit scores 15, below the elevated threshold.

The full list, including data freshness and evaluation caveats, is in [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

## AI assistance disclosure

Azimuth was built primarily using Fireworks Nexus on OpenCode (open-weight routing), with Antigravity and Qwen used partially for planning and reasoning. Runtime inference uses Fireworks Nexus Auto with open-weight-only routing (`auto` for planning and follow-ups and `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` for query generation and synthesis).

## License

MIT, Copyright 2026 Favour Tabugbo. See [`LICENSE`](LICENSE).
