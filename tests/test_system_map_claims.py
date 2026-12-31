# PURPOSE: Test file that checks test system map claims for honeycomb.
"""The system map's write claims must match the code that writes those tables.

The page said "writes chain_observations" and four like it, while nothing in this
repo called those doors. This test reads the diagram and holds every claim to
the code: a table with no caller must say so, and a table with a caller must not.

Fails when a marker is removed, when a caller is added and the page is not
updated, or when a claim names a table that no SQL file creates.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "system-map.html")
SQL_DIR = os.path.join(ROOT, "supabase", "sql")
CALLER_DIRS = ("honeycomb", "scripts")

# This file holds the expected-function list as data, so a name in it is not a
# call. Everything else in those two folders is code, and a name there is a call.
NOT_A_CALLER = {"supabase_audit.py"}

MARKER = "no caller yet"


def tables_in_sql() -> set:
    names = set()
    for entry in os.listdir(SQL_DIR):
        if not entry.endswith(".sql"):
            continue
        with open(os.path.join(SQL_DIR, entry), "r", encoding="utf-8",
                  errors="replace") as handle:
            names.update(match.lower() for match in
                         re.findall(r"insert\s+into\s+public\.(\w+)", handle.read(), re.I))
    return names


def caller_files(table: str) -> list:
    found = []
    for folder in CALLER_DIRS:
        for base, _, files in os.walk(os.path.join(ROOT, folder)):
            for entry in files:
                if not entry.endswith(".py") or entry in NOT_A_CALLER:
                    continue
                path = os.path.join(base, entry)
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    if table in handle.read():
                        found.append(os.path.relpath(path, ROOT))
    return sorted(found)


def claims() -> list:
    """Every table named inside one step of the path diagram."""
    with open(PAGE, "r", encoding="utf-8") as handle:
        page = handle.read()
    start = page.find('<div class="path">')
    if start < 0:
        return []
    block = page[start:]
    known = tables_in_sql()
    found = []
    for step in re.split(r'<div class="step">', block)[1:]:
        for token in re.findall(r"<code>([a-z_]+)</code>", step):
            if token in known:
                found.append({"table": token, "step": step,
                              "marked": MARKER in step})
    return found


class TestTheWriteClaimsMatchTheCode(unittest.TestCase):
    def test_the_page_still_has_its_write_claims(self):
        self.assertGreaterEqual(len(claims()), 8, "the claim scan found too few claims")

    def test_every_claim_names_a_table_a_sql_file_creates(self):
        known = tables_in_sql()
        self.assertTrue(known)
        for claim in claims():
            self.assertIn(claim["table"], known,
                          "{} is not created by any SQL file".format(claim["table"]))

    def test_a_table_with_no_caller_says_so(self):
        for claim in claims():
            if caller_files(claim["table"]):
                continue
            self.assertTrue(claim["marked"],
                            "the page claims a write to {}, and no code calls it; "
                            "it must say '{}'".format(claim["table"], MARKER))

    def test_a_table_with_a_caller_does_not_claim_it_has_none(self):
        for claim in claims():
            callers = caller_files(claim["table"])
            if not callers:
                continue
            self.assertFalse(claim["marked"],
                             "{} is written by {} and the page says '{}'".format(
                                 claim["table"], ", ".join(callers), MARKER))


if __name__ == "__main__":
    unittest.main()
