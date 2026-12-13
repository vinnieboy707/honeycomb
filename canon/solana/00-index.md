# SOL-IDX-00 — the Solana archive: every source, its URL, its date, and what it teaches

- doc_id: `SOL-IDX-00`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Every source below was fetched on **2026-12-13** in this workspace.
- Structure follows `docs/COMPONENTS.md` row C-043: one markdown document per
  source group under `canon/`, a hash per document, and one line on what each
  source teaches. This is the first `canon/solana/` ingest; nothing here replaces
  or duplicates an existing document (see "What already existed" below).

## What already existed, in two lines

Before this ingest, `canon/` was named in `COMPONENTS.md` (C-043), in
`Dockerfile` (`COPY canon/`) and in `config/council.json` `first_corpus`
(`canon/HONEYCOMB-v22-mindstate.md`, `canon/HONEYCOMB-runbook-v15.md`,
`relay-worker/POLICY.md`, `relay-worker/contract.json`), but **no `canon/`
directory existed in the repository** — `git log --all -- canon` returned no
commit. The rule shape that documents feed is fixed in `config/council.json`
`research.rule_fields` (rule_id, version, doc_id, doc_hash, quote, summary,
params, binds_cells, binds_chains, enforced_by, state, approved_by, created_at)
and in `docs/SESSIONS.md` S-07; this archive carries the doc_id, doc_hash, quote
and URL for each passage so that step can run later without re-reading the web.

