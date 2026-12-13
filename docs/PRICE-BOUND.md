# The price bound: how to re-measure it

`honeycomb/prices.py` holds one number that decides whether a price may be used:

```python
MAX_DIVERGENCE_BPS = 70
```

It is a ceiling on how far two price sources may differ before the trade waits.
It is measured, not guessed, and it is provisional until it is measured again on
a longer window. This page has the two commands and the rule for changing it.

## 1. Sample for an hour

```bash
cd <repo>
python3 scripts/price_sample.py --out /tmp/prices.jsonl --duration 3600
```

The sampler reads the token list from `aave-keeper-base` `src/flash.ts`, the
same file the keeper takes its `SWAP_PATHS` from, so the sample is on the real
route. It asks the three sources named in `config/price_sources.json`, one fresh
read each, and writes one JSON line per token and source per round:

```json
{"at": "2026-12-13T23:37:38Z", "round": 1, "token": "WETH",
 "address": "0x4200...0006", "source": "dexscreener", "price": 1473.8,
 "fresh": true, "cached": false, "age_s": 0.0, "error": null}
```

A rate limit or a failed read is a line with `"price": null` and
`"error": "http_429"`, never a missing round. The sampler does not use the price
cache: a cached value would make two sources look closer than they are. It signs
nothing, sends nothing, and prints no key.

Options: `--gap 20` sets the seconds between rounds, `--rounds 6` stops after six
rounds for a short check, `--flash /tmp/flash.ts` reads a local copy of the
keeper source instead of the GitHub API (this needs no key), `--repo` and
`--timeout` change the source and the per-read limit.

## 2. Recompute the bound

```bash
python3 scripts/price_bound.py /tmp/prices.jsonl
```

It prints, per token, the paired rounds `n`, the p50, p95 and max spread in bps,
then one recommended bound: the widest p99 times a margin of 1.5, rounded up. It
reads the file and nothing else. It edits no source and changes no constant.

It refuses, with exit 2 and no number, when the file is empty, when a line is
not JSON, or when no round has two prices for any token.

## 3. Change the bound by hand

A bound change is a deliberate step. Do not let a script write the constant.

1. Run the sample over at least an hour, more if a source rate-limits a lot.
2. Run the recompute and read the per-token table.
3. If any token has fewer than 20 paired rounds, sample longer first.
4. Paste the new table, the window, the sources, the date and the new number into
   the comment above `MAX_DIVERGENCE_BPS`, and into
   `docs/skills/R4-measured-edge.md`.
5. Name a token that had no pair instead of replacing it with another token.
6. Commit the code change and the pasted measurement together, so the number and
   its evidence never travel apart.

A wider bound lets more trades through and catches fewer wrong providers. A
narrower bound refuses more trades. The measurement decides, not the wish.

## The measurement in place now

2026-12-13, window 23:37:38Z to 23:39:00Z (82 s), sources Dexscreener,
GeckoTerminal and DefiLlama, ten Base tokens from the keeper's `SWAP_PATHS`.
54 paired rounds over 9 tokens; USDbC had no pair and is left out. Widest
closest pair 46.26 bps (wstETH), so 46.26 x 1.5 = 69.4, rounded to 70 bps.
Provisional: the window is 82 s, and GeckoTerminal answered `http_429` on 50 of
60 reads.
