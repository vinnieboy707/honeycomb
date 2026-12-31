# honeycomb

> **Purpose (plain words):** The core Honeycomb system: a council of cells that watches chains and venues, checks trading rules, keeps a tamper-evident audit log, and runs scheduled loops on the owner's server. It reads chain data and does not hold wallet keys.
>
> **Status, verified 2026-12-31:** **NOT READY (partial).** The unit test suite passes (`python3 -X dev -W error -m unittest discover -s tests` exit 0), but this repo's own `READINESS.md` scores it 36/100 with open security, operations and CI gaps, and its GitHub `verify` workflow is red. There is no public deployment.
> **Needs:** work through the open items in `READINESS.md`, then get the CI workflow to pass. Kept out of the USB "works" folder.
> **USB page:** https://vinnieboy707.github.io/chronos-docs/usb/out/INDEX.html

## How to use (beginner)

1. You need Python 3.12. No packages to install.
2. In this folder, run the tests: `python3 -m unittest discover -s tests -q`. It must print `OK` and exit 0.
3. To run the rule checks, use `python3 scripts/check_rules.py` and `python3 scripts/check_governance.py`.
4. For the full operating rules read `AGENTS.md` first. For the live server that exposes Honeycomb over HTTP and MCP, see the sibling repository `honeycomb-mcp-server`.

## What is here

- `honeycomb/` — the Python modules (council, ledger, queue, vault, scanner support).
- `scripts/` — checkers and maintenance tools.
- `tests/` — the 683-test offline suite.
- `docs/` — the council rules, sessions, queue and vocabulary.
- `canon/` — the source canon documents.

## What is here

- `honeycomb/` — the Python modules (council, ledger, queue, vault, scanner support).
- `scripts/` — checkers and maintenance tools.
- `tests/` — the 683-test offline suite.
- `docs/` — the council rules, sessions, queue and vocabulary.
- `canon/` — the source canon documents.
## Docs index

Every document under `docs/` is listed in [docs/INDEX.md](docs/INDEX.md).
