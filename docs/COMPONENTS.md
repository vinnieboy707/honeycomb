# COMPONENTS — every surface, end to end

One row per component that exists, or that must exist and does not. No surface
is left out on purpose. If a row is missing, the sweep in S-04 is not done.

- Owner of this file: `CELL COMPLIANCE`.
- Checked by: `CELL WATCH` (one pass, one report to `CELL VP`).
- Enforced by: `python3 scripts/check_governance.py`

## The three status words

| Status | Means |
| --- | --- |
| `complete` | Deployed, answered one real request from outside the process, carries a date and evidence, and had its full check run on the current code and exit 0 with every test passed and strict lint, strict TypeScript and strict Python clean (each where the project uses it). A check not run, skipped or not exiting 0 means not complete. |
| `partial` | The artifact exists, but no outside check was made, or one surface is missing. |
| `absent` | It does not exist, and a session owns it. |

**Read this first.** Every `partial` below means one thing: the file exists on
`main`, and this session did not call it from outside. I did not test the
worker, the edge function, the HTTP server or the container from here. Do not
read `partial` as working.

## Surface 1 — SQL schema

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-001 | Secrets schema | `supabase/sql/secrets.sql` | `CELL CORE-SECRETS` | Read back: 4 tables, RLS on, 0 table grants to anon | `complete` 2026-12-12 |
| C-002 | Secrets inventory | `supabase/sql/secrets_seed.sql` | `CELL CORE-SECRETS` | `select count(*) from secret_gaps` returns the declared rows | `complete` 2026-12-12 |
| C-003 | Log table | `supabase/sql/cell_log.sql` | `CELL LOGS` | Read back: 1 table, 3 triggers, 5 indexes; `bad_token` from both doors | `complete` 2026-12-12 |
| C-004 | Relay policy rules | `relay-worker/supabase/sql/policy_rules.sql` | `CELL COMPLIANCE` | Table present and readable in the project | `partial` — applied state not checked this session |
| C-005 | Relay devices | `relay-worker/supabase/sql/devices.sql` | `CELL COMPLIANCE` | Table present and readable | `partial` — applied state not checked this session |

## Surface 2 — Edge functions

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-006 | `relay-agent` | `relay-worker/supabase/functions/relay-agent/index.ts` | `CELL SUPABASE` | One real POST, then read the row it wrote | `partial` — no live call this session |
| C-007 | Agent allowlist | same file | `CELL SUPABASE` | The five tables it may write, listed and checked | `partial` |
| C-008 | VP report sink | new function or a row in `cell_log` | `CELL VP` | `VP-REPORT` row lands and reads back | `absent` — S-01 |

## Surface 3 — Worker (Cloudflare)

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-009 | Relay routes | `relay-worker/src/index.js` | `CELL GATEWAY` | 12 endpoints: `GET /health`, `POST /note`, `/reply`, `/alert`, `/heartbeat`, `GET /notes`, `/latest`, `/stats`, `GET /`, `POST /ai`, `/embed`, `GET /ai/models` | `partial` — no live call this session |
| C-010 | KV binding `RELAY` | `relay-worker/wrangler.toml` | `CELL GATEWAY` | One write, one read back | `partial` |
| C-011 | AI binding | `relay-worker/wrangler.toml` | `CELL GATEWAY` | `POST /ai` returns a model answer | `partial` |
| C-012 | Cron `*/5 * * * *` | `relay-worker/wrangler.toml` | `CELL MAINT` | Watchdog row exists for the last five minutes | `partial` |
| C-013 | Cron `17 15 * * *` | `relay-worker/wrangler.toml` | `CELL MAINT` | Day record exists for today | `partial` |

## Surface 4 — HTTP API (honeycomb)

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-014 | The nine routes | `honeycomb/httpd.py` | `CELL GATEWAY` | `/`, `/ui`, `/index.html`, `/health`, `/manifest`, `/sse`, `/mcp`, `/chat`, `/messages` each answer | `partial` — no live call this session |
| C-015 | MCP tools | `honeycomb/mcp.py` | `CELL GATEWAY` | 13 tools listed and one called | `partial` |
| C-016 | Chat intents | `honeycomb/router.py` | `CELL GATEWAY` | 15 intents; anything else returns 422 | `partial` |
| C-017 | Rate limit | `honeycomb/ratelimit.py` | `CELL GATEWAY` | A flood is refused | `partial` |
| C-018 | UI | `honeycomb/ui.py` | `CELL GATEWAY` | Page loads and one tool call works | `partial` |

## Surface 5 — Data

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-019 | SQLite vault | `honeycomb/vault.py` | `CELL VAULT` | 4 tables, WAL on, one write and one read | `partial` |
| C-020 | Secret store | Supabase Vault via `cell_secrets` | `CELL CORE-SECRETS` | One allowed read returns a value | `absent` until S-09 — 0 values today |
| C-021 | Log table rows | `public.cell_log` | `CELL LOGS` | One real row from one real run | `absent` — 0 rows today |

## Surface 6 — Webhooks and outbound

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-022 | Inbound webhook receiver | none | `CELL VP` | A signed POST lands as one log row | `absent` — S-01 |
| C-023 | Alert to the phone | `POST /alert`, ntfy topic | `CELL VP` | One alert arrives | `partial` |
| C-024 | GitHub event hook | none | `CELL GITHUB` | A push event is recorded | `absent` — S-03 |

## Surface 7 — CI and GitHub

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-025 | Relay checks | `.github/workflows/relay.yml` | `CELL GITHUB` | One run on a real push, conclusion on record | `partial` — no run checked this session |
| C-026 | Python checks | `.github/workflows/verify.yml` | `CELL GITHUB` | One run, and it fails on a broken test | `absent` — added in S-05 |
| C-027 | Deploy workflow | none | `CELL DEPLOY` | A tagged release deploys and is checked | `absent` — S-13 |
| C-028 | Branch protection | repo settings | `CELL GITHUB` | A direct push by a second account is refused | `absent` — S-03 |

