# SOL-ADDR-08 — On-chain program addresses the scanner needs

- doc_id: `SOL-ADDR-08`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Every source below was read on **2026-12-13**.
- doc hash: see `00-index.md`
- Rule for this file: **no address without a source.** An address that no
  official page or official source file states is not written here, and the hole
  is named in §4 instead.

## How each row was checked

Two columns of evidence per address:

1. **Source** — the official page or file that states the address, with its URL.
2. **Chain read** — a `getAccountInfo` call to `https://api.mainnet-beta.solana.com`
   on 2026-12-13, recorded as the answer it gave: `executable=true, owner=…`. A
   program answers `executable=true` and is owned by the BPF upgradeable loader. A
   data account answers its owning program. `not read` means exactly that: the
   address is sourced but this check did not read it.

The chain read does not prove the address belongs to the protocol named. It
proves the account exists and says what kind of account it is. The source is what
names the owner of the address.

## Sources in this file

| id | Source | URL | Fetched |
| --- | --- | --- | --- |
| N1 | Kamino klend — program id | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/lib.rs | 2026-12-13 |
| N2 | Project 0 (MarginFi) — Program Addresses | https://docs.0.xyz/llms.mdx/protocol-overview/program-addresses | 2026-12-13 |
| N3 | Save — Main Pools (market, vault, oracles, reserves) | https://docs.save.finance/architecture/addresses/mainnet/main-pools.md | 2026-12-13 |
| N4 | Save — Mainnet glossary | https://docs.save.finance/architecture/addresses/mainnet.md | 2026-12-13 |
| N5 | Raydium — Program addresses | https://docs.raydium.io/reference/program-addresses | 2026-12-13 |
| N6 | Orca — protocol constants (Whirlpools Program ID) | https://docs.orca.so/llms.txt | 2026-12-13 |
| N7 | Meteora — DLMM program IDs | https://docs.meteora.ag/developer-guides/dlmm/index | 2026-12-13 |
| N8 | Jupiter Lend — Program addresses | https://developers.jup.ag/docs/lend/program-addresses | 2026-12-13 |
| N9 | Solana mainnet RPC — `getAccountInfo` | https://api.mainnet-beta.solana.com (POST, `getAccountInfo`, `dataSlice` length 0) | 2026-12-13 |

---

## 1. Lending programs

| Protocol | What it is | Address | Source | Chain read 2026-12-13 |
| --- | --- | --- | --- | --- |
| Kamino | `klend` lending program (mainnet build, `not(feature = "staging")`) | `KLend2g3cP87fffoy8q1mQqGKjrxjC8boSyAYavgmjD` | N1 | executable=true, owner `BPFLoaderUpgradeab1e11111111111111111111111` |
| Kamino | staging build (`feature = "staging"`) | `SLendK7ySfcEzyaFqy93gDnD3RtrpXJcnRwb6zFHJSh` | N1 | not read |
| MarginFi / Project 0 | `marginfi v2` (`mrgnLend`) | `MFv2hWf31Z9kbCa1snEPYctwafyhdvnV7FZnsebVacA` | N2 | executable=true, owner `BPFLoaderUpgradeab1e11111111111111111111111` |
| MarginFi / Project 0 | staging program | `stag8sTKds2h4KzjUw3zKTsxbqvT4XKHdaR9X9E6Rct` | N2 | not read |
| Save (Solend) | lending program | `So1endDq2YkqhipRh3WViPa8hdiSpxWy6z3Z6tMCpAo` | N9 — the owner field of the main pool market account below, whose address is stated by N3 | executable=false on the id read: it appears here as the **owner** of the market and reserve accounts below, not as an account this file read directly |
| Save (Solend) | main pool lending market | `4UpD2fh7xH3VP9QQaXtsS1YY3bxzWhtfpks7FatyKvdY` | N3 | executable=false, owner `So1endDq2YkqhipRh3WViPa8hdiSpxWy6z3Z6tMCpAo` |
| Save (Solend) | main pool vault (TVL) | `DdZR6zRFiUt4S5mg7AV1uKB2z1f1WzcNYCaTEEWPAuby` | N3, N4 | executable=false, owner `11111111111111111111111111111111` (system account) |
| Save (Solend) | SOL reserve | `8PbodeaosQP19SjYFx855UMqWxH2HynZLdBXmsrbac36` | N3 | executable=false, owner `So1endDq2YkqhipRh3WViPa8hdiSpxWy6z3Z6tMCpAo` |
| Save (Solend) | USDC reserve | `BgxfHJDzm44T7XG68MYKx7YisTjZu73tVovyZSjJMpmw` | N3 | executable=false, owner `So1endDq2YkqhipRh3WViPa8hdiSpxWy6z3Z6tMCpAo` |
| Save (Solend) | Pyth program id used by the main pool | `FsJ3A3u2vn5cTVofAjvy6y5kwABJAqYWpe4975bi2epH` | N3 | not read |
| Save (Solend) | Switchboard program id used by the main pool | `DtmE9D2CSB4L5D6A15mraeEjrGMm6auWVzgaD8hK2tZM` | N3 | not read |

