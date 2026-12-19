"""Minimal MCP server: JSON-RPC 2.0 over stdio, POST /mcp and GET /sse.

Hand-rolled on purpose — the canon is a stdlib-first server, and the MCP wire
format is small enough that a dependency would only add an install failure mode.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from . import SERVER_NAME, VERSION
from .audit import AuditError, audit_code
from .geodesic import GeodesicError, geodesic_calculator
from .scanner import ScanError, confine_path, scan_directory
from .updater import perform_system_update

PROTOCOL_VERSION = "2024-11-05"


def _schema(properties: Dict[str, Any], required: Optional[List[str]] = None) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": True,
    }


TOOLS: List[Dict[str, Any]] = [
    {
        "name": "honeycomb_status",
        "description": "Live telemetry for this Honeycomb server: pid, port, uptime, cell counts, vault stats, rate limiter.",
        "inputSchema": _schema({}),
    },
    {
        "name": "scan_directory",
        "description": "Real os.scandir walk of a directory: file count, directory count, total bytes, extension histogram, largest files and the file list.",
        "inputSchema": _schema({
            "path": {"type": "string", "description": "Directory to scan, relative to the scan root (default '.'); paths outside it are refused path_outside_root"},
            "max_files": {"type": "integer", "description": "Cap on listed paths (default 2000)"},
            "max_depth": {"type": "integer", "description": "Recursion depth (default 6)"},
            "include_hidden": {"type": "boolean", "description": "Include dotfiles (default false)"},
        }),
    },
    {
        "name": "audit_code",
        "description": "Real AST audit of Python sources under a path. Returns rule findings with file:line and a computed risk score.",
        "inputSchema": _schema({
            "path": {"type": "string", "description": "File or directory to audit, relative to the scan root (default '.'); paths outside it are refused path_outside_root"},
            "max_files": {"type": "integer", "description": "Cap on files parsed (default 400)"},
        }),
    },
    {
        "name": "perform_system_update",
        "description": "Real self-update: git fetch and fast-forward in the checkout that runs this server. Refuses honestly when there is no git tree.",
        "inputSchema": _schema({
            "path": {"type": "string", "description": "Checkout root (default: this server's directory)"},
            "fetch": {"type": "boolean", "description": "Run git fetch first (default true)"},
        }),
    },
    {
        "name": "list_honeycomb_cells",
        "description": "The 21-cell registry as persisted rows: name, title, status and notes for each cell.",
        "inputSchema": _schema({}),
    },
    {
        "name": "register_honeycomb_cell",
        "description": "CELL OMEGA hot-swap: register a new cell or update an existing cell's title/status/notes. Persisted in SQLite.",
        "inputSchema": _schema({
            "name": {"type": "string", "description": "Cell name, e.g. 'CELL SIGMA'"},
            "title": {"type": "string", "description": "Cell title"},
            "status": {"type": "string", "description": "operational | declared | degraded | ..."},
            "notes": {"type": "string", "description": "Free-text notes for this cell"},
        }, ["name"]),
    },
    {
        "name": "remove_honeycomb_cell",
        "description": "Retire a cell from the registry.",
        "inputSchema": _schema({
            "name": {"type": "string", "description": "Cell name to remove"},
        }, ["name"]),
    },
    {
        "name": "vault_store",
        "description": "Write a key/value into the persistent SQLite vault (WAL, timeout 10).",
        "inputSchema": _schema({
            "key": {"type": "string"},
            "value": {"type": "string"},
        }, ["key", "value"]),
    },
    {
        "name": "vault_recall",
        "description": "Read one key from the vault, or list all keys when no key is given.",
        "inputSchema": _schema({"key": {"type": "string"}}),
    },
    {
        "name": "plan_steps_ahead",
        "description": "Build and persist the ten-steps-ahead plan for a goal, grounded in live system state.",
        "inputSchema": _schema({
            "goal": {"type": "string", "description": "What the plan is for"},
        }),
    },
    {
        "name": "geodesic_calculator",
        "description": "Geodesic and perspective math: haversine sphere distance, WGS84 Vincenty inverse distance/bearings, and pinhole perspective projection.",
        "inputSchema": _schema({
            "mode": {"type": "string", "enum": ["wgs84", "sphere", "compare", "perspective"]},
            "lat1": {"type": "number"}, "lon1": {"type": "number"},
            "lat2": {"type": "number"}, "lon2": {"type": "number"},
            "size_m": {"type": "number"}, "distance_m": {"type": "number"},
            "image_width_px": {"type": "integer"},
            "horizontal_fov_deg": {"type": "number"},
        }),
    },
    {
        "name": "execute_prompt",
        "description": "The real-execution router: maps a natural-language prompt to a real operation (scan, audit, update, cells, memory, plan, geodesic, status). Refuses unimplemented capabilities explicitly.",
        "inputSchema": _schema({
            "prompt": {"type": "string", "description": "Natural-language command"},
        }, ["prompt"]),
    },
    {
        "name": "chat_history",
        "description": "Recent executions recorded in the vault.",
        "inputSchema": _schema({"limit": {"type": "integer"}}),
    },
]


class McpError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class McpServer:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.tools = {t["name"]: t for t in TOOLS}

    # -- JSON-RPC ------------------------------------------------------------
    def handle_line(self, line: str) -> Optional[str]:
        line = (line or "").strip()
        if not line:
            return None
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            return json.dumps(self._error(None, -32700, "parse error: {}".format(exc)))
        response = self.handle(message)
        if response is None:
            return None
        return json.dumps(response)

    def handle(self, message: Any) -> Optional[Dict[str, Any]]:
        if isinstance(message, list):
            if not message:
                return self._error(None, -32600, "empty batch")
            responses = [r for r in (self.handle(m) for m in message) if r is not None]
            return {"jsonrpc": "2.0", "id": None, "result": responses} if not responses else responses  # type: ignore[return-value]
        if not isinstance(message, dict):
            return self._error(None, -32600, "invalid request: expected an object")

        msg_id = message.get("id")
        method = message.get("method")
        params = message.get("params") or {}
        is_notification = "id" not in message

        if not isinstance(method, str):
            return None if is_notification else self._error(msg_id, -32600, "missing method")

        try:
            result = self._dispatch(method, params)
        except McpError as exc:
            return None if is_notification else self._error(msg_id, exc.code, exc.message)
        except Exception as exc:  # report, never crash the transport
            return None if is_notification else self._error(
                msg_id, -32603, "internal error: {}: {}".format(type(exc).__name__, exc))
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: Dict[str, Any]) -> Any:
        if method == "initialize":
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": {"name": SERVER_NAME, "version": VERSION},
                "instructions": (
                    "Honeycomb Cloud MCP Cluster Server v{} — real execution only. "
                    "scan_directory and audit_code return measurements from this host; "
                    "execute_prompt routes natural language to those tools and refuses "
                    "anything not implemented rather than returning mock data.".format(VERSION)
                ),
            }
        if method in ("notifications/initialized", "initialized"):
            return {}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name = params.get("name")
            if not name:
                raise McpError(-32602, "tools/call requires a name")
            if name not in self.tools:
                raise McpError(-32602, "unknown tool: {}".format(name))
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                raise McpError(-32602, "arguments must be an object")
            return self.call_tool(name, arguments)
        if method == "resources/list":
            return {"resources": []}
        if method == "prompts/list":
            return {"prompts": []}
        if method == "logging/setLevel":
            return {}
        raise McpError(-32601, "method not found: {}".format(method))

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    # -- tools ---------------------------------------------------------------
    @staticmethod
    def _text(payload: Any, is_error: bool = False) -> Dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, default=str)}],
            "isError": bool(is_error),
        }

    def call_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if name == "honeycomb_status":
                return self._text(self.app.router.route("status")["result"])
            if name == "scan_directory":
                return self._text(scan_directory(
                    confine_path(getattr(self.app, "scan_root", None), args.get("path", ".")),
                    max_files=int(args.get("max_files", 2000)),
                    max_depth=int(args.get("max_depth", 6)),
                    include_hidden=bool(args.get("include_hidden", False)),
                ))
            if name == "audit_code":
                return self._text(audit_code(
                    confine_path(getattr(self.app, "scan_root", None), args.get("path", ".")),
                    max_files=int(args.get("max_files", 400))))
            if name == "perform_system_update":
                return self._text(perform_system_update(
                    args.get("path") or getattr(self.app, "update_root", os.getcwd()),
                    fetch=bool(args.get("fetch", True)),
                ))
            if name == "list_honeycomb_cells":
                return self._text(self.app.cells.summary())
            if name == "register_honeycomb_cell":
                return self._text(self.app.cells.register(
                    name=args["name"], title=args.get("title", ""),
                    status=args.get("status", "operational"),
                    notes=args.get("notes", ""),
                ))
            if name == "remove_honeycomb_cell":
                return self._text(self.app.cells.remove(args["name"]))
            if name == "vault_store":
                return self._text(self.app.vault.remember(args["key"], args.get("value", "")))
            if name == "vault_recall":
                key = (args.get("key") or "").strip()
                if not key:
                    return self._text({"keys": self.app.vault.list_memory(200)})
                found = self.app.vault.recall(key)
                if found is None:
                    return self._text({"key": key, "found": False}, is_error=True)
                return self._text(found)
            if name == "plan_steps_ahead":
                from .router import build_plan
                goal = args.get("goal") or "10 steps ahead"
                steps = build_plan(self.app, goal)
                return self._text(self.app.vault.save_plan(goal, steps))
            if name == "geodesic_calculator":
                mode = args.get("mode", "wgs84")
                kwargs = {k: v for k, v in args.items() if k != "mode"}
                return self._text(geodesic_calculator(mode, **kwargs))
            if name == "execute_prompt":
                payload = self.app.router.route(args.get("prompt", ""))
                return self._text(payload, is_error=not payload.get("ok"))
            if name == "chat_history":
                limit = int(args.get("limit", 20))
                return self._text({"rows": self.app.vault.recent_chat(limit),
                                   "total": self.app.vault.chat_count()})
            raise McpError(-32602, "unknown tool: {}".format(name))
        except McpError:
            raise
        except KeyError as exc:
            return self._text({"error": "missing required argument: {}".format(exc)}, True)
        except (ScanError, AuditError, GeodesicError, ValueError, OSError) as exc:
            return self._text({"error": str(exc), "error_type": type(exc).__name__}, True)