No Solana document existed anywhere in the repo (`docs/COUNCIL.md` §2: "Arbitrum
and Solana have **nothing** in this repo"), so nothing here duplicates a source.

---

## 1. Core protocol — `01-core-protocol.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 1 | Solana docs — Transactions | https://solana.com/docs/core/transactions | 2026-12-13 | a transaction is signatures + a message that either fully happens or does not |
| 2 | Solana docs — Transaction structure | https://solana.com/docs/core/transactions/transaction-structure | 2026-12-13 | the 1,232-byte serialized ceiling, and how the bytes are counted |
| 3 | Solana docs — Fees | https://solana.com/docs/core/fees | 2026-12-13 | base fee plus prioritization fee, the two-part fee model |
| 4 | Solana docs — Fee structure | https://solana.com/docs/core/fees/fee-structure | 2026-12-13 | 5,000 lamports per signature, 50% burned, formula for the priority fee, fee charged on failure |
| 5 | Solana docs — Compute budget | https://solana.com/docs/core/fees/compute-budget | 2026-12-13 | 200,000 CU default, 1,400,000 cap, per-block limits, cost model |
| 6 | Solana docs — Accounts | https://solana.com/docs/core/accounts | 2026-12-13 | five fields per account, owner-only writes, 10 MiB data cap |
| 7 | Solana docs — Rent | https://solana.com/docs/core/rent | 2026-12-13 | rent is now a refundable deposit at 5,080 lamports per byte |
| 8 | Solana docs — Commitment levels | https://solana.com/docs/core/transactions/confirmation | 2026-12-13 | processed/confirmed/finalized, 150-slot expiry, which level to wait for |
| 9 | Solana docs — Constants reference | https://solana.com/docs/core/constants-reference | 2026-12-13 | the named constants behind every limit quoted in this archive |
| 10 | Agave docs — Commitments | https://docs.anza.xyz/consensus/commitments | 2026-12-13 | the consensus meaning of each level, Tower BFT and Alpenglow |
| 11 | Agave docs — Rent | https://docs.anza.xyz/implemented-proposals/rent | 2026-12-13 | the design rationale for rent and the two-year exemption |
| 12 | Agave docs — Fee transaction priority | https://docs.anza.xyz/proposals/fee_transaction_priority | 2026-12-13 | priority is fee-per-compute-unit, and the scheduler enforces it |
| 13 | Agave docs — Comprehensive compute fees | https://docs.anza.xyz/proposals/comprehensive-compute-fees | 2026-12-13 | why compute is priced at all |

## 2. Clients and RPC — `02-clients-rpc.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 14 | Agave docs — home | https://docs.anza.xyz/ | 2026-12-13 | Agave is one validator client, maintained by Anza |
| 15 | Agave docs — Consensus validator or RPC node | https://docs.anza.xyz/operations/validator-or-rpc-node | 2026-12-13 | a voting validator costs about 1.0 SOL/day; an RPC node earns nothing and just answers |
| 16 | Firedancer docs — home | https://docs.firedancer.io/ | 2026-12-13 | a second client, written from scratch for performance and client diversity |
| 17 | Firedancer docs — Getting Started | https://docs.firedancer.io/guide/getting-started.html | 2026-12-13 | 24–32 cores, 256–512 GB RAM, 2 TB NVMe, build from source |
| 18 | Solana RPC — getSlot | https://solana.com/docs/rpc/http/getslot | 2026-12-13 | the slot number, and the commitment object every read takes |
| 19 | Solana RPC — getAccountInfo | https://solana.com/docs/rpc/http/getaccountinfo | 2026-12-13 | one address in, data plus `context.slot` out; base58 caps at 128 bytes |
| 20 | Solana RPC — getProgramAccounts | https://solana.com/docs/rpc/http/getprogramaccounts | 2026-12-13 | filters exist, a result cap does not appear in the reference |
| 21 | Solana RPC — simulateTransaction | https://solana.com/docs/rpc/http/simulatetransaction | 2026-12-13 | `unitsConsumed`, logs and inner instructions — the only real CU measurement |

## 3. Programs — `03-programs.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 22 | Anchor docs — Introduction | https://www.anchor-lang.com/docs | 2026-12-13 | Anchor is the framework, and it ships an IDL that acts as an ABI |
| 23 | Anchor docs — Program Derived Address | https://www.anchor-lang.com/docs/basics/pda | 2026-12-13 | `seeds`, `bump` and `seeds::program` constraints, used together |
| 24 | Solana docs — Program derived addresses | https://solana.com/docs/core/pda | 2026-12-13 | off-curve addresses, `invoke_signed`, 16 seeds of 32 bytes |
| 25 | Solana docs — Create a token account | https://solana.com/docs/tokens/basics/create-token-account | 2026-12-13 | a token account holds one mint for one authority; owner means authority |
| 26 | SPL Token program docs | https://spl.solana.com/token | 2026-12-13 | the mint/account/transfer lifecycle through the CLI |
| 27 | Token-2022 (Token Extensions) | https://spl.solana.com/token-2022/extensions | 2026-12-13 | a strict superset: same 165-byte account, same 25 instructions, new extensions |
| 28 | Associated Token Account program | https://spl.solana.com/associated-token-account | 2026-12-13 | the deterministic wallet+mint address, and that anyone may create it |
| 29 | Solana docs — Token extensions index | https://solana.com/docs/tokens/extensions | 2026-12-13 | extension rules and the `InvalidExtensionCombination` failure |

## 4. Liquidity and routing — `04-liquidity-routing.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 30 | Jupiter Swap API — overview | https://dev.jup.ag/docs/swap-api | 2026-12-13 | two paths: `/order`+`/execute` (managed) and `/build`+`/submit` (yours) |
| 31 | Jupiter — Rate Limits | https://developers.jup.ag/docs/portal/rate-limits | 2026-12-13 | 0.5 RPS keyless to 150 RPS Pro, one 60-second sliding window |
| 32 | Jupiter blog — Why You Don't Get What You Were Quoted | https://developers.jup.ag/blog/why-you-dont-get-what-you-were-quoted | 2026-12-13 | quotes age; a Prop AMM can quote 150 and execute 50 |
| 33 | Raydium — Slippage and price impact | https://docs.raydium.io/algorithms/slippage-and-price-impact | 2026-12-13 | price impact is computable, slippage is not, and the minAmountOut bound |
| 34 | Raydium — CLMM fees | https://docs.raydium.io/products/clmm/fees | 2026-12-13 | fee tiers over a 1,000,000 denominator, and fees that move with volatility |
| 35 | Raydium — REST API surface | https://docs.raydium.io/sdk-api/rest-api | 2026-12-13 | 5–60 s edge cache, 1–2 slot lag, and the 120 req/min guidance |
| 36 | Orca — Understanding Whirlpool fees | https://docs.orca.so/developers/architecture/whirlpool-fees | 2026-12-13 | `fee_rate` in hundredths of a bp and the protocol/LP split |
| 37 | Meteora — DLMM Pro fees | https://docs.meteora.ag/core-products/dlmm-pro/fees | 2026-12-13 | base plus dynamic fee, capped at 99%, bounds 0.01%–99% |

## 5. Lending and liquidations — `05-lending-liquidations.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 38 | Kamino klend — constants | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/utils/consts.rs | 2026-12-13 | close factor 20%, 500,000 market-value cap per liquidation |
| 39 | Kamino klend — liquidation operations | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/liquidation_operations.rs | 2026-12-13 | the bonus is a per-reserve floor/ceiling scaled by how unhealthy the account is |
| 40 | Kamino klend — reserve config fields | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/reserve.rs | 2026-12-13 | the config fields that carry LTV, threshold and bonus bounds |
| 41 | Project 0 (MarginFi) — Liquidation | https://docs.marginfi.com/protocol-overview/liquidation | 2026-12-13 | 2.5% classic premium, up to 10% receivership, no over-liquidation |
| 42 | Project 0 — Liquidating Accounts | https://docs.0.xyz/llms.mdx/guides/liquidating-accounts | 2026-12-13 | operator practice: size at 70–80%, build lookup tables, profit is not automatic |
| 43 | Save (Solend) — Liquidations | https://docs.save.finance/getting-started/liquidations | 2026-12-13 | repay 20%, collect 5%, health from Pyth and Switchboard |
| 44 | Save — Parameters | https://docs.save.finance/protocol/parameters | 2026-12-13 | names the reserve parameters; the values live on chain |
| 45 | Save — Limits | https://docs.save.finance/protocol/limits | 2026-12-13 | at most 6 positions per account, because of the compute limit |
| 46 | Save — Flash Loans | https://docs.save.finance/developers/flash-loans | 2026-12-13 | the flash loan exists but is limited by Solana reentrancy |
| 47 | Save — Liquidators | https://docs.save.finance/developers/liquidators | 2026-12-13 | liquidation is open to anyone, with a reference liquidator |

## 6. Block building and order flow — `06-block-building-order-flow.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 48 | Jito — Bundles | https://docs.jito.wtf/bundles/ | 2026-12-13 | up to five transactions, all or none, ranked by reward per CU |
| 49 | Jito — Low Latency Transaction Send | https://docs.jito.wtf/lowlatencytxnsend/ | 2026-12-13 | the auction, the 1,000-lamport minimum tip, `bundleOnly` revert protection |
| 50 | Jito — Low Latency Transaction Feed | https://docs.jito.wtf/lowlatencytxnfeed/ | 2026-12-13 | the searcher feed and the Pending/Landed/Invalid status model |
| 51 | Jito — Tip Floor API | https://bundles.jito.wtf/api/v1/bundles/tip_floor | 2026-12-13 05:34:34 UTC | the live tip distribution, 2,000 to 5,643,094 lamports across percentiles |

## 7. Cross-cutting

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 52 | Solana docs — MEV protection | https://solana.com/docs/defi/mev-protection | 2026-12-13 | sandwiching on Solana uses bundles; `jitodontfront` helps, not guarantees |
| 53 | Solana docs source repository | https://github.com/solana-foundation/solana-com/tree/5de0b5f1dc2eeae4ee4c4057d6dfa8e54b0a5b3e | 2026-12-13 | the page text for the 16 blocked solana.com URLs, pinned at a commit |

## 8. Program addresses — `08-program-addresses.md`

| # | Source | URL | Fetched | One line: what it teaches |
| --- | --- | --- | --- | --- |
| 54 | Kamino klend — program id | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/lib.rs | 2026-12-13 | `declare_id!` gives the klend program, and the staging build's id |
| 55 | Project 0 (MarginFi) — Program Addresses | https://docs.0.xyz/llms.mdx/protocol-overview/program-addresses | 2026-12-13 | the marginfi v2 program id and its staging twin |
| 56 | Save — Main Pools | https://docs.save.finance/architecture/addresses/mainnet/main-pools.md | 2026-12-13 | the main pool market, vault, oracles and every reserve |
| 57 | Save — Mainnet glossary | https://docs.save.finance/architecture/addresses/mainnet.md | 2026-12-13 | what each address class means (market, vault, reserve) |
| 58 | Raydium — Program addresses | https://docs.raydium.io/reference/program-addresses | 2026-12-13 | the one page that lists every Raydium program id verbatim |
| 59 | Orca — protocol constants | https://docs.orca.so/llms.txt | 2026-12-13 | the Whirlpools program id for all networks |
| 60 | Meteora — DLMM program IDs | https://docs.meteora.ag/developer-guides/dlmm/index | 2026-12-13 | the `lb_clmm` program id, the same on mainnet and devnet |
| 61 | Jupiter Lend — Program addresses | https://developers.jup.ag/docs/lend/program-addresses | 2026-12-13 | seven Jupiter Lend program ids for the main market |
| 62 | Solana mainnet RPC — getAccountInfo | https://api.mainnet-beta.solana.com | 2026-12-13 | a read of each program and account, recorded as executable and owner |

---

## Documents in this archive, with hashes

`sha256` of each file, so a reader can tell whether the file arrived whole. The
hash is of the file as committed; this index is excluded because it would contain
its own hash.

| File | sha256 | Sources |
| --- | --- | --- |
| `01-core-protocol.md` | `e804a207cc79bdbf2daeb71e49fdbc088bc59e0c467f52fdc832c0fca1e05bbd` | 1–13 |
| `02-clients-rpc.md` | `b91082b3958e94a5e983d15f9654da3009c7f22e5060798954985a4d4508840d` | 14–21 |
| `03-programs.md` | `a34d31f5e6237de62dd398d49186268a02ae7b8d6cda6396f054c43496cb163a` | 22–29 |
| `04-liquidity-routing.md` | `930d0f0d95831b04c4ddc16f306950ed338b2c0d1a6c04cd33b244a19e5ed0b4` | 30–37 |
| `05-lending-liquidations.md` | `c25263f5e3baf3af0fe4cf7c4991bf32e1baf3942716951fdec2d7e83e0e23e5` | 38–47 |
| `06-block-building-order-flow.md` | `bcc8eade16ddd3d10c26084ae5c0b1a5eb2b9b567d1b7f0c0aa7448a0692d225` | 48–51 |
| `07-failure-modes.md` | `b17efbce1f425ffb58e85bb72a39301334db1daf5611c9bd557f00b8c4b5bb58` | 52 plus the fee and slippage sources |
| `claims.md` | `6c0dcbeae215c4f02487502b71fe90c1602bef986b3a097f2a878d1a2caf37ff` | all |
| `not-fetched.md` | `31a712a62269c62ee1b46bca6ac52a2e871cee140ff4b32d00413963a327436e` | the failures |
| `08-program-addresses.md` | `5580bbfa8ea34d692c722e0145d37621332fa8af89d1b1145e363bcbcf5150ed` | 54–62 |
| `docs/solana-readme.md` | `97a3dee66e55b650e4e86531e27f05ee6f5f22d9d7e176373764e0595e237541` | the ten facts |

## The count

- Sources fetched and used: **61** documents, source files and API endpoints,
  plus the `solana-com` source repository at a pinned commit (row 53). That
  repository supplies the page text for 16 of the 18 solana.com URLs the live
  site refused; the two it does not cover were not needed for any claim.
- Program and account addresses: **25**, every one with a source page or file.
  **21** of them were also read on chain on 2026-12-13, and the file records what
  the chain answered. Two addresses are named as **not sourced** in
  `08-program-addresses.md` §4: the Jupiter v6 aggregator program id and the
  Kamino per-market addresses. They are not written anywhere in this archive.
- URLs that failed: **35** — 21 blocked (18 solana.com with HTTP 429, 3 Kamino
  with HTTP 403), 11 that do not exist at the path guessed (404), and 3 that the
  host refused or served in a broken shape (2 × HTTP 400 on `docs.solend.fi`, 1
  HTML error page in place of `docs.marginfi.com/sitemap.xml`). Every one is
  listed in `not-fetched.md` with the reason and, where a substitute was used,
  its URL.
- Claim rows in `claims.md`: **100**, each with a URL and a date. Nine of them
  state that the source gives no number (A7, E4, F11, F12, F13, H4, H6, H15,
  H17); the rest carry a value.
- Blocked pages that are cited for a number: **0**. Every value in `claims.md`
  comes from a page or file that was actually read.
