# FINAL — honeycomb

**Draft for Chenzo to edit.** Every line below is taken from this repository's own files, and each claim names
the file it comes from. Nothing here is a decision: what `final` means is Chenzo's to set (`RELEASING.md`, "The
`final` branch"). Measured on 2026-12-18 against `main` at `21884d2`.

## Goal

- This repo is the head of Honeycomb: "It reads state, scores it, holds the council, the ledger and the queue, and
  refuses or dispatches. Python 3.12, standard library." (`AGENTS.md`)
- It owns the ledger and the council, "so every write and every vote count answers to it." (`AGENTS.md`, Hard stops)

## Objective

- Run the fifteen sessions S-00 to S-14 in order, each with one objective and one exit gate, from "Define every word
  we use" (S-00) to "Keep the loop honest after cutover: daily report, weekly component sweep" (S-14).
  (`docs/SESSIONS.md`, "The order, and why")
- Build in the order of `docs/COUNCIL.md` section 12: the `cell_log` table, the vote tables and verify command,
  `CELL CORE-SECRETS`, the research ingest, `CELL MAINT` strict commands, then Base hunt and replay, then Arbitrum,
  then Solana last, each with its own "Done when". (`docs/COUNCIL.md`, 12)
- Close the queue: `docs/QUEUE.md` holds 23 rows today, 2 `done`, 1 `next`, 6 `queued`, 8 `open` and 6 `blocked`.
  (`docs/QUEUE.md`)

## Vision

- Cells with one name and one job each — hunters that read real chain data and never sign, simulators that replay
  against real past state with no made-up fills, one executor that alone may ask for a signature — governed by a
  recorded vote. (`docs/COUNCIL.md`, 0 "Plain words first")
- "A change needs 75% of the bots. No exceptions." (`docs/COUNCIL.md`, 1 rule 7)
- Base first, then the same shape on Arbitrum, then Solana: "Second chain proves the shape repeats."
  (`docs/COUNCIL.md`, 12)
- The risk that matters most is "Not a bad trade. A fake green." (`docs/COUNCIL.md`, 12.1)

## Definition of the finished product

- **Finished** is "Every item on the exit gate of its session is true, each with evidence, and the session's named
  verify command exited 0 twice under one trace id." **Complete** is "Finished, and deployed to its target, and an
  outside check passes … and the row in `COMPONENTS.md` carries the date and the evidence."
  "Finished is a fact about code, complete is a fact about the running system." (`docs/VOCABULARY.md`)
- The product is finished when every session S-00 to S-14 is finished and complete by those words
  (`docs/SESSIONS.md`), every row in `docs/COMPONENTS.md` is `complete` with a date and an outside check
  (`docs/VOCABULARY.md`, `scripts/check_governance.py`), and every row of `docs/COUNCIL.md` 12 meets its
  "Done when".
- It still keeps the house rules: no mock data, no live money movement, no code that signs or sends, the live Base
  contract and the running keeper untouched, standard library only (`docs/COUNCIL.md`, 1); and the four facts never
  change by accident: Base 8453, the live contract from `config/council.json`, the publicnode RPC first, secrets only
  through `cell_secret_get()` (`AGENTS.md`).
- Strict mode is on by default, always (`docs/skills/STRICT-MODE.md`), and "If a strict flag turns a passing suite
  red, that is a finding, not a reason to drop the flag." (`docs/COUNCIL.md`, 10.1)

## Strictest build

This branch adds the strictest settings the repo does not have yet. They are development tools only: none is
imported at run time, so the standard-library rule for the product is unchanged. Whether they stay is Chenzo's call.

| Setting | File | What it turns on |
|---|---|---|
| ruff, every rule | `ruff.toml` | `select = ["ALL"]` for Python 3.12; only `D203`, `D213` and `COM812` are off, because ruff reports them as conflicting with `D211`, `D212` and its formatter |
| mypy strict | `mypy.ini` | `strict = True` plus `warn_unreachable`, `extra_checks` and eight extra error codes (`ignore-without-code`, `redundant-expr`, `truthy-bool`, `truthy-iterable`, `possibly-undefined`, `unused-awaitable`, `explicit-override`, `mutable-override`) |
| pyright strict | `pyrightconfig.json` | `typeCheckingMode: strict` plus ten report settings raised to error (import cycles, implicit override, unused call result, uninitialised instance variables, missing super call and more) |
| tests, strictest | `.agents/config.json` | `python3 -X dev -X warn_default_encoding -W error -m unittest discover -s tests`: an `open()` without an explicit encoding becomes an error |

The gates in `.agents/config.json` on this branch are main's gates plus `python-tests-strictest`, `mypy-strict` and
`pyright-strict`. The `ruff` gate keeps its command (`ruff check --no-cache .`), which reads `ruff.toml` here and so
runs every rule instead of the default set.

## Gap to final

What fails today on this branch (2026-12-18, Python 3.13.18, Node 22.24.0, ruff 0.16.9, mypy 2.3.1, pyright 1.1.414):

| Gate or check | Result today |
|---|---|
| `ruff` (every rule) | exit 1, 8671 findings (1618 fixable); on `main` with the default rules: 1698 |
| `mypy-strict` | exit 1, 2138 errors in 78 of 103 files |
| `pyright-strict` | exit 1, 4615 errors in 99 of 103 files |
| `python-tests-strictest` | exit 1, 16 errors in 683 tests, all `EncodingWarning` from `open()` without an encoding |
| strict audit (`node .agents/handoff.mjs audit --all`) | 10 silent errors: 9 bare `except: pass` in repo code, 1 in the kit's own test fixture (`.agents/test/handoff.test.mjs:291`, a deliberate sample inside a string) |
| `release-check` row 7, required files | `README.md` is missing (the kit requires it); `LICENSE` is missing (owner's choice) |
| unclosed SQLite connections | the strict suite prints `ResourceWarning: unclosed database` and still exits 0, because Python cannot turn a warning raised in a destructor into a failure from the command line |
| live gates | `scripts/readiness.py`: 8 of 14 lines pass, the rest wait on Supabase names set by Chenzo or on code outside this tree; `scripts/fee_consistency.py` cannot run without the database |
| JavaScript lint | none: `test/system-map.test.js` is only run, not linted; this repo has no `package.json` to pin a linter |
| sessions and queue | every session in `docs/SESSIONS.md` whose exit gate is not yet true, and the 21 queue rows that are not `done` (`docs/QUEUE.md`) |

Passing today on this branch: `merge-gate` (13 of 13), `python-syntax`, `node-tests`, `solana-archive`,
`mutation-proof` (19 of 19), `chaos-suite`, `handoff-selftest`, `handoff-ledger`.
