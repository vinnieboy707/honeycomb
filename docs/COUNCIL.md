# THE COUNCIL — cell architecture for the Honeycomb cluster

- Status: **draft 1.0.0**. Structure only. No code changes.
- Date: 2026-12-12
- Owner: **Chenzo** (Vinny Hernandez, `vinnieboy707`)
- Machine-readable twin: [`config/council.json`](../config/council.json)

This file settles how the cells are organised. It does not build them.

---

## 0. Plain words first

| Word | What it means here |
| --- | --- |
| Cell | One unit of work with a name. Today 21 cells sit in the SQLite vault. |
| Hunter | Looks for opportunities. Reads real chain data. Writes candidates. Never signs. |
| Simulator | Replays a candidate against real past chain state. No made-up fills. |
| Executor | The only cell allowed to ask for a signature. |
| Rule | One line from an ingested document, with an id and a version. |
| Vote | A recorded yes, no or veto from one cell on one proposal. |
| Veto | One block from a governance cell or from Chenzo. Stops the change dead. |
| Log row | One line in one table that says what ran, where, and how it ended. |
| Vault | The SQLite file `vault_store.db` in this repo. |
| Supabase Vault | Supabase's own secret store. Not the same thing as our SQLite vault. |

## 1. The house rules

These come from Chenzo and they bind every cell below.

1. No mock data. No invented numbers.
2. No live money movement.
3. No code that signs or sends a transaction.
4. Do not touch the live Base contract `0xb157626af1afc4438222895540fad665d97c807d`.
5. Do not touch the running keeper in `vinnieboy707/aave-keeper-base`.
6. Standard library only for anything we sketch.
7. A change needs 75% of the bots. No exceptions.

## 2. What is true today (checked, not remembered)

Read from the real repo on 2026-12-12.

- `honeycomb/cells.py` seeds **21** cells. **12** are `operational`, **9** are `declared`.
- `honeycomb/mcp.py` registers **13** tools: `honeycomb_status`, `scan_directory`, `audit_code`,
  `perform_system_update`, `list_honeycomb_cells`, `register_honeycomb_cell`,
  `remove_honeycomb_cell`, `vault_store`, `vault_recall`, `plan_steps_ahead`,
  `geodesic_calculator`, `execute_prompt`, `chat_history`.
- `honeycomb/router.py` supports **15** intents on `POST /chat`. Anything else gets
  `422 NOT IMPLEMENTED` and runs nothing.
- `honeycomb/vault.py` has four tables: `chat_history`, `memory`, `plans`, `cells`.
- `relay-worker/` holds rules R1 to R10, a frozen contract, and three checks:
  `fake-kv.test.mjs`, `regression.test.mjs`, `components.test.mjs`.
- The Supabase project `cgahfflzotplqsanetbb` runs `relay-agent`. It writes five tables and
  nothing else: `agent_events`, `ai_findings`, `reports`, `heartbeats`, `watchdog_state`.
- Base already has a live contract and a keeper. Arbitrum and Solana have **nothing** in this
  repo. No hunter, no simulator, no executor, no rules.

There is no log table. There is no vote table. There is no rule table. That is the gap.

## 3. The tiers

Four tiers. A cell sits in exactly one.

| Tier | Name | Job | Signs? | Reads keys? |
| --- | --- | --- | --- | --- |
| A | Research | Documents in, rules out. | no | no |
| B | Chain | Hunt, simulate, execute, enforce docs, log. One set per chain. | only EXEC asks | only EXEC asks |
| C | Shared | Logs, vault, keys registry, gateway, registry, maths, deploy. | no | no |
| D | Governance | Votes, maintenance, audit, compliance, chaos. | no | no |

Outside the tiers: **parked**. A parked cell keeps its row and its history. It does no work and
it does not vote.

### 3.1 Naming scheme

```
CELL <SCOPE>[-<ROLE>]
```

- `SCOPE` is one word, upper case: `RESEARCH`, `BASE`, `ARB`, `SOL`, `LOGS`, `KEYS`,
  `COUNCIL`, `MAINT`, `VAULT`, `GATEWAY`, …
- `ROLE` is one of `HUNT`, `SIM`, `EXEC`, `DOCS`, `LOG`. Only chain cells take a role.
- Letters, digits and one hyphen. Regex: `^CELL [A-Z]{2,10}(-[A-Z]{2,6})?$`.

This fits `CellRegistry.register()` in `honeycomb/cells.py`. It already upper-cases the name and
adds the `CELL ` prefix. Old names keep working as aliases, so `CELL ALPHA` still resolves.

### 3.2 New registry fields

