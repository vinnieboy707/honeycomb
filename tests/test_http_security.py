"""R-SEC-1: the HTTP/MCP surface is safe by default.

Real server, real sockets on 127.0.0.1, real urllib requests. No stand-ins:
the server under test is the same `bind_http_server` + `HoneycombHandler` the
entry point runs.

Settings exercised (the names Chenzo sets to expose the server again):
    HONEYCOMB_HTTP_TOKEN     bearer token; required on every route but /health
    HONEYCOMB_CORS_ORIGINS   comma list of browser origins allowed to call
    HONEYCOMB_SCAN_ROOT      the only tree scan_directory and audit_code may read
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

from honeycomb import httpd                                 # noqa: E402
from honeycomb.app import HoneycombApp                      # noqa: E402
from honeycomb.httpd import bind_http_server               # noqa: E402

TOKEN = "t-" + "x" * 40


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestSafeDefaults(unittest.TestCase):
    def test_default_hosts_are_loopback(self):
        import inspect
        self.assertEqual(inspect.signature(bind_http_server).parameters["host"].default,
                         "127.0.0.1")
        self.assertEqual(inspect.signature(HoneycombApp.__init__).parameters["host"].default,
                         "127.0.0.1")

    def test_no_wildcard_bind_left_in_source(self):
        for name in ("app.py", "httpd.py"):
            with open(os.path.join(REPO_ROOT, "honeycomb", name), encoding="utf-8") as fh:
                self.assertFalse('"0.0.0.0"' in fh.read(), name)

    def test_non_loopback_bind_without_token_is_refused(self):
        with self.assertRaises(httpd.InsecureBindError) as ctx:
            bind_http_server(None, host="0.0.0.0", port=free_port(),
                             log=lambda m: None, token="")
        self.assertIn("HONEYCOMB_HTTP_TOKEN", str(ctx.exception))

    def test_non_loopback_bind_reads_token_from_env(self):
        # The env name alone satisfies the rule; the value is never logged.
        old = os.environ.get("HONEYCOMB_HTTP_TOKEN")
        os.environ["HONEYCOMB_HTTP_TOKEN"] = TOKEN
        messages = []
        try:
            server, _, _ = bind_http_server(None, host="0.0.0.0", port=free_port(),
                                            log=messages.append)
            server.server_close()
        finally:
            if old is None:
                os.environ.pop("HONEYCOMB_HTTP_TOKEN", None)
            else:
                os.environ["HONEYCOMB_HTTP_TOKEN"] = old
        self.assertFalse(any(TOKEN in m for m in messages), messages)

    def test_loopback_names(self):
        for host in ("127.0.0.1", "localhost", "::1", "127.5.6.7"):
            self.assertTrue(httpd.is_loopback(host), host)
        for host in ("0.0.0.0", "", "::", "192.168.1.5", "10.0.0.1", "example.com"):
            self.assertFalse(httpd.is_loopback(host), host)

    def test_token_compare(self):
        self.assertTrue(httpd.token_matches("Bearer " + TOKEN, TOKEN))
        self.assertFalse(httpd.token_matches("Bearer " + TOKEN + "y", TOKEN))
        self.assertFalse(httpd.token_matches("Bearer ", TOKEN))
        self.assertFalse(httpd.token_matches(None, TOKEN))
        self.assertFalse(httpd.token_matches("Basic " + TOKEN, TOKEN))
        self.assertFalse(httpd.token_matches("Bearer anything", ""))


class TestConfinePath(unittest.TestCase):
    def test_inside_relative_and_absolute(self):
        from honeycomb.scanner import ScanError, confine_path
        root = os.path.realpath(tempfile.mkdtemp())
        os.mkdir(os.path.join(root, "sub"))
        self.assertEqual(confine_path(root, "."), root)
        self.assertEqual(confine_path(root, "sub"), os.path.join(root, "sub"))
        self.assertEqual(confine_path(root, os.path.join(root, "sub")), os.path.join(root, "sub"))
        for bad in ("/", "..", "sub/../..", root + "-sibling"):
            with self.assertRaises(ScanError) as ctx:
                confine_path(root, bad)
            self.assertIn("path_outside_root", str(ctx.exception))
        with self.assertRaises(ScanError):
            confine_path("", ".")


class _Live(unittest.TestCase):
    token = ""
    origins = ""

    def setUp(self):
        self.scan_root = tempfile.mkdtemp()
        with open(os.path.join(self.scan_root, "a.py"), "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
        self.app = HoneycombApp(
            root=REPO_ROOT, scan_root=self.scan_root,
            vault_path=os.path.join(tempfile.mkdtemp(), "sec.db"),
            port=free_port(), log=lambda m: None)
        self.server, self.port, _ = bind_http_server(
            self.app, port=self.app.port, log=lambda m: None,
            token=self.token, cors_origins=self.origins)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    break
            except OSError:
                time.sleep(0.05)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.app.close()

    def call(self, method, path, payload=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(headers or {})
        request = urllib.request.Request("http://127.0.0.1:{}{}".format(self.port, path),
                                         data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as res:
                body = res.read().decode()
                return res.status, dict(res.headers), (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()
            return exc.code, dict(exc.headers), (json.loads(body) if body else None)

    def tool(self, name, arguments, headers=None):
        return self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                          "params": {"name": name, "arguments": arguments}},
                         headers)


class TestTokenRequired(_Live):
    token = TOKEN

    def test_mcp_without_token_is_401(self):
        status, headers, body = self.call("POST", "/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "unauthorized")
        self.assertIn("Bearer", headers.get("WWW-Authenticate", ""))

    def test_mcp_with_wrong_token_is_401(self):
        status, _, _ = self.call("POST", "/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            {"Authorization": "Bearer wrong"})
        self.assertEqual(status, 401)

    def test_mcp_with_token_works(self):
        status, _, body = self.call("POST", "/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            {"Authorization": "Bearer " + TOKEN})
        self.assertEqual(status, 200)
        self.assertIn("scan_directory", [t["name"] for t in body["result"]["tools"]])

    def test_every_other_route_needs_the_token(self):
        for method, path, payload in (("POST", "/chat", {"prompt": "status"}),
                                      ("GET", "/manifest", None),
                                      ("GET", "/ui", None),
                                      ("DELETE", "/mcp", None),
                                      ("POST", "/messages?sessionId=x", {})):
            status, _, _ = self.call(method, path, payload)
            self.assertEqual(status, 401, (method, path))

    def test_health_without_token_says_only_ok(self):
        status, _, body = self.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok"})
        status, _, body = self.call("GET", "/health", headers={"Authorization": "Bearer " + TOKEN})
        self.assertEqual(status, 200)
        self.assertIn("vault", body)


class TestCors(_Live):
    origins = "https://cockpit.example"

    def test_unlisted_origin_gets_no_allow_header(self):
        status, headers, _ = self.call("OPTIONS", "/mcp",
                                       headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 204)
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_listed_origin_is_echoed_never_star(self):
        status, headers, _ = self.call("POST", "/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}},
            {"Origin": "https://cockpit.example"})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "https://cockpit.example")
        self.assertIn("Origin", headers.get("Vary", ""))

    def test_star_in_setting_is_not_honoured(self):
        self.server.cors_origins = httpd.parse_origins("*")
        _, headers, _ = self.call("OPTIONS", "/mcp", headers={"Origin": "https://evil.example"})
        self.assertNotIn("Access-Control-Allow-Origin", headers)


class TestScanConfined(_Live):
    def test_scan_outside_root_is_refused(self):
        _, _, body = self.tool("scan_directory", {"path": "/etc"})
        result = body["result"]
        self.assertTrue(result["isError"])
        self.assertIn("path_outside_root", result["content"][0]["text"])

    def test_dotdot_escape_is_refused(self):
        _, _, body = self.tool("scan_directory", {"path": "../../.."})
        self.assertTrue(body["result"]["isError"])
        self.assertIn("path_outside_root", body["result"]["content"][0]["text"])

    def test_audit_outside_root_is_refused(self):
        _, _, body = self.tool("audit_code", {"path": "/etc"})
        self.assertTrue(body["result"]["isError"])
        self.assertIn("path_outside_root", body["result"]["content"][0]["text"])

    def test_chat_scan_outside_root_is_refused(self):
        status, _, body = self.call("POST", "/chat", {"prompt": "scan /etc"})
        self.assertEqual(status, 422)
        self.assertIn("path_outside_root", json.dumps(body))

    def test_scan_inside_root_works_relative_to_root(self):
        _, _, body = self.tool("scan_directory", {"path": "."})
        result = body["result"]
        self.assertFalse(result["isError"], result)
        payload = json.loads(result["content"][0]["text"])
        self.assertEqual(payload["root"], os.path.realpath(self.scan_root))
        self.assertEqual(payload["files"], 1)

    def test_build_plan_scans_the_scan_root(self):
        from honeycomb.router import build_plan
        steps = build_plan(self.app, "next")
        self.assertIn(os.path.realpath(self.scan_root), steps[1])

    def test_symlink_out_of_root_is_refused(self):
        os.symlink("/etc", os.path.join(self.scan_root, "out"))
        _, _, body = self.tool("scan_directory", {"path": "out"})
        self.assertTrue(body["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
