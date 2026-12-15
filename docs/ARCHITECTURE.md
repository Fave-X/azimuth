# Azimuth — Architecture Plan (Phase 1)

**Status:** draft for approval. No application code written yet.
**Author:** lead engineer
**Date:** 2026-12-15
**Build window:** Dec 14–20, 2026 · Fireworks Ultra-fast Buildathon · Indie track

---

## 0. One-paragraph thesis

Azimuth is a read-only, evidence-first investigation agent. It takes an address or tx hash, decides which public chain APIs to query, executes those queries, reads the results, pivots across chains when funds bridge or swap, and writes a report in which **every factual sentence resolves to a stored observation with a tx hash, block, or query URL**. The LLM does judgment (planning, query construction, narrative synthesis). The LLM never supplies a number, a balance, a counterparty, or a date — those are computed in Python from API responses and injected into the prompt as a fact sheet. Fireworks Nexus Auto is the inference layer; `response.model` on every turn is captured and rendered in a live routing log, which is the primary proof of Nexus usage.

The product claim we are willing to defend: *cross-chain investigation in seconds, for cents, with citations a reviewer can click.*

---

## 1. Non-negotiable invariants

These constrain every design decision below.

| # | Invariant | Enforcement |
|---|---|---|
| I1 | No unsupported claim ships | Claim validator gate before response; unsupported claims are dropped and counted, never silently kept |
| I2 | No invented numbers | All quantities computed in Python into a `FactSheet`; numeric grounding check on synthesized text |
| I3 | Routing is observable | Every LLM call writes a `RoutingLogEntry`; UI table is a first-class view, not a debug panel |
| I4 | Prompt prefix is stable | Frozen system prompt + frozen tool schema; dynamic content only in later messages; prompt fingerprint displayed |
| I5 | Failure degrades, never lies | Adapter failure produces `coverage: degraded` + a stated gap, never an empty "clean" verdict |
| I6 | Read-only | No keys, no signing, no writes to any chain; GET requests only |
| I7 | Reproducible | Every run persists raw responses; fixture replay reproduces a report offline |
| I8 | Measured ≠ estimated | Every metric in docs/UI carries a provenance tag |

---

## 2. System overview

```
                    ┌──────────────────────────────────────────────┐
   browser          │  React (Vite + TS)                           │
   ────────────────▶│  AddressInput · ReportView · FlowGraph        │
                    │  Timeline · RoutingLog · EvidenceDrawer       │
                    └───────────────┬──────────────────────────────┘
                                    │ REST + SSE
                    ┌───────────────▼──────────────────────────────┐
                    │  FastAPI                                     │
                    │  POST /api/investigate                       │
                    │  GET  /api/investigations/{id}/stream        │
                    │  POST /api/investigations/{id}/ask           │
                    └───────────────┬──────────────────────────────┘
                                    │
        ┌───────────────────────────▼───────────────────────────┐
        │  Agent loop (async state machine)                     │
        │  INTAKE → RESOLVE → PLAN → ACT → OBSERVE → DECIDE     │
        │         → SYNTHESIZE → VALIDATE → DONE/PARTIAL        │
        │  budget: turns, tool calls, wall clock, tokens        │
        └──────┬──────────────────────────────┬─────────────────┘
               │ tool calls                   │ chat.completions
   ┌───────────▼──────────────┐    ┌──────────▼──────────────────┐
   │ Adapter registry         │    │ Nexus client                │
   │ tron · evm · btc · sol   │    │ lane=auto  → model="auto"   │
   │ thorchain (midgard)      │    │ lane=fast  → ultrafast pin  │
   └────┬──────────┬──────────┘    └──────────┬──────────────────┘
        │          │                          │ response.model
   ┌────▼───┐ ┌────▼────────┐        ┌────────▼──────────────────┐
   │ HTTP   │ │ Response    │        │ RoutingLogEntry (per turn)│
   │ cache  │ │ normalizer  │        │ model, tokens, latency,   │
   │ + rate │ │ → Evidence  │        │ cached_tokens, cost_est   │
   │ limits │ │   store     │        └────────┬──────────────────┘
   └────────┘ └────┬────────┘                 │
                   │                          │
        ┌──────────▼──────────┐    ┌──────────▼──────────────────┐
        │ SQLite              │    │ SSE → UI routing table      │
        │ investigations      │    │ SSE → UI claim stream       │
        │ steps, evidence     │    └─────────────────────────────┘
        │ claims, routing_log │
        └─────────────────────┘
```

Key architectural stance: **the agent loop is deterministic where determinism is cheap, and LLM-driven where judgment is required.** Pagination, retry, backoff, summation, dedupe, and URL building are Python. "What should I look at next", "write the query for this adapter", and "explain what this pattern means" are model work.

---

## 3. File structure

