# R6 — chain-onboarding

Read this before you add a chain, widen a scanner, or change a chain setting.

## When this rule applies

- A file adds or edits a chain entry: a chain queue row, a chain registry, or a chain list in config. Here that is `config/council/chains.json`.
- Code adds a new scanner, a new RPC, a new explorer or a new venue for a chain.
- A reply says a chain is live, supported or ready.

## The rules

- Order: read-only scanner, measured fees, docs, policies, vote, then funding. Never reorder.
- Settings live in one place per repo. Here `config/council/chains.json` holds the cells per chain and `config/council.json` holds the chain facts. A setting in two places is a bug.
- The scanner reads and reports. It never signs and never reads a wallet.
- A chain with 0 cleared routes has proved nothing. Say that plainly.

## Never

- A chain marked live before a measured fee exists.
- A scanner that writes state on a chain it is only reading.
- A new chain setting with no policy behind it.

## Where this rule lives

- Long form for every repo that onboards a chain or widens a scanner.
