# QUEUED SKILL: profit-and-positions
Not saved yet (5-skill limit per run). Save next run with cloud_manage_skills.

description: Track what the system actually earns: positions, fees paid, break-even after token-swap cost, profit since consolidation, and the report every 100 sent trades. Use when asked how much was made, where the money is, or whether a run is worth keeping.

instructions:
# Track the money, not the activity
Chain of value that must agree: on-chain numbers -> wallet holdings -> swap out -> cash. If one step disagrees, say which and stop.
Record every real send: trade hash, chain, route, size USD, entry price, gas fee, venue fees, timestamp, state. fee_ledger in Supabase cgahfflzotplqsanetbb. Empty table = no money moved, no profit.
Break-even includes token swap cost. Give cost so far, value now, price needed to be flat.
Every 100 sent trades plus lifetime: sent/refused/reverted counts, net after fees, best and worst route with n, open positions at last quote, one line on keep going or stop.
Never book profit from a quote. Never mix paper and real. Fees always subtracted. Unverifiable number marked unverified.
"How are we doing": two short lines, money moved yes/no, net after fees, the one thing that would change it.