## Surface 8 — Deploy artifacts

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-029 | Image | `Dockerfile` | `CELL DEPLOY` | Image builds and runs, `/health` answers | `partial` |
| C-030 | Compose | `docker-compose.yml` | `CELL DEPLOY` | `up`, then `/health` answers | `partial` |
| C-031 | Proxy | `nginx.conf` | `CELL DEPLOY` | `/health` and `/sse` through the proxy | `partial` |
| C-032 | Unit | `systemd/honeycomb.service` | `CELL DEPLOY` | Service starts and survives a restart | `partial` |
| C-033 | Installer | `install.sh` | `CELL DEPLOY` | Fresh run on a clean box reaches `/health` | `partial` |
| C-034 | Deploy script | `deploy_production.sh` | `CELL DEPLOY` | One run, logged, reversible | `partial` |

## Surface 9 — Live and mainnet-class (do not touch)

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-035 | Base contract `0xb157626af1afc4438222895540fad665d97c807d` | chain | `CELL BASE-EXEC` | Read-only state call | `live` — mainnet-class, no change allowed |
| C-036 | Base keeper | `vinnieboy707/aave-keeper-base` | `CELL BASE-EXEC` | Its own `npm run verify` | `live` — mainnet-class, no change allowed |

## Surface 10 — Docs, config, checks

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-037 | Cell spec | `docs/COUNCIL.md` | `CELL COUNCIL` | Read and diff against `config/council.json` | `partial` — new cells are in §16 only |
| C-038 | Queue | `docs/QUEUE.md` | `CELL MAINT` | `python3 scripts/check_queue.py` | `complete` 2026-12-12 |
| C-039 | Vocabulary | `docs/VOCABULARY.md` | `CELL COMPLIANCE` | `check_governance.py` | `complete` 2026-12-12 |
| C-040 | Sessions | `docs/SESSIONS.md` | `CELL VP` | `check_governance.py` | `complete` 2026-12-12 |
| C-041 | Council data | `config/council.json` | `CELL REGISTRY` | Loads as JSON, 41 cells after §16 | `partial` — 37 rows today |
| C-042 | MCP manifest | `config/honeycomb_mcp_manifest.json` | `CELL MANIFEST` | 37 rows, every package checked | `partial` |
| C-043 | Canon | `canon/*.md` | `CELL RESEARCH` | Hash recorded per document | `partial` |

## Surface 11 — Tests and checks

| ID | Component | Path | Owner cell | Verify | Status |
| --- | --- | --- | --- | --- | --- |
| C-044 | Honeycomb tests | `tests/test_honeycomb.py` | `CELL MAINT` | The suite runs | `partial` — not run this session |
| C-045 | Secret tests | `tests/test_secrets.py` | `CELL CORE-SECRETS` | 21 tests pass | `complete` 2026-12-12 |
| C-046 | Log tests | `tests/test_cell_log.py` | `CELL LOGS` | 35 tests pass | `complete` 2026-12-12 |
| C-047 | Relay tests | `relay-worker/test/*.mjs` | `CELL GATEWAY` | 3 files pass on node | `partial` |
| C-048 | Queue check | `scripts/check_queue.py` | `CELL MAINT` | Fails on four broken copies | `complete` 2026-12-12 |
| C-049 | Governance check | `scripts/check_governance.py` | `CELL COMPLIANCE` | Fails on a banned phrase and a missing gate | `complete` 2026-12-12 |

## The deployment order, with timing

**No time in this table was measured.** Each is an estimate, and it is labelled
as one. S-13 replaces every estimate with a measured number from a timed run.

| Step | Order | Action | Artifact | Time (estimate) | Gate before it | Rollback |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 1 | Run every test and check locally | — | 1 min | none | none |
| 2 | 2 | Apply SQL in order: secrets, seed, cell_log, policy, devices | `supabase/sql/*` | 5 min | S-02 gate | The old objects stay; a new object is additive |
| 3 | 3 | Deploy the edge function | `relay-agent` | 5 min | a green function test | redeploy the previous version |
| 4 | 4 | Deploy the worker | `relay-worker` | 5 min | relay checks green | `wrangler rollback` |
| 5 | 5 | Build the image | `Dockerfile` | 10 min | build exits 0 | keep the previous tag |
| 6 | 6 | Start compose, check `/health` | `docker-compose.yml` | 3 min | image tag recorded | `compose down`, start the old tag |
| 7 | 7 | Put the proxy in front | `nginx.conf` | 5 min | `/health` and `/sse` answer | restore the previous config |
| 8 | 8 | Install the unit | `systemd/honeycomb-rotate-snapshot@.service` | 2 min | service survives a restart | `systemctl disable` |
| 9 | 9 | Start the maintenance loop | `systemd/honeycomb-maintenance@.timer` | 2 min | first `check` row lands | stop the timer |
| 10 | 10 | Outside check, all surfaces | `CELL WATCH` | 5 min | every row `complete` | step 7 rollback |

Total, estimated: **about 45 minutes** of wall time, with no downtime window
before step 6. Step 6 is the first step that can drop a live surface, and it is
mainnet-class. It cannot run without a letter from Chenzo.

## What "no component left out" is checked against

1. Every path in the repository tree appears in a row above, or in a written
   exclusion list.
2. Every row has an owner cell and a verify command.
3. Every surface class has at least one red case: SQL, edge function, worker,
   HTTP route, cron, CI, container.
