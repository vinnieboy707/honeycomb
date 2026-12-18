# Releasing — the final-touches procedure for every version

A version is finished when a machine says so, not when an agent says so. Every agent (Claude session or Freebuff)
that submits the final touches for a version runs this procedure, and it must pass in full. Nothing here deploys,
publishes or sends anything: tagging and pushing the tag stay Chenzo's.

GitHub Actions is billing-locked, so every check runs locally (the hooks and `.agents/handoff.mjs`). The same
commands run unchanged on a self-hosted runner (for example the Oracle VM) once one exists.

## The gate: `node .agents/handoff.mjs release-check <version>`

It must print `ALL CHECKS PASS`. Each row is one standard; the source is in brackets.

| # | Check | What passes |
|---|---|---|
| 1 | Version format | `<version>` is SemVer 2.0.0 [semver.org] |
| 2 | Version increases | higher than the last tag; the version file agrees |
| 3 | Default branch, clean, in sync | on `main`, nothing uncommitted, GitHub's `main` equals local (read from the remote) |
| 4 | Changelog | `## [<version>] - YYYY-MM-DD` with entries, `## [Unreleased]` above it [Keep a Changelog 1.1.0] |
| 5 | Every commit handed off | every commit since the last tag has `Agent:`, `Device:`, `Work-Item:` trailers (a `--no-verify` commit fails here) |
| 6 | No work in flight | no live claim and no blocking item in `OPEN-WORK.json`; every closed item has proof |
| 7 | Required files | README, AGENTS, CONTRIBUTING, RELEASING, CHANGELOG, SECURITY present; LICENSE flagged until Chenzo picks one |
| 8 | No merge conflicts | no unmerged path and no conflict markers anywhere |
| 9 | No syntax errors | every JS, JSON, Python and shell file parses |
| 10 | No silent errors | no empty `catch {}`, no `.catch(() => {})`, no bare `except: pass` — handle it or say why in a comment |
| 11 | No secrets | no private-key block, raw 32-byte key, GitHub/AWS/OpenAI/Slack token or service JWT in tracked files |
| 12 | Repo gates | every command in `.agents/config.json` `gates` exits 0: strict lint, type check, build, tests, dependency audit, the repo's own release check |
| 13 | Beats or equals the last release | every gate the previous release passed (its `provenance.json`) still passes |

Rows 9 and 10 can be run alone at any time: `node .agents/handoff.mjs audit --all --list`.

## The procedure

1. **Freeze the ledger.** Every item meant for this version is closed with proof (`note ... --done "<proof>"`);
   everything else is released or moved to the next version. No live claims.
2. **Fold the docs in.** Every feature since the last release is described where a reader looks for it (README,
   the right page under `docs/`), not only in the handoff log. Move the `## [Unreleased]` lines under
   `## [<version>] - <date>`, grouped as Added, Changed, Deprecated, Removed, Fixed, Security.
3. **Bump the version** in the version file. `feat` → minor, `fix` → patch, `!`/`BREAKING CHANGE` → major
   [Conventional Commits 1.0.0].
4. **Fix every error** the gate finds. A gate is never loosened, skipped or deleted to make a run pass; a check that
   cannot pass for a reason only Chenzo can change is reported to him with the exact one-line action.
5. **Run `release-check <version>`** until it prints `ALL CHECKS PASS`. Write a handoff entry with
   `--verify "release-check <version> → ALL CHECKS PASS"`, commit and push.
6. **Run `release-finish <version>`.** It reruns the gate, writes `handoff/releases/<version>/provenance.json`
   (commit, tools, every gate's result, artifact SHA-256: SLSA Build L1, honestly labelled as a local build) and
   `HANDOFF.md` (the roll-up of every entry since the last release), stages them and prints the one-line command
   that commits, tags and pushes.
7. **Hand it to Chenzo.** The pull request (or the printed line) waits on his yes. He tags and pushes the tag. A
   GitHub Release, if wanted, uses the changelog section as its notes.

## Promotion: when a version becomes the newest

A version stays a candidate until it passes the gate above **and** row 13: it passes every gate the current release
passed. Only then does it become the newest (repo root, latest release). A candidate that loses a gate the current
release passed does not replace it, however many features it adds.

## The `final` branch

Each repository has a `final` branch. Its `FINAL.md` states the goal, objective and vision of the finished product,
and its configuration holds the strictest settings the project is working towards. `release-check` on `main` is
measured against today's gates; `final` is the target those gates move towards, one release at a time. Changing
`final` is Chenzo's decision.

## What professionally finished means here

Researched 2026-12-18 (sources: semver.org, keepachangelog.com 1.1.0, conventionalcommits.org 1.0.0, git-scm.com
hooks and interpret-trailers docs, GitHub community-health docs, OpenSSF Best Practices passing criteria, SLSA v1.0
levels, reproducible-builds.org):

- unique SemVer version, annotated tag, human release notes from the changelog;
- README, CONTRIBUTING, SECURITY (a private way to report a problem), LICENSE, CODE_OF_CONDUCT when others contribute;
- tests that can fail, a strict linter and type check with zero warnings, a dependency audit with no high or critical
  finding, no secrets in the tree;
- provenance for what was built (SLSA L1 without a hosted builder; L2 needs one) and, where the build allows it,
  two builds that hash the same (reproducible builds);
- an SBOM (CycloneDX or SPDX) for shipped archives;
- every change traceable to who made it, on which device, for which item.

## This repository: honeycomb

`.agents/config.json` lists the gates `release-check` runs here, in this order. Each one must exit 0.

| Gate | Command | What it proves |
|---|---|---|
| merge-gate | `python3 scripts/merge_gate.py` | the repo's own gate: compileall, `unittest` under `-X dev -W error`, docs match data, config files, queue, governance, checkpoints, database snapshot, every rule has a test, agent rules, secret scan, and a clean merge into `main` |
| python-syntax | `python3 -m compileall -q honeycomb scripts tests pickle_rick_terminal.py` | every Python file compiles, the top-level script included |
| node-tests | `node --test test/system-map.test.js` | the system map routes exist and its typed rows match `scripts/gate_sheet.py` |
| solana-archive | `python3 scripts/check_solana_archive.py` | every Solana claim has a URL and a fetch date |
| mutation-proof | `python3 scripts/mutation_proof.py` | every enforcement test fails when its value drifts |
| chaos-suite | `python3 scripts/run_chaos_suite.py` | the chaos scenarios behave as the runbook says |
| ruff | `ruff check --no-cache .` | the linter's default rule set reports nothing |
| handoff-selftest | `node --test .agents/test/handoff.test.mjs` | the handoff tool itself |
| handoff-ledger | `node .agents/handoff.mjs check` | ledger, log entries and hooks are well formed |

The test command `wrapup` runs is `python3 -X dev -W error -m unittest discover -s tests`, the strict command from
`docs/COUNCIL.md` 10.1.

Two checks need the live database and are listed under `liveGates`, not `gates`: `python3 scripts/readiness.py` and
`python3 scripts/fee_consistency.py`. They run on the owner's machine with the Supabase names set; a release does not
wait on them, and they are never reported as passed when they could not run.

GitHub Actions does not run on this account (see `AGENTS.md`, "What gates this repo"), so these local commands are the
gate. `ruff` must be installed on the machine that runs the release (`pip install ruff`); a missing tool fails the gate.