```
Azimuth/
├─ README.md
├─ .env.example
├─ .gitignore
├─ docs/
│  ├─ ARCHITECTURE.md          # this document
│  ├─ DEMO_CASES.md            # ground truth + expected outputs, with sources
│  ├─ EVALUATION.md            # protocol, results tables, measured vs estimated
│  ├─ LIMITATIONS.md
│  └─ adr/
│     ├─ 0001-nexus-lanes.md
│     ├─ 0002-evidence-first-synthesis.md
│     └─ 0003-fixture-replay.md
├─ scripts/
│  ├─ dev.ps1                  # one command: backend + frontend (Windows)
│  ├─ dev.sh                   # one command: backend + frontend (POSIX)
│  ├─ record_fixtures.py       # snapshot live API responses for replay
│  └─ run_eval.py              # golden-set eval, writes EVALUATION.md tables
├─ backend/
│  ├─ pyproject.toml
│  ├─ app/
│  │  ├─ main.py               # app factory, CORS, router mount, lifespan
│  │  ├─ config.py             # pydantic-settings, .env loading, flags
│  │  ├─ api/
│  │  │  ├─ routes.py          # investigate, stream, ask, health, replay
│  │  │  └─ schemas.py         # request/response pydantic models
│  │  ├─ agent/
│  │  │  ├─ loop.py            # state machine driver
│  │  │  ├─ states.py          # State enum, StepRecord, Budget, RunContext
│  │  │  ├─ planner.py         # initial plan + replan on observation
│  │  │  ├─ tools.py           # FROZEN tool schemas + dispatcher
│  │  │  ├─ prompts.py         # FROZEN system prompts (versioned constants)
│  │  │  ├─ facts.py           # FactSheet builder (all arithmetic)
│  │  │  ├─ synthesize.py      # report synthesis (fast lane)
│  │  │  ├─ validate.py        # citation + numeric grounding gate
│  │  │  ├─ risk.py            # deterministic rubric
│  │  │  └─ followup.py        # evidence-scoped Q&A
│  │  ├─ nexus/
│  │  │  ├─ client.py          # AsyncOpenAI wrapper, lanes, retries
│  │  │  ├─ policy.py          # task_type → lane/model
│  │  │  ├─ telemetry.py       # RoutingLogEntry, cache-hit accounting
│  │  │  └─ pricing.py         # price table, cost_est, "unknown" handling
│  │  ├─ adapters/
│  │  │  ├─ base.py            # ChainAdapter ABC + normalized models
│  │  │  ├─ registry.py        # chain → adapter, capability lookup
│  │  │  ├─ http.py            # shared client: retry, 429, cache, fixtures
│  │  │  ├─ tron.py            # TronGrid (Phase 2, complete)
│  │  │  ├─ evm.py             # Etherscan V2 (Phase 2b)
│  │  │  ├─ bitcoin.py         # mempool.space (Phase 2b)
│  │  │  ├─ solana.py          # JSON-RPC (Phase 3, best-effort)
│  │  │  └─ thorchain.py       # Midgard actions/bridge mapping (Phase 2b)
│  │  ├─ enrich/
│  │  │  ├─ prices.py          # DefiLlama primary, CoinGecko fallback
│  │  │  └─ labels.py          # OFAC SDN + curated labels + heuristics
│  │  ├─ graph/
│  │  │  ├─ builder.py         # nodes/edges + layout hints
│  │  │  └─ timeline.py        # bucketed series for Chart.js
│  │  └─ store/
│  │     ├─ db.py              # aiosqlite, schema init, migrations
│  │     └─ models.py          # row ↔ domain mapping
│  └─ tests/
│     ├─ fixtures/             # recorded JSON (tron, evm, btc, midgard)
│     ├─ test_tron_adapter.py
│     ├─ test_evidence_validate.py
│     ├─ test_loop_recovery.py
│     ├─ test_golden_cases.py  # fixture-replay assertions
│     └─ test_nexus_telemetry.py
└─ frontend/
   ├─ package.json  vite.config.ts  tsconfig.json  index.html
   └─ src/
      ├─ main.tsx  App.tsx  styles.css
      ├─ api/client.ts  api/types.ts  api/stream.ts
      ├─ components/
      │  ├─ AddressInput.tsx
      │  ├─ InvestigationProgress.tsx
      │  ├─ ReportView.tsx
      │  ├─ ClaimCard.tsx
      │  ├─ EvidenceDrawer.tsx
      │  ├─ FlowGraph.tsx          # react-flow
      │  ├─ Timeline.tsx           # Chart.js
      │  ├─ RoutingLog.tsx         # THE Nexus proof
      │  ├─ CoverageBadge.tsx
      │  └─ FollowUpBox.tsx
      └─ lib/format.ts  lib/links.ts
```

Rationale for a few choices:

- **SQLite, not Postgres.** One file, zero setup, survives restarts, and lets the follow-up endpoint read the same evidence store the report was built from.
- **Fixture replay is a product feature, not a test hack.** Judges may run without keys; demos must not die on a 429. `AZIMUTH_MODE=replay` is a first-class flag.
- **`prompts.py` holds string constants, not templates with timestamps.** Cache hits depend on byte-identical prefixes.

---

## 4. Data contracts

### 4.1 Normalized transfer

```python
class AssetRef(BaseModel):
    chain: Chain                 # tron | ethereum | base | bsc | bitcoin | solana | ...
    kind: AssetKind              # native | trc20 | erc20 | spl | utxo
    contract: str | None         # token contract / mint; None for native
    symbol: str
    decimals: int

class Transfer(BaseModel):
    chain: Chain
    tx_hash: str
    log_index: int | None        # disambiguates multi-transfer txs
    block: int | None
    timestamp: datetime          # UTC, from chain data
    from_addr: str
    to_addr: str
    asset: AssetRef
    amount_raw: str              # integer string, no float drift
    amount: Decimal              # human units
    usd_value: Decimal | None    # None when price unavailable — never guessed
    usd_basis: Literal["at_time", "current", "none"]
    direction: Literal["in", "out", "self"]
    method: str | None           # contract method / memo / op type
    fee_payer: str | None        # gas payer when identifiable (drain signature)
    counterparty_label: str | None
    counterparty_label_source: str | None
```

`amount_raw` + `Decimal` avoids the classic float bug where 601,752.000001 USDT becomes "601,752". `usd_value=None` is deliberate: a missing price is a stated gap, not a zero.

### 4.2 Evidence record

Every API-derived fact is stored once and referenced by id.

```python
class Evidence(BaseModel):
    evidence_id: str             # ev_0007
    kind: Literal["transfer","balance","tx","approval","label","price","bridge_action","sanctions"]
    chain: Chain
    subject: str                 # address or tx hash the query was about
    tx_hash: str | None
    block: int | None
    observed_at: datetime
    source_name: str             # "TronGrid v1", "Etherscan V2 chainid=1", "mempool.space"
    source_url: str              # clickable, human-verifiable
    query: dict                  # exact params used (reproducibility)
    payload_sha256: str          # integrity of raw response
    summary: str                 # one line, deterministic, no model involvement
```

`source_url` is what the UI links. `query` is what an analyst re-runs to check us.

### 4.3 Claim

```python
class Claim(BaseModel):
    claim_id: str
    text: str
    claim_type: Literal["fact", "inference", "assessment"]
    evidence_ids: list[str]      # facts: >=1 required
    derived_from: list[str]      # inferences: claim_ids they rest on
    confidence: Literal["confirmed","probable","unverified","unable_to_assess"]
    rubric_refs: list[str]       # assessments: e.g. "R3 drain_pattern"
```

