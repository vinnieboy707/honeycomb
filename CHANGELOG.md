# Changelog

All notable changes to this repository are written here.
The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- Kit 1.0.4: the pre-push hook checks only the commits a push brings, so merging main into a branch no longer blocks the push.

### Added

- Handoff kit 1.1.0: Claude's final pass (tools can break, tests can fail, files do what they say) gates every
  release; Freebuff pushes straight to main and the push must parse.
- Shared Claude + Freebuff handoff protocol (kit 1.0.0): `.agents/handoff.mjs`, git hooks in `.githooks/`,
  the ledger `OPEN-WORK.json`, handoff entries under `handoff/log/`, and the release gate
  `node .agents/handoff.mjs release-check <version>` with this repo's gates in `.agents/config.json`.
- `CONTRIBUTING.md`, `RELEASING.md`, `SECURITY.md`, `handoff/README.md`, and section 0 of `AGENTS.md`.
