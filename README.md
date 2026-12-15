# Azimuth

An evidence-first, multi-chain on-chain investigation agent. One address in, one cited report
out, with a live log of which model served every turn.

> "TRM and Chainalysis built investigation agents for enterprises that can afford them. I built
> the open one — open models, open code, public data, owned by the analyst — running a
> cross-chain investigation end-to-end in seconds, for cents."

Azimuth is not the first AI investigation agent. It is an open, reproducible one: the report, the
evidence, the routing log and the evaluation are all in this repository.

---

## Problem

A wallet investigation today means hopping between four explorers, a bridge UI and a spreadsheet,
then writing a narrative by hand. Each hop loses the thread; each claim loses its citation. The
commercial alternative is a five-figure enterprise seat, closed models, and a black box you cannot
audit or reproduce.

## Solution

Azimuth takes an address, decides which public chain APIs to query, executes those queries, pivots
across chains when funds bridge, and writes a report in which **every factual sentence resolves to
a stored observation with a transaction hash or query result**. The model does judgment; Python
does arithmetic. The routing log proves which model did which turn.

---

## Architecture

```
React UI ──REST/SSE── FastAPI ── agent loop ──┬── adapters ── TronGrid · Etherscan V2
  report · graph · timeline · routing log     │              Routescan · Blockscout · mempool.space
                                              │              Blockstream · Solana RPC · Midgard
                                              ├── enrichment ── OFAC SDN · labels · DefiLlama/CoinGecko
                                              ├── evidence store (SQLite) ── evidence · claims · routing
                                              └── Nexus client ── lane "auto" · lane "ultrafast"
```

**State machine:** `INTAKE → PREFETCH → PLAN → ACT → OBSERVE → DECIDE → SYNTHESIZE → VALIDATE →
DONE | PARTIAL | FAILED`, with budgets on turns, tool calls, wall clock and tokens. Adapter failure
degrades coverage; it never fails the run.

**Nexus two-lane routing.** `auto` is passed through verbatim for planning and follow-ups; the
Ultra-fast router (`deepseek-v4p1-flash-1017-ultrafast`) is pinned for query generation and report
synthesis. Every call records `response.model`, tokens (including cached), latency, TTFT, request
id and an estimated cost. The UI renders that table live; it is the primary Nexus proof.

**Invariants (enforced in code):**

| # | Invariant | Where |
|---|---|---|
| I1 | No unsupported claim ships | `agent/validate.py` V1–V6, drops counted |
| I2 | No invented numbers | fact sheet arithmetic + 1-cent grounding |
| I3 | Every LLM call is logged | `nexus/telemetry.py`, including follow-ups |
| I4 | Frozen prompt prefix | `prompts.py` v2, fingerprint in health and notes |
| I5 | Failure degrades, never lies | `AdapterResult`, `coverage.chains_unavailable` |
| I6 | Read-only | GET/POST to public APIs only; no signing |
| I7 | Replay fails loudly | fixture miss raises; no recorded run returns 409 |
| I8 | Measured ≠ estimated | provenance tags in API, UI and docs |

---

## Speed benchmarks

Measured on prompt **v1** (commit `37f673e`), same fixtures and same synthesis prompt for both
arms, 5 runs each, alternating order. Full tables in [docs/EVALUATION.md](docs/EVALUATION.md).

| arm | p50 wall | p50 TTFT | mean cost est. |
|---|---:|---:|---:|
| `auto` | 3,147 ms | 2,177 ms | $0.0045 |
| Ultra-fast pin | **1,584 ms** | **581 ms** | $0.0068 |

- **49.7% lower p50 wall clock, 73.3% lower TTFT** with the pin.
- On warm runs the pin served **6,978 of 7,107 input tokens from cache (98.2%)**.
- The trade is real: about **1.5× the estimated cost** of the `auto` mixture. `auto` is bimodal
  (glm-5p3-flash at ~8.2 s, the pinned model at ~3.1 s); the same-model comparison is in the doc.

Prompt v2 (multi-chain tool schemas, stage 2b-1) changes the fingerprint from `0e68e8b09a0dab42`
to `a547932cc578d382` and resets the provider cache by design. v1 and v2 numbers are not
comparable.

---

## How to run

Prerequisites: Python 3.11+, Node 20+.

### Live mode

```bash
cp .env.example .env          # fill FIREWORKS_API_KEY and TRONGRID_API_KEY
./scripts/dev.sh              # Windows: ./scripts/dev.ps1
```

Open <http://localhost:5173>. The backend runs on <http://127.0.0.1:8000> and also serves
`frontend/dist` after `npm run build`.

### Zero-key replay mode (for judges)

Recorded bundles for the six demo subjects are committed. With no Fireworks key the app serves
them directly: no network calls, the `REPLAY` badge, and the recorded routing log.

