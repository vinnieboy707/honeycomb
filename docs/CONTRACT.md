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

## two live money tables

Both are live in the database and neither is created by a SQL file in this
tree. They are listed here because a number about money with no owner is the
first place a record stops being true.

`chain_trade_intents` — the trade as it was proposed, before it happened. One
row per trade hash, primary key `trade_hash`, with a foreign key
`proposal_id -> council_proposals.id`.

| column | meaning |
| --- | --- |
| `trade_hash` | the exact trade, the same hash the vote and the dispatch use |
| `chain`, `target`, `amount_usd`, `route` | the four inputs of that hash |
| `price_at_proposal` | the price the hash was taken at |
| `candle_ts` | the candle the price came from, when there was one |
| `state` | `open`, `dispatched`, `filled`, `dropped` |
| `proposal_id` | the vote that released it, null until there is one |
| `written_at` | when the row was written |

`fee_ledger` — what a move cost, in native units and in dollars, with the tax
year and whether it is deductible. 14 columns, `id` primary key, RLS on, 0
rows.

**The writer:** `fee_ledger_write(row jsonb)`, in
`supabase/sql/fee_ledger_door.sql`. Chenzo's decision is to keep the table and
add the door, because a trade that spends money must record what it spent or
the profit is a guess. The door keeps these rules:

| rule | refusal code |
| --- | --- |
| no `tx_hash` | `missing_tx_hash` |
| `tx_hash` is not 0x and 64 hex | `bad_tx_hash` |
| no `kind` | `missing_kind` |
| a kind the table's check does not allow | `bad_kind` |
| no `native_amount` | `missing_amount` |
| the amount is not a number | `bad_amount` |
| a negative amount | `negative_amount` |
| no `native_symbol` | `missing_symbol` |
| a project outside the four | `bad_project` |
| a caller that is not the service role | `not_service_role` |

One row per `(tx_hash, kind)`: the table already holds
`fee_ledger_tx_hash_kind_key`, and the insert is `on conflict do nothing`, so
a retry writes nothing the second time and a cost cannot be counted twice. The
execute grant is revoked from `public`, `anon` and `authenticated` and granted
to `service_role` only. The door has no token parameter: a token belongs to the
external relay, and the executor is not the relay. `honeycomb/fees.py` is the
caller on this side, and it repeats every check before the row goes on the
wire.

**Applied and proven, 2026-12-12.** The door is live in
`cgahfflzotplqsanetbb`. The body stored in the database is byte-for-byte the
body in the file (md5 `590e1aa8252bc0b864ab4b73e0d6a102`, 3348 characters), the
execute grant reads `{postgres, service_role}` and `anon` cannot execute it.

A real call through the REST door, as the service role, with a row that has
no `tx_hash`:

```
POST /rest/v1/rpc/fee_ledger_write  {"p_row": {"kind": "gas", "native_amount": "0.001", "native_symbol": "ETH"}}
200  {"ok": false, "code": "missing_tx_hash"}
```

It refused by name and wrote nothing. `public.fee_ledger` held 0 rows before
the call and 0 rows after it. No fake fee row was inserted to make a line
green.

**How it was applied, and how the next one is applied.** `psql` is not
installed here, so `scripts/supabase_migrate.py` has a third runner:
`--dsn http:` sends the SQL to the Supabase Management API and needs no
driver. It reads `SUPABASE_ACCESS_TOKEN` (a Supabase personal access token)
and `SUPABASE_PROJECT_REF`, or the ref from the host of `SUPABASE_URL`. The
runner writes the migration row itself, so nobody inserts one by hand.

Proved on 2026-12-12: the hand-written row was removed, then

```
python3 scripts/supabase_migrate.py apply --dsn http: --only fee_ledger_door.sql --by cell-supabase-http
applied now: 1
applied     fee_ledger_door.sql
```

The row now reads `applied_by = cell-supabase-http`, `applied_at
2026-12-12 15:44:23Z`, with the sha256 of the file, and the stored body still
hashes to `590e1aa8…`. `--only` exists because a blanket apply would also run
`grants_before.sql`, which is an undo snapshot and must never run by accident.

**The record is whole, and the undo file is fenced off.** The runner exposed
four files with no row. Three (`contract.sql`, `project_loop.sql`,
`queue.sql`) were live, so `record` mode wrote their rows without running any
SQL; `applied_by` reads `… (record only: not run by this command)` so nobody
mistakes the row time for the apply time. The fourth, `grants_before.sql`, is
in `NEVER_APPLY`: it puts `anon` back on twelve writers, so `check` names it
and skips it, and `apply` refuses it even when it is named with `--only`.
`check --dsn http:` now reads 9 files, 9 applied, 0 unapplied, 0 drifted.

The executor's own gas and balance refusal is still outside this tree, so the
readiness line for it stays BLOCKED-OUTSIDE-TREE.

**The cost record agrees with itself.** `scripts/fee_consistency.py` is
read-only: every intent in a `sent` or `filled` state must have at least one
fee row with the same `trade_hash`, and every fee row must carry `0x` and 64
hex characters in `tx_hash`. `scripts/readiness.py` runs it against the live
tables and prints the counts and the findings.

