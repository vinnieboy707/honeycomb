# COVERAGE_MAP — honeycomb

Owner: Freebuff. Read 2026-12-31 from the live tree. This map lists every exported function,
service, workflow, database schema and app entry point, the test that covers it or the gap,
and the AGENTS.md rule IDs (canonical list R01-R55 in the task root AGENT_RULES.md).

`covered` means a test file references the exported name; `GAP` means no test references it
yet and it is recorded as remaining work. New direct-proof tests for R51 live in
`tests/test_coverage_gaps.py` (17 tests) and `tests/test_policy_vocabulary.py` (5 tests).

## Exported functions

| File | Export | Line | Test coverage |
| --- | --- | --- | --- |
| `honeycomb/audit.py` | `iter_python_files` | 29 | covered |
| `honeycomb/audit.py` | `audit_source` | 59 | covered |
| `honeycomb/audit.py` | `audit_code` | 150 | covered |
| `honeycomb/candles.py` | `sqrt_to_price` | 75 | covered |
| `honeycomb/candles.py` | `find_block` | 81 | covered |
| `honeycomb/cell_log.py` | `env_digest` | 79 | covered |
| `honeycomb/cell_log.py` | `client_from_env` | 493 | GAP |
| `honeycomb/council.py` | `canonical` | 141 | GAP |
| `honeycomb/council.py` | `chain_material` | 156 | GAP |
| `honeycomb/council.py` | `chain_hash` | 162 | covered |
| `honeycomb/council.py` | `votes_needed` | 168 | covered |
| `honeycomb/council.py` | `store_from_env` | 433 | covered |
| `honeycomb/council.py` | `tokens_from_env` | 462 | covered |
| `honeycomb/fees.py` | `validate` | 82 | covered |
| `honeycomb/fees.py` | `money_moved` | 137 | covered |
| `honeycomb/fees.py` | `record` | 169 | covered |
| `honeycomb/fees.py` | `record_from_env` | 181 | covered |
| `honeycomb/geodesic.py` | `haversine` | 43 | covered |
| `honeycomb/geodesic.py` | `vincenty_inverse` | 70 | covered |
| `honeycomb/geodesic.py` | `apparent_angular_size` | 176 | covered |
| `honeycomb/geodesic.py` | `project_pixels` | 193 | covered |
| `honeycomb/geodesic.py` | `geodesic_calculator` | 219 | covered |
| `honeycomb/httpd.py` | `bind_http_server` | 374 | covered |
| `honeycomb/hub.py` | `from_env` | 163 | covered |
| `honeycomb/hub_loop.py` | `is_money` | 86 | covered |
| `honeycomb/hub_loop.py` | `plan` | 113 | covered |
| `honeycomb/hub_loop.py` | `run` | 194 | covered |
| `honeycomb/hub_loop.py` | `main_run` | 360 | covered |
| `honeycomb/hunt.py` | `trade_hash` | 110 | covered |
| `honeycomb/loop.py` | `cell_name` | 98 | covered |
| `honeycomb/loop.py` | `age_seconds` | 120 | covered |
| `honeycomb/loop.py` | `decide` | 128 | covered |
| `honeycomb/maintenance.py` | `check` | 83 | covered |
| `honeycomb/pace.py` | `kind_of` | 56 | covered |
| `honeycomb/prices.py` | `remember` | 120 | covered |
| `honeycomb/prices.py` | `cached` | 129 | covered |
| `honeycomb/prices.py` | `clear_cache` | 142 | covered |
| `honeycomb/prices.py` | `read_dexscreener` | 238 | covered |
| `honeycomb/prices.py` | `read_geckoterminal` | 249 | covered |
| `honeycomb/prices.py` | `read_defillama` | 255 | covered |
| `honeycomb/prices.py` | `load_sources` | 268 | covered |
| `honeycomb/prices.py` | `two_source_price` | 322 | covered |
| `honeycomb/rotate.py` | `top_gainers` | 314 | covered |
| `honeycomb/rotate.py` | `break_even` | 327 | covered |
| `honeycomb/rotate.py` | `compare` | 374 | covered |
| `honeycomb/rotate.py` | `compare_window` | 416 | covered |
| `honeycomb/router.py` | `parse_intent` | 96 | covered |
| `honeycomb/router.py` | `build_plan` | 451 | covered |
| `honeycomb/scanner.py` | `scan_directory` | 39 | covered |
| `honeycomb/secrets.py` | `load_cell_roles` | 125 | covered |
| `honeycomb/secrets.py` | `client_from_env` | 387 | GAP |
| `honeycomb/ui.py` | `render_ui` | 259 | covered |
| `honeycomb/updater.py` | `perform_system_update` | 44 | GAP |
| `honeycomb/vault.py` | `utc_now_iso` | 64 | covered |
| `scripts/_harness.py` | `free_port` | 18 | covered |
| `scripts/_harness.py` | `free_port_pair` | 26 | GAP |
| `scripts/_harness.py` | `post_json` | 98 | GAP |
| `scripts/accuracy.py` | `find_root` | 40 | GAP |
| `scripts/accuracy.py` | `load_params` | 53 | covered |
| `scripts/accuracy.py` | `validate_measurement` | 217 | covered |
| `scripts/accuracy.py` | `money_claim` | 240 | covered |
| `scripts/accuracy.py` | `send_step` | 263 | covered |
| `scripts/archive_done.py` | `group_files` | 39 | GAP |
| `scripts/build_candles.py` | `stamp` | 45 | covered |
| `scripts/build_candles.py` | `hours` | 56 | covered |
| `scripts/build_candles.py` | `kwargs_interval` | 109 | GAP |
| `scripts/check_actions.py` | `runs` | 39 | covered |
| `scripts/check_actions.py` | `verdict` | 57 | GAP |
| `scripts/check_agent_rules.py` | `fail` | 53 | covered |
| `scripts/check_agent_rules.py` | `read` | 57 | covered |
| `scripts/check_agent_rules.py` | `line_of` | 62 | GAP |
| `scripts/check_agent_rules.py` | `exists` | 66 | covered |
| `scripts/check_agent_rules.py` | `agent_files` | 70 | GAP |
| `scripts/check_agent_rules.py` | `digest` | 155 | covered |
| `scripts/check_checkpoints.py` | `load_manifest` | 60 | GAP |
| `scripts/check_checkpoints.py` | `referenced_paths` | 77 | GAP |
| `scripts/check_checkpoints.py` | `missing_code` | 94 | GAP |
| `scripts/check_checkpoints.py` | `load_config` | 103 | GAP |
| `scripts/check_checkpoints.py` | `run_row` | 126 | covered |
| `scripts/check_checkpoints.py` | `run_all` | 223 | covered |
| `scripts/check_governance.py` | `read` | 65 | covered |
| `scripts/check_governance.py` | `table_rows` | 70 | GAP |
| `scripts/check_governance.py` | `check_vocabulary` | 82 | GAP |
| `scripts/check_governance.py` | `check_banned` | 109 | GAP |
| `scripts/check_governance.py` | `check_sessions` | 123 | GAP |
| `scripts/check_governance.py` | `check_components` | 191 | GAP |
| `scripts/check_queue.py` | `cells_are_valid` | 41 | GAP |
| `scripts/check_queue.py` | `default_path` | 47 | GAP |
| `scripts/check_queue.py` | `read_rows` | 52 | GAP |
| `scripts/check_queue.py` | `archived_rows` | 85 | GAP |
| `scripts/check_queue.py` | `normal_ask` | 110 | GAP |
| `scripts/check_queue.py` | `check` | 115 | covered |
| `scripts/check_queue.py` | `summarise` | 203 | GAP |
| `scripts/check_queue.py` | `stale_documents` | 211 | GAP |
| `scripts/check_rules.py` | `load` | 34 | covered |
| `scripts/check_rules.py` | `test_exists` | 44 | GAP |
| `scripts/check_rules.py` | `check` | 61 | covered |
| `scripts/check_solana_archive.py` | `check_claims` | 161 | covered |
| `scripts/check_solana_archive.py` | `check_index` | 244 | covered |
| `scripts/check_solana_archive.py` | `check` | 293 | covered |
| `scripts/conformance_check.py` | `exists` | 40 | covered |
| `scripts/conformance_check.py` | `read` | 44 | covered |
| `scripts/conformance_check.py` | `tracked` | 49 | covered |
| `scripts/conformance_check.py` | `scan_empty_catch` | 54 | GAP |
| `scripts/conformance_check.py` | `check` | 79 | covered |
| `scripts/dispatch_trade.py` | `now_iso` | 92 | covered |
| `scripts/dispatch_trade.py` | `write_row` | 96 | covered |
| `scripts/dispatch_trade.py` | `write_ledger` | 108 | covered |
| `scripts/dispatch_trade.py` | `record_fee` | 143 | covered |
| `scripts/dispatch_trade.py` | `build_vp` | 169 | GAP |
| `scripts/dispatch_trade.py` | `decide` | 176 | covered |
| `scripts/fee_consistency.py` | `check` | 56 | covered |
| `scripts/fee_consistency.py` | `rows_from` | 99 | GAP |
| `scripts/fee_consistency.py` | `rows_from_fixture` | 110 | GAP |
| `scripts/fetch_repo_files.py` | `blob_sha` | 55 | GAP |
| `scripts/fetch_repo_files.py` | `fetch` | 61 | covered |
| `scripts/fetch_repo_files.py` | `load` | 69 | covered |
| `scripts/fetch_repo_files.py` | `run` | 80 | covered |
| `scripts/gate_sheet.py` | `refusals` | 49 | covered |
| `scripts/github_check.py` | `sha256_bytes` | 55 | GAP |
| `scripts/github_check.py` | `sha256_file` | 59 | GAP |
| `scripts/github_check.py` | `require_token` | 64 | covered |
| `scripts/github_check.py` | `contents_path` | 107 | GAP |
| `scripts/github_check.py` | `read_remote` | 111 | GAP |
| `scripts/github_check.py` | `push` | 128 | covered |
| `scripts/github_check.py` | `verify` | 155 | covered |
| `scripts/github_check.py` | `tree` | 173 | covered |
| `scripts/load_config.py` | `canon` | 53 | covered |
| `scripts/load_config.py` | `row_hash` | 57 | covered |
| `scripts/load_config.py` | `load_queue` | 61 | GAP |
| `scripts/load_config.py` | `load_cells` | 88 | GAP |
| `scripts/load_config.py` | `with_hash` | 119 | GAP |
| `scripts/load_config.py` | `write_payloads` | 125 | GAP |
| `scripts/load_config.py` | `require_token` | 138 | covered |
| `scripts/load_config.py` | `sql_literal` | 144 | GAP |
| `scripts/load_config.py` | `load` | 148 | covered |
| `scripts/load_config.py` | `verify` | 178 | covered |
| `scripts/merge_gate.py` | `run` | 75 | covered |
| `scripts/merge_gate.py` | `check_lines` | 83 | covered |
| `scripts/merge_gate.py` | `tree_line` | 92 | covered |
| `scripts/merge_gate.py` | `merge_line` | 103 | covered |
| `scripts/merge_gate.py` | `gate` | 118 | covered |
| `scripts/merge_gate.py` | `exit_code` | 123 | covered |
| `scripts/mutation_proof.py` | `digest` | 222 | covered |
| `scripts/mutation_proof.py` | `copy_tree` | 227 | GAP |
| `scripts/mutation_proof.py` | `run_test` | 232 | GAP |
| `scripts/mutation_proof.py` | `evidence_line` | 242 | GAP |
| `scripts/mutation_proof.py` | `baseline` | 256 | covered |
| `scripts/mutation_proof.py` | `prove` | 264 | covered |
| `scripts/mutation_proof.py` | `render` | 306 | covered |
| `scripts/mutation_proof.py` | `write_doc` | 333 | GAP |
| `scripts/mutation_proof.py` | `git_commit` | 345 | GAP |
| `scripts/normalize_data.py` | `canon` | 33 | covered |
| `scripts/normalize_data.py` | `row_hash` | 37 | covered |
| `scripts/normalize_data.py` | `plain` | 41 | covered |
| `scripts/normalize_data.py` | `wrap` | 45 | covered |
| `scripts/normalize_data.py` | `clean_row` | 64 | covered |
| `scripts/normalize_data.py` | `read` | 74 | covered |
| `scripts/normalize_data.py` | `write` | 79 | covered |
| `scripts/normalize_data.py` | `files` | 86 | covered |
| `scripts/normalize_data.py` | `normalize_file` | 93 | GAP |
| `scripts/price_bound.py` | `load` | 39 | covered |
| `scripts/price_bound.py` | `spread_bps` | 66 | covered |
| `scripts/price_bound.py` | `percentile` | 83 | covered |
| `scripts/price_bound.py` | `measure` | 92 | covered |
| `scripts/price_sample.py` | `route_tokens` | 60 | covered |
| `scripts/price_sample.py` | `fetch_flash` | 82 | covered |
| `scripts/price_sample.py` | `read_one` | 105 | GAP |
| `scripts/price_sample.py` | `sample` | 121 | covered |
| `scripts/push_tree.py` | `classify` | 75 | covered |
| `scripts/push_tree.py` | `probe` | 112 | covered |
| `scripts/push_tree.py` | `scan` | 130 | covered |
| `scripts/push_tree.py` | `pick_token` | 151 | covered |
| `scripts/push_tree.py` | `push` | 161 | covered |
| `scripts/push_tree.py` | `report` | 174 | covered |
| `scripts/push_tree.py` | `load_connections` | 188 | covered |
| `scripts/push_tree.py` | `connection_lines` | 200 | covered |
| `scripts/push_tree.py` | `report_connections` | 218 | GAP |
| `scripts/push_tree.py` | `parse_iso` | 226 | covered |
| `scripts/push_tree.py` | `api_pushed_at` | 242 | covered |
| `scripts/push_tree.py` | `remote_latest_push` | 263 | covered |
| `scripts/push_tree.py` | `now_iso` | 298 | covered |
| `scripts/push_tree.py` | `write_record` | 303 | GAP |
| `scripts/push_tree.py` | `refresh_record` | 317 | covered |
| `scripts/push_tree.py` | `touch_record` | 344 | covered |
| `scripts/push_tree.py` | `staleness` | 357 | covered |
| `scripts/readiness.py` | `check_secrets` | 94 | covered |
| `scripts/readiness.py` | `probe` | 112 | covered |
| `scripts/readiness.py` | `check_reachable` | 133 | covered |
| `scripts/readiness.py` | `check_vote_gate` | 158 | covered |
| `scripts/readiness.py` | `check_trade_majority` | 176 | covered |
| `scripts/readiness.py` | `check_fee_gate` | 193 | covered |
| `scripts/readiness.py` | `check_executor_guards` | 231 | GAP |
| `scripts/readiness.py` | `live_rpc_names` | 258 | GAP |
| `scripts/readiness.py` | `check_fee_path` | 285 | covered |
| `scripts/readiness.py` | `check_fee_consistency` | 331 | covered |
| `scripts/readiness.py` | `check_push` | 350 | covered |
| `scripts/readiness.py` | `hash_fields` | 410 | covered |
| `scripts/readiness.py` | `check_intents_schema` | 419 | covered |
| `scripts/readiness.py` | `run_command` | 450 | GAP |
| `scripts/readiness.py` | `check_queue` | 459 | covered |
| `scripts/readiness.py` | `check_checkpoints` | 467 | covered |
| `scripts/readiness.py` | `check_suite` | 476 | GAP |
| `scripts/readiness.py` | `check_drift_doc` | 490 | covered |
| `scripts/readiness.py` | `lines` | 512 | covered |
| `scripts/readiness.py` | `exit_code` | 536 | covered |
| `scripts/readiness.py` | `not_ready` | 540 | covered |
| `scripts/render_docs.py` | `inline` | 58 | GAP |
| `scripts/render_docs.py` | `unescape` | 70 | GAP |
| `scripts/render_docs.py` | `sha256_file` | 77 | GAP |
| `scripts/render_docs.py` | `group_for` | 82 | GAP |
| `scripts/render_docs.py` | `parse_queue` | 95 | GAP |
| `scripts/render_docs.py` | `pack` | 115 | GAP |
| `scripts/render_docs.py` | `write_json` | 135 | GAP |
| `scripts/render_docs.py` | `split_queue` | 143 | GAP |
| `scripts/render_docs.py` | `split_council` | 177 | GAP |
| `scripts/render_docs.py` | `load_group` | 208 | GAP |
| `scripts/render_docs.py` | `load_cells` | 213 | GAP |
| `scripts/render_docs.py` | `load_scalar` | 224 | GAP |
| `scripts/render_docs.py` | `render_queue` | 232 | GAP |
| `scripts/render_docs.py` | `render_cell_block` | 283 | GAP |
| `scripts/render_docs.py` | `render_council` | 311 | GAP |
| `scripts/render_docs.py` | `render` | 320 | covered |
| `scripts/render_docs.py` | `check` | 331 | covered |
| `scripts/render_docs.py` | `rendered` | 357 | GAP |
| `scripts/render_docs.py` | `check_stale` | 365 | GAP |
| `scripts/rotate_report.py` | `money` | 46 | covered |
| `scripts/rotate_report.py` | `load` | 50 | covered |
| `scripts/supabase_audit.py` | `gate_before_write` | 135 | covered |
| `scripts/supabase_audit.py` | `classify` | 144 | covered |
| `scripts/supabase_audit.py` | `snapshot` | 152 | covered |
| `scripts/supabase_audit.py` | `audit` | 185 | covered |
| `scripts/supabase_audit.py` | `counts` | 240 | covered |
| `scripts/supabase_audit.py` | `summary` | 256 | covered |
| `scripts/supabase_audit.py` | `gated_list` | 274 | covered |
| `scripts/supabase_migrate.py` | `sha256_file` | 73 | GAP |
| `scripts/supabase_migrate.py` | `migrations` | 81 | covered |
| `scripts/supabase_migrate.py` | `project_ref` | 184 | covered |
| `scripts/supabase_migrate.py` | `access_token` | 197 | covered |
| `scripts/supabase_migrate.py` | `runner_from` | 215 | covered |
| `scripts/supabase_migrate.py` | `applied_rows` | 237 | covered |
| `scripts/supabase_migrate.py` | `check` | 246 | covered |
| `scripts/supabase_migrate.py` | `apply` | 269 | covered |
| `scripts/supabase_migrate.py` | `record` | 322 | covered |
| `scripts/system_map.py` | `read_solana` | 80 | GAP |
| `scripts/system_map.py` | `read_jito` | 98 | GAP |
| `scripts/system_map.py` | `read_jupiter` | 110 | GAP |
| `scripts/system_map.py` | `read_base` | 122 | GAP |
| `scripts/system_map.py` | `read_queue` | 143 | GAP |
| `scripts/system_map.py` | `read_drift` | 181 | GAP |
| `scripts/system_map.py` | `read_audit` | 197 | GAP |
| `scripts/system_map.py` | `read_catalog` | 214 | GAP |
| `scripts/system_map.py` | `read_archive` | 227 | GAP |
| `scripts/system_map.py` | `read_gates` | 240 | GAP |

