# Changelog

All notable changes to this repository are written here.
The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- R-COR-5 (2026-12-19): `fees.validate` refuses a NaN or infinite `native_amount` (`bad_amount`) and `usd_at_time`
  (`bad_usd`); `dispatch_trade.decide` refuses a NaN or infinite fee (`no_fee_estimate`), amount
  (`no_trade_record`) and price (`no_price`) before VP is asked. The SQL fee door still needs its own migration.
- R-COR-4 (2026-12-19): the council no longer trusts a stored `state`. `close()`, `verify()` and `may_execute()` share
  `outcome()`, which recounts the vote rows (one per cell) against `votes_needed(kind, voter_count)`. A proposal row
  edited to `passed` with too few yes votes gets `not_passed` from the gate and `content_changed` (field `state`) from
  `verify()`; the gate also refuses `chain_broken` when `verify()` names any break.
- R-SEC-1 (2026-12-19): the HTTP/MCP server binds 127.0.0.1 by default and refuses a non-loopback bind with no
  `HONEYCOMB_HTTP_TOKEN`; when the token is set every route but `/health` needs `Authorization: Bearer <token>`
  (constant-time compare) and `/health` without it says only `{"status": "ok"}`; CORS `*` is gone (only origins in
  `HONEYCOMB_CORS_ORIGINS` are echoed); `scan_directory` and `audit_code` (MCP and `/chat`) read only under
  `HONEYCOMB_SCAN_ROOT` (default: the app root) and refuse anything else with `path_outside_root`.
- Kit 1.0.4: the pre-push hook checks only the commits a push brings, so merging main into a branch no longer blocks the push.

### Added

- Handoff kit 1.1.0: Claude's final pass (tools can break, tests can fail, files do what they say) gates every
- Handoff kit 1.1.1: the Python canary lands after a module docstring (it was inside it, so those test files looked unable to fail), mutants are planted only in code (never in comments, strings or docstrings), the mutant sample stays the same while the code is unchanged, long runs print progress, and docs may name `FINAL.md` and release-time files.
- Handoff kit 1.2.0: the final pass also checks every public function: it says what it does (comment, docstring or NatSpec), a test calls it, and every function the docs name exists (`final-pass <version> --only functions`).
- Handoff kit 1.2.1: the function check treats a script with no exports (a browser page, a CLI) as all public, and counts Solidity errors, events and modifiers, interface functions and SQL functions as defined when the docs name them.
  release; Freebuff pushes straight to main and the push must parse.
- Shared Claude + Freebuff handoff protocol (kit 1.0.0): `.agents/handoff.mjs`, git hooks in `.githooks/`,
  the ledger `OPEN-WORK.json`, handoff entries under `handoff/log/`, and the release gate
  `node .agents/handoff.mjs release-check <version>` with this repo's gates in `.agents/config.json`.
- `CONTRIBUTING.md`, `RELEASING.md`, `SECURITY.md`, `handoff/README.md`, and section 0 of `AGENTS.md`.