Without Supabase credentials it cannot read a table at all. It then prints
`FAILED fee_consistency: cannot read the tables: db_unavailable: ...` and exits
2, and that is not a pass: on a machine with no credentials the fee record is
unproven, and no report may call it green.

`scripts/readiness.py` also compares the columns of `chain_trade_intents` with
the fields `hunt.trade_hash` puts into a trade. Rename a column or a hash field
and the readiness gate goes red.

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

**The cost is a gate, not a default.** `scripts/dispatch_trade.py` refuses a
trade with `no_fee_estimate` when the trade record carries no fee in dollars,
and also when the fee is zero or not a number. An unknown cost is never read
as zero. The fee is not part of the trade hash: the hash says which trade was
voted on, the fee says what it costs today.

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

## the event loop, which is part of the spine

The loop is not a fourth stream beside the spine: it **is** how each project
hears the other three. One table of events, one table of instructions, one
view that joins them, and one feedback step that reads the view and writes
instructions. The schema is `supabase/sql/project_loop.sql`.

### `project_events` — what a project saw

| column | type | meaning |
| --- | --- | --- |
| `id` | `bigserial` | the row |
| `project` | `text` | one of `chronos`, `block_recovery`, `honeycomb`, `relay` |
| `kind` | `text` | `heartbeat`, `status`, `fill`, `error` … free text, lower case |
| `severity` | `text` | `debug`, `info`, `warn`, `error`, `fatal` |
| `subject` | `text` | one line a human reads |
| `detail` | `jsonb` | the numbers behind the line, default `{}` |
| `ts` | `timestamptz` | when it happened, default `now()` |

**Reads:** `project_loop_health`, and the feedback step.
**Writes:** `loop_event_write(project, kind, severity, subject, detail, token)`,
which calls `council_gate(upper(project), token)` before the first insert.
`anon` and `authenticated` are revoked; `service_role` may select and insert
only.
**Rule that stops two writers:** a project writes its own rows only. The door
takes the project name from the caller, and the token must belong to a cell
with that same name, so `chronos` cannot write a `relay` beat.

### `project_instructions` — what a project must do next

| column | type | meaning |
| --- | --- | --- |
| `id` | `bigserial` | the row |
| `project` | `text` | the project told to act |
| `action` | `text` | the condition: `errors_present`, `instruction_stuck`, `heartbeat_missing` |
| `reason` | `text` | why, in one line, with the numbers |
| `payload` | `jsonb` | the numbers the decision used, default `{}` |
| `state` | `text` | `open`, `taken`, `done`, `failed`, `cancelled` |
| `created_by` | `text` | who wrote it, `honeycomb` today |
| `created_at` | `timestamptz` | default `now()` |
| `taken_at` | `timestamptz` | when a project picked it up |
| `closed_at` | `timestamptz` | when it ended, set once |
| `result` | `jsonb` | what happened, set once |

**Reads:** every project, filtered by its own name.
**Writes:** `loop_instruction_write(...)` and `loop_feedback()`, both through
`council_gate`; `loop_instruction_close(id, state, result, token)` is the only
way to end a row.
**Rule that stops two writers:** `action` is the key. A writer refuses a
second instruction while one with the same `project` and `action` is `open` or
`taken` (`already_open`). A closed row is final: `loop_instruction_close`
answers `already_closed` and the update touches only a live row, so nothing is
reopened and no history table is needed.

### `project_loop_health` — a view, one row per project

| column | meaning |
| --- | --- |
| `project` | the project name |
| `last_event` | the newest `ts` in `project_events` for it |
| `errors_1h` | how many rows with severity `error` or `fatal` in the last hour |
| `open_instructions` | how many rows in `project_instructions` that are `open` or `taken` |

**Reads:** the feedback step and any human.
**Writes:** nobody. A view has no writer, so it can never disagree with the
two tables under it.
**Rule that stops two writers:** there is nothing to write. The numbers are
counted from the tables every time it is read, so a second writer is
impossible by construction.

### `project_loop_policy` — the interval each project is allowed

| column | type | meaning |
| --- | --- | --- |
| `project` | `text` | primary key, one of the four |
| `role` | `text` | the cell role the project borrows: `executor`, `hunter`, `research`, `maintenance`, `rotator` |
| `expected_seconds` | `integer` | how long it may stay quiet |
| `instruction_limit_hours` | `integer` | how long an open instruction may sit before it is called stuck |
| `updated_at` | `timestamptz` | default `now()` |

Seeded: `chronos` 300s / 2h, `block_recovery` 300s / 2h, `honeycomb` 600s / 4h,
`relay` 900s / 4h. **Writes:** a human, by migration only. **Reads:**
`loop_feedback`, and every door, for the role.
**Rule that stops two writers:** one row per project, primary key, and no door
that writes it, so only a migration changes a number.

**The role mapping is a mapping, not a new role.** The token check allows five
roles: `executor`, `hunter`, `research`, `maintenance`, `rotator`. A project
name is not one of them, and the check is not widened. Each project borrows a
role:

| project | role | cell the token must belong to |
| --- | --- | --- |
| `chronos` | `executor` | `CELL CHRONOS` |
| `block_recovery` | `maintenance` | `CELL BLOCK_RECOVERY` |
| `honeycomb` | `research` | `CELL HONEYCOMB` |
| `relay` | `rotator` | `CELL RELAY` |

A door takes the **project** from the caller and derives the cell itself, so a
`chronos` token cannot write a `relay` row: it is checked against
`CELL RELAY`, where it is unknown. The door also refuses `bad_role` when the
cell's role is not the one the policy maps to that project.

### the feedback step

`loop_feedback()` reads `project_loop_health`, and for each project decides
**one** thing, first match wins:

1. `errors_1h > 0` → `errors_present`, reason names the count.
2. the oldest open instruction is older than `instruction_limit_hours` →
   `instruction_stuck`, reason names the row id.
3. no event at all, or the last event older than `expected_seconds` →
   `heartbeat_missing`, reason names the age and the interval.

It writes one instruction per project at most, and skips a project whose
`project, action` pair is already open. It is not `anon`-executable: the head
runs it as the definer. `honeycomb/loop.py` holds the same decision in Python
so the rules can be tested without a database.

### the hub, and the caller in this repo

The live loop is the hub: the Chronos Supabase project, migration
`server/migrations/2026-12-14-project-loop.sql` in chronos-console. It widens
the tables above (every event says its `mode`, `live`, `shadow` or `mock`, and
may carry an `idempotency_key`; instructions are `open`, `done`, `refused` or
`expired`), and its view `loop_health` gives each project one `state`.

The caller here is `honeycomb/hub_loop.py`, one pass every five minutes from
`systemd/honeycomb-loop@.timer` (`python3 -m honeycomb.loop run`):

1. read `loop_health`, the open instructions and the last hour of events;
2. for each other project in state `errors`, `stuck` or `quiet`, the VP decides
   and writes at most one instruction per action through
   `loop_instruction_write`, with the action names of `honeycomb/loop.py`;
3. a money instruction (trade, go-live, funding) is never written: it is raised
   to the owner as a `proposal` event, severity `warn`, with no default;
4. its own open `escalate` instructions are answered with a `finding` (or a
   `proposal` when they ask for money) and closed with `loop_instruction_close`;
5. its own heartbeat. Every event carries an idempotency key.

It reads `HUB_SUPABASE_URL` and `HUB_SUPABASE_KEY` from
`/opt/honeycomb/.env.hub` on the owner's machine, and is off (one line, exit 0)
without them.

## who is trusted, and why

The rule is **where the code runs, not which project it claims to be**. A token
that exists only as a hash inside the database it protects cannot be handed to
a process outside that database: the lock would have no key. So trust follows
the machine.

- **chronos** runs on Chenzo's own machine and already holds the service key,
  so a `service_role` caller writes its events and instructions directly, with
  no cell token, and the row still names `chronos`.
- **block_recovery** is the same: it runs beside the keeper with the service
  key, so it needs no cell token either.
- **honeycomb** is the head and runs in this workspace with the service key, so
  it needs no cell token to write the stream or to close an instruction.
- **relay** is the only external caller. It runs on Cloudflare, which must
  never hold a database master key, so it keeps its own `CELL RELAY` token and
  a `anon`-style identity. That is where a token earns its keep.

The three local cells that were created for chronos, block_recovery and
honeycomb were removed for this reason. `CELL RELAY` stays.

A `service_role` write still cannot pretend: the door derives the cell from the
project, so a relay token used for a local project is still refused
(`bad_token`), and a local project written by a non-trusted caller still has to
show a cell token.

## push alerts, which are live

Chenzo's phone is told when a trade leaves the head and when money is spent.
The push path is live in the database and is not rebuilt here.

| object | what it is |
| --- | --- |
| `public.notify_push(title, body, priority)` | posts one message to ntfy, topic `chenzo-keeper-7f3a91bd`, and returns the request id |
| `notify_trade_intent_ins` on `chain_trade_intents` | fires after every insert, so a new intent is a push |
| `notify_trade_intent_upd` on `chain_trade_intents` | fires after a change of `state`, when the old and new state differ |
| `notify_fee_ins` on `fee_ledger` | fires after every fee row, so a spent cost is a push |

The topic is Chenzo's and no code here changes it. A push is a copy of a row,
never the record: if the push fails, the row stays and the miss is visible in
the table.

The readiness gate reads the live catalog for these four objects. PostgREST
publishes functions and not triggers, so the function is read live from the
project's OpenAPI document (`/rpc/notify_push`) and the three triggers are read
from `config/live_catalog.json`, a capture the read-only SQL connector wrote.
The line passes only when all four are present, the topic is the one named
above, and the capture is younger than 48 hours.

## What this contract does not do

- It does not call the contract, sign a transaction or send a request.
- It does not change chronos or block recovery. Each project wires its own
  writer call; this file and `contract.sql` only fix the shape.
- It does not make a `verified = false` row true. Only a human does that.
