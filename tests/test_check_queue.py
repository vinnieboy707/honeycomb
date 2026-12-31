#!/usr/bin/env python3
# PURPOSE: Test file that checks test check queue for honeycomb.
"""Closing a queue row must not hide it from the rules.

A finished row moves into config/queue/archive/done-*.json.gz. These tests call
the checker with a made-up archive, so no file is read or written:

  * an id may appear once in total, live or archived
  * an archived row must still say done and still carry its evidence
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_queue  # noqa: E402


def live_row(rid: str, state: str = "open", evidence: str = "a real result") -> dict:
    return {"id": rid, "ask": "an ask about the live queue", "cell": "`CELL MAINT`", "state": state,
            "next": "the next step", "evidence": evidence}


def closed_row(rid: str, state: str = "done", evidence: str = "a real result") -> dict:
    return {"id": rid, "state": state, "evidence": evidence,
            "ask": "an ask about the archive",
            "cell": "`CELL MAINT`", "next": "-"}


class ArchiveRules(unittest.TestCase):
    def live(self):
        return [live_row("Q-001", state="next"), live_row("Q-002")]

    def problems(self, closed):
        found, _nexts = check_queue.check(self.live(), closed=closed)
        return found

    def test_a_closed_row_keeps_its_evidence(self):
        found = self.problems([closed_row("Q-003", evidence="")])
        self.assertTrue(any("archive: Q-003 has no evidence" in p for p in found), found)

    def test_a_closed_row_must_say_done(self):
        found = self.problems([closed_row("Q-003", state="open")])
        self.assertTrue(any("archive: Q-003 is 'open', not done" in p for p in found), found)

    def test_an_id_cannot_be_live_and_closed(self):
        found = self.problems([closed_row("Q-002")])
        self.assertTrue(any("in both the live queue and the archive" in p for p in found), found)

    def test_an_id_cannot_be_closed_twice(self):
        found = self.problems([closed_row("Q-003"), closed_row("Q-003")])
        self.assertTrue(any("repeated in the archive" in p for p in found), found)

    def test_a_closed_id_is_not_a_skipped_id(self):
        found = self.problems([closed_row("Q-003"), closed_row("Q-004")])
        self.assertFalse(any("skipped" in p for p in found), found)

    def test_a_new_row_may_not_repeat_a_closed_ask(self):
        found = self.problems([closed_row("Q-003")])
        self.assertEqual(found, [])
        repeated = self.live()
        repeated[1]["ask"] = "An ask about the archive."   # same words, other case and stop
        found, _ = check_queue.check(repeated, closed=[closed_row("Q-003")])
        self.assertTrue(any("asks again for what Q-003" in p for p in found), found)

    def test_a_clean_pair_passes(self):
        found = self.problems([closed_row("Q-003")])
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
