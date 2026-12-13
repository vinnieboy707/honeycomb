# SOL-FLOW-06 — Block building and order flow: Jito bundles, tips, landing

- doc_id: `SOL-FLOW-06`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

## Sources in this file

| id | Source | Page URL | Fetched |
| --- | --- | --- | --- |
| F1 | Jito — Bundles | https://docs.jito.wtf/bundles/ | 2026-12-13 |
| F2 | Jito — Low Latency Transaction Send | https://docs.jito.wtf/lowlatencytxnsend/ | 2026-12-13 |
| F3 | Jito — Low Latency Transaction Feed | https://docs.jito.wtf/lowlatencytxnfeed/ | 2026-12-13 |
| F4 | Jito — Tip Floor API (live JSON) | https://bundles.jito.wtf/api/v1/bundles/tip_floor | 2026-12-13 05:34:34 UTC |
| F5 | Solana docs — MEV protection (dontfront) | https://solana.com/docs/defi/mev-protection | 2026-12-13 (page 429; text from `solana-com` @ 5de0b5f1, `defi/mev-protection.mdx`) |

---

## 1. What a bundle is

**F1.** "A bundle is a group of up to five transactions that execute sequentially
and atomically: all of them land, in order, or none do. Bundles give you MEV
protection, fast landing and revert protection."

Two ways in, per F1's own table:

| | Direct Bundle Ingest (DBI) | Block Engine |
| --- | --- | --- |
| Path | straight to a BAM node | through the Block Engine |
| Leaders served | BAM leaders only | BAM and non-BAM leaders |
| Access | allowlisted, separate DBI credentials | authorized key, or none |
| Without a key | not available | 1 request/s per IP, Block Engine auction first |

What happens to a DBI bundle, quoted closely: you submit one to five fully signed
transactions in bundle order; the node verifies every signature; "The bundle is
simulated. Only bundles in which every transaction succeeds move forward";
survivors enter the auction "ranked by total fees (priority fees and Jito tips)
per compute unit"; winners go to the leader as one atomic batch, and "If any
transaction fails at execution, the whole bundle reverts."

F1 also states the operational cost of the allowlist: "Access is allowlisted… A
Block Engine UUID does not grant DBI access", and "DBI serves BAM leader slots
only and pauses during BAM Node maintenance."

## 2. The auction and the tip

**F2.** "Bundles have tips bids associated with them; these bids are then
redistributed to the validators and their stakers." Bundle order inside one
auction is ranked "based on requested tip/cus-requested efficiency", and Jito
"submits the highest paying combination of bundles to the validator up to some CU
limit".

The floor, quoted: "Jito enforces a minimum tip of 1000 lamports for bundles.
During high-demand periods, this minimum tip might not be sufficient to
successfully navigate the auction, so it's crucial to set both a priority fee and
an additional Jito tip." F2 restates it: "The minimum tips is 1000 lamports".

Revert protection, from F2: `sendTransaction` is "a direct proxy to the Solana
sendTransaction RPC method, but forwards your transaction directly to the
validator", and `bundleOnly=true` sends it "exclusively as a single transaction
bundle" so it reverts rather than landing alone.

**F3** is the feed side: the same block-engine flow for transactions and bundles
delivered to searchers. Its landing-status model is the one to copy: a bundle is
`Pending`, `Landed`, `Invalid` (or `Failed`), and when landed the response carries
`landed_slot`, otherwise null.

## 3. The tip floor, as measured today

**F4** returned this JSON at 2026-12-13T05:34:34Z (values in SOL):

| Percentile | SOL | lamports |
| --- | --- | --- |
| 25th | 0.000002 | 2,000 |
| 50th | 0.00001 | 10,000 |
| 75th | 0.00002 | 20,000 |
| 95th | 0.0010344 | 1,034,400 |
| 99th | 0.0056430944 | 5,643,094 |
| EMA of the 50th | 0.000006344659 | about 6,345 |

This is a live measurement, not a published constant. It must be re-read before
any number is quoted as "the Jito tip", and the 95th/99th percentiles are where
competitive liquidations sit: 100× to 500× the median.

## 4. Landing facts, and what is not published

What the Jito pages state:

- The minimum tip is 1,000 lamports, and it is often not enough (F2).
- The auction ranks by reward per compute unit, so "a bundle that pays nothing
  will not land when there is competition" (F1).
- DBI bundles "don't appear in the bundle explorer. Confirm with
  getSignatureStatuses on your own RPC" (F1).
- Only bundles where every transaction succeeds are forwarded (F1).

What the Jito pages read here **do not** state: any aggregate landing rate, any
percentage of bundles that land, any latency in milliseconds, or any "tip to
landing probability" table. Those numbers are not on the pages; anyone quoting
them is quoting a third party.

The one latency claim in this archive is Jupiter's, and it is a vendor claim:
Beam lands in "50-400ms (0-1 blocks)" against "standard RPC submission at
400ms-1.2s (1-3 blocks)" (`04-liquidity-routing.md`, L3).

## 5. Sandwich protection and its limit

**F5 (Solana docs).** On Solana the mempool is not public — "Transactions are
forwarded directly to the upcoming block leader rather than sitting in a shared
mempool" — but extraction still happens through bundles:
`[frontrun_tx, your_tx, backrun_tx]`.

The mitigation is Jito's `jitodontfront` marker: any valid public key starting
with that prefix, added as a read-only non-signer account, forces the block
engine to place your transaction at index 0. The docs quote Jito's own limit:
*"This feature may help reduce sandwich attacks but is not guaranteed to do so and
is not a solution for all variations in transaction ordering, including any
ordering conducted by third parties."*

Three boundaries F5 states: the protection is "Block engine only" — transactions
sent straight to validators are not protected; it is "Mainnet/Testnet only"; and
"Set tight slippage tolerances" remains "The single most effective defense".

## 6. What this means for a scanner

1. A bundle is the unit of atomic execution, and its maximum is five transactions.
2. The tip is a bid, not a fee, and the floor (1,000 lamports) is far below the
   clearing price (95th percentile was 1,034,400 lamports on the fetch date).
3. A transaction that lands and fails still pays its fee — base fee plus priority
   fee (`01-core-protocol.md`). The Jito pages read here say what happens to a
   bundle (all of it reverts) but give **no** statement on what a reverted bundle
   costs. Treat the cost of a reverted bundle as unmeasured until it is measured.
4. No landing rate is published. A scanner that needs one must measure its own
   submissions and record slot, tip and outcome per attempt.
