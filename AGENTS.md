# Agent rules — honeycomb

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
