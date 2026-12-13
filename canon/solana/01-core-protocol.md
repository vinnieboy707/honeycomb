# SOL-CORE-01 — Core protocol: transactions, accounts, fees, compute, rent, commitment

- doc_id: `SOL-CORE-01`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

How the solana.com pages were read: `solana.com` answered **HTTP 429 (Vercel
Security Checkpoint)** to every plain HTTP request from this workspace. The text
below is the official page text taken from the official docs source repository
`solana-foundation/solana-com` at commit `5de0b5f1dc2eeae4ee4c4057d6dfa8e54b0a5b3e`
(dated 2026-12-11), file paths under `apps/docs/content/docs/en/`. The canonical
page URL and the source path are both given for each source. No sentence here is
written from memory.

## Sources in this file

| id | Source | Page URL | Read from | Fetched |
| --- | --- | --- | --- | --- |
| C1 | Solana docs — Transactions | https://solana.com/docs/core/transactions | `core/transactions/index.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C2 | Solana docs — Transaction structure | https://solana.com/docs/core/transactions/transaction-structure | `core/transactions/transaction-structure.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C3 | Solana docs — Fees | https://solana.com/docs/core/fees | `core/fees/index.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C4 | Solana docs — Fee structure | https://solana.com/docs/core/fees/fee-structure | `core/fees/fee-structure.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C5 | Solana docs — Compute budget | https://solana.com/docs/core/fees/compute-budget | `core/fees/compute-budget.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C6 | Solana docs — Accounts | https://solana.com/docs/core/accounts | `core/accounts/index.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C7 | Solana docs — Rent | https://solana.com/docs/core/rent | `core/rent.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C8 | Solana docs — Commitment levels | https://solana.com/docs/core/transactions/confirmation | `core/transactions/confirmation.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C9 | Solana docs — Constants reference | https://solana.com/docs/core/constants-reference | `core/constants-reference.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| C10 | Agave docs — Commitments | https://docs.anza.xyz/consensus/commitments | live page | 2026-12-13 |
| C11 | Agave docs — Rent | https://docs.anza.xyz/implemented-proposals/rent | live page | 2026-12-13 |
| C12 | Agave docs — Fee transaction priority | https://docs.anza.xyz/proposals/fee_transaction_priority | live page | 2026-12-13 |
| C13 | Agave docs — Comprehensive compute fees | https://docs.anza.xyz/proposals/comprehensive-compute-fees | live page | 2026-12-13 |

---

## 1. The account model

**C6.** "The network stores all state in one key-value store: each key is a
32-byte address, and each value is an account." Every account has the same five
fields: lamports, data, owner, executable, rent_epoch. Only the owner program may
change the data or debit lamports; "any program can credit lamports to any
writable account".

Limits C6 gives:

| Limit | Value |
| --- | --- |
| Max account data size | 10 MiB (10,485,760 bytes) |
| Max data growth per instruction | 10 KiB (10,240 bytes) |
| Max data growth per transaction | 20 MiB (20,971,520 bytes) |
| Account base storage overhead | 64 bytes |
| Address size | 32 bytes |

For a scanner this is the whole model in one line: there is no contract storage
slot and no per-user mapping. A lending obligation, a pool and a token account
are each one account at one address, and the program that owns it is the only
writer. Reading state means reading accounts, not calling getters.

## 2. The transaction model and its size limit

**C2.** "A transaction has signatures + a message. The message contains a
header, account addresses, recent blockhash, and compiled instructions. Max
serialized size: 1,232 bytes (4,096 bytes for the v1 format)."

The 1,232 bytes: "This limit equals 1,280 bytes (the IPv6 minimum MTU) minus 48
bytes for network headers (40 bytes IPv6 + 8 bytes fragment header). The 1,232
bytes include both the `signatures` array and the `message` struct."

**C9** restates it as `PACKET_DATA_SIZE` = 1,232 bytes, and adds
`MAX_ACCOUNTS_PER_TRANSACTION` = 256 (the `u8` ceiling) with the enforced runtime
limit at **64** for legacy and v0 transactions. v1 transactions can name up to
**96** accounts once SIMD-0596 activates. `MAX_PROCESSING_AGE` = **150 slots** is
the blockhash expiry window.

The scanner consequence: a liquidation that also swaps and repays must fit in one
1,232-byte message and 64 accounts. Address Lookup Tables are how teams buy room,
and this is why "liquidate + swap" often needs two transactions.

## 3. Fees

**C3 / C4.** Total fee = base fee + prioritization fee. The base fee is
`signature_count * lamports_per_signature` with `lamports_per_signature`
"currently 5,000". Half is burned: `burn_amount = transaction_fee * 50 / 100`.
The prioritization fee is `ceil(compute_unit_price * compute_unit_limit /
1,000,000)` micro-lamports converted to lamports, and 100% goes to the validator
(SIMD-0096).

