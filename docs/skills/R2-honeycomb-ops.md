# R2 — honeycomb-ops

Read this before you read or write Honeycomb state, count a vote, or call a dispatch.

## When this rule applies

- Code touches Supabase `chain_trade_intents`, `council_proposals`, `council_votes`, `fee_ledger`, `cell_secret_cells`, `trade_dispatch`, or `chain_positions`.
- Code counts a vote, computes voting power (VP), or decides whether a proposal passed.
- A report says money moved, a trade is live, or a proposal is done.
- A commit or a config change needs a vote.

## The rules

- Honeycomb reads state, scores, votes, then refuses or dispatches. Only the money-path contract writes on-chain, and only after a passing vote.
- Vote rules: a trade needs a majority of voting cells, and the VP cell then asks the gate as the caller, not as a voter; a code change needs 75% of all bots; each cell defines its own verification checkpoint.
- Ledger: Supabase `cgahfflzotplqsanetbb`. Tables: `chain_trade_intents` has no `id` column (it uses `proposal_id`, `state`, `route`, `amount_usd`, `written_at`); `council_proposals` orders by `ts` and has no `created_at`; also `council_votes`, `fee_ledger`, `cell_secret_cells`.
- Real news is only one of three: a new intent row, an intent leaving `proposed`, or a new `fee_ledger` row. Say plainly whether money moved: `sent` plus a fee row is yes; anything else is no.
- Read-only until numbers prove a route pays after all fees.

## Never

- A column that does not exist. Read the schema in `supabase/sql/` first.
- "Activity" from an empty read. A failed read is a failure, not zero.
- A profit claim from an intent row. Only a fill counts.

## Where this rule lives

- Long form for every repo that touches the ledger or the council. The root `AGENTS.md` names the tables this repo writes.
