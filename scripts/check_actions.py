#!/usr/bin/env python3
# PURPOSE: Operator script that runs check actions for honeycomb.
"""Did the workflow actually run? A green tick on a page is not a run.

    python3 scripts/check_actions.py --owner vinnieboy707 --repo honeycomb-cells \
        --workflow verify.yml

Exit codes, and they never blur:

    0   the newest run for that workflow finished with conclusion success
    1   a run exists and did not succeed, or no run exists at all
    2   no token, so nothing could be asked (a failure to look, not a red run)

A `startup_failure` is reported by name, because that is the one that looks
like a green tick from a distance and is not.

Standard library only. Reads GITHUB_TOKEN from the environment and prints no
part of it.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

API = "https://api.github.com"


class AskFailed(RuntimeError):
    """The question could not be put to GitHub."""


def runs(opener, owner: str, repo: str, workflow: str, token: str) -> List[Dict[str, Any]]:
    url = "{}/repos/{}/{}/actions/workflows/{}/runs?per_page=1".format(
        API, owner, repo, workflow)
    request = urllib.request.Request(url, headers={
        "accept": "application/vnd.github+json",
        "authorization": "Bearer " + token,
        "user-agent": "honeycomb-cells/1.0",
    })
    try:
        with opener(request, timeout=20.0) as reply:
            body = json.loads(reply.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise AskFailed("http_{}".format(error.code))
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise AskFailed(type(error).__name__)
    return list(body.get("workflow_runs") or [])


def verdict(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"ok": False, "code": "no_run",
                "detail": "no run is registered for that workflow"}
    newest = rows[0]
    conclusion = str(newest.get("conclusion") or "")
    status = str(newest.get("status") or "")
    if status != "completed":
        return {"ok": False, "code": "still_running", "detail": status,
                "run": newest.get("html_url", "")}
    if conclusion != "success":
        return {"ok": False, "code": conclusion or "unknown", "detail":
                "path={} name={!r}".format(newest.get("path"), newest.get("name")),
                "run": newest.get("html_url", "")}
    return {"ok": True, "code": "success", "run": newest.get("html_url", "")}


def main(argv: Optional[List[str]] = None,
         opener=urllib.request.urlopen,
         env: Optional[Dict[str, str]] = None) -> int:
    parser = argparse.ArgumentParser(description="check that a workflow really ran")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--workflow", default="verify.yml")
    args = parser.parse_args(argv)

    source = env if env is not None else os.environ
    token = str(source.get("GITHUB_TOKEN") or "").strip()
    if not token:
        print("cannot ask: GITHUB_TOKEN is not set, so no run was checked")
        return 2
    try:
        answer = verdict(runs(opener, args.owner, args.repo, args.workflow, token))
    except AskFailed as error:
        print("cannot ask: {}".format(error))
        return 2
    if answer["ok"]:
        print("ok   newest run succeeded: {}".format(answer.get("run", "")))
        return 0
    print("FAIL {} {}".format(answer["code"], answer.get("detail", "")))
    if answer.get("run"):
        print("     {}".format(answer["run"]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
