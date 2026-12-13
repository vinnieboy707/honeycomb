# SOL-FAIL-07 — Known failure modes: slippage, failed transactions, sandwiching, MEV

- doc_id: `SOL-FAIL-07`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

## Sources in this file

| id | Source | Page URL | Fetched |
| --- | --- | --- | --- |
| X1 | Solana docs — Fee structure | https://solana.com/docs/core/fees/fee-structure | 2026-12-13 (page 429; text from `solana-com` @ 5de0b5f1) |
| X2 | Solana docs — Transaction confirmation and expiry | https://solana.com/docs/core/transactions/confirmation | 2026-12-13 (page 429; same source) |
| X3 | Solana docs — MEV protection | https://solana.com/docs/defi/mev-protection | 2026-12-13 (page 429; same source) |
| X4 | Jupiter blog — Why You Don't Get What You Were Quoted | https://developers.jup.ag/blog/why-you-dont-get-what-you-were-quoted | 2026-12-13 |
| X5 | Raydium — Slippage and price impact | https://docs.raydium.io/algorithms/slippage-and-price-impact | 2026-12-13 |
| X6 | Jito — Low Latency Transaction Send (tip minimum, landing) | https://docs.jito.wtf/lowlatencytxnsend/ | 2026-12-13 |
| X7 | MarginFi / Project 0 — Liquidating Accounts | https://docs.0.xyz/llms.mdx/guides/liquidating-accounts | 2026-12-13 |
| X8 | Save (Solend) — Liquidations | https://docs.save.finance/getting-started/liquidations | 2026-12-13 |

---

## 1. A failed transaction is not free

**X1, the sentence that matters:** "The total fee is deducted from the fee payer
before execution begins. If the transaction fails, the fee is still charged."

What is charged: the base fee (`5,000 lamports × signatures`) and the
prioritization fee (`ceil(cu_price × cu_limit / 1,000,000)` lamports). Neither is
refunded on failure, and the compute units are consumed either way.

Why transactions fail, from the same page and the compute-budget page
(`01-core-protocol.md`):

- the CU limit was too low and the transaction ran out of compute;
- a duplicate ComputeBudget instruction (`DuplicateInstruction`);
- `SetLoadedAccountsDataSizeLimit` of 0 (`InvalidLoadedAccountsDataSizeLimit`);
- a `RequestHeapFrame` that is not a multiple of 1,024, or outside 32–256 KiB
  (`InvalidInstructionData`);
- a slippage bound (`minAmountOut`) that the pool state no longer satisfies — the
  swap reverts by design (see X5).

The scanner rule: budget for failure. A pass that sends N attempts and lands M
pays N attempts' fees when the failed attempts were included in a block. **No
source read here gives a failure rate or an average cost of a failed attempt.**
That number must be measured per strategy.

## 2. Slippage: the quote is an estimate, not a promise

**X4 (Jupiter).** The same swap reports three numbers: "quote 142.7 USDC, wallet
shows 141.3, chain says 141.9." Causes given: block latency, MEV extraction, and
Prop AMM quote inflation. Jupiter's own worst-case example: a route quoting 150
tokens that executes at 50 — 66% slippage — still winning a naive quote
comparison.

**X5 (Raydium), the distinction that prevents most bad code:**

| | Price impact | Slippage |
| --- | --- | --- |
| What it is | deterministic, computable from (Δin, reserves) before sending | realized gap between quoted and actual, caused by latency, concurrent trades, inclusion order |
| Can you know it before the trade | yes | no |

Bounds: every swap carries `minAmountOut = amountOut × (1 − slippage)` (or
`maxAmountIn` for exact-output). Recommended tolerance from X5: 0.1% for
stablecoin pairs, 3–5% for volatile pairs "just to reliably land", SDK auto
around `max(0.5%, 2 × price_impact)`.

**The trade-off X5 states plainly:** a tight `minAmountOut` "cause[s] the victim
transaction to revert if sandwiched heavily, protecting funds (but wasting gas).
On Solana this is standard practice — rejection is cheap."

So there are two losses and a scanner must pick one: a loose bound that fills at a
bad price, or a tight bound that reverts and pays fees. On Solana the second is
usually the cheaper loss, and it is the only one that can be measured before the
fill.

## 3. Sandwiching and MEV on Solana

