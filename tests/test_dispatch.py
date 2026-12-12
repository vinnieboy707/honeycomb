"""Tests for the caller between the council and VP. No socket, no key.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from dataclasses import dataclass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))

import dispatch_trade  # noqa: E402
from honeycomb.hunt import trade_hash  # noqa: E402

CHAIN = "base"
TARGET = "0xB2000000000000000000008501b13360000cb2EC"
AMOUNT = 45.0
ROUTE = "cbBTC>cbZEC"
PRICE = 739.54
FEE = 0.35


@dataclass
class Answer:
    allowed: bool
    code: str


class Gate:
    """Stands in for VP: it says what the real gate would say."""

    def __init__(self, allowed=True, code="ok"):
        self.allowed = allowed
        self.code = code
        self.asked = []

    def decide(self, action):
        self.asked.append(action)
        return Answer(self.allowed, self.code)


def proposal(state="passed", closed=None, chain=CHAIN, digest=None):
    return {
        "kind": "trade", "title": "rotate into cbZEC", "detail": "", 
        "requested_by": "CELL BASE-EXEC", "target_cell": "CELL BASE-EXEC",
        "target_chain": chain, "target_path": "", "target_contract": TARGET,
        "change_hash": digest or trade_hash(CHAIN, TARGET, AMOUNT, ROUTE, PRICE),
        "voter_count": 5, "rule": "trade_majority", "votes_needed": 3,
        "closes_at": "2026-12-12T11:00:00Z", "ts": "2026-12-12T10:00:00Z",
        "state": state, "veto_owner": None, "veto_governance": None,
        "closed_at": closed if closed is not None else time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                    time.gmtime()),
    }


def trade(amount=AMOUNT, route=ROUTE, fee=FEE):
    return {"amount_usd": amount, "route": route, "price_at_decision": PRICE,
            "fee_usd": fee}


class TestDecide(unittest.TestCase):
    def ask(self, prop, trade_row=None, price=PRICE, chains=("base",), window=15,
            gate=None):
        gate = gate or Gate()
        answer = dispatch_trade.decide(prop, trade_row if trade_row is not None else trade(),
                                       gate, price, list(chains), window, {})
        return answer, gate

    def test_a_passed_proposal_with_the_same_hash_is_allowed(self):
        answer, gate = self.ask(proposal())
        self.assertEqual(answer["gate_code"], "ok")
        self.assertTrue(answer["allowed"])
        self.assertEqual(len(gate.asked), 1)
        self.assertEqual(gate.asked[0]["class"], "mainnet")

    def test_a_chain_that_is_not_enabled_is_refused(self):
        answer, gate = self.ask(proposal(chain="sol"))
        self.assertEqual(answer["gate_code"], "chain_not_enabled")
        self.assertFalse(answer["allowed"])
        self.assertEqual(gate.asked, [], "VP was asked about a disabled chain")

    def test_no_trade_record_is_refused_and_named(self):
        gate = Gate()
        answer = dispatch_trade.decide(proposal(), None, gate, PRICE, ["base"], 15, {})
        self.assertEqual(answer["gate_code"], "no_trade_record")
        self.assertEqual(gate.asked, [])

    def test_a_hash_that_does_not_match_today_price_is_refused(self):
        answer, gate = self.ask(proposal(), price=PRICE * 1.01)
        self.assertEqual(answer["gate_code"], "price_moved")
        self.assertFalse(answer["allowed"])
        self.assertEqual(gate.asked, [], "VP was not asked, the hash already failed")

    def test_a_passed_proposal_past_the_window_is_refused(self):
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        answer, gate = self.ask(proposal(closed=old))
        self.assertEqual(answer["gate_code"], "too_old")
        self.assertEqual(gate.asked, [])

    def test_an_open_proposal_is_handed_to_vp_and_vp_says_no(self):
        gate = Gate(allowed=False, code="open")
        answer = dispatch_trade.decide(proposal(state="open"), trade(), gate, PRICE,
                                       ["base"], 15, {})
        self.assertEqual(answer["gate_code"], "open")
        self.assertFalse(answer["allowed"])
        self.assertEqual(len(gate.asked), 1)

    def test_the_amount_is_part_of_the_hash(self):
        prop = proposal()
        answer, gate = self.ask(prop, trade_row=trade(amount=46.0))
        self.assertEqual(answer["gate_code"], "price_moved")
        self.assertEqual(gate.asked, [])

    def test_no_fee_estimate_is_refused_and_named(self):
        """An unknown cost is a refusal, never a zero."""
        row = trade()
        del row["fee_usd"]
        gate = Gate()
        answer = dispatch_trade.decide(proposal(), row, gate, PRICE, ["base"], 15, {})
        self.assertEqual(answer["gate_code"], "no_fee_estimate")
        self.assertFalse(answer["allowed"])
        self.assertEqual(gate.asked, [], "VP was asked about a trade with no cost")

    def test_a_fee_of_zero_is_not_a_recorded_estimate(self):
        for fee in (0, 0.0, -1, "", "none"):
            gate = Gate()
            answer = dispatch_trade.decide(proposal(), trade(fee=fee), gate, PRICE,
                                           ["base"], 15, {})
            self.assertEqual(answer["gate_code"], "no_fee_estimate", repr(fee))
            self.assertEqual(gate.asked, [], repr(fee))


class TestNoKey(unittest.TestCase):
    def test_the_dispatch_holds_no_signing_call(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "scripts", "dispatch_trade.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        for word in ("eth_sign", "sendRawTransaction", "signTransaction", "privateKey"):
            self.assertNotIn(word, source)

    def test_the_dispatch_table_is_append_only(self):
        import sqlite3
        import tempfile
        db = os.path.join(tempfile.mkdtemp(), "dispatch.db")
        dispatch_trade.write_row(db, {"proposal_id": 1, "trade_hash": "a" * 64,
                                      "gate_code": "ok", "allowed": True, "at": "now"})
        with sqlite3.connect(db) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM dispatch")


if __name__ == "__main__":
    unittest.main()
