# Audit mismatches: what the tests catch, and what they missed

This file answers one question, for every enforcement rule in this tree:

> When the rule drifts, does a test go red?

A test that passes is not proof. A rule is proved when you break the rule on
purpose and the test that claims to hold it fails. So each row below was
proved by mutation: the value was changed in a scratch copy of the tree, the
named test was run there, and the failure was recorded. The real tree was not
written; `scripts/mutation_proof.py` hashes each file before and after and
stops if the file moved.

## The E-series

One row per enforcement test. `did it fail` is the whole point: `no` means the
test does not hold that rule, and the row is a bug, not a note.

<!-- BEGIN DRIFT TABLE: written by scripts/mutation_proof.py. Do not edit by hand. -->

| test id | what it guards | mutated value | did it fail (yes/no) | evidence line |
| --- | --- | --- | --- | --- |
| E1 | a code change needs ceil(0.75 * voters), not half | `return count // 2 + 1` | yes | AssertionError: Lists differ: [1, 2, 2, 3, 3, 4, 4, 6] != [1, 2, 3, 3, 4, 5, 6, 8] |
| E2 | a trade needs more yes than half, never a tie | `return (count + 1) // 2` | yes | AssertionError: Lists differ: [1, 1, 2, 2, 3, 3, 4, 5] != [1, 2, 2, 3, 3, 4, 4, 6] |
| E3 | a no, an abstain and a missing vote are all not yes | `elif counts["yes"] + counts["abstain"] >= proposal["votes_needed"]:` | yes | AssertionError: 'passed' != 'blocked' |
| E4 | one owner veto or one governance veto blocks a full yes | `if owner and govern:` | yes | AssertionError: 'passed' != 'vetoed' |
| E5 | only a cell that can sign may be released to execute | `if False and voter not in EXECUTOR_CELLS:` | yes | AssertionError: True is not false |
| E6 | a passed trade is released only inside the window | `if now - _parse(closed) > window * 10:` | yes | AssertionError: True is not false |
| E7 | the dispatch refuses a chain that is not enabled | `if False and chain not in chains:` | yes | AssertionError: 'price_moved' != 'chain_not_enabled' |
| E8 | the dispatch refuses a trade with no recorded amount, route and price | `if trade is None and False:` | yes | ERROR: test_no_trade_record_is_refused_and_named (tests.test_dispatch.TestDecide.test_no_trade_record_is_refused_and_named) |
| E9 | a price move invalidates the voted hash, so the trade is refused | `if False and moved != digest:` | yes | AssertionError: 'ok' != 'price_moved' |
| E10 | a trade with no fee estimate is refused, never treated as free | `fee_value = 1.0 if fee_value <= 0:` | yes | AssertionError: 'ok' != 'no_fee_estimate' |
| E11 | a fee of zero is not a recorded estimate | `if False: return {"gate_code": "no_fee_estimate", "allowed": False}` | yes | AssertionError: 'ok' != 'no_fee_estimate' |
| E12 | the dispatch holds no signing or sending call | `CELL = "eth_sign"` | yes | AssertionError: 'eth_sign' unexpectedly found in '#!/usr/bin/env python3\n"""THE DISPATCH — the first gap in the chain, closed in code.\n\n hunter proposes |
| E13 | every contract writer checks the token before it writes | `if false then` | yes | AssertionError: False is not true : chain_observation_write writes before it checks the token |
| E14 | a loop door derives the cell from the project, never from the caller | `v_cell := upper(v_project);` | yes | AssertionError: Regex didn't match: "v_cell\\s*:=\\s*'CELL '\\s*\\/\\/\\s*upper\\(" not found in "function public.loop_event_write(\n p_project text,\n p_kin |
| E15 | trust follows the machine: three local projects, the relay is not one | `LOCAL_PROJECTS = ("chronos", "block_recovery", "honeycomb", "relay")` | yes | AssertionError: Tuples differ: ('chronos', 'block_recovery', 'honeycomb', 'relay') != ('chronos', 'block_recovery', 'honeycomb') |
| E16 | a trusted write still names the project that wrote it | `values (coalesce(nullif(p_project, ''), 'relay'), coalesce(p_kind, 'status'), v_severity,` | yes | AssertionError: 'values (v_project,' not found in "function public.loop_event_write(\n p_project text,\n p_kind text,\n p_severity text,\n p_subject t |
| E17 | a table the contract names and the database lacks is red | `if present and expected and False:` | yes | AssertionError: ('table_missing', 'chain_fills') not found in [] |
| E18 | a checkpoint whose command exits non-zero is red, never a fake green | `if False and finished.returncode != expected:` | yes | AssertionError: True is not False |
| E19 | an escalation to Chenzo carries no default answer | `if option.get("default") and option.get("recommended"):` | yes | AssertionError: VPRefused not raised |