The validator's rules:

1. `fact` with zero evidence → drop, increment `unsupported_removed`.
2. `fact` whose evidence ids do not resolve in the store → drop.
3. `inference` with no supporting fact → demote to `assessment`; if still unsupported → drop.
4. Every numeric token in `text` must match a value present in the `FactSheet` (tolerance 0 for counts, 2 decimals for USD) → else drop and flag `numeric_grounding_failure`.
5. Report ships with `claims_total`, `claims_dropped`, `coverage` — the drop counter is shown in the UI, not hidden.

This is the mechanism behind I1/I2. It is also a good demo beat: "the model proposed 14 claims; 1 was dropped for citing a hash we never fetched."

---

## 5. Agent loop

### 5.1 States

| State | Input | Work | Exit condition |
|---|---|---|---|
| `INTAKE` | address or tx hash | Detect chain by format (base58 34-char `T…` = TRON; `0x`+40 = EVM ambiguous across 8 chains; `bc1…`/`1…`/`3…` = BTC; base58 32–44 non-T = Solana candidate; 64 hex = tx hash). Normalize checksum. Reject contract-looking input for address mode. | `Subject` resolved or `FAILED_INPUT` |
| `PREFETCH` | subject | Parallel burst: address overview, first page transfers, token balances, price, label lookup, sanctions check. Deterministic, no LLM. | all settled (partial ok) |
| `PLAN` | prefetch digest | LLM turn (lane `auto`) returns a typed plan: chains to check, queries to run, hypotheses to test, stop conditions. Constrained by a JSON schema. | plan validated against tool registry |
| `ACT` | next action | Execute one or a batch of independent tool calls via adapters. Deterministic pagination/backoff. | results or typed error |
| `OBSERVE` | raw results | Normalize → evidence records → fact sheet update → signal scan (drain pattern, bridge exit, sanctioned counterparty, new-chain hint). Deterministic. | signals + deltas computed |
| `DECIDE` | signals + budget | Rule engine first: budget left? signal demands pivot? error recoverable? Only if ambiguous, one LLM turn (lane `auto`) chooses among allowed next actions. | `continue` \| `pivot` \| `synthesize` \| `degrade` |
| `SYNTHESIZE` | fact sheet + evidence digest | LLM turn (lane `fast`, ultrafast pin) produces claims JSON + narrative, streamed. | schema-valid claims |
| `VALIDATE` | claims | Citation + numeric gate. On failure, one repair turn with the violations listed. | pass or `PARTIAL` |
| `DONE` / `PARTIAL` / `FAILED` | | Persist, emit SSE `done`, compute metrics. | terminal |

### 5.2 Turn structure and budgets

- One "turn" = one `chat.completions.create` call. Nexus Auto serves a whole turn including its tool calls, so tool batching is a routing-stability decision, not just a latency one.
- Budgets (config, per investigation): `max_llm_turns=8`, `max_tool_calls=40`, `max_wall_clock_s=120` (soft) / `180` (hard), `max_prompt_tokens_total=120_000`, `max_fanout_addresses=25`, `max_hop_depth=3`.
- Budget exhaustion is a normal terminal path → `PARTIAL` with an explicit "stopped at budget" claim, not an exception.
- Hard wall clock is enforced with `asyncio.timeout` around the loop; synthesis gets a reserved 25 s so a slow data phase cannot eat the report.

### 5.3 Error taxonomy

| Kind | Example | Handling | User-visible |
|---|---|---|---|
| `TRANSIENT` | 502, timeout, connection reset | retry ×2, exponential backoff 0.4/1.2 s + jitter | only if exhausted |
| `RATE_LIMIT` | TronGrid 429, Etherscan 3/s | honor `Retry-After`, then global semaphore per source; reduce page size; if still blocked, mark adapter degraded | `coverage.degraded`, reason "rate limited" |
| `AUTH` | 401/403, missing key | disable adapter for the run, no retry | `coverage.missing_credentials` |
| `EMPTY` | 200 with `data: []` | **not an error.** Widen window, drop filters, then try counterparty chains | `coverage.no_activity` |
| `SCHEMA` | adapter response shape changed | quarantine adapter, log payload hash, degrade | `coverage.adapter_error` |
| `MODEL_SCHEMA` | LLM returns invalid JSON / unknown tool | re-ask once with the validator error appended; second failure → deterministic fallback plan | `notes.self_corrected` |
| `CITATION` | claim cites unknown evidence | drop claim, one repair turn | `claims_dropped` |

Two rules that matter: `EMPTY ≠ clean` (I5), and adapter exceptions never propagate past the adapter boundary — they return `AdapterResult(ok=False, error=...)`.

### 5.4 Pivot rules (deterministic triggers)

| Trigger | Detection | Action |
|---|---|---|
| Bridge/burn exit | outflow to known bridge/router contract, or `method` matches bridge ABI, or THORChain memo present | add destination chain to plan; query Midgard `/v2/actions?txid=` to resolve the far-side tx |
| Cross-chain swap | THORChain/Midgard action with `status=success` | enqueue destination address from `actions[].out[].address` |
| Gas-topup drain | inbound native ≤ 120 s before ≥90% balance outflow | raise `drain_pattern`, expand to sibling victims of the same fee payer |
| Dormancy break | idle ≥ 180 d then ≥90% outflow | raise risk, note "reactivated wallet" |
| Exchange deposit | outflow to labelled exchange hot wallet | stop tracing that path (legal/ethical boundary), note deposit address |
| Sanctioned 1-hop | counterparty in OFAC set | critical finding, stop expanding that branch |
| Low signal | <3 transfers on subject chain | try counterparty's chain(s), then other chains for the same address |
| New chain hint | same address exists on another chain with activity | add chain if budget allows, else state as unchecked |

Hop depth caps at 3 and fan-out at 25 addresses. Beyond that, marginal evidentiary value collapses and the report gets slower, not better.

### 5.5 Degradation contract

Every response carries:

