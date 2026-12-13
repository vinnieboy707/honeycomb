# SOL-CLAIMS — hard numbers only, each with its URL and fetch date

- doc_id: `SOL-CLAIMS`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Every claim fetched: **2026-12-13**
- doc hash: see `00-index.md`
- Rule: one number, one source, one date. No range is invented, no value is
  averaged, and where a source gives no number this file says so.

`solana.com` answered **HTTP 429 (Vercel Security Checkpoint)** to every plain
HTTP request on the fetch date. Claims marked **(src repo)** are the official page
text read from `solana-foundation/solana-com` at commit
`5de0b5f1dc2eeae4ee4c4057d6dfa8e54b0a5b3e` (2026-12-11), at the path named.

## A. Fees and compute

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| A1 | Base fee per signature | 5,000 lamports | https://solana.com/docs/core/fees/fee-structure (src repo `core/fees/fee-structure.mdx`) | 2026-12-13 |
| A2 | Base fee burned | 50% (`DEFAULT_BURN_PERCENT = 50`) | same as A1 | 2026-12-13 |
| A3 | Priority fee formula | `ceil(compute_unit_price × compute_unit_limit / 1,000,000)` lamports | same as A1 | 2026-12-13 |
| A4 | Priority fee to validator | 100% (SIMD-0096) | same as A1 | 2026-12-13 |
| A5 | Default compute unit price (the floor) | 0 micro-lamports, so default priority fee 0 | same as A1 | 2026-12-13 |
| A6 | Minimum CU price the protocol enforces | none stated; `SetComputeUnitPrice` accepts 0 to `u64::MAX` | https://solana.com/docs/core/fees/compute-budget (src repo `core/fees/compute-budget.mdx`) | 2026-12-13 |
| A7 | Typical priority fee | **the source gives none**; it names Carbium, Helius, QuickNode, Triton as estimate providers | same as A1 | 2026-12-13 |
| A8 | Fee charged on failure | full fee, charged before execution | same as A1 | 2026-12-13 |
| A9 | Default CU per non-builtin instruction | 200,000 | same as A6 | 2026-12-13 |
| A10 | Default CU per builtin instruction | 3,000 (SIMD-0170) | same as A6 | 2026-12-13 |
| A11 | Max CU per transaction | 1,400,000 | same as A6 | 2026-12-13 |
| A12 | CU per block (200 ms slot, SIMD-0286) | 50,000,000 | same as A6 | 2026-12-13 |
| A13 | CU per writable account per block | 20,000,000 | same as A6 | 2026-12-13 |
| A14 | Accounts data growth per block | 50 MB | same as A6 | 2026-12-13 |
| A15 | Signature cost in the scheduler | 720 CU | same as A6 | 2026-12-13 |
| A16 | Write-lock cost in the scheduler | 300 CU | same as A6 | 2026-12-13 |

## B. Transaction and account limits

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| B1 | Max serialized transaction (legacy and v0) | 1,232 bytes | https://solana.com/docs/core/transactions/transaction-structure (src repo `core/transactions/transaction-structure.mdx`) | 2026-12-13 |
| B2 | Max serialized transaction (v1 format) | 4,096 bytes | same as B1 | 2026-12-13 |
| B3 | Accounts per transaction, enforced | 64 (legacy and v0) | https://solana.com/docs/core/constants-reference (src repo `core/constants-reference.mdx`) | 2026-12-13 |
| B4 | Accounts per transaction, hard ceiling | 256 (u8 index encoding) | same as B3 | 2026-12-13 |
| B5 | Accounts per transaction, v1 | 96, once SIMD-0596 activates | same as B3 | 2026-12-13 |
| B6 | Blockhash expiry | 150 slots, about 30 s at 200 ms slots | same as B3 | 2026-12-13 |
| B7 | Max account data | 10 MiB (10,485,760 bytes) | https://solana.com/docs/core/accounts (src repo `core/accounts/index.mdx`) | 2026-12-13 |
| B8 | Max data growth per instruction | 10 KiB (10,240 bytes) | same as B7 | 2026-12-13 |
| B9 | Max data growth per transaction | 20 MiB (20,971,520 bytes) | same as B7 | 2026-12-13 |
| B10 | Max PDA seeds | 16 including the bump (15 own) | https://solana.com/docs/core/pda (src repo `core/pda/index.mdx`) | 2026-12-13 |
| B11 | Max PDA seed length | 32 bytes | same as B10 | 2026-12-13 |
| B12 | Instruction stack depth | 5 (9 with SIMD-0268) | https://solana.com/docs/core/fees/compute-budget | 2026-12-13 |
| B13 | Heap frame bounds | 32 KiB to 256 KiB, in multiples of 1,024 | same as B6 | 2026-12-13 |
| B14 | Max loaded account data per transaction | 64 MiB (67,108,864 bytes) | same as B6 | 2026-12-13 |

