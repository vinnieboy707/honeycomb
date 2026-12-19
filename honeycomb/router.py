"""Real Execution Command Router (mind state §1.1).

Natural-language prompt -> real work:

    "scan my directories"  -> scan_directory(".")        real counts, real paths
    "audit"                -> audit_code(".")            real AST findings
    "update"               -> perform_system_update(".") real git fetch/pull

If a prompt needs a capability that is not implemented, the router refuses with
an explicit message. It never answers with mock data or placeholder strings.
"""

from __future__ import annotations

import os
import platform
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from . import AGENT_SIGIL, SERVER_NAME, VERSION
from .audit import AuditError, audit_code
from .geodesic import GeodesicError, geodesic_calculator
from .scanner import ScanError, confine_path, scan_directory
from .updater import perform_system_update

CONTENT_CLASS = "UNVERIFIED EXECUTABLE CONTENT"

# Ordered rules: the first match wins. Specific cell operations come before the
# general "cells" question, and audit before scan so "audit" is never a scan.
_RULES: List[Tuple[str, str]] = [
    ("register_cell", r"\b(?:register|add|swap|hot[- ]?swap|promote)\b[^.]*\bcell\b"),
    ("remove_cell", r"\b(?:remove|delete|drop|unregister|retire)\b[^.]*\bcell\b"),
    ("update", r"\b(?:update|upgrade|self[- ]?update|git pull|pull latest)\b"),
    ("audit", r"\b(?:audit|code[- ]audit|lint|static analysis|code review|review the code)\b"),
    ("scan", r"\b(?:scan|inventory|index|walk|list (?:my |the )?(?:directories|directory|dirs|files)|find files)\b"),
    ("remember", r"^\s*(?:remember|store|save)\b"),
    ("recall", r"\b(?:recall|what do you remember|memory|memories)\b"),
    ("plan", r"\b(?:10|ten)[- ]?steps?[- ]?ahead\b|\bplan\b|\broadmap\b"),
    ("geodesic", r"\b(?:geodesic|great[- ]circle|haversine|vincenty|distance between|perspective)\b"),
    ("history", r"\b(?:history|recent prompts|transcript|last commands)\b"),
    ("manifest", r"\b(?:manifest|config|wiring|37|mcp servers)\b"),
    ("chaos", r"\b(?:chaos|troubleshoot|self[- ]?heal)\b"),
    ("cells", r"\b(?:cells?|honeycomb|hexagonal)\b"),
    ("status", r"\b(?:status|health|telemetry|diagnostics|stats|who are you|version)\b"),
    ("help", r"\b(?:help|commands|what can you do|capabilities|usage)\b"),
]

_BARE_PATH = re.compile(r"(?<![\w.])((?:~|\.{1,2})?/(?:[\w.\-]+/?)+|\./[\w.\-/]+)")
_PATH_AFTER = re.compile(
    r"\b(?:in|of|at|under|path[:=]?|inside|for)\s+['\"]?([\w./~\-]+)['\"]?", re.I
)
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_CELL_NAME = re.compile(r"\bcell\s+([A-Za-z0-9][A-Za-z0-9 _\-]{0,40})", re.I)
_STATUS_KV = re.compile(r"status\s*[:=]\s*([A-Za-z_\-]+)", re.I)
_NOTES_KV = re.compile(r"notes?\s*[:=]\s*(.+)$", re.I | re.S)
_KV = re.compile(
    r"^\s*(?:remember|store|save)\s+(?:that\s+)?([\w .\-/]{1,80}?)\s*"
    r"(?:=|:|\bis\b|\bas\b)\s*(.+)$", re.I | re.S
)

SUPPORTED = [
    ("scan", "scan my directories  |  scan /path/to/tree", "real os.scandir walk"),
    ("audit", "audit  |  audit /path", "real ast.parse rule audit"),
    ("update", "update", "real git fetch + fast-forward"),
    ("cells", "cells", "list the 21 registry rows from SQLite"),
    ("register_cell", "register cell CELL SIGMA", "hot-swap / add a cell"),
    ("remove_cell", "remove cell CELL SIGMA", "retire a cell"),
    ("remember", "remember project = honeycomb", "write key/value memory"),
    ("recall", "recall project", "read key/value memory"),
    ("plan", "plan 10 steps ahead", "persist a plan in the vault"),
    ("geodesic", "geodesic 40.7128, -74.0060 51.5074, -0.1278", "geodesic math"),
    ("history", "history", "recent executions from SQLite"),
    ("manifest", "manifest", "the 37-server config manifest"),
    ("chaos", "chaos", "chaos + troubleshooting script index"),
    ("status", "status", "live server telemetry"),
    ("help", "help", "this list"),
]


