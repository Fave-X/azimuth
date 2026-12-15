# Azimuth — Phase 2a (TRON vertical slice)

Azimuth investigates a wallet across public chain data and returns a report in which
every factual claim cites a transaction, plus a live log of which model served each turn.

This build is the **Phase 2a vertical slice**: one chain (TRON via TronGrid), the full
agent loop, the citation validator, SQLite persistence, and the UI with the routing log.
EVM, Bitcoin, Solana and THORChain adapters land in Phase 2b.

## Run

Prerequisites: Python 3.11+, Node 20+, and a `.env` at the repository root:

```
cp .env.example .env      # then fill FIREWORKS_API_KEY and TRONGRID_API_KEY
```

One command (Windows):

```powershell
./scripts/dev.ps1
```

One command (POSIX):

```bash
./scripts/dev.sh
```

Then open <http://localhost:5173>. The backend serves the API on
<http://127.0.0.1:8000> and also serves `frontend/dist` if you have run `npm run build`.

Without `FIREWORKS_API_KEY` the app starts in replay mode and says so in the header;
the routing log then shows recorded entries rather than live ones.

## What a run does

`POST /api/investigate` starts an async investigation:

1. **INTAKE** — chain detection and address validation.
2. **PREFETCH** — parallel account, transfer and approval queries; no model calls.
3. **PLAN** — `auto` lane proposes hypotheses and a window (schema-constrained).
4. **ACT** — typed tool calls only; the model cannot invent a query.
5. **OBSERVE** — deterministic fact sheet: flows, largest outflow, dormancy, counterparties.
6. **DECIDE** — rule engine; widens the window once if the first pass is empty.
7. **SYNTHESIZE** — Ultra-fast lane writes claims, each citing evidence ids.
8. **VALIDATE** — citation + numeric grounding gate; unsupported claims are dropped and counted.

Every model call is written to `routing_log` with `response.model`, tokens, cached tokens,
latency and an estimated cost. The UI renders that log live.

## Try it

The gate case is the November 2026 TRON drain:

```
TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73
```

Expected: a `done` report in roughly 5–10 seconds, 10–14 cited claims, and a routing log
with three turns (`plan` on `auto`, `query_gen` and `synthesize` on the Ultra-fast router).
The drain transaction is `0cd0f9f1a5526f222f74fd3c50879e260b78b2c61c90bb5bbe58d5a753ad618b`.

## Limits, stated plainly

- **EVM coverage depends on the Etherscan plan.** A free Etherscan V2 key answers
  Ethereum, Arbitrum and Polygon; BSC, Base, Avalanche and Optimism return
  "free API access is not supported for this chain" and are reported as
  `plan_not_supported`, never as clean.
- **One subject chain at a time.** TRON, EVM, Bitcoin and Solana are queried; DOGE,
  LTC, BCH and XRP are named in coverage as `adapter_not_supported` because THORChain
  can move value there and this build cannot follow it.
- **EVM token balances are not fetched.** Etherscan's free tier has no usable
  per-token balance feed, so a token outflow's share of holdings stays unknown
  instead of being estimated.
- **Approvals are heuristic on TRON** (decoded `approve` selectors) and log-derived
  on EVM; no claim depends on their completeness.
- **Sanctions screening is exact-address matching** against the OFAC SDN list, not a
  compliance determination; if the list cannot be loaded, screening is reported
  unavailable rather than "clean".
- **USD values are current spot prices** (DefiLlama, CoinGecko fallback), labelled
  `usd_basis="current"`; missing prices stay `None`, never zero.
- **Risk score is deterministic**, a weighted sum of fired signals (R1–R8). It is an
  indicator, not a compliance determination, and it is not model output.
- **Costs are estimates** computed from a price table verified on 2026-12-15; token counts
  and latency are measured.
- **No attribution.** The report describes behaviour, never identity or intent.

## Layout

```
backend/app/adapters   TronGrid client + normalized models
backend/app/agent      loop, facts, risk, validator, prompts
backend/app/nexus      two lanes, telemetry, pricing
backend/app/store      SQLite (investigations, steps, evidence, claims, routing)
frontend/src           React UI (routing log is a primary view)
scripts/gate_http.ps1  the Phase 2a acceptance check
```

`docs/ARCHITECTURE.md` holds the design rationale; the full specification is expanded in
Phase 3 alongside the evaluation protocol.