## C. Rent (the deposit)

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| C1 | Lamports per byte, mainnet and devnet (October 2026) | 5,080 | https://solana.com/docs/core/rent (src repo `core/rent.mdx`) | 2026-12-13 |
| C2 | Rent-exempt minimum, 0-byte system account | 650,240 lamports | same as C1 | 2026-12-13 |
| C3 | Rent-exempt minimum, 165-byte Token account | 1,488,440 lamports | same as C1 | 2026-12-13 |
| C4 | Rent-exempt minimum, 170-byte Token-2022 ATA | 1,513,840 lamports | same as C1 | 2026-12-13 |
| C5 | Rent-exempt minimum, 1,500-byte account | 8,270,240 lamports | same as C1 | 2026-12-13 |
| C6 | Local test validator rate | 6,960 lamports per byte | same as C1 | 2026-12-13 |
| C7 | Ongoing rent collection | disabled; "Ask the network with `getMinimumBalanceForRentExemption`" | same as C1 | 2026-12-13 |

## D. Commitment and finality

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| D1 | `finalized` threshold | 80% of stake in one round, or 60% in each of two rounds | https://solana.com/docs/core/transactions/confirmation (src repo `core/transactions/confirmation.mdx`) | 2026-12-13 |
| D2 | Block finalization time after production | about 150 ms | same as D1 | 2026-12-13 |
| D3 | `confirmed` status | "same as `finalized`", kept for compatibility, planned for removal | same as D1 | 2026-12-13 |
| D4 | Default commitment when omitted | "usually `finalized`" | same as D1 | 2026-12-13 |
| D5 | Alpenglow | `confirmed` and `finalized` equivalent; 60% finalize or 80% notarize | https://docs.anza.xyz/consensus/commitments | 2026-12-13 |
| D6 | Tower BFT `confirmed` | 66%+ stake voted on the block | same as D5 | 2026-12-13 |

## E. Jito bundles and tips

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| E1 | Max transactions in a bundle | 5 | https://docs.jito.wtf/bundles/ | 2026-12-13 |
| E2 | Minimum bundle tip | 1,000 lamports | https://docs.jito.wtf/lowlatencytxnsend/ | 2026-12-13 |
| E3 | Rate for bundles with no key | 1 request/s per IP (Block Engine auction first) | https://docs.jito.wtf/bundles/ | 2026-12-13 |
| E4 | Landing rate | **the source gives none** (no percentage on any Jito page read) | https://docs.jito.wtf/lowlatencytxnsend/ | 2026-12-13 |
| E5 | Tip floor, 25th percentile | 0.000002 SOL (2,000 lamports) | https://bundles.jito.wtf/api/v1/bundles/tip_floor | 2026-12-13 05:34:34 UTC |
| E6 | Tip floor, 50th percentile | 0.00001 SOL (10,000 lamports) | same as E5 | 2026-12-13 05:34:34 UTC |
| E7 | Tip floor, 75th percentile | 0.00002 SOL (20,000 lamports) | same as E5 | 2026-12-13 05:34:34 UTC |
| E8 | Tip floor, 95th percentile | 0.0010344 SOL (1,034,400 lamports) | same as E5 | 2026-12-13 05:34:34 UTC |
| E9 | Tip floor, 99th percentile | 0.0056430944 SOL (5,643,094 lamports) | same as E5 | 2026-12-13 05:34:34 UTC |
| E10 | Tip floor, EMA of 50th | 0.000006344659 SOL (about 6,345 lamports) | same as E5 | 2026-12-13 05:34:34 UTC |

