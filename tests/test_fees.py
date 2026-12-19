"""Tests for the fee writer and the door it calls. No database, no key.

A refusal is proved for every rule, and a retry is proved to write nothing the
second time. The SQL is read as text, so the grant rule is a fact about this
tree.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from honeycomb.fees import FEE_KINDS, FeeRefused, record, validate  # noqa: E402

SQL = os.path.join(ROOT, "supabase", "sql", "fee_ledger_door.sql")
TX = "0x" + "a1" * 32

GOOD = {
    "project": "block_recovery",
    "chain": "base",
    "kind": "gas",
    "tx_hash": TX,
    "native_amount": "0.00042",
    "native_symbol": "ETH",
    "usd_at_time": "1.37",
    "price_source": "receipt",
}


class FakeTransport:
    """Stands in for Supabase: one row per (tx_hash, kind), like the table."""

    def __init__(self):
        self.rows = {}
        self.calls = []

    def rpc(self, name, args):
        self.calls.append((name, args))
        row = args["p_row"]
        key = (row["tx_hash"], row["kind"])
        if key in self.rows:
            return {"ok": True, "id": self.rows[key], "inserted": False}
        self.rows[key] = len(self.rows) + 1
        return {"ok": True, "id": self.rows[key], "inserted": True}


class FakeStore:
    def __init__(self):
        self.transport = FakeTransport()


def read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class TestRefusals(unittest.TestCase):
    def refuse(self, code, **changes):
        store = FakeStore()
        row = dict(GOOD)
        for key, value in changes.items():
            if value is None:
                row.pop(key, None)
            else:
                row[key] = value
        with self.assertRaises(FeeRefused) as caught:
            record(store, row)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(store.transport.calls, [],
                         "a refused row went on the wire")

    def test_a_non_finite_amount_is_refused(self):
        # R-COR-5: float() reads these, but none is a cost anyone paid.
        for raw in ("nan", "NaN", "inf", "-inf", "Infinity", float("nan"), float("inf")):
            with self.subTest(raw=raw):
                self.refuse("bad_amount", native_amount=raw)

    def test_a_non_finite_usd_at_time_is_refused(self):
        for raw in ("nan", "inf", float("nan")):
            with self.subTest(raw=raw):
                self.refuse("bad_usd", usd_at_time=raw)

    def test_a_finite_usd_at_time_still_passes(self):
        self.assertEqual(validate(dict(GOOD, usd_at_time="2.5"))["usd_at_time"], "2.5")

    def test_no_tx_hash_is_refused(self):
        self.refuse("missing_tx_hash", tx_hash=None)

    def test_a_tx_hash_that_is_not_0x_and_64_hex_is_refused(self):
        self.refuse("bad_tx_hash", tx_hash="0xabc")

    def test_an_upper_case_tx_hash_is_accepted_and_stored_lower_case(self):
        clean = validate(dict(GOOD, tx_hash="0x" + "A1" * 32))
        self.assertEqual(clean["tx_hash"], "0x" + "a1" * 32)

    def test_no_kind_is_refused(self):
        self.refuse("missing_kind", kind=None)

    def test_a_kind_the_table_does_not_allow_is_refused(self):
        self.refuse("bad_kind", kind="tip")

    def test_no_native_amount_is_refused(self):
        self.refuse("missing_amount", native_amount=None)

    def test_an_empty_native_amount_is_refused(self):
        self.refuse("missing_amount", native_amount="  ")

    def test_an_amount_that_is_not_a_number_is_refused(self):
        self.refuse("bad_amount", native_amount="about a dollar")

    def test_a_negative_amount_is_refused(self):
        self.refuse("negative_amount", native_amount="-0.1")

    def test_no_symbol_is_refused(self):
        self.refuse("missing_symbol", native_symbol=None)

    def test_a_project_outside_the_four_is_refused(self):
        self.refuse("bad_project", project="someone_else")

    def test_every_kind_the_table_allows_is_accepted(self):
        for kind in FEE_KINDS:
            clean = validate(dict(GOOD, kind=kind))
            self.assertEqual(clean["kind"], kind)


class TestTheWrite(unittest.TestCase):
    def test_a_clean_row_reaches_the_door_once(self):
        store = FakeStore()
        answer = record(store, GOOD)
        self.assertTrue(answer["ok"])
        self.assertTrue(answer["inserted"])
        name, args = store.transport.calls[0]
        self.assertEqual(name, "fee_ledger_write")
        self.assertEqual(args["p_row"]["tx_hash"], TX)
        self.assertEqual(args["p_row"]["kind"], "gas")
        self.assertNotIn("p_token", args, "the door takes no token")

    def test_a_retry_writes_nothing_the_second_time(self):
        store = FakeStore()
        first = record(store, GOOD)
        second = record(store, GOOD)
        self.assertTrue(first["inserted"])
        self.assertFalse(second["inserted"], "a retry counted the cost twice")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(store.transport.rows), 1)

    def test_two_different_kinds_on_one_transaction_are_two_rows(self):
        store = FakeStore()
        record(store, GOOD)
        record(store, dict(GOOD, kind="slippage"))
        self.assertEqual(len(store.transport.rows), 2)

    def test_the_amount_is_not_a_default(self):
        with self.assertRaises(FeeRefused) as caught:
            validate({key: value for key, value in GOOD.items()
                      if key != "native_amount"})
        self.assertEqual(caught.exception.code, "missing_amount")


class TestTheDoorInSql(unittest.TestCase):
    def setUp(self):
        self.sql = read(SQL)

    def test_the_door_exists_with_a_jsonb_row_and_no_token(self):
        self.assertIn("create or replace function public.fee_ledger_write(p_row jsonb)",
                      self.sql)
        signature = self.sql.split("create or replace function public.fee_ledger_write")[1]
        signature = signature.split("returns jsonb")[0]
        self.assertNotIn("p_token", signature)

    def test_only_the_service_role_may_execute_it(self):
        self.assertIn("revoke all on function public.fee_ledger_write(jsonb) "
                      "from public, anon, authenticated", self.sql)
        self.assertIn("grant execute on function public.fee_ledger_write(jsonb) "
                      "to service_role", self.sql)
        self.assertIn("not in ('service_role', 'postgres', 'supabase_admin')", self.sql)

    def test_a_retry_is_idempotent_in_sql_too(self):
        self.assertIn("on conflict (tx_hash, kind) do nothing", self.sql)
        self.assertIn("'inserted', false", self.sql)

    def test_every_refusal_code_is_in_the_door(self):
        for code in ("not_service_role", "missing_tx_hash", "bad_tx_hash",
                     "missing_kind", "bad_kind", "missing_amount", "bad_amount",
                     "negative_amount", "missing_symbol", "bad_project",
                     "bad_chain"):
            self.assertIn("'{}'".format(code), self.sql, code)

    def test_the_door_writes_once_and_only_into_the_ledger(self):
        body = self.sql.split("as $fn$")[1].split("$fn$;")[0]
        self.assertEqual(body.count("insert into public."), 1)
        self.assertIn("insert into public.fee_ledger", body)

    def test_the_door_does_not_send_sign_or_touch_the_push_topic(self):
        lowered = self.sql.lower()
        for banned in ("net.http_post", "eth_sendrawtransaction", "sign(",
                       "chenzo-keeper"):
            self.assertNotIn(banned, lowered)
        self.assertIn("notify_fee_ins", self.sql, "the alert trigger is not named")


if __name__ == "__main__":
    unittest.main()
