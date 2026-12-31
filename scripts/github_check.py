#!/usr/bin/env python3
# PURPOSE: Operator script that runs github check for honeycomb.
"""CELL GITHUB — a push is proved, not claimed.

Three jobs:

    push <path>      write one local file to main, then read it back and
                     compare the sha256 of the bytes GitHub returned with the
                     sha256 of the bytes on disk. Exit 1 on any difference.

    verify <path...> download each path from main and compare it with the
                     local file. Exit 1 and name each file that differs.

    tree             list what is on main with its blob sha and size, so the
                     real repo state can be seen without a checkout.

The token comes from an environment variable only. It is never read from a
file and never printed. When it is missing the tool refuses and says so.

Standard library only. No signing, no sending.

Usage:
    export GITHUB_TOKEN=...          # read/write repo scope
    python3 scripts/github_check.py tree
    python3 scripts/github_check.py verify docs/QUEUE.md config/council.json
    python3 scripts/github_check.py push docs/QUEUE.md

Exit codes: 0 ok, 1 a difference or a refused call, 2 the tool cannot run.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

OWNER = os.environ.get("GITHUB_OWNER", "vinnieboy707")
REPO = os.environ.get("GITHUB_REPO", "honeycomb-mcp-server")
TOKEN_ENV = "GITHUB_TOKEN"
BRANCH = "main"
API = "https://api.github.com"

EXIT_OK = 0
EXIT_RED = 1
EXIT_UNUSABLE = 2

MAX_BODY = 800


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return sha256_bytes(handle.read())


def require_token(env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The token, or None. Never from a file, never printed."""
    source = os.environ if env is None else env
    token = (source.get(TOKEN_ENV) or "").strip()
    return token or None


class Transport:
    """A JSON call to the GitHub API. Returns (status, body text)."""

    def __init__(self, token: str) -> None:
        self.token = token

    def call(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[int, str]:
        url = path if path.startswith("http") else API + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Authorization", "Bearer " + self.token)
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                return reply.status, reply.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, (error.read().decode("utf-8", "replace") or str(error.reason))
        except urllib.error.URLError as error:
            return 0, "network error: {}".format(error.reason)


def _json(body: str) -> Any:
    try:
        return json.loads(body)
    except ValueError:
        return None


def _short(body: str) -> str:
    text = " ".join(body.split())
    return text[:MAX_BODY]


def contents_path(path: str) -> str:
    return "/repos/{}/{}/contents/{}".format(OWNER, REPO, path.lstrip("/"))


def read_remote(transport: Any, path: str) -> Dict[str, Any]:
    """Fetch one file. Returns {'status', 'sha256', 'sha', 'size', 'body'}."""
    status, body = transport.call("GET", "{}?ref={}".format(contents_path(path), BRANCH))
    answer: Dict[str, Any] = {"status": status, "body": _short(body), "sha256": None, "sha": None, "size": None}
    if status != 200:
        return answer
    data = _json(body) or {}
    try:
        raw = base64.b64decode(data.get("content") or "")
    except (ValueError, TypeError):
        raw = b""
    answer["sha256"] = sha256_bytes(raw)
    answer["sha"] = data.get("sha")
    answer["size"] = data.get("size")
    return answer


def push(path: str, transport: Any, message: Optional[str] = None) -> Dict[str, Any]:
    """Write one file, then read it back. The read back is the proof."""
    with open(path, "rb") as handle:
        local = handle.read()
    local_sha = sha256_bytes(local)
    result: Dict[str, Any] = {"path": path, "local": local_sha, "remote": None, "ok": False, "steps": []}

    current = read_remote(transport, path)
    payload: Dict[str, Any] = {
        "message": message or "chore: write {}".format(path),
        "content": base64.b64encode(local).decode("ascii"),
        "branch": BRANCH,
    }
    if current["status"] == 200 and current.get("sha"):
        payload["sha"] = current["sha"]
    status, body = transport.call("PUT", contents_path(path), payload)
    result["steps"].append({"step": "put", "status": status, "body": _short(body)})
    if status not in (200, 201):
        return result

    after = read_remote(transport, path)
    result["steps"].append({"step": "read_back", "status": after["status"], "body": after["body"]})
    result["remote"] = after["sha256"]
    result["ok"] = after["status"] == 200 and after["sha256"] == local_sha
    return result


def verify(paths: List[str], transport: Any) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for path in paths:
        local_sha = sha256_file(path) if os.path.exists(path) else None
        remote = read_remote(transport, path)
        rows.append(
            {
                "path": path,
                "local": local_sha,
                "remote": remote["sha256"],
                "status": remote["status"],
                "body": remote["body"],
                "ok": local_sha is not None and remote["sha256"] == local_sha,
            }
        )
    return rows


def tree(transport: Any) -> Tuple[int, Any, str]:
    status, body = transport.call("GET", "/repos/{}/{}/git/trees/{}?recursive=1".format(OWNER, REPO, BRANCH))
    data = _json(body) or {}
    return status, data.get("tree") or [], _short(body)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Prove what is on main.")
    parser.add_argument("job", choices=("push", "verify", "tree"))
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--message", default=None)
    args = parser.parse_args(argv)

    token = require_token()
    if token is None:
        print(
            "FAIL no token. Set {} to a token with repo read/write scope. "
            "The tool reads it from the environment only, never from a file.".format(TOKEN_ENV)
        )
        return EXIT_UNUSABLE

    transport = Transport(token)

    if args.job == "tree":
        status, entries, body = tree(transport)
        if status != 200:
            print("FAIL tree status {} body {}".format(status, body))
            return EXIT_RED
        blobs = [e for e in entries if e.get("type") == "blob"]
        for entry in sorted(blobs, key=lambda e: e["path"]):
            print("{:<9} {:>7}  {}".format(str(entry.get("sha", ""))[:9], entry.get("size", 0), entry["path"]))
        print("{} files on {}".format(len(blobs), BRANCH))
        return EXIT_OK

    if not args.paths:
        print("FAIL {} needs at least one path".format(args.job))
        return EXIT_UNUSABLE

    if args.job == "verify":
        rows = verify(args.paths, transport)
        bad = [row for row in rows if not row["ok"]]
        for row in rows:
            mark = "ok  " if row["ok"] else "FAIL"
            print("{} {:<40} local={} remote={}".format(
                mark, row["path"],
                (row["local"] or "absent")[:16], (row["remote"] or "absent")[:16]))
            if not row["ok"] and row["status"] != 200:
                print("     status {} body {}".format(row["status"], row["body"]))
        print("{} of {} match".format(len(rows) - len(bad), len(rows)))
        return EXIT_RED if bad else EXIT_OK

    result = push(args.paths[0], transport, args.message)
    for step in result["steps"]:
        print("{} status {} {}".format(step["step"], step["status"], step["body"]))
    print("local  {}".format(result["local"]))
    print("remote {}".format(result["remote"] or "absent"))
    if not result["ok"]:
        print("FAIL the bytes on main are not the bytes on disk")
        return EXIT_RED
    print("ok the bytes on main are the bytes on disk")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
