# PURPOSE: Test file that checks test policy vocabulary for honeycomb.
"""Vocabulary and policy enforcement tests for honeycomb.

Every vocabulary term must carry a plain meaning and a named enforcer. Every
policy rule in config/policy_rules.json must name a test that exists. Each
checker is also given a broken input so the check can itself fail.
"""

from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOCAB = os.path.join(ROOT, "docs", "VOCABULARY.md")
POLICY = os.path.join(ROOT, "config", "policy_rules.json")


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def vocabulary_rows(text: str):
    rows = []
    for line in text.splitlines():
        if not line.startswith("| **"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


def vocabulary_errors(text: str):
    errors = []
    rows = vocabulary_rows(text)
    if not rows:
        errors.append("no vocabulary rows found")
    for cells in rows:
        term = cells[0]
        if len(cells) < 3:
            errors.append("{}: missing meaning or enforcer".format(term))
            continue
        if not cells[2].strip(". "):
            errors.append("{}: enforcer is not named".format(term))
        if len(cells) == 4 and not cells[3].strip(". "):
            errors.append("{}: enforced-by column is empty".format(term))
        if not cells[1].strip(". "):
            errors.append("{}: plain meaning missing".format(term))
    if "## Banned phrases" not in text:
        errors.append("Banned phrases section missing")
    return errors


def policy_errors(data, root: str):
    errors = []
    rules = data.get("rules") if isinstance(data, dict) else None
    if not rules:
        return ["no policy rules listed"]
    for rule in rules:
        for key in ("id", "rule", "tested_by", "test"):
            if not rule.get(key):
                errors.append("{}: missing {}".format(rule.get("id", "?"), key))
        tested_by = rule.get("tested_by") or ""
        name = rule.get("test") or ""
        path = os.path.join(root, tested_by)
        if not os.path.isfile(path):
            errors.append("{}: test file {} does not exist".format(rule.get("id"), tested_by))
            continue
        if "def {}(".format(name) not in read_text(path):
            errors.append("{}: test {} not found in {}".format(rule.get("id"), name, tested_by))
    return errors


class TestVocabularyAndPolicy(unittest.TestCase):
    def test_every_vocabulary_term_has_plain_meaning_and_enforcer(self):
        self.assertEqual(vocabulary_errors(read_text(VOCAB)), [])

    def test_vocabulary_check_fails_on_a_row_without_enforcer(self):
        broken = "## Banned phrases\n| Word | Means exactly this | Enforced by |\n| --- | --- | --- |\n| **Thing** | something |  |\n"
        self.assertTrue(vocabulary_errors(broken))
        self.assertTrue(vocabulary_errors("| **Thing** | something | x |\n"))

    def test_every_policy_rule_names_a_test_that_exists(self):
        data = json.loads(read_text(POLICY))
        self.assertEqual(policy_errors(data, ROOT), [])

    def test_policy_check_fails_on_a_missing_test_name(self):
        data = {"rules": [{"id": "R1", "rule": "x", "tested_by": "tests/test_push_tree.py", "test": "no_such_test_name"}]}
        errors = policy_errors(data, ROOT)
        self.assertTrue(errors)
        self.assertIn("not found", errors[0])

    def test_agents_hard_stops_name_existing_skills_and_tests(self):
        agents = read_text(os.path.join(ROOT, "AGENTS.md"))
        for rel in ("docs/skills/R1-money-safe-coding.md", "docs/skills/R2-honeycomb-ops.md"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, rel)), rel)
        for rel in ("docs/skills/R2-honeycomb-ops.md", "docs/skills/R4-measured-edge.md"):
            self.assertIn(rel, agents)
        self.assertIn("R1 always", agents)
        self.assertIn("R2 here as well", agents)


if __name__ == "__main__":
    unittest.main()