**X3 (Solana docs).** Solana reduces the MEV surface because "Transactions are
forwarded directly to the upcoming block leader rather than sitting in a shared
mempool", and unprocessed transactions "expire after 150 blocks (about 30 seconds
at 200ms slots)". MEV still occurs: "Much of the MEV activity on Solana is atomic
arbitrage", which the docs call generally beneficial, and "The harmful variety,
sandwich attacks, is what developers should actively protect against."

The sandwich mechanism on Solana, quoted: a searcher submits a bundle like
`[frontrun_tx, your_tx, backrun_tx]` and "the block engine executes them
atomically in order. The victim gets a worse execution price while the searcher
profits from the spread."

Defences X3 lists:

- tight slippage tolerance — "The single most effective defense";
- appropriate tips and priority fees so the transaction lands fast;
- `jitodontfront` on any instruction, which forces the block engine to put your
  transaction at index 0 — with Jito's own caveat that it "may help reduce
  sandwich attacks but is not guaranteed to do so";
- computing CU use tightly, because block space and per-account CU are limited.

**X6 (Jito)** confirms the ordering power behind the attack: bundles are
"executed sequentially and atomically", the auction ranks by reward per compute
unit, and the minimum tip is 1,000 lamports with the clearing price much higher.

**What is not sourced here.** No page read for this archive gives a measured
sandwich rate on Solana, a dollar value extracted, or a percentage of swaps
sandwiched. Jupiter's blog states its own MEV protection shows "up to 34x lower
value extraction compared to leading trading terminals (verified at
sandwiched.me)" — a vendor claim about its own product, recorded as a claim.

## 4. Liquidation-specific failures

**X7 (MarginFi/P0):**

- Over-seizing fails: "Since liquidation cannot raise health above zero, seizing
  too much will cause the instruction to fail." Operator guidance: "Start at
  70-80% of the theoretically liquidatable amount."
- Price moves between quote and landing: "prices may change by the time the
  transaction lands."
- Route risk: "there is no guarantee a profitable swap route exists to exit that
  liability", and "Liquidation is not inherently profitable."
- The transaction-shape limit: building liquidation + swap + repay into one
  transaction needs lookup tables and is "considerably difficult".

**X8 (Save/Solend):** liquidation depends on oracle prices (Pyth main, Switchboard
backup) and a weighted liquidation threshold; the liquidator repays 20% and
collects a 5% bounty. The page describes the mechanics and gives no failure
statistics.

**The scanner consequences, stated as checks:**

1. Never size a liquidation at 100% of the theoretical maximum (X7 says 70–80%).
2. Re-read the obligation at the slot you sign at, not at the slot you scanned.
3. Confirm the exit route exists and is deep before you enter the position.
4. Count the ATA rent and the swap slippage inside the bonus, or the bonus is not
   profit.

## 5. Expiry and retry

**X2.** "Every transaction includes a recent blockhash. If the transaction has not
landed in a block before that blockhash is more than 150 blocks old, about 30
seconds at 200ms slots, the network drops it and it can never be processed. That
makes retries safe: when a send times out, wait until the blockhash has expired,
then rebuild the transaction with a fresh blockhash and send it again."

And the read-after-write rule: "Use the same level for reads that follow a write.
If you send at `processed` and then read balances at `finalized`, the read can
return the state from before your transaction."

That is the whole retry contract: an expired transaction cannot be replayed, so a
retry with a stale blockhash cannot double-spend — but a retry before expiry is a
second live attempt, and both can land.

## 6. The failure-mode table

| Failure | What it costs | Source |
| --- | --- | --- |
| Transaction lands but reverts (slippage, CU, bad data) | base fee + priority fee, no fill | X1 |
| Transaction never lands (expired blockhash) | nothing on chain; time and RPC calls | X2 |
| Sandwich, loose slippage bound | difference between quoted and filled price | X3, X4, X5 |
| Sandwich, tight slippage bound | the revert cost above, and no fill | X5 |
| Over-sized liquidation (health above zero) | revert cost, no fill | X7 |
| Liquidation with no exit route | the seized asset at a price you cannot sell | X7 |
| Bundle that does not win the auction | no on-chain cost stated by the source | X6 |
| ATA creation inside the trade | 1,488,440 lamports rent-exempt (165-byte account) | `01-core-protocol.md`, `03-programs.md` |
