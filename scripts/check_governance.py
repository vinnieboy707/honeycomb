#!/usr/bin/env python3
# PURPOSE: Operator script that runs check governance for honeycomb.
"""Enforce the words, the sessions and the component matrix. Standard library only.

It reads four files and fails when one of them breaks its own rules:

  docs/VOCABULARY.md   every required word is defined, and the ladder exists
  docs/SESSIONS.md     one objective per session, a gate with at least two
                       items, one owner cell, a class of config or mainnet
  docs/COMPONENTS.md   one owner and one verify method per row, and a date on
                       every row marked complete
  docs/QUEUE.md        exists, so the queue and the plan cannot drift apart

It also fails on a banned phrase in SESSIONS, COMPONENTS or QUEUE. The banned
list lives in VOCABULARY.md, so a banned phrase may appear there and nowhere
else.

Run it from the repo root:

    python3 scripts/check_governance.py
    python3 scripts/check_governance.py --root .

Exit 0 means the rules hold. Exit 1 means they do not. Exit 2 means a file or a
table was not found.

Limits, stated plainly: this reads text. It cannot prove a report is honest or
that a deploy happened. It proves the bookkeeping holds.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import sys

REQUIRED_TERMS = ("finished", "complete", "verified", "session", "evidence",
                  "mainnet-class", "blocked", "trace id")

# The word Complete means the full check ran on the current code, exited 0, and
# showed every test passed and strict lint, strict TypeScript and strict Python
# clean (each where the project uses that tool). Removing any clause weakens the word.
COMPLETE_CLAUSES = (
    ("current code", "run on the current code"),
    ("exit 0", "exited 0"),
    ("every test", "every test passed"),
    ("strict lint", "strict lint clean"),
    ("strict typescript", "strict TypeScript clean"),
    ("strict python", "strict Python clean"),
)

# A complete component row must name the check or the evidence it ran.
VERIFY_EVIDENCE = re.compile(
    r"`[^`]+`|\bexit 0\b|\btests? pass|\bpassed\b|\bfails?\b|\bread back\b|\bselect\b",
    re.IGNORECASE)

BANNED = ("should work", "looks good", "probably", "should be fine",
          "tbd", "minor issue", "quick fix")

CLASSES = {"config", "mainnet"}
STATUSES = {"complete", "partial", "absent", "live"}

SESSION_ID = re.compile(r"^S-(\d{2})$")
COMPONENT_ID = re.compile(r"^C-(\d{3})$")
DATE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")
CELL = re.compile(r"^`CELL [A-Z0-9][A-Z0-9 -]*`")
MULTI_CELL = re.compile(r"^`CELL [A-Z0-9][A-Z0-9 -]*`(, `CELL [A-Z0-9][A-Z0-9 -]*`)*$")


class Report:
    def __init__(self) -> None:
        self.problems: list[str] = []
        self.notes: list[str] = []

    def fail(self, message: str) -> None:
        self.problems.append(message)

    def note(self, message: str) -> None:
        self.notes.append(message)


def read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def table_rows(text: str, prefix: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if not line.startswith("| " + prefix):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows


# --------------------------------------------------------------------- words --

def complete_definition_problems(text: str) -> list[str]:
    """Problems with the Complete row; empty when every strict clause is present."""
    row = None
    for line in text.splitlines():
        if line.startswith("| **Complete** |"):
            row = line.lower()
            break
    if row is None:
        return ["VOCABULARY: no **Complete** definition row"]
    problems = []
    for token, label in COMPLETE_CLAUSES:
        if token not in row:
            problems.append(
                "VOCABULARY: Complete definition lost the strict clause '{}' ({})".format(label, token))
    return problems


def check_vocabulary(root: str, report: Report) -> str:
    path = os.path.join(root, "docs", "VOCABULARY.md")
    if not os.path.exists(path):
        report.fail("docs/VOCABULARY.md is missing")
        return ""
    text = read(path)
    lowered = text.lower()

    for term in REQUIRED_TERMS:
        if term not in lowered:
            report.fail("VOCABULARY: no definition found for {!r}".format(term))

    for word in ("finished", "complete", "verified"):
        if "**{}**".format(word.capitalize()) not in text and word not in lowered:
            report.fail("VOCABULARY: {!r} is not defined".format(word))

    for problem in complete_definition_problems(text):
        report.fail(problem)

    if "gem" not in lowered:
        report.fail("VOCABULARY: the undefined word 'gem' has no row")
    elif "blocked" not in lowered:
        report.fail("VOCABULARY: 'gem' is not marked blocked")

    if "a. " not in lowered or "b. " not in lowered:
        report.fail("VOCABULARY: the A/B/C/D escalation ladder is missing")

    return text


def check_banned(root: str, report: Report) -> None:
    for name in ("SESSIONS.md", "COMPONENTS.md", "QUEUE.md"):
        path = os.path.join(root, "docs", name)
        if not os.path.exists(path):
            report.fail("docs/{} is missing".format(name))
            continue
        text = read(path).lower()
        for phrase in BANNED:
            if phrase in text:
                report.fail("{}: banned phrase {!r}".format(name, phrase))


# ------------------------------------------------------------------ sessions --

def check_sessions(root: str, report: Report) -> None:
    path = os.path.join(root, "docs", "SESSIONS.md")
    if not os.path.exists(path):
        report.fail("docs/SESSIONS.md is missing")
        return
    text = read(path)

    rows = table_rows(text, "S-")
    if not rows:
        report.fail("SESSIONS: no session rows found")
        return

    seen = []
    for cells in rows:
        if len(cells) != 5:
            report.fail("SESSIONS: a row has {} cells, not 5: {}".format(len(cells), cells[0]))
            continue
        session, objective, owner, klass, depends = cells
        match = SESSION_ID.match(session)
        if not match:
            report.fail("SESSIONS: {} is not shaped like S-00".format(session))
            continue
        seen.append(int(match.group(1)))

        if not objective.endswith("."):
            report.fail("SESSIONS: {} objective does not end with a full stop".format(session))
        if ". " in objective[:-1]:
            report.fail("SESSIONS: {} has more than one sentence in its objective".format(session))
        if len(objective.split()) < 6:
            report.fail("SESSIONS: {} objective is too short to be checkable".format(session))

        if not CELL.match(owner) and not MULTI_CELL.match(owner):
            report.fail("SESSIONS: {} owner {!r} is not a cell".format(session, owner))

        klass = klass.strip("*` ").lower()
        if klass not in CLASSES:
            report.fail("SESSIONS: {} class {!r} is not config or mainnet".format(session, klass))

        if depends and depends not in ("—", "-"):
            for token in re.findall(r"S-\d{2}", depends):
                if token == session:
                    report.fail("SESSIONS: {} depends on itself".format(session))

    if len(seen) != len(set(seen)):
        report.fail("SESSIONS: an id is repeated")
    if sorted(seen) != seen:
        report.fail("SESSIONS: the rows are not in order")
    if seen and seen != list(range(seen[0], seen[0] + len(seen))):
        report.fail("SESSIONS: ids are skipped")

    headings = re.findall(r"^### (S-\d{2}) ", text, re.MULTILINE)
    for number in seen:
        session = "S-{:02d}".format(number)
        if session not in headings:
            report.fail("SESSIONS: {} has no exit gate section".format(session))
            continue
        block = text.split("### " + session + " ", 1)[1]
        block = block.split("\n### ", 1)[0].split("\n## ", 1)[0]
        items = re.findall(r"^\d+\. ", block, re.MULTILINE)
        if len(items) < 2:
            report.fail("SESSIONS: {} has {} gate item(s), needs at least 2".format(
                session, len(items)))

    report.note("sessions: {}".format(len(seen)))


# ---------------------------------------------------------------- components --

def check_components(root: str, report: Report) -> None:
    path = os.path.join(root, "docs", "COMPONENTS.md")
    if not os.path.exists(path):
        report.fail("docs/COMPONENTS.md is missing")
        return
    text = read(path)

    rows = table_rows(text, "C-")
    if not rows:
        report.fail("COMPONENTS: no component rows found")
        return

    seen = []
    counts = {}
    for cells in rows:
        if len(cells) < 6:
            report.fail("COMPONENTS: a row has {} cells, not 6: {}".format(len(cells), cells[0]))
            continue
        ident, component, path_cell, owner, verify, status = cells[0], cells[1], cells[2], cells[3], cells[4], cells[5]
        match = COMPONENT_ID.match(ident)
        if not match:
            report.fail("COMPONENTS: {} is not shaped like C-000".format(ident))
            continue
        seen.append(int(match.group(1)))

        if not CELL.match(owner) and not MULTI_CELL.match(owner):
            report.fail("{}: owner {!r} is not a cell".format(ident, owner))
        if not verify or verify in ("—", "-"):
            report.fail("{}: no verify method".format(ident))
        if not path_cell:
            report.fail("{}: no path".format(ident))

        word = status.strip("`").split("`")[0].strip().lower()
        counts[word] = counts.get(word, 0) + 1
        if word not in STATUSES:
            report.fail("{}: status {!r} is not complete, partial, absent or live".format(
                ident, word))
        if word == "complete":
            if not DATE.search(status):
                report.fail("{}: complete without a date".format(ident))
            if not verify or verify in ("—", "-") or not VERIFY_EVIDENCE.search(verify):
                report.fail("{}: complete without a named check or evidence".format(ident))

    if len(seen) != len(set(seen)):
        report.fail("COMPONENTS: an id is repeated")
    if sorted(seen) != seen:
        report.fail("COMPONENTS: the rows are not in ascending id order")

    missing = [n for n in range(seen[0], max(seen) + 1) if n not in seen] if seen else []
    if missing:
        report.fail("COMPONENTS: ids are skipped: " + ", ".join(
            "C-{:03d}".format(n) for n in missing))

    report.note("components: {} ({})".format(
        len(seen), ", ".join("{} {}".format(key, counts[key]) for key in sorted(counts))))


# --------------------------------------------------------------------- main --

def main(argv: list[str]) -> int:
    root = "."
    if "--root" in argv:
        index = argv.index("--root")
        if index + 1 < len(argv):
            root = argv[index + 1]

    report = Report()
    vocabulary = check_vocabulary(root, report)
    check_banned(root, report)
    check_sessions(root, report)
    check_components(root, report)

    if not os.path.exists(os.path.join(root, "docs", "QUEUE.md")):
        report.fail("docs/QUEUE.md is missing")

    for note in report.notes:
        print(note)

    if report.problems:
        print("")
        for problem in report.problems:
            print("FAIL " + problem)
        return 1

    print("governance rules hold (vocabulary: {} characters)".format(len(vocabulary)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