## Services

| Service | File | Test | Rule |
| --- | --- | --- | --- |
| Loop timer/service | `systemd/honeycomb-loop@.service`, `systemd/honeycomb-loop@.timer` | `tests/test_systemd_units.py` | R43 met |
| Maintenance timer/service | `systemd/honeycomb-maintenance@.service`, `.timer` | `tests/test_systemd_units.py` | R43 met |
| HTTP transport / MCP / chat / UI | `honeycomb/app.py`, `honeycomb/httpd.py`, `honeycomb/mcp.py`, `honeycomb/ui.py` | `tests/test_honeycomb.py`, `tests/test_hub_http.py`, `tests/test_coverage_gaps.py` | R51 covered |
| Docker image | `Dockerfile` | none (no test) | GAP |

## Workflows

| Workflow | File | Gate | Status |
| --- | --- | --- | --- |
| Verify | `.github/workflows/verify.yml` | `scripts/merge_gate.py` locally; CI has no runner (Q-045) | documented, not gated by CI |

## Database schemas

| Schema file | Tables / role | Test | Status |
| --- | --- | --- | --- |
| `supabase/sql/000_migrations.sql` | migration ledger | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/cell_log.sql` | public.cell_log | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/contract.sql` | contract tables | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/council_vote.sql` | council vote function/chain | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/fee_ledger_door.sql` | fee_ledger door | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/grants_before.sql` | grants before apply | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/project_loop.sql` | project loop | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/queue.sql` | queue rows | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/secrets.sql` | cell_secret_cells and cell_secret_get() | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |
| `supabase/sql/secrets_seed.sql` | secret seed | `tests/test_supabase_tools.py`, `tests/test_migrate_http.py` | covered |

