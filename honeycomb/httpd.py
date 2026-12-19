"""HTTP layer: POST /chat, POST /mcp, GET /sse, GET /ui, port failover.

Runbook §3: "Port 8080 in use -> fail over to 8081 automatically, log the
switch." `bind_http_server` does exactly that and returns which port it landed on
plus the port it wanted, so the caller can log the switch.

Safe by default (R-SEC-1, 2026-12-19):
  * binds 127.0.0.1 unless the caller names another host;
  * refuses to bind a non-loopback host unless a bearer token is set
    (argument `token`, else env HONEYCOMB_HTTP_TOKEN; the value is never logged);
  * when a token is set, every route but GET /health and the CORS preflight
    answers 401 without `Authorization: Bearer <token>` (constant-time compare),
    and /health without the token says only {"status": "ok"};
  * no `Access-Control-Allow-Origin: *`: a browser origin is echoed back only
    when it is listed in `cors_origins`, else env HONEYCOMB_CORS_ORIGINS
    (comma list; a `*` entry is ignored).
"""

from __future__ import annotations

import errno
import hmac
import ipaddress
import json
import os
import queue
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, FrozenSet, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import AGENT_SIGIL, SERVER_NAME, VERSION
from .ui import render_ui

MAX_BODY_BYTES = 2 * 1024 * 1024
SSE_HEARTBEAT_SECONDS = 15
TOKEN_ENV = "HONEYCOMB_HTTP_TOKEN"
CORS_ENV = "HONEYCOMB_CORS_ORIGINS"


class InsecureBindError(ValueError):
    """Raised when asked to listen beyond loopback with no bearer token set."""


def is_loopback(host: str) -> bool:
    """True only for `localhost` and addresses in 127.0.0.0/8 or ::1.

    The empty string, 0.0.0.0 and :: mean "every address" and are not loopback.
    """
    name = str(host or "").strip().strip("[]")
    if name.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def token_matches(header: Optional[str], token: str) -> bool:
    """True when `header` is exactly `Bearer <token>` and a token is set.

    The compare is constant-time (hmac.compare_digest) so the answer time does
    not leak how much of the token was right. An empty token never matches.
    """
    if not token or not header:
        return False
    scheme, _, given = str(header).partition(" ")
    if scheme.lower() != "bearer" or not given.strip():
        return False
    return hmac.compare_digest(given.strip().encode("utf-8"), str(token).encode("utf-8"))


def parse_origins(raw: Optional[str]) -> FrozenSet[str]:
    """Parse a comma list of browser origins; drops blanks and any `*`."""
    return frozenset(
        part.strip().rstrip("/") for part in str(raw or "").split(",")
        if part.strip() and part.strip() != "*"
    )


class HoneycombHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        handler: type,
        app: Any = None,
        log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.app = app
        self.log = log or (lambda msg: sys.stderr.write(msg + "\n"))
        self.stop_event = threading.Event()
        self.sse_sessions: Dict[str, "queue.Queue[Any]"] = {}
        self.auth_token = ""
        self.cors_origins: FrozenSet[str] = frozenset()
        super().__init__(server_address, handler)


