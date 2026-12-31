#!/usr/bin/env python3
# PURPOSE: Operator script that runs system map for honeycomb.
"""THE SYSTEM MAP SERVER — the page, and the four live reads behind it.

Serves docs/system-map.html and four read-only endpoints:

    /live/solana    getSlot and getEpochInfo from a public mainnet RPC
    /live/jito      the Jito tip floor JSON
    /live/jupiter   a live SOL to USDC quote from the keyless Jupiter API
    /live/base      eth_blockNumber from a public Base RPC

Four more endpoints answer from the repository's own recorded files, not from
the chain:

    /live/queue     config/queue/*.json          every ask, grouped by state
    /live/drift     docs/AUDIT-MISMATCHES.md     how many drift rows failed
    /live/audit     config/supabase_audit.json   tables, views, gated writers
    /live/catalog   config/live_catalog.json     notify triggers and the capture time
    /live/archive   canon/solana/00-index.md     the archive's documents and source rows

Why a server at all: the browser blocks three of those hosts (no CORS header),
so the page cannot fetch them itself. This process fetches them, and returns the
upstream status and the time of the read with the data. When a read fails the
answer carries the error text, and the page shows the error. It never shows a
made-up number in place of a failed read. Every file answer carries the file's
sha256 and its last-changed time, so a reader can check the number against the
file.

    python3 scripts/system_map.py --port 3005

Nothing here writes, signs, sends or uses a key. Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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
    number = slot.get("result") if isinstance(slot, dict) else None
    info = epoch.get("result") if isinstance(epoch, dict) else None
    needed = ("epoch", "slotIndex", "slotsInEpoch", "absoluteSlot")
    if not isinstance(number, int) or not isinstance(info, dict) \
            or any(key not in info for key in needed):
        raise ValueError("the Solana answer carries no slot or epoch")
    return {"slot": number,
            "epoch": info["epoch"],
            "slotInEpoch": info["slotIndex"],
            "slotsInEpoch": info["slotsInEpoch"],
            "absoluteSlot": info["absoluteSlot"]}


def read_jito() -> dict:
    body = _get(JITO_TIPS)
    if not isinstance(body, list) or not body:
        # An answer with no rows is a failed read, not a tip floor of nothing.
        raise ValueError("no tip floor rows in the Jito answer")
    latest = body[0]
    return {"time": latest.get("time"),
            "p50_sol": latest.get("landed_tips_50th_percentile"),
            "p95_sol": latest.get("landed_tips_95th_percentile"),
            "p99_sol": latest.get("landed_tips_99th_percentile")}


def read_jupiter() -> dict:
    body = _get(JUPITER)
    if not isinstance(body, dict) or not body.get("outAmount"):
        # No route means no price. It must not read as a quote of nought.
        raise ValueError("no route in the Jupiter answer")
    return {"inAmount": body.get("inAmount"),
            "outAmount": body.get("outAmount"),
            "priceImpactPct": body.get("priceImpactPct"),
            "slippageBps": body.get("slippageBps"),
            "routePlan": len(body.get("routePlan") or [])}


def read_base() -> dict:
    body = _post(BASE_RPC, {"jsonrpc": "2.0", "id": 1,
                            "method": "eth_blockNumber", "params": []})
    number = body.get("result") if isinstance(body, dict) else None
    if not isinstance(number, str) or not number.startswith("0x"):
        raise ValueError("the Base answer carries no block number")
    return {"block": int(number, 16)}


def _repo_file(relative: str) -> dict:
    """One real file: its hash, its size and the time it last changed."""
    path = os.path.join(ROOT, relative)
    with open(path, "rb") as handle:
        body = handle.read()
    return {"path": relative,
            "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": len(body),
            "changed": datetime.fromtimestamp(os.path.getmtime(path), timezone.utc)
                       .isoformat(timespec="seconds")}


def read_queue() -> dict:
    """The queue as it stands in config/queue/: every ask, grouped by state."""
    folder = os.path.join(ROOT, "config", "queue")
    names = sorted(name for name in os.listdir(folder) if name.endswith(".json"))
    counts: dict[str, int] = {}
    rows: list[dict] = []
    for name in names:
        with open(os.path.join(folder, name), "rb") as handle:
            group = json.loads(handle.read().decode("utf-8"))
        for row in group.get("rows") or []:
            state = row.get("state") or "no state"
            counts[state] = counts.get(state, 0) + 1
            rows.append({"id": row.get("id"), "state": state,
                         "cell": row.get("cell"), "ask": row.get("ask")})
    files = [_repo_file(os.path.join("config", "queue", name)) for name in names]
    blocked = [row["id"] for row in rows if row["state"] == "blocked"]

    # The folder cannot name the groups it ought to hold, so a deleted group
    # would silently shrink the count. docs/QUEUE.md is rendered from the same
    # JSON, so an id it names and the folder does not hold means a group file is
    # gone. A row the doc has not caught up with is not a missing file, so that
    # direction is not an error.
    doc = os.path.join(ROOT, "docs", "QUEUE.md")
    if os.path.exists(doc):
        with open(doc, "rb") as handle:
            text = handle.read().decode("utf-8")
        named = set(re.findall(r"^\|\s*(Q-\d+)\s*\|", text, re.MULTILINE))
        held = {row["id"] for row in rows if row.get("id")}
        lost = sorted(named - held)
        if lost:
            raise ValueError(
                "docs/QUEUE.md names {} that config/queue/ does not hold, so a group "
                "file is missing: {}".format(len(lost), ", ".join(lost)))

    return {"asks": len(rows), "by_state": counts, "blocked": blocked,
            "files": files, "rows": rows}


def read_drift() -> dict:
    """The E-series in docs/AUDIT-MISMATCHES.md: how many rows failed on drift."""
    meta = _repo_file("docs/AUDIT-MISMATCHES.md")
    with open(os.path.join(ROOT, meta["path"]), "rb") as handle:
        text = handle.read().decode("utf-8")
    rows = [line for line in text.splitlines() if re.match(r"^\|\s*E\d+\s*\|", line)]
    if not rows:
        # An empty drift table is a broken proof, not a score of nought.
        raise ValueError("no E rows in {}; the proof cannot be empty".format(meta["path"]))
    failed = [line for line in rows if re.search(r"\|\s*yes\s*\|", line)]
    kept = [line for line in rows if re.search(r"\|\s*no\s*\|", line)]
    tree = re.search(r"tree at\s+`([0-9a-f]{7,40})`", text)
    return {"rows": len(rows), "failed": len(failed), "kept": len(kept),
            "tree": tree.group(1) if tree else None, "file": meta}


def read_audit() -> dict:
    """The database audit capture: tables, views, triggers, gated writers."""
    meta = _repo_file("config/supabase_audit.json")
    with open(os.path.join(ROOT, meta["path"]), "rb") as handle:
        body = json.loads(handle.read().decode("utf-8"))
    functions = body.get("functions") or []
    captured = re.search(r"captured\s+(\d{4}-\d{2}-\d{2})", body.get("_what") or "")
    return {"tables": len(body.get("tables") or []),
            "views": len(body.get("views") or []),
            "triggers": len(body.get("triggers") or []),
            "functions": len(functions),
            "gated_writers": len([f for f in functions if f.get("gated")]),
            "anon_writers": len([f for f in functions if f.get("anon") and f.get("writes")]),
            "captured": captured.group(1) if captured else None,
            "file": meta}


def read_catalog() -> dict:
    """The push catalog capture: the notify function and the triggers that fire it."""
    meta = _repo_file("config/live_catalog.json")
    with open(os.path.join(ROOT, meta["path"]), "rb") as handle:
        body = json.loads(handle.read().decode("utf-8"))
    return {"triggers": len(body.get("triggers") or []),
            "functions": len(body.get("functions") or []),
            "topic": body.get("notify_topic"),
            "captured": body.get("_captured_at"),
            "trigger_rows": body.get("triggers") or [],
            "file": meta}


def read_archive() -> dict:
    """The Solana archive: its documents and the source rows in the index."""
    folder = os.path.join(ROOT, "canon", "solana")
    names = sorted(name for name in os.listdir(folder) if name.endswith(".md"))
    index_path = os.path.join(folder, "00-index.md")
    with open(index_path, "rb") as handle:
        text = handle.read().decode("utf-8")
    rows = [line for line in text.splitlines() if re.match(r"^\|\s*\d+\s*\|", line)]
    me = _repo_file("canon/solana/00-index.md")
    me["documents"] = names
    return {"documents": len(names), "source_rows": len(rows), "file": me}


def read_gates() -> dict:
    """The gate sheet: the one source for gate codes, names and rules."""
    import gate_sheet
    return {"gates": [{"code": code, "name": name, "rule": rule}
                      for code, name, rule in gate_sheet.GATES],
            "files": [{"path": path, "holds": holds}
                      for path, holds in gate_sheet.FILES],
            "refusals": gate_sheet.refusals()}


LIVE = {
    "/live/solana": read_solana,
    "/live/jito": read_jito,
    "/live/jupiter": read_jupiter,
    "/live/base": read_base,
    "/live/queue": read_queue,
    "/live/drift": read_drift,
    "/live/audit": read_audit,
    "/live/catalog": read_catalog,
    "/live/archive": read_archive,
    "/live/gates": read_gates,
}
READS = {route.split("/live/", 1)[1]: reader for route, reader in LIVE.items()}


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
            reader = LIVE.get("/live/" + name)
            if reader is None:
                self._json({"ok": False, "at": _now(),
                            "error": "no_such_live_route: {}".format(name)}, 404)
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
            page = os.path.join(ROOT, "docs", "system-map.html")
            if not os.path.isfile(page):
                self._json({"ok": False, "at": _now(),
                            "error": "map_missing: {}".format(page)}, 500)
                return
            with open(page, "rb") as handle:
                body = handle.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):  # noqa: N802 (http.server naming)
        self._json({"ok": False, "at": _now(), "error": "read_only"}, 405)


def main() -> int:
    parser = argparse.ArgumentParser(description="the system map and its live reads")
    parser.add_argument("--port", type=int, default=3005)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    host, port = server.server_address
    print("listening on http://{}:{}".format(host, port), flush=True)
    try:
        server.serve_forever()
    # Ctrl-C is how this preview server is stopped. It is not an error, so it
    # exits 0 and prints nothing.
    except KeyboardInterrupt:
        pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
