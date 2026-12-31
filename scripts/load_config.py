#!/usr/bin/env python3
# PURPOSE: Operator script that runs load config for honeycomb.
"""CELL GITHUB — load the queue and the cells into the database.

The database is the record. GitHub is a mirror, and a mirror is optional.

    payload   read config/queue/*.json and config/council/*.json and write one
              minified JSON file per table, ready for the gated function.

    load      read the files, call the gated function through a runner, then
              read the table back and compare. Exit 1 when a count differs.

    verify    read the table back and compare the row_hash of every row with
              the hash this tool computes from the file. Exit 1 on a mismatch.

The token is read from an environment variable and never written to a file.
The row_hash is sha256 of the canonical JSON of the row: sorted keys, no
spaces. A reader can recompute it and see the row arrived whole.

Standard library only. No signing, no sending of value.

Usage:
    export CELL_TOKEN=...            # the throwaway test token; not a secret
    python3 scripts/load_config.py payload
    python3 scripts/load_config.py load  --dsn postgres://...
    python3 scripts/load_config.py verify --dsn postgres://...
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE_DIR = os.path.join(ROOT, "config", "queue")
COUNCIL_DIR = os.path.join(ROOT, "config", "council")
PAYLOAD_DIR = os.path.join(ROOT, "config", "payload")

CELL = "CELL SUPABASE"
TOKEN_ENV = "CELL_TOKEN"

EXIT_OK = 0
EXIT_RED = 1
EXIT_UNUSABLE = 2

QUEUE_AREA = {"governance", "data", "chains", "ops"}


def canon(row: Dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def row_hash(row: Dict[str, Any]) -> str:
    return hashlib.sha256(canon(row).encode("utf-8")).hexdigest()


def load_queue() -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for path in sorted(glob.glob(os.path.join(QUEUE_DIR, "*.json"))):
        name = os.path.basename(path)
        if name.startswith("prose"):
            continue
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        area = data.get("group")
        if area not in QUEUE_AREA:
            raise ValueError("{} has no known area".format(name))
        for row in data.get("rows", []):
            rows.append(
                {
                    "id": row["id"],
                    "title": row["ask"],
                    "owner_cell": row["cell"].strip("`"),
                    "state": row["state"].strip("`"),
                    "next_action": row["next"],
                    "evidence": row["evidence"],
                    "area": area,
                }
            )
    rows.sort(key=lambda row: int(row["id"].split("-")[1]))
    return rows


def load_cells() -> List[Dict[str, Any]]:
    cells: List[Dict[str, Any]] = []
    for path in sorted(glob.glob(os.path.join(COUNCIL_DIR, "*.json"))):
        if os.path.basename(path) in ("tiers.json", "voters.json", "research.json",
                                      "governance.json", "chains.json", "chains_2.json",
                                      "extra.json"):
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if "cells" not in data:
                continue
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        for cell in data.get("cells", []):
            cells.append(
                {
                    "cell": cell["cell"],
                    "tier": cell.get("tier") or "parked",
                    "chain": cell.get("chain") or "",
                    "role": cell.get("role") or "",
                    "title": cell.get("cell", ""),
                    "owns": cell.get("job") or "",
                    "state": cell.get("status") or "",
                    "checkpoint": cell.get("test_command") or "",
                    "votable": bool(cell.get("votable")),
                    "can_sign": bool(cell.get("can_sign")),
                }
            )
    cells.sort(key=lambda cell: cell["cell"])
    return cells


def with_hash(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for row in rows:
        row["row_hash"] = row_hash(row)
    return rows


def write_payloads() -> Dict[str, str]:
    os.makedirs(PAYLOAD_DIR, exist_ok=True)
    written: Dict[str, str] = {}
    for name, rows in (("queue", with_hash(load_queue())), ("cells", with_hash(load_cells()))):
        path = os.path.join(PAYLOAD_DIR, name + ".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(rows, handle, separators=(",", ":"), ensure_ascii=False)
        written[os.path.relpath(path, ROOT)] = "{} rows, {} bytes".format(
            len(rows), os.path.getsize(path)
        )
    return written


def require_token(env: Optional[Dict[str, str]] = None) -> Optional[str]:
    source = os.environ if env is None else env
    token = (source.get(TOKEN_ENV) or "").strip()
    return token or None


def sql_literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def load(runner: Any, token: str) -> Dict[str, Any]:
    queue = with_hash(load_queue())
    cells = with_hash(load_cells())
    result: Dict[str, Any] = {"queue": len(queue), "cells": len(cells), "steps": []}

    answer = runner.query(
        "select public.queue_load({}, {}, {}::jsonb) as out".format(
            sql_literal(CELL), sql_literal(token), sql_literal(json.dumps(queue, separators=(",", ":"), ensure_ascii=False))
        )
    )
    result["steps"].append({"table": "queue_rows", "answer": answer[0]["out"] if answer else None})
    answer = runner.query(
        "select public.council_load({}, {}, {}::jsonb) as out".format(
            sql_literal(CELL), sql_literal(token), sql_literal(json.dumps(cells, separators=(",", ":"), ensure_ascii=False))
        )
    )
    result["steps"].append({"table": "council_cells", "answer": answer[0]["out"] if answer else None})

    counts = runner.query(
        "select (select count(*) from public.queue_rows) as queue_rows,"
        " (select count(*) from public.council_cells) as council_cells"
    )
    result["table_counts"] = counts[0] if counts else {}
    result["ok"] = (
        int(result["table_counts"].get("queue_rows", -1)) == len(queue)
        and int(result["table_counts"].get("council_cells", -1)) == len(cells)
    )
    return result


def verify(runner: Any) -> Dict[str, Any]:
    queue_rows = runner.query(
        "select id, row_hash from public.queue_rows order by id"
    )
    cell_rows = runner.query("select cell, row_hash from public.council_cells order by cell")
    want_queue = {row["id"]: row["row_hash"] for row in with_hash(load_queue())}
    want_cells = {row["cell"]: row["row_hash"] for row in with_hash(load_cells())}
    bad: List[Dict[str, str]] = []
    for row in queue_rows:
        if want_queue.get(row["id"]) != row["row_hash"]:
            bad.append({"id": row["id"], "table": "queue_rows"})
    for row in cell_rows:
        if want_cells.get(row["cell"]) != row["row_hash"]:
            bad.append({"id": row["cell"], "table": "council_cells"})
    return {
        "queue_rows": len(queue_rows),
        "council_cells": len(cell_rows),
        "want_queue": len(want_queue),
        "want_cells": len(want_cells),
        "bad": bad,
        "ok": not bad and len(queue_rows) == len(want_queue) and len(cell_rows) == len(want_cells),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Load the config into the database.")
    parser.add_argument("job", choices=("payload", "load", "verify"))
    parser.add_argument("--dsn", default=None)
    args = parser.parse_args(argv)

    if args.job == "payload":
        for path, note in write_payloads().items():
            print("{:<28} {}".format(path, note))
        return EXIT_OK

    token = require_token()
    if token is None:
        print("FAIL no token. Set {} to the cell token. It is read from the environment only.".format(TOKEN_ENV))
        return EXIT_UNUSABLE

    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from supabase_migrate import runner_from  # noqa: PLC0415
        runner = runner_from(args.dsn)
    except (ImportError, ValueError, OSError) as error:
        print("FAIL {}".format(error))
        return EXIT_UNUSABLE

    try:
        if args.job == "load":
            result = load(runner, token)
            print(json.dumps(result, indent=2))
            return EXIT_OK if result["ok"] else EXIT_RED
        result = verify(runner)
        print(json.dumps(result, indent=2))
        return EXIT_OK if result["ok"] else EXIT_RED
    except Exception as error:  # noqa: BLE001 - the message is the finding
        print("FAIL {}".format(error))
        return EXIT_RED


if __name__ == "__main__":
    sys.exit(main())
