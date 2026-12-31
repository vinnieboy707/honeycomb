# PURPOSE: Test file that checks test merge gate for honeycomb.
"""Tests for the merge gate.

The rule: a green test run is not enough, and a clean merge is not enough. The
gate is green only when both are true. A conflict, a dirty tree and a missing
target branch are each a failure, never a pass.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import merge_gate  # noqa: E402


def answer(code=0, output="", last=""):
    return {"code": code, "output": output, "last": last or output.strip()}


class Fake:
    """Answers by the first word of the command, so one test can drift one."""

    def __init__(self, failing=(), merge_code=0, merge_output="", dirty="",
                 target_exists=True):
        self.failing = set(failing)
        self.merge_code = merge_code
        self.merge_output = merge_output
        self.dirty = dirty
        self.target_exists = target_exists
        self.calls = []

    def __call__(self, args, cwd=None, timeout=None):
        self.calls.append(args)
        joined = " ".join(args)
        if "status" in args:
            return answer(0, self.dirty)
        if "rev-parse" in args:
            return answer(0 if self.target_exists else 1)
        if "merge-tree" in args:
            return answer(self.merge_code, self.merge_output)
        for name, argv in merge_gate.CHECKS:
            if argv == args and name in self.failing:
                return answer(1, "boom")
        return answer(0, "ok")


class TestTheChecks(unittest.TestCase):
    def test_every_check_passes_on_a_clean_runner(self):
        rows = merge_gate.check_lines(Fake())
        self.assertEqual([row.status for row in rows], ["PASS"] * len(merge_gate.CHECKS))

    def test_one_failing_check_turns_that_line_red(self):
        rows = merge_gate.check_lines(Fake(failing=("tests",)))
        red = [row.key for row in rows if row.status == merge_gate.FAIL]
        self.assertEqual(red, ["tests"])

    def test_the_chain_names_the_suite_and_the_queue(self):
        keys = [name for name, _argv in merge_gate.CHECKS]
        self.assertIn("tests", keys)
        self.assertIn("queue rules", keys)
        self.assertIn("no secret in the tree", keys)


class TestTheMerge(unittest.TestCase):
    def test_a_clean_merge_is_green(self):
        self.assertEqual(merge_gate.merge_line("main", Fake()).status, merge_gate.PASS)

    def test_a_conflict_is_red_and_names_the_first_line(self):
        row = merge_gate.merge_line(
            "main", Fake(merge_code=1, merge_output="CONFLICT (content): merge conflict in a.py"))
        self.assertEqual(row.status, merge_gate.FAIL)
        self.assertIn("CONFLICT", row.detail)

    def test_a_missing_target_branch_is_red(self):
        row = merge_gate.merge_line("main", Fake(target_exists=False))
        self.assertEqual(row.status, merge_gate.FAIL)
        self.assertIn("does not exist", row.detail)

    def test_a_dirty_tree_is_red(self):
        row = merge_gate.tree_line(Fake(dirty=" M scripts/x.py"))
        self.assertEqual(row.status, merge_gate.FAIL)

    def test_a_clean_tree_is_green(self):
        self.assertEqual(merge_gate.tree_line(Fake()).status, merge_gate.PASS)


class TestTheExit(unittest.TestCase):
    def test_all_green_is_zero(self):
        rows = merge_gate.gate("main", Fake())
        self.assertEqual(merge_gate.exit_code(rows), 0)

    def test_a_green_suite_with_a_conflict_is_not_zero(self):
        rows = merge_gate.gate("main", Fake(merge_code=1, merge_output="CONFLICT"))
        self.assertEqual(merge_gate.exit_code(rows), 1)

    def test_a_clean_merge_with_a_red_suite_is_not_zero(self):
        rows = merge_gate.gate("main", Fake(failing=("tests",)))
        self.assertEqual(merge_gate.exit_code(rows), 1)

    def test_no_lines_is_not_a_pass(self):
        self.assertEqual(merge_gate.exit_code([]), 1)


if __name__ == "__main__":
    unittest.main()
