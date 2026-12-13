# SOL-LEND-05 — Lending and liquidations: Kamino, MarginFi (Project 0), Solend (Save), flash loans

- doc_id: `SOL-LEND-05`
- Chain: `solana`
- Owner cell: `CELL SOL-DOCS`
- Fetch date for every source below: **2026-12-13**
- doc hash: see `00-index.md`

Kamino's documentation site answered **HTTP 403** with a Cloudflare challenge to
every request. Its numbers below come from the official program source
`Kamino-Finance/klend` at commit `c3258aaab68c1820fb0e34cab33d0d5e09ebf118`
(2026-12-02). Marginfi now documents itself as "Project 0 (P0)" on
`docs.marginfi.com`, built on `mrgnLendv2`. `docs.solend.fi` answered **HTTP 400**;
the protocol now documents as "Save (formerly Solend)" on `docs.save.finance`.

## Sources in this file

| id | Source | Page URL | Fetched |
| --- | --- | --- | --- |
| D1 | Kamino klend — constants | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/utils/consts.rs | 2026-12-13 |
| D2 | Kamino klend — liquidation operations | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/liquidation_operations.rs | 2026-12-13 |
| D3 | Kamino klend — reserve config fields | https://github.com/Kamino-Finance/klend/blob/c3258aaa/programs/klend/src/state/reserve.rs | 2026-12-13 |
| D4 | Project 0 (MarginFi) — Liquidation | https://docs.marginfi.com/protocol-overview/liquidation | 2026-12-13 |
| D5 | Project 0 — Liquidating Accounts (guide) | https://docs.0.xyz/llms.mdx/guides/liquidating-accounts | 2026-12-13 |
| D6 | Save (formerly Solend) — Liquidations | https://docs.save.finance/getting-started/liquidations | 2026-12-13 |
| D7 | Save — Parameters | https://docs.save.finance/protocol/parameters | 2026-12-13 |
| D8 | Save — Limits | https://docs.save.finance/protocol/limits | 2026-12-13 |
| D9 | Save — Flash Loans | https://docs.save.finance/developers/flash-loans | 2026-12-13 |
| D10 | Save — Liquidators | https://docs.save.finance/developers/liquidators | 2026-12-13 |

---

## 1. Kamino (klend): a close factor of 20%, a bonus set per reserve

**D1.** Two constants decide the size of a liquidation:

```
pub const LIQUIDATION_CLOSE_FACTOR: u8 = 20;
pub const MAX_LIQUIDATABLE_VALUE_AT_ONCE: u64 = 500_000;
```

`LIQUIDATION_CLOSE_FACTOR` is initialised into the market as
`liquidation_max_debt_close_factor_pct` (D2 references
`market.get_liquidation_max_debt_close_factor()`), so **20 percent of the debt
market value** is the default ceiling on one liquidation.
`MAX_LIQUIDATABLE_VALUE_AT_ONCE` is initialised as
`max_liquidatable_debt_market_value_at_once` = **500,000** in market value units:
no single liquidation may close more debt than that.

**D2, `calculate_liquidation_bonus`.** There is no single Kamino bonus number, and
this is the honest reading of the source. The bonus is computed per pair of
reserves from config fields (D3): `min_liquidation_bonus_bps`,
`max_liquidation_bonus_bps`, `bad_debt_liquidation_bonus_bps`, and
`protocol_liquidation_fee_pct`. The algorithm:

1. If `user_no_bf_ltv >= 0.99`, the position is near bad debt: use
   `min(collateral.bad_debt_liquidation_bonus_bps, debt.bad_debt_liquidation_bonus_bps)`,
   raised to at least the gap to bad debt (`1 - user_no_bf_ltv`).
2. Otherwise the unhealthy factor is `user_ltv - max_allowed_ltv`.
3. `max_bonus_bps = max(collateral.max, debt.max)`, capped by the elevation
   group's `max_liquidation_bonus_bps`.
4. `min_bonus = max(max(collateral.min, debt.min), unhealthy_factor)` — the
   bonus is at least the reserve floor and at least how unhealthy the account is.
5. The result is `min(min_bonus, max_bonus)`, then clipped again against the
   distance to bad debt.

So Kamino pays **more** bonus the further past the liquidation threshold the
account is, inside a per-reserve floor and ceiling. A scanner that stores one
"Kamino bonus" number will be wrong on most obligations. The two numbers that do
exist in source are the close factor (20%) and the per-liquidation cap (500,000
market value).

## 2. MarginFi / Project 0: 2.5% classic, up to 10% receivership

**D4.** Eligibility: "An account is eligible for liquidation when its Maintenance
health drops below zero":

```
Maintenance Health = Sum(Asset Value * Maintenance Asset Weight)
                   - Sum(Liability Value * Maintenance Liability Weight) < 0
```

"Weights discount collateral (below 1.0) and inflate debt (at or above 1.0), so
this check is more permissive than the Initial check used for new borrows."
Liquidation is "open and permissionless".

