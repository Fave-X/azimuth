# Limitations

Stated plainly. Nothing here is a caveat added after the fact; each item is enforced or surfaced
in the product.

## Chain coverage

- **Etherscan V2 free tier covers Ethereum, Arbitrum and Polygon.** BSC, Base, Avalanche and
  Optimism return `plan_not_supported` on a free key.
- **Routescan keyless fallback** covers Avalanche in practice. It reports Base and Optimism as
  "chain not supported" at the documented endpoint.
- **Blockscout keyless fallback** covers Optimism. Base Blockscout answers 403 to non-browser
  clients, so **Base has no working free keyless provider** in this build and is always reported
  as `plan_not_supported`, never as clean.
- **DOGE, Litecoin, Bitcoin Cash and XRP are not integrated.** THORChain can move value on them;
  they are listed in `coverage.chains_unavailable` with reason `adapter_not_supported`.
- **Solana is best effort.** The public RPC rate-limits and sometimes times out; the adapter
  degrades. Counterparties are derived from balance deltas, not parsed instructions, so the graph
  is shallow and outflows show `multiple-accounts` rather than a resolved recipient.

## Balances and values

- **EVM token balances are not available on the free tier.** A token outflow's share of holdings
  stays unknown, so R2 (drain pattern) cannot fire on EVM token outflows. Native balances are
  fetched.
- **USD values are current spot prices** (DefiLlama, CoinGecko fallback), tagged
  `usd_basis="current"`. They are not historical values at transaction time. A missing price stays
  `None`, never zero.
- **Token symbols come from the chain.** Spam tokens can carry misleading names; the report shows
  what the chain says and does not endorse it.

## Data quality and freshness

- **TRON approvals are heuristic**, decoded from `approve`/`increaseAllowance` selectors. They are
  marked heuristic, and no claim depends on their completeness.
- **EVM approvals** come from `Approval` logs where the provider serves them.
- **Transfers are capped** (500 per EVM chain, 200 for TRON, 25 per Bitcoin page, 12 Solana
  transaction lookups). Truncation is reported, never hidden.
- **Sanctions screening is exact-address matching** against the OFAC SDN list, cached for 24 hours.
  It is an address match, not a compliance determination. If the list cannot be loaded, screening
  is reported unavailable; the tool never says an address is not sanctioned.
- **Labels are third-party or heuristic.** Curated entries carry their source; heuristics are
  labelled as heuristics. A label describes an entity type, not the risk of any single transfer.

## Rubric

- The score is a **deterministic weighted sum of observed signals**, not a probability and not a
  compliance determination.
- **R3 (mixer exit) carries 15**, below the 20 threshold for the elevated band. A single mixer exit
  therefore reads "low" even when the destination is a labelled mixer. This is the approved rubric;
  it was not tuned to move a case.
- **R2 requires a balance share of at least 90%.** Without a token balance (EVM free tier) the
  share is unknown and R2 does not fire.
- **R5 is suppressed above 50 outbound transfers** so sustained exchange volume cannot be scored as
  a burst.
- Confidence is orthogonal to the score: `confirmed` means complete coverage for the claim,
  `probable` means partial coverage or an unknown headline metric, `unable_to_assess` means the
  data was not there.

## Attribution and language

- Azimuth **does not identify people, groups or countries**, and does not assert intent. Claims
  describe behaviour. A blocklist plus the validator reject accusatory wording.
- Reports describe on-chain observations and assessments. They are not legal, financial or
  compliance advice.

## Runtime and storage

- **SQLite with a single writer connection.** One process, one investigation writer; the dev server
  is not a multi-tenant deployment.
- **In-process background tasks.** A server restart loses in-flight runs; completed results persist.
- **Public API rate limits** are respected with pacing and caching, but a provider outage still
  degrades coverage. Bitcoin has a Blockstream fallback because mempool.space was intermittently
  unreachable during this build.
- **Replay bundles cover seven demo subjects.** Any other subject in zero-key replay returns 409 by
  design; data replay raises `FixtureMiss` on an unrecorded query.
- **Transaction views inspect one transaction.** A tx-hash investigation resolves the hash, reports
  sender, recipient and value, and offers pivots; it does not fetch either address's history until
  you investigate that address.
- **Prompt cache is per model and per prefix.** The v1 → v2 tool-schema bump reset it; v1 and v2
  latency numbers are not comparable.

## Evaluation

- The golden set has **12 hand-labelled subjects**. Labels come from public sources, not from an
  adjudicated ground truth, and n is small.
- The **benign Ethereum Foundation address was quiet** in the queried window, so its run reports
  `unable_to_assess`; the false-positive check rests mainly on the two exchange wallets and the
  active public wallet.
- Model output is not deterministic. The validator guarantees citations and number grounding; it
  does not guarantee that every relevant fact was included.