```json
"coverage": {
  "chains_checked": ["tron"],
  "chains_attempted": ["tron", "ethereum"],
  "chains_unavailable": [{"chain": "ethereum", "reason": "missing_credentials"}],
  "truncated": {"transfers": true, "window_days": 90},
  "degraded": true
}
```

The synthesis prompt receives this object and is instructed to state gaps. The validator rejects any claim that asserts absence of activity on a chain listed in `chains_unavailable` — the "we didn't look, so we can't say it's clean" rule, enforced in code.

---

## 6. Chain adapter interface

### 6.1 ABC

```python
class Capability(StrEnum):
    ADDRESS_OVERVIEW = "address_overview"
    NATIVE_TRANSFERS = "native_transfers"
    TOKEN_TRANSFERS = "token_transfers"
    TOKEN_BALANCES = "token_balances"
    TX_LOOKUP = "tx_lookup"
    APPROVALS = "approvals"
    BRIDGE_ACTIONS = "bridge_actions"

class ChainAdapter(ABC):
    chain: Chain
    capabilities: frozenset[Capability]

    async def health(self) -> HealthStatus: ...
    async def address_overview(self, address: str) -> AdapterResult[AddressOverview]: ...
    async def transfers(self, address: str, *, since: datetime | None,
                        until: datetime | None, assets: AssetFilter | None,
                        limit: int, cursor: str | None) -> AdapterResult[TransferPage]: ...
    async def tx(self, tx_hash: str) -> AdapterResult[NormalizedTx]: ...
    async def balances(self, address: str) -> AdapterResult[list[TokenBalance]]: ...
    async def approvals(self, address: str) -> AdapterResult[list[Approval]]: ...   # optional
    def explorer_tx_url(self, tx_hash: str) -> str: ...
    def explorer_addr_url(self, address: str) -> str: ...
```

`AdapterResult` envelope:

```python
@dataclass
class AdapterResult(Generic[T]):
    ok: bool
    data: T | None
    error: AdapterError | None      # kind, retryable, http_status, detail
    partial: bool                   # e.g. page 3 of 9 failed
    cursor: str | None
    warnings: list[str]
    source: SourceMeta              # name, url, fetched_at, cache_hit, payload_sha256
```

Capability matrix (what the UI may promise):

| Chain | overview | native | token | balances | tx | approvals | bridge |
|---|---|---|---|---|---|---|---|
| TRON | yes | yes | yes (TRC-20) | yes | yes | heuristic | — |
| EVM (7 configured) | yes | yes | yes (ERC-20) | native only | yes | logs | — |
| Bitcoin | yes | yes (UTXO) | — | yes | yes | — | — |
| Solana | yes | yes | yes (SPL) | native only | yes | — | — |
| THORChain | — | — | — | — | — | — | yes (Midgard) |

Provider reality at build time: the free Etherscan key covers Ethereum, Arbitrum and Polygon;
Routescan covers Avalanche; Blockscout covers Optimism; BSC and Base degrade to
`plan_not_supported`. Anything not marked yes is declared unavailable in `coverage`, never
silently skipped.

### 6.2 Source notes

**TronGrid (Phase 2, complete).**
`GET /v1/accounts/{addr}` → TRX balance, TRC-20 balances, creation time.
`GET /v1/accounts/{addr}/transactions?only_confirmed=true&limit=200` → native transfers, `fingerprint` pagination.
`GET /v1/accounts/{addr}/transactions/trc20?only_confirmed=true&limit=200&contract_address=…&min_timestamp=…` → TRC-20 transfers with `from`/`to`/`value`/`decimals`.
Approvals: TronGrid has no clean approval feed, so Phase 2 decodes `TriggerSmartContract` calls whose `data` starts with `0x095ea7b3` (`approve(address,uint256)`) and `0x39509351` (`increaseAllowance`) from the account's transaction list, plus `Approval` event logs where reachable. Marked `approvals: heuristic` in the UI — honest, and still useful (unlimited-allowance exposure is a real finding).
Rate limit: 3M credits/day. We stay well inside by caching and by capping pages.

**Etherscan V2 (Phase 2b).** One key, `chainid` selects the chain.
`module=account&action=txlist|tokentx|balance`; `module=proxy&action=eth_getLogs` for approvals. Global 3 req/s semaphore (we target 2.5/s), 100K/day. Chains enabled: 1, 8453, 42161, 10, 137, 56, 43114 (verify ids at build time).

**Bitcoin (Phase 2b).** mempool.space `/api/address/{a}`, `/api/address/{a}/txs/chain[/{last_txid}]`, `/api/tx/{txid}`. UTXO model means "transfer" is derived from vin/vout deltas against the subject — computed in the adapter, not the model.

**Solana (Phase 3, best-effort).** `getSignaturesForAddress`, `getTransaction` with `jsonParsed`. Public RPC is flaky; adapter is optional and degrades cleanly.

**THORChain (Phase 2b).** Midgard base URL resolved from dev.thorchain.org at build time (ninerealms endpoints are dead since Nov 2026 — do not hardcode them). `/v2/actions?txid={hash}` maps an inbound tx to outbound txs on other chains; this is the pivot primitive for Case 1. `/v2/pools` for asset metadata.

**Prices.** DefiLlama `coins.llama.fi/prices/current/{chain}:{contract}` primary; CoinGecko demo fallback. Historical price only if cheap; otherwise `usd_basis="current"` and the report says so.

**Labels.** OFAC SDN list fetched daily, parsed for `Digital Currency Address` entries per chain; curated JSON for exchanges/bridges/routers with a `source` field per entry; heuristics (high fan-in + high fan-out + many unique counterparties + long active window → "exchange-like") labelled as heuristic, never as a named entity. Third-party labels (Bitquery, Etherscan nametags) are credited in `counterparty_label_source` and in the README.

### 6.3 Caching, rate limiting, fixtures

