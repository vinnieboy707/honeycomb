# PURPOSE: CELL MAINT — the reader for the log. A log nobody reads is a decoration.
"""CELL MAINT — the reader for the log. A log nobody reads is a decoration.

One job:

    check(failing_only=True) -> list of failures, grouped

Each item is plain: which cell, what failed, the command to rebuild it, and how
many times it happened in the window. No score, no summary sentence, no number
that is not counted from rows.

Run it by hand, or from a loop:

    python -m honeycomb.maintenance check
    python -m honeycomb.maintenance check --window-hours 24 --limit 500 --json

Exit code 0 means no failure in the window. Exit code 1 means a failure, or a
log that cannot be read. A log that cannot be read is not a quiet day: it is a
red line, and this command treats it as one.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

from honeycomb.cell_log import CellLog, LogRefused, SqliteBackend, SupabaseLogBackend

__all__ = ["check", "main"]

CHECK_CELL = "CELL MAINT"


def _since_iso(window_hours: Optional[float]) -> Optional[str]:
    if window_hours is None:
        return None
    moment = time.time() - float(window_hours) * 3600.0
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))


def _backend_from_env() -> Any:
    supabase = SupabaseLogBackend()
    if supabase.configured():
        return supabase
    path = os.environ.get("HONEYCOMB_CELL_LOG_DB") or "vault_store.db"
    if not os.path.exists(path):
        raise LogRefused("no_log_table", path)
    return SqliteBackend(path)


def _token_from_env(cell: str) -> Optional[str]:
    key = "HONEYCOMB_TOKEN_" + "".join(
        character if character.isalnum() else "_" for character in cell.upper()
    ).strip("_")
    return os.environ.get(key) or None


def _what_failed(row: Dict[str, Any]) -> str:
    error_type = str(row.get("error_type") or "").strip()
    message = str(row.get("message") or "").strip().replace("\n", " ")
    if error_type:
        return "{}: {}".format(error_type, message[:160]) if message else error_type
    return message[:200] or "(no message)"


def _command_for(row: Dict[str, Any]) -> str:
    command = str(row.get("command") or "").strip()
    if command:
        return command
    repro = row.get("repro")
    if isinstance(repro, dict):
        return str(repro.get("command") or "").strip()
    return ""


def check(failing_only: bool = True, limit: int = 200,
          window_hours: Optional[float] = None,
          backend: Optional[Any] = None,
          since: Optional[str] = None) -> List[Dict[str, Any]]:
    """Read the last rows and group the failures. One item per cell and trace."""
    reader = backend if backend is not None else _backend_from_env()
    moment = since if since is not None else _since_iso(window_hours)

    if isinstance(reader, SupabaseLogBackend):
        token = _token_from_env(CHECK_CELL)
        if not token:
            raise LogRefused("no_token", CHECK_CELL)
        rows = reader.recent(limit=limit, failing_only=failing_only, since=moment,
                             cell=CHECK_CELL, token=token)
    else:
        rows = reader.recent(limit=limit, failing_only=failing_only, since=moment)

    groups: Dict[Any, Dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("source_cell") or ""), str(row.get("trace_id") or ""))
        item = groups.get(key)
        if item is None:
            item = {
                "cell": key[0],
                "trace_id": key[1],
                "what_failed": _what_failed(row),
                "command": _command_for(row),
                "count": 0,
                "first_seen": row.get("ts"),
                "last_seen": row.get("ts"),
            }
            groups[key] = item
        item["count"] += 1
        stamp = str(row.get("ts") or "")
        if stamp and stamp < str(item["first_seen"] or ""):
            item["first_seen"] = stamp
        if stamp and stamp > str(item["last_seen"] or ""):
            item["last_seen"] = stamp
            item["what_failed"] = _what_failed(row)
            item["command"] = _command_for(row) or item["command"]

    items = list(groups.values())
    items.sort(key=lambda item: (-item["count"], str(item["last_seen"] or "")), reverse=False)
    return items


def _print(items: List[Dict[str, Any]], as_json: bool) -> None:
    if as_json:
        print(json.dumps(items, indent=2, sort_keys=True))
        return
    if not items:
        print("no failures in the window")
        return
    for item in items:
        print("cell:    {}".format(item["cell"]))
        print("failed:  {}".format(item["what_failed"]))
        print("trace:   {}".format(item["trace_id"] or "(none)"))
        print("rebuild: {}".format(item["command"] or "(no command recorded)"))
        print("seen:    {} time(s), last {}".format(item["count"], item["last_seen"]))
        print("")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m honeycomb.maintenance",
        description="Read the cell log. Exit 0 when clean, 1 when not.",
    )
    parser.add_argument("command", choices=["check"])
    parser.add_argument("--limit", type=int, default=200,
                        help="how many recent rows to read (default 200)")
    parser.add_argument("--window-hours", type=float, default=None,
                        help="only rows newer than this many hours")
    parser.add_argument("--all", action="store_true",
                        help="read every row, not only the failing ones")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)

    try:
        items = check(failing_only=not args.all, limit=args.limit,
                      window_hours=args.window_hours)
    except LogRefused as error:
        print("cannot read the log: code={}{}".format(
            error.code, " path=" + error.detail if error.detail else ""))
        return 1

    _print(items, args.json)
    return 0 if not items else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
