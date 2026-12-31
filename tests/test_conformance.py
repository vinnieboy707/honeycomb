# PURPOSE: Test file that checks test conformance for honeycomb.
"""The conformance check passes on this tree and can fail on a broken rule.

Runs scripts/conformance_check.py. A temporary fault in AGENTS.md must make it
exit non-zero and name the broken rule; the restored tree exits 0.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "conformance_check.py")


def run(root: str = ROOT):
    proc = subprocess.run([sys.executable, SCRIPT], cwd=root, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


class TestConformanceCheck(unittest.TestCase):
    def test_conformance_passes_on_this_tree(self):
        code, out = run()
        self.assertEqual(code, 0, out)
        self.assertIn("0 broken", out)

    def test_conformance_fails_and_names_rule_when_agents_md_loses_a_fact(self):
        broken_root = tempfile.mkdtemp(prefix="conf-broken-")
        try:
            target = os.path.join(broken_root, "repo")
            shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.db"))
            agents = os.path.join(target, "AGENTS.md")
            with open(agents, encoding="utf-8") as handle:
                text = handle.read()
            text = text.replace("Chain: Base, chain id 8453", "Chain: Base, chain id 1")
            with open(agents, "w", encoding="utf-8") as handle:
                handle.write(text)
            proc = subprocess.run([sys.executable, os.path.join(target, "scripts", "conformance_check.py")],
                                  cwd=target, capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("BROKEN", proc.stdout)
            self.assertIn("R01", proc.stdout)
        finally:
            shutil.rmtree(broken_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
