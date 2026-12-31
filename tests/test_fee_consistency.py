# PURPOSE: Test file that checks test fee consistency for honeycomb.
"""Tests for the fee consistency check. No database: two lists of rows.

The rule that matters: a sent or filled intent with no fee row is a finding,
never a clean result. Each fixture below is a small case for that.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fee_consistency  # noqa: E402

TX = "0x" + "b2" * 32
TX2 = "0x" + "c3" * 32
DIGEST = "f6c91cfecdbd6182b095d2b41043dde595c0895f649f3c13140ae6ae9bbc0a0f"


def intent(state="sent", digest=DIGEST):
    return {"trade_hash": digest, "state": state, "chain": "base"}


def fee(tx=TX, digest=DIGEST, kind="gas"):
    return {"tx_hash": tx, "trade_hash": digest, "kind": kind}


class TestTheRules(unittest.TestCase):
    def test_a_clean_pair_has_no_findings(self):
        self.assertEqual(fee_consistency.check([intent()], [fee()]), [])

    def test_a_sent_intent_with_no_fee_is_a_finding(self):
        findings = fee_consistency.check([intent("sent")], [])
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["code"], "intent_without_fee")
        self.assertEqual(findings[0]["target"], DIGEST)

    def test_a_filled_intent_with_no_fee_is_a_finding(self):
        codes = [f["code"] for f in fee_consistency.check([intent("filled")], [])]
        self.assertEqual(codes, ["intent_without_fee"])

    def test_an_open_or_proposed_intent_needs_no_fee_yet(self):
        for state in ("proposed", "open", "dispatched", "dropped"):
            self.assertEqual(fee_consistency.check([intent(state)], []), [], state)

    def test_a_fee_for_another_trade_does_not_satisfy_the_intent(self):
        findings = fee_consistency.check([intent("sent")], [fee(digest="a" * 64)])
        self.assertEqual([f["code"] for f in findings], ["intent_without_fee"])

    def test_a_second_fee_row_with_the_same_trade_is_still_clean(self):
        self.assertEqual(
            fee_consistency.check([intent("filled")],
                                  [fee(), fee(tx=TX2, kind="slippage")]),
            [])

    def test_a_fee_with_a_tx_hash_that_is_not_0x_and_64_hex_is_a_finding(self):
        # `0X` and upper case are the same address, and are read as lower case.
        for bad in ("0xabc", TX[2:], "", "0x" + "zz" * 32, "0x" + "b2" * 31):
            codes = [f["code"] for f in fee_consistency.check([], [fee(tx=bad)])]
            self.assertEqual(codes, ["bad_tx_hash"], bad)

    def test_upper_case_hex_is_read_as_the_same_hash(self):
        codes = [f["code"] for f in fee_consistency.check([], [fee(tx="0x" + "B2" * 32)])]
        self.assertEqual(codes, [])

    def test_a_row_that_is_not_an_object_is_named(self):
        codes = [f["code"] for f in fee_consistency.check([], ["nope"])]
        self.assertEqual(codes, ["bad_fee_row"])


class TestTheCommand(unittest.TestCase):
    def write(self, body):
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, "rows.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(body, handle)
        return path

    def test_a_fixture_with_a_sent_intent_and_no_fee_exits_one(self):
        path = self.write({"intents": [intent("sent")], "fees": []})
        self.assertEqual(fee_consistency.main(["--fixture", path]), 1)

    def test_a_clean_fixture_exits_zero(self):
        path = self.write({"intents": [intent("sent")], "fees": [fee()]})
        self.assertEqual(fee_consistency.main(["--fixture", path]), 0)

    def test_a_missing_fixture_is_not_a_pass(self):
        self.assertEqual(
            fee_consistency.main(["--fixture", "/tmp/none-such-fees-9f3a.json"]), 2)

    def test_a_fixture_that_is_not_an_object_is_not_a_pass(self):
        path = self.write([intent()])
        self.assertEqual(fee_consistency.main(["--fixture", path]), 2)


if __name__ == "__main__":
    unittest.main()
