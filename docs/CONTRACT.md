# The contract between the three projects

Honeycomb is the head, so this file lives here. It fixes what each project
reads and what each project writes, so no project has to guess what another
one means.

One rule stands above the rest: **a fact lives in one table, and one project
writes it.** Every row names the project that wrote it, in `source_project`.

The names of the writer, in the database:

| project | id | `source_project` |
| --- | --- | --- |
| chronos, the live keeper | 7309A9A4 | `chronos` |
| block recovery, the money path | 06BCE36E | `block_recovery` |
| honeycomb, the head | 3aef35b8 | `honeycomb` |

The schema that makes this file true is `supabase/sql/contract.sql`.

---

## chronos (7309A9A4)

The live keeper. It watches Base pools, finds candidates and holds real
position state. It observes and it executes.

**Reads**

| source | what | how often |
| --- | --- | --- |
| Base pools by JSON-RPC (read only) | reserves, price, liquidity | once per pass, at the pace in `honeycomb/pace.py` |
| `trade_dispatch` | a released trade: `proposal_id`, `trade_hash`, `gate_code` | after every new row |
| `chain_positions` | the position it holds, one row per token per chain | at start and after a fill |

**Writes**

Table `chain_observations`, door `chain_observation_write`:

| column | meaning |
| --- | --- |
| `chain` | the chain name, `base` today |
| `pool` | pool address |
| `token` | token address |
| `price_usd` | price it read, nullable when the pool did not answer |
| `liquidity_usd` | liquidity it read |
| `block_number` | the block the numbers came from |
| `observed_at` | when it read them |
| `source_project` | always `chronos` |

Table `chain_candidates`, door `chain_candidate_write`:

| column | meaning |
| --- | --- |
| `chain`, `pool`, `token` | what it found |
| `score` | its own score, a claim not an order |
| `reason` | one line, why it is on the list |
| `state` | `seen`, `scored`, `proposed` or `dropped` |
| `first_seen_at` | first pass that saw it |
| `source_project` | always `chronos` |

Table `chain_positions`, door `chain_position_write` — only when it really
holds the token. `verified` stays false until a human confirms the numbers.

**The rule that stops a double write:** chronos never writes `chain_fills` or
`chain_gas`. A fill is proved by the block, and block recovery is the only
project that reads blocks. Chronos may report what it tried; it may not report
what happened.

---

## block recovery (06BCE36E)

The money path. The `FlashLiquidator` at
`0xb157626af1afc4438222895540fad665d97c807d` on Base, its fills, its reverts
and its gas. Read only here: this chat never calls it.

**Reads**

| source | what | how often |
| --- | --- | --- |
| Base JSON-RPC (read only) | receipts, logs, gas used for the liquidator address | every block that touches it |
| `chain_candidates` | the token a fill belongs to | per fill |

**Writes**

Table `chain_fills`, door `chain_fill_write`, append only:

| column | meaning |
| --- | --- |
| `chain`, `tx_hash` | where it happened |
| `token`, `side` | what moved, `buy`, `sell` or `liquidate` |
| `amount` | token amount |
| `price_usd` | price at the fill |
| `gas_usd` | gas paid, in dollars at the time |
| `block_number`, `filled_at` | when it happened |
| `source_project` | always `block_recovery` |

Table `chain_gas`, door `chain_gas_write`, append only:

| column | meaning |
| --- | --- |
| `chain`, `tx_hash` | the transaction |
| `gas_used` | units |
| `gas_price_gwei` | price paid per unit |
| `gas_usd` | total in dollars |
| `at_block` | block height |
| `source_project` | always `block_recovery` |

**The rule that stops a double write:** a revert writes nothing here. Only a
confirmed fill writes `chain_fills`, and only this project writes it. Chronos
reads these rows; it never writes them.

---

## honeycomb (3aef35b8)

The head. It reads, scores, proposes, votes and dispatches. It must never be
the only place a fact exists, and it must never write to a contract by itself.

**Reads**

| source | what | how often |
| --- | --- | --- |
| `chain_observations` | price and liquidity | per pass |
| `chain_candidates` | what chronos found | per pass |
| `chain_positions` | position state, without asking chronos | per pass |
| `chain_fills`, `chain_gas` | what the money path did | per pass |
| `council_proposals`, `council_votes` | the vote record | per decision |

**Writes**

| table | door | who owns the write |
| --- | --- | --- |
| `council_proposals` | `council_open` | honeycomb, the `source_project` default is `honeycomb` |
| `council_votes` | `council_vote_cast` | honeycomb |
| `trade_dispatch` | `trade_dispatch_write` | honeycomb: `proposal_id`, `trade_hash`, `gate_code`, `dispatched_at` |
| `chain_alerts` | `chain_alert_write` | honeycomb: `level`, `subject`, `body`, `sent_at`, `raised_at` |
| `chain_positions` | `chain_position_write` | honeycomb, only as a placeholder with `verified = false` |

**The rule that stops a double write:** honeycomb writes no fill, no gas and
no observation. It reads them and it may refuse on them, but a number it did
not measure never enters the database as if it had.

---

## the spine

The tables all three projects touch, and the one source of truth for each
fact. "Source of truth" means: if two places disagree, this one is right and
the other is a copy.

| fact | table | source of truth | who writes |
| --- | --- | --- | --- |
| price | `chain_observations` | the pool read at `block_number`, not a cache | chronos |
| candidate | `chain_candidates` | chronos, the only project that watches pools | chronos |
| position | `chain_positions` | the row with `verified = true`; a false row is a placeholder | chronos when it holds the token, honeycomb only as a placeholder |
| proposal | `council_proposals` | the hash chain, walked by `council_verify` | honeycomb |
| vote | `council_votes` | the hash chain, one row per cell, append only | honeycomb |
| fill | `chain_fills` | the confirmed block, append only | block recovery |
| gas | `chain_gas` | the receipt, append only | block recovery |
| alert | `chain_alerts` | the row, and the relay copy sent from it | honeycomb |

**The head does not hold a fact alone.** Every number honeycomb uses comes
from a row another project wrote, or from a row it wrote as a placeholder with
`verified = false`. A placeholder is never summed, never scored and never
dispatched.

**The outbound mouth.** Anything a human must see goes through
`https://honeycomb-relay.chronos707.workers.dev`. A `chain_alerts` row is the
record; the relay call is the copy. If the relay fails, the row stays and the
`sent_at` stays null, so the miss is visible.

## What this contract does not do

- It does not call the contract, sign a transaction or send a request.
- It does not change chronos or block recovery. Each project wires its own
  writer call; this file and `contract.sql` only fix the shape.
- It does not make a `verified = false` row true. Only a human does that.
