#!/usr/bin/env python3
# PURPOSE: Operator script that runs check solana archive for honeycomb.
"""THE SOURCING CHECK — every Solana claim traces back to a URL and a fetch date.

Two rules, both read-only:

    1. every row in canon/solana/claims.md has a source URL and a fetch date
    2. every numbered source in canon/solana/00-index.md has a URL

A number with no URL is a number someone remembers, and a remembered number is
where an archive starts to drift.

Three forms of source cell are allowed:

    https://...          a URL, optionally followed by a note in parentheses
    same as A1           a reference, followed until it reaches a URL
    —                    no source, and only when the row says in words that the
                         source gives none ("no number given", "gives none")

The reference form is resolved, not trusted: it must reach a row that exists and
that carries a URL, and a loop is a finding. So "same as A1" is short, not an
escape. The em dash is the honest case — a page that states no number is a
finding about the page — and it cannot be used silently, because the row must
say so in words.

    python3 scripts/check_solana_archive.py                    check the archive
    python3 scripts/check_solana_archive.py --archive DIR      check another copy
    python3 scripts/check_solana_archive.py --json             machine output

Exit codes:

    0   every claim and every source traces to a URL
    1   at least one finding
    2   the archive could not be read at all

Nothing here writes, fetches, signs or sends. Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_ARCHIVE = os.path.join(ROOT, "canon", "solana")

# A claim row is `| A1 | claim | value | url | date |`.
CLAIM_ROW = re.compile(r"^\|\s*([A-Z][0-9]+)\s*\|(.*)\|\s*$")
# An index source row is `| 12 | name | url | fetched | one line |`.
INDEX_ROW = re.compile(r"^\|\s*([0-9]+)\s*\|(.*)\|\s*$")

URL = re.compile(r"^https?://\S+(?:\s+\(.+\))?$")
REFERENCE = re.compile(r"^same as ([A-Z][0-9]+)$", re.IGNORECASE)
DAY = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:\s|$)")

# The only cell value accepted in place of a URL or a date.
NONE = "\u2014"

# Words a row must carry before an empty source cell is allowed.
NO_SOURCE_PHRASES = (
    "gives none",
    "no number given",
    "no doc number is claimed",
)

CLAIMS_COLUMNS = 5
INDEX_COLUMNS = 5


def _cells(line: str) -> List[str]:
    """The cells of a table row, without the outer pipes."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_day(value: str) -> bool:
    """True for 2026-12-13 and for 2026-12-13 05:34:34 UTC, and for nothing else."""
    match = DAY.match(value)
    if not match:
        return False
    try:
        date(*(int(part) for part in match.groups()))
    except ValueError:
        return False
    return True


def _says_no_source(row: str) -> bool:
    lowered = row.lower()
    return any(phrase in lowered for phrase in NO_SOURCE_PHRASES)


def _read_claim_rows(path: str) -> Tuple[List[Tuple[int, List[str], str]],
                                          List[Dict[str, str]]]:
    """Every claim row as (line number, cells, raw line), plus shape findings."""
    rows: List[Tuple[int, List[str], str]] = []
    findings: List[Dict[str, str]] = []

    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not CLAIM_ROW.match(line.strip()):
                continue
            cells = _cells(line)
            if len(cells) != CLAIMS_COLUMNS:
                findings.append({
                    "code": "bad_row_shape",
                    "where": cells[0] or "(no id)",
                    "why": "a claim row needs {} cells, this one has {} (line {})"
                           .format(CLAIMS_COLUMNS, len(cells), number),
                })
                continue
            rows.append((number, cells, line))

    if not rows:
        findings.append({
            "code": "no_claim_rows",
            "where": os.path.basename(path),
            "why": "no claim rows were read, so nothing was checked",
        })
    return rows, findings


def _follow(claim_id: str,
            cells_by_id: Dict[str, List[str]],
            lines_by_id: Dict[str, str]) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, str]]]:
    """Follow `same as` until a real source cell.

    Returns (source, raw line of the row that holds it, finding).
    """
    seen: List[str] = []
    current = claim_id
    while True:
        source = cells_by_id[current][3]
        reference = REFERENCE.match(source)
        if not reference:
            return source, lines_by_id[current], None
        seen.append(current)
        target = reference.group(1).upper()
        if target in seen:
            return None, None, {
                "code": "claim_source_loop",
                "where": claim_id,
                "why": "the reference runs back to itself: {} -> {}"
                       .format(" -> ".join(seen), target),
            }
        if target not in cells_by_id:
            return None, None, {
                "code": "claim_source_unknown",
                "where": claim_id,
                "why": "'same as {}' names a claim that is not in this file".format(target),
            }
        current = target


