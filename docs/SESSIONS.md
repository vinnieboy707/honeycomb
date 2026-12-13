# SESSIONS — every block of work, one objective each

A session is not a chat turn. A session ends when its exit gate is true.

- Owner of this file: `CELL VP`.
- Enforced by: `python3 scripts/check_governance.py`
- Vocabulary: [VOCABULARY.md](VOCABULARY.md). A word there is used here in that sense only.

## How a session runs

1. `CELL VP` opens the session, writes the objective it will hit, and the trace id.
2. The owner cell does the work and writes one `cell_log` row per step.
3. `CELL VP` checks each gate item against evidence. Not against a promise.
4. `CELL VP` writes a `VP-REPORT` row: what changed, evidence, next session.
5. If a gate item is false, the session stays open. There is no partial close.
6. Only a mainnet-class item stops for Chenzo. Everything else VP decides.

## The order, and why

Sessions run in this order. A session may start only when the row above it is
`complete`, or when `CELL VP` records a written reason the dependency does not
apply.

| ID | Objective (one sentence) | Owner | Class | Depends on |
| --- | --- | --- | --- | --- |
| S-00 | Define every word we use and make a script that fails when one is broken. | `CELL COMPLIANCE` | config | — |
| S-01 | Stand up `CELL VP` so one cell decides all config-class work and records each decision. | `CELL COUNCIL` | config | S-00 |
| S-02 | Bring every Supabase surface to `complete`: schema, migrations, edge function, RLS, read-back. | `CELL SUPABASE` | config | S-01 |
| S-03 | Bring every GitHub surface to `complete`: workflows, CI, push, pull, and proof the files land. | `CELL GITHUB` | config | S-01 |
| S-04 | Make `CELL WATCH` check every component and report to `CELL VP` in one pass. | `CELL WATCH` | config | S-02, S-03 |
| S-05 | Put every component in `COMPONENTS.md` with an owner and a way to verify it, and make CI run all checks. | `CELL COMPLIANCE` | config | S-02, S-03 |
| S-06 | Build the vote gate: proposals, votes, hash chain, verify command. | `CELL COUNCIL` | config | S-01 |
| S-07 | Turn the four existing documents into rules with ids, bindings and checks. | `CELL RESEARCH` | config | S-06 |
| S-08 | Run the strict checks on a 24/7 loop as a systemd unit on the owner's machine. | `CELL MAINT` | config | S-05 |
| S-09 | Set the first real secret value, by Chenzo's hand only. | `CELL CORE-SECRETS` | **mainnet** | S-02 |
| S-10 | Read real Base pool state and replay one candidate against real history. | `CELL BASE-HUNT`, `CELL BASE-SIM` | config | S-07, S-08 |
| S-11 | Repeat the Base shape on Arbitrum, one rule, one hunter, one replay. | `CELL ARB-DOCS`, `CELL ARB-HUNT` | config | S-10 |
| S-12 | Pick one Solana program and read real account data for it. | `CELL SOL-DOCS`, `CELL SOL-HUNT` | config | S-11 |
| S-13 | Cut over to production with a written order, a timed run and a rollback line. | `CELL DEPLOY` | **mainnet** | S-10, S-11 |
| S-14 | Keep the loop honest after cutover: daily report, weekly component sweep. | `CELL VP`, `CELL WATCH` | config | S-13 |

## The exit gates

A gate item is a sentence that can be true or false. It is not a plan.

### S-00 — Vocabulary and enforcement

1. `docs/VOCABULARY.md` defines finished, complete, verified and every other word we use.
2. `scripts/check_governance.py` fails on a banned phrase and on a session with no gate.
3. A red case shows the checker failing on a broken copy.
4. The checker passes on the real files.

### S-01 — `CELL VP`

1. `CELL VP` has a row in the cell list and a rule id for its decisions.
2. The escalation ladder is written and a mainnet-class action cannot proceed without a letter.
3. A decision row exists in `cell_log` for one real config-class choice, with evidence.
4. A mainnet-class probe is refused with code `needs_letter`.

### S-02 — Supabase, end to end

