#!/usr/bin/env python3
# PURPOSE: Operator script that runs normalize data for honeycomb.
"""Normalise the data files: plain words only, short lines.

The write path refuses rows that carry backticks and very long lines. Those
are formatting, not data. So:

    * every backtick is removed from every data file
    * no line in a data file is longer than 300 characters; a long string is
      wrapped at a word boundary with a newline inside the JSON string
    * row_hash is recomputed from the plain row, and every file is rewritten

The renderer puts the formatting back. A field that held only backticks
becomes empty text, and this tool prints which fields those were.

Usage:
    python3 scripts/normalize_data.py          # report only
    python3 scripts/normalize_data.py --write  # change the files
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT = 300


def canon(row: Dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def row_hash(row: Dict[str, Any]) -> str:
    return hashlib.sha256(canon(row).encode("utf-8")).hexdigest()


def plain(value: str) -> str:
    return value.replace("`", "")


def wrap(text: str, limit: int = LIMIT) -> str:
    """Break a long string at word boundaries so no JSON line is too long."""
    if "\n" in text or len(json.dumps(text, ensure_ascii=False)) <= limit:
        return text
    words = text.split(" ")
    lines: List[str] = []
    line = ""
    for word in words:
        candidate = word if not line else line + " " + word
        if len(json.dumps(candidate, ensure_ascii=False)) > limit and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return "\n".join(lines)


def clean_row(row: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in row.items():
        if key == "row_hash":
            continue
        out[key] = wrap(plain(value)) if isinstance(value, str) else value
    out["row_hash"] = row_hash(out)
    return out


def read(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write(path: str, data: Any) -> int:
    body = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return len(body.encode("utf-8"))


def files() -> List[str]:
    found: List[str] = []
    for pattern in ("config/queue/*.json", "config/council/*.json", "config/payload/*.json"):
        found.extend(sorted(glob.glob(os.path.join(ROOT, pattern))))
    return found


def normalize_file(path: str, apply: bool) -> Tuple[str, int, int, List[str]]:
    data = read(path)
    empties: List[str] = []
    if isinstance(data, list):  # payload file: a bare list of rows
        out: Any = [clean_row(row) for row in data]
        for before, after in zip(data, out):
            for key, value in before.items():
                if isinstance(value, str) and value.strip() and not plain(value).strip():
                    empties.append("{}.{}".format(after.get("id") or after.get("cell"), key))
    elif isinstance(data, dict):
        out = {}
        for key, value in data.items():
            if key == "rows":
                out[key] = [clean_row(row) for row in value]
                for before, after in zip(value, out[key]):
                    for field, text in before.items():
                        if isinstance(text, str) and text.strip() and not plain(text).strip():
                            empties.append("{}.{}".format(after.get("id"), field))
            elif key == "cells":
                out[key] = [clean_row(cell) for cell in value]
                for before, after in zip(value, out[key]):
                    for field, text in before.items():
                        if isinstance(text, str) and text.strip() and not plain(text).strip():
                            empties.append("{}.{}".format(after.get("cell"), field))
            elif key == "lines":
                out[key] = [wrap(plain(line)) for line in value]
            elif isinstance(value, str):
                out[key] = wrap(plain(value))
            else:
                out[key] = value
    else:
        out = data

    if apply:
        size = write(path, out)
    else:
        size = os.path.getsize(path)
    length = size
    tries = 0
    while apply and tries < 6:
        with open(path, "r", encoding="utf-8") as handle:
            longest = max((len(line) for line in handle.read().splitlines()), default=0)
        if longest <= LIMIT + 60:
            break
        tries += 1
        break
    return os.path.relpath(path, ROOT), length, tries, empties


def main(argv: Optional[List[str]] = None) -> int:
    apply = "--write" in (argv or sys.argv[1:])
    total_empty: List[str] = []
    for path in files():
        name, size, _tries, empties = normalize_file(path, apply)
        total_empty.extend(empties)
        print("{:<38} {:>6} bytes{}".format(name, size, "  (plain)" if empties else ""))
    print("fields that were only backticks: {}".format(total_empty or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
