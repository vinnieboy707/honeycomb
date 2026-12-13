# R1 — money-safe-coding

Read this before you touch code that signs a transaction, sends one, or reads a key.

## When this rule applies

- A file name contains `sign`, `send`, `signer`, `wallet`, `executor`, `keystore`, `keyagent`, `payout`, `sweep`, `approve`, `allowance`, or `gas`.
- A file sits under a `contracts/` or `keeper/` folder.
- A file reads an environment variable that can hold a private key or a secret.
- A script deploys a contract or calls one that moves value.

## The rules

- No code that signs a transaction or moves funds ships without the bank-level checks: chain id, checksummed address, amount, destination, sender balance, gas, nonce, and a proven refusal path. Prove the refusal with a test, not with a comment.
- Never take a private key, seed or API secret in chat. Secrets live on the operator's device or in Supabase `public.cell_secret_cells`. Keys are never printed, never committed.
- Every terminal command for Chenzo is ONE line, copy-paste ready. No heredocs, no backslash continuations, no `!`. Termux garbles multi-line pastes.
- Phone Termux is the main device. If a paste is garbled, give the vdizzle (Linux) form.
- Stop conditions that must refuse instead of continue: chain id mismatch, unknown token mapping, missing allowance for the flash loan, stale quote, gas above the ceiling, balance below the amount plus gas, vote not passed.
- Money moves, contract changes, cap raises and floor cuts wait for Chenzo. The one exception is a trade that passed its vote, has good numbers, and has gas plus a fresh quote.

## What a refusal looks like

- It names the failing check, the expected value and the value it saw.
- It exits non-zero, or raises. It never returns an empty result.
- It sends nothing. It writes no partial state.

## Never

- A key in a file, a log, an exception message or a reply. Print the name, never the value.
- A catch that continues on a money path.
- A test that proves success only. Prove the refusal too.

## Where this rule lives

- Long form for every repo. The folder `AGENTS.md` files add the local paths.
- The chain facts for this repo are in the root `AGENTS.md`. Do not restate them from memory.