def _extract_path(prompt: str) -> str:
    bare = _BARE_PATH.search(prompt)
    if bare:
        candidate = bare.group(1).rstrip(".,;:")
        if candidate not in (".", "..", "/"):
            return candidate
    after = _PATH_AFTER.search(prompt)
    if after:
        candidate = after.group(1).rstrip(".,;:")
        if candidate.lower() not in ("my", "the", "a", "directories", "directory", "files"):
            return candidate
    return "."


def parse_intent(prompt: str) -> Dict[str, Any]:
    """Pure intent parsing: no side effects, so it is directly testable."""
    text = (prompt or "").strip()
    if not text:
        return {"intent": "unsupported", "args": {}, "matched": None,
                "reason": "empty prompt"}
    lowered = text.lower()
    for intent, pattern in _RULES:
        if re.search(pattern, lowered, re.I):
            return {"intent": intent, "args": _extract_args(intent, text),
                    "matched": pattern}

    # No rule fired: report the nearest known verb so the refusal is useful.
    hint = None
    for word in re.findall(r"[a-z]{4,}", lowered):
        for intent, _ in _RULES:
            if word in intent:
                hint = intent
                break
        if hint:
            break
    return {"intent": "unsupported", "args": {}, "matched": None,
            "reason": "no implemented capability matches this prompt",
            "hint": hint}


def _extract_args(intent: str, text: str) -> Dict[str, Any]:
    if intent in ("scan", "audit"):
        return {"path": _extract_path(text)}
    if intent in ("register_cell", "remove_cell"):
        name_match = _CELL_NAME.search(text)
        name = (name_match.group(1).strip() if name_match else "").strip()
        name = re.sub(r"\s+(?:with|as|status|notes?)\b.*$", "", name, flags=re.I).strip()
        args: Dict[str, Any] = {"name": name}
        if intent == "register_cell":
            status = _STATUS_KV.search(text)
            notes = _NOTES_KV.search(text)
            args["status"] = status.group(1) if status else "operational"
            args["notes"] = notes.group(1).strip() if notes else ""
        return args
    if intent == "remember":
        kv = _KV.match(text)
        if kv:
            return {"key": kv.group(1).strip(), "value": kv.group(2).strip()}
        return {"key": "", "value": ""}
    if intent == "recall":
        rest = re.sub(r"^\s*(?:recall|what do you remember(?: about)?|memory)\s*",
                      "", text, flags=re.I).strip(" ?:.")
        return {"key": rest}
    if intent == "geodesic":
        numbers = [float(n) for n in _NUMBER.findall(text)]
        mode = "wgs84"
        low = text.lower()
        if "sphere" in low or "haversine" in low:
            mode = "sphere"
        elif "compare" in low or "both" in low:
            mode = "compare"
        elif "perspective" in low or "apparent" in low or "pixels" in low:
            mode = "perspective"
        return {"mode": mode, "numbers": numbers}
    return {}


