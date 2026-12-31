# PURPOSE: Test file that checks test hub http for honeycomb.
"""The real hub client, over real HTTP, against a local fake PostgREST.

`FakePostgrest` is a tiny `http.server` on 127.0.0.1 that answers the routes
the hub's REST API answers: `GET /rest/v1/<relation>` and
`POST /rest/v1/rpc/<door>`. It stands in for the Chronos Supabase project
(the hub), so every byte the client puts on the wire is checked here: the
path, the `apikey` header, `Authorization: Bearer` for a legacy JWT key (and
not for an `sb_secret_` key), and the JSON body each door receives.

What it does not prove: that the live hub accepts the key, has the doors and
grants them to `service_role`. The owner proves that with one command from his
own shell, written in the pull request.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from honeycomb import hub_loop
from honeycomb.hub import HubClient, HubUnavailable, from_env

JWT_KEY = "eyJ" + "a" * 30           # shaped like a legacy JWT, not a real one
NEW_KEY = "sb_secret_" + "0" * 30    # shaped like a new secret key, not a real one
NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


class FakePostgrest:
    def __init__(self, routes):
        self.routes = routes
        self.requests = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length) if length else b""
                parsed = urllib.parse.urlsplit(self.path)
                owner.requests.append({
                    "method": self.command,
                    "path": parsed.path,
                    "query": dict(urllib.parse.parse_qsl(parsed.query)),
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(raw.decode("utf-8")) if raw else None,
                })
                status, body = owner.routes.get((self.command, parsed.path), (404, {"message": "no route"}))
                data = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = _answer
            do_POST = _answer

            def log_message(self, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return "http://127.0.0.1:{}".format(self.server.server_address[1])

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        return False


class TestTheWire(unittest.TestCase):
    def test_an_event_goes_to_the_door_with_both_headers_and_the_exact_body(self):
        routes = {("POST", "/rest/v1/rpc/loop_event_write"): (200, {"ok": True, "id": 41, "duplicate": False})}
        with FakePostgrest(routes) as fake:
            client = from_env({"HUB_SUPABASE_URL": fake.url + "/", "HUB_SUPABASE_KEY": JWT_KEY})
            answer = client.event("honeycomb", "heartbeat", "info", "live", "beat",
                                  {"n": 1}, "heartbeat:20261215T1200")
        self.assertEqual(answer, {"ok": True, "id": 41, "duplicate": False})
        self.assertEqual(len(fake.requests), 1)
        sent = fake.requests[0]
        self.assertEqual(sent["method"], "POST")
        self.assertEqual(sent["path"], "/rest/v1/rpc/loop_event_write")
        self.assertEqual(sent["headers"]["apikey"], JWT_KEY)
        self.assertEqual(sent["headers"]["authorization"], "Bearer " + JWT_KEY)
        self.assertEqual(sent["headers"]["content-type"], "application/json")
        self.assertEqual(sent["body"], {
            "p_project": "honeycomb", "p_kind": "heartbeat", "p_severity": "info",
            "p_mode": "live", "p_subject": "beat", "p_payload": {"n": 1},
            "p_correlation_id": None, "p_idempotency_key": "heartbeat:20261215T1200"})

    def test_a_new_secret_key_goes_on_apikey_only(self):
        routes = {("POST", "/rest/v1/rpc/loop_instruction_close"): (200, [{"ok": True, "id": 3, "status": "done"}])}
        with FakePostgrest(routes) as fake:
            answer = HubClient(fake.url, NEW_KEY).close(3, "honeycomb", "done", {"by": "CELL VP"})
        self.assertEqual(answer["status"], "done", "a list-wrapped answer is unwrapped")
        sent = fake.requests[0]
        self.assertEqual(sent["path"], "/rest/v1/rpc/loop_instruction_close")
        self.assertEqual(sent["headers"]["apikey"], NEW_KEY)
        self.assertNotIn("authorization", sent["headers"])
        self.assertEqual(sent["body"], {"p_id": 3, "p_project": "honeycomb", "p_status": "done",
                                        "p_result": {"by": "CELL VP"}})

    def test_an_instruction_body_matches_the_door_signature(self):
        routes = {("POST", "/rest/v1/rpc/loop_instruction_write"): (200, {"ok": True, "id": 8})}
        with FakePostgrest(routes) as fake:
            HubClient(fake.url, JWT_KEY).instruct("keeper", "honeycomb_vp", "heartbeat_missing",
                                                  "quiet", {"state": "quiet"}, "c0ffee00-0000-4000-8000-000000000000")
        self.assertEqual(fake.requests[0]["body"], {
            "p_to_project": "keeper", "p_from": "honeycomb_vp", "p_action": "heartbeat_missing",
            "p_reason": "quiet", "p_payload": {"state": "quiet"},
            "p_correlation_id": "c0ffee00-0000-4000-8000-000000000000"})

    def test_a_refusal_keeps_its_status_and_never_holds_the_key(self):
        routes = {("POST", "/rest/v1/rpc/loop_event_write"): (401, {"message": "Invalid API key"})}
        with FakePostgrest(routes) as fake:
            with self.assertRaises(HubUnavailable) as caught:
                HubClient(fake.url, JWT_KEY).event("honeycomb", "heartbeat", "info", "live", "", {}, "k")
        self.assertEqual(caught.exception.code, "http_401")
        self.assertNotIn(JWT_KEY, str(caught.exception))
        self.assertNotIn(JWT_KEY, repr(HubClient("https://x", JWT_KEY)))

    def test_one_whole_pass_over_http(self):
        routes = {
            ("GET", "/rest/v1/loop_health"): (200, [
                {"project": "keeper", "state": "quiet", "quiet_seconds": 900, "expected_seconds": 300},
                {"project": "honeycomb", "state": "ok"}]),
            ("GET", "/rest/v1/project_instructions"): (200, [
                {"id": 31, "to_project": "honeycomb", "from_actor": "loop_feedback", "action": "escalate",
                 "reason": "keeper quiet", "payload": {"project": "keeper"}, "status": "open",
                 "created_at": "2026-12-15T11:59:00+00:00"}]),
            ("GET", "/rest/v1/project_events"): (200, []),
            ("POST", "/rest/v1/rpc/loop_instruction_write"): (200, {"ok": True, "id": 32}),
            ("POST", "/rest/v1/rpc/loop_event_write"): (200, {"ok": True, "id": 50, "duplicate": False}),
            ("POST", "/rest/v1/rpc/loop_instruction_close"): (200, {"ok": True, "id": 31, "status": "done"}),
        }
        with FakePostgrest(routes) as fake:
            result = hub_loop.run(HubClient(fake.url, JWT_KEY), now=NOW)
        self.assertTrue(result["ok"], result["failures"])
        paths = [(r["method"], r["path"]) for r in fake.requests]
        self.assertEqual(paths, [
            ("GET", "/rest/v1/loop_health"),
            ("GET", "/rest/v1/project_instructions"),
            ("GET", "/rest/v1/project_events"),
            ("POST", "/rest/v1/rpc/loop_instruction_write"),
            ("POST", "/rest/v1/rpc/loop_event_write"),
            ("POST", "/rest/v1/rpc/loop_instruction_close"),
            ("POST", "/rest/v1/rpc/loop_event_write"),
        ])
        self.assertEqual(fake.requests[1]["query"]["status"], "eq.open")
        self.assertEqual(fake.requests[2]["query"]["ts"], "gte.2026-12-15T11:00:00Z")
        for request in fake.requests:
            self.assertEqual(request["headers"]["apikey"], JWT_KEY)
            self.assertEqual(request["headers"]["authorization"], "Bearer " + JWT_KEY)
        keys = [r["body"]["p_idempotency_key"] for r in fake.requests
                if r["path"] == "/rest/v1/rpc/loop_event_write"]
        self.assertEqual(keys, ["escalate:31:finding", "heartbeat:20261215T1200"])


if __name__ == "__main__":
    unittest.main()
