# R8 — accuracy and persistence

Read this before you print a number, report a read, retry a failure or name a price.

## Accuracy

1. Every claim a report makes carries its value, its source and the time it was read in that session. A number with no source is not printed.
2. A read that fails is reported as FAILED, with the error. It is never reported as zero, empty, none found, or "0 jobs found". An empty result from a failed or unrendered read is a defect, not an answer.
3. A source that renders its content after load must be read in a way that sees the loaded content. If the plain fetch shows an empty list, do not stop: read it again with a renderer, an API endpoint, or a second source.
4. Any number used to move money needs two independent sources. If they disagree, stop and print both, with the difference.
5. Never loosen a gate, threshold or cap to make a run pass.

## Persistence: the ladder

Each failed read or failed step climbs one rung. Never repeat the same failing method more than twice.

- Rung 1: retry the same call once after a short wait (1 s, then 3 s).
- Rung 2: same target, different method: a different host or endpoint, the JSON or API form instead of the page, a renderer instead of a plain fetch, a shell call instead of the browser, the connected app instead of a screen scrape, or the raw file instead of the summary.
- Rung 3: a second source for the same fact, named as secondary.
- Rung 4: report. What was tried, what each attempt said, what is still missing, and the single thing that would unblock it.

## Parameters

The code reads them from `docs/skills/retry-ladder.json`. That file is the only place they live. A copy of a value in a script is drift.

| Parameter | Value |
| --- | --- |
| attempts per method | 2 |
| methods per target | 3 |
| total attempts per fact | 6 |
| waits between attempts | 1 s, 3 s, 9 s |
| per-call timeout | 20 s, then 40 s on the retry |
| step budget | 300 s |

- A command that would pass 5 minutes is split into steps that each finish sooner. The partial result is kept.
- A retry never resends a payment, a transaction or an order. A send step fails closed and is reported. It is never automatically repeated.

## The code that holds it

- One accuracy module per repo carries the ladder, the FAILED reading, the two-source check and the send guard. Its path is named in `docs/skills/rule-tests.json`.
- A test that can fail is named there for each part. A part with no test is a defect, not a to-do.
- The module reads the parameters above. It does not restate them.
