#!/usr/bin/env python3
# PURPOSE: Operator script that runs check checkpoints for honeycomb.
"""Run one checkpoint per cell. A cell with no working checkpoint does not vote.

Rule this file enforces:

    A cell may vote only if it has a written validation checkpoint: its own
    pass or fail test of its own work. A cell with no checkpoint is not
    operational, and its vote is not counted.

The file is config/checkpoints.json. Each row names a cell, what it owns, the
checkpoint, the pass condition and the state (live or declared).

A fake green must be impossible:
  * a row marked live with no checkpoint fails
  * a checkpoint that points at a missing file fails
  * a checkpoint whose command does not exist fails, it never passes
  * a command that runs and returns a non-zero code fails
  * a timeout fails

Exit 0 when every live row passed. Exit 1 when any live row failed.

Standard library only.

Usage:
    python3 scripts/check_checkpoints.py [--config config/checkpoints.json]
                                         [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional

EXIT_OK = 0
EXIT_RED = 1
EXIT_UNREADABLE = 2

LIVE = "live"
DECLARED = "declared"
STATES = (LIVE, DECLARED)
KINDS = ("command", "file")
DEFAULT_TIMEOUT = 180

# Two causes, two codes. Never confuse them again.
NOT_IN_CHECKOUT = "not_in_checkout"   # the repo has it, this workspace does not
MISSING_IN_REPO = "missing_in_repo"   # the repo does not have it at all
MANIFEST = "config/repo_files.txt"

PATH_RE = re.compile(r"[A-Za-z0-9_./-]+\.(?:py|json|md|yml|yaml|sh|txt|toml)")
MODULE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)")


def load_manifest(root: str) -> Optional[set]:
    """The paths the repo really holds. None when there is no list."""
    path = os.path.join(root, MANIFEST)
    if not os.path.exists(path):
        return None
    paths = set()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                clean = line.strip()
                if clean and not clean.startswith("#"):
                    paths.add(clean)
    except OSError:
        return None
    return paths


def referenced_paths(cmd: str) -> List[str]:
    """Every file a command names, including module names."""
    paths: List[str] = []
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return paths
    for token in tokens:
        found = PATH_RE.findall(token)
        paths.extend(found)
        if not found and not token.startswith("-"):
            module = MODULE_RE.match(token)
            if module:
                paths.append(module.group(1).replace(".", "/") + ".py")
    return paths


def missing_code(path: str, root: str, manifest: Optional[set]) -> Optional[str]:
    """None when the path is here. A code when it is not."""
    if os.path.exists(os.path.join(root, path)):
        return None
    if manifest is None:
        return "missing_file"
    return NOT_IN_CHECKOUT if path in manifest else MISSING_IN_REPO


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("checkpoints"), list):
        raise ValueError("the file needs a 'checkpoints' list")
    return data


def _first_word_ok(cmd: str, root: str) -> Optional[str]:
    """A command must exist. A missing command is a failure, never a pass."""
    try:
        parts = shlex.split(cmd)
    except ValueError:
        return "bad_command"
    if not parts:
        return "empty_command"
    binary = parts[0]
    if os.sep in binary or binary.startswith("."):
        candidate = os.path.join(root, binary)
        return None if os.path.exists(candidate) else "no_command"
    return None if shutil.which(binary) else "no_command"


def run_row(
    row: Dict[str, Any],
    root: str,
    timeout: int = DEFAULT_TIMEOUT,
    manifest: Optional[set] = None,
) -> Dict[str, Any]:
    """Run one row. Returns a result dict with ok True, False or None."""
    if manifest is None:
        manifest = load_manifest(root)
    cell = str(row.get("cell") or "").strip()
    state = str(row.get("state") or "").strip().lower()
    result: Dict[str, Any] = {"cell": cell, "state": state, "ok": None, "code": "", "detail": ""}

    if not cell:
        result.update(ok=False, code="bad_row", detail="no cell name")
        return result
    if state not in STATES:
        result.update(ok=False, code="bad_state", detail="state is live or declared")
        return result
    if state == DECLARED:
        result.update(ok=None, code="declared", detail="declared cells do not vote")
        return result

    checkpoint = row.get("checkpoint")
    if not isinstance(checkpoint, dict) or not checkpoint:
        result.update(ok=False, code="no_checkpoint")
        return result

    kind = str(checkpoint.get("kind") or "").strip().lower()
    if kind not in KINDS:
        result.update(ok=False, code="bad_kind", detail="kind is command or file")
        return result

    if kind == "file":
        target = str(checkpoint.get("path") or "").strip()
        if not target:
            result.update(ok=False, code="no_path")
            return result
        code = missing_code(target, root, manifest)
        result.update(ok=code is None, code=code or "ok", detail=target)
        return result

    cmd = str(checkpoint.get("cmd") or "").strip()
    missing = _first_word_ok(cmd, root)
    if missing:
        result.update(ok=False, code=missing, detail=cmd)
        return result

    for path in referenced_paths(cmd):
        code = missing_code(path, root, manifest)
        if code is not None:
            result.update(ok=False, code=code, detail=path)
            return result

    expected = checkpoint.get("exit")
    expected = 0 if expected is None else int(expected)
    contains = checkpoint.get("stdout_contains")

    try:
        finished = subprocess.run(
            shlex.split(cmd),
            cwd=root,
            capture_output=True,
            timeout=timeout,
            text=True,
        )
    except FileNotFoundError:
        result.update(ok=False, code="no_command", detail=cmd)
        return result
    except subprocess.TimeoutExpired:
        result.update(ok=False, code="timeout", detail=cmd)
        return result
    except OSError as error:
        result.update(ok=False, code="cannot_run", detail=str(error)[:200])
        return result

    if finished.returncode != expected:
        tail = (finished.stderr or finished.stdout or "").strip().splitlines()[-1:]
        result.update(
            ok=False,
            code="bad_exit",
            detail="exit {} wanted {}{}".format(
                finished.returncode, expected, (" | " + tail[0][:200]) if tail else ""
            ),
        )
        return result

    if contains:
        blob = (finished.stdout or "") + (finished.stderr or "")
        if str(contains) not in blob:
            result.update(ok=False, code="missing_output", detail=str(contains))
            return result

    result.update(ok=True, code="ok", detail=cmd)
    return result


def run_all(config: Dict[str, Any], root: str, timeout: int = DEFAULT_TIMEOUT) -> List[Dict[str, Any]]:
    manifest = load_manifest(root)
    return [run_row(row, root, timeout, manifest) for row in config.get("checkpoints", [])]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run one checkpoint per cell.")
    parser.add_argument("--config", default="config/checkpoints.json")
    parser.add_argument("--root", default=".")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    path = args.config if os.path.isabs(args.config) else os.path.join(root, args.config)

    try:
        config = load_config(path)
    except (OSError, ValueError) as error:
        print("FAIL cannot read {}: {}".format(path, error))
        return EXIT_UNREADABLE

    results = run_all(config, root, args.timeout)
    live = [r for r in results if r["state"] == LIVE]
    failed = [r for r in live if r["ok"] is not True]
    voters = [r["cell"] for r in live if r["ok"] is True]

    if args.json:
        print(json.dumps({"voters": voters, "failed": failed, "rows": results}, indent=2))
    else:
        for row in results:
            if row["state"] == DECLARED:
                print("skip {:<22} declared".format(row["cell"]))
            elif row["ok"] is True:
                print("ok   {:<22} {}".format(row["cell"], row["code"]))
            else:
                print("FAIL {:<22} {:<15} {}".format(row["cell"], row["code"], row["detail"]))
        print("")
        print("live rows: {}  passed: {}  failed: {}".format(len(live), len(voters), len(failed)))
        print("voters:   {}".format(", ".join(voters) if voters else "none"))
        if len(voters) < 4:
            print("WARN: {} voter(s) is a council of one or two. It proves the path, not a quorum.".format(len(voters)))

    return EXIT_RED if failed else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
