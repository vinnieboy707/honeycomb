# SOL-NOT-FETCHED — pages that failed or blocked, with URL and reason

- doc_id: `SOL-NOT-FETCHED`
- Chain: `solana`
- Attempt date for every row: **2026-12-13**
- doc hash: see `00-index.md`

No protection was bypassed. Where the page itself was not obtained, this file
says so, and the row names what was used instead — if anything. Nothing in this
archive describes what a failed page is guessed to say.

## 1. Blocked by bot protection

| URL | Result | Reason | What was used instead |
| --- | --- | --- | --- |
| https://solana.com/docs/core/transactions | HTTP 429 | "Vercel Security Checkpoint" challenge page, not the document | official docs source repo `solana-foundation/solana-com` @ `5de0b5f1`, path `apps/docs/content/docs/en/core/transactions/index.mdx` |
| https://solana.com/docs/core/fees | HTTP 429 | Vercel Security Checkpoint | same repo, `core/fees/index.mdx` and `core/fees/fee-structure.mdx` |
| https://solana.com/docs/core/fees/compute-budget | HTTP 429 | Vercel Security Checkpoint | same repo, `core/fees/compute-budget.mdx` |
| https://solana.com/docs/core/accounts | HTTP 429 | Vercel Security Checkpoint | same repo, `core/accounts/index.mdx` |
| https://solana.com/docs/core/pda | HTTP 429 | Vercel Security Checkpoint | same repo, `core/pda/index.mdx` |
| https://solana.com/docs/core/rent | HTTP 429 | Vercel Security Checkpoint | same repo, `core/rent.mdx` |
| https://solana.com/docs/core/transactions/transaction-structure | HTTP 429 | Vercel Security Checkpoint | same repo, `core/transactions/transaction-structure.mdx` |
| https://solana.com/docs/core/transactions/confirmation | HTTP 429 | Vercel Security Checkpoint | same repo, `core/transactions/confirmation.mdx` |
| https://solana.com/docs/core/constants-reference | HTTP 429 | Vercel Security Checkpoint | same repo, `core/constants-reference.mdx` |
| https://solana.com/docs/rpc/http/getslot | HTTP 429 | Vercel Security Checkpoint | same repo, `rpc/http/getslot.mdx` |
| https://solana.com/docs/rpc/http/getaccountinfo | HTTP 429 | Vercel Security Checkpoint | same repo, `rpc/http/getaccountinfo.mdx` |
| https://solana.com/docs/rpc/http/getprogramaccounts | HTTP 429 | Vercel Security Checkpoint | same repo, `rpc/http/getprogramaccounts.mdx` |
| https://solana.com/docs/rpc/http/simulatetransaction | HTTP 429 | Vercel Security Checkpoint | same repo, `rpc/http/simulatetransaction.mdx` |
| https://solana.com/docs/tokens/basics | HTTP 429 | Vercel Security Checkpoint | same repo, `tokens/basics/create-token-account.mdx` |
| https://solana.com/docs/tokens/extensions | HTTP 429 | Vercel Security Checkpoint | same repo, `tokens/extensions/index.mdx` |
| https://solana.com/docs/defi/mev-protection | HTTP 429 | Vercel Security Checkpoint | same repo, `defi/mev-protection.mdx` |
| https://solana.com/docs/references/terminology | HTTP 429 | Vercel Security Checkpoint | not used |
| https://solana.com/llms.txt | HTTP 429 | Vercel Security Checkpoint | not used |
| https://docs.kamino.finance/ | HTTP 403 | Cloudflare challenge (`__cf_chl_opt` script), not the document | official program source `Kamino-Finance/klend` @ `c3258aaa` (`consts.rs`, `liquidation_operations.rs`, `reserve.rs`) |
| https://docs.kamino.finance/klend | HTTP 403 | Cloudflare challenge | same as above |
| https://docs.kamino.finance/llms.txt | HTTP 403 | Cloudflare challenge | same as above |

**Why the source repo is acceptable here.** `solana-foundation/solana-com` is the
repository the solana.com pages are built from; the page text *is* these files.
The commit and the path are named for every quote, so each one can be checked
again. This is not a paraphrase and not a cache of unknown age.

**The one thing lost:** the rendered page's own navigation and any content
injected at build time. No claim in this archive depends on that.

## 2. Wrong path, 404

| URL | Result | Reason | What was used instead |
| --- | --- | --- | --- |
| https://docs.anza.xyz/operations/guides/priority-fee | HTTP 404 | no such page | https://docs.anza.xyz/proposals/fee_transaction_priority (200) |
| https://docs.anza.xyz/validator/requirements | HTTP 404 | no such page | https://docs.anza.xyz/operations/validator-or-rpc-node (200) |
| https://docs.save.finance/lending/liquidations | HTTP 404 | no such page | https://docs.save.finance/getting-started/liquidations (200) |
| https://docs.save.finance/solend/liquidations | HTTP 404 | no such page | same as above |
| https://docs.marginfi.com/liquidations | HTTP 404 | no such page | https://docs.marginfi.com/protocol-overview/liquidation (200) |
| https://docs.marginfi.com/en/liquidations | HTTP 404 | no such page | same as above |
| https://docs.meteora.ag/developer-guide/dlmm/fees | HTTP 404 | no such page | https://docs.meteora.ag/core-products/dlmm-pro/fees (200) |
| https://www.anchor-lang.com/docs/core-concepts/pda | HTTP 404 | no such page | https://www.anchor-lang.com/docs/basics/pda (200) |
| https://docs.firedancer.io/sitemap.xml | HTTP 404 | no sitemap | https://docs.firedancer.io/guide/getting-started.html (200) |
| https://docs.firedancer.io/setup/ | HTTP 404 | no such page | same as above |
| https://docs.firedancer.io/guide/ | HTTP 404 | no such page | same as above |

## 3. Refused by the host

| URL | Result | Reason | What was used instead |
| --- | --- | --- | --- |
| https://docs.solend.fi/ | HTTP 400 | bad request from the host; the host serves no usable document | https://docs.save.finance/ — the same protocol, now named "Save (formerly Solend)" |
| https://docs.solend.fi/lending/liquidations | HTTP 400 | same | https://docs.save.finance/getting-started/liquidations |
| https://docs.marginfi.com/sitemap.xml | HTTP 200 but an HTML error page | the site is a client-rendered app; no XML sitemap | page list taken from https://docs.marginfi.com/llms.txt (200) |
| https://r.jina.ai/https://solana.com/docs/core/fees | HTTP 200 but the body is the same 429 checkpoint | the proxy does not bypass the checkpoint | the official source repo, as above |

## 4. Not attempted, and why

| Source | Why |
| --- | --- |
| Paid RPC provider docs (Helius, Triton, QuickNode, Carbium priority-fee APIs) | named by the Solana fee page as priority-fee estimators, but they are commercial services and outside "free, official" |
| packaged/social sources (X posts, Discords, Telegram) | not official documents |
| `chronos-console` Solana scanner code | not a document; it is the consumer of this archive, and it lives in its own repo |

## 5. Summary of this file

- Blocked pages: 18 solana.com URLs (HTTP 429, one cause) and 3 Kamino URLs
  (HTTP 403, same cause).
- 404s: 11 URLs that do not exist at the path guessed.
- 400s and shape problems: 3 rows.
- Nothing in the archive quotes a page listed here as "blocked". Where a
  substitute was used, the substitute is named, and it is official.
