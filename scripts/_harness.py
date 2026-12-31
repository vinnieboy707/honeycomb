# PURPOSE: Operator script that runs harness for honeycomb.
"""Shared helpers for the chaos scripts: free ports, spawn, wait, stop."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "honeycomb_mcp_server.py")


def free_port(start: int = 0) -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", start))
    port = sock.getsockname()[1]
    sock.close()
    return port


def free_port_pair() -> int:
    """A port P and P+1 that are both free right now."""
    for _ in range(50):
        base = free_port(0)
        if base >= 65000:
            continue
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", base + 1))
            return base
        except OSError:
            continue
        finally:
            sock.close()
    raise RuntimeError("could not find two adjacent free ports")


class Server:
    def __init__(self, port: int, extra_args=(), host: str = "127.0.0.1"):
        self.port = port
        self.host = host
        self._log = tempfile.NamedTemporaryFile(
            prefix="honeycomb-chaos-", suffix=".log", delete=False, mode="w+")
        cmd = [sys.executable, SERVER, "--hybrid", str(port), "--host", host,
               "--vault", os.path.join(tempfile.mkdtemp(), "chaos.db")]
        cmd.extend(extra_args)
        self.cmd = cmd
        self.proc = subprocess.Popen(
            cmd, cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=self._log, stderr=subprocess.STDOUT, text=True,
        )

    def wait_ready(self, timeout: float = 25.0, port: int = None) -> bool:
        target = port or self.port
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(
                        "http://{}:{}/health".format(self.host, target), timeout=1) as res:
                    if res.status == 200:
                        return True
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        return False

    def log_text(self) -> str:
        self._log.flush()
        try:
            with open(self._log.name, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        try:
            self._log.close()
        # The process is already dead and the log is only a copy of its output.
        # A close that fails costs no evidence, and stop() must not raise from a
        # cleanup path a test calls in tearDown.
        except Exception:
            pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)


def post_json(url: str, payload: dict, timeout: float = 30.0):
    import json
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as res:
            return res.status, dict(res.headers), json.loads(res.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            return exc.code, dict(exc.headers), json.loads(raw or "{}")
        except ValueError:
            return exc.code, dict(exc.headers), {"raw": raw}
