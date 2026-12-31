# PURPOSE: Test file that checks test doc agreement for honeycomb.
"""The pages that described machinery nobody runs now say so, and must keep saying so.

Each assertion here is one finding from the audit that was closed by wording.
The test fails if the old sentence comes back.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VOTE_FILES = ("honeycomb/AGENTS.md", "scripts/AGENTS.md",
              "docs/skills/R2-honeycomb-ops.md")


def read(path):
    with open(os.path.join(ROOT, path), "r", encoding="utf-8") as handle:
        return handle.read()


class TestTheVoteRuleMatchesTheCode(unittest.TestCase):
    def test_no_page_claims_a_vp_vote_in_the_trade_rule(self):
        """The VP asks the gate as the caller. It is not a voter in the count."""
        for path in VOTE_FILES:
            text = read(path)
            self.assertNotIn("VP oversight", text, path)
            self.assertIn("asks the gate as the caller", text, path)


class TestTheMachineryNobodyRuns(unittest.TestCase):
    def test_the_loop_names_its_caller_and_the_caller_exists(self):
        """It said "No caller yet" until step 7 built one; now it names it."""
        text = read("honeycomb/loop.py")
        self.assertNotIn("No caller yet", text)
        self.assertIn("project_loop.sql", text)
        self.assertIn("honeycomb/hub_loop.py", text)
        self.assertIn("systemd/honeycomb-loop@.timer", text)
        for path in ("honeycomb/hub_loop.py", "systemd/honeycomb-loop@.timer",
                     "systemd/honeycomb-loop@.service"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, path)), path)

    def test_the_watch_cell_no_longer_claims_a_schedule(self):
        text = read("docs/COUNCIL.md")
        self.assertNotIn("runs `verify()` on a schedule", text)
        self.assertIn("no schedule runs it yet", text)

    def test_the_candle_builder_no_longer_claims_a_timer(self):
        text = read("scripts/build_candles.py")
        self.assertNotIn("every hour, from the timer", text)
        self.assertIn("No timer for this script is in this repo", text)

    def test_the_fee_door_does_not_claim_it_is_unapplied(self):
        text = read("supabase/sql/fee_ledger_door.sql")
        self.assertNotIn("APPLIED? No", text)
        self.assertIn("cannot tell you", text)

    def test_the_chain_rule_names_the_files_this_repo_holds(self):
        text = read("docs/skills/R6-chain-onboarding.md")
        self.assertNotIn("lib/catalog.cjs", text)
        self.assertIn("config/council/chains.json", text)


class TestTheCouncilNamesOnlyFilesInTheRepo(unittest.TestCase):
    """The council sent the reader to a canon tree and a relay-worker tree that are not here."""

    ABSENT = ("canon/HONEYCOMB-v22-mindstate.md", "canon/HONEYCOMB-runbook-v15.md",
              "relay-worker/POLICY.md", "relay-worker/contract.json",
              "relay-worker/COMPONENTS.md", "relay-worker/MAINNET.md")
    CLAIMS = ("`relay-worker/` holds", "`POLICY.md`")

    def test_no_absent_source_file_is_named_as_here(self):
        text = read("docs/COUNCIL.md")
        for name in self.ABSENT:
            self.assertNotIn(name, text, "COUNCIL.md names {}, which is not in this repo".format(name))
        for phrase in self.CLAIMS:
            self.assertNotIn(phrase, text, "COUNCIL.md still says {}".format(phrase))


class TestTheRuleMapHasNoStaleUntestedEntry(unittest.TestCase):
    def test_a_part_marked_untested_has_no_code_here(self):
        """The two parts this turn built must be gone from the untested list."""
        with open(os.path.join(ROOT, "docs", "skills", "rule-tests.json"),
                  "r", encoding="utf-8") as handle:
            mapping = json.load(handle)
        parts = " ".join(row.get("part", "") for row in mapping.get("untested", []))
        self.assertNotIn("money moved", parts)
        self.assertNotIn("validator that rejects any number", parts)


if __name__ == "__main__":
    unittest.main()
