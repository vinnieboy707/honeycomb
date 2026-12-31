# PURPOSE: Test file that checks test money moved for honeycomb.
"""R2: did money move? Only a sent intent with a fee row is yes.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from honeycomb.fees import FeeRefused, money_moved  # noqa: E402

DIGEST = "a" * 64
OTHER = "b" * 64


def intent(state="sent", digest=DIGEST):
    return {"state": state, "trade_hash": digest}


def fee(digest=DIGEST):
    return {"kind": "gas", "tx_hash": "0x" + "c" * 64, "trade_hash": digest}


class TestMoneyMoved(unittest.TestCase):
    def test_sent_with_a_fee_row_that_names_it_is_yes(self):
        answer = money_moved(intent(), [fee()])
        self.assertTrue(answer["moved"])
        self.assertEqual(answer["fees"], 1)

    def test_sent_with_no_fee_row_is_no_and_says_why(self):
        answer = money_moved(intent(), [])
        self.assertFalse(answer["moved"])
        self.assertIn("no fee_ledger row", answer["why"])

    def test_a_fee_row_for_another_trade_does_not_count(self):
        answer = money_moved(intent(), [fee(OTHER)])
        self.assertFalse(answer["moved"])
        self.assertEqual(answer["fees"], 0)

    def test_an_intent_that_did_not_leave_proposed_is_no(self):
        for state in ("proposed", "open", "passed", "blocked"):
            answer = money_moved(intent(state=state), [fee()])
            self.assertFalse(answer["moved"], state)
            self.assertIn(state, answer["why"])

    def test_an_intent_with_no_trade_hash_is_refused_not_counted(self):
        with self.assertRaises(FeeRefused) as caught:
            money_moved({"state": "sent"}, [fee()])
        self.assertEqual(caught.exception.code, "missing_trade_hash")

    def test_a_row_that_is_not_a_row_is_refused(self):
        with self.assertRaises(FeeRefused) as caught:
            money_moved("sent", [fee()])
        self.assertEqual(caught.exception.code, "bad_intent")

    def test_fee_rows_that_were_not_read_are_a_refusal_not_a_no(self):
        with self.assertRaises(FeeRefused) as caught:
            money_moved(intent(), None)
        self.assertEqual(caught.exception.code, "no_fee_rows")


if __name__ == "__main__":
    unittest.main()