def check_claims(path: str) -> List[Dict[str, str]]:
    """Rule 1: every claim row traces to a URL and has a fetch date."""
    rows, findings = _read_claim_rows(path)
    if not rows:
        return findings

    cells_by_id: Dict[str, List[str]] = {}
    lines_by_id: Dict[str, str] = {}
    numbers: Dict[str, int] = {}
    for number, cells, line in rows:
        claim_id = cells[0]
        if claim_id in cells_by_id:
            findings.append({
                "code": "duplicate_claim_id",
                "where": claim_id,
                "why": "the id is used on line {} and again on line {}"
                       .format(numbers[claim_id], number),
            })
            continue
        cells_by_id[claim_id] = cells
        lines_by_id[claim_id] = line
        numbers[claim_id] = number

    for claim_id, cells in cells_by_id.items():
        fetched = cells[4]
        source, source_line, problem = _follow(claim_id, cells_by_id, lines_by_id)
        if problem is not None:
            findings.append(problem)
            continue

        if source == NONE:
            # Allowed only when the row that holds the em dash says why.
            if not _says_no_source(source_line or ""):
                findings.append({
                    "code": "claim_without_url",
                    "where": claim_id,
                    "why": "no URL, and the row does not say the source gives none",
                })
            if fetched not in (NONE, "") and not _is_day(fetched):
                findings.append({
                    "code": "claim_bad_date",
                    "where": claim_id,
                    "why": "the fetch date is not a real YYYY-MM-DD date: {!r}"
                           .format(fetched[:40]),
                })
            continue

        if not source:
            findings.append({
                "code": "claim_without_url",
                "where": claim_id,
                "why": "the source cell is empty",
            })
        elif not URL.match(source):
            findings.append({
                "code": "claim_without_url",
                "where": claim_id,
                "why": "the source cell is not an http(s) URL: {!r}".format(source[:60]),
            })

        if not fetched:
            findings.append({
                "code": "claim_without_date",
                "where": claim_id,
                "why": "the fetch date cell is empty",
            })
        elif fetched == NONE:
            findings.append({
                "code": "claim_without_date",
                "where": claim_id,
                "why": "the claim has a source but no fetch date",
            })
        elif not _is_day(fetched):
            findings.append({
                "code": "claim_bad_date",
                "where": claim_id,
                "why": "the fetch date is not a real YYYY-MM-DD date: {!r}"
                       .format(fetched[:40]),
            })

    return findings


def check_index(path: str) -> List[Dict[str, str]]:
    """Rule 2: every numbered source row in the index has a URL."""
    findings: List[Dict[str, str]] = []
    seen: Dict[str, int] = {}
    rows = 0

    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not INDEX_ROW.match(line.strip()):
                continue
            cells = _cells(line)
            if len(cells) != INDEX_COLUMNS:
                findings.append({
                    "code": "bad_index_row_shape",
                    "where": "source {}".format(cells[0] or "(no number)"),
                    "why": "an index row needs {} cells, this one has {} (line {})"
                           .format(INDEX_COLUMNS, len(cells), number),
                })
                continue
            rows += 1
            source_id = cells[0]

            if source_id in seen:
                findings.append({
                    "code": "duplicate_source_id",
                    "where": "source {}".format(source_id),
                    "why": "the number is used on line {} and again on line {}"
                           .format(seen[source_id], number),
                })
            else:
                seen[source_id] = number

            url = cells[2]
            if not URL.match(url):
                findings.append({
                    "code": "index_source_without_url",
                    "where": "source {} ({})".format(source_id, cells[1][:40]),
                    "why": "the URL cell is not an http(s) URL: {!r}".format(url[:60]),
                })

    if rows == 0:
        findings.append({
            "code": "no_source_rows",
            "where": os.path.basename(path),
            "why": "no source rows were read, so nothing was checked",
        })
    return findings


def check(archive: str) -> List[Dict[str, str]]:
    """Both rules against one archive directory."""
    findings = check_claims(os.path.join(archive, "claims.md"))
    findings += check_index(os.path.join(archive, "00-index.md"))
    return findings


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="every Solana claim traces to a URL and a fetch date")
    parser.add_argument("--archive", default=DEFAULT_ARCHIVE)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        findings = check(args.archive)
    except OSError as error:
        print("FAIL cannot read the archive: {}".format(error))
        return 2

    if args.json:
        print(json.dumps({"archive": args.archive, "findings": findings}, indent=2))
        return 1 if findings else 0

    print("{}: {} finding(s)".format(args.archive, len(findings)))
    for finding in findings:
        print("FAIL {:<26} {:<24} {}".format(
            finding["code"], finding["where"][:24], finding["why"]))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
