#!/usr/bin/env python3
"""Every rule names the test that holds it. No rule is allowed to be untested.

    python3 scripts/check_rules.py
    python3 scripts/check_rules.py --rules config/policy_rules.json

A rule is a sentence the system promises to keep. `config/policy_rules.json`
holds each one with the file and the test method that proves it. This checker
opens each named test file and looks for the named test method. If the method is
gone, the rule is untested, and the exit code says so.

Exit codes:

    0   every rule names a test that exists
    1   at least one rule has no test that exists
    2   the rules file cannot be read

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RULES = os.path.join(ROOT, "config", "policy_rules.json")


def load(path: str) -> List[Dict[str, Any]]:
    """Read the rules file. Raises ValueError when the shape is wrong."""
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list):
        raise ValueError("rules file needs a 'rules' list")
    return [r for r in rules if isinstance(r, dict)]


def test_exists(rule: Dict[str, Any], root: str = ROOT) -> bool:
    """Does the named test method appear in the named test file?"""
    path = str(rule.get("tested_by") or "").strip()
    method = str(rule.get("test") or "").strip()
    if not path or not method:
        return False
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return False
    try:
        with open(full, "r", encoding="utf-8") as handle:
            body = handle.read()
    except OSError:
        return False
    return ("def {}(".format(method) in body)


def check(rules: List[Dict[str, Any]], root: str = ROOT) -> List[Dict[str, Any]]:
    """Return one verdict per rule, in file order."""
    verdicts = []
    for rule in rules:
        verdicts.append({
            "id": str(rule.get("id") or ""),
            "rule": str(rule.get("rule") or ""),
            "tested_by": str(rule.get("tested_by") or ""),
            "test": str(rule.get("test") or ""),
            "ok": test_exists(rule, root),
        })
    return verdicts


def main(argv: Optional[List[str]] = None, root: str = ROOT) -> int:
    parser = argparse.ArgumentParser(description="every rule needs a test that exists")
    parser.add_argument("--rules", default=DEFAULT_RULES)
    args = parser.parse_args(argv)

    try:
        rules = load(args.rules)
    except (OSError, ValueError) as error:
        print("cannot read rules: {}".format(error))
        return 2

    verdicts = check(rules, root=root)
    untested = [v for v in verdicts if not v["ok"]]
    for verdict in verdicts:
        print("{:<7} {:<58} {}".format(
            "ok" if verdict["ok"] else "UNTESTED", verdict["id"],
            verdict["rule"][:70]))
    if untested:
        print("{} of {} rules have no test that exists".format(len(untested), len(verdicts)))
        return 1
    print("{} rules, every one names a test that exists".format(len(verdicts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
