# Agent rules — honeycomb/ (money path and vote path)

TRIGGER: you are about to edit `honeycomb/council.py`, `honeycomb/vp.py`,
`honeycomb/fees.py`, `honeycomb/secrets.py`, `honeycomb/vault.py` or
`honeycomb/cells.py`; or count a vote, read VP, or write a fee row. Read R1 and
R2 in full below before you change a line.

## R1 — money-safe-coding

- No code that signs a transaction or moves funds ships without the bank-level checks: chain id, checksummed address, amount, destination, sender balance, gas, nonce, and a proven refusal path. Prove the refusal with a test, not with a comment.
- Never take a private key, seed or API secret in chat. Secrets live on the operator's device or in Supabase `public.cell_secret_cells`. Keys are never printed, never committed.
- Every terminal command for Chenzo is ONE line, copy-paste ready. No heredocs, no backslash continuations, no `!`. Termux garbles multi-line pastes.
- Phone Termux is the main device. If a paste is garbled, give the vdizzle (Linux) form.
- Stop conditions that must refuse instead of continue: chain id mismatch, unknown token mapping, missing allowance for the flash loan, stale quote, gas above the ceiling, balance below the amount plus gas, vote not passed.
- Money moves, contract changes, cap raises and floor cuts wait for Chenzo. The one exception is a trade that passed its vote, has good numbers, and has gas plus a fresh quote.

A refusal names the failing check, the value it expected and the value it saw. It
raises or exits non-zero. It never returns an empty result and never writes
partial state. A test proves the refusal too.

## R2 — honeycomb-ops

- Honeycomb reads state, scores, votes, then refuses or dispatches. Only the money-path contract writes on-chain, and only after a passing vote.
- Vote rules: a trade needs a majority of voting cells, and the VP cell then asks the gate as the caller, not as a voter; a code change needs 75% of all bots; each cell defines its own verification checkpoint.
- Ledger: Supabase `cgahfflzotplqsanetbb`. Tables: `chain_trade_intents` has no `id` column (it uses `proposal_id`, `state`, `route`, `amount_usd`, `written_at`); `council_proposals` orders by `ts` and has no `created_at`; also `council_votes`, `fee_ledger`, `cell_secret_cells`.
- Real news is only one of three: a new intent row, an intent leaving `proposed`, or a new `fee_ledger` row. Say plainly whether money moved: `sent` plus a fee row is yes; anything else is no.
- Read-only until numbers prove a route pays after all fees.

Never a column that does not exist: read `supabase/sql/` first. Never "activity"
from an empty read. Never a profit claim from an intent row; only a fill counts.

## Local paths

- Vote gate: `honeycomb/council.py`. Both thresholds are computed once, in the row.
- VP: `honeycomb/vp.py` holds no key, no signer, no contract handle.
- Fee writer: `honeycomb/fees.py` calls `public.fee_ledger_write(jsonb)`.
- Secrets: `honeycomb/secrets.py` and `public.cell_secret_get()`. The database decides; this module can never widen what it allows.

Long form: `docs/skills/R1-money-safe-coding.md`,
`docs/skills/R2-honeycomb-ops.md`.
