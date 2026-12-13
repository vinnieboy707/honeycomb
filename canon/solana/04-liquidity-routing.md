# SOL-LIQ-04 — Liquidity and routing: Jupiter, Raydium, Orca, Meteora

- doc_id: `SOL-LIQ-04`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

All four vendors answered **HTTP 200** to plain HTTP. The quotes below are from
the live pages on the fetch date; nothing here is from memory.

## Sources in this file

| id | Source | Page URL | Fetched |
| --- | --- | --- | --- |
| L1 | Jupiter Swap API — overview | https://dev.jup.ag/docs/swap-api | 2026-12-13 |
| L2 | Jupiter — Rate Limits | https://developers.jup.ag/docs/portal/rate-limits (markdown twin `…/rate-limits.md`) | 2026-12-13 |
| L3 | Jupiter blog — "Why You Don't Get What You Were Quoted" | https://developers.jup.ag/blog/why-you-dont-get-what-you-were-quoted | 2026-12-13 |
| L4 | Raydium — Slippage and price impact | https://docs.raydium.io/algorithms/slippage-and-price-impact | 2026-12-13 |
| L5 | Raydium — CLMM fees | https://docs.raydium.io/products/clmm/fees | 2026-12-13 |
| L6 | Raydium — REST API surface | https://docs.raydium.io/sdk-api/rest-api | 2026-12-13 |
| L7 | Orca — Understanding Whirlpool fees | https://docs.orca.so/developers/architecture/whirlpool-fees | 2026-12-13 |
| L8 | Meteora — DLMM Pro fees | https://docs.meteora.ag/core-products/dlmm-pro/fees | 2026-12-13 |

---

## 1. Jupiter: two paths, one quote

**L1.** Jupiter offers two ways to trade:

| | Meta-Aggregator (`/order` + `/execute`) | Router (`/build` + `/submit` or own RPC) |
| --- | --- | --- |
| Routing | Metis, JupiterZ (RFQ market makers), Dflow, OKX all compete per request | Metis on-chain routing only |
| Who lands it | Jupiter | you, or Jupiter's `/submit` with SOL tips |
| Fee | Jupiter platform fee applies | "no Jupiter swap fee" |
| Use when | best price, simplest flow | CPI, custom instructions, own pipeline |

The quote response carries `outAmount`, `feeBps` and a `transaction` field; with
no `taker` the call "returns the quote only". The page says "Keyless requests are
limited to 0.5 requests per second", and names the failure mode of the other
path: "Transactions routed through JupiterZ cannot be modified after they are
returned".

**L2 — the rate limits, exactly:**

| Tier | Requests/s | Requests/min | API key |
| --- | --- | --- | --- |
| Keyless | 0.5 | 30 | no |
| Free | 1 | 60 | yes |
| Developer | 10 | 600 | yes |
| Launch | 50 | 3,000 | yes |
| Pro | 150 | 9,000 | yes |

"Rate limits are enforced using a 60-second sliding window" and apply "per
organisation, not per API key". `/swap/v2/execute` has its own bucket: 20 RPS
keyless, 50 RPS free, 100 RPS paid. Headers on 200 and 429:
`x-ratelimit-remaining`, `x-ratelimit-current`, `x-ratelimit-reset`.

A scanner that polls quotes at 10 RPS needs the Developer tier, and the 429 is a
routine event, not an outage.

## 2. Slippage, and why the quote is not the price

**L3 (Jupiter).** The opening example is the whole problem: quote 142.7 USDC,
wallet shows 141.3, chain says 141.9. "Three different numbers for the same
swap."

The page's causes: block latency (one or two blocks of delay and "the pool you're
hitting has different reserves than when you asked"), MEV extraction (sandwich:
buy before, sell after), and Prop AMM quote inflation. Its own worked example of
the third:

| Route | Quoted | Executed | Slippage |
| --- | --- | --- | --- |
| Route A (traditional AMM) | 100 tokens | 95 tokens | 5% |
| Route B (Prop AMM) | 150 tokens | 50 tokens | 66% |

"Route B wins the quote comparison. Route A delivers nearly 2x more tokens to the
wallet." That is why Jupiter routes on an estimated executed price (RTSE) and
simulates each route before picking: "The best quote is not the best swap."

Two vendor claims to record as claims, not facts:

- "Jupiter swaps execute with an average of +0.63 bps positive slippage."
- Jupiter Beam "lands transactions in 50-400ms (0-1 blocks)" against "standard
  RPC submission at 400ms-1.2s (1-3 blocks)", and "up to 34x lower value
  extraction" for MEV protection.

