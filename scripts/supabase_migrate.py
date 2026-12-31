#!/usr/bin/env python3
# PURPOSE: Operator script that runs supabase migrate for honeycomb.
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
runner. Three runners:

    sqlite:     sqlite3, for tests
    postgres:// psql, when it is installed
    http:       the Supabase Management API, which needs no psql and no driver

The http runner reads two names from the environment, never a file:

    SUPABASE_ACCESS_TOKEN   a Supabase personal access token (the sbp_ kind)
    SUPABASE_PROJECT_REF    the project ref; when it is absent, the ref is read
                            from the host of SUPABASE_URL

A migration applied through the http runner writes its own row, so nobody has
to insert one by hand.

Usage:
    python3 scripts/supabase_migrate.py check  --dsn sqlite:/tmp/x.db
    python3 scripts/supabase_migrate.py apply  --dsn postgres://...
    python3 scripts/supabase_migrate.py apply  --dsn http: --only fee_ledger_door.sql
    python3 scripts/supabase_migrate.py record --dsn http: --only queue.sql
    python3 scripts/supabase_migrate.py check  --dsn http: --json

A file in NEVER_APPLY, such as the grants undo snapshot, is never applied and
is never called unapplied; check names it and skips it.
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

# Files that must never be applied by this tool. `grants_before.sql` is the
# grant list as it stood before a revoke: running it puts `anon` back on twelve
# writers. A person pastes one line back, for one function, when that is the
# decision. So check does not call it unapplied, and apply never runs it.
NEVER_APPLY = {
    "grants_before.sql": "an undo snapshot of grants; a person pastes one line back",
}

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


class HttpRunner:
    """Run SQL through the Supabase Management API. No psql, no driver.

    One POST per statement set. The API answers with the rows of a select and
    with an empty list for DDL. A refusal is raised with its status and its
    body, and never with the token.
    """

    def __init__(self, project_ref: str, token: str, timeout: float = 60.0,
                 opener: Any = None) -> None:
        self.project_ref = project_ref
        self.token = token
        self.timeout = timeout
        self.opener = opener
        self.url = ("https://api.supabase.com/v1/projects/{}/database/query"
                    .format(project_ref))

    def _post(self, sql: str) -> str:
        import json as _json
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            self.url, data=_json.dumps({"query": sql}).encode("utf-8"), method="POST")
        request.add_header("authorization", "Bearer " + self.token)
        request.add_header("content-type", "application/json")
        open_it = self.opener or urllib.request.urlopen
        try:
            with open_it(request, timeout=self.timeout) as reply:
                return reply.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            body = (error.read() or b"").decode("utf-8", "replace")[:300]
            raise RuntimeError("http_{}: {}".format(error.code, body)) from None
        except Exception as error:  # noqa: BLE001 - no answer is no answer
            raise RuntimeError("http_unreachable: {}".format(error)) from None

    def query(self, sql: str) -> List[Dict[str, Any]]:
        body = self._post(sql)
        try:
            rows = json.loads(body or "[]")
        except ValueError:
            return []
        return rows if isinstance(rows, list) else []

    def execute(self, sql: str) -> None:
        self._post(sql)


def project_ref(env: Optional[Dict[str, str]] = None) -> str:
    """The project ref, from its own name or from the host of SUPABASE_URL."""
    source = env if env is not None else os.environ
    ref = str(source.get("SUPABASE_PROJECT_REF") or "").strip()
    if ref:
        return ref
    url = str(source.get("SUPABASE_URL") or source.get("NEXT_PUBLIC_SUPABASE_URL") or "")
    host = url.split("//")[-1].split("/")[0]
    if host.endswith(".supabase.co"):
        return host.split(".")[0]
    return ""


def access_token(env: Optional[Dict[str, str]] = None) -> Tuple[str, str]:
    """The first management token name that holds a value, and that name."""
    source = env if env is not None else os.environ
    for name in ("SUPABASE_ACCESS_TOKEN", "SUPABASE_MANAGEMENT_TOKEN"):
        value = str(source.get(name) or "").strip()
        if value:
            return name, value
    return "", ""


def _plain(sql: str) -> str:
    """sqlite has no schemas. Drop the public. prefix and the supabase words."""
    sql = re.sub(r"\bpublic\.", "", sql)
    sql = re.sub(r"\btimestamptz\b", "text", sql)
    sql = re.sub(r"^\s*(revoke|grant|alter .* row level security).*$", "", sql, flags=re.M | re.I)
    return sql


def runner_from(dsn: Optional[str], env: Optional[Dict[str, str]] = None) -> Any:
    if not dsn:
        return SqliteRunner()
    if dsn.startswith("sqlite:"):
        return SqliteRunner(dsn.split(":", 1)[1] or ":memory:")
    if dsn.startswith("postgres"):
        return PsqlRunner(dsn)
    if dsn.startswith("http:") or dsn.startswith("https:") or dsn.startswith("supabase:"):
        name, token = access_token(env)
        ref = project_ref(env)
        if not token:
            raise RuntimeError(
                "no_management_token: set SUPABASE_ACCESS_TOKEN to a Supabase "
                "personal access token, or use --dsn postgres:// with psql")
        if not ref:
            raise RuntimeError(
                "no_project_ref: set SUPABASE_PROJECT_REF, or SUPABASE_URL so the "
                "ref can be read from its host")
        return HttpRunner(ref, token)
    raise ValueError("dsn must start with sqlite:, postgres, http: or supabase:")