1. Every file in `supabase/sql/` is applied and read back: table count, RLS on, grants.
2. `relay-agent` edge function answers one real request and its allowlist is unchanged.
3. Every table the edge function writes is named in `COMPONENTS.md` with an owner.
4. A wrong token is refused by every door, and no row is written.
5. `secret_gaps` and `cell_log_failures` read clean.

### S-03 — GitHub, end to end

1. Every workflow file is in the tree, and every push records a run; no run has a runner yet.
2. A push lands and a fresh clone reads the same bytes: file sha equals pushed sha.
3. A pull runs the checks locally and fails on a broken test (red case) and passes on a good one.
4. Branch protection is `absent` (C-028); a direct push lands, and the local gate stands in front of `main`.
5. No workflow holds a write token it does not need.

### S-04 — `CELL WATCH`

1. One command checks every row in `COMPONENTS.md` and returns a list, not a sentence.
2. Each check can fail: a red case per surface class (SQL, HTTP, worker, function, CI).
3. The report goes to `CELL VP` as a `VP-REPORT` row with counts, never with a secret value.
4. A component that stops answering shows up as a failure within its stated window.

### S-05 — Component matrix and CI

1. Every component in `COMPONENTS.md` has an owner cell and a verify command.
2. `.github/workflows/verify.yml` holds compile, python tests, queue check and governance check; it runs them the day a runner is assigned, and today none is.
3. The local gate fails on a deliberately broken file and passes on a good one.
4. Every component status is one of `complete`, `partial`, `absent`, with a date or a reason.

### S-06 — The vote gate

1. `council_proposals` and `council_votes` exist with append-only triggers.
2. A vote with no evidence log id is refused.
3. A tampered row fails the hash check.
4. A test vote passes, and the result is recomputed, never stored.

### S-07 — Research

1. Each of the four documents gets a hash and a doc id.
2. Every extracted rule has an id, a version, a quote and a binding.
3. `rule_gaps` lists every rule with no check, honestly.
4. A changed rule is a new row, not an edit.

### S-08 — The loop

1. The unit `systemd/honeycomb-maintenance@.service` runs `python3 -m honeycomb.maintenance check` every 15 minutes.
2. Exit 0 and exit 1 both appear in `cell_log` under one rule id.
3. A stopped loop is a failure, not a quiet day.
4. No loop runs inside this chat.

### S-09 — First secret (mainnet-class)

1. Chenzo registers `CELL BASE-EXEC` and sets `RPC_BASE_PRIMARY` as the service role.
2. A read by `CELL BASE-EXEC` returns a value; the value is not printed anywhere.
3. One `allow` row exists in `secret_audit`; a non-executor read is refused.
4. No value appears in a log, a doc, a chat or a commit.

### S-10 — Base hunt and replay

1. The hunter reads real Aave Base pool state at a recorded block.
2. One candidate is replayed against real historical state, no mock fills.
3. The trace ends in one replay row with the block number and the input hash.
4. Nothing signs, nothing sends.

### S-11 — Arbitrum

1. One Arbitrum rule with an id, a quote and a check.
2. The hunter reads real pool state at a recorded block.
3. One replay with no mock fills.
4. The shape matches Base, cell for cell.

### S-12 — Solana

1. Chenzo names one program and one opportunity type.
2. The hunter reads real account data for that program.
3. The cells are named and bound, and empty rules block execution.
4. No EVM code is copied.

### S-13 — Cutover (mainnet-class)

1. The order of files and steps is written and timed, and the timed run is recorded.
2. A rollback line exists for every step that changes a live surface.
3. An outside check passes after cutover: a real request, not a local test.
4. `COMPONENTS.md` carries the date and the evidence for each component moved to `complete`.

### S-14 — After cutover

1. One daily report row per day, with counts.
2. One weekly sweep of every component.
3. A missed report is a failure and opens a fix proposal.
4. Chenzo sees only mainnet-class items, in A/B/C/D form.

## What is not a session

- Reading a file. That is a step inside a session.
- A chat turn. That is a message, not work.
- A commit. That is an artifact, not a result.
