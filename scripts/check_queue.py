#!/usr/bin/env python3
# PURPOSE: Operator script that runs check queue for honeycomb.
"""Check docs/QUEUE.md against its own rules. Standard library only.

The queue is a promise. This script is the proof that the promise still holds.
It fails when:

  * a state word is not one of done, next, queued, blocked, open
  * no row is `next`, or more than one is
  * a `done` row has no evidence
  * a `blocked` row does not name Chenzo
  * a row has no cell, or the cell is not shaped like `CELL ...`
  * an ID is repeated, or the order is not ascending
  * a closed row in the archive has no evidence, or does not say done
  * an ID is in both the live queue and the archive, or twice in the archive
  * a live row asks for work that an archived row already recorded as done

Run it from the repo root:

    python3 scripts/check_queue.py
    python3 scripts/check_queue.py path/to/QUEUE.md

Exit code 0 means the queue keeps its rules. Exit code 1 means it does not.
Exit code 2 means the file or the table was not found.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import sys

STATES = {"done", "next", "queued", "blocked", "open"}
HEADING = "## The queue"
ID_PATTERN = re.compile(r"^Q-(\d{3})$")
CELL_PATTERN = re.compile(r"^`CELL [A-Z0-9][A-Z0-9 -]*`$")
EMPTY = {"", "\u2014", "-", "n/a"}


def cells_are_valid(field: str) -> bool:
    """One or more `CELL NAME` values, comma separated. No wildcard."""
    parts = [part.strip() for part in field.split(",")]
    return bool(parts) and all(CELL_PATTERN.match(part) for part in parts)


def default_path() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "docs", "QUEUE.md")


def read_rows(path: str):
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().splitlines()

    try:
        start = lines.index(HEADING)
    except ValueError:
        return None

    rows = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if not line.startswith("| Q-"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6:
            rows.append({"bad_width": len(cells), "line": line})
            continue
        rows.append(
            {
                "id": cells[0],
                "ask": cells[1],
                "cell": cells[2],
                "state": cells[3].strip("`").strip(),
                "next": cells[4],
                "evidence": cells[5],
                "line": line,
            }
        )
    return rows


def archived_rows() -> list:
    """The rows that left the live queue for the compressed record.

    A closed row is not a missing row, but it is still a row: it must keep its
    evidence, it must say done, and its id must not appear twice, here or in
    the live table. Closing a row never makes it safe from the rules.
    """
    import glob
    import gzip
    import json

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rows = []
    for path in sorted(glob.glob(os.path.join(root, "config", "queue", "archive",
                                              "done-*.json.gz"))):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                body = json.load(handle)
        except (OSError, ValueError):
            continue
        for row in body.get("rows") or []:
            rows.append(dict(row, _file=os.path.basename(path)))
    return rows


def normal_ask(text: str) -> str:
    """The words of an ask, stripped of case, punctuation and spacing."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split())


def check(rows, closed=None):
    problems = []
    numbers = []

    for row in rows:
        if "bad_width" in row:
            problems.append("a row has {} cells, not 6: {}".format(row["bad_width"], row["line"]))
            continue

        name = row["id"]
        match = ID_PATTERN.match(name)
        if not match:
            problems.append("{}: the id is not shaped like Q-000".format(name))
        else:
            numbers.append(int(match.group(1)))

        if row["state"] not in STATES:
            problems.append("{}: unknown state {!r}".format(name, row["state"]))

        if row["state"] == "done" and row["evidence"] in EMPTY:
            problems.append("{}: done with no evidence".format(name))

        if row["state"] == "blocked" and "chenzo" not in row["next"].lower():
            problems.append("{}: blocked, but the next action does not name Chenzo".format(name))

        if not cells_are_valid(row["cell"]):
            problems.append("{}: the cell {!r} is not one or more `CELL NAME` values".format(name, row["cell"]))

        if row["state"] != "done" and row["next"] in EMPTY:
            problems.append("{}: {} with no next action".format(name, row["state"]))

    if len(numbers) != len(set(numbers)):
        problems.append("an id is repeated")

    if sorted(numbers) != numbers:
        problems.append("the rows are not in ascending id order")

    closed = archived_rows() if closed is None else closed
    closed_numbers = []
    for row in closed:
        match = ID_PATTERN.match(str(row.get("id", "")))
        if not match:
            problems.append("archive: {!r} is not shaped like Q-000".format(row.get("id")))
            continue
        closed_numbers.append(int(match.group(1)))
        if str(row.get("state") or "").strip() != "done":
            problems.append("archive: {} is {!r}, not done".format(
                row.get("id"), row.get("state")))
        if str(row.get("evidence") or "").strip() in EMPTY:
            problems.append("archive: {} has no evidence".format(row.get("id")))

    archived_asks = {}
    for row in closed:
        key = normal_ask(row.get("ask"))
        if key:
            archived_asks.setdefault(key, row.get("id"))

    for row in rows:
        key = normal_ask(row.get("ask"))
        if key and key in archived_asks:
            problems.append("{}: asks again for what {} already recorded as done".format(
                row.get("id"), archived_asks[key]))

    if len(closed_numbers) != len(set(closed_numbers)):
        problems.append("an id is repeated in the archive")

    twice = sorted(set(closed_numbers) & set(numbers))
    if twice:
        problems.append("an id is in both the live queue and the archive: " + ", ".join(
            "Q-{:03d}".format(n) for n in twice))

    known = set(numbers) | set(closed_numbers)
    missing = [n for n in range(1, (max(numbers) if numbers else 0) + 1)
               if n not in known]
    if missing:
        problems.append(
            "ids are skipped: " + ", ".join("Q-{:03d}".format(n) for n in missing)
        )

    nexts = [row["id"] for row in rows if row.get("state") == "next"]
    if len(nexts) == 0:
        problems.append("no row is `next`: the queue has no top")
    elif len(nexts) > 1:
        problems.append("more than one row is `next`: " + ", ".join(nexts))

    return problems, nexts


def summarise(rows):
    counts = {state: 0 for state in sorted(STATES)}
    for row in rows:
        if row.get("state") in counts:
            counts[row["state"]] += 1
    return counts


def stale_documents() -> int:
    """The rendered documents must match the data they came from. Fails first."""
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "scripts", "render_docs.py")
    if not os.path.exists(script):
        print("no renderer at scripts/render_docs.py, so staleness cannot be proved")
        return 0
    result = subprocess.run([sys.executable, script, "--check-stale"],
                            cwd=root, capture_output=True, text=True)
    print(result.stdout.strip() or result.stderr.strip())
    return result.returncode


def main(argv) -> int:
    if "--no-stale" not in argv:
        stale = stale_documents()
        if stale != 0:
            print("a rendered document lags its data: fix the document, not the checker")
            return 1
    argv = [a for a in argv if a != "--no-stale"]
    path = argv[1] if len(argv) > 1 else default_path()
    if not os.path.exists(path):
        print("no queue file at {}".format(path))
        return 2

    rows = read_rows(path)
    if rows is None:
        print("no '{}' section in {}".format(HEADING, path))
        return 2
    if not rows:
        print("no queue rows in {}".format(path))
        return 2

    problems, nexts = check(rows)
    counts = summarise(rows)

    print("{} rows: {}".format(
        len(rows),
        "  ".join("{} {}".format(state, counts[state]) for state in sorted(counts)),
    ))
    print("next: {}".format(nexts[0] if nexts else "none"))

    if problems:
        print("")
        for problem in problems:
            print("FAIL " + problem)
        return 1

    print("queue rules hold")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