**L4 (Raydium)** separates the two ideas a scanner must never merge:

- "Price impact is a deterministic property of a trade against a specific pool
  state. Given (Δin, reserves), price impact is fully computable before the trade
  is submitted."
- "Slippage is the realized difference between the price you expected at quote
  time and the price you actually got at execution time. It is a function of
  latency, concurrent transactions, and block inclusion order — not of the pool
  math."
- Formula: `slippage = (quoted_out − actual_out) / quoted_out`.

Recommended tolerances from L4: stablecoin-stablecoin "can safely use 0.1%",
volatile meme pairs "often need 3–5% just to reliably land", and the SDK's
auto-slippage "defaults around max(0.5%, 2 × price_impact)". It also states that
`minAmountOut` is `amountOut × (1 − slippage)` and that a tight bound means the
swap reverts if sandwiched — "On Solana this is standard practice — rejection is
cheap."

That last sentence is the key economic fact: on Solana, a reverted swap costs
fees, not the trade. A scanner should prefer reversion to a bad fill.

## 3. Pool fees

**L5 (Raydium CLMM).** The trade-fee rate is "in units of
1/FEE_RATE_DENOMINATOR = 1/1_000_000 of volume", and the page's fee-tier table
shows `100` (0.01%) and `2_500` (0.25%) entries. Protocol and fund rates use the
same denominator but are applied to the trade fee, not to volume. The page warns
integrators: "The fee a quote returns can change between block N and block N+1
even if pool reserves haven't moved", because every swap shifts the volatility
accumulator.

**L7 (Orca).** `fee_rate` "is stored as a hundredths of a basis point on the
Whirlpool account. A 0.01% (1bps) swap fee would equate to a fee_rate value of
100." Then:

```
swap_fee    = (input_amount × fee_rate) / 1_000_000
protocol_fee = (swap_fee × protocol_fee_rate) / 10_000
LP_fee      = swap_fee - protocol_fee
```

"If 3% of the total swap fee is diverted to the protocol, the protocol_fee_rate
would be 300." Some Whirlpools use "Adaptive Fees" that respond to volatility
instead of a fixed rate.

**L8 (Meteora DLMM).** "The fee rate is the pool's base fee plus its dynamic fee,
if enabled, and never exceeds 99%." The formula is
`trading fee rate = min(base fee + dynamic fee, 99%)`. Numerators are over
`1,000,000,000`, so "a numerator of `1,000,000` is 0.1%", and every reachable fee
must be between 0.01% and 99% (1 bp = `100,000`). A pool that breaks those bounds
fails to create with `InvalidParameters`.

Meteora's dynamic-fee defaults, from the SDK: "the surcharge is capped at 20% of
the base fee, reached at a 15% price move, with a 10 second filter period, 120
second decay period and 50% reduction factor." Its worked example with a 0.25%
base fee shows the effective fee rising from 0.2500% at a 0.1% move to 0.2998% at
a 15% move.

**The scanner consequence.** Fee is not a constant per DEX. Raydium CLMM fees
move with volatility, Orca has adaptive pools, Meteora adds a dynamic surcharge.
Any stored fee assumption drifts, and the drift is the size of the edge.

## 4. Raydium's API limits and staleness

**L6.** All Raydium hosts "sit behind Cloudflare with progressive rate limiting
per source IP"; bursts return `HTTP 429` with `Retry-After`. The page gives one
number: "Aggregators with sustained `>120 req/min` against `transaction-v1` should
be running their own quote / route engine." It gives no table of per-endpoint
numbers.

Staleness, quoted: most API v3 read endpoints "are cached at the edge for 5–60
seconds", and "During large reorgs or congestion, there can be a 1–2 slot
divergence between the API's view and on-chain state." Its instruction: "if a
client is about to sign a transaction, re-fetch the relevant accounts via RPC,
never trust an API value blind."

That is the routing rule for the whole scanner: an aggregator quote is a lookup
hint, and the settlement number is an account read at a known slot.

## 5. What these pages do not give

- Jupiter publishes no minimum trade size and no per-route success rate.
- Raydium publishes no per-endpoint rate table in the page text read here.
- Orca and Meteora publish no landing rate.
- No vendor publishes the fee a *failed* swap costs. That number comes from the
  protocol: base fee + priority fee, paid whether it lands or not
  (`01-core-protocol.md`).
