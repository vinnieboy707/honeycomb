# SOL-PROG-03 — Programs: Anchor, SPL Token, Token-2022, ATA, PDAs

- doc_id: `SOL-PROG-03`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

The two solana.com pages answered **HTTP 429** to plain HTTP; their text comes
from `solana-foundation/solana-com` at commit `5de0b5f1dc2eeae4ee4c4057d6dfa8e54b0a5b3e`
(2026-12-11). Canonical URL and source path are both given.

## Sources in this file

| id | Source | Page URL | Read from | Fetched |
| --- | --- | --- | --- | --- |
| P1 | Anchor docs — Introduction | https://www.anchor-lang.com/docs | live page | 2026-12-13 |
| P2 | Anchor docs — Program Derived Address | https://www.anchor-lang.com/docs/basics/pda | live page | 2026-12-13 |
| P3 | Solana docs — Program derived addresses | https://solana.com/docs/core/pda | `core/pda/index.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| P4 | Solana docs — Create a token account | https://solana.com/docs/tokens/basics/create-token-account | `tokens/basics/create-token-account.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| P5 | SPL Token program docs | https://spl.solana.com/token | live page | 2026-12-13 |
| P6 | Token-2022 (Token Extensions) overview | https://spl.solana.com/token-2022/extensions | live page | 2026-12-13 |
| P7 | Associated Token Account program | https://spl.solana.com/associated-token-account | live page | 2026-12-13 |
| P8 | Solana docs — Token extensions index | https://solana.com/docs/tokens/extensions | `tokens/extensions/index.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |

---

## 1. PDAs: the only "contract address" Solana has

**P3.** "A program-derived address (PDA) is a 32-byte address derived from a
program ID and a set of seeds. It's guaranteed to be off the Ed25519 curve, so no
private key exists for it. Only the program that derived it can 'sign' for it,
through `invoke_signed` in a cross-program invocation (CPI)."

Key facts P3 states: derivation is deterministic (same seeds and program ID give
the same address); if the hash lands on the curve, "derivation fails and the next
bump seed is tried". The rules the page gives for a program that signs for funds:
derive or verify every PDA inside the program, use the canonical bump stored at
creation, use fixed-length seeds or separators, and "Put the user, pool, or mint
in the seeds of any PDA that signs for funds."

Limits from P3:

| Limit | Value |
| --- | --- |
| Max seeds | 16, including the bump (15 of your own) |
| Max seed length | 32 bytes per seed |
| Bump range | 0–255 |

**P2 (Anchor).** PDAs are declared as account constraints, not computed by hand:

- `seeds` — array of optional seeds, static or references to account data
- `bump` — the bump seed, so the address falls off the curve
- `seeds::program` — optional, only when the program ID is not the current one

"seeds and bump constraints are required to be used together." Anchor's `init`
constraint creates the account at the PDA in the same instruction.

**Why this matters for a scanner.** Every lending obligation, every pool, every
user position has a deterministic address that can be computed off-chain from
seeds. That is how a Solana scanner enumerates state without `getProgramAccounts`:
derive the address, call `getAccountInfo`, done. It is also the reason a scanner
must know each program's seed layout, which is program-specific and not in the
docs.

## 2. Token accounts

**P4.** "A token account stores tokens for one mint and one token account owner on
Solana." The `Account` struct fields: `mint`, `owner`, `amount` (u64), `delegate`,
`state`, `is_native`, `delegated_amount`, `close_authority`.

The page makes the distinction that confuses new Solana developers: "Here, `owner`
means the authority that can transfer, burn, or delegate tokens from the token
account. The account's program owner is still the Token Program or Token Extension
Program." And "Each token account is tied to exactly one mint".

**P4** also defines the ATA: "An associated token account (ATA) is the default
token account for a wallet and mint."