**C4, quoted:** "The total fee is deducted from the fee payer before execution
begins. If the transaction fails, the fee is still charged."

That sentence is the single most expensive fact for a Solana scanner. A failed
transaction is not free. The base fee is always paid, the priority fee is always
paid, and the compute units are consumed.

**C4** also gives the scheduling rule the leader uses:

```
Priority = reward * 1,000,000 / (cost + 1)
```

where reward = prioritization fee + the non-burned half of the base fee, and cost
is the scheduler's estimated CU cost (signature + write locks + instruction data
+ program execution + loaded account data size).

**C4** names four priority-fee estimate providers for "real-time CU price
estimates": Carbium, Helius, QuickNode, Triton. The page itself gives **no
typical priority fee number**. It gives the default: "The default CU price is 0,
meaning the default prioritization fee is also 0."

## 4. Compute units

**C5.** Each instruction gets a default of **200,000 CU**, and each transaction
is capped at **1,400,000 CU**. Builtin instructions get **3,000 CU** each
(SIMD-0170). The priority fee is based on the requested limit, not the units
used: "Setting a higher limit than needed means paying for unused compute units."

The four Compute Budget instructions: `RequestHeapFrame` (1), `SetComputeUnitLimit`
(2), `SetComputeUnitPrice` (3), `SetLoadedAccountsDataSizeLimit` (4). Only one of
each variant per transaction; a duplicate fails the whole transaction with
`DuplicateInstruction`.

Block limits given by C5 for 200 ms slots with SIMD-0286 active:

| Limit | Value |
| --- | --- |
| Compute units per block | 50,000,000 |
| Compute units per writable account per block | 20,000,000 |
| Accounts data size growth per block | 50 MB |

The per-writable-account limit is the one that matters for hot pools and hot
obligations: 20,000,000 CU per account per block is a hard ceiling on how much
contention one account can carry.

**C12 (Agave, fee priority).** Defines the priority of a transaction as
"fee-per-compute-unit", `(additional_fee + base_fee) / requested_compute_units`,
and requires the scheduler to prefer the higher rate and to block lower-paying
transactions that would take the accounts a higher-paying one needs.

## 5. Rent

**C7.** Rent is now a deposit, not a stream: "Ongoing rent collection is disabled,
and the `rent_epoch` field that tracked it is deprecated." The minimum balance is

```
(128 + data size in bytes) × lamports per byte
```

"As of October 2026, mainnet and devnet use 5,080 lamports per byte" (SIMD-0437
lowers it in stages). The page's own table: a system account (0 bytes) is
650,240 lamports; a Token account (165 bytes) is 1,488,440 lamports; a 1,500-byte
account is 8,270,240 lamports. Token-2022 ATAs are 170 bytes (1,513,840 lamports)
because they carry `ImmutableOwner`.

C7 says plainly: "Don't hard-code these numbers. Ask the network with
`getMinimumBalanceForRentExemption`."

**C11 (Agave) is the older description** and still says non-exempt accounts are
charged rent per epoch and are purged when the balance cannot cover it, with the
two-year exemption rule. The two pages disagree on present-day behaviour; C7 is
the current statement and C11 is the design rationale. A scanner must treat
C7 as the rule and the RPC as the number.

## 6. Commitment and expiry

**C8.** The three levels, with the page's own table:

| Level | What has happened | Typical time | Can it be reversed? |
| --- | --- | --- | --- |
| `processed` | node has seen it in its most recent block | a few hundred ms | yes, the block can be skipped |
| `confirmed` | same as `finalized` | under a second | no |
| `finalized` | validators holding ≥80% of stake (one round) or 60% (two rounds) certified the block | under a second | no |

The page adds: "A block is finalized roughly 150 milliseconds after it is
produced, so `confirmed` and `finalized` arrive together. `confirmed` remains
available so existing code keeps working and is planned for removal in a later
release; point new code at `finalized`." Default when a method omits commitment
is "usually `finalized`".

Expiry: "If the transaction has not landed in a block before that blockhash is
more than 150 blocks old, about 30 seconds at 200ms slots, the network drops it
and it can never be processed."

**C10 (Agave)** gives the older Tower BFT table (66%+ stake voted for
`confirmed`, 31+ confirmed blocks on top for `finalized`) and then states the
Alpenglow rule: "Under Alpenglow, the Confirmed and Finalized commitment
statuses are equivalent: both mean that a transaction has been permanently
committed to the ledger and cannot be rolled back." The Agave table's thresholds
are 60% stake voted finalize, or 80% stake voted notarize.

## 7. What this file does not say

- It gives no typical or floor priority fee in lamports. The only floor the
  sources state is the default CU price of 0.
- It gives no landing-rate number. Landing rates are in `06-block-building-order-flow.md`.
- It gives no per-program compute cost. That is measured by simulation, and the
  docs say so: "Simulate the transaction to measure CU consumption" then "add a
  10% safety margin".
