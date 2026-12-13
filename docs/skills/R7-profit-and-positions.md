# R7 — profit-and-positions

Read this before you book a profit, write a PnL total, or state a break-even number.

## When this rule applies

- Code computes profit, PnL, a realised total, a break-even, or a position value.
- A report, a ledger row, a record export or a reply states an amount of money.
- Code mixes a paper run with a real run, or a quote with a fill.

## The rules

- On-chain numbers, wallet holdings, the swap out and the cash: every step must agree.
- Never book profit from a quote. Only a fill counts. Never mix paper and real runs.
- Break-even includes the token swap cost, not only gas.
- Report every 100 sent trades plus a lifetime summary. State what is still open.

## Never

- A profit figure with no fill behind it.
- A break-even that counts gas only.
- A summary that hides an open position. Name it.

## Where this rule lives

- Long form for every repo that books profit, holds a position, or reports PnL.