class HoneycombHandler(BaseHTTPRequestHandler):
    server_version = "HoneycombMCP/" + VERSION
    protocol_version = "HTTP/1.1"

    # -- helpers -------------------------------------------------------------
    def _cors(self) -> None:
        """Send CORS headers only for a listed origin (R-SEC-1).

        The request's Origin is echoed back when it is in the server's
        `cors_origins`; any other origin, or none, gets no Allow-Origin header,
        so a web page on another site cannot drive /mcp or /chat from a browser.
        """
        self.send_header("Vary", "Origin")
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        allowed = getattr(self.server, "cors_origins", frozenset())
        if not origin or origin not in allowed:
            return
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, DELETE")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, Accept, Authorization, Mcp-Session-Id, Last-Event-ID",
        )
        self.send_header("Access-Control-Max-Age", "86400")

    def _send_json(self, status: int, payload: Any, extra: Optional[Dict[str, str]] = None) -> None:
        body = json.dumps(payload, default=str, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_text(self, status: int, text: str, content_type: str,
                   extra: Optional[Dict[str, str]] = None) -> None:
        body = text.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _read_json(self) -> Tuple[Optional[Any], Optional[str]]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None, "invalid Content-Length"
        if length <= 0:
            return None, "empty request body"
        if length > MAX_BODY_BYTES:
            return None, "request body larger than {} bytes".format(MAX_BODY_BYTES)
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8", errors="replace")), None
        except json.JSONDecodeError as exc:
            return None, "invalid JSON: {}".format(exc)

    def _client_key(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def _authorized(self) -> bool:
        """True when no token is set (loopback only) or the bearer token matches."""
        token = getattr(self.server, "auth_token", "")
        if not token:
            return True
        return token_matches(self.headers.get("Authorization"), token)

    def _deny(self) -> None:
        """Answer 401 with a Bearer challenge; names the setting, never its value."""
        self._send_json(401, {"error": "unauthorized",
                              "hint": "send Authorization: Bearer <the {} value>".format(TOKEN_ENV)},
                        {"WWW-Authenticate": 'Bearer realm="honeycomb"'})

    def _app(self) -> Any:
        return getattr(self.server, "app", None)

    def log_message(self, fmt: str, *args: Any) -> None:
        message = "%s %s" % (self.address_string(), fmt % args)
        app = self._app()
        if app is not None and hasattr(app, "log"):
            app.log(message)
        else:
            sys.stderr.write(message + "\n")

    # -- verbs ---------------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802 (http.server API)
        try:
            self.send_response(204)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        app = self._app()
        authorized = self._authorized()
        if path == "/health" and not authorized:
            self._send_json(200 if app is not None else 503,
                            {"status": "ok" if app is not None else "no-app"})
            return
        if not authorized:
            self._deny()
            return

        if path == "/":
            self._send_text(302, "", "text/plain; charset=utf-8",
                            {"Location": "/ui"})
            return
        if path in ("/ui", "/index.html"):
            self._send_text(
                200,
                render_ui(version=VERSION, server=SERVER_NAME,
                          sigil=AGENT_SIGIL, port=getattr(app, "port", 0)),
                "text/html; charset=utf-8",
            )
            return
        if path == "/health":
            if app is None:
                self._send_json(503, {"status": "no-app"})
                return
            try:
                cells = app.cells.count()
                vault = app.vault.stats()
            except Exception as exc:
                self._send_json(500, {"status": "degraded", "error": str(exc)})
                return
            self._send_json(200, {
                "status": "ok",
                "server": {"name": SERVER_NAME, "version": VERSION},
                "port": getattr(app, "port", None),
                "host": getattr(app, "host", None),
                "pid": os.getpid(),
                "uptime_seconds": round(time.time() - app.started_at, 3),
                "cells": cells,
                "vault": {"path": vault["path"], "journal_mode": vault["journal_mode"],
                          "chat_rows": vault["chat_rows"]},
                "rate_limiter": app.limiter.stats(),
                "transports": ["stdio", "POST /mcp", "GET /sse", "POST /chat", "GET /ui"],
            })
            return
        if path == "/manifest":
            if app is None:
                self._send_json(503, {"status": "no-app"})
                return
            manifest = app.load_manifest()
            if not manifest:
                self._send_json(404, {"error": "manifest not found",
                                      "expected": app.manifest_path})
                return
            self._send_json(200, manifest)
            return
        if path == "/sse":
            self._handle_sse()
            return
        if path == "/mcp":
            self._send_json(405, {
                "error": "use POST /mcp for JSON-RPC, or GET /sse for the SSE transport",
                "allow": "POST, DELETE, OPTIONS",
            }, {"Allow": "POST, DELETE, OPTIONS"})
            return
        self._send_json(404, {"error": "not found", "path": parsed.path,
                              "routes": ["/ui", "/health", "/chat", "/mcp", "/sse",
                                         "/messages", "/manifest"]})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        app = self._app()
        if not self._authorized():
            self._deny()
            return
        if app is None:
            self._send_json(503, {"error": "server has no application bound"})
            return

        if path == "/chat":
            self._handle_chat()
            return
        if path == "/mcp":
            self._handle_mcp_post()
            return
        if path == "/messages":
            self._handle_sse_message(parse_qs(parsed.query))
            return
        self._send_json(404, {"error": "not found", "path": parsed.path})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if not self._authorized():
            self._deny()
            return
        if parsed.path.rstrip("/") == "/mcp":
            session_id = self.headers.get("Mcp-Session-Id")
            if session_id:
                self.server.sse_sessions.pop(session_id, None)
            self.send_response(204)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(404, {"error": "not found", "path": parsed.path})

    # -- /chat ---------------------------------------------------------------
    def _handle_chat(self) -> None:
        app = self._app()
        allowed, remaining, retry_after = app.limiter.check(self._client_key())
        if not allowed:
            self._send_json(429, {
                "ok": False,
                "error": "rate limit exceeded: {}/{}s".format(
                    app.limiter.limit, app.limiter.window),
                "retry_after_seconds": retry_after,
                "sigil": AGENT_SIGIL,
            }, {"Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(app.limiter.limit),
                "X-RateLimit-Remaining": "0"})
            return

        payload, error = self._read_json()
        if error:
            self._send_json(400, {"ok": False, "error": error, "sigil": AGENT_SIGIL})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"ok": False, "error": "body must be a JSON object",
                                  "expected": {"prompt": "scan my directories"}})
            return

        prompt = ""
        for key in ("prompt", "message", "command", "input", "q"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                prompt = value.strip()
                break
        if not prompt:
            self._send_json(400, {
                "ok": False,
                "error": "no prompt in body; send {\"prompt\": \"scan my directories\"}",
                "sigil": AGENT_SIGIL,
            })
            return

        result = app.router.route(prompt)
        status = 200 if result.get("ok") else 422
        extra = {
            "X-RateLimit-Limit": str(app.limiter.limit),
            "X-RateLimit-Remaining": str(remaining),
        }
        self._send_json(status, result, extra)

    # -- /mcp ----------------------------------------------------------------
    def _handle_mcp_post(self) -> None:
        app = self._app()
        allowed, remaining, retry_after = app.limiter.check(self._client_key())
        if not allowed:
            self._send_json(429, {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32000,
                          "message": "rate limited: retry in {}s".format(retry_after)},
            }, {"Retry-After": str(retry_after)})
            return

        payload, error = self._read_json()
        if error:
            self._send_json(400, {"jsonrpc": "2.0", "id": None,
                                  "error": {"code": -32700, "message": error}})
            return

        response = app.mcp.handle(payload)
        if response is None:
            try:
                self.send_response(202)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            return
        self._send_json(200, response,
                        {"X-RateLimit-Remaining": str(remaining),
                         "Mcp-Session-Id": uuid.uuid4().hex})

    # -- /sse ----------------------------------------------------------------
    def _handle_sse(self) -> None:
        session_id = uuid.uuid4().hex
        channel: "queue.Queue[Any]" = queue.Queue()
        self.server.sse_sessions[session_id] = channel
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self._cors()
            self.end_headers()
            self.close_connection = True
            self._sse_write("event: endpoint\ndata: /messages?sessionId={}\n\n".format(session_id))
            while not self.server.stop_event.is_set():
                try:
                    item = channel.get(timeout=SSE_HEARTBEAT_SECONDS)
                except queue.Empty:
                    self._sse_write(": keepalive\n\n")
                    continue
                if item is None:
                    break
                self._sse_write("event: message\ndata: {}\n\n".format(
                    json.dumps(item, default=str)))
        # The client hung up. There is no one left to send an event to, the
        # session is removed in `finally`, and nothing is lost: SSE carries no
        # state this server must keep.
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # client hung up: nobody to tell; the session is dropped in finally
        finally:
            self.server.sse_sessions.pop(session_id, None)
            try:
                self.wfile.flush()
            # The same closed socket, on the last write. The handler is done
            # with it either way, so a failed flush has nothing to report to.
            except Exception:
                pass  # same closed socket on the last write; nothing to report to

    def _sse_write(self, chunk: str) -> None:
        self.wfile.write(chunk.encode("utf-8"))
        self.wfile.flush()

    def _handle_sse_message(self, query: Dict[str, list]) -> None:
        app = self._app()
        session_id = (query.get("sessionId") or [None])[0]
        channel = self.server.sse_sessions.get(session_id or "")
        if channel is None:
            self._send_json(404, {"error": "unknown SSE session",
                                  "sessionId": session_id})
            return
        payload, error = self._read_json()
        if error:
            self._send_json(400, {"error": error})
            return
        response = app.mcp.handle(payload)
        if response is not None:
            channel.put(response)
        self._send_json(202, {"accepted": True, "sessionId": session_id})