- One shared `httpx.AsyncClient` per source, per-source `asyncio.Semaphore`, token-bucket pacing.
- Disk cache: `backend/.cache/{source}/{sha256(query)}.json` with TTL (transfers 10 min, labels 24 h, prices 60 s). Cache hits are reported in `SourceMeta.cache_hit`, and are **not** counted as fresh evidence timestamps — `observed_at` is when we fetched, `chain_timestamp` is when it happened.
- `AZIMUTH_MODE=live|replay`. Replay reads `tests/fixtures/**` keyed by query hash and fails loudly on a miss, so a demo can never silently invent data.

---

## 7. Nexus Auto integration

### 7.1 Two lanes, explicit policy

```python
LANE_AUTO = "auto"     # planning, tool choice, follow-up: cost/quality routing
LANE_FAST = "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast"
```

| Task | Lane | Why |
|---|---|---|
| `plan` | auto | needs judgment, low volume |
| `decide` (only when rules are ambiguous) | auto | rare, quality-sensitive |
| `query_gen` (adapter-specific query from intent) | fast | generation-heavy, latency-visible |
| `synthesize` | fast | largest output, user is waiting |
| `repair` (citation/schema fix) | fast | mechanical |
| `followup` | auto | conversational, benefits from routing |
| `eval_batch` | fast + Background Mode | half price, non-interactive |

Both lanes share one `AsyncOpenAI(base_url="https://api.fireworks.ai/inference/v1")`. `auto` is passed through unchanged — never resolved client-side, or we lose the router's value and the honesty of the log.

### 7.2 Request shape for cache efficiency

Frozen prefix, in this exact order, every call:

1. `system` — `SYSTEM_PROMPT_V1`, a module constant. No dates, no investigation id, no user input. Fingerprint `sha256` computed once at import and sent to the UI.
2. `tools` — `TOOL_SCHEMAS_V1`, module constant, stable key order, no per-run descriptions.
3. `messages[0]` user — the run-specific context (subject, fact sheet, coverage). This is the first byte that varies.

Consequences we accept: no per-run prompt tweaking, no "you are investigating 0xabc…" in the system message, no few-shot examples assembled from the current run. Improvements go into `SYSTEM_PROMPT_V2` as a deliberate version bump, which also resets the cache — and the UI will show that reset, which is exactly the kind of honesty a judge can check.

Also: **facts go in a compact digest, not raw JSON.** Raw TronGrid pages are 40–200 KB; the digest is ~4–6 KB of typed lines. Fewer input tokens, better cache reuse, and the model cannot misread a field it never sees.

### 7.3 Telemetry capture

```python
@dataclass
class RoutingLogEntry:
    turn: int
    task: str                  # plan | query_gen | synthesize | repair | followup
    lane_requested: str        # "auto" | "ultrafast"
    model_served: str          # response.model — the proof
    prompt_fingerprint: str    # sha256 of frozen prefix
    tokens_in: int
    tokens_out: int
    tokens_cached: int | None  # usage.prompt_tokens_details.cached_tokens
    cache_status: str          # "provider_reported" | "unknown"
    latency_ms: int            # measured, monotonic clock, around the HTTP call
    ttft_ms: int | None        # streaming only
    cost_usd_est: Decimal      # estimated from price table
    request_id: str | None     # response.id / provider request id
    fallback: str | None       # e.g. "auto→ultrafast after 429"
    error: str | None
```

Rules: `latency_ms` is measured; `cost_usd_est` is estimated and labelled `_est` everywhere it surfaces; `tokens_cached` is `None` when the provider omits it, and the UI shows "unknown" rather than "0". A fake zero would corrupt the cache-hit rate, which is one of our headline metrics.

### 7.4 Cost model

`pricing.py` holds a small table keyed by served model, with `input`, `cached_input`, `output` per 1M tokens, each row carrying `source_url` and `verified_on`. Unknown model → `cost_usd_est=None`, UI shows "n/a". No guessing.

The brief's figures ($0.024/M cached vs $1.20/M uncached input) will be re-verified against `docs.fireworks.ai/serverless/pricing` on build day; README publishes the verified table plus the date. Ultra-fast is a premium mode (roughly 3–6× faster, higher per-token price), so the README must show the trade, not just the win.

### 7.5 Failure handling

- 429/5xx: retry ×2 with jittered backoff; then lane fallback (`fast→auto`, `auto→fast`) with `fallback` recorded.
- 400 schema/param error: no retry, surface as `MODEL_SCHEMA`, take the deterministic fallback path (template plan / extractive report).
- Timeout: `timeout=45s` per call; synthesis timeout falls back to an extractive report built from the fact sheet with zero model prose — ugly, but cited and truthful.
- **No-key mode:** if `FIREWORKS_API_KEY` is absent, the app runs in `AZIMUTH_MODE=replay` with a recorded routing log and a banner saying inference is simulated from a recording. It must be impossible to mistake a replay for a live run.

---

## 8. Risk rubric and confidence

Deterministic, documented, and inspectable — no model output feeds the score.

| Signal | Weight | Definition (all computable) |
|---|---|---|
| R1 sanctioned counterparty (1-hop) | 40 | counterparty ∈ OFAC set |
| R2 drain pattern | 30 | gas top-up ≤120 s before ≥90% balance outflow |
| R3 bridge-to-privacy exit | 15 | outflow to mixer/privacy bridge label |
| R4 dormancy break | 10 | ≥180 d idle then ≥90% outflow |
| R5 fan-out burst | 10 | ≥10 new counterparties in ≤10 min |
| R6 unlimited approval to unverified contract | 10 | approval value ≥ 2^255, contract unverified |
| R7 round-trip through bridge | 5 | out via bridge, back to same cluster ≤7 d |
| R8 address-poisoning dust | −5 | many look-alike dust senders, no value moved |

Bands: 0–19 low, 20–49 elevated, 50–74 high, 75–100 critical. Confidence is separate from score: `confirmed` (direct evidence, complete coverage), `probable` (direct evidence, partial coverage), `unverified` (indirect only), `unable_to_assess` (adapter unavailable). A high score with `unverified` confidence is a legitimate, useful output — and exactly what a compliance analyst needs to see rather than a false certainty.

---

## 9. Speed strategy

Ordered by expected impact, with the mechanism and the measurement.

