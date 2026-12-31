#!/usr/bin/env python3
# PURPOSE: Operator script that runs mutation proof for honeycomb.
"""THE DRIFT PROOF — every enforcement test must fail when its value drifts.

A test that passes is not proof. A test that fails when the rule it guards is
broken is proof. This script breaks each rule on purpose, in a scratch copy of
the tree, and records what happened.

    python3 scripts/mutation_proof.py              run every row, print the table
    python3 scripts/mutation_proof.py --write-doc  also write the table into
                                                   docs/AUDIT-MISMATCHES.md
    python3 scripts/mutation_proof.py --only E5    run one row, by id

How one row runs:

    1. copy the tree into a temporary directory (the real tree is never written)
    2. the named test must pass in the copy, before any change, or the row is
       reported as no_baseline and the run is red
    3. replace the exact text named in the row with the drifted text
    4. run the named test in the copy; the row passes only when the test fails
    5. throw the copy away

Exit codes:

    0   every row's test passed before the change and failed after it
    1   at least one row did not fail, or its test failed before the change
    2   a row names text that is no longer in the file

Standard library only. No network, no key, no database. A mutation is text in a
temporary copy; nothing here signs, sends or calls a contract.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, "docs", "AUDIT-MISMATCHES.md")
BEGIN = "<!-- BEGIN DRIFT TABLE: written by scripts/mutation_proof.py. Do not edit by hand. -->"
END = "<!-- END DRIFT TABLE -->"
SKIP = (".git", "__pycache__", "*.pyc", "node_modules", ".checkout", ".venv", "*.db")

# One row per enforcement rule that a test claims to hold. `old` must appear in
# `file`, or the row is red: a proof of a broken claim is not a proof.
ROWS: List[Dict[str, Any]] = [
    {
        "id": "E1",
        "guards": "a code change needs ceil(0.75 * voters), not half",
        "file": "honeycomb/council.py",
        "old": "return (3 * count + 3) // 4",
        "new": "return count // 2 + 1",
        "test": "tests.test_council.TestThresholds."
                "test_code_change_rounds_up_at_small_voter_counts",
    },
    {
        "id": "E2",
        "guards": "a trade needs more yes than half, never a tie",
        "file": "honeycomb/council.py",
        "old": "    return count // 2 + 1",
        "new": "    return (count + 1) // 2",
        "test": "tests.test_council.TestThresholds.test_trade_needs_more_than_half",
    },
    {
        "id": "E3",
        "guards": "a no, an abstain and a missing vote are all not yes",
        "file": "honeycomb/council.py",
        "old": 'elif counts["yes"] >= proposal["votes_needed"]:',
        "new": 'elif counts["yes"] + counts["abstain"] >= proposal["votes_needed"]:',
        "test": "tests.test_council.TestThresholds."
                "test_two_yes_and_one_abstain_blocks_a_code_change",
    },
    {
        "id": "E4",
        "guards": "one owner veto or one governance veto blocks a full yes",
        "file": "honeycomb/council.py",
        "old": "if owner or govern:",
        "new": "if owner and govern:",
        "test": "tests.test_council.TestVeto.test_an_owner_veto_beats_a_full_yes",
    },
    {
        "id": "E5",
        "guards": "only a cell that can sign may be released to execute",
        "file": "honeycomb/council.py",
        "old": "        if voter not in EXECUTOR_CELLS:",
        "new": "        if False and voter not in EXECUTOR_CELLS:",
        "test": "tests.test_council.TestTheGate.test_a_cell_that_cannot_sign_says_no",
    },
    {
        "id": "E6",
        "guards": "a passed trade is released only inside the window",
        "file": "honeycomb/council.py",
        "old": "            if now - _parse(closed) > window:",
        "new": "            if now - _parse(closed) > window * 10:",
        "test": "tests.test_council.TestTheGate.test_a_trade_closed_too_long_ago_says_no",
    },
    {
        "id": "E7",
        "guards": "the dispatch refuses a chain that is not enabled",
        "file": "scripts/dispatch_trade.py",
        "old": "    if chain not in chains:",
        "new": "    if False and chain not in chains:",
        "test": "tests.test_dispatch.TestDecide.test_a_chain_that_is_not_enabled_is_refused",
    },
    {
        "id": "E8",
        "guards": "the dispatch refuses a trade with no recorded amount, route and price",
        "file": "scripts/dispatch_trade.py",
        "old": "    if not trade:",
        "new": "    if trade is None and False:",
        "test": "tests.test_dispatch.TestDecide.test_no_trade_record_is_refused_and_named",
    },
    {
        "id": "E9",
        "guards": "a price move invalidates the voted hash, so the trade is refused",
        "file": "scripts/dispatch_trade.py",
        "old": "    if moved != digest:",
        "new": "    if False and moved != digest:",
        "test": "tests.test_dispatch.TestDecide."
                "test_a_hash_that_does_not_match_today_price_is_refused",
    },
    {
        "id": "E10",
        "guards": "a trade with no fee estimate is refused, never treated as free",
        "file": "scripts/dispatch_trade.py",
        "old": "        return {\"gate_code\": \"no_fee_estimate\", \"allowed\": False}\n"
               "    if fee_value <= 0:",
        "new": "        fee_value = 1.0\n    if fee_value <= 0:",
        "test": "tests.test_dispatch.TestDecide.test_no_fee_estimate_is_refused_and_named",
    },
    {
        "id": "E11",
        "guards": "a fee of zero is not a recorded estimate",
        "file": "scripts/dispatch_trade.py",
        "old": "    if fee_value <= 0:\n"
               "        return {\"gate_code\": \"no_fee_estimate\", \"allowed\": False}",
        "new": "    if False:\n"
               "        return {\"gate_code\": \"no_fee_estimate\", \"allowed\": False}",
        "test": "tests.test_dispatch.TestDecide.test_a_fee_of_zero_is_not_a_recorded_estimate",
    },
    {
        "id": "E12",
        "guards": "the dispatch holds no signing or sending call",
        "file": "scripts/dispatch_trade.py",
        "old": 'CELL = "CELL VP"',
        "new": 'CELL = "eth_sign"',
        "test": "tests.test_dispatch.TestNoKey.test_the_dispatch_holds_no_signing_call",
    },
    {
        "id": "E13",
        "guards": "every contract writer checks the token before it writes",
        "file": "supabase/sql/contract.sql",
        "old": "  if public.council_gate(p_cell, p_token) is not null then",
        "new": "  if false then",
        "test": "tests.test_contract.TestContractSql."
                "test_every_writer_checks_the_token_before_it_writes",
    },
    {
        "id": "E14",
        "guards": "a loop door derives the cell from the project, never from the caller",
        "file": "supabase/sql/project_loop.sql",
        "old": "    v_cell := 'CELL ' || upper(v_project);",
        "new": "    v_cell := upper(v_project);",
        "test": "tests.test_loop_roles.TestOneTokenCannotBeAnother."
                "test_one_project_token_cannot_write_for_another",
    },
    {
        "id": "E15",
        "guards": "trust follows the machine: three local projects, the relay is not one",
        "file": "honeycomb/loop.py",
        "old": 'LOCAL_PROJECTS = ("chronos", "block_recovery", "honeycomb")',
        "new": 'LOCAL_PROJECTS = ("chronos", "block_recovery", "honeycomb", "relay")',
        "test": "tests.test_loop_roles.TestTrust."
                "test_the_local_projects_are_the_three_on_his_own_machines",
    },
    {
        "id": "E16",
        "guards": "a trusted write still names the project that wrote it",
        "file": "supabase/sql/project_loop.sql",
        "old": "  values (v_project, coalesce(p_kind, 'status'), v_severity,",
        "new": "  values (coalesce(nullif(p_project, ''), 'relay'), "
               "coalesce(p_kind, 'status'), v_severity,",
        "test": "tests.test_loop_roles.TestTrust."
                "test_a_service_role_write_names_its_project_and_needs_no_token",
    },
    {
        "id": "E17",
        "guards": "a table the contract names and the database lacks is red",
        "file": "scripts/supabase_audit.py",
        "old": "    if present and expected:",
        "new": "    if present and expected and False:",
        "test": "tests.test_contract.TestExpectedTables."
                "test_a_missing_contract_table_fails_the_audit",
    },
    {
        "id": "E18",
        "guards": "a checkpoint whose command exits non-zero is red, never a fake green",
        "file": "scripts/check_checkpoints.py",
        "old": "    if finished.returncode != expected:",
        "new": "    if False and finished.returncode != expected:",
        "test": "tests.test_checkpoints.TestRunRow.test_a_non_zero_exit_fails",
    },
    {
        "id": "E19",
        "guards": "an escalation to Chenzo carries no default answer",
        "file": "honeycomb/vp.py",
        "old": 'if option.get("default") or option.get("recommended"):',
        "new": 'if option.get("default") and option.get("recommended"):',
        "test": "tests.test_vp.TestEscalate.test_an_option_with_a_default_is_refused",
    },
]


def digest(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def copy_tree(destination: str) -> None:
    shutil.copytree(ROOT, destination,
                    ignore=shutil.ignore_patterns(*SKIP))


def run_test(where: str, name: Any, timeout: int = 180) -> Dict[str, Any]:
    names = list(name) if isinstance(name, (list, tuple)) else [name]
    finished = subprocess.run(
        [sys.executable, "-m", "unittest", "-v"] + names,
        cwd=where, capture_output=True, text=True, timeout=timeout,
    )
    blob = (finished.stdout or "") + (finished.stderr or "")
    return {"code": finished.returncode, "output": blob}


def evidence_line(output: str) -> str:
    """The one line that says why the test failed. Never a made-up one."""
    for line in output.splitlines():
        clean = line.strip()
        if "AssertionError" in clean:
            return clean.replace("|", "/")[:160]
    for line in output.splitlines():
        clean = line.strip()
        if clean.startswith("FAIL:") or clean.startswith("ERROR:"):
            return clean.replace("|", "/")[:160]
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return (lines[-1] if lines else "no output").replace("|", "/")[:160]


def baseline(names: List[str]) -> Dict[str, Any]:
    """Every named test must pass in a clean copy, or a failure proves nothing."""
    with tempfile.TemporaryDirectory(prefix="drift-base-") as scratch:
        tree = os.path.join(scratch, "tree")
        copy_tree(tree)
        return run_test(tree, names)


def prove(row: Dict[str, Any], timeout: int = 180) -> Dict[str, Any]:
    target = os.path.join(ROOT, row["file"])
    result = {"id": row["id"], "guards": row["guards"], "file": row["file"],
              "mutated": "", "failed": None, "evidence": "", "code": ""}
    if not os.path.exists(target):
        result.update(code="file_missing", evidence=row["file"] + " is not here")
        return result
    before = digest(target)
    with open(target, "r", encoding="utf-8") as handle:
        body = handle.read()
    hits = body.count(row["old"])
    if hits == 0:
        result.update(code="text_missing",
                      evidence="the text to drift is not in " + row["file"])
        return result

    result["mutated"] = row["new"]

    with tempfile.TemporaryDirectory(prefix="drift-") as scratch:
        tree = os.path.join(scratch, "tree")
        copy_tree(tree)
        copy_path = os.path.join(tree, row["file"])
        with open(copy_path, "r", encoding="utf-8") as handle:
            copied = handle.read()
        with open(copy_path, "w", encoding="utf-8") as handle:
            handle.write(copied.replace(row["old"], row["new"], 1))
        answer = run_test(tree, row["test"], timeout)

    if digest(target) != before:
        result.update(code="tree_changed",
                      evidence="the real file changed during the run")
        return result

    if answer["code"] == 0:
        result.update(code="did_not_fail", failed=False,
                      evidence="the test still passed after the drift")
    else:
        result.update(code="failed", failed=True,
                      evidence=evidence_line(answer["output"]))
    return result


def render(results: List[Dict[str, Any]], commit: str) -> List[str]:
    lines = [
        BEGIN,
        "",
        "| test id | what it guards | mutated value | did it fail (yes/no) | evidence line |",
        "| --- | --- | --- | --- | --- |",
    ]
    for result in results:
        # One row is one line. A newline inside a cell breaks the table, and a
        # broken row is a row the readiness gate reads as a NO.
        mutated = " ".join(str(result["mutated"]).split())
        evidence = " ".join(str(result["evidence"]).split())
        lines.append("| {} | {} | `{}` | {} | {} |".format(
            result["id"], result["guards"], mutated,
            "yes" if result["failed"] is True else "NO", evidence))
    proven = sum(1 for r in results if r["failed"] is True)
    lines += [
        "",
        "{} of {} rows fail on drift. The working tree at `{}`, run by "
        "`python3 scripts/mutation_proof.py --write-doc`.".format(
            proven, len(results), commit),
        "",
        END,
    ]
    return lines


def write_doc(results: List[Dict[str, Any]], commit: str) -> None:
    with open(DOC, "r", encoding="utf-8") as handle:
        doc = handle.read()
    if BEGIN not in doc or END not in doc:
        raise SystemExit("docs/AUDIT-MISMATCHES.md has no drift table markers")
    head = doc.split(BEGIN)[0]
    tail = doc.split(END, 1)[1]
    body = "\n".join(render(results, commit)) + "\n"
    with open(DOC, "w", encoding="utf-8") as handle:
        handle.write(head + body + tail)


def git_commit() -> str:
    try:
        finished = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                                  cwd=ROOT, capture_output=True, text=True)
        return finished.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="prove each rule fails on drift")
    parser.add_argument("--write-doc", action="store_true")
    parser.add_argument("--only", default="")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)

    rows = [row for row in ROWS if not args.only or row["id"] == args.only]
    if not rows:
        print("FAIL no row matches {!r}".format(args.only))
        return 2

    print("baseline: the named tests must pass before any change")
    start = baseline([row["test"] for row in rows])
    if start["code"] != 0:
        print("FAIL the baseline is red, so a later failure proves nothing")
        print(evidence_line(start["output"]))
        return 1
    print("ok   baseline: {} test(s) pass in a clean copy".format(len(rows)))

    results = [prove(row, args.timeout) for row in rows]
    print("")
    print("{:<4} {:<62} {:<6} {}".format("id", "what it guards", "failed", "evidence"))
    for result in results:
        verdict = {True: "yes", False: "NO"}.get(result["failed"], result["code"])
        print("{:<4} {:<62} {:<6} {}".format(
            result["id"], result["guards"][:62], verdict, result["evidence"]))

    bad = [r for r in results if r["failed"] is not True]
    print("")
    print("{} of {} rows fail when their value drifts".format(
        len(results) - len(bad), len(results)))

    if args.write_doc and not bad:
        write_doc(results, git_commit())
        print("wrote the table into docs/AUDIT-MISMATCHES.md")
    elif args.write_doc:
        print("the table was not written: a red row is not a proof")

    for result in bad:
        if result["code"] == "text_missing":
            print("FAIL {}: the text it drifts is gone from {}".format(
                result["id"], result["file"]))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
