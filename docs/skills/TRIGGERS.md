# Trigger table — read the row before you start

One row per moment. Find the thing you are about to touch, then read the rule
file in the last column. The long form is the authority. The folder `AGENTS.md`
files carry the local paths.

| Trigger | Where it lives | Rule file |
| --- | --- | --- |
| A signature, a send, an allowance or a deploy. None of that happens in this repo: it reads the chain and never signs. | `honeycomb/vp.py` (no key, no signer), `honeycomb/council.py` (`may_execute` is a yes or a no, not a send) | `docs/skills/R1-money-safe-coding.md` |
| A key, a token or a secret name is read, stored or printed | `honeycomb/secrets.py`, `honeycomb/vault.py`, `supabase/sql/secrets.sql` | `docs/skills/R1-money-safe-coding.md` |
| A write to a ledger table: `chain_trade_intents`, `council_proposals`, `council_votes`, `fee_ledger`, `trade_dispatch` | `honeycomb/council.py`, `honeycomb/fees.py`, `supabase/sql/*.sql` | `docs/skills/R2-honeycomb-ops.md` |
| A vote count, a VP read, or a "did it pass" decision | `honeycomb/vp.py`, `honeycomb/council.py`, `config/council/*.json`, `config/payload/*.json` | `docs/skills/R2-honeycomb-ops.md` |
| A dispatch of a passed proposal | `scripts/dispatch_trade.py`, `scripts/readiness.py` | `docs/skills/R2-honeycomb-ops.md` |
| A route, a venue, a pool, a probe size or a fee line | `honeycomb/router.py`, `honeycomb/fees.py`, `scripts/fee_consistency.py`, `config/policy_rules.json` | `docs/skills/R4-measured-edge.md` |
| Anything under canon, a claims list or a not-fetched list | `canon/solana/*.md`, `docs/solana-readme.md`, `scripts/render_docs.py` | `docs/skills/R5-doc-to-policy.md` |
| A new chain, a new scanner, or a chain setting | `config/queue/chains.json`, `config/council/chains.json`, `honeycomb/scanner.py`, `honeycomb/candles.py` | `docs/skills/R6-chain-onboarding.md` |
| A profit, a PnL total, a break-even, or "money moved" | `honeycomb/fees.py`, `scripts/fee_consistency.py`, `config/live_catalog.json` | `docs/skills/R7-profit-and-positions.md` |

## The four facts, in one place

- Chain: Base, chain id 8453.
- Live contract: `0xb157626af1AFC4438222895540Fad665D97C807d`. Read only here.
- RPC: `https://base-rpc.publicnode.com` first.
- Secrets: Supabase `cgahfflzotplqsanetbb`, `public.cell_secret_cells`, `cell_secret_get()`.

## Auto-triggers

The skill this repo needs most is `docs/skills/R2-honeycomb-ops.md`: the council, the
vote count and the ledger live here. The table routes every one of these words to the
skill that must be read before the first edit, and to its one hard stop.

| Trigger word or phrase | Skill file it activates | The one hard stop |
| --- | --- | --- |
| transaction, send, sign, deploy, approve, allowance, wallet, key, mainnet, real money, gas, nonce, Termux | `docs/skills/R1-money-safe-coding.md` | This repo holds no signer. A dispatch is a row and a check, never a signature. |
| cap, floor, pause | `docs/skills/R1-money-safe-coding.md` | No cap raise, floor cut or pause removal without a human word. |
| keeper, liquidation, bot | `docs/skills/R2-honeycomb-ops.md` | A keeper state is read from its row; a stale heartbeat is a refusal, not a green. |
| ingest, docs, canon, cite | `docs/skills/R5-doc-to-policy.md` | A claim without its URL and date is removed, not softened. |
| fee, limit, parameter, policy | `docs/skills/R5-doc-to-policy.md` | A hard number that a policy depends on is re-read from its source before it is used. |
| profit, edge, spread, gap, arbitrage, route, venue, bps, slippage, net, ROI | `docs/skills/R4-measured-edge.md` | Never book profit from a quote; the chain read and the ledger row must agree. |
| a new chain, bring it live, widen the scanner, how far has it got | `docs/skills/R6-chain-onboarding.md` | A chain that is not in `config/queue/chains.json` is not a fact. |

`docs/skills/doc-to-policy.md` and `docs/skills/profit-and-positions.md` are the working
checklists beside these rule files. The rule file stays the authority.