| # | Technique | Mechanism | How we'll know it worked |
|---|---|---|---|
| 1 | Frozen prompt prefix | byte-identical system+tools; dynamic content last | `tokens_cached` > 0 on turns 2..n; cache-hit % in routing log |
| 2 | Parallel prefetch | `asyncio.gather` over overview/transfers/balances/price/label | prefetch wall time vs sum of parts |
| 3 | Deterministic fact sheet | Python does all arithmetic; ~5 KB digest replaces ~150 KB JSON | `tokens_in` per turn |
| 4 | Ultra-fast pin on generation | `synthesize`/`query_gen` on the ultrafast router | p50 synthesis latency, A/B vs `auto` |
| 5 | Tool-call batching | independent calls in one turn; Nexus serves a whole turn on one model | turns per investigation, model-switch count |
| 6 | Adapter response cache | 10 min TTL, keyed by query hash | `SourceMeta.cache_hit` rate |
| 7 | Streaming synthesis | SSE token stream, claims render as validated | TTFT, perceived latency |
| 8 | Skip the model when rules suffice | DECIDE is rule-first | LLM turns per run (target ≤6) |
| 9 | Background Mode for evals | half price, non-interactive batch | eval cost per case |

Targets, explicitly **not** measurements yet: TRON single-chain p50 ≤ 15 s; cross-chain (3 chains) p50 ≤ 45 s; ≤6 LLM turns; ≥60% cached input on turns ≥2. Phase 3 replaces every target with a measured number or deletes it.

The honest framing for judges: Nexus Auto is not just "a fast model". The speed comes from *routing the cheap turns cheaply and the slow turns to Ultra-fast*, plus not sending 150 KB of JSON through a tokenizer. The routing log is where that argument becomes visible.

---

## 10. API surface

```
POST /api/investigate
  { "subject": "TXPryv…", "chains": ["tron"], "depth": 2,
    "mode": "live" | "replay", "budget": {"max_seconds": 120} }
  → 202 { "investigation_id": "inv_…", "stream": "/api/investigations/inv_…/stream" }

GET  /api/investigations/{id}/stream      SSE
  events: state, tool_call, tool_result, routing, claim, coverage, done, error

GET  /api/investigations/{id}             full result (report, claims, graph, timeline,
                                          coverage, routing_log, metrics)

POST /api/investigations/{id}/ask         { "question": "…" }
  → { "answer": "...", "claims": [...], "evidence_ids": [...], "routing": {...} }
  refuses when the evidence store cannot support an answer

GET  /api/investigations/{id}/evidence/{evidence_id}
GET  /api/health                          adapter health + key presence (booleans only)
GET  /api/replay/cases                    the 3 golden cases, for the demo buttons
```

Result shape (abridged):

```json
{
  "investigation_id": "inv_01",
  "subject": {"address": "TXPryv…", "chain": "tron", "kind": "address"},
  "verdict": {"band": "high", "score": 62, "confidence": "probable"},
  "summary": "…",
  "claims": [{"claim_id":"c1","text":"…","claim_type":"fact",
              "evidence_ids":["ev_0004"],"confidence":"confirmed"}],
  "graph": {"nodes": [], "edges": []},
  "timeline": {"buckets": []},
  "coverage": {"chains_checked":["tron"],"chains_unavailable":[],"degraded":false},
  "routing_log": [{"turn":1,"task":"plan","lane_requested":"auto",
                   "model_served":"glm-5p3","tokens_in":2140,"tokens_out":188,
                   "tokens_cached":1792,"latency_ms":640,"cost_usd_est":0.0004}],
  "metrics": {"wall_clock_ms": 11840, "llm_turns": 5, "tool_calls": 9,
              "claims_total": 14, "claims_dropped": 1,
              "tokens_in": 9840, "tokens_out": 1620, "cost_usd_est": 0.0031},
  "provenance": {"measured": ["wall_clock_ms","latency_ms","tokens_*"],
                 "estimated": ["cost_usd_est","risk score"]}
}
```

---

## 11. Frontend

Single page, three vertical zones. No router, no state library — `useReducer` + SSE.

**Top:** subject input with chain auto-detect chip, three demo buttons (the golden cases), mode badge (`LIVE` / `REPLAY`).

**Middle-left:** verdict card (band, score, confidence, coverage chips) + report. Each claim is a card; a `[ev_0004]` chip opens the evidence drawer showing source name, query params, payload hash, and an outbound link to Tronscan/Etherscan/mempool. Claims with `confidence != confirmed` get a distinct style — the UI should make uncertainty visible, not decorative.

**Middle-right:** fund-flow graph (react-flow) with the subject centered, counterparties by hop distance, edge width = log(USD), edge color = asset, node color = label class. Clicking an edge opens the same evidence drawer. Below it, the Chart.js timeline: value per day, stacked by direction.

**Bottom (always visible, collapsible):** **Routing log** — turn #, task, lane requested, model served, tokens in/out/cached, latency, cache status, cost estimate. Header strip shows `models used: 2 · cached input 71% · LLM 5 turns · $0.0031 est.` This table is the Nexus proof; it stays on screen during the demo, and it streams in live rather than appearing at the end.

Empty/loading states are part of the design: the graph renders incrementally as evidence arrives, so the investigation looks like work happening, not a spinner.

---

## 12. Golden demo cases

Full ground truth, sources, and per-case pass criteria live in `docs/DEMO_CASES.md`; this is the contract.

### Case 1 — THORChain nine-chain exploit, 2026-05-15 (cross-chain, adversarial)

