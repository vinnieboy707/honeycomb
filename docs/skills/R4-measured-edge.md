# R4 — measured-edge

Read this before you add or change a route, a venue, a probe size, or a fee line.

## When this rule applies

- Code adds, removes or edits a route, a venue, a pool, a probe size, a slippage value or a fee line.
- Code ranks opportunities, sizes a trade, or decides an edge is worth a trade.
- A reply calls a route profitable, or quotes a net number.

## The rules

- `net = gap - fees`. Fees are measured per leg. A round trip is two legs. Add the network fee.
- Every number carries n (how many samples), window (over what time), source (where it came from) and bound (its limit). No four, no number.
- Never invent a fee, bonus or limit. An empty result is a real result and must be said plainly.
- One quote at one moment is a snapshot, not an edge. Test more than one size and repeat over minutes.
- Replay a winning route only while it still clears the floor. Stop on the floor, on the cap, or after two reverts.

## Never

- A profit number from a quote. Only a fill counts.
- A fee table copied from memory. Read it from the code or the venue.
- "Looks profitable." Give the four fields or say the measurement is missing.

## Where this rule lives

- Long form for every repo that measures a route or states an edge.
- The two-source price on this repo's money path: `honeycomb/prices.py`. The
  allowed difference is one named constant there, `MAX_DIVERGENCE_BPS`, and a
  wider gap refuses the trade with both prices, both sources and the read time.
- The measurement behind that bound, 2026-12-13, window 23:37:38Z to
  23:39:00Z (82 s), sources Dexscreener, GeckoTerminal and DefiLlama, on the ten
  Base tokens of aave-keeper-base `src/flash.ts` `SWAP_PATHS`. The spread is the
  closest pair in one round, in bps:

  | Token | n | min | median | max |
  | --- | --- | --- | --- | --- |
  | WETH | 6 | 5.38 | 5.38 | 23.02 |
  | USDC | 6 | 0.05 | 0.05 | 0.05 |
  | cbBTC | 6 | 1.32 | 3.29 | 3.29 |
  | wstETH | 6 | 0.56 | 46.26 | 46.26 |
  | weETH | 6 | 24.81 | 24.81 | 24.81 |
  | cbETH | 6 | 1.31 | 1.31 | 1.31 |
  | EURC | 6 | 0.92 | 0.92 | 0.92 |
  | AAVE | 6 | 3.99 | 3.99 | 3.99 |
  | tBTC | 6 | 24.77 | 24.77 | 24.77 |
  | USDbC | 0 | - | - | no pair: Dexscreener no_pair, GeckoTerminal 429 |

  n = 54 paired rounds. The widest closest pair was 46.26 bps, so the bound is
  46.26 x 1.5 = 69.4, rounded to 70 bps. GeckoTerminal answered http_429 on 50
  of 60 reads and USDbC had no pair at all, so USDbC is left out of the bound
  rather than replaced with another token. Provisional: 82 s and n = 54 is a
  small sample. When a source refuses, the trade waits; it does not spend.
