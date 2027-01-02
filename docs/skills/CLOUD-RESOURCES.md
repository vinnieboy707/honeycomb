# Cloud resources (free tier)

One list for every repo. Each entry says what the resource is for and its limit.
Read the limit before you plan work around it.

**Never write a token, a key or a secret URL into a file, a commit or a report.
Name where it lives instead.**

## Cloud workspace

Python 3, Node 24, git and curl are installed. Install a package with
`pip install --user`; never use `apt`. One command stops at five minutes, so
split long work into short commands and use a background log for the rest.

## Supabase

Project `cgahfflzotplqsanetbb`. Read-only SQL for ledger truth:
`chain_trade_intents`, `council_proposals`, `council_votes`, `fee_ledger`.
Writes need a human word. The connection values live in the project secrets,
not in a file.

## Chain reads

- Base: `https://base-rpc.publicnode.com`.
- Arbitrum: the public RPC.
- Solana: `https://api.mainnet-beta.solana.com`.
- Alchemy as a second source, when the first one fails.

The dRPC paid key is currently rejected by dRPC. Never build a check on it.

## Etherscan

Verified source, logs and transaction detail. Use it when a public RPC cannot
answer. The API key lives in the project secrets.

## Cloudflare

Relay `https://honeycomb-relay.chronos707.workers.dev`, Cloud Brain
`https://honeycomb-cloud-brain.chronos707.workers.dev`, KV namespace
`2974d33f0a2046e7b26d4fc2d3991939`, an hourly cron, Workers AI and R2. Deploy
only on a human word. The API token lives in the project secrets.

Exact env names from Chenzo's document, `ONEINCH_API` first: `ONEINCH_API`,
`UNISWAP_API_KEY`, `NODECLOUD_STAT_API`, `NODECLOUD_KEYS_API`, `NODECORE_API`,
`ARB_ONE_RPC`, `ARB_ONE_WSS`, `SOL_RPC`, `SOL_WSS`, `ETHERSCAN_API_KEY`,
`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACC_ID`, `CLOUDFLARE_ACCESS_KEY_ID`,
`CLOUDFLARE_SECRET_ACCESS_KEY`, `CLOUDFLARE_S3_API_ENDPOINT`,
`RELAY_KEEPER_TOKEN`, `RENDER_API_KEY`, `SUPABASE_URL`,
`NEXT_PUBLIC_SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_SERVICE_ROLE_KEY`,
`SUPABASE_SERVICE_KEY`, `SUPABASE_KEY`, `SUPABASE_KEEPER_SCHEMA`. See
`docs/CLOUDFLARE.md` for routes and deploy steps.

## MCP mindstate

The Honeycomb server on vdizzle, port 8080. Reach it through the public tunnel
URL kept in the assistant folder. Do not copy that URL into a file.

## Google Drive and Docs

The document archive. Scan it before you build anything that may already exist
there. Auth comes from the connected app, not from a file.

## GitHub API

Read code, commits and CI. GitHub Actions never runs on this account
(`runner_id` 0), so never gate work on a CI run. Read the commit, not the badge.

## Jupiter

`https://lite-api.jup.ag/swap/v1/quote` for Solana quotes. Free and no key. A
quote is not a fill: record it with its time and refuse it when it is stale.

## ntfy

Topic `chenzo-keeper-7f3a91bd` for alerts. One message per event, with the value
that triggered it. No key goes in the message body.
