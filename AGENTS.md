# Agent rules — honeycomb

<!-- handoff-protocol:start (kit 1.1.0) — keep this block first in AGENTS.md; every agent reads it before anything else -->
## 0. Shared handoff — every agent, every session (Claude sessions, Freebuff, Chenzo)

This repository is worked by more than one agent. These rules stop two agents doing the same task twice. The git
hooks enforce them; `--no-verify` is forbidden and is caught again at push and at release.

**Start of session (once per clone):**
`node .agents/handoff.mjs start --agent <claude|freebuff|chenzo> --device <name>`
installs the hooks and prints the board: which items are claimed, which are free, the last handoff entries, and any
commit made without the hooks. Device is a plain name for the machine (`vdizzle`, `H8S8`, `EJCZ`, `oracle-vm`,
`claude-cloud`, `freebuff-cloud`); on a Chronos device use its pairing code from `chronos device`. Never an IP or a place.

**Before work:** take one item and only one.
`node .agents/handoff.mjs claim <item> --agent <you>` — refused if another agent holds it. Commit and push the claim at
once so the others see it. No item for the work? `node .agents/handoff.mjs add "<title>" --next "<next>" --agent <you>`.
If you also work from another queue (Freebuff's `queue_rows`, a Claude channel task), the claim here is the one that
counts for this repository.

**Every commit:** one handoff entry, written before `git commit`:
`node .agents/handoff.mjs note --agent <you> --item <id|none> --did "<what changed>" --next "<exact next action>" [--docs "<docs updated>"] [--verify "<command → result>"] [--done "<proof>"]`
The hook refuses a commit with no entry, an entry for an item someone else holds, or code under item `none` that is
not a chore. It adds `Agent:`, `Device:`, `Work-Item:` and `Handoff:` trailers to the commit message.

**End of session:** `node .agents/handoff.mjs wrapup --agent <you>` must print `ALL CHECKS PASS`: committed, pushed
(read from the remote), an entry for every claim, docs and CHANGELOG updated for code and feat/fix commits, the strict
audit clean on changed files (no syntax error, conflict marker or silent catch), tests green. If it fails, the
session is not finished: fix it, or write the gap as the `next` of your entry and say so.

**Who pushes where:** Freebuff is the agent that is around the most, so it pushes its work straight to `main` (the
push check refuses files that do not parse or hold conflict markers). Claude sessions work on `claude/<item>` branches
and open pull requests. Both write the same handoff note on every commit.

**Version releases:** follow `RELEASING.md`. Claude makes the final pass first:
`node .agents/handoff.mjs final-pass <version> --agent claude` proves every tool can break, every test can fail and
every file does what it says. `release-check <version>` refuses a version without that passing record, and a version
replaces the current one only if it passes every gate the last release passed. Freebuff can see where a version stands
with `final-pass <version> --agent freebuff --dry`.

**The `final` branch** is shared work: its gaps are ledger items named `final-…`, claimed like any other item.

The full process is in `CONTRIBUTING.md`; the format is in `handoff/README.md`; the target is the `final` branch
(`FINAL.md` there).
<!-- handoff-protocol:end -->

This repo is the head of Honeycomb. It reads state, scores it, holds the council,
the ledger and the queue, and refuses or dispatches. Python 3.12, standard library.

## Hard stops

- R1 always. No money code ships without the bank-level checks.
- R2 here as well. This repo owns the ledger and the council, so every write and
  every vote count answers to it.

## If you are about to do X, read this first

| If you are about to | Read |
| --- | --- |
| read or write `chain_trade_intents`, `council_proposals`, `council_votes`, `fee_ledger` | `docs/skills/R2-honeycomb-ops.md` |
| count a vote, read VP, or decide a proposal passed | `honeycomb/AGENTS.md` |
| call the dispatch, or change a fee check | `scripts/AGENTS.md` |
| read a secret, a token or a key name | `honeycomb/AGENTS.md` |
| edit or add a page under `canon/` | `canon/AGENTS.md` |
| quote a route's net, or change a fee line | `docs/skills/R4-measured-edge.md` |
| add a chain or a scanner | `docs/skills/R6-chain-onboarding.md` |
| book a profit, a PnL total or a break-even | `docs/skills/R7-profit-and-positions.md` |

## Four facts you must never get wrong

- Chain: Base, chain id 8453. Read only from this repo.
- Live contract: `0xb157626af1AFC4438222895540Fad665D97C807d`, from `config/council.json`. This repo reads it. It does not sign for it.
- RPC: `https://base-rpc.publicnode.com` first. The dRPC paid key is rejected right now.
- Secrets: Supabase project `cgahfflzotplqsanetbb`, table `public.cell_secret_cells`, read through `cell_secret_get()`. Never printed, never committed.

## Where the rest lives

- Long form, one file per rule set: `docs/skills/`.
- Local contracts: `honeycomb/AGENTS.md` (money path, vote path), `scripts/AGENTS.md`
  (dispatch, fee checks), `canon/AGENTS.md` (doc ingest).
- Trigger table: `docs/skills/TRIGGERS.md`. Read the row before you start.
- Guard: `python3 scripts/check_agent_rules.py`. Run it before you commit. It is
  a step in the verify workflow, and `scripts/merge_gate.py` runs the same guard
  locally. This account has no runner, so a push records a run, executes 0 steps
  and marks it failure. The local run is the one that proves the tree.

## What gates this repo

GitHub Actions assigns no runner on this account: the account is locked for a
billing reason (Q-045), so a job is created, never started, and ends as failure
with 0 steps. CI cannot gate a change here. The gate is
`python3 scripts/merge_gate.py`, which runs every check, and the checks it runs.
Never write that CI gates this repo, and never read a green badge as a result.

## Cloud resources (free tier)

The workspace, the chain reads, the database and the relay are shared by all six repos.
Each resource, what it is for and its limit, is in `docs/skills/CLOUD-RESOURCES.md`.
Read that limit before you plan work around a service. Never write a token, a key or a
secret URL into a file, a commit or a report; say where it lives.
