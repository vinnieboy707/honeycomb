# PURPOSE: Test file that checks test cell log for honeycomb.
"""Tests for CELL LOGS (honeycomb/cell_log.py) and the maintenance reader.

No network. No real key. Every secret below is a fake string that no chain
would accept. The table is a temporary sqlite file with the same columns and
the same append-only triggers as the Supabase table.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from honeycomb.cell_log import (
    CellLog,
    LogRefused,
    RedactionError,
    Redactor,
    SqliteBackend,
    env_digest,
)
from honeycomb.maintenance import check, main

# Fake values. Nothing here is a key, and nothing is encrypted.
FAKE_HEX = "a" * 64
FAKE_HEX_PREFIXED = "0x" + "b" * 64
FAKE_BEARER = ("Bearer eyJhbGciOiJIUzI1NiJ9"
               ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
               ".abcdefghijklmnop")
# Joined at run time on purpose: a key-shaped literal in the tree trips the
# secret scan, and a scanner with a hole in it is worse than one extra line here.
FAKE_SK = "sk-" + "live-" + "abcdefghijklmnop1234"
FAKE_LABELLED = "api_key=abcdef123456"
FAKE_PEM = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    "MIIEowIBAAKCAQEAfakefakefakefakefakefakefake\n"
    "-----END RSA PRIVATE KEY-----"
)

REPRO = {
    "command": "python3 -m unittest tests.test_cell_log -v",
    "commit_sha": "0" * 40,
    "env_digest": "f" * 64,
    "input_hash": "e" * 64,
}


def make_log(path, cell="CELL BASE-HUNT"):
    return CellLog(cell, backend=SqliteBackend(path))


class TestRedaction(unittest.TestCase):
    def setUp(self):
        self.redactor = Redactor()

    def test_a_32_byte_hex_key_is_redacted(self):
        cleaned = self.redactor.clean("key " + FAKE_HEX + " end")
        self.assertNotIn(FAKE_HEX, cleaned)
        self.assertIn("[redacted]", cleaned)

    def test_a_prefixed_hex_key_is_redacted(self):
        cleaned = self.redactor.clean("wallet " + FAKE_HEX_PREFIXED)
        self.assertNotIn(FAKE_HEX_PREFIXED, cleaned)
        self.assertNotIn("bbbb", cleaned)

    def test_a_bearer_token_is_redacted(self):
        cleaned = self.redactor.clean("header: " + FAKE_BEARER)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", cleaned)
        self.assertIn("[redacted]", cleaned)

    def test_an_sk_key_is_redacted(self):
        cleaned = self.redactor.clean("using " + FAKE_SK + " now")
        self.assertNotIn(FAKE_SK, cleaned)
        self.assertIn("[redacted]", cleaned)

    def test_a_labelled_api_key_keeps_the_label_only(self):
        cleaned = self.redactor.clean("failed with " + FAKE_LABELLED)
        self.assertNotIn("abcdef123456", cleaned)
        self.assertIn("api_key=", cleaned)
        self.assertIn("[redacted]", cleaned)

    def test_a_pem_block_is_redacted(self):
        cleaned = self.redactor.clean("here\n" + FAKE_PEM + "\nthere")
        self.assertNotIn("MIIEowIBAAKCAQEA", cleaned)
        self.assertNotIn("BEGIN RSA PRIVATE KEY", cleaned)

    def test_an_authorization_header_is_redacted(self):
        cleaned = self.redactor.clean("Authorization: Token 1234abcd5678")
        self.assertNotIn("1234abcd5678", cleaned)

    def test_a_jwt_alone_is_redacted(self):
        token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI5OTk5In0.ZZZZZZZZZZZZZZZZ"
        cleaned = self.redactor.clean("value " + token)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", cleaned)

    def test_plain_text_is_unchanged(self):
        text = "pool 0xabc read ok in 41 ms, 3 candidates"
        self.assertEqual(self.redactor.clean(text), text)

    def test_a_non_text_field_is_refused(self):
        for value in (None, b"bytes", {"a": 1}, 3.5):
            with self.assertRaises(RedactionError):
                self.redactor.clean(value)

    def test_a_truncated_pem_is_refused_not_guessed(self):
        # No END line, so the block cannot be replaced. A leftover BEGIN line
        # means the text is not proven clean, so the write must be refused.
        with self.assertRaises(RedactionError) as caught:
            self.redactor.clean("-----BEGIN RSA PRIVATE KEY-----\nMIIEow")
        self.assertEqual(caught.exception.code, "residual_match")

    def test_a_nested_object_is_cleaned_field_by_field(self):
        cleaned = self.redactor.clean_obj({"a": [FAKE_SK, {"b": "ok"}]})
        self.assertNotIn(FAKE_SK, str(cleaned))
        self.assertEqual(cleaned["a"][1]["b"], "ok")


class TestRows(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "log.db")
        self.log = make_log(self.path)

    def tearDown(self):
        for name in ("log.db", "log.db-wal", "log.db-shm"):
            target = os.path.join(self.directory, name)
            if os.path.exists(target):
                os.remove(target)
        os.rmdir(self.directory)

    def rows(self):
        return SqliteBackend(self.path).recent(limit=100, failing_only=False)

    def test_one_log_writes_one_row_with_a_trace(self):
        row_id = self.log.log("read the pool", kind="log")
        self.assertGreater(row_id, 0)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message"], "read the pool")
        self.assertEqual(rows[0]["source_cell"], "CELL BASE-HUNT")
        self.assertEqual(len(rows[0]["trace_id"]), 32)

    def test_the_trace_you_give_is_kept(self):
        self.log.log("step one", trace_id="run-42")
        self.assertEqual(self.rows()[0]["trace_id"], "run-42")

    def test_a_bad_level_kind_or_chain_is_refused(self):
        with self.assertRaises(LogRefused) as level:
            self.log.log("x", level="critical")
        self.assertEqual(level.exception.code, "bad_level")

        with self.assertRaises(LogRefused) as kind:
            self.log.log("x", kind="gossip")
        self.assertEqual(kind.exception.code, "bad_kind")

        with self.assertRaises(LogRefused) as chain:
            self.log.log("x", chain="ethereum")
        self.assertEqual(chain.exception.code, "bad_chain")

    def test_a_bad_cell_name_is_refused_at_the_door(self):
        with self.assertRaises(LogRefused) as caught:
            CellLog("bob", backend=SqliteBackend(self.path))
        self.assertEqual(caught.exception.code, "bad_cell")

    def test_an_error_without_a_repro_block_is_refused(self):
        with self.assertRaises(LogRefused) as caught:
            self.log.log("something broke", level="error")
        self.assertEqual(caught.exception.code, "incomplete_repro")

    def test_fail_without_a_trace_is_refused(self):
        with self.assertRaises(LogRefused) as caught:
            self.log.fail("broke", trace_id="", repro=REPRO)
        self.assertEqual(caught.exception.code, "missing_trace")

    def test_fail_with_a_partial_repro_is_refused(self):
        with self.assertRaises(LogRefused) as caught:
            self.log.fail("broke", trace_id="t-1",
                          repro={"command": "make test"})
        self.assertEqual(caught.exception.code, "incomplete_repro")
        self.assertIn("commit_sha", caught.exception.detail)

    def test_fail_writes_the_four_repro_keys(self):
        self.log.fail("test failed", trace_id="t-1", repro=REPRO)
        row = self.rows()[0]
        self.assertEqual(row["level"], "error")
        self.assertEqual(row["trace_id"], "t-1")
        self.assertEqual(sorted(row["repro"]), ["command", "commit_sha",
                                                "env_digest", "input_hash"])

    def test_a_key_in_the_message_never_reaches_the_table(self):
        self.log.log("call failed for " + FAKE_SK)
        row = self.rows()[0]
        self.assertNotIn(FAKE_SK, row["message"])
        self.assertIn("[redacted]", row["message"])

    def test_a_key_in_the_context_never_reaches_the_table(self):
        self.log.log("read", context={"wallet": FAKE_HEX, "pool": "0xabc"})
        row = self.rows()[0]
        self.assertNotIn(FAKE_HEX, str(row["context"]))
        self.assertEqual(row["context"]["pool"], "0xabc")

    def test_a_key_in_the_command_never_reaches_the_table(self):
        self.log.log("ran", command="curl -H 'Authorization: Bearer abcdef123456'")
        row = self.rows()[0]
        self.assertNotIn("abcdef123456", row["command"])

    def test_a_row_that_cannot_be_cleaned_is_refused_and_not_written(self):
        with self.assertRaises(LogRefused) as caught:
            self.log.log("-----BEGIN RSA PRIVATE KEY-----\nMIIEow")
        self.assertEqual(caught.exception.code, "redaction_failed")
        self.assertEqual(self.rows(), [])

    def test_no_value_appears_in_the_exception_text(self):
        with self.assertRaises(LogRefused) as caught:
            self.log.log("x", context={"k": {"deep": FAKE_SK}}, level="weird")
        self.assertNotIn(FAKE_SK, str(caught.exception))

    def test_the_env_digest_hashes_names_only(self):
        digest = env_digest({"SECRET_ONE": "abc", "PATH": "/bin"})
        self.assertEqual(len(digest), 64)
        self.assertNotIn("abc", digest)
        self.assertEqual(digest, env_digest({"PATH": "/bin", "SECRET_ONE": "zzz"}))


class TestAppendOnly(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "log.db")
        self.backend = SqliteBackend(self.path)
        self.log = CellLog("CELL BASE-HUNT", backend=self.backend)
        self.log.log("one row")

    def tearDown(self):
        for name in ("log.db", "log.db-wal", "log.db-shm"):
            target = os.path.join(self.directory, name)
            if os.path.exists(target):
                os.remove(target)
        os.rmdir(self.directory)

    def test_an_update_is_refused(self):
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE cell_log SET message = 'edited'")

    def test_a_delete_is_refused(self):
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM cell_log")


class TestMaintenance(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "log.db")
        self.backend = SqliteBackend(self.path)
        self.base = CellLog("CELL BASE-HUNT", backend=self.backend)
        self.maint = CellLog("CELL MAINT", backend=self.backend)

    def tearDown(self):
        for name in ("log.db", "log.db-wal", "log.db-shm"):
            target = os.path.join(self.directory, name)
            if os.path.exists(target):
                os.remove(target)
        os.rmdir(self.directory)

    def test_a_clean_log_has_no_failures(self):
        self.base.log("read ok", trace_id="t-ok")
        self.assertEqual(check(backend=self.backend), [])

    def test_failures_group_by_cell_and_trace(self):
        for _ in range(3):
            self.base.fail("pool read failed", trace_id="t-1", repro=REPRO)
        self.base.fail("decode failed", trace_id="t-2", repro=REPRO)
        self.maint.fail("chmod failed", trace_id="t-3", repro=REPRO)

        items = check(backend=self.backend)
        self.assertEqual(len(items), 3)

        by_trace = {item["trace_id"]: item for item in items}
        self.assertEqual(by_trace["t-1"]["count"], 3)
        self.assertEqual(by_trace["t-1"]["cell"], "CELL BASE-HUNT")
        self.assertEqual(by_trace["t-2"]["count"], 1)
        self.assertEqual(by_trace["t-3"]["cell"], "CELL MAINT")
        self.assertEqual(items[0]["trace_id"], "t-1", "the worst group comes first")

    def test_each_item_carries_the_command_to_rebuild(self):
        self.base.fail("broke", trace_id="t-1", repro=REPRO)
        item = check(backend=self.backend)[0]
        self.assertEqual(item["command"], REPRO["command"])
        self.assertEqual(item["what_failed"], "broke")

    def test_a_non_zero_exit_counts_as_a_failure(self):
        self.base.log("strict run", kind="test", exit_code=1, trace_id="t-9")
        items = check(backend=self.backend)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["trace_id"], "t-9")

    def test_the_command_exits_one_when_a_failure_exists(self):
        self.base.fail("broke", trace_id="t-1", repro=REPRO)
        environment = {"HONEYCOMB_CELL_LOG_DB": self.path}
        with mock.patch.dict(os.environ, environment, clear=True):
            self.assertEqual(main(["check"]), 1)

    def test_the_command_exits_zero_on_a_clean_log(self):
        self.base.log("read ok", trace_id="t-ok")
        environment = {"HONEYCOMB_CELL_LOG_DB": self.path}
        with mock.patch.dict(os.environ, environment, clear=True):
            self.assertEqual(main(["check"]), 0)

    def test_the_command_refuses_a_log_it_cannot_read(self):
        missing = os.path.join(self.directory, "not-there.db")
        environment = {"HONEYCOMB_CELL_LOG_DB": missing}
        with mock.patch.dict(os.environ, environment, clear=True):
            self.assertEqual(main(["check"]), 1)


if __name__ == "__main__":
    unittest.main()