**Classic liquidation** (`lending_account_liquidate`): the liquidator must hold
their own P0 account. "If a liquidator reclaims $A in assets, they only have to
assume (1 - 0.025) * A in liabilities. The liquidator keeps this 2.5% premium."
And: "The borrower only receives a debt repayment of (1 - 0.025 - 0.025) * A. The
additional 2.5% goes to the insurance fund." Two constraints that shape every
trade:

- "Classic liquidation cannot raise an account's health above zero. The
  liquidator can only bring health up to zero at most, preventing
  over-liquidation."
- Seizing too much "will cause the instruction to fail."

**Receivership liquidation** (`start_liquidation` / `end_liquidation`): the
liquidator "temporarily takes control of the unhealthy account". Shape:
`start_liquidation` → withdraw A → swap A to B (Jupiter) → repay B →
`end_liquidation`. Advantages the page states: no collateral and no account
needed, "Up to 10% (configurable by the global fee admin via
`FeeState.liquidation_max_fee`), vs 2.5% in classic", and no slippage risk because
the transaction aborts if no profitable route exists. Profit rule:

```
Seized <= Repaid * (1 + max_fee)
```

`start_liquidation` "must be the first instruction in the transaction".

**D5 (guide).** "Start at 70-80% of the theoretically liquidatable amount." Plus
the operational facts: most liquidators keep an inventory of accounts "with 500k+
accounts"; "Build a large LUT pool. Lookup Tables are essential for fitting
liquidation + swap into Solana's transaction size limits"; and "Liquidation is not
inherently profitable."

## 3. Solend / Save: repay 20%, 5% bonus

**D6.** "When your account is open to being liquidated, our Third Party
Liquidators will repay 20% of your loans by selling the equivalent amount in
Collateral. The liquidators will also collect an additional 5% on the amount (20%)
they liquidated, as a bounty to secure our protocol."

The page's own worked example: a $1,600 (20%) repayment against an $8,000 BTC
loan, "$1,600 from the collateral USDC supply to cover the BTC, then collects an
additional 5% ($80) as a bonus". Health is computed from Pyth (main) and
Switchboard (backup) oracles, and the liquidation threshold is the weighted
average of the deposited assets' thresholds.

**D7 (parameters).** Names the per-reserve fields, including "Liquidation penalty
— % of your liquidated collateral to incentivize liquidators", "Liquidation
threshold", and "Flash loan fee — Origination fee Solend keeps when you borrow via
flash loan". The page does **not** print the current values; it points at the
on-chain config for them.

**D8 (limits).** "An account can have at most 6 positions. A position is any
supplied or borrowed asset. This limit is due to the Solana compute limit, since
attempting to enter more positions would cause the transaction to fail."

**D10 (liquidators).** "We rely on third party liquidators, which means anyone can
become a liquidator." The page links the reference liquidator repo and gives no
numbers.

## 4. What a flash loan looks like on Solana

There is no protocol-level "flash loan" primitive in the Solana runtime. The
atomicity is the transaction's: if any instruction fails, the whole transaction
reverts and nothing moved. What each protocol documents:

**D4 (MarginFi/P0)** answers "Can I use a flashloan in liquidation?" with "Yes",
and gives the shape:

```
Start flashloan
Liquidate user
Withdraw asset A from liquidator account
Swap A to debt B on e.g. Jupiter
Repay debt B
End flashloan
```

with the honest caveat: "In practice, this is considerably difficult to pack into
a single transaction." Its receivership path needs no loan at all, because the
liquidator never holds the collateral.

**D9 (Save/Solend)** is explicit that its flash loan is limited: "Currently, this
version of flash loan implementation for Solend exists, but functionality is
limited due to the reentrancy of Solana transactions, where Program A calls
Program B, and etc." It points at the processor code and an open pull request,
and says the safe version is still being worked on.

**The cost that makes or breaks it.** A flash-loan liquidation must fit
pre-fund + repay in one 1,232-byte message and 1,400,000 CU. Every account it
touches must exist, and a missing debt-token ATA must be created inside the same
transaction (rent-exempt minimum applies, see `03-programs.md`). D5 and D1 both
show where teams hit this wall: lookup tables, and a 500,000 market-value cap on
one liquidation.

## 5. The differences that matter, side by side

| | Kamino (klend) | MarginFi / P0 | Save (Solend) |
| --- | --- | --- | --- |
| Close size | 20% of debt value by default; cap 500,000 market value per liquidation | classic: health to zero, no fixed close factor stated; receivership: profit capped by `liquidation_max_fee` | 20% of loans |
| Liquidator bonus | computed per pair, between reserve min/max bps, scaled by how unhealthy the account is | 2.5% classic premium; up to 10% receivership | 5% on the liquidated amount |
| Protocol cut | `protocol_liquidation_fee_pct` per reserve | 2.5% of the seized value to the insurance fund (classic) | the 5% bounty is the whole stated incentive |
| Capital needed | collateral, or receivership with SOL for fees only | classic needs a P0 account; receivership needs no account | collateral, or a limited flash loan |
| Stated limit | one liquidation ≤ 500,000 market value | classic cannot over-liquidate | max 6 positions per account |

**Every number above is from a source listed at the top of this file.** Where a
source gives none, this file says so rather than filling the gap.
