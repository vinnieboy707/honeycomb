#!/usr/bin/env python3
"""Push the tree, after proving which token name actually works.

A wrong token must never block a push in silence. This script puts the same
question to GitHub for each name in turn, and uses the first one that answers
200:

    GH_PUSH_TOKEN, GH_TOKEN, GITHUB_TOKEN

It prints the name that worked and the login it belongs to. A name that fails
is printed with its status, so a Supabase token under a GitHub name shows
itself instead of turning into "Bad credentials" three steps later.

    python3 scripts/push_tree.py --owner vinnieboy707 --repo honeycomb-cells
    python3 scripts/push_tree.py --dry-run

Exit codes:

    0   pushed, or a dry run found a working token
    2   no name answered 200, so nothing was pushed
    3   a token worked but the push itself failed

The token value is never printed, never written to a file, and never placed in
a command line. The git credential helper reads it from the environment.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

ORDER = ("GH_PUSH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
API_USER = "https://api.github.com/user"
ENV_FOR_GIT = "HONEY_PUSH_PASSWORD"


class ProbeResult:
    """What GitHub said about one token."""

    def __init__(self, name: str, status: int, login: str = "", note: str = "") -> None:
        self.name = name
        self.status = status
        self.login = login
        self.note = note

    @property
    def ok(self) -> bool:
        return self.status == 200

    def __str__(self) -> str:
        if self.ok:
            return "{} -> 200 (login {})".format(self.name, self.login or "unknown")
        detail = self.note or ("-> {}".format(self.status) if self.status else "missing")
        return "{} {}".format(self.name, detail)


def probe(opener, token: str) -> Tuple[int, str]:
    """Ask api.github.com/user who this token is. Returns (status, login)."""
    request = urllib.request.Request(API_USER, headers={
        "accept": "application/vnd.github+json",
        "authorization": "Bearer " + token,
        "user-agent": "honeycomb-cells/1.0",
    })
    try:
        with opener(request, timeout=20.0) as reply:
            body = json.loads(reply.read().decode("utf-8"))
        login = str(body.get("login") or "") if isinstance(body, dict) else ""
        return 200, login
    except urllib.error.HTTPError as error:
        return int(error.code), ""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, ""


def pick_token(env: Dict[str, str], opener=urllib.request.urlopen,
               order: Tuple[str, ...] = ORDER) -> Tuple[Optional[str], List[ProbeResult]]:
    """Return (name, results). Name is None when no token answered 200."""
    results: List[ProbeResult] = []
    for name in order:
        token = str(env.get(name) or "").strip()
        if not token:
            results.append(ProbeResult(name, 0, note="missing"))
            continue
        status, login = probe(opener, token)
        if status == 200:
            results.append(ProbeResult(name, 200, login))
            return name, results
        note = "-> {}".format(status) if status else "-> no answer"
        if token.startswith("sbp_"):
            note += " (this is a Supabase token, not a GitHub token)"
        results.append(ProbeResult(name, status, note=note))
    return None, results


def push(owner: str, repo: str, token: str, ref: str = "HEAD:main",
         remote: str = "origin", runner: Optional[Callable[..., object]] = None) -> int:
    """Push with the token in the environment only. Returns the git exit code."""
    helper = ("!f() { echo username=x-access-token; echo password=${" + ENV_FOR_GIT
              + "}; }; f")
    environment = dict(os.environ)
    environment[ENV_FOR_GIT] = token
    environment["GIT_TERMINAL_PROMPT"] = "0"
    command = ["git", "-c", "credential.helper=" + helper, "push", remote, ref]
    result = (runner or subprocess.run)(command, env=environment)
    return int(getattr(result, "returncode", 1))


def main(argv: Optional[List[str]] = None,
         env: Optional[Dict[str, str]] = None,
         opener=urllib.request.urlopen,
         runner: Optional[Callable[..., object]] = None) -> int:
    parser = argparse.ArgumentParser(description="prove a token works, then push once")
    parser.add_argument("--owner", default="vinnieboy707")
    parser.add_argument("--repo", default="honeycomb-cells")
    parser.add_argument("--ref", default="HEAD:main")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    source = env if env is not None else os.environ
    name, results = pick_token(source, opener=opener)
    for result in results:
        print(str(result))
    if name is None:
        print("no token name answered 200, so nothing was pushed")
        print("expected a value starting ghp_ or github_pat_ in one of: " + ", ".join(ORDER))
        return 2
    print("using " + name)
    if args.dry_run:
        print("dry run: token works, push skipped")
        return 0
    code = push(args.owner, args.repo, str(source.get(name) or "").strip(),
                ref=args.ref, remote=args.remote, runner=runner)
    print("git push exit={}".format(code))
    return 0 if code == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
