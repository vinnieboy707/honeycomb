"""Tests for the five file-reading endpoints in scripts/system_map.py.

The point of these tests: each endpoint must return the count that the files
actually hold, and a missing or broken file must answer `ok: false` with the
error, never a number. A number that a failed read invented would be the exact
fault this map exists to avoid, so both cases are proved here, through the same
HTTP path the page uses.

No socket leaves the machine: the server listens on 127.0.0.1 and a free port.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import system_map  # noqa: E402

FILE_ENDPOINTS = ("queue", "drift", "audit", "catalog", "archive")


def start(where: str) -> ThreadingHTTPServer:
    """Serve the handler on a free port with ROOT pointed at `where`."""
    system_map.ROOT = where
    server = ThreadingHTTPServer(("127.0.0.1", 0), system_map.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def fetch(server: ThreadingHTTPServer, path: str) -> tuple[int, dict]:
    """The status and the JSON body, for a 404 as well as a 200."""
    url = "http://127.0.0.1:{}{}".format(server.server_address[1], path)
    try:
        with urllib.request.urlopen(url, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


class Served(unittest.TestCase):
    """A base that serves one tree per test and stops the server after it."""

    where = ROOT

    def setUp(self):
        self.server = start(self.where)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()


class TestRealCountsFromTheRepo(Served):
    """Every number is read from the repo file in the test, then compared."""

    def test_queue_counts_match_the_queue_files(self):
        status, body = fetch(self.server, "/live/queue")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)

        rows = []
        for path in sorted(glob.glob(os.path.join(ROOT, "config", "queue", "*.json"))):
            with open(path, encoding="utf-8") as handle:
                rows.extend(json.load(handle).get("rows") or [])

        data = body["data"]
        self.assertEqual(data["asks"], len(rows))
        self.assertGreater(data["asks"], 0)
        self.assertEqual(sum(data["by_state"].values()), data["asks"])
        self.assertEqual(data["blocked"],
                         [row["id"] for row in rows if row.get("state") == "blocked"])
        self.assertEqual(len(data["files"]),
                         len(glob.glob(os.path.join(ROOT, "config", "queue", "*.json"))))
        for name in data["files"]:
            self.assertRegex(name["sha256"], r"^[0-9a-f]{64}$")

    def test_drift_counts_match_the_E_rows(self):
        status, body = fetch(self.server, "/live/drift")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)

        with open(os.path.join(ROOT, "docs", "AUDIT-MISMATCHES.md"), encoding="utf-8") as handle:
            text = handle.read()
        rows = [line for line in text.splitlines() if re.match(r"^\|\s*E\d+\s*\|", line)]
        failed = [line for line in rows if re.search(r"\|\s*yes\s*\|", line)]
        kept = [line for line in rows if re.search(r"\|\s*no\s*\|", line)]
        tree = re.search(r"tree at\s+`([0-9a-f]{7,40})`", text)

        data = body["data"]
        self.assertGreater(data["rows"], 0)
        self.assertEqual(data["rows"], len(rows))
        self.assertEqual(data["failed"], len(failed))
        self.assertEqual(data["kept"], len(kept))
        self.assertEqual(data["rows"], data["failed"] + data["kept"])
        self.assertEqual(data["tree"], tree.group(1) if tree else None)

    def test_audit_counts_match_the_capture(self):
        status, body = fetch(self.server, "/live/audit")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)

        with open(os.path.join(ROOT, "config", "supabase_audit.json"), encoding="utf-8") as handle:
            capture = json.load(handle)
        functions = capture.get("functions") or []

        data = body["data"]
        self.assertEqual(data["tables"], len(capture.get("tables") or []))
        self.assertEqual(data["views"], len(capture.get("views") or []))
        self.assertEqual(data["triggers"], len(capture.get("triggers") or []))
        self.assertEqual(data["functions"], len(functions))
        self.assertEqual(data["gated_writers"], len([f for f in functions if f.get("gated")]))
        self.assertGreater(data["tables"], 0)

    def test_catalog_counts_match_the_capture(self):
        status, body = fetch(self.server, "/live/catalog")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)

        with open(os.path.join(ROOT, "config", "live_catalog.json"), encoding="utf-8") as handle:
            capture = json.load(handle)

        data = body["data"]
        self.assertEqual(data["triggers"], len(capture.get("triggers") or []))
        self.assertEqual(data["functions"], len(capture.get("functions") or []))
        self.assertEqual(data["topic"], capture.get("notify_topic"))
        self.assertEqual(data["captured"], capture.get("_captured_at"))

    def test_archive_counts_match_the_index_and_the_folder(self):
        status, body = fetch(self.server, "/live/archive")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)

        folder = os.path.join(ROOT, "canon", "solana")
        with open(os.path.join(folder, "00-index.md"), encoding="utf-8") as handle:
            text = handle.read()
        rows = [line for line in text.splitlines() if re.match(r"^\|\s*\d+\s*\|", line)]
        documents = [name for name in os.listdir(folder) if name.endswith(".md")]

        data = body["data"]
        self.assertEqual(data["source_rows"], len(rows))
        self.assertEqual(data["documents"], len(documents))
        self.assertGreater(data["source_rows"], 0)

    def test_every_answer_carries_a_time_and_an_unknown_name_is_a_clean_refusal(self):
        for name in FILE_ENDPOINTS:
            status, body = fetch(self.server, "/live/" + name)
            self.assertEqual(status, 200, name)
            self.assertRegex(body["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", name)
            self.assertTrue("file" in body["data"] or "files" in body["data"], name)

        status, body = fetch(self.server, "/live/nonsense")
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])
        self.assertNotIn("data", body)


class Fixture(unittest.TestCase):
    """A small tree with known counts, so a failure can be aimed at one file."""

    def setUp(self):
        self.where = tempfile.mkdtemp(prefix="system-map-")
        self.write("config/queue/alpha.json", json.dumps({"rows": [
            {"id": "Q-1", "state": "open"},
            {"id": "Q-2", "state": "blocked"}]}))
        self.write("config/queue/beta.json", json.dumps({"rows": [
            {"id": "Q-3", "state": "queued"},
            {"id": "Q-4", "state": "blocked"}]}))
        self.write("docs/AUDIT-MISMATCHES.md",
                   "| test id | what it guards |\n| --- | --- |\n"
                   "| E1 | one | yes |\n| E2 | two | yes |\n"
                   "0 of 2 rows fail on drift. The working tree at `abc1234`.\n")
        self.write("config/supabase_audit.json", json.dumps({
            "_what": "captured 2026-01-02 through the connector",
            "functions": [{"name": "a", "gated": True, "anon": True, "writes": True},
                          {"name": "b", "gated": False, "anon": False, "writes": False}],
            "tables": ["one", "two"], "views": ["v"], "triggers": ["t"]}))
        self.write("config/live_catalog.json", json.dumps({
            "_captured_at": "2026-01-02T03:04:05Z", "notify_topic": "topic-x",
            "functions": [{"name": "notify_push"}],
            "triggers": [{"name": "one"}, {"name": "two"}]}))
        self.write("docs/QUEUE.md",
                   "| ID | Your ask | Cell | State |\n| --- | --- | --- | --- |\n"
                   "| Q-1 | one | CELL A | `open` |\n| Q-2 | two | CELL A | `blocked` |\n"
                   "| Q-3 | three | CELL B | `queued` |\n| Q-4 | four | CELL B | `blocked` |\n")
        self.write("canon/solana/00-index.md",
                   "| # | Source | URL |\n| --- | --- | --- |\n"
                   "| 1 | a | https://a |\n| 2 | b | https://b |\n| 3 | c | https://c |\n"
                   "| `x.md` | `" + "0" * 64 + "` | a document |\n")
        self.server = start(self.where)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        system_map.ROOT = ROOT
        shutil.rmtree(self.where, ignore_errors=True)

    def write(self, name, body):
        path = os.path.join(self.where, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)

    def assertRefused(self, name):
        """The answer is ok:false, it names the error, and it holds no number."""
        status, body = fetch(self.server, "/live/" + name)
        self.assertEqual(status, 200, name)
        self.assertFalse(body["ok"], body)
        self.assertTrue(body.get("error"), body)
        self.assertNotIn("data", body, body)
        for number in ("asks", "by_state", "rows", "tables", "views", "triggers",
                       "functions", "gated_writers", "source_rows", "documents"):
            self.assertNotIn(number, body, name)
        return body


class TestCountsFromAFixture(Fixture):
    """The same endpoints, on a tree with numbers small enough to check by eye."""

    def test_queue(self):
        status, body = fetch(self.server, "/live/queue")
        self.assertTrue(body["ok"], body)
        data = body["data"]
        self.assertEqual(data["asks"], 4)
        self.assertEqual(data["by_state"], {"open": 1, "queued": 1, "blocked": 2})
        self.assertEqual(data["blocked"], ["Q-2", "Q-4"])

    def test_drift(self):
        status, body = fetch(self.server, "/live/drift")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["rows"], 2)
        self.assertEqual(body["data"]["failed"], 2)
        self.assertEqual(body["data"]["kept"], 0)
        self.assertEqual(body["data"]["tree"], "abc1234")

    def test_audit(self):
        status, body = fetch(self.server, "/live/audit")
        self.assertTrue(body["ok"], body)
        data = body["data"]
        self.assertEqual((data["tables"], data["views"], data["triggers"]), (2, 1, 1))
        self.assertEqual((data["functions"], data["gated_writers"]), (2, 1))
        self.assertEqual(data["captured"], "2026-01-02")

    def test_catalog(self):
        status, body = fetch(self.server, "/live/catalog")
        self.assertTrue(body["ok"], body)
        data = body["data"]
        self.assertEqual(data["triggers"], 2)
        self.assertEqual(data["functions"], 1)
        self.assertEqual(data["topic"], "topic-x")
        self.assertEqual(data["captured"], "2026-01-02T03:04:05Z")

    def test_archive(self):
        status, body = fetch(self.server, "/live/archive")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["source_rows"], 3)
        self.assertEqual(body["data"]["documents"], 1)


class TestMissingFile(Fixture):
    """A file that is not there is refused, and never answered with a number."""

    def test_missing_queue_group_shows_as_lost_asks(self):
        # The folder cannot name the groups it should hold, so the ids in
        # docs/QUEUE.md are the check: Q-3 and Q-4 vanish with beta.json.
        os.remove(os.path.join(self.where, "config", "queue", "beta.json"))
        body = self.assertRefused("queue")
        self.assertIn("group file is missing", body["error"])
        self.assertIn("Q-3", body["error"])
        self.assertIn("Q-4", body["error"])

    def test_a_new_ask_the_document_has_not_caught_up_with_is_not_an_error(self):
        self.write("config/queue/beta.json", json.dumps({"rows": [
            {"id": "Q-3", "state": "queued"},
            {"id": "Q-4", "state": "blocked"},
            {"id": "Q-5", "state": "open"}]}))
        status, body = fetch(self.server, "/live/queue")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["asks"], 5)

    def test_missing_drift_document(self):
        os.remove(os.path.join(self.where, "docs", "AUDIT-MISMATCHES.md"))
        body = self.assertRefused("drift")
        self.assertIn("AUDIT-MISMATCHES.md", body["error"])

    def test_missing_audit_capture(self):
        os.remove(os.path.join(self.where, "config", "supabase_audit.json"))
        self.assertIn("supabase_audit.json", self.assertRefused("audit")["error"])

    def test_missing_catalog_capture(self):
        os.remove(os.path.join(self.where, "config", "live_catalog.json"))
        self.assertIn("live_catalog.json", self.assertRefused("catalog")["error"])

    def test_missing_archive_index(self):
        os.remove(os.path.join(self.where, "canon", "solana", "00-index.md"))
        self.assertIn("00-index.md", self.assertRefused("archive")["error"])

    def test_missing_queue_folder(self):
        shutil.rmtree(os.path.join(self.where, "config", "queue"))
        self.assertRefused("queue")


class TestBrokenFile(Fixture):
    """A file that is damaged is refused with the parser's own words."""

    def test_broken_queue_json(self):
        self.write("config/queue/alpha.json", "{\"rows\": [")
        body = self.assertRefused("queue")
        self.assertIn("JSON", body["error"])

    def test_broken_audit_json(self):
        self.write("config/supabase_audit.json", "")
        self.assertIn("JSON", self.assertRefused("audit")["error"])

    def test_broken_catalog_json(self):
        self.write("config/live_catalog.json", "not json at all")
        self.assertIn("JSON", self.assertRefused("catalog")["error"])

    def test_audit_without_the_shape_it_needs(self):
        self.write("config/supabase_audit.json", json.dumps(["a list, not a capture"]))
        self.assertRefused("audit")

    def test_empty_drift_table_is_a_refusal_not_a_score(self):
        self.write("docs/AUDIT-MISMATCHES.md", "| test id | what it guards |\n| --- | --- |\n")
        body = self.assertRefused("drift")
        self.assertIn("cannot be empty", body["error"])

    def test_a_file_that_vanishes_between_reads_is_still_refused(self):
        # The read is on every request, so a file removed after the last good
        # answer must not leave the old number in place.
        status, body = fetch(self.server, "/live/catalog")
        self.assertTrue(body["ok"], body)
        os.remove(os.path.join(self.where, "config", "live_catalog.json"))
        self.assertRefused("catalog")


if __name__ == "__main__":
    unittest.main()