**P5 (SPL Token).** The program docs are a CLI walkthrough of mint → account →
mint tokens → transfer, with `spl-token balance`, `spl-token transfer` and
`spl-token approve`. Its value to a scanner is the account/authority model it
demonstrates: a balance lives in a token account, and the wallet is only the
authority on it.

## 3. Token-2022: the same program with extensions

**P6.** "The Token-2022 Program, also known as Token Extensions, is a superset of
the functionality provided by the Token Program." Program address:
`TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb`.

The compatibility rules, quoted closely:

- "Token-2022 supports the exact same instruction layouts as Token, byte for
  byte." Targeting one or the other means changing only the `program_id`.
- "Token has 25 unique instructions, with indices 0 through 24. Token-2022
  supports all of these instructions, and then adds new functionality at index
  25."
- "An Account has the same exact representation between Token and Token-2022 for
  the first 165 bytes, and a Mint has the same representation for the first 82
  bytes."
- Extension data starts at byte 165, "which means it is always possible to
  differentiate mints and accounts".
- "there is still only one associated token account program, that creates new
  token accounts for either Token or Token-2022."

Mint extensions the page lists: confidential transfers, confidential mint-burn,
transfer fees, closing mint, interest-bearing tokens, non-transferable tokens,
permanent delegate, transfer hook, metadata pointer, metadata, group pointer,
group, group member pointer, group member, scaled UI amount, permissioned burn,
pausable. Account extensions: memo required on incoming transfers, immutable
ownership, default account state, CPI guard.

**P8** adds the failure rule a scanner will hit: mint initialization fails with
`InvalidExtensionCombination` (`0x33`) for certain pairs, e.g. `ScaledUiAmount`
with `InterestBearingConfig`, or `TransferFeeConfig` without
`ConfidentialTransferFeeConfig` when confidential transfer is present. It also
states: "Most extensions can't be added after an account is initialized."

**The money-losing detail.** A Token-2022 mint can charge a transfer fee, can
pause transfers, can require a memo, can block non-allowlisted holders
(permissioned burn / transfer hook) and can be non-transferable. A scanner that
treats every SPL mint as a plain ERC-20 will price a position it cannot exit.
The fee rate and the pause state are on-chain in the mint's extensions, not in
the token list.

## 4. Associated Token Accounts

**P7.** "This program introduces a way to deterministically derive a token
account key from a user's main System account address and a token mint address" —
the Associated Token Account. Program address:
`ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL`. Derivation seeds, from the
page's own example: `[wallet, TOKEN_PROGRAM_ID, mint]` under the ATA program ID.

Two facts a scanner needs:

- "If the associated token account for a given wallet address does not yet exist,
  it may be created by anybody by issuing a transaction containing the
  instruction returned by `create_associated_token_account`."
- "Regardless of creator the new associated token account will be fully owned by
  the wallet."

So a liquidation can create the debt token's ATA for the liquidator inside the
same transaction, at a cost of the rent-exempt minimum (1,488,440 lamports for a
165-byte account at 5,080 lamports/byte, per `01-core-protocol.md`). That cost is
part of the trade's break-even, and it is easy to forget.

## 5. Anchor's stated purpose

**P1.** "Anchor is a development framework for building secure Solana programs
(smart contracts)" and "the leading development framework for building Solana
programs". The docs list account types, account constraints, IDL, error codes,
`zero-copy` and "Sealevel Attacks" as the security material.

For a scanner, the useful part is the IDL: an Anchor program publishes an IDL
that names every instruction, every account and every error code. That is the
closest thing Solana has to an ABI, and it is how an unknown program becomes
readable.

## 6. What these pages do not give

- No compute cost per instruction or per CPI. (Measured by simulation only.)
- No list of program IDs for the DEXes and lenders. Those live in each protocol's
  own docs, in `04-liquidity-routing.md` and `05-lending-liquidations.md`.
- No account layout for any lending obligation beyond the SPL token account. That
  layout is program-specific source code.