## App entry points

| Entry point | File | Test | Status |
| --- | --- | --- | --- |
| MCP/HTTP server app | `honeycomb/app.py` | tests/test_honeycomb.py |
| Terminal launcher | `pickle_rick_terminal.py` | GAP (main only, interactive) |
| Loop runner | `honeycomb/loop.py (`main`)` | tests/test_loop.py |
| Maintenance runner | `honeycomb/maintenance.py (`main`)` | tests/test_maintenance via merge gate |
| Hub loop | `honeycomb/hub_loop.py (`main_run`)` | tests/test_hub_loop.py |
| Candles builder script | `scripts/build_candles.py (`main`)` | GAP |
| Supabase migrate CLI | `scripts/supabase_migrate.py (`main`)` | tests/test_migrate_http.py |
| Merge gate gate | `scripts/merge_gate.py (`main`)` | tests/test_merge_gate.py |
| Agent rules guard | `scripts/check_agent_rules.py (`main`)` | tests/test_agent_rules_wiring.py |
| Rule-tests guard | `scripts/check-rule-tests.mjs` | run by merge gate step 9 |
| Conformance check | `scripts/conformance_check.py (`main`)` | tests/test_conformance.py |

## AGENTS.md rules

| Rule | Status in this repo | Proof |
| --- | --- | --- |
| R01 handoff note, no --no-verify | met | `.agents/test/handoff.test.mjs` |
| R02 claim before work, double claim refused | met | `.agents/test/handoff.test.mjs` |
| R03 wrapup ALL CHECKS PASS | met | `.agents/handoff.mjs` + handoff test |
| R04 completeness | N/A | no completion-report checker here |
| R05 release final-pass | met | `.agents/handoff.mjs` release-check |
| R06 R1 money-safe-coding | met | `docs/skills/R1-money-safe-coding.md`, `tests/test_rule_guards.py`, `tests/test_secrets.py`; no signing code |
| R07 R3 keeper health | N/A | not the keeper |
| R08 R2 honeycomb-ops | met | `docs/skills/R2-honeycomb-ops.md`, `tests/test_council.py`, `tests/test_money_moved.py` |
| R09 R4 measured-edge | met | `docs/skills/R4-measured-edge.md`, `tests/test_price_bound.py`, `tests/test_price_sample.py` |
| R10 R7 profit-and-positions | met | `docs/skills/R7-profit-and-positions.md`, `tests/test_money_moved.py` |
| R11-R15 keeper contract/send rules | N/A | live in aave-keeper-base |
| R16 one gate command | met | `scripts/merge_gate.py` |
| R17-R21 root standards/boards/model/API | N/A | not carried here |
| R22 connected apps read-only | met | `scripts/scan_secrets.py` |
| R23-R24 TS strict rules | N/A | Python repo |
| R25 no silent empty catch | met | conformance scan (commented cleanups only) |
| R26 no secret in tracked files | met | `scripts/scan_secrets.py` exit 0 |
| R27-R28 machine tags/pickup | N/A | no phone command docs here |
| R29 DRY_RUN default, no signing | met | no signing code in tree |
| R30 policy limits with tests | met | `config/policy_rules.json`, `tests/test_check_rules.py`, `tests/test_policy_vocabulary.py` |
| R31 generated blocks | met | `tests/test_doc_agreement.py` |
| R32 evidence before claim | met | this map and the red/green conformance proof |
| R33 resolve loop | N/A | process rule, proven in commit report |
| R34-R37 strict-standard gates | N/A | not present in this repo |
| R38-R42 active listening/runner | N/A | not the keeper |
| R43 host supervision units | met | `systemd/` + `tests/test_systemd_units.py` |
| R44 fire guardrails | N/A | keeper-only |
| R45 no tx.origin/selfdestruct | met | conformance scan clean |
| R46-R49 root-file/layout rules | N/A | no layout allowlist or package.json here |
| R47 docs linked from README or docs/INDEX.md | met after this change | `docs/INDEX.md` linked from README |
| R50 runtime output not committed | met | git ls-files clean |
| R51 coverage map | met | this file |
| R52 vocabulary and policy tests | met | `tests/test_policy_vocabulary.py` |
| R53 conformance check | met | `scripts/conformance_check.py`, `tests/test_conformance.py` |
| R54 check:all command | met | `check_all.sh` |
| R55 README purpose header | met | README unchanged from the other chat's header |

## Remaining work

- 85 script and helper exports still have no direct test (listed as GAP above); they are helper-level
  and are exercised indirectly by their CLI tests where noted.
- `Dockerfile` and `pickle_rick_terminal.py`, `scripts/build_candles.py` entry points have no executable test.
- CI workflow cannot run on this account (billing lock, Q-045); the local gate is the evidence.
