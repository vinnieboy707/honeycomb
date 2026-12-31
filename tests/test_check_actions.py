#!/usr/bin/env python3
# PURPOSE: Test file that checks test check actions for honeycomb.
"""A workflow that never ran must not pass for a workflow that passed.

These tests call the checker with a fake HTTP layer and a fake environment, so
no network is used and no token is needed.
"""

from __future__ import annotations

import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_actions  # noqa: E402


class FakeReply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def opener_for(payload):
    def opener(request, timeout=None):
        return FakeReply(json.dumps(payload).encode("utf-8"))
    return opener


def run_with(payload, env=None):
    return check_actions.main(
        ["--owner", "o", "--repo", "r", "--workflow", "verify.yml"],
        opener=opener_for(payload), env=env if env is not None else {"GITHUB_TOKEN": "x"})


class ActionsVerdict(unittest.TestCase):
    def test_a_successful_run_passes(self):
        payload = {"workflow_runs": [{"status": "completed", "conclusion": "success",
                                      "html_url": "u"}]}
        self.assertEqual(run_with(payload), 0)

    def test_startup_failure_fails(self):
        payload = {"workflow_runs": [{"status": "completed", "conclusion": "startup_failure",
                                      "path": "BuildFailed", "name": "",
                                      "html_url": "u"}]}
        self.assertEqual(run_with(payload), 1)

    def test_no_run_is_not_a_pass(self):
        self.assertEqual(run_with({"workflow_runs": []}), 1)

    def test_a_run_in_progress_is_not_a_pass(self):
        payload = {"workflow_runs": [{"status": "in_progress", "conclusion": None}]}
        self.assertEqual(run_with(payload), 1)

    def test_no_token_is_a_failure_to_look(self):
        self.assertEqual(run_with({"workflow_runs": []}, env={}), 2)


if __name__ == "__main__":
    unittest.main()