## 2. DEX programs

| Protocol | What it is | Address | Source | Chain read 2026-12-13 |
| --- | --- | --- | --- | --- |
| Raydium | AMM v4 (hybrid AMM + OpenBook) | `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8` | N5 | executable=true, owner BPF upgradeable loader |
| Raydium | CPMM (standard AMM) | `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C` | N5 | executable=true, owner BPF upgradeable loader |
| Raydium | CLMM (concentrated liquidity) | `CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK` | N5 | executable=true, owner BPF upgradeable loader |
| Raydium | Stable AMM | `5quBtoiQqxF9Jv6KYKctB59NT3gtJD2Y65kdnB1Uev3h` | N5 | executable=true, owner BPF upgradeable loader |
| Raydium | AMM routing (on-chain router) | `routeUGWgWzqBWFcrCfv8tritsqukccJPu3q5GPP3xS` | N5 | executable=true, owner BPF upgradeable loader |
| Orca | Whirlpools program (all networks) | `whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc` | N6 | executable=true, owner BPF upgradeable loader |
| Meteora | `lb_clmm` DLMM program (same id on mainnet and devnet) | `LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo` | N7 | executable=true, owner BPF upgradeable loader |

N5 states the rule this file also uses: "if a program ID in the wild does not
match the table below, **do not sign the transaction.** A mismatched program ID is
the single easiest way to lose funds on Solana."

## 3. Jupiter (lending programs only)

The Jupiter page read here lists Jupiter **Lend** and its supporting programs for
the main market (`market=main`). All seven were read on chain and are
`executable=true`.

| Program | Address | Source | Chain read 2026-12-13 |
| --- | --- | --- | --- |
| Jupiter Lend (Earn) | `jup3YeL8QhtSx1e253b2FDvsMNC87fDrgQZivbrndc9` | N8 | executable=true |
| Jupiter Lend (Liquidity) | `jupeiUmn818Jg1ekPURTpr4mFo29p46vygyykFJ3wZC` | N8 | executable=true |
| Jupiter Lend (Lending Rewards Rate Model) | `jup7TthsMgcR9Y3L277b8Eo9uboVSmu1utkuXHNUKar` | N8 | executable=true |
| Jupiter Oracle | `jupnw4B6Eqs7ft6rxpzYLJZYSnrpRgPcr589n5Kv4oc` | N8 | executable=true |
| Jupiter Lend Vaults (Borrow) | `jupr81YtYssSyPt8jbnGuiWon5f6x9TcDEFxYe3Bdzi` | N8 | executable=true |
| Jupiter Lend Flashloan | `jupgfSgfuAXv4B6R2Uxu85Z1qdzgju79s6MfZekN6XS` | N8 | executable=true |
| Jupiter Lend AMM | `jupZ4m2GqUCJ5iueMfzQf8khFfH31d4XAQt3RzCT9Vd` | N8 | executable=true |

Jupiter's swap API also publishes a live map of program id to DEX label at
`https://api.jup.ag/swap/v2/program-id-to-label` (read 2026-12-13, 101 entries,
HTTP 200). It labels the DEX programs a swap can touch; it does **not** list the
Jupiter v6 aggregator program id.

## 4. Not sourced, and therefore not written

Each row below is a hole, and it is a hole on purpose. Filling it from memory
would break the rule at the top of this file.

| What is missing | Why it is missing |
| --- | --- |
| **Jupiter v6 swap aggregator program id** (the `JUP…` router program) | no Jupiter page read (swap API, build API, rate limits, Lend address page, `llms.txt`) states it; the live label map does not contain it. The swap path is documented as an HTTP API (`/order`, `/execute`, `/build`), so a scanner does not need this id to route. |
| Kamino market and reserve addresses | `docs.kamino.finance` returned HTTP 403 on every request (see `not-fetched.md`). The program id is from source, but the per-market addresses were not read anywhere official. |
| MarginFi bank (reserve) addresses | the Program Addresses page lists programs only; no bank list was read. |
| Orca WhirlpoolsConfig and pool addresses | the constants page lists them, but this session did not read that section; add them when the Orca pool crawl starts. |
| Meteora pool addresses | pools are derived from PDAs (`deriveLbPair`), not listed; see the DLMM accounts page. |
| Raydium LaunchLab, Farm v3/v5/v6, Burn & Earn ids | they are on N5 but outside a scanner's first path. Read N5 when they are needed. |
| Any address from a screenshot, a chat, an explorer page or memory | not an official source. Excluded. |

## 5. What this file does not prove

- It does not prove that a program id is still upgradeable, paused, or current.
  The chain read shows `executable=true` at one slot on one day.
- It does not decode any account. Layout is program source, not a document.
- It does not connect to anything. Every call in this file is a read, with no key
  and no transaction.
