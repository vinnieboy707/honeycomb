# Changelog

All notable changes to this repository are written here.
The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- Kit 1.0.4: the pre-push hook checks only the commits a push brings, so merging main into a branch no longer blocks the push.

### Added
- Conformance check `scripts/conformance_check.py` (reads AGENTS.md, evaluates R01-R55, lists broken rule IDs), wired by `tests/test_conformance.py`.
- `tests/test_coverage_gaps.py` (audit, geodesic, router plan, UI render, vault time) and `tests/test_policy_vocabulary.py` (vocabulary terms, policy tests, AGENTS hard stops).
- `docs/COVERAGE_MAP.md`, `docs/INDEX.md` (linked from README), and `check_all.sh` one-command gate.
- Synced `docs/skills/CLOUD-RESOURCES.md` to the aave-keeper-base canonical copy (drift fix).

- Handoff kit 1.1.0: Claude's final pass (tools can break, tests can fail, files do what they say) gates every
- Handoff kit 1.1.1: the Python canary lands after a module docstring (it was inside it, so those test files looked unable to fail), mutants are planted only in code (never in comments, strings or docstrings), the mutant sample stays the same while the code is unchanged, long runs print progress, and docs may name `FINAL.md` and release-time files.
- Handoff kit 1.2.0: the final pass also checks every public function: it says what it does (comment, docstring or NatSpec), a test calls it, and every function the docs name exists (`final-pass <version> --only functions`).
- Handoff kit 1.2.1: the function check treats a script with no exports (a browser page, a CLI) as all public, and counts Solidity errors, events and modifiers, interface functions and SQL functions as defined when the docs name them.
  release; Freebuff pushes straight to main and the push must parse.
- Shared Claude + Freebuff handoff protocol (kit 1.0.0): `.agents/handoff.mjs`, git hooks in `.githooks/`,
  the ledger `OPEN-WORK.json`, handoff entries under `handoff/log/`, and the release gate
  `node .agents/handoff.mjs release-check <version>` with this repo's gates in `.agents/config.json`.
- `CONTRIBUTING.md`, `RELEASING.md`, `SECURITY.md`, `handoff/README.md`, and section 0 of `AGENTS.md`.