E5–E10 are a live measurement, not a published constant. They are the values the
API returned at that second.

## F. API rate limits

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| F1 | Jupiter keyless | 0.5 RPS / 30 per minute | https://developers.jup.ag/docs/portal/rate-limits | 2026-12-13 |
| F2 | Jupiter Free | 1 RPS / 60 per minute | same as F1 | 2026-12-13 |
| F3 | Jupiter Developer | 10 RPS / 600 per minute | same as F1 | 2026-12-13 |
| F4 | Jupiter Launch | 50 RPS / 3,000 per minute | same as F1 | 2026-12-13 |
| F5 | Jupiter Pro | 150 RPS / 9,000 per minute | same as F1 | 2026-12-13 |
| F6 | Jupiter window | 60-second sliding window, per organisation not per key | same as F1 | 2026-12-13 |
| F7 | Jupiter `/swap/v2/execute` bucket | 20 RPS keyless, 50 RPS free, 100 RPS paid | same as F1 | 2026-12-13 |
| F8 | Raydium sustained guidance | above 120 req/min on `transaction-v1`, run your own engine | https://docs.raydium.io/sdk-api/rest-api | 2026-12-13 |
| F9 | Raydium edge cache TTL | 5–60 seconds on API v3 reads | same as F8 | 2026-12-13 |
| F10 | Raydium staleness under congestion | 1–2 slots behind on-chain state | same as F8 | 2026-12-13 |
| F11 | Raydium per-endpoint rate table | **the page text gives none**; it says "progressive rate limiting per source IP" and returns 429 with `Retry-After` | same as F8 | 2026-12-13 |
| F12 | Orca / Meteora / Kamino / Save API rate limits | **no number given** on the pages read for this archive | — | — |
| F13 | Solana public RPC rate limits | **no number given** in the Agave or Firedancer docs | https://docs.anza.xyz/ | 2026-12-13 |

## G. Protocol fees

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| G1 | Raydium CLMM fee denominator | 1/1,000,000 of volume | https://docs.raydium.io/products/clmm/fees | 2026-12-13 |
| G2 | Raydium CLMM fee tiers listed on the page | 100 (0.01%), 2,500 (0.25%) | same as G1 | 2026-12-13 |
| G3 | Orca `fee_rate` unit | hundredths of a basis point; 0.01% (1 bp) = 100 | https://docs.orca.so/developers/architecture/whirlpool-fees | 2026-12-13 |
| G4 | Orca protocol share | basis points of the swap fee; 3% = 300 | same as G3 | 2026-12-13 |
| G5 | Meteora DLMM fee ceiling | `min(base + dynamic, 99%)` | https://docs.meteora.ag/core-products/dlmm-pro/fees | 2026-12-13 |
| G6 | Meteora fee floor and ceiling for a pool | 0.01% and 99%; numerator over 1,000,000,000; 1 bp = 100,000 | same as G5 | 2026-12-13 |
| G7 | Meteora dynamic fee defaults | surcharge capped at 20% of base at a 15% price move; 10 s filter; 120 s decay; 50% reduction | same as G5 | 2026-12-13 |
| G8 | Jupiter platform fee on `/order` | response field `feeBps` (example value 2); no fixed rate published on the page | https://dev.jup.ag/docs/swap-api | 2026-12-13 |

