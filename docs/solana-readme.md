# Solana for the scanner — the ten facts that matter

- Owner: `CELL SOL-DOCS`
- Written: 2026-12-13, from [`canon/solana/`](../canon/solana/00-index.md)
- Scope: what Solana is, where money is lost, and the real limits. No keys, no
  transactions, no deploy.

This page is the short version. Each fact names the file in `canon/solana/`
where the quote and URL sit.

---

### 1. A failed transaction still costs money

The fee is taken before execution: "If the transaction fails, the fee is still
charged." Base fee = 5,000 lamports per signature (50% burned), priority fee =
`ceil(cu_price × cu_limit / 1,000,000)` lamports (100% to the validator).
A scanner that retries must budget for attempts that land and revert, not just
for fills.
**Source:** https://solana.com/docs/core/fees/fee-structure — `01-core-protocol.md`, claims A1–A8.

### 2. A transaction is 1,232 bytes and 64 accounts

"Include the liquidation, the swap and the repay in one transaction" is a size
problem, not a design preference: 1,232 serialized bytes, 64 accounts enforced
(256 is the hard ceiling; the v1 format allows 4,096 bytes and 96 accounts once
SIMD-0596 is live). Lookup tables are how teams buy room.
**Source:** https://solana.com/docs/core/transactions/transaction-structure and
https://solana.com/docs/core/constants-reference — `01-core-protocol.md`, claims B1–B5.

### 3. Compute is capped, and you pay for the limit you ask for

1,400,000 CU per transaction, 200,000 CU default per non-builtin instruction. The
priority fee is charged on the **requested** limit, not the CU used, so an
oversized limit is a donation. Measure with `simulateTransaction` `unitsConsumed`,
then add 10%. Per-block limits: 50,000,000 CU, and 20,000,000 CU per writable
account per block — that is the contention ceiling on a hot pool or obligation.
**Source:** https://solana.com/docs/core/fees/compute-budget — `01-core-protocol.md`, claims A9–A14.

### 4. Wait for `finalized`, and know that the blockhash dies at 150 slots

`finalized` means 80% of stake in one round or 60% in two. `confirmed` is now the
same thing (Alpenglow) and is planned for removal. A transaction whose blockhash
is older than 150 slots (about 30 s at 200 ms slots) is dropped forever — so a
retry after expiry cannot double-spend, but a retry before expiry can land twice.
**Source:** https://solana.com/docs/core/transactions/confirmation — `01-core-protocol.md`, claims D1–D4, B6.

### 5. Rent is a refundable deposit, and it lands on the trade

Every account holds a minimum balance: `(128 + data bytes) × lamports per byte`,
with 5,080 lamports per byte on mainnet (October 2026). A 165-byte token account
is 1,488,440 lamports; a Token-2022 ATA is 170 bytes, 1,513,840 lamports. If a
liquidation needs a debt-token account that does not exist, that deposit is part
of the break-even.
**Source:** https://solana.com/docs/core/rent — `01-core-protocol.md`, claims C1–C7.

### 6. State is read by address, not queried by range

A PDA is derived from a program ID and seeds, off the Ed25519 curve, ≤16 seeds of
≤32 bytes. Derive the address, call `getAccountInfo`, and record `context.slot` —
that slot is the only proof of which state you read. `getProgramAccounts` has no
stated result cap and a 128-byte limit on `memcmp` data, so "all accounts of
program X" is never one call.
**Source:** https://solana.com/docs/core/pda and https://solana.com/docs/rpc/http/getprogramaccounts — `03-programs.md`, `02-clients-rpc.md`, claims B10–B11.

### 7. Atomic attempts are bundles of five, and the tip is a bid

A Jito bundle is "up to five transactions… all of them land, in order, or none
do." Minimum tip is 1,000 lamports; the live tip floor on 2026-12-13 was 10,000
lamports at the 50th percentile and 1,034,400 at the 95th. No Jito page read
states a landing rate, so any landing percentage must be measured, not quoted.
**Source:** https://docs.jito.wtf/bundles/ and https://bundles.jito.wtf/api/v1/bundles/tip_floor — `06-block-building-order-flow.md`, claims E1–E10.

### 8. Kamino closes 20% and caps the size, but the bonus is per reserve

`LIQUIDATION_CLOSE_FACTOR = 20` (percent of debt) and
`MAX_LIQUIDATABLE_VALUE_AT_ONCE = 500,000` market value. The bonus is not a
constant: it is `min(max(per-reserve floor, health gap), per-reserve ceiling)`,
so it grows with how unhealthy the account is. One stored "Kamino bonus" number
will be wrong.
**Source:** https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/liquidation_operations.rs — `05-lending-liquidations.md`, claims H1–H5.

### 9. The other two lenders pay differently, and both impose hard shapes

MarginFi (now Project 0): 2.5% premium in classic mode with another 2.5% to the
insurance fund, up to 10% in receivership, and classic "cannot raise an account's
health above zero". Save (formerly Solend): repay 20% of loans, collect 5%, and
one account can hold at most 6 positions. Neither gives a free flash loan: Save's
is documented as limited, and MarginFi says packing one into a transaction is
"considerably difficult".
**Source:** https://docs.marginfi.com/protocol-overview/liquidation and https://docs.save.finance/getting-started/liquidations — `05-lending-liquidations.md`, claims H7–H16.

### 10. The loss is in the fill, not the quote

`minAmountOut = amountOut × (1 − slippage)` is the only protection. A tight bound
reverts and pays fees ("rejection is cheap"); a loose one fills at the sandwich
price. Quotes age fast: Raydium caches its API reads for 5–60 s and can lag
on-chain state by 1–2 slots, and Jupiter's own example shows a route quoting 150
tokens and executing at 50. Re-read accounts at the slot you sign at.
**Source:** https://docs.raydium.io/algorithms/slippage-and-price-impact and https://developers.jup.ag/blog/why-you-dont-get-what-you-were-quoted — `04-liquidity-routing.md`, `07-failure-modes.md`.

---

## Where the archive is

| File | What it holds |
| --- | --- |
| `canon/solana/00-index.md` | every source, URL, fetch date, one line each, and the file hash |
| `canon/solana/01-core-protocol.md` | transactions, accounts, fees, compute, rent, commitment |
| `canon/solana/02-clients-rpc.md` | Agave, Firedancer, getSlot, getAccountInfo, getProgramAccounts, simulateTransaction |
| `canon/solana/03-programs.md` | Anchor, SPL Token, Token-2022, ATA, PDAs |
| `canon/solana/04-liquidity-routing.md` | Jupiter, Raydium, Orca, Meteora, slippage |
| `canon/solana/05-lending-liquidations.md` | Kamino, MarginFi/P0, Solend/Save, flash loans |
| `canon/solana/06-block-building-order-flow.md` | Jito bundles, tips, landing |
| `canon/solana/07-failure-modes.md` | failed transactions, slippage, sandwiches, liquidation failures |
| `canon/solana/claims.md` | every hard number with its URL and date |
| `canon/solana/not-fetched.md` | every page that failed or blocked, with the reason |

## What this archive does not contain

- No key, no transaction, no deploy, no schema change. Documents only.
- No number without a URL and a date. Where a source gives none, the file says
  "the source gives none".
- No Solana program ID list for the DEXes and lenders beyond the two token
  programs and the ATA program. Those IDs are provider facts, and each provider
  publishes them; mining them is a later session (`Q-017` stays the open row for
  "one program and one opportunity type").
