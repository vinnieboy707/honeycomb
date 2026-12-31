# PURPOSE: Test file that checks test system map for honeycomb.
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


#
# The four chain-weather readers. Every upstream is a local stub, so these
# checks need no network and a refusal cannot be mistaken for a quiet internet.
#

NUMBERS = ("slot", "epoch", "slotInEpoch", "slotsInEpoch", "absoluteSlot",
           "p50_sol", "p95_sol", "p99_sol", "inAmount", "outAmount",
           "priceImpactPct", "slippageBps", "routePlan", "block")


def stub(answers=None, default=(200, b"{}")):
    """A local HTTP server that answers from a table, keyed by JSON-RPC method."""
    table = answers or {}

    class Stub(BaseHTTPRequestHandler):
        def _reply(self):
            method = ""
            if self.command == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    method = json.loads(raw.decode("utf-8") or "{}").get("method") or ""
                except ValueError:
                    method = ""
            status, body = table.get(method, default)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = _reply
        do_POST = _reply

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def url_of(server) -> str:
    return "http://127.0.0.1:{}/".format(server.server_address[1])


class Weather(unittest.TestCase):
    """Serves the map endpoints, with every upstream pointed at a stub."""

    NAMES = ("solana", "jito", "jupiter", "base")
    KEYS = {"solana": "SOLANA_RPC", "jito": "JITO_TIPS",
            "jupiter": "JUPITER", "base": "BASE_RPC"}

    def setUp(self):
        self.saved = {key: getattr(system_map, key) for key in self.KEYS.values()}
        self.stubs = []
        self.server = start(ROOT)

    def tearDown(self):
        for key, value in self.saved.items():
            setattr(system_map, key, value)
        self.server.shutdown()
        self.server.server_close()
        for server in self.stubs:
            server.shutdown()
            server.server_close()

    def point_at(self, names, answers=None, default=(200, b"{}")):
        """Give `names` a stub to talk to, and return that stub."""
        server = stub(answers, default)
        self.stubs.append(server)
        for name in names:
            setattr(system_map, self.KEYS[name], url_of(server))
        return server

    def assertRefused(self, name, expect):
        """ok:false, the error text, and no number anywhere in the answer."""
        status, body = fetch(self.server, "/live/" + name)
        self.assertEqual(status, 200, name)
        self.assertFalse(body["ok"], body)
        self.assertIn(expect, body.get("error") or "", body)
        self.assertNotIn("data", body, name)
        for number in NUMBERS:
            self.assertNotIn(number, body, name)
        return body


class TestWeatherRefusesABadUpstream(Weather):

    def test_upstream_error_status_is_refused(self):
        for name in self.NAMES:
            with self.subTest(endpoint=name):
                self.point_at([name], default=(503, b"the upstream is down"))
                body = self.assertRefused(name, "HTTP 503")
                self.assertIn("the upstream is down", body["error"])

    def test_bad_json_is_refused(self):
        for name in self.NAMES:
            with self.subTest(endpoint=name):
                self.point_at([name], default=(200, b"<html>not json</html>"))
                self.assertRefused(name, "JSON")

    def test_an_answer_without_the_fields_is_refused(self):
        cases = {
            "solana": (b'{"jsonrpc":"2.0","id":1,"result":{}}', "no slot or epoch"),
            "jito": (b"[]", "no tip floor rows"),
            "jupiter": (b'{"slippageBps":50}', "no route"),
            "base": (b'{"jsonrpc":"2.0","id":1,"result":"nope"}', "no block number"),
        }
        for name, (body, expect) in cases.items():
            with self.subTest(endpoint=name):
                self.point_at([name], default=(200, body))
                self.assertRefused(name, expect)

    def test_a_closed_port_is_refused(self):
        for name in self.NAMES:
            with self.subTest(endpoint=name):
                setattr(system_map, self.KEYS[name], "http://127.0.0.1:1/")
                self.assertRefused(name, "Error")

    def test_one_failed_read_does_not_poison_the_others(self):
        # The page reads all four at once, so a stopped upstream must leave the
        # other three answering from their own sources.
        self.point_at(["jito"], default=(500, b"boom"))
        ok_stub = self.point_at(["base"], {"eth_blockNumber": (
            200, b'{"jsonrpc":"2.0","id":1,"result":"0x2a"}')})
        status, body = fetch(self.server, "/live/base")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["block"], 42)
        self.assertEqual(ok_stub.server_address[1], self.stubs[-1].server_address[1])
        self.assertRefused("jito", "HTTP 500")


class TestWeatherReadsItsStub(Weather):
    """The counter-check: a stub that answers well gives its own numbers."""

    def test_solana(self):
        self.point_at(["solana"], {
            "getSlot": (200, b'{"jsonrpc":"2.0","id":1,"result":42}'),
            "getEpochInfo": (200, b'{"jsonrpc":"2.0","id":2,"result":'
                                  b'{"epoch":7,"slotIndex":5,"slotsInEpoch":100,'
                                  b'"absoluteSlot":42}}')})
        status, body = fetch(self.server, "/live/solana")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["slot"], 42)
        self.assertEqual(body["data"]["epoch"], 7)
        self.assertEqual(body["data"]["slotsInEpoch"], 100)

    def test_jito(self):
        self.point_at(["jito"], {"": (200, b'[{"time":"2026-01-01T00:00:00Z",'
                                             b'"landed_tips_50th_percentile":0.00001,'
                                             b'"landed_tips_95th_percentile":0.0002}]')})
        status, body = fetch(self.server, "/live/jito")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["p50_sol"], 0.00001)
        self.assertEqual(body["data"]["time"], "2026-01-01T00:00:00Z")

    def test_jupiter(self):
        self.point_at(["jupiter"], {"": (200, b'{"inAmount":"100000000",'
                                               b'"outAmount":"5800000","priceImpactPct":"0",'
                                               b'"slippageBps":50,"routePlan":[1]}')})
        status, body = fetch(self.server, "/live/jupiter")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["outAmount"], "5800000")
        self.assertEqual(body["data"]["routePlan"], 1)

    def test_base(self):
        self.point_at(["base"], {"eth_blockNumber": (
            200, b'{"jsonrpc":"2.0","id":1,"result":"0x2a"}')})
        status, body = fetch(self.server, "/live/base")
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["data"]["block"], 42)


if __name__ == "__main__":
    unittest.main()