```bash
AZIMUTH_MODE=replay ./scripts/dev.sh
# PowerShell: $env:AZIMUTH_MODE="replay"; ./scripts/dev.ps1
```

Open <http://localhost:5173> and click any demo case. If you prefer the built UI without Vite,
there is a replay-only launcher on port 8001 (after the one-time venv setup above):

```bash
cd backend
.venv/Scripts/python.exe serve_replay.py     # POSIX: .venv/bin/python serve_replay.py
# open http://127.0.0.1:8001
```

A subject without a recorded bundle returns **409** rather than inventing a result. Data replay
from fixtures (`AZIMUTH_DATA_MODE=replay`) is separate and used by the A/B benchmark; a missing
fixture raises `FixtureMiss`.

---

## Demo cases

Full ground truth, sources and pass criteria: [docs/DEMO_CASES.md](docs/DEMO_CASES.md).

| case | subject | expected | measured (golden run) |
|---|---|---|---|
| Case 1 EVM | `0x82fc…54eb` | exploit proceeds, cross-chain | low 15, 14/14 claims, 5 chains checked |
| Case 1 BTC | `bc1ql4u…f37` | exploit proceeds | elevated 30, 12/12 |
| Case 2A | `TXPryv…q73` | drain victim | elevated 40, 12/12 |
| Case 2B | `TUYFAa…1Svk` | fee wallet | elevated 30, 14/14 |
| Case 3 EVM | Binance 14 | benign | low 0, 13/13 |
| Case 3 TRON | Bybit hot wallet | benign | low 0, 14/14 |

---

## Methodology, rubric and limitations

The rubric is a deterministic weighted sum: R1 sanctioned counterparty 40, R2 drain pattern 30,
R3 mixer exit 15, R4 dormancy break 10, R5 fan-out burst 10, R6 unlimited approval 10, R7 bridge
round-trip 5, R8 dust −5. Bands: low <20, elevated 20–49, high 50–74, critical ≥75. Confidence is
separate (`confirmed`, `probable`, `unverified`, `unable_to_assess`).

The validator gate: V1 evidence exists, V2 belongs to this run, V3 inferences rest on facts, V4
numbers grounded to one cent, V5 no absence claim on an unchecked chain, V6 no accusatory language.
Unsupported claims are dropped and counted, and the count is shown in the UI.

Golden set (12 hand-labelled subjects, prompt v2): **12/12 completed, 157 claims kept, 0 dropped,
fact-claim citation coverage 1.0, group match 11/12, false-positive rate 0.0 on four benign
subjects, p50 13.2 s, total estimated cost $0.257**. The single miss is the EVM exploit leg at
score 15 (a single mixer exit is R3 = 15, below the elevated threshold). No weight was changed to
move it.

Limits are documented plainly in [docs/LIMITATIONS.md](docs/LIMITATIONS.md): free Etherscan covers
three chains; Base has no free keyless provider; EVM token balances are unknown; Solana
counterparties are shallow; TRON approvals are heuristic; OFAC is exact-address matching only; USD
values are current spot, never historical; Azimuth does not attribute actors.

---

## Prior art and positioning

- **TRM Labs Co-Case Agent** (March 2026) and **Chainalysis Chain** (March/November 2026) are
  enterprise investigation agents. They are the closest prior art and the reason this project
  exists.
- **LookOnchain** is a dashboard, not an agent. **Arkham** is an explorer, not an agent.

Azimuth is not first. It differs on four axes: open models and open code instead of closed;
owned by the analyst instead of rented per seat; reproducible from committed fixtures instead of
black-box; a finished cited report instead of a canvas you still have to interpret.

---

## AI assistance disclosure

Built with Antigravity for primary development and OpenCode + Fireworks Nexus for architecture
planning, code review, and refactoring. Runtime inference uses Fireworks Nexus Auto with
open-weight-only routing (`auto` plus the DeepSeek V4.1 Flash 1017 Ultra-fast router).

---

## Repository

```
backend/app/adapters   TronGrid, Etherscan V2 + Routescan/Blockscout, mempool/Blockstream, Solana, Midgard
backend/app/agent      loop, fact sheet, rubric, validator, synthesis, follow-up
backend/app/nexus      two lanes, routing telemetry, pricing
backend/app/enrich     OFAC SDN, curated labels, DefiLlama/CoinGecko
backend/app/store      SQLite: investigations, steps, evidence, claims, routing
frontend/src           React UI: report, react-flow graph, Chart.js timeline, follow-up, routing log
docs/                  ARCHITECTURE, DEMO_CASES, EVALUATION, LIMITATIONS
scripts/               dev, record_fixtures, run_eval, gate_http, e2e
```

Tests: 47 backend tests (`pytest`), frontend `npm run build` clean. No `.env` is tracked; only
`.env.example` with placeholders.
