#!/usr/bin/env python3
# PURPOSE: Operator script that runs fetch repo files for honeycomb.
"""THE CHECKOUT — download a path, prove its bytes, then place it.

A file that is in the repo but not on this disk is not a reason to skip a
checkpoint. It is a reason to fetch it and prove what arrived.

How a byte is proved:

    git hashes a blob as sha1("blob <bytes>\\0" + bytes)
    the tree listing gives that sha for every path
    this script recomputes it from the bytes it downloaded

Two equal sha1 values mean two equal files. A size is a weak hint; the sha is
the proof.

    download  ->  .checkout/<path>          kept, for the record
    verify    ->  compare sha, refuse on mismatch
    place     ->  <path>                    only after a match

A file whose sha does not match is never placed. Its neighbour is untouched.
The script exits 1 and names the path.

Usage:
    python3 scripts/fetch_repo_files.py --list /tmp/downloads.json
    python3 scripts/fetch_repo_files.py --check-only

The list holds one entry per path:

    {"tests/test_honeycomb.py": {"url": "https://...", "sha": "8d4839...", "size": 18722}}

The url is a signed, short-lived link. It is NOT a secret value to store in
this repo, so the list lives outside it, in /tmp, and it is never committed.
No key is read. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

EXIT_OK = 0
EXIT_BAD = 1
EXIT_UNREADABLE = 2

CHECKOUT = ".checkout"
DEFAULT_LIST = "/tmp/downloads.json"


def blob_sha(data: bytes) -> str:
    """The sha git prints for a blob with these bytes."""
    header = "blob {}\x00".format(len(data)).encode("utf-8")
    return hashlib.sha1(header + data).hexdigest()


def fetch(url: str, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(
        url, headers={"user-agent": "honeycomb-fetch/1.0 (stdlib; read only)"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return reply.read()


def load(path: str) -> Dict[str, Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not data:
        raise ValueError("the list must be a dict of path -> {url, sha}")
    for name, entry in data.items():
        if not isinstance(entry, dict) or "sha" not in entry:
            raise ValueError("{} needs a sha".format(name))
    return data


def run(entries: Dict[str, Dict[str, Any]], root: str, check_only: bool,
        timeout: float) -> int:
    rows: List[Dict[str, Any]] = []
    failed = 0

    for path in sorted(entries):
        entry = entries[path]
        want = str(entry["sha"]).lower()
        staged = os.path.join(root, CHECKOUT, path)
        real = os.path.join(root, path)
        os.makedirs(os.path.dirname(staged), exist_ok=True)

        if check_only:
            data = None
            if os.path.exists(staged):
                with open(staged, "rb") as handle:
                    data = handle.read()
            if data is None:
                rows.append({"path": path, "bytes": 0, "sha": want, "got": "",
                             "match": False, "note": "not staged"})
                failed = 1
                continue
        else:
            url = entry.get("url")
            if not url:
                rows.append({"path": path, "bytes": 0, "sha": want, "got": "",
                             "match": False, "note": "no url"})
                failed = 1
                continue
            try:
                data = fetch(str(url), timeout)
            except (urllib.error.URLError, urllib.error.HTTPError, OSError) as error:
                rows.append({"path": path, "bytes": 0, "sha": want, "got": "",
                             "match": False, "note": "download failed: {}".format(error)[:80]})
                failed = 1
                continue
            with open(staged, "wb") as handle:
                handle.write(data)

        got = blob_sha(data)
        match = got == want
        note = ""
        if not match:
            note = "REFUSED, not placed"
            failed = 1
            try:
                os.remove(staged)
            # The refusal is already counted and reported above. If the staged
            # copy cannot be removed, the run still fails on the hash mismatch;
            # a second error here would only hide the first one.
            except OSError:
                pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)
        elif not check_only:
            os.makedirs(os.path.dirname(real) or ".", exist_ok=True)
            tmp = real + ".incoming"
            with open(tmp, "wb") as handle:
                handle.write(data)
            os.replace(tmp, real)
            note = "placed"
        else:
            note = "staged and proved"

        rows.append({"path": path, "bytes": len(data), "sha": want, "got": got,
                     "match": match, "note": note})

    width = max([len(row["path"]) for row in rows] + [4])
    print("{:<{w}}  {:>7}  {:<40}  {:<40}  {}".format(
        "path", "bytes", "blob sha (tree)", "blob sha (here)", "match",
        w=width))
    for row in rows:
        print("{:<{w}}  {:>7}  {:<40}  {:<40}  {}".format(
            row["path"], row["bytes"], row["sha"] or "-", row["got"] or "-",
            "yes" if row["match"] else "NO  " + row["note"], w=width))
    print("")
    print("{} paths, {} match, {} refused".format(
        len(rows), sum(1 for row in rows if row["match"]), failed))
    if failed:
        for row in rows:
            if not row["match"]:
                print("FAIL {}".format(row["path"]))
    return EXIT_BAD if failed else EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="fetch, prove, then place a repo file")
    parser.add_argument("--list", default=DEFAULT_LIST)
    parser.add_argument("--root", default=".")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        entries = load(args.list)
    except (OSError, ValueError) as error:
        print("FAIL cannot read the list: {}".format(error))
        return EXIT_UNREADABLE
    return run(entries, os.path.abspath(args.root), args.check_only, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
