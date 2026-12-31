# PURPOSE: Test file that checks test agent rules wiring for honeycomb.
"""The agent guard is wired into both paths, so a broken tree fails a commit.

Root AGENTS.md tells an agent to run `scripts/check_agent_rules.py` before a
commit. A guard nobody runs is a sentence, not a check. This test reads the two
places that must run it: the CI workflow and the local merge gate.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import merge_gate  # noqa: E402

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "verify.yml")
GUARD = "scripts/check_agent_rules.py"


class TestAgentRulesWiring(unittest.TestCase):
    def test_the_workflow_runs_the_guard_as_a_step(self):
        with open(WORKFLOW, "r", encoding="utf-8") as handle:
            text = handle.read()
        runs = [line.strip() for line in text.splitlines()
                if GUARD in line and line.strip().startswith("run:")]
        self.assertTrue(runs, "verify.yml has no step that runs " + GUARD)

    def test_the_local_merge_gate_runs_the_guard(self):
        flat = [" ".join(argv) for _name, argv in merge_gate.CHECKS]
        self.assertTrue(any(GUARD in line for line in flat),
                        "merge_gate.CHECKS never runs " + GUARD)

    def test_the_guard_still_exists_where_the_docs_point(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, GUARD)))


if __name__ == "__main__":
    unittest.main()
