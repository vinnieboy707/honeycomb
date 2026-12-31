#!/usr/bin/env python3
# PURPOSE: CELL XI — Pickle Rick Agentic Terminal & VIP CLI Combine Wormhole.
"""CELL XI — Pickle Rick Agentic Terminal & VIP CLI Combine Wormhole.

Runbook §2A: `python3 pickle_rick_terminal.py`

Every line you type is sent to the running server's POST /chat, so the output is
the same real execution result the web UI shows, printed under [pickle-rick-c137].
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

PROMPT = "vinny@gcloud-sovereign"
SIGIL = "[pickle-rick-c137]"


def harden_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError, OSError):
            pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def send(url: str, prompt: str, timeout: float = 180.0) -> dict:
    body = json.dumps({"prompt": prompt}).encode("utf-8")
    request = urllib.request.Request(
        url.rstrip("/") + "/chat", data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"ok": False, "intent": "http-{}".format(exc.code),
                    "summary": raw[:500], "result": {"http_status": exc.code}}
    except urllib.error.URLError as exc:
        return {"ok": False, "intent": "transport-error",
                "summary": "cannot reach {}: {}".format(url, exc.reason),
                "result": {"remedy": "start the server: python3 honeycomb_mcp_server.py --hybrid 8080"}}


def main(argv=None) -> int:
    harden_streams()
    parser = argparse.ArgumentParser(description="Pickle Rick agentic terminal")
    parser.add_argument("--url", default=os.environ.get("HONEYCOMB_URL", "http://127.0.0.1:8080"),
                        help="server base URL (default http://127.0.0.1:8080)")
    parser.add_argument("--json", action="store_true", help="print the full JSON payload")
    parser.add_argument("command", nargs="*", help="one-shot command (omit for a REPL)")
    args = parser.parse_args(argv)

    if args.command:
        payload = send(args.url, " ".join(args.command))
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print("{} {}".format(SIGIL, payload.get("command") or payload.get("intent")))
            print(payload.get("summary") or (payload.get("result") or {}).get("error", ""))
        return 0 if payload.get("ok") else 1

    print("{0} pickle rick agentic terminal".format(SIGIL))
    print("server {0}   ·   type 'exit' to leave, 'help' for capabilities".format(args.url))
    while True:
        try:
            line = input("{0}:~$ ".format(PROMPT))
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0
        command = line.strip()
        if not command:
            continue
        if command in ("exit", "quit", ":q"):
            return 0
        if command == "clear":
            os.system("clear" if os.name != "nt" else "cls")
            continue
        payload = send(args.url, command)
        if args.json:
            print(json.dumps(payload, indent=2))
            continue
        telemetry = payload.get("telemetry") or {}
        ok = payload.get("ok", False)
        header = "{0} {1}  ·  {2} ms".format(
            SIGIL, payload.get("command") or payload.get("intent"),
            telemetry.get("elapsed_ms", "?"))
        print(header, file=sys.stdout if ok else sys.stderr)
        summary = payload.get("summary") or (payload.get("result") or {}).get("error", "")
        print(("  " if ok else "  REFUSED: ") + str(summary))
        if ok and payload.get("intent") == "scan":
            for path in (payload["result"].get("file_list") or [])[:10]:
                print("    " + path)
        print("")


if __name__ == "__main__":
    sys.exit(main())
