# PURPOSE: Test file that checks test readiness for honeycomb.
"""Tests for the readiness gate.

The point of these tests: no line can be a written-in PASS. Each check is
given a drifted stand-in and must turn red. A secret value must never leave the
gate, and no request may go out without a URL.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import readiness  # noqa: E402

URL = "https://project.example"
SECRET = "sb_secret_a_REAL_LOOKING_VALUE_9f3a"


def write(directory, name, body):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


class TestSecrets(unittest.TestCase):
    def test_the_three_names_are_reported_by_name_and_no_value_is_printed(self):
        env = {"SUPABASE_URL": URL, "SUPABASE_SECRET_KEY": SECRET,
               "SUPABASE_SERVICE_ROLE_KEY": ""}
        row = readiness.check_secrets(env)
        self.assertEqual(row.status, readiness.PASS)
        self.assertIn("SUPABASE_URL yes", row.detail)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY no", row.detail)
        self.assertNotIn("REAL_LOOKING_VALUE", row.detail)
        self.assertNotIn("project.example", row.detail)

    def test_a_missing_url_is_blocked_and_names_the_secret_and_the_place(self):
        row = readiness.check_secrets({"SUPABASE_SECRET_KEY": SECRET})
        self.assertEqual(row.status, readiness.BLOCKED)
        self.assertIn("SUPABASE_URL", row.detail)
        self.assertIn("Settings", row.detail)
        self.assertNotIn("REAL_LOOKING_VALUE", row.detail)

    def test_a_missing_key_is_blocked_and_names_the_key(self):
        row = readiness.check_secrets({"SUPABASE_URL": URL})
        self.assertEqual(row.status, readiness.BLOCKED)
        self.assertIn("SUPABASE_SECRET_KEY", row.detail)


class TestReachable(unittest.TestCase):
    def test_no_request_is_sent_when_the_url_is_missing(self):
        called = []
        row = readiness.check_reachable(
            {"SUPABASE_SECRET_KEY": SECRET},
            opener=lambda *a, **k: called.append(1))
        self.assertEqual(row.status, readiness.BLOCKED)
        self.assertEqual(called, [], "a request went out with no URL")

    def test_a_refused_key_is_a_failure_with_the_status_and_the_body(self):
        def refuse(*args, **kwargs):
            raise urllib.error.HTTPError(
                URL, 401, "Unauthorized", {},
                io.BytesIO(b'{"message":"Invalid API key"}'))

        row = readiness.check_reachable(
            {"SUPABASE_URL": URL, "SUPABASE_SECRET_KEY": SECRET}, opener=refuse)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("401", row.detail)
        self.assertIn("Invalid API key", row.detail)
        self.assertNotIn("REAL_LOOKING_VALUE", row.detail)


class TestThresholds(unittest.TestCase):
    def test_a_half_threshold_turns_the_vote_gate_line_red(self):
        row = readiness.check_vote_gate(lambda kind, count: count // 2)
        self.assertEqual(row.status, readiness.FAIL)

    def test_a_tie_turns_the_majority_line_red(self):
        row = readiness.check_trade_majority(lambda kind, count: count // 2)
        self.assertEqual(row.status, readiness.FAIL)

    def test_the_real_thresholds_pass(self):
        self.assertEqual(readiness.check_vote_gate().status, readiness.PASS)
        self.assertEqual(readiness.check_trade_majority().status, readiness.PASS)


class TestFeeGate(unittest.TestCase):
    def test_a_dispatch_that_ignores_the_fee_turns_the_line_red(self):
        row = readiness.check_fee_gate(
            lambda *args, **kwargs: {"gate_code": "ok", "allowed": True})
        self.assertEqual(row.status, readiness.FAIL)

    def test_a_dispatch_that_refuses_a_missing_fee_turns_the_line_green(self):
        def fake(proposal, trade, gate, price, chains, window, hashes):
            missing = "fee_usd" not in trade
            return {"gate_code": "no_fee_estimate" if missing else "ok"}

        row = readiness.check_fee_gate(fake)
        self.assertEqual(row.status, readiness.PASS)


class TestFeePath(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()

    def door_sql(self, revoke=True):
        body = ("create or replace function public.fee_ledger_write(p_row jsonb)\n"
                "returns jsonb\nlanguage plpgsql\nas $fn$\nbegin\n"
                "  insert into public.fee_ledger (kind) values ('gas');\nend $fn$;\n")
        if revoke:
            body += ("revoke all on function public.fee_ledger_write(jsonb) "
                     "from public, anon, authenticated;\n"
                     "grant execute on function public.fee_ledger_write(jsonb) "
                     "to service_role;\n")
        return write(self.directory, "door.sql", body)

    def test_no_door_file_is_red(self):
        row = readiness.check_fee_path(["fee_ledger_write"], tempfile.mkdtemp())
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("no SQL file", row.detail)

    def test_a_door_that_is_not_live_is_red_and_says_not_applied(self):
        self.door_sql()
        row = readiness.check_fee_path(["council_open"], self.directory)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("not applied", row.detail)
        self.assertIn("fee_ledger_write", row.detail)

    def test_a_live_door_without_the_revoke_is_red(self):
        self.door_sql(revoke=False)
        row = readiness.check_fee_path(["fee_ledger_write"], self.directory)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("revoke", row.detail)

    def test_a_live_gated_door_is_green(self):
        self.door_sql()
        row = readiness.check_fee_path(["fee_ledger_write"], self.directory)
        self.assertEqual(row.status, readiness.PASS)

    def test_an_unreadable_live_catalog_is_blocked_not_a_pass(self):
        self.door_sql()
        row = readiness.check_fee_path(None, self.directory)
        self.assertEqual(row.status, readiness.BLOCKED)


class TestPush(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.now = datetime(2026, 12, 12, 16, 0, tzinfo=timezone.utc)

    def capture(self, triggers=None, topic=None, at="2026-12-12T15:30:00Z"):
        names = readiness.PUSH_TRIGGERS if triggers is None else triggers
        body = {"_captured_at": at,
                "notify_topic": readiness.EXPECTED_TOPIC if topic is None else topic,
                "triggers": [{"name": name} for name in names]}
        return write(self.directory, "catalog.json", json.dumps(body))

    def test_the_function_and_the_three_triggers_are_green(self):
        row = readiness.check_push(["notify_push"], self.capture(), self.now)
        self.assertEqual(row.status, readiness.PASS)
        self.assertIn("notify_fee_ins", row.detail)

    def test_a_missing_trigger_is_red_and_names_it(self):
        triggers = [t for t in readiness.PUSH_TRIGGERS if t != "notify_fee_ins"]
        row = readiness.check_push(["notify_push"], self.capture(triggers), self.now)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("notify_fee_ins", row.detail)

    def test_a_function_absent_from_the_live_catalog_is_red(self):
        row = readiness.check_push(["council_open"], self.capture(), self.now)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("notify_push", row.detail)

    def test_a_changed_topic_is_red(self):
        row = readiness.check_push(["notify_push"],
                                   self.capture(topic="someone-else"), self.now)
        self.assertEqual(row.status, readiness.FAIL)

    def test_a_stale_capture_is_red(self):
        row = readiness.check_push(["notify_push"],
                                   self.capture(at="2026-12-01T00:00:00Z"), self.now)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("old", row.detail)

    def test_an_unreadable_live_catalog_is_blocked(self):
        row = readiness.check_push(None, self.capture(), self.now)
        self.assertEqual(row.status, readiness.BLOCKED)


class TestTheFeeRecord(unittest.TestCase):
    def test_a_sent_intent_without_a_fee_turns_the_line_red(self):
        row = readiness.check_fee_consistency(
            lambda: ([{"trade_hash": "a" * 64, "state": "sent"}], []))
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("intent_without_fee", row.detail)

    def test_a_clean_pair_turns_it_green(self):
        digest = "a" * 64
        row = readiness.check_fee_consistency(
            lambda: ([{"trade_hash": digest, "state": "filled"}],
                     [{"tx_hash": "0x" + "b2" * 32, "trade_hash": digest}]))
        self.assertEqual(row.status, readiness.PASS)

    def test_an_unreadable_pair_is_blocked_not_clean(self):
        def boom():
            raise RuntimeError("no connection")

        row = readiness.check_fee_consistency(boom)
        self.assertEqual(row.status, readiness.BLOCKED)


class TestIntentsSchema(unittest.TestCase):
    def facts(self, columns):
        return {"tables": {"chain_trade_intents": {
            "columns": [{"name": name} for name in columns]}}}

    def test_a_schema_without_amount_usd_is_red(self):
        directory = tempfile.mkdtemp()
        path = write(directory, "schema.json", json.dumps(self.facts(
            ["trade_hash", "chain", "target", "route", "price_at_proposal"])))
        row = readiness.check_intents_schema(path)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("amount_usd", row.detail)

    def test_the_real_capture_carries_every_field_the_hash_uses(self):
        self.assertEqual(readiness.check_intents_schema().status, readiness.PASS)

    def test_the_hash_fields_are_read_from_the_source(self):
        fields = readiness.hash_fields()
        for name in ("chain", "target", "amount_usd", "route"):
            self.assertIn(name, fields)


class TestDriftDoc(unittest.TestCase):
    def test_a_row_that_did_not_fail_turns_the_line_red(self):
        directory = tempfile.mkdtemp()
        path = write(directory, "doc.md",
                     "| E1 | x | `y` | yes | z |\n"
                     "| E2 | x | `y` | NO | z |\n")
        row = readiness.check_drift_doc(path)
        self.assertEqual(row.status, readiness.FAIL)
        self.assertIn("E2", row.detail)

    def test_a_document_with_no_rows_is_red(self):
        directory = tempfile.mkdtemp()
        row = readiness.check_drift_doc(write(directory, "doc.md", "# nothing\n"))
        self.assertEqual(row.status, readiness.FAIL)


class TestTheExitCode(unittest.TestCase):
    def test_every_pass_is_zero(self):
        rows = [readiness.Line("a", readiness.PASS, ""),
                readiness.Line("b", readiness.PASS, "")]
        self.assertEqual(readiness.exit_code(rows), 0)

    def test_one_failing_line_makes_the_exit_non_zero(self):
        rows = [readiness.Line("a", readiness.PASS, ""),
                readiness.Line("b", readiness.FAIL, "no")]
        self.assertEqual(readiness.exit_code(rows), 1)

    def test_a_blocked_line_also_makes_the_exit_non_zero(self):
        rows = [readiness.Line("a", readiness.BLOCKED, "no key")]
        self.assertEqual(readiness.exit_code(rows), 1)

    def test_an_empty_table_is_not_ready(self):
        self.assertEqual(readiness.exit_code([]), 1)


if __name__ == "__main__":
    unittest.main()
