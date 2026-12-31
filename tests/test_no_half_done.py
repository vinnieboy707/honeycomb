# PURPOSE: Test file that checks test no half done for honeycomb.
"""Nothing half-done: no silent catch, no dead branch, no marker, no missing file.

The rule this test holds: a `pass` in an `except` block must say, in a comment on
the line above it, why swallowing is right. An empty catch that hides a money or
ledger failure is a bug, and so is a branch that does nothing at all.

It also holds the docs to the tree: a file the docs name must exist, and a TODO
marker must not sit in shipped code.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_DIRS = ("honeycomb", "scripts")
# A marker in a comment is unfinished work. The same word inside a string is
# text that describes the check, and that is not a marker.
MARKER = re.compile(r"#.*\b(TODO|FIXME|XXX|HACK)\b")
DOC_ROOTS = ("docs", "canon")


def code_files():
    for folder in CODE_DIRS:
        for base, _, files in os.walk(os.path.join(ROOT, folder)):
            for entry in sorted(files):
                if entry.endswith(".py"):
                    path = os.path.join(base, entry)
                    yield os.path.relpath(path, ROOT).replace(os.sep, "/"), path


def doc_files():
    for folder in DOC_ROOTS:
        for base, _, files in os.walk(os.path.join(ROOT, folder)):
            for entry in sorted(files):
                if entry.endswith((".md", ".html")):
                    yield os.path.join(base, entry)
    for name in ("README.md", "AGENTS.md", "scripts/AGENTS.md", "honeycomb/AGENTS.md"):
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            yield path


class TestNoSilentCatch(unittest.TestCase):
    def test_every_pass_in_an_except_says_why(self):
        offenders = []
        for rel, path in code_files():
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
            lines = text.splitlines()
            try:
                tree = ast.parse(text)
            except SyntaxError as error:  # a syntax error is its own gap
                offenders.append("{}:{}: does not parse: {}".format(rel, error.lineno, error.msg))
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                if len(node.body) != 1 or not isinstance(node.body[0], ast.Pass):
                    continue
                if self._explained(lines, node.lineno):
                    continue
                offenders.append("{}:{}: except {}: pass with no reason".format(
                    rel, node.lineno, ast.unparse(node.type) if node.type else "(bare)"))
        self.assertEqual(offenders, [],
                         "a swallowed error must name its reason:\n" + "\n".join(offenders))

    @staticmethod
    def _explained(lines, lineno):
        """A comment on the line above the except, or right after the pass."""
        above = lineno - 2
        while above >= 0 and not lines[above].strip():
            above -= 1
        if above >= 0 and lines[above].strip().startswith("#"):
            return True
        after = lineno                        # the `pass` itself, 0-based
        if after < len(lines) and lines[after].strip().startswith("#"):
            return True
        return False

    def test_no_branch_that_does_nothing(self):
        offenders = []
        for rel, path in code_files():
            with open(path, "r", encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.If) and not node.orelse \
                        and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    offenders.append("{}:{}: if ...: pass".format(rel, node.lineno))
        self.assertEqual(offenders, [], "dead branch:\n" + "\n".join(offenders))


class TestNoMarkerInShippedCode(unittest.TestCase):
    def test_no_todo_marker_sits_in_code(self):
        offenders = []
        for rel, path in code_files():
            with open(path, "r", encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if MARKER.search(line) and "TODO_MARKERS" not in line:
                        offenders.append("{}:{}: {}".format(rel, number, line.strip()[:80]))
        self.assertEqual(offenders, [], "unfinished marker:\n" + "\n".join(offenders))

    def test_no_placeholder_body(self):
        offenders = []
        for rel, path in code_files():
            with open(path, "r", encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and len(node.body) == 1 and isinstance(node.body[0], ast.Expr) \
                        and isinstance(node.body[0].value, ast.Constant) \
                        and node.body[0].value.value is Ellipsis:
                    offenders.append("{}:{}: {} is ...".format(rel, node.lineno, node.name))
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) \
                        and getattr(node.exc.func, "id", "") == "NotImplementedError":
                    offenders.append("{}:{}: raises NotImplementedError".format(
                        rel, getattr(node, "lineno", 0)))
        self.assertEqual(offenders, [], "placeholder:\n" + "\n".join(offenders))


class TestTheCellNotesAgree(unittest.TestCase):
    """All 21 canon cells: the status word matches the council, and no note
    names work nobody did.

    A note may name a capability only when that capability is real, and then it
    says where the code lives. A note that names work nobody did is the
    half-done thing this file is about.
    """

    # A parked or declared note is a record, not a description of a build, so
    # the word "implemented" must not appear in it at all: "not implemented"
    # and "no backend is implemented" both name work nobody did.
    BANNED = {
        "CELL ALPHA": ("not implemented",),
        "CELL GAMMA": ("implemented", "out of scope"),
        "CELL DELTA": ("implemented", "model provider"),
        "CELL EPSILON": ("implemented", "vision", "diagram"),
        "CELL IOTA": ("implemented", "sdk"),
        "CELL KAPPA": ("implemented", "billing"),
        "CELL LAMBDA": ("not implemented", "no certification"),
        "CELL NU": ("implemented", "licensed", "underwrit"),
        "CELL XII": ("scripts/troubleshooting", "utf-8 stdout guard", "manifest verification",
                     "wal lock repair"),
        "CELL XIV": ("pdf", "not implemented"),
        "CELL XV": ("zero-trust", "deployment scripts", "localhost-only"),
        "CELL XVII": ("sqlite lock storm", "rate-limit flood", "vault repair", "port release",
                      "environment check", "runs the suite"),
        "CELL XVIII": ("hardened multi-stage", "systemd/honeycomb.service", "user unit"),
    }

    def canon(self):
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from honeycomb.cells import CANONICAL_CELLS
        return {cell["name"]: cell for cell in CANONICAL_CELLS}

    def test_every_status_word_matches_the_council_row(self):
        with open(os.path.join(ROOT, "config", "council.json"), "r", encoding="utf-8") as handle:
            mapping = json.load(handle)["mapping_of_the_21_canon_cells"]
        cells = self.canon()
        self.assertEqual(sorted(cells), sorted(mapping),
                         "a canon cell is missing from one side")
        wrong = []
        for name in sorted(cells):
            if cells[name]["status"] != mapping[name]["status"]:
                wrong.append("{}: code says {}, council says {}".format(
                    name, cells[name]["status"], mapping[name]["status"]))
        self.assertEqual(wrong, [], "a cell note disagrees with its council row:\n" +
                         "\n".join(wrong))

    def test_a_note_does_not_name_work_nobody_did(self):
        cells = self.canon()
        for name, words in self.BANNED.items():
            note = cells[name]["notes"].lower()
            for word in words:
                self.assertNotIn(word, note, "{} note still names {!r}".format(name, word))


class TestAGateThatCannotRunSaysSo(unittest.TestCase):
    """The Supabase gate must print FAILED with its reason, never a quiet pass."""

    def test_fee_consistency_without_credentials_fails_loudly(self):
        import subprocess
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("SUPABASE", "NEXT_PUBLIC_SUPABASE"))}
        done = subprocess.run([sys.executable, "scripts/fee_consistency.py"],
                              cwd=ROOT, capture_output=True, text=True, env=env,
                              timeout=120)
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode, 2, "a gate that cannot run must not exit 0")
        self.assertIn("FAILED", output, "the reason must say FAILED")
        self.assertIn("db_unavailable", output, "the reason must name the cause")
        self.assertIn("not a pass", output)


class TestTheDocsNameFilesThatExist(unittest.TestCase):
    def test_every_script_the_docs_name_exists(self):
        missing = []
        for path in doc_files():
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            for name in set(re.findall(r"scripts/([A-Za-z0-9_]+\.py)", text)):
                if not os.path.exists(os.path.join(ROOT, "scripts", name)):
                    missing.append("{}: scripts/{}".format(
                        os.path.relpath(path, ROOT), name))
        self.assertEqual(missing, [], "the docs name a script that is not there:\n" +
                         "\n".join(sorted(missing)))

    def test_every_module_the_docs_name_exists(self):
        missing = []
        for path in doc_files():
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            for name in set(re.findall(r"honeycomb/([A-Za-z0-9_]+)\.py", text)):
                if not os.path.exists(os.path.join(ROOT, "honeycomb", name + ".py")):
                    missing.append("{}: honeycomb/{}.py".format(
                        os.path.relpath(path, ROOT), name))
        self.assertEqual(missing, [], "the docs name a module that is not there:\n" +
                         "\n".join(sorted(missing)))


if __name__ == "__main__":
    unittest.main()