The `cells` table needs four more columns. The spec asks for them; adding them is a later job.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier` | text | `research`, `chain`, `shared`, `governance`, `parked` |
| `chain` | text | `base`, `arb`, `sol`, or empty |
| `votable` | integer | 1 = this cell may vote |
| `can_sign` | integer | 1 = this cell may request a signature. Only EXEC cells get 1. |

### 3.3 Who calls the vote gate

The gate is built: `honeycomb/council.py` holds the rules, and
`supabase/sql/council_vote.sql` holds the same rules for every writer.

| Cell | Tier | What it does with the gate |
| --- | --- | --- |
| `CELL VP` | D, governance | Calls `may_execute(cell, trade_hash)`. A yes is the only path to a mainnet execution. Every call is recorded, yes or no. |
| `CELL COUNCIL` | D, governance | Opens a proposal, casts a vote, closes it. One vote per cell per proposal. |
| `CELL COMPLIANCE` | D, governance | Holds the governance veto. A veto blocks a passed proposal. |
| `CELL WATCH` | C, shared | Holds `verify()` for the hash chain; no schedule runs it yet, so the walk is run by hand and names the first break. |

`CELL VP` is now `operational`. It has code (`honeycomb/vp.py`), tests
(`tests/test_vp.py`) and a checkpoint that runs, so it votes. `CELL COUNCIL`,
`CELL COMPLIANCE` and `CELL WATCH` stay `declared` for the gate work until
their own checkpoints exist.

### 3.4 `CELL VP` — what it may decide, and what it may never decide

VP has four jobs and no more: `decide`, `executive`, `report`, `escalate`.

| Job | What it does |
| --- | --- |
| `decide(action)` | Takes the class of the action, the target, the exact hash and the reason. For a mainnet action it asks `council.may_execute` and refuses without a passed vote. |
| `executive(action)` | Decides a config, ci, docs, local or testnet action alone, and records the reason. |
| `report(period)` | One message from the log and the council. Every line carries a number it counted. An empty window gives an empty report, not a green one. |
| `escalate(item)` | One message with A, B, C, D and **no default**. It records that it asked. |

Every decision, allowed or refused, writes exactly one `cell_log` row with
the reasons it used. VP has no other power.

**VP may never decide alone:**

- a mainnet action (`needs_vote`)
- a contract change (`needs_letter`)
- a cap raise or a floor cut (`needs_letter`)
- a secret value write (`needs_letter`)

**The one rule that holds it together:** VP holds no key, no signer and no
contract handle. It asks the executor. The executor signs. The cell that
decides is never the cell that signs.

A `trade` proposal may only be opened by an executor cell: `CELL BASE-EXEC`,
`CELL ARB-EXEC`, `CELL SOL-EXEC`. `may_execute` says no to any other cell.
The proposal carries the exact trade hash. A different hash is a different
trade, and the gate says no.

## 4. The 21 cells, mapped

Every existing cell has a home. `maps_from` is the old name. Status meanings:

- `operational` — real code in this repo today.
- `declared` — named and planned, no code.
- `external` — real, but the code lives in another repo (the Base keeper).
- `split` — the old cell divides into several new cells.
- `parked` — kept, but outside the chain work.

| Old | Old title (short) | New cell | Tier | Status | Why |
| --- | --- | --- | --- | --- | --- |
| ALPHA | ArbiBot HFT & flash loans | `CELL ARB-EXEC`, `CELL BASE-EXEC`, `CELL SOL-EXEC` | B | split | One fleet becomes one executor per chain. |
| BETA | Master MCP server | `CELL GATEWAY` | C | operational | The `/mcp`, `/sse`, `/chat`, `/ui` surface. |
| GAMMA | Apparel & NFC | — | parked | parked | Not a chain, not a bot. Kept as a record. |
| DELTA | Hydra assistant | — | parked | parked | Needs a model key we do not hold. |
| EPSILON | Schematic engine | — | parked | parked | Needs a vision model. |
| ZETA | Geodesic maths | `CELL MATH` | C | operational | `geodesic_calculator` is real. |
| THETA | Pickle Rick persona | `CELL SIGIL` | C | operational | The `[pickle-rick-c137]` stamp on real output. |
| IOTA | AI framework bridge | — | parked | parked | MCP itself is the bridge. |
| KAPPA | Revenue automator | — | parked | parked | No billing, no money. |
| LAMBDA | Validation & certification | `CELL COUNCIL` | D | declared | Certification is now a vote record. |
| MU | Code audit & edit | `CELL AUDIT` | D | operational | `audit_code` already walks the AST. |
| NU | Capital & underwriting | — | parked | parked | Licensed data we do not have. |
| XI | Pickle Rick terminal | `CELL TERMINAL` | C | operational | `pickle_rick_terminal.py`. |
| XII | Cross-shell & error taxonomy | `CELL MAINT` | D | operational | The troubleshooting scripts are the seed. |
| XIII | SQLite vault | `CELL VAULT` | C | operational | `vault.py`, WAL, `chat_history`, `plans`. |
| XIV | PDF & markdown canon | `CELL RESEARCH` | A | declared | `canon/solana/` is the corpus, and `scripts/check_solana_archive.py` gates it. |
| XV | Governance framework v3.0 | `CELL COMPLIANCE` | D | operational | Enforced in behaviour today. |
| XVI | 37-server manifest | `CELL MANIFEST` | C | operational | `config/honeycomb_mcp_manifest.json`. |
| XVII | Chaos & troubleshooting | `CELL CHAOS` | D | operational | `scripts/chaos/`, `run_chaos_suite.py`. |
| XVIII | Containers & production | `CELL DEPLOY` | C | operational | Dockerfile, compose, nginx, systemd. |
| OMEGA | Cell registry | `CELL REGISTRY` | C | operational | `cells.py` hot-swap. |

**6 parked, 1 split, 14 kept with a new name.** Nothing is invented, nothing is deleted.

## 5. The full cell list

New or renamed cells. `declared` means the row exists and the work does not.

### Tier A — Research

| Cell | Status | Job |
| --- | --- | --- |
| `CELL RESEARCH` | declared | Take a document, cut it into rules, bind each rule to cells and chains. |

### Tier B — Chain cells (15)

| Chain | HUNT | SIM | EXEC | DOCS | LOG |
| --- | --- | --- | --- | --- | --- |
| Base | `CELL BASE-HUNT` declared | `CELL BASE-SIM` declared | `CELL BASE-EXEC` **external** | `CELL BASE-DOCS` declared | `CELL BASE-LOG` declared |
| Arbitrum | `CELL ARB-HUNT` declared | `CELL ARB-SIM` declared | `CELL ARB-EXEC` declared | `CELL ARB-DOCS` declared | `CELL ARB-LOG` declared |
| Solana | `CELL SOL-HUNT` declared | `CELL SOL-SIM` declared | `CELL SOL-EXEC` declared | `CELL SOL-DOCS` declared | `CELL SOL-LOG` declared |

A chain has five cells because each has a different failure. Hunt is wrong data. Sim is a fake
fill. Exec is a bad signature. Docs is an unbound rule. Log is a failure nobody can rebuild.

### Tier C — Shared (10)

`CELL LOGS` (declared), `CELL CORE-SECRETS` (declared: schema applied, reader shipped, no value
stored yet), plus `CELL GATEWAY`, `CELL VAULT`,
`CELL REGISTRY`, `CELL MATH`, `CELL SIGIL`, `CELL TERMINAL`, `CELL MANIFEST`, `CELL DEPLOY`
(all operational).

### Tier D — Governance (5)

`CELL COUNCIL` (declared), `CELL MAINT` (operational: the troubleshooting scripts and the chaos
suite are real; the 24/7 loop and the vote gate are not built), `CELL AUDIT` (operational),
`CELL COMPLIANCE` (operational), `CELL CHAOS` (operational).

Count: 1 research + 15 chain + 10 shared + 5 governance + 6 parked = **37 rows**. **21 of them
carry the old canon names**, and **16 are new**.

## 6. The three chain ecosystems

Each chain gets the same shape. The rules and the evidence differ, because the chains differ.

### 6.1 Base — the one that is half built

**What exists.**

- Live contract: `FlashLiquidator` at `0xb157626af1afc4438222895540fad665d97c807d`.
- Keeper repo: `vinnieboy707/aave-keeper-base`, version 0.3.0, TypeScript, dry-run by default.
  It already carries a check chain: `npm run verify` runs `typecheck`, `compile:contract`,
  `check:contracts`, `test`, `check:strict`, `check:secrets`, `ledger:verify`, `check:docs`
  and more. That is the regression proof we want for every chain.
- Rules that bind: relay `R9` "no USD number without an oracle and token decimals", and the
  frozen facts `const:aave_pool`, `const:liq_topic` in `relay-worker/contract.json`.
- Logs: none in this repo. The keeper keeps its own records; the relay keeps notes and a day
  record in KV and Supabase.

**What is missing.**

- `CELL BASE-HUNT`: nothing in this repo reads Aave Base positions.
- `CELL BASE-SIM`: `npm run replay` exists in the keeper, but nothing here can call it or read
  its result.
- `CELL BASE-DOCS`: no rule rows for Base in any table.
- `CELL BASE-LOG`: no shared log table to write to.

**Hard rule for Base.** `CELL BASE-EXEC` is `external`. It already runs. This spec does not
change it, does not deploy it, and does not call it. The only new right it gets is to write a
log row before and after a decision, and to ask `CELL CORE-SECRETS` for a signature through the audit
path in §8. If that path is not built, it keeps doing what it does today.

### 6.2 Arbitrum — nothing

Nothing exists. No contract, no keeper, no rules, no docs. It is honest to say so.

| Cell | Status | Test command | First step |
| --- | --- | --- | --- |
| `CELL ARB-HUNT` | declared | none yet | Ingest Aave V3 Arbitrum docs, then read real pool state. |
| `CELL ARB-SIM` | declared | none yet | Replay from a real block number. No mock fills. |
| `CELL ARB-EXEC` | declared | none yet | Do not build until a simulator holds a record. |
| `CELL ARB-DOCS` | declared | none yet | Empty rule set. Empty rules means **no execution**. |
| `CELL ARB-LOG` | declared | none yet | Writes to the one log table with `chain='arb'`. |

### 6.3 Solana — nothing, and a different model

Nothing exists. Solana is not EVM. Addresses, programs, rent, and compute units all differ, so
the EVM code cannot be copied. The spec does not pretend otherwise.

| Cell | Status | Test command | First step |
| --- | --- | --- | --- |
| `CELL SOL-HUNT` | declared | none yet | Pick one program and one opportunity type. Read real account data. |
| `CELL SOL-SIM` | declared | none yet | Replay needs real slot data. No fake account states. |
| `CELL SOL-EXEC` | declared | none yet | Last to be built. Needs its own key role. |
| `CELL SOL-DOCS` | declared | none yet | Rules for one program only, to start. |
| `CELL SOL-LOG` | declared | none yet | Same log table, `chain='sol'`. |

**A chain with no rules has no executor.** That line is the whole compliance model in one place.

### 6.4 What every chain's DOCS cell must answer

For each rule that binds to its chain:

1. Which rule id and version?
2. Which cell must obey it?
3. Which check proves it, and what is that check's name?
4. What does the chain look like when the rule is broken?

A rule that cannot answer all four is a wish, not a rule. This is the same test `POLICY.md`
already applies to R1 to R10.

## 7. The 75% rule

One sentence: **a change is applied only when at least 75% of the voting cells vote yes, and no
veto is standing.**

### 7.1 Who votes

- Every cell with `votable = 1` gets **one vote**. Today that is 13 cells: the 12 `operational`
  cells plus the one `external` cell, the Base executor.
- `declared` cells do not vote. They have no code to speak for. A declared cell gets its vote
  the day it becomes `operational`.
- `parked` cells do not vote.
- Chenzo holds one vote and one absolute veto.

The number of voters is **frozen when the proposal opens**. A cell cannot be registered mid-vote
to swing the count.

### 7.2 How a vote is counted

- Eligible voters: `N`, frozen at open.
- Pass: `yes >= ceil(0.75 * N)`.
- A no, an abstain, or no vote at all all count the same: not a yes.
- With N = 13, a change needs **10 yes votes**.
- One veto from Chenzo blocks it, and it cannot be overridden. One veto from a governance
  cell also blocks it: `CELL AUDIT`, `CELL COMPLIANCE` and `CELL MAINT` today, and
  `CELL COUNCIL` from the day it is `operational`.

### 7.3 What a proposal contains

A row in `council_proposals`:

| Field | Meaning |
| --- | --- |
| `id` | `P-0001`, in order. |
| `kind` | `fix`, `rule`, `cell`, `key-role`, `config`. |
| `title`, `why` | Plain words. What and why. |
| `target` | File path, cell name, or rule id. |
| `change_hash` | SHA-256 of the exact patch or SQL. Never the patch itself. |
| `evidence` | Log row ids that show the failing test and the passing test. |
| `opened_by`, `opened_at` | A cell name and a time. |
| `opens` / `closes` | The voting window. |
| `state` | `open`, `passed`, `rejected`, `vetoed`, `expired`. |

### 7.4 What a vote looks like

A row in `council_votes`: `proposal_id`, `voter_cell`, `vote` (`yes` / `no` / `veto`),
`reason`, `evidence_log_id`, `at`, `prev_hash`, `row_hash`.

A vote with no `evidence_log_id` is refused. A cell must show the log row that proves it ran
the check before it may vote. That is what stops a bot voting blind.

### 7.5 What a veto looks like

One row: `vote = 'veto'`, one plain reason, the cell name. The proposal state becomes `vetoed`
on the spot. The change is not applied. A veto is not a no — it does not lose to a bigger yes
count. To move past a veto, Chenzo must overrule his own governance cells, and that act is
itself a proposal with kind `rule`.

### 7.6 Why it cannot be faked

Three locks, all built from `sqlite3` and `hashlib`. Both are standard library.

1. **Append only.** Triggers raise an error on `UPDATE` or `DELETE` of `council_votes`, and on
   `INSERT` when the proposal is no longer `open`.
2. **One vote per cell.** `PRIMARY KEY (proposal_id, voter_cell)`. A second insert fails.
3. **Hash chain.** Each row stores `row_hash = sha256(prev_hash + canonical fields)`. The
   `CELL COUNCIL` tally command recomputes the whole chain before it reports a result.

A hash chain stops quiet edits. It does not stop someone who replaces the whole file. So there
is one more lock: every day, `CELL COUNCIL` sends the head hash to Supabase through the existing
`relay-agent` (`agent_events`, `agent = 'council'`). A rewritten vault no longer matches the
outside record. The relay already has this write path. We reuse it; we do not widen it.

### 7.7 Sketch (SQL only, no code)

```sql
CREATE TABLE IF NOT EXISTS council_proposals (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  ref          TEXT NOT NULL UNIQUE,
  kind         TEXT NOT NULL,
  title        TEXT NOT NULL,
  why          TEXT NOT NULL,
  target       TEXT NOT NULL,
  change_hash  TEXT NOT NULL,
  evidence     TEXT NOT NULL DEFAULT '[]',
  opened_by    TEXT NOT NULL,
  opened_at    REAL NOT NULL,
  opens_iso    TEXT NOT NULL,
  closes_iso   TEXT NOT NULL,
  eligible     INTEGER NOT NULL,
  state        TEXT NOT NULL DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS council_votes (
  proposal_id     INTEGER NOT NULL,
  voter_cell      TEXT NOT NULL,
  vote            TEXT NOT NULL CHECK (vote IN ('yes','no','veto')),
  reason          TEXT NOT NULL DEFAULT '',
  evidence_log_id INTEGER,
  at              REAL NOT NULL,
  prev_hash       TEXT NOT NULL,
  row_hash        TEXT NOT NULL,
  PRIMARY KEY (proposal_id, voter_cell),
  FOREIGN KEY (proposal_id) REFERENCES council_proposals(id)
);

CREATE TRIGGER IF NOT EXISTS council_votes_no_update
BEFORE UPDATE ON council_votes
BEGIN SELECT RAISE(ABORT, 'council_votes is append only'); END;

CREATE TRIGGER IF NOT EXISTS council_votes_no_delete
BEFORE DELETE ON council_votes
BEGIN SELECT RAISE(ABORT, 'council_votes is append only'); END;
```

The result is never stored as a boolean. It is always recomputed from the rows.

## 8. Key custody

### 8.1 The plain truth

**A private key in a plain database table is one read away from total loss.** One leaked service
key, one bad row-level-security policy, one `select *` in a log, one database backup on a laptop,
and the wallet is gone. There is no undo on a chain.

Firebase has the same problem. It is a database. It does not sign for you.

So: **the database may hold the key, or the box may hold the key. Not both, and never in a
column that any cell can read.**

### 8.2 The safe design

Two shapes were offered. **Chenzo chose Shape A**, and he widened it: one cell now holds every
secret the system uses, not only wallet keys. Shape A is what `supabase/sql/secrets.sql` builds.

**Shape A — Supabase Vault.** The key goes into Supabase Vault (`vault.create_secret`), which
stores it encrypted with pgsodium (older projects) or Supabase's newer secret storage. The app
never reads the secret. It reads only the secret's **id** and calls an edge function that uses
it inside one request. Vault protects a stolen database file. It does **not** protect against a
stolen service-role key, so that key stays in one function and nowhere else.

**Shape B — the box holds it.** The key stays on Chenzo's machine in the keeper's existing
encrypted store (`scripts/secrets.ts` in `aave-keeper-base`, guarded by `npm run check:secrets`).
No database ever sees it. The executor asks the keeper to sign. The keeper signs only inside its
own policy: caps, allowlisted contracts, dry-run default.

Both shapes share the same rules below.

### 8.3 The rules

1. **One row per secret, with a scope and a role.** Table `cell_secrets`: `name`, `scope`
   (`global`, `base`, `arb`, `sol`), `role`, `kind`, `owner`, `version`, `state`,
   `created_at`, `rotated_at`. The value is not in this row. The row holds a Vault id.
2. **Row-level security on, and no policy at all.** `hunter` and `research` get **read
   nothing**: no `SELECT` on any table and no `SELECT` on any Vault view. With row-level
   security on and no policy, only the security-definer functions reach a row.
3. **Only the executor may ask for a signature.** `can_sign = 1` on `CELL *-EXEC` and 0 on
   every other cell. The check lives in the request path, not in a comment.
4. **Every request is logged.** Table `secret_audit`: `ts`, `cell`, `role`, `secret_name`,
   `decision`, `code`, `trace_id`. Append only: a trigger blocks an update, a delete and a
   truncate. No value, no signature byte, no key material in this table.
5. **The private key never transits chat or code.** Not in a prompt, not in a file, not in an
   MCP response, not in a log line, not in this document. If it appears in any of those, it is
   burned and must be rotated.
6. **Spend limits live with the key, not with the caller.** Caps and allowlists are enforced
   where the signature is produced.
7. **The Base contract and the running keeper stay untouched.** This design adds a wrapper. It
   changes no deployed bytecode and no running process.

### 8.4 What we do not write

A reader now exists: `honeycomb/secrets.py`. It decrypts nothing itself. It asks the database,
which holds the value, and returns a value only for an allowed cell. There is still no signer, no
transaction code and no key in this repo. The first real signing code is a separate proposal with
its own 75% vote.

## 9. The logs cell: one table for everything

One table holds every log, error, lint, build and test result. Not five tables. One table, one
`kind` column, so a failure can be followed across cells and chains.

```sql
CREATE TABLE IF NOT EXISTS cell_log (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  ts           REAL    NOT NULL,
  iso          TEXT    NOT NULL,
  level        TEXT    NOT NULL,   -- debug | info | warn | error | fatal
  kind         TEXT    NOT NULL,   -- log | error | lint | build | test | vote | key-request | rule
  source_cell  TEXT    NOT NULL,   -- 'CELL MAINT', 'CELL BASE-HUNT', ...
  chain        TEXT    NOT NULL DEFAULT '',  -- 'base' | 'arb' | 'sol' | ''
  trace_id     TEXT    NOT NULL,   -- one id for one run, shared by every row in that run
  span_id      TEXT    NOT NULL DEFAULT '',
  component    TEXT    NOT NULL,   -- 'honeycomb', 'relay-worker', 'keeper', 'supabase'
  command      TEXT    NOT NULL DEFAULT '',
  exit_code    INTEGER,
  duration_ms  REAL,
  message      TEXT    NOT NULL,
  error_type   TEXT    NOT NULL DEFAULT '',
  error_detail TEXT    NOT NULL DEFAULT '',
  file         TEXT    NOT NULL DEFAULT '',
  line         INTEGER,
  context      TEXT    NOT NULL DEFAULT '{}',  -- json: small facts only
  rule_id      TEXT    NOT NULL DEFAULT '',
  rule_version TEXT    NOT NULL DEFAULT '',
  repro        TEXT    NOT NULL DEFAULT '{}',  -- json: see below
  commit_sha   TEXT    NOT NULL DEFAULT '',
  artifact_hash TEXT   NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_log_trace ON cell_log(trace_id);
CREATE INDEX IF NOT EXISTS idx_log_cell_time ON cell_log(source_cell, ts DESC);
CREATE INDEX IF NOT EXISTS idx_log_level ON cell_log(level, ts DESC);
CREATE INDEX IF NOT EXISTS idx_log_kind_chain ON cell_log(kind, chain, ts DESC);
```

### 9.1 Enough to rebuild a failure

`repro` holds the four things a person needs: the exact `command`, the `commit_sha`, an
`env_digest` (a hash of the environment variables' *names* and the interpreter version, never a
value), and an `input_hash` (a hash of the input data or block number). With those four, a
failure can be replayed on another machine. Without them, a red line is a rumour.

### 9.2 Who writes, who reads

**One writer, one schema, one place to look.** No cell writes the table itself.
The Base keeper does not write a row, either. It sends to `CELL LOGS`, and
`CELL LOGS` makes the only write. That is Chenzo's rule, given on 2026-12-12,
and it is the rule that keeps the table readable.

- Writers: every cell, through `cell_log_write()`. The write door checks the cell token, then
  appends. A cell that cannot write a log row cannot claim a result.
- The Base keeper: sends to `CELL LOGS`. It never opens the table.
- Readers: `CELL MAINT` (all of it), `CELL AUDIT`, `CELL COUNCIL` (evidence), and each
  `CELL *-LOG` cell, which sees only its own chain.
- Retention: 90 days in SQLite, then a daily digest row stays. Errors and fatal rows are kept.
- Supabase mirror: only `error` and `fatal` rows, through the existing `agent_events` allowlist.
  The relay path does not grow.

### 9.3 Built, and what the live table shows

| File | What it is |
| --- | --- |
| `supabase/sql/cell_log.sql` | The table, the two doors, the triggers, the indexes, the two views. |
| `honeycomb/cell_log.py` | The writer. `log()` writes one row. `fail()` needs a trace and a repro. |
| `honeycomb/maintenance.py` | The reader. `check()` groups failures. Exit 0 or 1. |
| `tests/test_cell_log.py` | 35 tests. Redaction, refusal, append-only, grouping. |

Applied to `cgahfflzotplqsanetbb` on 2026-12-12, in six statements. Read back from the
database, not from memory:

- One table, `public.cell_log`. Row level security on. **0 rows.**
- 4 indexes plus the primary key index, including `(source_cell, ts desc)` and `(trace_id)`.
- 3 triggers: no update, no delete, no truncate. Same pattern as `secret_audit`.
- `anon` and `authenticated` may execute `cell_log_write` and `cell_log_read` only. They hold
  **0 table grants**, so the doors are the only way in.
- A real call with a wrong token returned `{"ok": false, "code": "bad_token"}` from both doors,
  and the row count stayed 0.

Redaction rule: a row is built only after every text field passes `Redactor`. A 32-byte hex key,
`0x` + 64 hex, a bearer token, an `sk-` key, a labelled `api_key=`, a JWT, an
`Authorization:` line and a PEM block all become `[redacted]`. Text that cannot be proven clean
— a truncated PEM header, a non-text field, a byte string — is **refused**, and no row is
written. A refusal is never a best effort.

A failure needs four things or it is not written: `command`, `commit_sha`, `env_digest`
(names and interpreter only, never a value) and `input_hash`. Without those, a red line is a
rumour.

## 10. The maintenance cell

`CELL MAINT` owns code integrity, vocabulary drift, test health, and 24/7 cell health.

### 10.1 Strict mode, everywhere

| Component | Strict command |
| --- | --- |
| Honeycomb Python | `python3 -X dev -W error -m unittest discover -s tests -v` |
| Honeycomb syntax | `python3 -m compileall -q honeycomb honeycomb_mcp_server.py` |
| Honeycomb chaos | `python3 scripts/run_chaos_suite.py` |
| relay-worker | `node --check src/index.js` |
| relay-worker tests | `node test/fake-kv.test.mjs && node test/regression.test.mjs && node test/components.test.mjs` |
| keeper TypeScript | `npm run typecheck` (three `tsconfig` projects, `--noEmit`) |
| keeper tests | `npm test` then `npm run verify` |
| keeper secrets | `npm run check:secrets` |
| Arbitrum, Solana | **no command yet.** Reported as `declared`, never as green. |

If a strict flag turns a passing suite red, that is a finding, not a reason to drop the flag.
The flag comes off only by a 75% vote.

### 10.2 How it detects a failed test

Four signals. Any one is a failure.

1. The command exits non-zero.
2. The command exits 0 but the expected count of `test` rows is missing.
3. A `test` row is older than its schedule. A schedule that stops is a failure, not a quiet day.
4. Two runs disagree: same commit, same command, different result.

Signal 2 and 3 matter most. A silent suite that stops running looks exactly like a healthy one.

### 10.3 How it proposes a fix

1. Group the failure by `(source_cell, error_type, file, line)`.
2. Open `council_proposals` with `kind='fix'`, the failing log ids as evidence, and the
   `change_hash` of the proposed patch. The patch text itself stays out of the table.
3. Provide the failing test and the passing test as two log rows. No fix proposal without both.
4. Wait. It does not merge. It does not "just try it". It needs 75% yes and no veto.
5. After a pass, apply, then re-run the same command and write both rows under one `trace_id`.

### 10.4 Vocabulary drift

`CELL MAINT` keeps one word list. The relay already does this: "a word with two meanings gets a
row in `GLOSSARY.md`". Reuse that rule. A new word with no row is a finding, and the fix is a
doc change, which still needs a vote.

## 11. The research cell

`CELL RESEARCH` takes documents in and puts rules out.

### 11.1 Flow

1. **Ingest.** A document gets a `doc_id`, a SHA-256 hash, a source URL or path, and a date.
   A document without a hash cannot be cited, so it is refused.
2. **Extract.** Cut the document into rules. Each rule gets a `rule_id`, a `version`, the exact
   quoted text, and the parameters it sets (numbers, addresses, windows, limits).
3. **Bind.** Each rule names the cells and chains it applies to. Binding is a list, not a guess.
4. **Enforce.** Each rule names the check that proves it. A rule with no check shows up in a
   gaps view. The relay already does exactly this: `relay_policy_gaps`, empty is the goal.
5. **Version.** A changed rule is a **new row** with a new version. The old row stays. Nothing
   is edited in place, so a past decision can always be read.

### 11.2 Rule table

```sql
CREATE TABLE IF NOT EXISTS rules (
  rule_id      TEXT NOT NULL,       -- 'AAVE-V3-004', 'RELAY-R9'
  version      INTEGER NOT NULL,
  doc_id       TEXT NOT NULL,
  doc_hash     TEXT NOT NULL,
  quote        TEXT NOT NULL,
  summary      TEXT NOT NULL,
  params       TEXT NOT NULL DEFAULT '{}',
  binds_cells  TEXT NOT NULL DEFAULT '[]',   -- ['CELL BASE-HUNT', ...]
  binds_chains TEXT NOT NULL DEFAULT '[]',   -- ['base', ...]
  enforced_by  TEXT NOT NULL DEFAULT '',     -- test id or check name
  state        TEXT NOT NULL DEFAULT 'active', -- active | superseded | retired
  approved_by  TEXT NOT NULL DEFAULT '',
  created_at   REAL NOT NULL,
  PRIMARY KEY (rule_id, version)
);

CREATE VIEW IF NOT EXISTS rule_gaps AS
SELECT rule_id, version, summary
FROM rules
WHERE state = 'active' AND (enforced_by = '' OR enforced_by IS NULL);
```

`rule_gaps` is the compliance dashboard. An empty view is the goal. A non-empty view blocks any
executor on that chain.

### 11.3 First corpus

The documents in the repo: `canon/solana/00-index.md` and the eight pages numbered 01 to 08
that it indexes, `canon/solana/claims.md` (the archive is gated by
`scripts/check_solana_archive.py`), and `config/policy_rules.json` (the 28 rules this build
carries, each with the test that proves it). They give real, quotable rules with no new
research and no invented policy. That is where the first rows come from. The mind state and
the runbook are not in this repo, so no rule comes from them.

## 12. What to build first, then next

| Order | Build | Why it is here | Done when |
| --- | --- | --- | --- |
| 1 | `cell_log` table and one writer | Nothing else can be proven without it. | One real run writes rows with a `trace_id`. **(built: table applied, 0 rows, 35 tests pass)** |
| 2 | `council_proposals` / `council_votes` and the verify command | The gate must exist before the first change. | A test vote passes, a tampered row fails the hash check. |
| 3 | `CELL CORE-SECRETS`: `cell_secrets`, `cell_secret_cells`, `secret_audit`, RLS, reader, tests | The executor cannot exist before this. | A refused request leaves an audit row and no key. **(built: schema applied, 21 tests pass)** |
| 4 | `CELL RESEARCH` ingest of the four existing docs | Rules before hunters. | `rule_gaps` lists the unenforced ones, honestly. |
| 5 | `CELL MAINT` strict commands and failure detection | Health before growth. | A deliberately broken test is caught and proposed. |
| 6 | `CELL BASE-HUNT` and `CELL BASE-SIM` | Base already has the contract and the keeper. | A candidate trace ends in a real replay, not a mock fill. |
| 7 | Arbitrum, same shape | Second chain proves the shape repeats. | One rule, one hunter, one replay. |
| 8 | Solana, last | Different model, most missing. | Not before 6 and 7 hold. |

### 12.1 The risk that matters most

**Not a bad trade. A fake green.**

Every gate here rests on a log row that a cell wrote about itself. If a hunter can write
`level=info, kind=test, exit_code=0` without running anything, the 75% vote becomes a vote on a
story. That risk is bigger than losing a key, because it makes every other control worthless and
it looks like health.

Three things push against it: the vote needs evidence log ids, the hash chain makes a quiet edit
visible, and the daily anchor in Supabase catches a replaced file. None of the three is built
yet. That is why build order puts logs and the council first.

## 13. What this spec does not do

- It writes no signing code. It writes no transaction code.
- It does not touch the live Base contract or the running keeper.
- It does not add a tool or a route.
- It does not claim Arbitrum or Solana work that does not exist.
- It does not invent a number. Every figure above is counted from the files named.

## 14. The decision Chenzo made

**Where does the private key live?** He said: **Shape A**, Supabase Vault, and one cell for every
secret — wallet keys, RPC and API keys, the relay token, and the env variables each bot needs.

- Shape A is built in `supabase/sql/secrets.sql`.
- The cell is `CELL CORE-SECRETS`. It replaces `CELL KEYS` in §5, and it holds no value itself.
- Shape B stays written down in §8.2 as the fallback if Vault is ever unavailable.

The next decision is not a shape. It is which secret gets its first real value, and that needs
his hand on the key.

## 15. `CELL CORE-SECRETS` — the secrets cell, built

He answered: Shape A, and one cell for **every** secret, not only wallet keys.

| File | What it is |
| --- | --- |
| `supabase/sql/secrets.sql` | The schema. Tables, the one read door, the write doors, the locks. |
| `supabase/sql/secrets_seed.sql` | The inventory of names. No values. Every row `declared`. |
| `honeycomb/secrets.py` | The reader. One job: `get_secret(name, cell)`. |
| `tests/test_secrets.py` | 21 tests. All the refusals, with fake ciphertext. |

### 15.1 What it holds

Wallet keys for Base, Arbitrum and Solana. RPC endpoints for each chain. API keys for Alchemy,
Etherscan, dRPC, Uniswap, Gemini, Cloudflare, GitHub and ntfy. The relay token. The Supabase
anon key. The env variables each bot needs.

It does **not** hold the Supabase service role key. No bot holds that, and the seed file does not
name it.

### 15.2 Who may read what

| Secret role | Who may read it |
| --- | --- |
| `executor` | `CELL BASE-EXEC` and the Arbitrum and Solana executors. Wallet keys live here. |
| `hunter` | The hunt and simulate cells. Chain reads. |
| `research` | `CELL RESEARCH` and the docs cells. Read-only provider keys. |
| `maintenance` | `CELL MAINT` and the operations cells. Deploy tokens, the relay token, ntfy. |
| `all` | Any registered cell. Nothing sensitive is set to this. |
| `rotator` | None. `CELL CORE-SECRETS` serves values and reads none. |

### 15.3 How a read works

1. The cell calls `get_secret(name, cell)`.
2. The client refuses an unknown cell, a malformed name, a rotator, a `WALLET_` name for a
   non-executor, or a missing token. No network call.
3. Otherwise it calls `cell_secret_get()` with the cell's own token.
4. The database hashes the token, finds the cell's role, checks the secret's role and kind,
   decrypts from Vault, and writes one `secret_audit` row.
5. A refusal is an exception with a code. Never an empty string, never a partial value.

### 15.4 What was applied, and what was proved

Applied to `cgahfflzotplqsanetbb` (Chronos) on 2026-12-12:

- Four tables: `cell_secrets`, `cell_secret_cells`, `secret_audit`, `cell_secret_history`.
- Three functions: `cell_secret_get`, `cell_secret_set`, `cell_secret_register_cell`.
- **25 secret names declared. 3 are signing. 0 are active. 0 hold a value.**
- Row-level security on all four tables, and **no** table grant to `anon` or `authenticated`.
- Only `cell_secret_get` may be called by `anon`. The two write doors are service-role only.
- A real call with a wrong token returned `{"ok": false, "code": "bad_token"}` and wrote one
  deny row: cell `CELL BASE-HUNT`, secret `RPC_BASE_PRIMARY`.
- A real `update` on `secret_audit` was refused: `secret_audit is append only`.

One defect was found and closed during the apply. Supabase grants execute on a new function to
`anon` by default, so a revoke from `public` alone left `cell_secret_set` callable by a bot. The
second revoke closed it, and the file now carries both.

Not proved: a read that succeeds with a real value, because no value exists yet. A rotation, for
the same reason.

### 15.5 How rotation works

1. `cell_secret_set(name, value, scope, role, kind)` runs as the service role. A bot cannot call it.
2. It writes a new Vault secret, bumps `version`, sets `rotated_at`, and records the old Vault id
   in `cell_secret_history`. The old value stops being served at once.
3. A token rotates the same way: `cell_secret_register_cell` stores a new SHA-256 and the old
   token stops working on the next call.

### 15.6 The one rule

**A hunter, a research cell or a maintenance cell can never read a signing key.** Two locks hold
it: the database refuses any `kind = 'signing'` row for a non-executor, and the client refuses a
`WALLET_` name before it calls. And no value ever appears in a log, a chat or a commit. The audit
table holds the name, the cell, the decision and the trace. Never the value.

## Cell tables

<!-- BEGIN CELLS: built by scripts/render_docs.py. Do not edit by hand. -->

Built from `config/council/`. Do not edit this block by hand.

| Cell | Tier | Chain | Status | Vote | Sign | Job |
| --- | --- | --- | --- | --- | --- | --- |
| CELL BASE-HUNT | chain | base | declared | no | no | read real Aave Base pool state, write candidates |
| CELL BASE-SIM | chain | base | declared | no | no | replay a candidate against real historical state, no mock fills |
| CELL BASE-EXEC | chain | base | external | yes | yes | ['the only Base cell that may ask for a signature; the code is the keeper and the live contract, not', 'this repo'] |
| CELL BASE-DOCS | chain | base | declared | no | no | hold the rules that bind to Base and their checks |
| CELL BASE-LOG | chain | base | declared | no | no | read cell_log where chain = base |
| CELL ARB-HUNT | chain | arb | declared | no | no | read real Arbitrum pool state, write candidates |
| CELL ARB-SIM | chain | arb | declared | no | no | replay against a real block number |
| CELL ARB-EXEC | chain | arb | declared | no | yes | may ask for a signature only after a simulator holds a record |
| CELL ARB-DOCS | chain | arb | declared | no | no | hold the rules that bind to Arbitrum; empty means no execution |
| CELL ARB-LOG | chain | arb | declared | no | no | read cell_log where chain = arb |
| CELL SOL-HUNT | chain | sol | declared | no | no | read real account data for one program |
| CELL SOL-SIM | chain | sol | declared | no | no | replay against real slot data, no fake account states |
| CELL SOL-EXEC | chain | sol | declared | no | yes | last to be built; needs its own key role |
| CELL SOL-DOCS | chain | sol | declared | no | no | hold the rules that bind to Solana |
| CELL SOL-LOG | chain | sol | declared | no | no | read cell_log where chain = sol |
| CELL COUNCIL | governance | - | declared | no | no | open proposals, count votes, hold the veto, anchor the ledger head daily |
| CELL MAINT | governance | - | operational | yes | no | strict mode, test health, fix proposals, vocabulary drift, 24/7 cell health |
| CELL AUDIT | governance | - | operational | yes | no | audit_code AST findings and risk score |
| CELL COMPLIANCE | governance | - | operational | yes | no | zero-trust defaults, rule_gaps review, no invented numbers |
| CELL CHAOS | governance | - | operational | yes | no | scripts/chaos and run_chaos_suite.py |
| CELL VP | governance | - | operational | yes | no | report, executive decision, vote gate, escalation to Chenzo |
| CELL GAMMA | parked | - | parked | no | no | apparel and NFC; kept as a record |
| CELL DELTA | parked | - | parked | no | no | assistant that needs a model key we do not hold |
| CELL EPSILON | parked | - | parked | no | no | schematic engine that needs a vision model |
| CELL IOTA | parked | - | parked | no | no | MCP itself is the bridge |
| CELL KAPPA | parked | - | parked | no | no | revenue automation; no billing, no money |
| CELL NU | parked | - | parked | no | no | underwriting that needs licensed data |
| CELL RESEARCH | research | - | declared | no | no | ingest documents, extract rules with ids and versions, bind them to cells and chains |
| CELL LOGS | shared | - | declared | no | no | own cell_log and its one writer |
| CELL CORE-SECRETS | shared | - | declared | no | no | ['serve every secret the cluster holds: wallet keys, RPC and API keys, the relay token, env for each', 'bot; holds no value itself and reads none'] |
| CELL GATEWAY | shared | - | operational | yes | no | POST /mcp, GET /sse, POST /chat, GET /ui |
| CELL VAULT | shared | - | operational | yes | no | vault.py, WAL, chat_history, memory, plans, cells |
| CELL REGISTRY | shared | - | operational | yes | no | cells.py hot-swap and the 21 canon rows |
| CELL MATH | shared | - | operational | yes | no | geodesic_calculator, haversine, Vincenty, projection |
| CELL SIGIL | shared | - | operational | yes | no | the [pickle-rick-c137] stamp on real output only |
| CELL TERMINAL | shared | - | operational | yes | no | pickle_rick_terminal.py REPL |
| CELL MANIFEST | shared | - | operational | yes | no | config/honeycomb_mcp_manifest.json, 37 rows, manifest only |
| CELL DEPLOY | shared | - | operational | yes | no | Dockerfile, compose, nginx, systemd, install.sh |
| CELL SUPABASE | shared | - | operational | yes | no | the schema, the migration record and the audit |

Cells: 39. Voters: 5.

<!-- END CELLS -->
