# PURPOSE: Test file that checks test vp for honeycomb.
"""Tests for CELL VP.

No network, no key, no signer. The log is a temporary sqlite file. The
council is memory. The clock is a list with one datetime in it.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone

from honeycomb.cell_log import CellLog, SqliteBackend
from honeycomb.council import Council, MemoryStore
from honeycomb.vp import ALONE, VP, VPRefused

VOTERS = ("CELL COUNCIL", "CELL COMPLIANCE", "CELL MAINT", "CELL WATCH")
EXEC = "CELL BASE-EXEC"
HASH_A = "a" * 64
HASH_B = "b" * 64
START = datetime(2026, 12, 12, 10, 0, 0, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "log.db")
        self.backend = SqliteBackend(self.path)
        self.log = CellLog("CELL VP", backend=self.backend)
        self.council = Council(store=MemoryStore(), cells=VOTERS)
        self.vp = VP(log=self.log, council=self.council, store=self.backend)

    def tearDown(self):
        for name in os.listdir(self.directory):
            os.remove(os.path.join(self.directory, name))
        os.rmdir(self.directory)

    def rows(self):
        return SqliteBackend(self.path).recent(limit=100, failing_only=False)

    def trade(self, veto=None, yes=4):
        gone = self.council.open_proposal("trade", "Repay on Base", EXEC, HASH_A)
        for cell in VOTERS[:yes]:
            self.council.vote(gone["id"], cell, "yes")
        self.council.close(gone["id"], veto_owner=veto)
        return gone


class TestMainnet(Base):
    def test_a_mainnet_action_with_no_vote_is_refused(self):
        outcome = self.vp.decide(
            {"class": "mainnet", "target": "0xpool", "hash": HASH_A, "reason": "unwind"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "no_match", "the gate's own code comes back")
        self.assertEqual(len(self.rows()), 1, "one decision, one row")
        row = self.rows()[0]
        self.assertEqual(row["rule_id"], "vp.decide")
        self.assertFalse(row["context"]["allowed"])
        self.assertEqual(row["context"]["code"], "no_match")

    def test_a_mainnet_action_with_a_passed_vote_is_allowed(self):
        gone = self.trade()
        outcome = self.vp.decide(
            {"class": "mainnet", "target": "0xpool", "hash": HASH_A, "reason": "unwind"}
        )
        self.assertTrue(outcome.allowed)
        self.assertEqual(outcome.code, "ok")
        self.assertEqual(outcome.proposal_id, gone["id"])

    def test_a_mainnet_action_with_a_vetoed_vote_is_refused(self):
        self.trade(veto="Chenzo")
        outcome = self.vp.decide(
            {"class": "mainnet", "target": "0xpool", "hash": HASH_A, "reason": "unwind"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "vetoed")

    def test_a_mainnet_action_with_a_different_hash_is_refused(self):
        self.trade()
        outcome = self.vp.decide(
            {"class": "mainnet", "target": "0xpool", "hash": HASH_B, "reason": "other trade"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "no_match")

    def test_a_mainnet_action_with_no_hash_is_refused(self):
        outcome = self.vp.decide(
            {"class": "mainnet", "target": "0xpool", "reason": "unwind"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "missing_hash")

    def test_a_mainnet_action_with_no_council_is_refused(self):
        vp = VP(log=self.log, council=None, store=self.backend)
        outcome = vp.decide(
            {"class": "mainnet", "target": "0xpool", "hash": HASH_A, "reason": "unwind"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "no_council")


class TestExecutive(Base):
    def test_a_config_action_is_decided_without_a_vote_and_logged(self):
        outcome = self.vp.decide(
            {"class": "config", "target": "docs/QUEUE.md", "reason": "keep the record true"}
        )
        self.assertTrue(outcome.allowed)
        self.assertEqual(outcome.code, "ok")
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rule_id"], "vp.executive")
        self.assertTrue(rows[0]["context"]["allowed"])

    def test_every_class_vp_may_decide_alone_is_accepted(self):
        for klass in ALONE:
            outcome = self.vp.executive(
                {"class": klass, "target": "x", "reason": "a reason"}
            )
            self.assertTrue(outcome.allowed, klass)

    def test_mainnet_is_never_executive(self):
        outcome = self.vp.executive({"class": "mainnet", "target": "x", "reason": "r"})
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "needs_vote")

    def test_a_secret_write_needs_chenzo(self):
        outcome = self.vp.executive(
            {"class": "config", "kind": "secret_write", "target": "RPC", "reason": "set it"}
        )
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "needs_letter")

    def test_a_contract_change_needs_chenzo(self):
        for kind in ("contract_change", "cap_raise", "floor_cut"):
            outcome = self.vp.executive(
                {"class": "config", "kind": kind, "target": "x", "reason": "r"}
            )
            self.assertFalse(outcome.allowed, kind)
            self.assertEqual(outcome.code, "needs_letter")

    def test_an_executive_action_with_no_reason_is_refused(self):
        outcome = self.vp.executive({"class": "docs", "target": "x"})
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "no_reason")

    def test_a_bad_class_is_refused(self):
        outcome = self.vp.decide({"class": "gossip", "target": "x", "reason": "r"})
        self.assertFalse(outcome.allowed)
        self.assertEqual(outcome.code, "bad_class")


class TestReport(Base):
    def test_an_empty_database_gives_an_empty_report(self):
        text = self.vp.report("day")
        self.assertIn("log rows: 0", text)
        self.assertIn("empty report, not a clean one", text)
        self.assertNotIn("failures: 1", text)

    def test_the_report_counts_what_is_in_the_log(self):
        self.vp.decide({"class": "config", "target": "a", "reason": "r"})
        self.vp.decide({"class": "docs", "target": "b", "reason": "r"})
        self.vp.decide({"class": "mainnet", "target": "c", "hash": HASH_A, "reason": "r"})
        text = self.vp.report("day")
        self.assertIn("log rows: 3", text)
        self.assertIn("decisions: 2 allowed, 1 refused", text)
        self.assertIn("refused by the vote gate: 1", text)

    def test_the_report_names_what_waits_on_chenzo(self):
        self.vp.executive(
            {"class": "config", "kind": "secret_write", "target": "RPC_BASE", "reason": "x"}
        )
        text = self.vp.report("day")
        self.assertIn("waiting on Chenzo: 1", text)

    def test_a_bad_period_is_refused(self):
        with self.assertRaises(VPRefused) as caught:
            self.vp.report("fortnight")
        self.assertEqual(caught.exception.code, "bad_period")


class TestEscalate(Base):
    def test_an_escalation_carries_letters_and_no_default(self):
        answer = self.vp.escalate(
            {
                "title": "Rotation cap",
                "question": "Which cap do you want?",
                "options": ["hold", "raise to 2 ETH", "raise to 5 ETH"],
            }
        )
        self.assertEqual(answer["letters"], ["A", "B", "C"])
        self.assertIn("A: hold", answer["message"])
        self.assertIn("Answer one letter.", answer["message"])
        self.assertNotIn("default", answer["message"].lower())
        self.assertEqual(len(self.rows()), 1, "VP records that it asked")

    def test_an_option_with_a_default_is_refused(self):
        with self.assertRaises(VPRefused) as caught:
            self.vp.escalate(
                {
                    "title": "t",
                    "question": "q",
                    "options": [{"label": "a", "default": True}, "b"],
                }
            )
        self.assertEqual(caught.exception.code, "no_default")

    def test_a_recommended_option_is_refused(self):
        with self.assertRaises(VPRefused) as caught:
            self.vp.escalate(
                {
                    "title": "t",
                    "question": "q",
                    "options": [{"label": "a", "recommended": True}, "b"],
                }
            )
        self.assertEqual(caught.exception.code, "no_default")
        self.assertEqual(self.rows(), [], "a refused escalation writes nothing")

    def test_one_option_is_not_a_choice(self):
        with self.assertRaises(VPRefused) as caught:
            self.vp.escalate({"title": "t", "question": "q", "options": ["only one"]})
        self.assertEqual(caught.exception.code, "bad_options")


class TestNoKey(Base):
    def test_vp_holds_no_key_and_no_signer(self):
        self.assertFalse(hasattr(self.vp, "sign"))
        self.assertFalse(hasattr(self.vp, "key"))
        self.assertFalse(hasattr(self.vp, "private_key"))

    def test_the_module_has_no_signing_call(self):
        import honeycomb.vp as module

        with open(module.__file__, "r", encoding="utf-8") as handle:
            source = handle.read()
        for word in ("eth_sign", "sendRawTransaction", "signTransaction", "privateKey"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
