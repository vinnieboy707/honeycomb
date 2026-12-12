#!/usr/bin/env python3
"""CELL SUPABASE — the migration record. Which files has this database got?

Two modes:

    check   read public.schema_migrations and the files on disk.
            exit 1 when a file is unapplied, or when its hash changed after
            it was applied.

    apply   apply the unapplied files in name order, one row each, one
            cell_log row each. A changed hash is a hard stop: the tool
            refuses to apply anything and says which file drifted.

The rule: a file is applied once. The row holds the sha256 of the bytes that
were applied. If the bytes change later, that is a finding for a person, not
a reason to run the file again.

Standard library only. No Postgres driver: the tool runs SQL through a
runner. `sqlite:` runs sqlite3 for tests. `postgres://` runs `psql` when it
is installed, and says so plainly when it is not.

Usage:
    python3 scripts/supabase_migrate.py check  --dsn sqlite:/tmp/x.db
    python3 scripts/supabase_migrate.py apply  --dsn postgres://...
    python3 scripts/supabase_migrate.py check  --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

SQL_DIR = "supabase/sql"
TABLE = "schema_migrations"
EXIT_OK = 0
EXIT_RED = 1
EXIT_UNUSABLE = 2


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def migrations(directory: str = SQL_DIR) -> List[Dict[str, str]]:
    """Every .sql file, in name order, with the hash of its bytes today."""
    found: List[Dict[str, str]] = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".sql"):
            continue
        path = os.path.join(directory, name)
        found.append({"name": name, "sha256": sha256_file(path), "path": path})
    return found


class SqliteRunner:
    """A local stand-in. Same shape, no Postgres."""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path

    def query(self, sql: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(_plain(sql)).fetchall()]

    def execute(self, sql: str) -> None:
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.executescript(_plain(sql))


class PsqlRunner:
    """The real one. Needs psql on the path."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _run(self, sql: str) -> str:
        finished = subprocess.run(
            ["psql", self.dsn, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if finished.returncode != 0:
            raise RuntimeError((finished.stderr or "psql failed").strip()[:400])
        return finished.stdout

    def query(self, sql: str) -> List[Dict[str, Any]]:
        text = self._run("select coalesce(json_agg(t), '[]'::json) from ({}) t".format(sql))
        try:
            return json.loads(text.strip() or "[]")
        except ValueError:
            return []

    def execute(self, sql: str) -> None:
        self._run(sql)


def _plain(sql: str) -> str:
    """sqlite has no schemas. Drop the public. prefix and the supabase words."""
    sql = re.sub(r"\bpublic\.", "", sql)
    sql = re.sub(r"\btimestamptz\b", "text", sql)
    sql = re.sub(r"^\s*(revoke|grant|alter .* row level security).*$", "", sql, flags=re.M | re.I)
    return sql


def runner_from(dsn: Optional[str]) -> Any:
    if not dsn:
        return SqliteRunner()
    if dsn.startswith("sqlite:"):
        return SqliteRunner(dsn.split(":", 1)[1] or ":memory:")
    if dsn.startswith("postgres"):
        return PsqlRunner(dsn)
    raise ValueError("dsn must start with sqlite: or postgres")


def applied_rows(runner: Any) -> Dict[str, str]:
    """name -> sha256. A missing table is a failure, not an empty set."""
    try:
        rows = runner.query("select name, sha256 from public.{}".format(TABLE))
    except Exception as error:  # noqa: BLE001 - the message is the finding
        raise RuntimeError("no_migration_table: {}".format(error))
    return {str(row["name"]): str(row["sha256"]) for row in rows if "name" in row}


def check(runner: Any, directory: str = SQL_DIR) -> Dict[str, Any]:
    files = migrations(directory)
    applied = applied_rows(runner)
    unapplied = [f["name"] for f in files if f["name"] not in applied]
    drifted = [
        {"name": f["name"], "applied": applied[f["name"]], "on_disk": f["sha256"]}
        for f in files
        if f["name"] in applied and applied[f["name"]] != f["sha256"]
    ]
    extra = [name for name in applied if name not in {f["name"] for f in files}]
    return {
        "files": len(files),
        "applied": len(applied),
        "unapplied": unapplied,
        "drifted": drifted,
        "missing_from_disk": extra,
        "ok": not unapplied and not drifted,
    }


def apply(runner: Any, directory: str = SQL_DIR, log: Any = None, by: str = "cell-supabase") -> Dict[str, Any]:
    """Apply the unapplied files in name order. A drift stops everything."""
    state = check(runner, directory)
    if state["drifted"]:
        return {"ok": False, "code": "drift", "drifted": state["drifted"], "applied_now": []}

    done: List[str] = []
    for entry in migrations(directory):
        if entry["name"] in applied_rows(runner):
            continue
        with open(entry["path"], "r", encoding="utf-8") as handle:
            body = handle.read()
        runner.execute(body)
        runner.execute(
            "insert into public.{table} (name, sha256, applied_by) "
            "values ('{name}', '{hash}', '{by}')".format(
                table=TABLE, name=entry["name"], hash=entry["sha256"], by=by
            )
        )
        done.append(entry["name"])
        if log is not None:
            log.log(
                "applied " + entry["name"],
                rule_id="supabase.migrate",
                kind="build",
                context={"name": entry["name"], "sha256": entry["sha256"], "applied_by": by},
            )
    return {"ok": True, "code": "ok", "applied_now": done, "count": len(done)}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check or apply the SQL files.")
    parser.add_argument("mode", choices=("check", "apply"))
    parser.add_argument("--dsn", default=None)
    parser.add_argument("--dir", default=SQL_DIR)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        runner = runner_from(args.dsn)
    except (ValueError, OSError) as error:
        print("FAIL {}".format(error))
        return EXIT_UNUSABLE

    try:
        if args.mode == "check":
            state = check(runner, args.dir)
        else:
            state = apply(runner, args.dir)
    except RuntimeError as error:
        print("FAIL {}".format(error))
        return EXIT_RED

    if args.json:
        print(json.dumps(state, indent=2))
    else:
        if args.mode == "check":
            print("files: {}  applied: {}  unapplied: {}  drifted: {}".format(
                state["files"], state["applied"], len(state["unapplied"]), len(state["drifted"])))
            for name in state["unapplied"]:
                print("FAIL unapplied  {}".format(name))
            for row in state["drifted"]:
                print("FAIL drifted    {} applied={} on_disk={}".format(
                    row["name"], row["applied"][:12], row["on_disk"][:12]))
            if state["ok"]:
                print("every file is applied and unchanged")
        else:
            if not state["ok"]:
                print("FAIL {}".format(state["code"]))
                for row in state.get("drifted", []):
                    print("  drifted {}".format(row["name"]))
            else:
                print("applied now: {}".format(len(state["applied_now"])))

    return EXIT_OK if state["ok"] else EXIT_RED


if __name__ == "__main__":
    sys.exit(main())