19 of 19 rows fail on drift. The working tree at `e5a202a`, run by `python3 scripts/mutation_proof.py --write-doc`.

<!-- END DRIFT TABLE -->




## How to run it

```
python3 scripts/mutation_proof.py            # every row, table on screen
python3 scripts/mutation_proof.py --only E5  # one row
python3 scripts/mutation_proof.py --write-doc  # also rewrite the table above
```

Exit 0 means every row's test passed in a clean copy and then failed once the
value drifted. Exit 1 means at least one row did not fail, or the baseline was
red before any change. Exit 2 means a row names text that is no longer in the
file it guards, which is itself a finding: the proof went stale.

The copy lives in a temporary directory and is deleted at the end of the row.
Nothing here writes, signs, sends, or calls a contract.

## What the E-series covers

| area | rows | rule |
| --- | --- | --- |
| the vote gate | E1–E4 | 75% for a code change, half plus one for a trade, a no or an abstain is not a yes, a veto beats a full yes |
| the release gate | E5–E6 | only a signing cell is released, and only inside the window |
| the dispatch | E7–E12 | a disabled chain, a missing trade record, a moved price, a missing fee, a zero fee and a signing call are all refused |
| the database doors | E13, E16 | a writer checks the token before it writes, and the row still names its project |
| the event loop | E14–E15 | the door derives the cell from the project, and trust follows the machine |
| the checkers | E17–E19 | a missing contract table, a non-zero checkpoint and an escalation with a default are all red |

## Mismatches this proof found

Six findings. Each one says what was wrong and what changed.

1. **The E-series did not exist.** The enforcement rules had tests, but nobody
   had proved those tests fail when the rule drifts. `scripts/mutation_proof.py`
   now breaks 19 values in a scratch copy of the tree, and every row failed as
   it should. The table above is that run.
2. **A missing fee was not a refusal.** `scripts/dispatch_trade.py` checked the
   chain, the trade record, the price and the hash, and never the cost, so a
   trade whose fee was not recorded was released as if it were free. Fixed with
   a `no_fee_estimate` refusal and two tests (E10, E11).
3. **The audit recording was stale.** It was captured before the contract, loop
   and queue tables existed, so the `CELL SUPABASE` checkpoint was red on 14
   tables that are live. Re-captured through the read-only connector: 55 tables,
   22 views, 11 gated writers, 0 findings.
4. **Two live money tables were outside the audit.** `chain_trade_intents` and
   `fee_ledger` exist in the database and no check named them. Both are now on
   the expected list and in `docs/CONTRACT.md`, so dropping either turns the
   audit red.
5. **One test was a recording, not a rule.**
   `test_the_saved_answer_is_green_and_shows_the_gates` asserted exactly four
   gated writers. There are eleven. It now names all eleven, so a new writer or
   a removed gate changes the list and fails the test.
6. **The readiness gate is new.** `scripts/readiness.py` turns the promises in
   this file into 12 lines that each come from a check. Two are red today: the
   fee ledger has no writer, and the executor guard is outside this tree.

## What is still not proven

- No row here proves a rule that lives in another project. The executor's gas
  and balance refusal is in `../aave-keeper-base`, and this chat must not touch
  it.
- No row here calls the database. The doors are proved as text and as a
  recording, not by a refused write against the live project.
