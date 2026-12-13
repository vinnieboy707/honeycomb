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
- The measurement behind that bound, 2026-12-13: window 23:24:52Z to 23:30:36Z,
  sources Dexscreener and GeckoTerminal, four Base tokens, n = 29 paired reads,
  median 16.1 bps, p95 32.4 bps, worst 32.4 bps. 43 of 72 reads had no pair
  because the second source answered http_429. Bound 50 bps = worst x 1.5,
  provisional while n is under 30. When a source refuses, the trade waits; it
  does not spend.
