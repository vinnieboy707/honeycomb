"""Tests for the caller between the council and VP. No socket, no key.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass
from unittest import mock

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
        # Closed "now" (below), so the window must still be open now: a close
        # after closes_at is an expiry, and the gate recounts that (R-COR-4).
        "closes_at": "2099-12-31T23:59:59Z", "ts": "2026-12-12T10:00:00Z",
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

    def test_a_non_finite_fee_estimate_is_refused(self):
        # R-COR-5: float("nan") <= 0 is False, so a NaN fee used to pass.
        for fee in ("nan", "NaN", "inf", float("nan"), float("inf")):
            with self.subTest(fee=fee):
                answer, gate = self.ask(proposal(), trade(fee=fee))
                self.assertEqual(answer["gate_code"], "no_fee_estimate")
                self.assertFalse(answer["allowed"])
                self.assertEqual(gate.asked, [], "VP was asked about a NaN fee")

    def test_a_non_finite_amount_is_refused(self):
        for amount in ("nan", "inf", float("-inf")):
            with self.subTest(amount=amount):
                answer, gate = self.ask(proposal(), trade(amount=amount))
                self.assertEqual(answer["gate_code"], "no_trade_record")
                self.assertEqual(gate.asked, [])

    def test_a_non_finite_price_is_refused(self):
        answer, gate = self.ask(proposal(), price=float("nan"))
        self.assertEqual(answer["gate_code"], "no_price")
        self.assertEqual(gate.asked, [])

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


ROW = {"proposal_id": 1, "trade_hash": "a" * 64, "gate_code": "ok",
       "allowed": True, "at": "now"}


class FakeTransport:
    """Records every RPC and answers what the door would answer."""

    def __init__(self, answer=None):
        self.calls = []
        self.answer = answer if answer is not None else {"ok": True, "id": 7}

    def rpc(self, name, args):
        self.calls.append((name, args))
        return self.answer


class FakeStore:
    """The council store the live path sees, with no socket.

    Stands in for honeycomb.council.SupabaseStore (the real counterpart,
    exercised against the live tables by scripts/dispatch_trade.py). Its rows
    carry the same hash chain the database trigger writes, and a passed
    proposal carries the yes votes that made it pass, because the gate
    recounts the votes and walks the chain (R-COR-4).
    """

    def __init__(self, rows, answer=None):
        from honeycomb.council import PROPOSAL_FIELDS, VOTE_FIELDS, chain_hash
        self.transport = FakeTransport(answer)
        # The live table gives each row its own id; the fixture does not.
        self._rows, self._votes = [], []
        prev, vprev = "GENESIS", "GENESIS"
        for index, row in enumerate(rows):
            sealed = dict(row, id=row.get("id", index + 1), prev_hash=prev)
            sealed["row_hash"] = prev = chain_hash(prev, PROPOSAL_FIELDS, sealed)
            self._rows.append(sealed)
            if sealed.get("state") == "passed":
                for number in range(int(sealed["votes_needed"])):
                    vote = {"id": len(self._votes) + 1, "proposal_id": sealed["id"],
                            "cell": "CELL VOTER {}".format(number), "vote": "yes",
                            "reason": "", "ts": sealed["ts"], "prev_hash": vprev}
                    vote["row_hash"] = vprev = chain_hash(vprev, VOTE_FIELDS, vote)
                    self._votes.append(vote)

    def proposals(self):
        return list(self._rows)

    def votes(self, proposal_id=None):
        return [dict(row) for row in self._votes
                if proposal_id is None or row["proposal_id"] == int(proposal_id)]


QUOTE = {"ok": True, "price": PRICE, "verified_by": "geckoterminal",
         "sources": ["dexscreener", "geckoterminal"],
         "bound_bps": 50, "spread_bps": 1.2, "at": "2026-12-13T00:00:00Z",
         "fresh": [True, True],
         "used": [{"source": "dexscreener", "price": PRICE, "fresh": True, "age_s": 0.0},
                  {"source": "geckoterminal", "price": PRICE, "fresh": True, "age_s": 0.0}],
         "failed": {}}


class TestInputGuards(unittest.TestCase):
    """A row that is missing its fields is a refusal with a name, not a crash."""

    def test_a_trade_record_with_no_amount_is_refused_and_not_a_crash(self):
        row = trade()
        del row["amount_usd"]
        gate = Gate()
        answer = dispatch_trade.decide(proposal(), row, gate, PRICE, ["base"], 15, {})
        self.assertEqual(answer["gate_code"], "no_trade_record")
        self.assertFalse(answer["allowed"])
        self.assertEqual(gate.asked, [], "VP was asked about a row with no amount")

    def test_a_trade_record_with_no_route_is_refused_and_not_a_crash(self):
        for route in ("", None, "   "):
            row = trade()
            row["route"] = route
            gate = Gate()
            answer = dispatch_trade.decide(proposal(), row, gate, PRICE, ["base"], 15, {})
            self.assertEqual(answer["gate_code"], "no_trade_record", repr(route))
            self.assertEqual(gate.asked, [], repr(route))

    def test_an_amount_that_is_not_a_number_is_refused_and_not_a_crash(self):
        row = trade()
        row["amount_usd"] = "lots"
        answer = dispatch_trade.decide(proposal(), row, Gate(), PRICE, ["base"], 15, {})
        self.assertEqual(answer["gate_code"], "no_trade_record")


class TestFeeWrite(unittest.TestCase):
    """The one call site of the fee writer, and its refusal."""

    def test_a_fee_row_that_the_door_refuses_comes_back_as_its_code(self):
        def writer(_row):
            raise dispatch_trade.FeeRefused("bad_tx_hash", "0x and 64 hex")
        answer = dispatch_trade.record_fee({"kind": "gas"}, writer=writer)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "bad_tx_hash")

    def test_a_fee_write_that_works_reports_the_door_answer(self):
        answer = dispatch_trade.record_fee({}, writer=lambda row: {"ok": True, "inserted": False})
        self.assertTrue(answer["ok"])
        self.assertFalse(answer["inserted"])

    def test_a_fee_row_that_is_not_a_row_is_refused_before_any_call(self):
        called = []
        answer = dispatch_trade.record_fee("gas", writer=called.append)
        self.assertEqual(answer["code"], "bad_fee_row")
        self.assertEqual(called, [])

    def test_a_fee_write_that_raises_a_strange_error_is_not_a_success(self):
        def writer(_row):
            raise RuntimeError("socket closed")
        answer = dispatch_trade.record_fee({}, writer=writer)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "fee_write_failed")


class TestLedgerWrite(unittest.TestCase):
    """The gate row goes to trade_dispatch through its door, or it is a failure."""

    def test_the_ledger_write_uses_its_door_and_the_cell_token(self):
        store = FakeStore([proposal()])
        answer = dispatch_trade.write_ledger(store, ROW, {"CELL VP": "tok"})
        self.assertTrue(answer["ok"])
        name, args = store.transport.calls[0]
        self.assertEqual(name, "trade_dispatch_write")
        self.assertEqual(args["p_cell"], "CELL VP")
        self.assertEqual(args["p_token"], "tok")
        self.assertEqual(args["p_row"]["gate_code"], "ok")
        self.assertEqual(args["p_row"]["trade_hash"], ROW["trade_hash"])

    def test_a_refusal_from_the_door_is_a_named_failure(self):
        store = FakeStore([proposal()], answer={"ok": False, "code": "bad_token"})
        answer = dispatch_trade.write_ledger(store, ROW, {"CELL VP": "tok"})
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "bad_token")

    def test_no_token_stops_the_write_before_any_call(self):
        store = FakeStore([proposal()])
        answer = dispatch_trade.write_ledger(store, ROW, {})
        self.assertEqual(answer["code"], "no_token")
        self.assertEqual(store.transport.calls, [])

    def test_a_store_with_no_transport_is_refused_not_faked(self):
        answer = dispatch_trade.write_ledger(object(), ROW, {"CELL VP": "tok"})
        self.assertEqual(answer["code"], "no_transport")


class TestLivePass(unittest.TestCase):
    """main() on the live path: one ledger row, no local row, loud failures."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = os.path.join(self.dir, "dispatch.db")
        self.log_db = os.path.join(self.dir, "vault_store.db")
        self.trades = os.path.join(self.dir, "trades.json")

    def write_trades(self, with_fee=True):
        row = trade()
        if with_fee:
            row["fee_row"] = {"tx_hash": "0x" + "a" * 64, "kind": "gas",
                              "native_amount": "0.001", "native_symbol": "ETH"}
        with open(self.trades, "w", encoding="utf-8") as handle:
            json.dump({"1": row}, handle)

    def run_pass(self, store, writer=None, price_side=None):
        side = price_side or (lambda address, chain, timeout=20.0: dict(QUOTE))
        args = argparse.Namespace(proposals="", trades=self.trades, db=self.db,
                                  log_db=self.log_db, chains="base",
                                  cells=["CELL VP"], window=15, timeout=1.0)
        with mock.patch.object(dispatch_trade, "store_from_env", lambda: store), \
                mock.patch.object(dispatch_trade, "two_source_price", side), \
                mock.patch.object(dispatch_trade, "tokens_from_env",
                                  lambda: {"CELL VP": "tok"}), \
                mock.patch.object(dispatch_trade, "record_from_env",
                                  writer or (lambda row: {"ok": True, "inserted": True})):
            return dispatch_trade.main(args)

    def logged(self):
        import sqlite3
        with sqlite3.connect(self.log_db) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in
                    conn.execute("SELECT * FROM cell_log ORDER BY id").fetchall()]

    def test_a_live_pass_writes_the_gate_row_to_trade_dispatch(self):
        self.write_trades()
        store = FakeStore([proposal()])
        code = self.run_pass(store)
        self.assertEqual(code, 0)
        self.assertEqual(len(store.transport.calls), 1)
        name, args = store.transport.calls[0]
        self.assertEqual(name, "trade_dispatch_write")
        self.assertEqual(args["p_row"]["gate_code"], "ok")
        self.assertFalse(os.path.exists(self.db),
                         "the live path wrote the local table as well")

    def test_a_refused_fee_row_turns_the_release_into_a_refusal(self):
        self.write_trades()
        store = FakeStore([proposal()])

        def writer(_row):
            raise dispatch_trade.FeeRefused("bad_tx_hash", "0x and 64 hex")

        code = self.run_pass(store, writer=writer)
        self.assertEqual(code, 1, "a lost fee row did not fail the run")
        name, args = store.transport.calls[0]
        self.assertEqual(name, "trade_dispatch_write")
        self.assertEqual(args["p_row"]["gate_code"], "fee_write_failed")

    def test_a_refused_ledger_row_exits_non_zero(self):
        self.write_trades()
        store = FakeStore([proposal()], answer={"ok": False, "code": "bad_token"})
        code = self.run_pass(store)
        self.assertEqual(code, 1, "a ledger refusal did not fail the run")

    def test_no_fee_row_means_no_fee_write(self):
        self.write_trades(with_fee=False)
        called = []
        store = FakeStore([proposal()])
        code = self.run_pass(store, writer=called.append)
        self.assertEqual(code, 0)
        self.assertEqual(called, [], "the dispatch invented a fee row")

    def test_the_price_is_logged_fresh_or_cached_with_its_age(self):
        self.write_trades()
        store = FakeStore([proposal()])
        cached_quote = dict(QUOTE)
        cached_quote["fresh"] = [True, False]
        cached_quote["used"] = [
            {"source": "dexscreener", "price": PRICE, "fresh": True, "age_s": 0.0},
            {"source": "geckoterminal", "price": PRICE, "fresh": False, "age_s": 41.5}]
        code = self.run_pass(store, price_side=lambda a, c, timeout=20.0: dict(cached_quote))
        self.assertEqual(code, 0)
        rows = [row for row in self.logged() if row["rule_id"] == "dispatch.price"]
        self.assertEqual(len(rows), 1, "the price provenance was not logged")
        context = json.loads(rows[0]["context"])
        self.assertEqual(context["fresh"], [True, False])
        gecko = [row for row in context["used"] if row["source"] == "geckoterminal"][0]
        self.assertFalse(gecko["fresh"], "a cached price was logged as fresh")
        self.assertEqual(gecko["age_s"], 41.5)

    def test_a_ledger_row_the_door_took_is_the_only_record(self):
        self.write_trades()
        store = FakeStore([proposal()])
        self.run_pass(store)
        self.assertFalse(os.path.exists(self.db))

    def test_a_price_the_two_sources_disagree_on_is_refused_and_recorded(self):
        self.write_trades()
        store = FakeStore([proposal()])

        def side(address, chain, timeout=20.0):
            raise dispatch_trade.PriceRefused(
                "price_divergence", "120.0 bps apart, bound 50",
                {"prices": {"dexscreener": 100.0, "geckoterminal": 101.2},
                 "sources": ["dexscreener", "geckoterminal"],
                 "hosts": ["api.dexscreener.com", "api.geckoterminal.com"],
                 "spread_bps": 119.3, "bound_bps": 50,
                 "at": "2026-12-13T00:00:00Z", "code": "price_divergence"})

        code = self.run_pass(store, price_side=side)
        self.assertEqual(code, 0)
        name, args = store.transport.calls[0]
        self.assertEqual(args["p_row"]["gate_code"], "price_unverified")
        rows = [row for row in self.logged() if row["rule_id"] == "dispatch.price"]
        self.assertEqual(len(rows), 1, "the refusal was not recorded")
        context = json.loads(rows[0]["context"])
        self.assertEqual(context["code"], "price_divergence")
        self.assertEqual(context["prices"], {"dexscreener": 100.0,
                                             "geckoterminal": 101.2})
        self.assertEqual(context["sources"], ["dexscreener", "geckoterminal"])
        self.assertEqual(context["at"], "2026-12-13T00:00:00Z")

    def test_a_failed_price_source_blocks_the_action_and_is_recorded(self):
        self.write_trades()
        store = FakeStore([proposal()])

        def side(address, chain, timeout=20.0):
            raise dispatch_trade.PriceRefused(
                "price_source_failed", "geckoterminal said unreachable",
                {"prices": {"dexscreener": 739.54}, "sources": ["dexscreener",
                 "geckoterminal"], "hosts": ["api.dexscreener.com"],
                 "failed": "geckoterminal", "why": "unreachable",
                 "at": "2026-12-13T00:00:00Z", "code": "price_source_failed"})

        code = self.run_pass(store, price_side=side)
        self.assertEqual(code, 0)
        name, args = store.transport.calls[0]
        self.assertEqual(args["p_row"]["gate_code"], "price_unverified")
        rows = [row for row in self.logged() if row["rule_id"] == "dispatch.price"]
        self.assertEqual(len(rows), 1)
        context = json.loads(rows[0]["context"])
        self.assertEqual(context["code"], "price_source_failed")
        self.assertEqual(context["failed"], "geckoterminal")
        self.assertNotIn(0, context["prices"].values(),
                         "a failed read became a zero")
        self.assertEqual(list(context["prices"].values()), [739.54])


if __name__ == "__main__":
    unittest.main()
