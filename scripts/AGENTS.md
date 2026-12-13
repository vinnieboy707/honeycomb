# Agent rules — scripts/ (dispatch and fee checks)

TRIGGER: you are about to edit `scripts/dispatch_trade.py`,
`scripts/fee_consistency.py` or `scripts/readiness.py`; or run a command that
reads a passed proposal and calls `may_execute`. Read R1 and R2 in full below.

## R1 — money-safe-coding

- No code that signs a transaction or moves funds ships without the bank-level checks: chain id, checksummed address, amount, destination, sender balance, gas, nonce, and a proven refusal path. Prove the refusal with a test, not with a comment.
- Never take a private key, seed or API secret in chat. Secrets live on the operator's device or in Supabase `public.cell_secret_cells`. Keys are never printed, never committed.
- Every terminal command for Chenzo is ONE line, copy-paste ready. No heredocs, no backslash continuations, no `!`. Termux garbles multi-line pastes.
- Phone Termux is the main device. If a paste is garbled, give the vdizzle (Linux) form.
- Stop conditions that must refuse instead of continue: chain id mismatch, unknown token mapping, missing allowance for the flash loan, stale quote, gas above the ceiling, balance below the amount plus gas, vote not passed.
- Money moves, contract changes, cap raises and floor cuts wait for Chenzo. The one exception is a trade that passed its vote, has good numbers, and has gas plus a fresh quote.

The dispatch is the caller between the council and VP. It refuses with a named
code and sends nothing. Its current codes: `chain_not_enabled`,
`no_trade_record`, `no_price`, `price_unverified`, `no_fee_estimate`,
`price_moved`, `too_old`, `fee_write_failed`. Keep every one of them. Do not add
a path that continues past a refusal.

## R2 — honeycomb-ops

- Honeycomb reads state, scores, votes, then refuses or dispatches. Only the money-path contract writes on-chain, and only after a passing vote.
- Vote rules: a trade needs a majority of voting cells, and the VP cell then asks the gate as the caller, not as a voter; a code change needs 75% of all bots; each cell defines its own verification checkpoint.
- Ledger: Supabase `cgahfflzotplqsanetbb`. Tables: `chain_trade_intents` has no `id` column (it uses `proposal_id`, `state`, `route`, `amount_usd`, `written_at`); `council_proposals` orders by `ts` and has no `created_at`; also `council_votes`, `fee_ledger`, `cell_secret_cells`.
- Real news is only one of three: a new intent row, an intent leaving `proposed`, or a new `fee_ledger` row. Say plainly whether money moved: `sent` plus a fee row is yes; anything else is no.
- Read-only until numbers prove a route pays after all fees.

Never a column that does not exist: read `supabase/sql/` first. Never "activity"
from an empty read. Never a profit claim from an intent row; only a fill counts.

## Local paths

- Price sample and bound: `scripts/price_sample.py` writes one JSON line per
  token and source (a 429 is an error line, not a missing round) and
  `scripts/price_bound.py` prints the per-token p50/p95/max and a recommended
  bound. The second only recommends: a bound change is made by hand, with the
  measurement pasted beside it. See `docs/PRICE-BOUND.md`.
- Price: the money path needs two independent sources, in `honeycomb/prices.py`
  and `config/price_sources.json`. Three are named and two must answer and
  agree; the first agreeing source sets the price the hash uses, and the others
  can only refuse. A gap above `MAX_DIVERGENCE_BPS` (70 bps) refuses as
  `price_unverified` and the log row keeps both prices, both sources and the
  read time. One failed read is a refusal, never a zero and never a pass.
  A rate-limited read may use the last good price for that source while it is
  younger than `CACHE_MAX_AGE_SECONDS` (90 s); the log says fresh or cached and
  the age. When a source refuses, the trade waits: it does not spend.
- Dispatch row: the gate row goes to `public.trade_dispatch` through its door
  `trade_dispatch_write`, with the proposal id, the trade hash and the gate code.
  The local table `dispatch` is the offline path, for `--proposals` only, and it
  is not written when the ledger is. A ledger row the door refused exits non-zero.
- Live dispatch: the end-to-end run against the real database is unproven, because
  this tree holds no credentials. It stays unproven here: the fee check exits 2
  with `db_unavailable` and that is a missing credential, never a pass.
- Fee call site: `record_fee()` in `scripts/dispatch_trade.py` is the one caller of
  `honeycomb/fees.py`. A refused fee row turns the release into `fee_write_failed`
  and the run exits non-zero, so no row looks successful when the cost was lost.
- Fee agreement: `scripts/fee_consistency.py` compares the fee rows with the intents.
  When `SUPABASE_URL` and `SUPABASE_SECRET_KEY` are not set it exits 2 with
  `db_unavailable`. That is a missing credential, not a passing check: never
  report that run as green, and never treat the missing rows as zero findings.
- Readiness: `scripts/readiness.py` reads the live catalog in `config/live_catalog.json`.

Long form: `docs/skills/R1-money-safe-coding.md`,
`docs/skills/R2-honeycomb-ops.md`.
