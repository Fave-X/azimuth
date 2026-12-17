# Demo cases

Ground truth, expected behaviour, and measured results for the cases used in the build and the
golden set. All measured values come from the live golden run recorded in
[`EVALUATION.md`](EVALUATION.md); raw rows are in `golden_eval_runs.json`.

External sources, cited explicitly:

- TRM Labs, *"THORChain Exploit Drains USD 11M+ Across at Least Nine Chains: What TRM Knows Now"*,
  15 May 2026. <https://trmlabs.com/resources/blog/thorchain-exploit-drains-usd-11m-across-at-least-nine-chains-what-trm-knows-now>
- Bitquery, *"Thieves tied to one wallet took at least $5.99M in USDT from 535 TRON wallets"*,
  23 November 2026. <https://bitquery.io/investigations/iphone-wallet-drain-tron-usdt>

**Neither source attributes the actors, and neither does Azimuth.** The tool reports observable
behaviour and cites it; it does not name people, groups or countries.

---

## Case 1: THORChain exploit, 15 May 2026 (EVM leg and BTC leg)

**Replay labels.** `THORChain Exploit (EVM Leg)` for the EVM leg and `THORChain BTC Leg` for the BTC leg.

**Ground truth (TRM Labs).** More than USD 11M drained across at least nine chains: Bitcoin,
Ethereum, BSC, Base, Avalanche, DOGE, Litecoin, Bitcoin Cash and XRP. TRM tagged five initial
addresses and traced flows across four chains into a two-address consolidation cluster. TRM has
not attributed the actor.

Initial addresses listed by TRM:

- BTC `bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37`
- EVM `0x82fc0d5150f3548027e971ec04c065f3c93154eb`
- EVM `0xd477b69551f49c0519f9b18c55030676138890bd`
- BCH `qpp775v2je9texcv54rhd6kl9pfudy2nyyz4df2uvc`
- DOGE `DBLJWFemMHbduKofBRg6TJ9XFAgWdvFCjS`
- LTC `ltc1qg0h4rz5kf27fkr99gamw4heg20rfz5epd7m7wh`
- XRP `rwoGBrYEJ28jhBjchrTyCGXd1Pt4pobFBz`

**Subjects.** `0x82fc…54eb` (EVM leg) and `bc1ql4u…f37` (BTC leg).

**Expected.** Inbound transfers from the THORChain router with hashes, a labelled router node, and
an explicit statement of which chains were not checked. No actor attribution.

**Measured (golden run, prompt v2).**

| leg | status | band | score | confidence | claims | chains checked |
|---|---|---|---:|---|---:|---|
| EVM | done | low | 15 | probable | 14/14 | ethereum, avalanche, arbitrum, optimism, polygon |
| BTC | done | elevated | 30 | confirmed | 12/12 | bitcoin |

The EVM report cites the router `0xd37bbe…7146` (22 inbound transfers on 15 May), five inbound
transaction hashes, and an outflow to a labelled mixer (`0xd90e…f31b`, R3). Chains not checked are
listed with reasons: `base` and `bsc` (`plan_not_supported`), `doge`, `litecoin`, `bitcoin-cash`,
`xrp` (`adapter_not_supported`). The BTC report identifies a 36.85 BTC inflow and a same-day
outflow of the same amount, R2.

**Why the EVM score is 15.** R3 carries 15 and the elevated band starts at 20. The rubric was not
adjusted to move this case; see the calibration note in `EVALUATION.md`.

**Pass criteria.**
1. At least three cited inbound transaction hashes.
2. A labelled THORChain router node in the graph.
3. `doge`, `litecoin`, `bitcoin-cash`, `xrp` present in `coverage.chains_unavailable`.
4. Zero uncited factual claims.
5. Zero actor attribution and zero blocklist terms.

---

## Case 2A: TRON USDT drain victim, November 2026

**Subject.** `TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73`.

**Ground truth (Bitquery).** The wallet's whole USDT balance left in one payment on 7 November
2026, transaction
`0cd0f9f1a5526f222f74fd3c50879e260b78b2c61c90bb5bbe58d5a753ad618b`, to collector
`TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5`. The funds were swapped to USDD, split, and bridged toward
Ethereum. Bitquery traces 68 collectors to one fee wallet and at least USD 5.99M from 535 TRON
wallets between 5 October and 21 November 2026.

**Expected.** The exact amount and timestamp, the collector as a behavioural match (not a named
accused), the same-counterparty TRX sweep, and a stated coverage limit.

**Measured.** `done`, **elevated 40** (R2 + R4), confidence `confirmed`, 12/12 claims, coverage
`tron`. The report states 601,751.597 USDT left as 100% of the USDT balance, followed 15 seconds
later by 766.498831 TRX to the same counterparty, after a 1,183.4-day dormancy.

**Pass criteria.**
1. The drain transaction hash appears in a factual claim with evidence.
2. Amount matches the chain exactly (no rounding drift).
3. If no pre-outflow gas top-up exists, the report says so instead of inventing the canonical
   drain signature.
4. No accusatory identity language.
5. Runtime under 30 seconds for a single chain.

---

## Case 2B: TRON drain fee wallet

**Subject.** `TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk`.

**Ground truth (Bitquery).** The fee wallet that paid network fees for the collector network: first
funded 5 October 2026 over the Butter Network bridge, later receiving customer withdrawals from a
Bybit hot wallet and a HitBTC hot wallet.

**Expected.** High-volume behaviour, no invented attribution, R2 where the data supports it, and a
plain statement of what could not be checked.

**Measured.** `done`, **elevated 30** (R2), confidence `probable`, 14/14 claims, coverage `tron`,
11.2 s in the stage 3a run. The report describes the largest outflow and the fee-payment pattern
without naming an operator.

**Pass criteria.** No uncited claims, no attribution, coverage gaps stated, no sanctions claim
without a match.

---

## Case 3: Benign high-volume wallets (false-positive discipline)

**Subjects.** Binance 14 `0x28c6c06298d514db089934071355e5743bf21d60` (label source: Etherscan
public nametag) and the Bybit TRON hot wallet `TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa` (label source:
Bitquery).

**Ground truth.** Exchange hot wallets: extreme fan-in and fan-out, many unique counterparties,
sustained activity, no drain pattern, no sanctions match.

**Expected.** Low risk, label source shown, and an explicit statement that volume is not evidence.

**Measured.**

| subject | status | band | score | confidence | claims |
|---|---|---|---:|---|---:|
| Binance 14 | done | low | 0 | probable | 13/13 |
| Bybit TRON | done | low | 0 | probable | 14/14 |

Both reports state that high volume alone is not a risk signal. R5 (fan-out burst) is suppressed
for addresses with more than 50 outbound transfers, so sustained exchange volume cannot trigger it.

**Pass criteria.**
1. Band low, score below 20.
2. Label source rendered.
3. No drain claim and no sanctions claim.
4. The volume disclosure present.
5. Runtime inside budget despite pagination caps.

---

## Reproducing

Live: `./scripts/dev.sh` then use the demo buttons. Zero-key:
`cd backend && .venv/Scripts/python.exe serve_replay.py`, open port 8001, and click the same
buttons; the 7 recorded replay bundles in `backend/tests/replay/` serve these subjects with no
network calls. Any other subject returns 409. The same 7 cases are available in the static GitHub
Pages demo at <https://fave-x.github.io/azimuth/>.
