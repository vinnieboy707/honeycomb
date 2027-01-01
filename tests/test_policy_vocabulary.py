# PURPOSE: Test file that checks test policy vocabulary for honeycomb.
"""Vocabulary and policy enforcement tests for honeycomb.

Every vocabulary term must carry a plain meaning and a named enforcer. Every
policy rule in config/policy_rules.json must name a test that exists. Each
checker is also given a broken input so the check can itself fail.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOCAB = os.path.join(ROOT, "docs", "VOCABULARY.md")
POLICY = os.path.join(ROOT, "config", "policy_rules.json")
GOVERNANCE = os.path.join(ROOT, "scripts", "check_governance.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_governance  # noqa: E402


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


class CompleteMeansTheStrictCheckRan(unittest.TestCase):
    """The word Complete requires a check on the current code that exited 0
    with every test passed and strict lint, strict TypeScript and strict Python clean."""

    def governance_root(self, vocab_text: str, components_text: str) -> str:
        root = tempfile.mkdtemp(prefix="complete-vocab-")
        docs = os.path.join(root, "docs")
        os.makedirs(docs)
        for name in ("SESSIONS.md", "QUEUE.md", "COMPONENTS.md"):
            shutil.copyfile(os.path.join(ROOT, "docs", name), os.path.join(docs, name))
        with open(os.path.join(docs, "VOCABULARY.md"), "w", encoding="utf-8") as handle:
            handle.write(vocab_text)
        with open(os.path.join(docs, "COMPONENTS.md"), "w", encoding="utf-8") as handle:
            handle.write(components_text)
        return root

    def run_governance(self, root: str) -> int:
        proc = subprocess.run(
            [sys.executable, GOVERNANCE, "--root", root],
            capture_output=True, text=True)
        return proc.returncode

    def test_the_real_vocabulary_holds_every_strict_clause(self):
        text = read_text(VOCAB)
        self.assertEqual(check_governance.complete_definition_problems(text), [])
        self.assertEqual(check_governance.main(["--root", ROOT]), 0)

    def test_removing_any_strict_clause_fails_the_governance_check(self):
        real = read_text(VOCAB)
        components = read_text(os.path.join(ROOT, "docs", "COMPONENTS.md"))
        replacements = (
            ("exit 0", "Exited"),
            ("every test passed", "the work reported"),
            ("strict lint", "lint noted"),
            ("strict TypeScript", "TypeScript noted"),
            ("strict Python", "Python noted"),
            ("current code", "the tree"),
        )
        for needle, replacement in replacements:
            with self.subTest(clause=needle):
                broken = real.replace(needle, replacement)
                self.assertNotEqual(broken, real, needle + " must be present in the Complete row")
                self.assertTrue(check_governance.complete_definition_problems(broken))
                root = self.governance_root(broken, components)
                try:
                    self.assertEqual(self.run_governance(root), 1)
                finally:
                    shutil.rmtree(root, ignore_errors=True)

    def test_removing_the_complete_row_fails_the_governance_check(self):
        real = read_text(VOCAB)
        components = read_text(os.path.join(ROOT, "docs", "COMPONENTS.md"))
        rows = [line for line in real.splitlines() if not line.startswith("| **Complete** |")]
        broken = "\n".join(rows) + "\n"
        self.assertNotEqual(broken, real)
        root = self.governance_root(broken, components)
        try:
            self.assertEqual(self.run_governance(root), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_a_complete_row_without_a_named_check_or_evidence_fails(self):
        components = read_text(os.path.join(ROOT, "docs", "COMPONENTS.md"))
        head = components.split("| ID | Component | Path | Owner cell | Verify | Status |")[0]
        table = "| ID | Component | Path | Owner cell | Verify | Status |\n| --- | --- | --- | --- | --- | --- |\n"
        good = "| C-001 | X | `a.py` | `CELL A` | 21 tests pass | `complete` 2026-12-12 |\n"
        bad = "| C-001 | X | `a.py` | `CELL A` | — | `complete` 2026-12-12 |\n"
        dated = "| C-001 | X | `a.py` | `CELL A` | 21 tests pass | `complete` |\n"
        vocab = read_text(VOCAB)
        for body, expected in ((bad, "named check or evidence"), (dated, "without a date")):
            with self.subTest(expected=expected):
                root = self.governance_root(vocab, head + table + body)
                try:
                    report = check_governance.Report()
                    check_governance.check_components(root, report)
                    self.assertTrue(any(expected in item for item in report.problems), report.problems)
                finally:
                    shutil.rmtree(root, ignore_errors=True)
        root = self.governance_root(vocab, head + table + good)
        try:
            report = check_governance.Report()
            check_governance.check_components(root, report)
            self.assertEqual(report.problems, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