def applied_rows(runner: Any) -> Dict[str, str]:
    """name -> sha256. A missing table is a failure, not an empty set."""
    try:
        rows = runner.query("select name, sha256 from public.{}".format(TABLE))
    except Exception as error:  # noqa: BLE001 - the message is the finding
        raise RuntimeError("no_migration_table: {}".format(error))
    return {str(row["name"]): str(row["sha256"]) for row in rows if "name" in row}


def check(runner: Any, directory: str = SQL_DIR) -> Dict[str, Any]:
    every = migrations(directory)
    held_back = [f["name"] for f in every if f["name"] in NEVER_APPLY]
    files = [f for f in every if f["name"] not in NEVER_APPLY]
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
        "never_apply": held_back,
        "ok": not unapplied and not drifted,
    }


def apply(runner: Any, directory: str = SQL_DIR, log: Any = None,
          by: str = "cell-supabase", only: Optional[str] = None) -> Dict[str, Any]:
    """Apply the unapplied files in name order. A drift stops everything.

    `only` names one file. It exists because a tree can hold a file that must
    never be run by a blanket apply, such as an undo snapshot of grants.
    """
    state = check(runner, directory)
    if state["drifted"]:
        return {"ok": False, "code": "drift", "drifted": state["drifted"], "applied_now": []}

    wanted = [entry for entry in migrations(directory)
              if (not only or entry["name"] == only)
              and entry["name"] not in NEVER_APPLY]
    if only and only in NEVER_APPLY:
        return {"ok": False, "code": "never_apply", "applied_now": [], "only": only}
    if only and not wanted:
        return {"ok": False, "code": "no_such_file", "applied_now": [], "only": only}

    done: List[str] = []
    for entry in wanted:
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

    if only:
        # The answer is about the named file, not about the other files that
        # may still be unapplied in this tree.
        state = check(runner, directory)
        state["ok"] = only in applied_rows(runner) and not state["drifted"]
        state["only"] = only
        state["applied_now"] = done
        state["count"] = len(done)
        return state
    return {"ok": True, "code": "ok", "applied_now": done, "count": len(done)}


def record(runner: Any, directory: str = SQL_DIR, log: Any = None,
           by: str = "cell-supabase", only: Optional[str] = None) -> Dict[str, Any]:
    """Write the row for a file that is live but never got one.

    It runs no SQL, and it says so in applied_by: the row says when the record
    was made, not when the file reached the database. That keeps the record
    honest when a file was applied by a person through the SQL editor.
    """
    known = applied_rows(runner)
    wanted = [entry for entry in migrations(directory)
              if not only or entry["name"] == only]
    if only and only in NEVER_APPLY:
        return {"ok": False, "code": "never_apply", "recorded": [], "skipped": [only]}
    if only and not wanted:
        return {"ok": False, "code": "no_such_file", "recorded": [], "skipped": []}

    done: List[str] = []
    skipped: List[str] = []
    for entry in wanted:
        if entry["name"] in NEVER_APPLY or entry["name"] in known:
            skipped.append(entry["name"])
            continue
        statement = (
            "insert into public.{table} (name, sha256, applied_by) "
            "values ('{name}', '{hash}', '{by}')".format(
                table=TABLE, name=entry["name"], hash=entry["sha256"],
                by=by + " (record only: not run by this command)")
        )
        runner.execute(statement)
        done.append(entry["name"])
        if log is not None:
            log.log("recorded " + entry["name"], rule_id="supabase.migrate",
                    kind="build", context={"name": entry["name"], "sha256": entry["sha256"],
                                           "recorded_by": by})

    state = check(runner, directory)
    state["recorded"] = done
    state["skipped"] = skipped
    if only:
        state["ok"] = only in applied_rows(runner)
    return state


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check, apply or record the SQL files.")
    parser.add_argument("mode", choices=("check", "apply", "record"))
    parser.add_argument("--dsn", default=None)
    parser.add_argument("--dir", default=SQL_DIR)
    parser.add_argument("--only", default="", help="apply one file by name")
    parser.add_argument("--by", default="cell-supabase", help="the applied_by value")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        runner = runner_from(args.dsn)
    except (ValueError, OSError, RuntimeError) as error:
        print("FAIL {}".format(error))
        return EXIT_UNUSABLE

    try:
        if args.mode == "check":
            state = check(runner, args.dir)
        elif args.mode == "record":
            state = record(runner, args.dir, by=args.by, only=args.only or None)
        else:
            state = apply(runner, args.dir, by=args.by, only=args.only or None)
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
            for name in state.get("never_apply", []):
                print("skip never-apply {}".format(name))
            if state["ok"]:
                print("every file is applied and unchanged")
        elif args.mode == "record":
            if not state["ok"]:
                print("FAIL {}".format(state["code"]))
            print("recorded now: {}".format(len(state["recorded"])))
            for name in state["recorded"]:
                print("recorded    {}".format(name))
            for name in state["skipped"]:
                print("skipped     {}".format(name))
        else:
            if not state["ok"]:
                print("FAIL {}".format(state["code"]))
                for row in state.get("drifted", []):
                    print("  drifted {}".format(row["name"]))
            else:
                print("applied now: {}".format(len(state["applied_now"])))
                for name in state["applied_now"]:
                    print("applied     {}".format(name))

    return EXIT_OK if state["ok"] else EXIT_RED


if __name__ == "__main__":
    sys.exit(main())
