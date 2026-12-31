# PURPOSE: Test file that checks test file purposes for honeycomb.
"""PURPOSE: Fail when a source file lacks a purpose line or an active file is unreferenced, and when the repository breaks an AGENTS.md rule."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FilePurposesAndRulesTest(unittest.TestCase):
    def _run(self, script: str) -> None:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), "--check", "--root", str(ROOT)],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(result.returncode, 0, f"{script} failed:\n{result.stdout}\n{result.stderr}")

    def test_purpose_index_and_headers(self) -> None:
        self._run("file_purposes.py")

    def test_agents_rules(self) -> None:
        self._run("agents_rules.py")


if __name__ == "__main__":
    unittest.main()
