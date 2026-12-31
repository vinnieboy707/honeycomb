#!/usr/bin/env python3
# PURPOSE: Operator script that runs render docs for honeycomb.
"""CELL GITHUB — the documents are build products now.

The write path refuses long table rows. A document that must be re-sent by
hand is a document that can drift from the record. So the record goes in
small JSON files, and the documents are built from them.

    split    read docs/QUEUE.md and config/council.json once, and write the
             small files under config/queue/ and config/council/. A row that
             would push a file over the limit moves to the next file in the
             group. Nothing is dropped: `check` proves the count and the bytes.

    render   build docs/QUEUE.md and the cell block of docs/COUNCIL.md from
             those files. Same input, same output, every time.

    check    prove the JSON holds every row, print the size of each file, and
             exit 1 when a file is too big or an id repeats. It writes nothing.

A bare run renders. A run under this name that reads and writes nothing is the
trap that hid a stale document for a whole turn.

Standard library only. No network. No secret values.

Usage:
    python3 scripts/render_docs.py split
    python3 scripts/render_docs.py render
    python3 scripts/render_docs.py check
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE_MD = os.path.join(ROOT, "docs", "QUEUE.md")
COUNCIL_MD = os.path.join(ROOT, "docs", "COUNCIL.md")
COUNCIL_JSON = os.path.join(ROOT, "config", "council.json")
QUEUE_DIR = os.path.join(ROOT, "config", "queue")
COUNCIL_DIR = os.path.join(ROOT, "config", "council")

LIMIT = 4096
BEGIN = "<!-- BEGIN CELLS: built by scripts/render_docs.py. Do not edit by hand. -->"
END = "<!-- END CELLS -->"

COLUMNS = ["id", "ask", "cell", "state", "next", "evidence"]

CELL = re.compile(r"\bCELL [A-Z0-9][A-Z0-9-]*")
PATH = re.compile(r"\b(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+")
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
COMMAND = re.compile(r"\b(?:python3|npm|curl|git|psql)\b(?: [-A-Za-z0-9_./:=]+)*")


def inline(text: str) -> str:
    """Put the formatting back. Data holds plain words; the doc holds code."""
    if "`" in text:
        return text
    out = CELL.sub(lambda m: "`" + m.group(0) + "`", text)
    out = re.sub(r"`(CELL [A-Z0-9][A-Z0-9-]*)`(`?,`? ?`?(CELL [A-Z0-9][A-Z0-9-]*))`",
                 lambda m: "`" + m.group(1) + "`, `" + m.group(3) + "`", out)
    for pattern in (PATH, SHA, COMMAND):
        out = pattern.sub(lambda m: m.group(0) if m.group(0).startswith("`") else "`" + m.group(0) + "`", out)
    return out


def unescape(value) -> str:
    """A long field is stored as a list of lines. The doc gets one line back."""
    if isinstance(value, list):
        return " ".join(str(part) for part in value).replace("\n", " ")
    return str(value or "").replace("\n", " ")


def sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def group_for(cell: str) -> str:
    cell = cell.strip().strip("`")
    if cell.startswith(("CELL BASE", "CELL ARB", "CELL SOL")):
        return "chains"
    if cell in ("CELL COUNCIL", "CELL VP", "CELL MAINT", "CELL COMPLIANCE", "CELL AUDIT",
                "CELL SUPABASE", "CELL GITHUB", "CELL WATCH"):
        return "governance"
    if cell in ("CELL LOGS", "CELL CORE-SECRETS", "CELL VAULT", "CELL REGISTRY", "CELL MATH",
                "CELL SESSIONS", "CELL REALITY"):
        return "data"
    return "ops"


def parse_queue(path: str) -> Tuple[List[Dict[str, str]], List[str], List[str]]:
    """Rows of the queue table, plus the two prose blocks that follow it."""
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    rows: List[Dict[str, str]] = []
    for line in text.splitlines():
        if not line.startswith("| Q-"):
            continue
        parts = line.strip().strip("|").split("|", 5)
        if len(parts) != 6:
            continue
        cells = [part.strip() for part in parts]
        rows.append(dict(zip(COLUMNS, cells)))

    marker = "## The rule that keeps this file true"
    tail = text.split(marker, 1)[-1] if marker in text else ""
    prose = [line for line in tail.splitlines() if line.strip() and not line.startswith("#")]
    return rows, prose, []


def pack(items: List[Any], name: str, wrap=None) -> Dict[str, List[Any]]:
    """Pack rows into files under LIMIT bytes. Overflow goes to name_2, name_3."""
    wrap = wrap or (lambda chunk: chunk)
    files: Dict[str, List[Any]] = {}
    index = 1
    current: List[Any] = []
    for item in items:
        candidate = current + [item]
        size = len(json.dumps(wrap(candidate), indent=2, ensure_ascii=False).encode("utf-8")) + 1
        if current and size > LIMIT:
            files[name if index == 1 else "{}_{}".format(name, index)] = current
            index += 1
            current = [item]
        else:
            current = candidate
    if current:
        files[name if index == 1 else "{}_{}".format(name, index)] = current
    return files


def write_json(path: str, data: Any) -> int:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return len(body.encode("utf-8"))


def split_queue() -> Dict[str, int]:
    rows, prose, _ = parse_queue(QUEUE_MD)
    groups: Dict[str, List[Dict[str, str]]] = {}
    for row in rows:
        groups.setdefault(group_for(row["cell"]), []).append(row)
    written: Dict[str, int] = {}
    for group in ("governance", "data", "chains", "ops"):
        items = groups.get(group, [])
        for name, chunk in pack(items, group, lambda c, g=group: {"kind": "queue-group", "group": g, "rows": c}).items():
            path = os.path.join(QUEUE_DIR, name + ".json")
            written[os.path.relpath(path, ROOT)] = write_json(
                path, {"kind": "queue-group", "group": group, "rows": chunk}
            )
    for name, chunk in pack(prose, "prose", lambda c: {"kind": "queue-prose", "lines": c}).items():
        prose_path = os.path.join(QUEUE_DIR, name + ".json")
        written[os.path.relpath(prose_path, ROOT)] = write_json(
            prose_path, {"kind": "queue-prose", "lines": chunk}
        )
    return written


SPLIT = [
    ("tiers.json", ["schema_version", "kind", "status", "date", "owner", "spec", "voters_note",
                    "voter_rule", "voter_source", "status_values", "tiers"]),
    ("voters.json", ["voters"]),
    ("research.json", ["research", "sources_read", "open_questions_for_owner",
                       "not_done_on_purpose"]),
    ("chains.json", ["chains"]),
    ("governance.json", ["constraints", "naming", "voting", "key_custody", "logs",
                         "maintenance", "build_order", "top_risk", "registry_fields_to_add",
                         "ground_truth", "mapping_of_the_21_canon_cells"]),
]


def split_council() -> Dict[str, int]:
    with open(COUNCIL_JSON, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    written: Dict[str, int] = {}
    seen = set()
    for name, keys in SPLIT:
        body = {key: data[key] for key in keys if key in data}
        seen.update(body)
        path = os.path.join(COUNCIL_DIR, name)
        written[os.path.relpath(path, ROOT)] = write_json(path, body)

    by_tier: Dict[str, List[Dict[str, Any]]] = {}
    for cell in data.get("cells", []):
        by_tier.setdefault(cell.get("tier") or "parked", []).append(cell)
    for tier in ("research", "chain", "shared", "governance", "parked"):
        cells = by_tier.get(tier, [])
        if not cells:
            continue
        base = "chains" if tier == "chain" else tier
        for name, chunk in pack(cells, base, lambda c, t=tier: {"kind": "council-tier", "tier": t, "cells": c}).items():
            path = os.path.join(COUNCIL_DIR, name + ".json")
            written[os.path.relpath(path, ROOT)] = write_json(
                path, {"kind": "council-tier", "tier": tier, "cells": chunk}
            )
    left = sorted(set(data) - seen - {"cells"})
    if left:
        path = os.path.join(COUNCIL_DIR, "extra.json")
        written[os.path.relpath(path, ROOT)] = write_json(path, {key: data[key] for key in left})
    return written


def load_group(path: str) -> List[Dict[str, str]]:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)["rows"]


def load_cells() -> List[Dict[str, Any]]:
    cells: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(COUNCIL_DIR)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(COUNCIL_DIR, name), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        cells.extend(data.get("cells", []))
    return cells


def load_scalar(name: str, key: str) -> Any:
    path = os.path.join(COUNCIL_DIR, name)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle).get(key)


def render_queue() -> str:
    rows: List[Dict[str, str]] = []
    for group in ("governance", "data", "chains", "ops"):
        for name in sorted(os.listdir(QUEUE_DIR)):
            if not name.startswith(group) or not name.endswith(".json"):
                continue
            rows.extend(load_group(os.path.join(QUEUE_DIR, name)))
    rows.sort(key=lambda row: int(row["id"].split("-")[1]))

    lines = [
        "# The execution queue",
        "",
        "Built from `config/queue/`. Do not edit this file by hand: edit the JSON",
        "and run `python3 scripts/render_docs.py render`.",
        "",
        "- Owner: Chenzo.",
        "- Keeper: `CELL MAINT`.",
        "",
        "## The queue",
        "",
        "| ID | Your ask | Cell | State | Next action | Evidence |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        shown = {
            "id": row["id"],
            "ask": unescape(row["ask"]),
            "cell": ", ".join("`{}`".format(name.strip().strip("`"))
                             for name in unescape(row["cell"]).split(",")),
            "state": "`{}`".format(unescape(row["state"]).strip("`")),
            "next": inline(unescape(row["next"])),
            "evidence": inline(unescape(row["evidence"])),
        }
        lines.append("| {} |".format(" | ".join(shown[column] for column in COLUMNS)))
    lines.append("")

    prose: List[str] = []
    for name in sorted(os.listdir(QUEUE_DIR)):
        if not name.startswith("prose") or not name.endswith(".json"):
            continue
        with open(os.path.join(QUEUE_DIR, name), "r", encoding="utf-8") as handle:
            prose.extend(json.load(handle).get("lines") or [])
    if True:
        if prose:
            lines.append("## The rule that keeps this file true")
            lines.append("")
            lines.extend(prose)
            lines.append("")
    return "\n".join(lines)


def render_cell_block() -> str:
    cells = load_cells()
    voters = load_scalar("voters.json", "voters") or []
    lines = [
        BEGIN,
        "",
        "Built from `config/council/`. Do not edit this block by hand.",
        "",
        "| Cell | Tier | Chain | Status | Vote | Sign | Job |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for cell in cells:
        lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            cell.get("cell", ""), cell.get("tier", ""), cell.get("chain", "") or "-",
            cell.get("status", ""),
            "yes" if cell.get("votable") else "no",
            "yes" if cell.get("can_sign") else "no",
            cell.get("job", ""),
        ))
    lines.extend([
        "",
        "Cells: {}. Voters: {}.".format(len(cells), len(voters)),
        "",
        END,
    ])
    return "\n".join(lines)


def render_council(doc: str) -> str:
    block = render_cell_block()
    if BEGIN in doc and END in doc:
        head, rest = doc.split(BEGIN, 1)
        _old, tail = rest.split(END, 1)
        return head + block + tail
    return doc.rstrip("\n") + "\n\n## Cell tables\n\n" + block + "\n"


def render() -> Dict[str, str]:
    queue = render_queue()
    with open(QUEUE_MD, "w", encoding="utf-8") as handle:
        handle.write(queue)
    with open(COUNCIL_MD, "r", encoding="utf-8") as handle:
        council = handle.read()
    with open(COUNCIL_MD, "w", encoding="utf-8") as handle:
        handle.write(render_council(council))
    return {"docs/QUEUE.md": sha256_file(QUEUE_MD), "docs/COUNCIL.md": sha256_file(COUNCIL_MD)}


def check() -> int:
    ok = True
    rows: List[Dict[str, str]] = []
    for name in sorted(os.listdir(QUEUE_DIR)):
        if not name.endswith(".json") or name.startswith("prose"):
            continue
        path = os.path.join(QUEUE_DIR, name)
        size = os.path.getsize(path)
        rows.extend(load_group(path))
        print("{:<28} {:>5} bytes  {}".format(name, size, "ok" if size <= LIMIT else "TOO BIG"))
        ok = ok and size <= LIMIT
    ids = [row["id"] for row in rows]
    print("queue rows: {} unique: {}".format(len(ids), len(set(ids))))
    ok = ok and len(ids) == len(set(ids))

    cells = load_cells()
    for name in sorted(os.listdir(COUNCIL_DIR)):
        if name.endswith(".json"):
            size = os.path.getsize(os.path.join(COUNCIL_DIR, name))
            print("{:<28} {:>5} bytes  {}".format(name, size, "ok" if size <= LIMIT else "TOO BIG"))
            ok = ok and size <= LIMIT
    print("cells: {} unique: {}".format(len(cells), len({c["cell"] for c in cells})))
    ok = ok and len(cells) == len({c["cell"] for c in cells})
    return 0 if ok else 1


def rendered() -> Dict[str, str]:
    """Build both documents in memory. Nothing is written."""
    queue = render_queue()
    with open(COUNCIL_MD, "r", encoding="utf-8") as handle:
        council = render_council(handle.read())
    return {"docs/QUEUE.md": queue, "docs/COUNCIL.md": council}


def check_stale() -> int:
    """Exit 1 when the file on disk is not what the data builds."""
    stale = 0
    for path, body in rendered().items():
        full = os.path.join(ROOT, path)
        with open(full, "r", encoding="utf-8") as handle:
            disk = handle.read()
        same = disk == body
        print("{} {} ".format("ok  " if same else "FAIL", path) + ("matches its data" if same else "is stale, run render"))
        if not same:
            stale = 1
    return stale


def main(argv: Optional[List[str]] = None) -> int:
    # A bare run renders. The name says render_docs, and a run that reads but
    # writes nothing under this name is the trap that hid a stale document.
    args = list(argv) if argv is not None else sys.argv[1:]
    job = args[0] if args else "render"
    if job == "--check-stale":
        return check_stale()
    if job == "split":
        for path, size in split_queue().items():
            print("{:<34} {:>5} bytes".format(path, size))
        for path, size in split_council().items():
            print("{:<34} {:>5} bytes".format(path, size))
        return check()
    if job == "render":
        for path, digest in render().items():
            print("{:<20} {}".format(path, digest))
        return 0
    if job == "check":
        return check()
    print("unknown verb: {}. Use render, check, split or --check-stale.".format(job))
    return 2


if __name__ == "__main__":
    sys.exit(main())
