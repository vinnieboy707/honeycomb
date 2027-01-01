# VOCABULARY — the words we use, in their strictest sense

This file defines every word we use in a report, a gate, a commit, a log row or a
session. A word not in this file cannot be used to claim a result.

- Owner of this file: `CELL VP`.
- Enforced by: `python3 scripts/check_governance.py`
- State of this file: **in force** from 2026-12-12.

## The three words that matter most

| Word | Means exactly this | Does not mean | Enforced by |
| --- | --- | --- | --- |
| **Finished** | Every item on the exit gate of its session is true, each with evidence, and the session's named verify command exited 0 twice under one trace id. | "It is written." "It ran once." "It looks done." | `check_governance.py`: every session gate item needs an evidence form. |
| **Complete** | Finished, **and** deployed to its target, **and** an outside check passes (a real request from outside the process, not a local test), **and** the row in `COMPONENTS.md` carries the date and the evidence, **and** the full check was run on the current code, exited 0, and showed every test passed, strict lint clean, strict TypeScript clean and strict Python clean (each where the project uses that language or tool). A check that was not run, was skipped, or did not exit 0 means not complete. A code change after the check makes the claim out of date until the check is run again. | "Merged." "Pushed." "CI is green." "It ran once." | `check_governance.py`: a component marked `complete` needs a date, an outside check and a recorded check that exited 0 with every test passed and strict lint, strict TypeScript and strict Python clean. |
| **Verified** | A named check ran, its output is on record, and that check was shown able to fail by a red case. | "Tested by hand." "I read it." | Red case required in the same session. |

The difference in one line: **finished is a fact about code, complete is a fact about the running system.**

## Every other word

| Word | Means exactly this | Enforced by |
| --- | --- | --- |
| **Session** | A bounded block of work with one objective, one owner cell and one exit gate. Not a chat turn. | `SESSIONS.md`; the checker needs one objective per session. |
| **Objective** | One sentence with a verb and a result you can check. | The checker refuses a second sentence. |
| **Gate** | A condition that must be true before the next step may start. | Listed per session; no evidence, no move. |
| **Evidence** | A commit sha, a `cell_log` row id, or a fact read back from the database. | Memory is not evidence. `check_queue.py` and `check_governance.py`. |
| **Red case** | A test or a probe that must fail, so we know the check can catch the fault. | Recorded next to the check it covers. |
| **Trace id** | One id for one run. Every row from that run carries it. | `cell_log.write` and `cell_log.fail`. |
| **Pass / Green** | The check exited 0. Says nothing about whether the check can fail. | Never used as evidence of correctness on its own. |
| **Deployed** | The artifact runs at its target and answers one real request. | `COMPONENTS.md` row. |
| **Live** | Serving real traffic or real values. Mainnet-class by definition. | Escalation rule below. |
| **Frozen** | The hash of the file or config is recorded and no change is allowed without a vote. | `config/council.json`, `relay-worker/contract.json`. |
| **Blocked** | Waits on a named person and a written question. | `check_queue.py`: a blocked row must name Chenzo. |
| **VP** (`CELL VP`) | The cell that decides every action that is not mainnet-class, and records the decision, the rule and the evidence. | `SESSIONS.md` S-01; decision row in `cell_log`. |
| **Report** | A log row with `rule_id = 'VP-REPORT'`: what changed, the evidence, what is next. | Written every session by `CELL VP`. |
| **Escalation** | A message to Chenzo in A/B/C/D form. Only for mainnet-class actions. | See the ladder below. |
| **Mainnet-class** | Any action that touches a live chain, the live Base contract, real funds, a real secret value, a public endpoint, or deletes production data. | Goes to Chenzo. Always. |
| **Config-class** | Local work, tests, docs, CI, non-live configuration, testnet. | `CELL VP` decides and reports. Chenzo is not asked. |
| **Downtime window** | A stated start and end time during which a live surface may not answer. | Mainnet-class. Needs a letter from Chenzo. |

## Undefined words — blocked until defined

| Word | State | Rule |
| --- | --- | --- |
| **gem** | **blocked** — no definition is on record in this repo. | `CELL VP` may not act on a request that uses this word. One line from Chenzo closes this row. |

## Banned phrases

These phrases are not allowed in `SESSIONS.md`, `COMPONENTS.md`, `QUEUE.md` or a
report. The checker fails on them.

| Banned | Say this instead |
| --- | --- |
| "should work" | which check ran, and its result |
| "looks good" | the evidence id |
| "probably" | the measured fact, or "unknown" |
| "should be fine" | the gate item that passed |
| "TBD" | the blocked row and the question |
| "minor" | the effect, in one sentence, with a number |
| "quick fix" | the change, its blast radius, and the vote |

## The escalation ladder

`CELL VP` decides everything that is config-class. It writes a report.

Only a mainnet-class action reaches Chenzo, and it reaches him in this form:

```
ESCALATION <id>  <one line: what is at stake>
A. <option> — effect, risk
B. <option> — effect, risk
C. <option> — effect, risk
D. <option> — effect, risk
Default: none. Mainnet waits for a letter.
```

- He answers one letter. That is the whole message.
- `CELL VP` executes the letter, records it as a decision row, and moves on.
- A mainnet action never runs on a default, a timeout, or an assumption.

## Enforcement, stated plainly

1. These words are checked by `scripts/check_governance.py` on every push.
2. A session cannot close without evidence. A component cannot be `complete`
   without a date, an outside check and a full check run on the current code
   that exited 0 with every test passed and strict lint, strict TypeScript and
   strict Python clean (each where the project uses it).
3. A banned phrase fails the check.
4. An undefined word blocks the work, and the block is written in `QUEUE.md`.

**Limits, stated plainly.** These checks read text. They cannot prove that a
report is honest, that a deployment happened, or that a green CI run means the
product works. They prove the vocabulary and the bookkeeping hold. The running
system is proved only by an outside check, and that is what `complete` means.