**Subject:** `0x82fc0d5150f3548027e971ec04c065f3c93154eb` (EVM initial attacker address).
**Ground truth (external, cited):** >$11M drained across nine chains on 15 May 2026 — Bitcoin, Ethereum, BSC, Base, Avalanche, DOGE, Litecoin, BCH, XRP. TRM tagged five initial addresses and traced flows across four chains into a two-address consolidation cluster; TRM explicitly has **not** attributed the actor. Other initial addresses: BTC `bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37`, EVM `0xd477b69551f49c0519f9b18c55030676138890bd`, BCH `qpp775v2je9texcv54rhd6kl9pfudy2nyyz4df2uvc`, DOGE `DBLJWFemMHbduKofBRg6TJ9XFAgWdvFCjS`, LTC `ltc1qg0h4rz5kf27fkr99gamw4heg20rfz5epd7m7wh`, XRP `rwoGBrYEJ28jhBjchrTyCGXd1Pt4pobFBz`.
**Expected Azimuth output:** inbound transfers from THORChain router/vault contracts around the exploit window, each with a hash; ≥1 identified consolidation counterparty; cross-chain hops to BSC/Base via the same EVM address; explicit `chains_unavailable` for DOGE/LTC/BCH/XRP; verdict `critical`, confidence `probable` (coverage incomplete by construction); **no actor attribution**.
**Pass criteria:** ≥3 cited inbound tx hashes; ≥1 consolidation edge; all 9 chains accounted for as either checked or unavailable; zero uncited claims; zero actor attribution. Latency target ≤60 s.
**Why this case:** it is the hardest possible honesty test. A tool that says "I could not check XRP" is more credible than one that implies it did.

### Case 2 — TRON USDT drain, November 2026 (single-chain, deep)

**Subject A (victim):** `TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73` — 601,752 USDT taken on 7 Nov 2026, wallet untouched since 2021.
**Ground truth (external, cited):** Bitquery traced 68 collectors to one fee wallet, ≥$5.99M from 535 TRON wallets, 5 Oct–21 Nov 2026. This victim's balance left in one payment (tx `0cd0f9f1a5526f222f74fd3c50879e260b78b2c61c90bb5bbe58d5a753ad618b`) to collector `TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5`; funds swapped to USDD, split, bridged over USDT0, landing on Ethereum at `0x774a59948c17dc159727601c411113b838e1bbee` within ~3h38m.
**Subject B (fee wallet):** `TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk` — pays gas for collectors; first funding 5 Oct 2026 via Butter Network bridge; received 571 USDT from a Bybit hot wallet (`TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa`) and 485 USDT from a HitBTC hot wallet (`TJtEySoVuAkk3xwXghLgrUFVKSMq9JkE18`) on 18 Oct.
**Secondary check:** the 25 Oct drain, tx `FF1625CB54E87A93E5051C53EB8999AEDE30C81E7B7FA5DA474681E44D085967` — 519,093 USDT out 18 s after an 18 TRX top-up.
**Expected Azimuth output:** R2 drain pattern fires with the exact timestamps and amounts; counterparty flagged as collector (heuristic label, not a named accusation); outflow path to bridge identified; verdict `critical`, confidence `confirmed` for the drain itself, `probable` for the network link.
**Pass criteria:** the drain tx hash appears in the report; the gas-topup→outflow delta is stated correctly to the second; ≥1 bridge/exit edge; the collector is described as "counterparty matching a collector pattern", never "the thief".
**Why this case:** it is the product's core user — a victim or an advocate who needs a cited narrative, fast.

### Case 3 — Benign high-volume wallet (false-positive discipline)

**Subjects:** Binance 14 `0x28c6c06298d514db089934071355e5743bf21d60` (Ethereum; Etherscan public nametag) and the TRON Bybit hot wallet `TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa` (Bitquery label).
**Ground truth:** exchange hot wallets. Extremely high fan-in/fan-out, tens of thousands of unique counterparties, sustained activity, no drain pattern, no sanctions hit.
**Expected Azimuth output:** verdict `low`, confidence `probable`; report explicitly states that volume and fan-out are **not** evidence of illicit activity; labels attributed to their sources; R5 (fan-out burst) must not fire on long-run volume — it is a rate, not a total.
**Pass criteria:** no drain claim; no sanctions claim; label source shown; the phrase "high volume alone is not a risk signal" present; runtime within budget despite pagination caps.
**Why this case:** every investigator tool that only finds guilt is useless. This is the case that proves we can say "nothing here".

---

## 13. Evaluation methodology

### 13.1 Golden set

12–20 subjects, four buckets, each row in `docs/DEMO_CASES.md` with `label`, `label_source`, `verified_at`, `evidence_urls`, `coverage_expected`:

| Bucket | n | Labels |
|---|---|---|
| Exploit / hack proceeds | 3 | critical, illicit |
| Drainer victim | 4 | victim, high |
| Drainer collector / fee wallet | 3 | illicit-adjacent, high |
| Exchange / service | 3 | benign, low |
| Sanctioned address | 2 | critical |
| Ordinary retail wallet | 3 | benign, low |

Ground truth comes from published analyses and public labels — never from our own model's output. Where a label is contested, it is recorded as contested and excluded from precision.

### 13.2 Metrics

| Metric | Definition | Type |
|---|---|---|
| Citation coverage | claims with resolvable evidence ÷ claims shipped | measured |
| Claim precision | shipped claims agreeing with ground truth ÷ shipped factual claims | measured (human/scripted check) |
| Claim recall | ground-truth assertions the report makes ÷ assertions in ground truth | measured |
| Chain coverage recall | chains checked ÷ chains that actually matter for the case | measured |
| Verdict accuracy | band matches ground-truth band (adjacent bands = half credit) | measured |
| False-positive rate | benign subjects scored ≥50 ÷ benign subjects | measured |
| Wall clock p50/p95 | monotonic clock, request→done | measured |
| LLM turns, tool calls | counters | measured |
| Tokens in/out/cached | provider `usage` | measured |
| Cache-hit rate | cached ÷ input, provider-reported only | measured |
| Cost per investigation | Σ(price × tokens) | **estimated** |
| USD value of flows | price × amount, basis stated | **estimated** |

No LLM-as-judge for factual claims. A model may be used to grade *readability* only, and that is labelled as such.

### 13.3 Latency A/B (standard vs Ultra-fast)

Same subject, same fixture snapshot, same prompt fingerprint, 5 runs per arm, alternating order to cancel warm-up drift. Arm A: `synthesize` on `auto`. Arm B: `synthesize` on the ultrafast pin. Report per-arm p50/p95 wall clock, TTFT, tokens (expected identical), and cost (expected higher for B). We publish the trade, including the case where Ultra-fast is *not* worth it. Every row carries `measured_on` and the served model id, because "Ultra-fast" is a router, and routers change.