## H. Liquidation numbers

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| H1 | Kamino close factor | `LIQUIDATION_CLOSE_FACTOR = 20` (percent of debt) | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/utils/consts.rs | 2026-12-13 |
| H2 | Kamino max liquidatable debt value at once | 500,000 (`MAX_LIQUIDATABLE_VALUE_AT_ONCE`) | same as H1 | 2026-12-13 |
| H3 | Kamino bad-debt branch threshold | `user_no_bf_ltv >= 0.99` | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/liquidation_operations.rs | 2026-12-13 |
| H4 | Kamino liquidation bonus | **no single number in source**; per-reserve `min_liquidation_bonus_bps`, `max_liquidation_bonus_bps`, `bad_debt_liquidation_bonus_bps`, scaled by how unhealthy the account is | same as H3 | 2026-12-13 |
| H5 | Kamino bonus formula | `bonus = min( max( max(min_collateral, min_debt), user_ltv − max_allowed_ltv ), max(max_collateral, max_debt) )`, capped by the e-mode max | same as H3 | 2026-12-13 |
| H6 | Kamino docs rate limits / global bonus table | **docs.kamino.finance returned HTTP 403**, so no doc number is claimed | https://docs.kamino.finance/ | 2026-12-13 (403) |
| H7 | MarginFi/P0 classic premium | 2.5% | https://docs.marginfi.com/protocol-overview/liquidation | 2026-12-13 |
| H8 | MarginFi/P0 insurance fund share (classic) | 2.5% of the seized value | same as H7 | 2026-12-13 |
| H9 | MarginFi/P0 receivership maximum | up to 10%, configurable via `FeeState.liquidation_max_fee` | same as H7 | 2026-12-13 |
| H10 | MarginFi/P0 liquidator sizing guidance | 70–80% of the theoretically liquidatable amount | https://docs.0.xyz/llms.mdx/guides/liquidating-accounts | 2026-12-13 |
| H11 | MarginFi/P0 account count quoted | "500k+ accounts" | https://docs.marginfi.com/protocol-overview/liquidation | 2026-12-13 |
| H12 | Save (Solend) close size | 20% of loans repaid | https://docs.save.finance/getting-started/liquidations | 2026-12-13 |
| H13 | Save (Solend) liquidator bonus | 5% on the liquidated amount | same as H12 | 2026-12-13 |
| H14 | Save (Solend) max positions per account | 6 | https://docs.save.finance/protocol/limits | 2026-12-13 |
| H15 | Save (Solend) flash loan fee | **the parameter is named, no value printed**; the config is the source | https://docs.save.finance/protocol/parameters | 2026-12-13 |
| H16 | Save (Solend) flash loan status | "exists, but functionality is limited" | https://docs.save.finance/developers/flash-loans | 2026-12-13 |
| H17 | Kamino / MarginFi / Save minimum liquidation size in USD | **no number given** on any page read | — | — |

## I. Node and operator costs

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| I1 | Agave voting validator cost | "approximately 1.0 SOL per day", up to 1.1 SOL per day | https://docs.anza.xyz/operations/validator-or-rpc-node | 2026-12-13 |
| I2 | Firedancer minimum hardware | 24-core CPU @ >2.8 GHz, 256 GB RAM, 2 TB NVMe | https://docs.firedancer.io/guide/getting-started.html | 2026-12-13 |
| I3 | Firedancer recommended hardware | 32-core @ >3 GHz with AVX512, 512 GB RAM with ECC, 1 Gbit/s network | same as I2 | 2026-12-13 |
| I4 | Firedancer build memory | about 32 GiB free | same as I2 | 2026-12-13 |
| I5 | Firedancer prebuilt binaries | none; build from source (Linux kernel ≥ 4.18, GCC ≥ 10) | same as I2 | 2026-12-13 |

## J. Vendor claims, recorded as claims

| # | Claim | Value | Source URL | Fetched |
| --- | --- | --- | --- | --- |
| J1 | Jupiter average slippage | +0.63 bps (positive, i.e. better than quoted) | https://developers.jup.ag/blog/why-you-dont-get-what-you-were-quoted | 2026-12-13 |
| J2 | Jupiter Beam landing window | 50–400 ms (0–1 blocks) vs 400 ms–1.2 s (1–3 blocks) by standard RPC | same as J1 | 2026-12-13 |
| J3 | Jupiter MEV protection | "up to 34x lower value extraction" vs "leading trading terminals" | same as J1 | 2026-12-13 |
| J4 | JupiterZ volume and slippage | "roughly $100M in daily volume with zero slippage" | same as J1 | 2026-12-13 |

A vendor's claim about its own product is not a measurement made here. It is
recorded with the vendor's name so it can be tested later.