def bind_http_server(
    app: Any,
    host: str = "127.0.0.1",
    port: int = 8080,
    max_attempts: int = 20,
    log: Optional[Callable[[str], None]] = None,
    token: Optional[str] = None,
    cors_origins: Optional[str] = None,
) -> Tuple[HoneycombHTTPServer, int, Optional[int]]:
    """Bind `port`, stepping to port+1, port+2... when it is taken.

    `host` defaults to 127.0.0.1. `token` (None reads env HONEYCOMB_HTTP_TOKEN)
    is the bearer token every route but /health must carry; a non-loopback
    `host` with no token raises InsecureBindError before any socket is opened.
    `cors_origins` (None reads env HONEYCOMB_CORS_ORIGINS) is the comma list of
    browser origins that get CORS headers. The token value is never logged.

    Returns (server, bound_port, requested_port_when_failover_happened).
    """
    logger = log or (lambda msg: sys.stderr.write(msg + "\n"))
    secret = (os.environ.get(TOKEN_ENV, "") if token is None else str(token)).strip()
    origins = parse_origins(os.environ.get(CORS_ENV, "") if cors_origins is None else cors_origins)
    if not is_loopback(host) and not secret:
        raise InsecureBindError(
            "refusing to listen on {!r} without a bearer token: set {} (or bind 127.0.0.1)".format(
                host, TOKEN_ENV))
    requested = int(port)
    candidate = requested
    last_error: Optional[BaseException] = None
    for _ in range(max(1, max_attempts)):
        try:
            server = HoneycombHTTPServer((host, candidate), HoneycombHandler, app=app, log=logger)
            server.auth_token = secret
            server.cors_origins = origins
            logger("http on {}:{}: bearer token {}; CORS origins {}".format(
                host, candidate, "required" if secret else "off (loopback only)",
                ", ".join(sorted(origins)) or "none"))
            failover_from = requested if candidate != requested else None
            if failover_from is not None:
                logger("PORT FAILOVER: {} in use -> bound {}".format(requested, candidate))
            return server, candidate, failover_from
        except OSError as exc:
            last_error = exc
            if exc.errno in (errno.EADDRINUSE, errno.EACCES, errno.EADDRNOTAVAIL):
                logger("port {} unavailable ({}), trying {}".format(
                    candidate, exc.strerror or exc, candidate + 1))
                candidate += 1
                continue
            raise
    raise OSError(
        "no free port in range {}-{}: {}".format(
            requested, requested + max_attempts - 1, last_error))