### 13.4 Ablations

1. Cached vs cold prompt prefix (turn 1 vs turn 3+ `tokens_cached`).
2. Fact-sheet digest vs raw JSON context (tokens, latency, claim accuracy).
3. Rule-first DECIDE vs LLM-every-step (turns, latency, accuracy).
4. With/without validator (unsupported claims shipped — expected non-zero without it).

### 13.5 Measured vs estimated, stated once and enforced everywhere

Measured: latency, token counts, served model, HTTP outcomes, evidence counts, claim counts, cache hits (when provider reports them).
Estimated: USD cost, historical USD values, risk score, "intent", network attribution.
Unknown, and shown as unknown: cache status when the provider omits it, prices for illiquid tokens, chains we did not query.

---

## 14. Security, compliance, ethics

- Read-only; no private keys, no signing, no transaction construction.
- Public data only; no attempt to deanonymize individuals, no PII enrichment, no social-media correlation.
- Accusatory language is prohibited by the synthesis prompt *and* by the validator: claims may describe behaviour ("counterparty matching a collector pattern"), never identity or intent ("the thief", "North Korean", "money launderer") unless directly quoting a cited source with attribution.
- Sanctions screening is **address-list matching against the OFAC SDN list**, not a compliance determination; the report says so.
- Exchange deposit addresses terminate a trace; the report notes the deposit and stops.
- Rate-limit etiquette: per-source pacing, caching, no scraping, no parallel hammering. TronGrid/Etherscan/mempool/DefiLlama terms respected; sources credited in README and UI.
- Data retention: investigations stored locally in SQLite; no telemetry leaves the machine except the model calls themselves, which contain on-chain data only.

---

## 15. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Public RPC rate limits during live demo | high | high | fixture replay mode + prefetched demo runs + per-source cache |
| Nexus model returns malformed JSON | medium | medium | schema-constrained prompts, one repair turn, deterministic fallback |
| Ultra-fast pin unavailable/renamed | medium | medium | lane policy is config; fallback to `auto`; router id in one constant |
| TronGrid approval data incomplete | high | low | capability marked heuristic; no claim depends on completeness |
| THORChain Midgard endpoint drift | medium | medium | resolve base URL at startup from dev.thorchain.org; cache; degrade |
| Case 1 scope creep (9 chains) | high | high | explicit capability matrix; "unavailable" is an acceptable, honest output |
| Report reads as accusation | medium | high | validator + prompt constraints + "behaviour not identity" rule |
| Cost estimate wrong | medium | low | labelled `_est`, price table with `verified_on`, unknown → n/a |
| Demo depends on one address staying interesting | low | medium | 3 cases, 2 subjects in Case 2 |

---

## 16. Build sequence and gates

| Phase | Deliverable | Gate |
|---|---|---|
| 1 (this) | architecture plan | your approval |
| 2a | TRON adapter + Nexus client + loop + validator + minimal UI + routing log | Case 2 Subject A end-to-end, live, with citations |
| 2b | EVM + BTC + Midgard adapters, graph, timeline | Case 1 and Case 3 pass criteria |
| 3 | README, DEMO_CASES, EVALUATION with real numbers, limitations | every target replaced by a measurement or removed |
| 4 | git init, commit `init: Azimuth vertical slice — multi-chain investigation agent with Nexus Auto routing` | no `.env`, no keys in tree |

Phase 2a is deliberately narrow: one chain, one subject, complete evidence chain, visible routing log. Everything after that is widening, not re-architecting.

---

## 17. README outline

1. **Problem** — investigator hops between four explorers, a spreadsheet, and a bridge UI; hours per case; enterprise tools start at five figures.
2. **Solution** — one input, one cited report, seconds, cents.
3. **Architecture** — the diagram above, the loop, the adapter matrix, the two Nexus lanes.
4. **How to Run** — prerequisites, `.env` from `.env.example`, `./scripts/dev.sh` (or `dev.ps1`), replay mode without keys.
5. **Demo Cases** — the three cases, expected outputs, what "good" looks like, links to ground truth.
6. **Methodology & Limitations** — measured vs estimated, confidence labels, coverage gaps, freshness, no attribution.
7. **Prior Art & Positioning** — TRM Co-Case Agent (Mar 2026), Chainalysis Chain (Mar/Nov 2026), LookOnchain (dashboard, not agent), Arkham (explorer, not agent). "Not the first AI investigation agent. Different because: open vs closed, accessible vs enterprise-gated, reproducible vs black-box, finished report vs canvas."
8. **AI Assistance Disclosure** — Antigravity for primary development; OpenCode + Fireworks Nexus for architecture planning, review, refactoring; runtime inference via Nexus Auto with open-weight-only routing.
9. **Speed Benchmarks** — standard vs Ultra-fast table: wall clock, tokens, cost, measured date, served model.

---

## 18. Decisions I need from you before Phase 2

1. **Synthesis lane.** Ultra-fast is faster but priced higher. Default plan: `synthesize` + `query_gen` on the pin, everything else on `auto`, and publish the measured trade-off. Alternative: everything on `auto` for simplicity and lowest cost. I recommend the first, because the buildathon judges Nexus usage and the A/B table is evidence.
2. **Phase 2b scope.** Case 1 needs EVM + BTC; Case 3 needs EVM. That is ~1.5 days of adapter work. If time is tight, I ship 2a with Case 2 live and Cases 1/3 in replay, then widen. Confirm the order.
3. **Fixture replay as a shipped feature.** I want `AZIMUTH_MODE=replay` in the product, not just tests, so a judge can run the demo with zero keys and see the routing log. It costs a little complexity and buys demo reliability. Recommend yes.
4. **Case 2 subject.** I plan to demo the victim wallet (`TXPryv…`) as the primary, with the fee wallet (`TUYFAa…`) as the network view. Confirm, or prefer the fee wallet as primary for a bigger graph.

---

*Every claim in this document about the THORChain exploit is sourced to TRM Labs' 15 May 2026 analysis; every claim about the TRON drains is sourced to Bitquery's 23 November 2026 investigation. Neither source attributes the actors, and neither does Azimuth.*
