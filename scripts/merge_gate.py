#!/usr/bin/env python3
# PURPOSE: Operator script that runs merge gate for honeycomb.
"""THE MERGE GATE — only code that passes everything, and merges cleanly.

    python3 scripts/merge_gate.py                 check against main
    python3 scripts/merge_gate.py --target main   the same, named
    python3 scripts/merge_gate.py --json

Two questions, both answered by running something:

    1. does every check in the chain pass on this tree?
    2. does this tree merge into the target branch with no conflict?

A gate that answers yes to the first and never asks the second lets a clean
test run walk into a merge conflict. A gate that answers the second and not
the first lets a broken tree into main. So both are asked, and the exit code
is 0 only when both are yes.

The merge question is asked with `git merge-tree --write-tree`, which reads
the three trees and writes nothing into the working tree. No branch is moved,
nothing is committed, nothing is pushed.

Exit codes:

    0   every check passed and the merge is clean
    1   a check failed, the tree is dirty, or the merge conflicts
    2   the target branch does not exist, so the merge cannot be asked

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PASS = "PASS"
FAIL = "FAIL"

# The chain, in the order a failure is cheapest to read.
CHECKS = (
    ("syntax", [sys.executable, "-m", "compileall", "-q", "honeycomb", "scripts", "tests"]),
    ("tests", [sys.executable, "-X", "dev", "-W", "error", "-m", "unittest",
               "discover", "-s", "tests"]),
    ("docs match data", [sys.executable, "scripts/render_docs.py", "--check-stale"]),
    ("config files fit", [sys.executable, "scripts/render_docs.py", "check"]),
    ("queue rules", [sys.executable, "scripts/check_queue.py"]),
    ("governance rules", [sys.executable, "scripts/check_governance.py"]),
    ("checkpoints", [sys.executable, "scripts/check_checkpoints.py"]),
    ("database snapshot", [sys.executable, "scripts/supabase_audit.py",
                           "--snapshot", "config/supabase_audit.json"]),
    ("every rule has a test", [sys.executable, "scripts/check_rules.py"]),
    ("agent rules and tree", [sys.executable, "scripts/check_agent_rules.py"]),
    ("no secret in the tree", [sys.executable, "scripts/scan_secrets.py"]),
)


class Line:
    def __init__(self, key: str, status: str, detail: str = "") -> None:
        self.key = key
        self.status = status
        self.detail = detail

    def as_dict(self) -> Dict[str, str]:
        return {"key": self.key, "status": self.status, "detail": self.detail}


def run(args: List[str], cwd: str = ROOT, timeout: int = 600) -> Dict[str, Any]:
    finished = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                              timeout=timeout)
    blob = ((finished.stdout or "") + (finished.stderr or "")).strip().splitlines()
    return {"code": finished.returncode, "last": blob[-1] if blob else "",
            "output": (finished.stdout or "") + (finished.stderr or "")}


def check_lines(runner: Callable[..., Dict[str, Any]] = run) -> List[Line]:
    rows = []
    for name, argv in CHECKS:
        answer = runner(argv)
        rows.append(Line(name, PASS if answer["code"] == 0 else FAIL,
                         "exit {} | {}".format(answer["code"], answer["last"][:80])))
    return rows


def tree_line(runner: Callable[..., Dict[str, Any]] = run) -> Line:
    """A merge is about commits. A dirty tree is not a commit yet."""
    answer = runner(["git", "status", "--porcelain"])
    if answer["code"] != 0:
        return Line("tree is committed", FAIL, "git status failed")
    if answer["output"].strip():
        return Line("tree is committed", FAIL,
                    "the working tree has uncommitted changes")
    return Line("tree is committed", PASS, "no uncommitted change")


def merge_line(target: str = "main",
               runner: Callable[..., Dict[str, Any]] = run) -> Line:
    """Ask git whether this tree merges into the target, without moving it."""
    exists = runner(["git", "rev-parse", "--verify", "--quiet", target])
    if exists["code"] != 0:
        return Line("merges into " + target, FAIL,
                    "the branch {} does not exist here".format(target))
    answer = runner(["git", "merge-tree", "--write-tree", target, "HEAD"])
    if answer["code"] == 0:
        return Line("merges into " + target, PASS, "no conflict")
    first = answer["output"].strip().splitlines()
    return Line("merges into " + target, FAIL,
                (first[0] if first else "merge-tree failed")[:120])


def gate(target: str = "main",
         runner: Callable[..., Dict[str, Any]] = run) -> List[Line]:
    return check_lines(runner) + [tree_line(runner), merge_line(target, runner)]


def exit_code(rows: List[Line]) -> int:
    return 0 if rows and all(row.status == PASS for row in rows) else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="tests and a clean merge, or no")
    parser.add_argument("--target", default="main")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    rows = gate(args.target)
    code = exit_code(rows)
    if args.json:
        print(json.dumps({"target": args.target, "ok": code == 0,
                          "lines": [row.as_dict() for row in rows]}, indent=2))
        return code

    for row in rows:
        print("{:<5} {:<24} {}".format(row.status, row.key, row.detail))
    passed = sum(1 for row in rows if row.status == PASS)
    print("")
    print("{} of {} gates pass. exit {}.".format(passed, len(rows), code))
    return code


if __name__ == "__main__":
    sys.exit(main())
