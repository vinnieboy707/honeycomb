#!/usr/bin/env python3
# PURPOSE: Test file that checks test check rules for honeycomb.
"""A rule without a test is a sentence, not a rule.

These tests use the real rules file and small written ones, so the checker is
held to the same standard it holds the rules to.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_rules  # noqa: E402


def write_rules(payload):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(payload, handle)
    handle.close()
    return handle.name


class EveryRuleHasATest(unittest.TestCase):
    def test_the_repository_rules_all_name_a_test_that_exists(self):
        self.assertEqual(check_rules.main(["--rules", check_rules.DEFAULT_RULES]), 0)

    def test_the_repository_rules_file_lists_rules(self):
        rules = check_rules.load(check_rules.DEFAULT_RULES)
        self.assertGreaterEqual(len(rules), 9)
        for rule in rules:
            self.assertTrue(rule.get("rule"))
            self.assertTrue(rule.get("tested_by").startswith("tests/"))


class TheCheckerItself(unittest.TestCase):
    def test_a_rule_with_a_missing_test_fails(self):
        path = write_rules({"rules": [{
            "id": "X1", "rule": "something", "tested_by": "tests/test_push_tree.py",
            "test": "test_this_method_does_not_exist"}]})
        try:
            self.assertEqual(check_rules.main(["--rules", path]), 1)
        finally:
            os.remove(path)

    def test_a_rule_naming_a_missing_file_fails(self):
        path = write_rules({"rules": [{
            "id": "X2", "rule": "something", "tested_by": "tests/nope.py",
            "test": "test_x"}]})
        try:
            self.assertEqual(check_rules.main(["--rules", path]), 1)
        finally:
            os.remove(path)

    def test_a_rule_naming_a_real_test_passes(self):
        path = write_rules({"rules": [{
            "id": "X3", "rule": "something", "tested_by": "tests/test_check_rules.py",
            "test": "test_a_rule_naming_a_real_test_passes"}]})
        try:
            self.assertEqual(check_rules.main(["--rules", path]), 0)
        finally:
            os.remove(path)

    def test_an_unreadable_file_exits_two(self):
        self.assertEqual(check_rules.main(["--rules", "/no/such/rules.json"]), 2)

    def test_a_file_without_a_rules_list_exits_two(self):
        path = write_rules({"note": "none"})
        try:
            self.assertEqual(check_rules.main(["--rules", path]), 2)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