class Router:
    """Turns one prompt into one real execution against the live system."""

    def __init__(self, app: Any) -> None:
        self.app = app

    # -- entry ---------------------------------------------------------------
    def route(self, prompt: str) -> Dict[str, Any]:
        started_wall = time.time()
        started = time.perf_counter()
        parsed = parse_intent(prompt)
        intent = parsed["intent"]
        args = parsed.get("args", {})

        handler = getattr(self, "_do_{}".format(intent), None)
        if handler is None:
            handler = self._do_unsupported

        try:
            ok, command, result, summary = handler(prompt, args, parsed)
        except (ScanError, AuditError, GeodesicError, ValueError, OSError) as exc:
            ok = False
            command = intent
            result = {"error": str(exc), "error_type": type(exc).__name__}
            summary = "refused: {}".format(exc)

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        payload = {
            "ok": ok,
            "intent": intent,
            "command": command,
            "prompt": prompt,
            "result": result,
            "summary": summary,
            "sigil": AGENT_SIGIL,
            "server": {"name": SERVER_NAME, "version": VERSION},
            "telemetry": {
                "engine": "honeycomb-v22-real-execution",
                "execution": "real" if ok else "refused",
                "content_classification": CONTENT_CLASS,
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                            time.gmtime(started_wall)),
                "elapsed_ms": elapsed_ms,
                "pid": os.getpid(),
                "matched_rule": parsed.get("matched"),
            },
        }
        try:
            entry_id = self.app.vault.log_chat(
                prompt=prompt, intent=intent, ok=ok, summary=summary,
                payload={"command": command},
            )
            payload["chat_id"] = entry_id
        except Exception:  # vault must never take the router down
            payload["chat_id"] = None
        return payload

    # -- handlers ------------------------------------------------------------
    def _do_scan(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        path = args.get("path", ".")
        result = scan_directory(confine_path(getattr(self.app, "scan_root", None), path),
                                max_files=200)
        summary = "scanned {root}: {files} files, {dirs} dirs, {size} in {ms} ms".format(
            root=result["root"], files=result["files"],
            dirs=result["directories"], size=result["bytes_human"],
            ms=result["elapsed_ms"],
        )
        return True, "scan_directory({!r})".format(path), result, summary

    def _do_audit(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        path = args.get("path", ".")
        result = audit_code(confine_path(getattr(self.app, "scan_root", None), path))
        summary = "audited {} files ({} lines): {} findings, risk score {}/100 in {} ms".format(
            result["files_scanned"], result["total_lines"],
            result["findings_total"], result["risk_score"], result["elapsed_ms"],
        )
        return True, "audit_code({!r})".format(path), result, summary

    def _do_update(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        root = getattr(self.app, "update_root", os.getcwd())
        result = perform_system_update(root)
        if result.get("ok"):
            summary = "self-update: {} -> {} on {} ({} ms)".format(
                result["before_commit"] or "?", result["after_commit"] or "?",
                result.get("branch") or "detached", result["elapsed_ms"])
        else:
            summary = "self-update refused: {}".format(result.get("reason", "unknown"))
        return bool(result.get("ok")), "perform_system_update({!r})".format(root), result, summary

    def _do_cells(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        result = self.app.cells.summary()
        summary = "{} cells in the registry ({} canon / {} operational / {} declared)".format(
            result["cell_count"], result["canon_cell_count"],
            result["by_status"].get("operational", 0),
            result["by_status"].get("declared", 0),
        )
        return True, "list_honeycomb_cells()", result, summary

    def _do_register_cell(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        name = args.get("name", "")
        if not name:
            return (False, "register_honeycomb_cell()",
                    {"error": "no cell name in prompt",
                     "usage": "register cell CELL SIGMA"},
                    "refused: name the cell, e.g. 'register cell CELL SIGMA'")
        result = self.app.cells.register(
            name=name, status=args.get("status", "operational"),
            notes=args.get("notes", "") or "Registered via POST /chat hot-swap.",
        )
        summary = "CELL {} {} ({} cells now)".format(
            result["cell"]["name"], result["action"], self.app.cells.count())
        return True, "register_honeycomb_cell({!r})".format(name), result, summary

    def _do_remove_cell(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        name = args.get("name", "")
        if not name:
            return (False, "remove_honeycomb_cell()",
                    {"error": "no cell name in prompt",
                     "usage": "remove cell CELL SIGMA"},
                    "refused: name the cell, e.g. 'remove cell CELL SIGMA'")
        result = self.app.cells.remove(name)
        if result.get("removed"):
            summary = "removed {} ({} cells remain)".format(name, result["cell_count"])
            return True, "remove_honeycomb_cell({!r})".format(name), result, summary
        return (False, "remove_honeycomb_cell({!r})".format(name), result,
                "no cell named {} in the registry".format(name))

    def _do_remember(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        key, value = args.get("key", ""), args.get("value", "")
        if not key or not value:
            return (False, "vault_store()",
                    {"error": "need a key and a value",
                     "usage": "remember project = honeycomb"},
                    "refused: say what to store, e.g. 'remember project = honeycomb'")
        result = self.app.vault.remember(key, value)
        return (True, "vault_store({!r})".format(key), result,
                "stored memory[{}] = {!r}".format(key, value))

    def _do_recall(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        key = args.get("key", "")
        if not key:
            memories = self.app.vault.list_memory(50)
            return (True, "vault_recall(all)", {"keys": memories, "count": len(memories)},
                    "{} keys in memory: {}".format(
                        len(memories), ", ".join(m["key"] for m in memories) or "(none)"))
        found = self.app.vault.recall(key)
        if found is None:
            return (False, "vault_recall({!r})".format(key),
                    {"key": key, "found": False},
                    "no memory stored under '{}'".format(key))
        return (True, "vault_recall({!r})".format(key), found,
                "memory[{}] = {!r}".format(key, found["value"]))

    def _do_plan(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        steps = build_plan(self.app, prompt)
        result = self.app.vault.save_plan(prompt, steps)
        return (True, "plan_steps_ahead()", result,
                "stored a {}-step plan (id {}) in {} — step 1: {}".format(
                    len(steps), result["id"], self.app.vault.path, steps[0]))

    def _do_geodesic(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        numbers = args.get("numbers", [])
        mode = args.get("mode", "wgs84")
        if mode == "perspective":
            if len(numbers) < 2:
                return (False, "geodesic_calculator(perspective)",
                        {"error": "need size_m and distance_m",
                         "usage": "geodesic perspective 1.8 25 1920 60"},
                        "refused: give size in metres and distance in metres")
            kwargs = {"size_m": numbers[0], "distance_m": numbers[1]}
            if len(numbers) >= 3:
                kwargs["image_width_px"] = int(numbers[2])
            if len(numbers) >= 4:
                kwargs["horizontal_fov_deg"] = numbers[3]
            result = geodesic_calculator("perspective", **kwargs)
            proj = result["projection"]
            return (True, "geodesic_calculator(perspective)", result,
                    "{} m at {} m spans {:.4f} deg = {:.1f} px of {} px at {} deg FOV".format(
                        numbers[0], numbers[1], proj["angular_size_deg"],
                        proj["object_width_px"], proj["image_width_px"],
                        proj["horizontal_fov_deg"]))
        if len(numbers) < 4:
            return (False, "geodesic_calculator({})".format(mode),
                    {"error": "need four numbers: lat1 lon1 lat2 lon2",
                     "usage": "geodesic 40.7128 -74.0060 51.5074 -0.1278"},
                    "refused: give two latitude/longitude pairs")
        kwargs = {"lat1": numbers[0], "lon1": numbers[1],
                  "lat2": numbers[2], "lon2": numbers[3]}
        result = geodesic_calculator(mode, **kwargs)
        if mode == "compare":
            summary = "sphere {:.3f} km vs WGS84 {:.3f} km (delta {:.3f} m)".format(
                result["sphere"]["distance_km"], result["wgs84"]["distance_km"],
                result["difference_m"])
        else:
            summary = "{}: {:.3f} km, initial bearing {:.3f} deg".format(
                result["method"], result["distance_km"],
                result["initial_bearing_deg"])
        return True, "geodesic_calculator({})".format(mode), result, summary

    def _do_history(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        rows = self.app.vault.recent_chat(20)
        return (True, "chat_history(20)", {"rows": rows, "count": len(rows),
                                           "total": self.app.vault.chat_count()},
                "{} recent executions ({} total) from {}".format(
                    len(rows), self.app.vault.chat_count(), self.app.vault.path))

    def _do_manifest(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        manifest = self.app.load_manifest()
        if not manifest:
            return (False, "manifest()",
                    {"error": "manifest file not found",
                     "expected": self.app.manifest_path},
                    "manifest missing at {}".format(self.app.manifest_path))
        servers = manifest.get("mcpServers", {})
        names = sorted(servers.keys())
        return (True, "manifest()",
                {"path": self.app.manifest_path, "server_count": len(servers),
                 "servers": names,
                 "notice": "MANIFEST ONLY — this program starts none of these; "
                           "copy the rows into your MCP client config"},
                "{} server rows in the manifest at {} — manifest only, nothing started".format(
                    len(servers), self.app.manifest_path))

    def _do_chaos(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        root = getattr(self.app, "root", os.getcwd())
        scripts = []
        for folder in ("scripts/chaos", "scripts/troubleshooting"):
            base = os.path.join(root, folder)
            if os.path.isdir(base):
                for fn in sorted(os.listdir(base)):
                    if fn.endswith(".py"):
                        scripts.append(os.path.join(folder, fn))
        return (True, "chaos_index()",
                {"scripts": scripts,
                 "suite": "python3 scripts/run_chaos_suite.py",
                 "notice": "scripts run for real against this host; the suite is "
                           "safe to re-run and prints measured results"},
                "{} chaos/troubleshooting scripts on disk; run python3 "
                "scripts/run_chaos_suite.py".format(len(scripts)))

    def _do_status(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        vault_stats = self.app.vault.stats()
        result = {
            "server": {"name": SERVER_NAME, "version": VERSION},
            "architect": self.app.architect,
            "pid": os.getpid(),
            "host": getattr(self.app, "host", "unknown"),
            "port": getattr(self.app, "port", None),
            "uptime_seconds": round(time.time() - self.app.started_at, 3),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cells": {"total": self.app.cells.count(),
                      "operational": sum(
                          1 for c in self.app.cells.list_cells()
                          if c["status"] == "operational")},
            "vault": vault_stats,
            "rate_limiter": self.app.limiter.stats(),
            "transports": ["stdio", "POST /mcp", "GET /sse", "POST /chat", "GET /ui"],
            "runtime_dependencies": "none (python standard library only)",
        }
        summary = "{} v{} pid {} on port {} up {:.0f}s, {} cells, vault {}".format(
            SERVER_NAME, VERSION, result["pid"], result["port"],
            result["uptime_seconds"], result["cells"]["total"],
            os.path.basename(vault_stats["path"]))
        return True, "system_status()", result, summary

    def _do_help(self, prompt: str, args: Dict[str, Any], parsed: Dict[str, Any]):
        return (True, "help()",
                {"supported": [{"intent": i, "example": e, "executes": d}
                               for i, e, d in SUPPORTED],
                 "refusal_policy": "prompts with no implementation are rejected, "
                                   "never answered with mock data"},
                "{} implemented capabilities; anything else is refused explicitly".format(
                    len(SUPPORTED)))

    def _do_unsupported(self, prompt: str, args: Dict[str, Any],
                        parsed: Dict[str, Any]):
        reason = parsed.get("reason", "no implemented capability matches this prompt")
        hint = parsed.get("hint")
        message = (
            "NOT IMPLEMENTED: {}. This server refuses to answer with mock or "
            "placeholder output, so nothing was executed.".format(reason)
        )
        if hint:
            message += " Closest implemented capability: '{}'.".format(hint)
        return (False, "none", {
            "error": message,
            "intent": "unsupported",
            "prompt": prompt,
            "supported": [{"intent": i, "example": e} for i, e, _ in SUPPORTED],
        }, message)


def build_plan(app: Any, prompt: str) -> List[str]:
    """Ten-steps-ahead projection, grounded in the live state of this instance."""
    cells = app.cells.list_cells()
    operational = [c for c in cells if c["status"] == "operational"]
    declared = [c for c in cells if c["status"] != "operational"]
    vault_stats = app.vault.stats()
    scan = scan_directory(confine_path(getattr(app, "scan_root", None), "."), max_files=1)
    return [
        "1. Record the request verbatim in vault_store.db (chat_history) — done by this execution.",
        "2. Confirm ground truth: {} files / {} dirs under {} ({}).".format(
            scan["files"], scan["directories"], scan["root"], scan["bytes_human"]),
        "3. Keep the {} operational cells hot-swappable; {} declared cells stay names until real code exists.".format(
            len(operational), len(declared)),
        "4. Audit this checkout with `audit` before changing code; act on high-severity findings first.",
        "5. Add an MCP tool only when it can execute for real; otherwise register the gap as a declared cell.",
        "6. Persist any new decision in memory with `remember <key> = <value>` ({} keys today).".format(
            vault_stats["memory_keys"]),
        "7. Re-run `python3 -m unittest discover -s tests -v` after every change to the router or vault.",
        "8. Exercise the transports: stdio handshake, POST /mcp tools/call, GET /sse, POST /chat, GET /ui.",
        "9. Run scripts/run_chaos_suite.py to prove WAL concurrency, port failover and 429 Retry-After.",
        "10. `update` performs the real fast-forward; a dirty tree blocks it by design, so commit first.",
    ]
