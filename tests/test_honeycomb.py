"""Tests for the Honeycomb server. Standard library unittest only.

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from honeycomb.app import HoneycombApp                     # noqa: E402
from honeycomb.audit import audit_code                     # noqa: E402
from honeycomb.cells import CANONICAL_CELLS, CellRegistry  # noqa: E402
from honeycomb.geodesic import geodesic_calculator         # noqa: E402
from honeycomb.httpd import bind_http_server               # noqa: E402
from honeycomb.ratelimit import SlidingWindowLimiter       # noqa: E402
from honeycomb.router import parse_intent                  # noqa: E402
from honeycomb.scanner import scan_directory               # noqa: E402
from honeycomb.vault import Vault                          # noqa: E402


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class TempAppMixin:
    def make_app(self, rate_limit: int = 1000) -> HoneycombApp:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        app = HoneycombApp(
            root=REPO_ROOT,
            vault_path=os.path.join(self._tmp.name, "vault_store.db"),
            host="127.0.0.1", port=0,
            rate_limit=rate_limit, rate_window=60.0,
            log=lambda msg: None,
        )
        self.addCleanup(app.close)
        return app


class TestRouterIntent(unittest.TestCase):
    def test_scan_prompt(self):
        parsed = parse_intent("scan my directories")
        self.assertEqual(parsed["intent"], "scan")
        self.assertEqual(parsed["args"]["path"], ".")

    def test_audit_prompt(self):
        self.assertEqual(parse_intent("audit")["intent"], "audit")
        self.assertEqual(parse_intent("run a code audit on this repo")["intent"], "audit")

    def test_update_prompt(self):
        self.assertEqual(parse_intent("update")["intent"], "update")
        self.assertEqual(parse_intent("self-update please")["intent"], "update")

    def test_scan_with_explicit_path(self):
        parsed = parse_intent("scan /var/log/honeycomb")
        self.assertEqual(parsed["intent"], "scan")
        self.assertEqual(parsed["args"]["path"], "/var/log/honeycomb")

    def test_register_and_remove_cell(self):
        parsed = parse_intent("register cell CELL SIGMA")
        self.assertEqual(parsed["intent"], "register_cell")
        self.assertEqual(parsed["args"]["name"], "CELL SIGMA")
        self.assertEqual(parse_intent("remove cell CELL SIGMA")["intent"], "remove_cell")

    def test_memory_intents(self):
        parsed = parse_intent("remember project = honeycomb")
        self.assertEqual(parsed["intent"], "remember")
        self.assertEqual(parsed["args"]["key"], "project")
        self.assertEqual(parsed["args"]["value"], "honeycomb")
        self.assertEqual(parse_intent("recall project")["intent"], "recall")

    def test_geodesic_numbers(self):
        parsed = parse_intent("geodesic 40.7128 -74.0060 51.5074 -0.1278")
        self.assertEqual(parsed["intent"], "geodesic")
        self.assertEqual(parsed["args"]["numbers"],
                         [40.7128, -74.006, 51.5074, -0.1278])

    def test_unsupported_refusal(self):
        parsed = parse_intent("write me a poem about arbitrage")
        self.assertEqual(parsed["intent"], "unsupported")
        self.assertIsNone(parsed["matched"])


class TestDirectoryScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        os.makedirs(os.path.join(root, "alpha", "beta"))
        files = {
            "one.py": "print('one')\n",
            "alpha/two.py": "x = 2\n",
            "alpha/beta/three.txt": "three",
            "alpha/beta/four.json": '{"four": 4}',
        }
        for rel, content in files.items():
            with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
                fh.write(content)
        self.root = root
        self.expected_bytes = sum(len(c.encode()) for c in files.values())

    def test_counts_and_listing(self):
        result = scan_directory(self.root)
        self.assertEqual(result["files"], 4)
        self.assertEqual(result["directories"], 2)
        self.assertEqual(result["bytes"], self.expected_bytes)
        self.assertEqual(sorted(result["file_list"]),
                         sorted(["one.py", "alpha/two.py",
                                 "alpha/beta/three.txt", "alpha/beta/four.json"]))
        self.assertEqual(result["by_extension"].get(".py"), 2)
        self.assertFalse(result["file_list_truncated"])
        self.assertEqual(result["engine"], "python os.scandir (real walk)")

    def test_truncation_is_reported(self):
        result = scan_directory(self.root, max_files=2)
        self.assertEqual(result["files"], 4)
        self.assertEqual(len(result["file_list"]), 2)
        self.assertTrue(result["file_list_truncated"])

    def test_missing_path_raises(self):
        with self.assertRaises(Exception):
            scan_directory(os.path.join(self.root, "nope"))


class TestVault(TempAppMixin, unittest.TestCase):
    def test_store_and_recall(self):
        vault = Vault(os.path.join(tempfile.mkdtemp(), "v.db"))
        self.addCleanup(vault.close)
        self.assertIsNone(vault.recall("absent"))
        vault.remember("project", "honeycomb")
        self.assertEqual(vault.recall("project")["value"], "honeycomb")
        vault.remember("project", "honeycomb-v22")
        self.assertEqual(vault.recall("project")["value"], "honeycomb-v22")
        self.assertIn("project", [m["key"] for m in vault.list_memory()])
        self.assertTrue(vault.forget("project"))
        self.assertIsNone(vault.recall("project"))

    def test_wal_and_timeout(self):
        vault = Vault(os.path.join(tempfile.mkdtemp(), "wal.db"))
        self.addCleanup(vault.close)
        self.assertEqual(vault.journal_mode(), "wal")
        self.assertEqual(vault.integrity_check(), "ok")

    def test_chat_history_and_plan(self):
        vault = Vault(os.path.join(tempfile.mkdtemp(), "chat.db"))
        self.addCleanup(vault.close)
        entry = vault.log_chat("scan my directories", "scan", True, "scanned .")
        self.assertGreater(entry, 0)
        self.assertEqual(vault.chat_count(), 1)
        rows = vault.recent_chat(5)
        self.assertEqual(rows[0]["intent"], "scan")
        plan = vault.save_plan("ship v22", ["a", "b", "c"])
        self.assertEqual(len(plan["steps"]), 3)
        self.assertEqual(vault.latest_plan()["id"], plan["id"])
        self.assertEqual(vault.advance_plan()["current_step"], 1)

    def test_router_persists_execution(self):
        app = self.make_app()
        payload = app.router.route("scan my directories")
        self.assertTrue(payload["ok"])
        self.assertGreater(app.vault.chat_count(), 0)


class TestCellRegistry(TempAppMixin, unittest.TestCase):
    def test_canon_is_seeded_as_rows(self):
        app = self.make_app()
        self.assertEqual(app.cells.count(), 21)
        self.assertEqual(len(CANONICAL_CELLS), 21)
        names = [c["name"] for c in app.cells.list_cells()]
        self.assertIn("CELL OMEGA", names)
        self.assertIn("CELL XIII", names)
        for cell in app.cells.list_cells():
            self.assertTrue(cell["title"])
            self.assertTrue(cell["status"])
            self.assertTrue(cell["notes"])

    def test_add_and_remove(self):
        app = self.make_app()
        added = app.cells.register("CELL SIGMA", title="Test Cell",
                                   status="operational", notes="added by test")
        self.assertEqual(added["action"], "registered")
        self.assertEqual(app.cells.count(), 22)
        self.assertEqual(app.cells.get("CELL SIGMA")["title"], "Test Cell")
        removed = app.cells.remove("CELL SIGMA")
        self.assertTrue(removed["removed"])
        self.assertEqual(app.cells.count(), 21)
        self.assertFalse(app.cells.remove("CELL SIGMA")["removed"])

    def test_hot_swap_bumps_revision(self):
        app = self.make_app()
        before = app.cells.get("CELL ZETA")
        swapped = app.cells.register("CELL ZETA", status="degraded",
                                     notes="hot-swapped in test")
        self.assertEqual(swapped["action"], "hot-swapped")
        after = swapped["cell"]
        self.assertEqual(after["status"], "degraded")
        self.assertEqual(after["revisions"], before["revisions"] + 1)
        self.assertEqual(after["title"], before["title"])  # title preserved
        self.assertEqual(app.cells.count(), 21)


class TestRateLimiter(unittest.TestCase):
    def test_sliding_window_and_retry_after(self):
        now = [1000.0]
        limiter = SlidingWindowLimiter(limit=3, window_seconds=10.0,
                                       clock=lambda: now[0])
        for _ in range(3):
            allowed, remaining, retry = limiter.check("1.2.3.4")
            self.assertTrue(allowed)
            self.assertEqual(retry, 0)
        allowed, remaining, retry = limiter.check("1.2.3.4")
        self.assertFalse(allowed)
        self.assertEqual(remaining, 0)
        self.assertGreaterEqual(retry, 1)
        self.assertLessEqual(retry, 10)
        # independent client is unaffected
        self.assertTrue(limiter.check("5.6.7.8")[0])
        # the window slides: after 10s the first hits expire
        now[0] += 10.1
        self.assertTrue(limiter.check("1.2.3.4")[0])
        self.assertEqual(limiter.stats()["rejected_total"], 1)


class TestPortFailover(unittest.TestCase):
    def test_binds_next_port_when_busy(self):
        port = free_port()
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", port))
        blocker.listen(1)
        self.addCleanup(blocker.close)

        messages = []
        server, bound, failover_from = bind_http_server(
            None, host="127.0.0.1", port=port, log=messages.append)
        self.addCleanup(server.server_close)
        try:
            self.assertEqual(failover_from, port)
            self.assertEqual(bound, port + 1)
            self.assertTrue(any("PORT FAILOVER" in m for m in messages), messages)
        finally:
            server.server_close()


class TestGeodesic(unittest.TestCase):
    def test_wgs84_known_distance(self):
        result = geodesic_calculator("wgs84", lat1=40.7128, lon1=-74.0060,
                                     lat2=51.5074, lon2=-0.1278)
        self.assertTrue(result["converged"])
        # JFK -> LHR is ~5,555 km; allow 1% for the exact coordinates used
        self.assertAlmostEqual(result["distance_km"], 5570.0, delta=60.0)

    def test_haversine_and_compare(self):
        sphere = geodesic_calculator("sphere", lat1=0.0, lon1=0.0,
                                     lat2=0.0, lon2=90.0)
        self.assertAlmostEqual(sphere["distance_km"], 10007.543, delta=2.0)
        both = geodesic_calculator("compare", lat1=0.0, lon1=0.0,
                                   lat2=0.0, lon2=90.0)
        self.assertGreater(both["difference_m"], 0)

    def test_perspective(self):
        result = geodesic_calculator("perspective", size_m=1.8, distance_m=25.0,
                                     image_width_px=1920, horizontal_fov_deg=60.0)
        # frame is 2*25*tan(30°) = 28.868 m wide at 25 m, so 1.8 m occupies
        # 1.8/28.868*1920 = 119.72 px. Locked to the formula, not to a guess.
        self.assertAlmostEqual(result["projection"]["object_width_px"], 119.72, delta=0.2)
        self.assertAlmostEqual(result["apparent"]["angular_size_deg"], 4.1232, delta=0.01)

    def test_bad_latitude(self):
        with self.assertRaises(Exception):
            geodesic_calculator("wgs84", lat1=120.0, lon1=0.0, lat2=0.0, lon2=1.0)


class TestAudit(unittest.TestCase):
    def test_finds_real_issues(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "bad.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(
                "def f(x=[]):\n"
                "    try:\n"
                "        eval(x)\n"
                "    except:\n"
                "        pass\n"
                "    # TODO: fix this\n"
                "    return x\n"
            )
        result = audit_code(tmp.name)
        rules = set(result["findings_by_rule"])
        self.assertIn("bare-except", rules)
        self.assertIn("except-pass", rules)
        self.assertIn("dynamic-exec", rules)
        self.assertIn("mutable-default", rules)
        self.assertIn("todo-marker", rules)
        self.assertEqual(result["files_scanned"], 1)
        self.assertLess(result["risk_score"], 100)


class TestManifest(unittest.TestCase):
    def test_37_servers(self):
        path = os.path.join(REPO_ROOT, "config", "honeycomb_mcp_manifest.json")
        with open(path, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertEqual(len(manifest["mcpServers"]), 37)
        self.assertIn("MANIFEST ONLY", manifest["_README"])


class TestHTTPEndToEnd(unittest.TestCase):
    def setUp(self):
        self.app = HoneycombApp(
            root=REPO_ROOT,
            vault_path=os.path.join(tempfile.mkdtemp(), "e2e.db"),
            host="127.0.0.1", port=free_port(),
            rate_limit=100, rate_window=60.0, log=lambda msg: None,
        )
        self.server, self.port, _ = bind_http_server(
            self.app, host="127.0.0.1", port=self.app.port, log=lambda m: None)
        self.app.port = self.port
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self._wait_ready()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.app.close()

    def _wait_ready(self):
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:{}/health".format(self.port), timeout=1) as res:
                    if res.status == 200:
                        return
            except OSError:
                time.sleep(0.05)
        self.fail("server did not become ready")

    def post(self, path, payload):
        body = json.dumps(payload).encode()
        request = urllib.request.Request(
            "http://127.0.0.1:{}{}".format(self.port, path), data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=30) as res:
                return res.status, dict(res.headers), json.loads(res.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode())

    def test_health_and_ui(self):
        with urllib.request.urlopen("http://127.0.0.1:{}/health".format(self.port)) as res:
            health = json.loads(res.read().decode())
            self.assertEqual(res.status, 200)
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["cells"], 21)
        with urllib.request.urlopen("http://127.0.0.1:{}/ui".format(self.port)) as res:
            html = res.read().decode()
            self.assertEqual(res.status, 200)
            self.assertIn("vinny@gcloud-sovereign", html)
            self.assertIn("[pickle-rick-c137]", html)

    def test_chat_scan_is_real(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("a.py", "b.py", "c.txt"):
            with open(os.path.join(tmp.name, name), "w") as fh:
                fh.write("x")
        # R-SEC-1: scans are confined to the app's scan root.
        self.app.scan_root = os.path.realpath(tmp.name)
        status, headers, payload = self.post("/chat", {"prompt": "scan " + tmp.name})
        self.assertEqual(status, 200)
        # R-SEC-1: no CORS wildcard; an unlisted (here: absent) origin gets none.
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(payload["intent"], "scan")
        self.assertEqual(payload["result"]["files"], 3)
        self.assertEqual(payload["telemetry"]["execution"], "real")

    def test_chat_refuses_unimplemented(self):
        status, _, payload = self.post("/chat", {"prompt": "deploy to kubernetes now"})
        self.assertEqual(status, 422)
        self.assertFalse(payload["ok"])
        self.assertIn("NOT IMPLEMENTED", payload["summary"])

    def test_mcp_initialize_and_tools(self):
        status, headers, payload = self.post("/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "1"}}})
        self.assertEqual(status, 200)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(payload["result"]["serverInfo"]["name"], "honeycomb-cloud-mcp")

        status, _, payload = self.post("/mcp", {
            "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = [t["name"] for t in payload["result"]["tools"]]
        self.assertIn("scan_directory", names)
        self.assertIn("register_honeycomb_cell", names)
        self.assertIn("geodesic_calculator", names)

        status, _, payload = self.post("/mcp", {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "honeycomb_status", "arguments": {}}})
        self.assertFalse(payload["result"]["isError"])
        text = payload["result"]["content"][0]["text"]
        self.assertIn("honeycomb-cloud-mcp", text)

    def test_chat_rate_limit_returns_retry_after(self):
        self.app.limiter.reset()
        self.app.limiter.limit = 2
        self.post("/chat", {"prompt": "status"})
        self.post("/chat", {"prompt": "status"})
        status, headers, payload = self.post("/chat", {"prompt": "status"})
        self.assertEqual(status, 429)
        self.assertIn("Retry-After", headers)
        self.assertGreaterEqual(int(headers["Retry-After"]), 1)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
