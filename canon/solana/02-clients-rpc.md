# SOL-RPC-02 — Clients and RPC: Agave, Firedancer, getSlot, getAccountInfo, getProgramAccounts, simulateTransaction

- doc_id: `SOL-RPC-02`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

The four solana.com RPC reference pages answered **HTTP 429 (Vercel Security
Checkpoint)** to plain HTTP. Their text is the official page text from
`solana-foundation/solana-com` at commit `5de0b5f1dc2eeae4ee4c4057d6dfa8e54b0a5b3e`
(2026-12-11). Canonical URL and source path are both given.

## Sources in this file

| id | Source | Page URL | Read from | Fetched |
| --- | --- | --- | --- | --- |
| R2 | Agave docs — home | https://docs.anza.xyz/ | live page | 2026-12-13 |
| R3 | Agave docs — Consensus validator or RPC node | https://docs.anza.xyz/operations/validator-or-rpc-node | live page | 2026-12-13 |
| R4 | Firedancer docs — home | https://docs.firedancer.io/ | live page | 2026-12-13 |
| R5 | Firedancer docs — Getting Started | https://docs.firedancer.io/guide/getting-started.html | live page | 2026-12-13 |
| R6 | Solana RPC — getSlot | https://solana.com/docs/rpc/http/getslot | `rpc/http/getslot.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| R7 | Solana RPC — getAccountInfo | https://solana.com/docs/rpc/http/getaccountinfo | `rpc/http/getaccountinfo.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| R8 | Solana RPC — getProgramAccounts | https://solana.com/docs/rpc/http/getprogramaccounts | `rpc/http/getprogramaccounts.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |
| R9 | Solana RPC — simulateTransaction | https://solana.com/docs/rpc/http/simulatetransaction | `rpc/http/simulatetransaction.mdx` @ 5de0b5f1 | 2026-12-13 (page 429) |

---

## 1. Client landscape

**R2 (Agave).** "Agave is a fork of the original Solana validator previously
maintained by the Solana Labs team. Agave is now under active development by the
core engineering team at Anza, one of several Solana validator clients." The docs
split into CLI tool suite, architecture (clusters, validators, runtime), and
running a validator.

**R4 (Firedancer).** "A new Solana validator client, built from the ground up for
performance." Written from scratch, "This brings client diversity to the Solana
network". Its security claim: the architecture "allows it to run with a highly
restrictive sandbox and almost no system calls."

**R5 (Firedancer, getting started).** Build from source only, Linux kernel 4.18+,
GCC 10+. Hardware:

| | Requirement |
| --- | --- |
| Minimum | 24-core AMD or Intel CPU @ >2.8GHz, 256GB RAM, 2TB PCI Gen3 NVMe SSD (high TBW) |
| Recommended | 32-core CPU @ >3GHz with AVX512, 512GB RAM with ECC, 1 Gigabit/s network |

Releases are tagged `vYY.MM.PATCH`; "main This should not be used." Build needs
about 32 GiB of free memory. Note for a scanner: a self-hosted node is a
256–512 GB RAM machine, and binaries are architecture-specific.

**R3 (Agave, validator vs RPC node).** A voting validator pays vote transaction
fees "approximately 1.0 SOL per day", and elsewhere on the same page "up to 1.1
SOL per day". A non-voting RPC node earns no rewards and exists to answer
requests. That is the cost split between "produce blocks" and "read state", and a
scanner only needs the second.

## 2. getSlot

**R6.** One parameter object: `commitment` (`processed` | `confirmed` |
`finalized`) and `minContextSlot`. Result: "Highest slot the node used to answer
this request." The page restates the commitment table and notes that
`confirmed` is "Kept for compatibility and planned for removal in a later
release".

**R6 gives no rate limit and no latency number.** Any latency figure for a
scanner must be measured, not read.

## 3. getAccountInfo

**R7.** One address, one config object. Config fields the page names:
`commitment`, `encoding`, `dataSlice {offset, length}`, `minContextSlot`.

Encodings: `base58`, `base64`, `base64+zstd`, `binary`, `jsonParsed`. The base58
path is capped: "The account's data field must be 128 bytes or fewer" — so any
real account read uses `base64`. `binary` is deprecated and is the same base58
encoding with the same 128-byte limit. The response carries `context.slot` (the
example shows `"slot": 341197053`), which is the value a scanner must store next
to the data it read, because it is the only proof of which state was read.

## 4. getProgramAccounts and its real limits

**R8.** Filters offered: `dataSize`, `memcmp` (offset + bytes, with `encoding` of
`base58`, `base64` or `bytes`), and `tokenAccountState`. The page states:
"Decoded data is limited to 128 bytes" for a `memcmp` filter, and the legacy
base58 data field is limited to 128 bytes as well. `sortResults` exists.

**R8 gives no maximum result count and no scan cost.** The page does not state a
cap on how many accounts a single call returns. The honest statement is: the
reference page gives no result cap, so the cap is a property of the RPC provider,
not of the protocol. A scanner that needs "all accounts of program X" must not
assume one call works.

## 5. simulateTransaction

**R9.** Input: the encoded transaction plus a config object with `commitment`,
`encoding`, `sigVerify`, `replaceRecentBlockhash`, `innerInstructions`,
`accounts` and `minContextSlot`.

- `replaceRecentBlockhash`: "If `true` the transaction recent blockhash will be
  replaced with the most recent blockhash (conflicts with `sigVerify`)."
- `sigVerify`: "conflicts with `replaceRecentBlockhash`", so a simulation that
  skips signature checks must also replace the blockhash.
- The response includes `logs`, `innerInstructions`, `returnData`,
  `unitsConsumed` (the example shows `1714`), and per-account returns when
  `accounts` is requested.
- Encoding: "The default `base58` encoding is capped at 1,232 bytes and cannot
  carry a v1 transaction larger than that — use `base64` for transactions over
  1,232 bytes."

That is the scanner's measurement tool: `unitsConsumed` is the only real CU
number, and it is what the priority fee should be computed from.

## 6. What the client docs do not give

- No RPC rate limits, no per-method cost table, no official "request per second"
  figure. The Agave and Firedancer pages are about running nodes, not about a
  provider's limits.
- No landing rate. No latency figure for `getSlot` or `getAccountInfo`.
- No promise that `getProgramAccounts` is served at all by a given provider.

Any number in those four categories is a provider claim, not a protocol fact, and
must be recorded with the provider's name and date.
