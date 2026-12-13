#!/usr/bin/env python3
"""THE SYSTEM MAP SERVER — the page, and the four live reads behind it.

Serves docs/system-map.html and four read-only endpoints:

    /live/solana    getSlot and getEpochInfo from a public mainnet RPC
    /live/jito      the Jito tip floor JSON
    /live/jupiter   a live SOL to USDC quote from the keyless Jupiter API
    /live/base      eth_blockNumber from a public Base RPC

Why a server at all: the browser blocks three of those hosts (no CORS header),
so the page cannot fetch them itself. This process fetches them, and returns the
upstream status and the time of the read with the data. When a read fails the
answer carries the error text, and the page shows the error. It never shows a
made-up number in place of a failed read.

    python3 scripts/system_map.py --port 3005

Nothing here writes, signs, sends or uses a key. Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "system-map.html")

SOLANA_RPC = "https://api.mainnet-beta.solana.com"
BASE_RPC = "https://mainnet.base.org"
JITO_TIPS = "https://bundles.jito.wtf/api/v1/bundles/tip_floor"
JUPITER = ("https://api.jup.ag/swap/v2/quote"
           "?inputMint=So11111111111111111111111111111111111111112"
           "&outputMint=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
           "&amount=100000000&slippageBps=50")

TIMEOUT = 9


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "honeycomb-system-map"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode("utf-8"))


def _post(url: str, body: object) -> object:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json",
                                "User-Agent": "honeycomb-system-map"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        return json.loads(answer.read().decode("utf-8"))


def read_solana() -> dict:
    slot = _post(SOLANA_RPC, {"jsonrpc": "2.0", "id": 1, "method": "getSlot",
                              "params": [{"commitment": "finalized"}]})
    epoch = _post(SOLANA_RPC, {"jsonrpc": "2.0", "id": 2, "method": "getEpochInfo",
                               "params": [{"commitment": "finalized"}]})
    return {"slot": slot["result"],
            "epoch": epoch["result"]["epoch"],
            "slotInEpoch": epoch["result"]["slotIndex"],
            "slotsInEpoch": epoch["result"]["slotsInEpoch"],
            "absoluteSlot": epoch["result"]["absoluteSlot"]}


def read_jito() -> dict:
    body = _get(JITO_TIPS)
    latest = body[0] if isinstance(body, list) and body else {}
    return {"time": latest.get("time"),
            "p50_sol": latest.get("landed_tips_50th_percentile"),
            "p95_sol": latest.get("landed_tips_95th_percentile"),
            "p99_sol": latest.get("landed_tips_99th_percentile")}


def read_jupiter() -> dict:
    body = _get(JUPITER)
    return {"inAmount": body.get("inAmount"),
            "outAmount": body.get("outAmount"),
            "priceImpactPct": body.get("priceImpactPct"),
            "slippageBps": body.get("slippageBps"),
            "routePlan": len(body.get("routePlan") or [])}


def read_base() -> dict:
    body = _post(BASE_RPC, {"jsonrpc": "2.0", "id": 1,
                            "method": "eth_blockNumber", "params": []})
    return {"block": int(body["result"], 16)}


READS = {"solana": read_solana, "jito": read_jito,
         "jupiter": read_jupiter, "base": read_base}


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console quiet and readable
        pass

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 (http.server naming)
        if self.path.startswith("/live/"):
            name = self.path.split("/live/", 1)[1].split("?")[0]
            reader = READS.get(name)
            if reader is None:
                self._json({"ok": False, "at": _now(),
                            "error": "no such read: {}".format(name)}, 404)
                return
            try:
                data = reader()
                self._json({"ok": True, "at": _now(), "data": data})
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "replace")[:300]
                self._json({"ok": False, "at": _now(),
                            "error": "HTTP {} from upstream: {}".format(error.code, detail)})
            except Exception as error:  # noqa: BLE001 (the page must see any failure)
                self._json({"ok": False, "at": _now(),
                            "error": "{}: {}".format(type(error).__name__, error)})
            return

        if self.path in ("/", "/system-map.html"):
            with open(PAGE, "rb") as handle:
                body = handle.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self._json({"ok": False, "error": "not found"}, 404)


def main() -> int:
    parser = argparse.ArgumentParser(description="the system map and its live reads")
    parser.add_argument("--port", type=int, default=3005)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print("serving {} on http://0.0.0.0:{}".format(PAGE, args.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
