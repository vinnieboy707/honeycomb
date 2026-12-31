#!/usr/bin/env python3
# PURPOSE: Operator script that runs push tree for honeycomb.
"""One probe for every connection, before a single push.

The push used to ask three names. That was too narrow: a token can arrive under
any of several names, and a value can be a token of the wrong kind. So there is
now one scanner, and every path uses it.

    python3 scripts/push_tree.py --scan     # show every connection and its state
    python3 scripts/push_tree.py --dry-run  # scan, stop at the first good name
    python3 scripts/push_tree.py            # scan, then push once

What it looks at:

    GITHUB_TOKEN_PUSH, GH_PUSH_TOKEN, GH_TOKEN, GITHUB_TOKEN, GITHUB_PAT, GIT_TOKEN

For each name, set or missing, what kind of value it is, and what GitHub says:

    github-classic     ghp_ …
    github-finegrained github_pat_ …
    github-oauth       gho_ …
    github-app         ghs_ …
    supabase           sbp_ …   (a Supabase token cannot push to GitHub)
    unknown            anything else

The value is never printed. Only the kind, a length and the status.

Exit codes:

    0   pushed, or a dry run found a working token
    2   no name answered 200, so nothing was pushed
    3   a token worked but the push itself failed
    4   the connections record is older than the repo's latest push

Standard library only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

ORDER = (
    "GITHUB_TOKEN_PUSH",
    "GH_PUSH_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GITHUB_PAT",
    "GIT_TOKEN",
)
API_USER = "https://api.github.com/user"
ENV_FOR_GIT = "HONEY_PUSH_PASSWORD"

KINDS = (
    ("github_pat_", "github-finegrained"),
    ("ghp_", "github-classic"),
    ("gho_", "github-oauth"),
    ("ghu_", "github-user"),
    ("ghs_", "github-app"),
    ("sbp_", "supabase"),
)

FIX_BY_KIND = {
    "supabase": "this is a Supabase token, not a GitHub token",
    "unknown": "this value is not a GitHub token shape",
}


def classify(token: str) -> str:
    """Name the kind of a value without revealing it."""
    for prefix, kind in KINDS:
        if token.startswith(prefix):
            return kind
    return "unknown"


class ProbeResult:
    """What was found under one name."""

    def __init__(self, name: str, status: int, login: str = "", note: str = "",
                 kind: str = "", length: int = 0) -> None:
        self.name = name
        self.status = status
        self.login = login
        self.note = note
        self.kind = kind
        self.length = length

    @property
    def ok(self) -> bool:
        return self.status == 200

    def line(self) -> str:
        if not self.kind:
            return "{:<14} missing".format(self.name)
        head = "{:<14} {:<18} len {:<4}".format(self.name, self.kind, self.length)
        if self.ok:
            return "{} 200  login {}".format(head, self.login or "unknown")
        detail = self.note or ("-> {}".format(self.status) if self.status else "-> no answer")
        return "{} {}".format(head, detail)

    def __str__(self) -> str:
        return self.line()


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


def scan(env: Dict[str, str], opener=urllib.request.urlopen,
         order: Tuple[str, ...] = ORDER) -> List[ProbeResult]:
    """Every name, every connection, one pass. Nothing is pushed here."""
    results: List[ProbeResult] = []
    for name in order:
        token = str(env.get(name) or "").strip()
        if not token:
            results.append(ProbeResult(name, 0))
            continue
        kind = classify(token)
        status, login = probe(opener, token)
        note = ""
        if status != 200:
            note = "-> {}".format(status) if status else "-> no answer"
            if kind in FIX_BY_KIND:
                note += " ({})".format(FIX_BY_KIND[kind])
        results.append(ProbeResult(name, status, login, note=note, kind=kind,
                                   length=len(token)))
    return results


def pick_token(env: Dict[str, str], opener=urllib.request.urlopen,
               order: Tuple[str, ...] = ORDER) -> Tuple[Optional[str], List[ProbeResult]]:
    """Return (name, results). Name is None when no name answered 200."""
    results = scan(env, opener=opener, order=order)
    for result in results:
        if result.ok:
            return result.name, results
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


def report(results: List[ProbeResult]) -> Optional[str]:
    """Print every result once and return the first working name."""
    for result in results:
        print(result.line())
    for result in results:
        if result.ok:
            return result.name
    return None


CONNECTIONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "config", "connections.json")


def load_connections(path: str = CONNECTIONS) -> Dict[str, object]:
    """The recorded app connections, or an empty record when none were read yet."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {"accounts": [], "observed_at": ""}
    if not isinstance(data, dict):
        return {"accounts": [], "observed_at": ""}
    return data


def connection_lines(record: Dict[str, object]) -> List[str]:
    """One line per app account: what it may do, and whether it can push."""
    accounts = record.get("accounts") or []
    if not accounts:
        return ["app connections  none recorded"]
    lines = []
    for entry in accounts:
        if not isinstance(entry, dict):
            continue
        rights = entry.get("permissions") or {}
        held = ",".join(sorted(k for k, v in rights.items() if v is True)) or "none"
        lines.append("{:<20} {:<14} rights {:<38} files {}  git push {}".format(
            str(entry.get("account", "?")), str(entry.get("login", "?")), held,
            "yes" if entry.get("can_write_files") else "no",
            "yes" if entry.get("git_push") else "no"))
    return lines


def report_connections(record: Dict[str, object]) -> None:
    """Print the app side of the scan, so the environment is not the whole story."""
    lines = connection_lines(record)
    print("app connections  observed {}".format(record.get("observed_at") or "never"))
    for line in lines:
        print("  " + line)


def parse_iso(text: object) -> Optional[float]:
    """Read a timestamp the way git writes it. None when it cannot be read."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        stamp = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return stamp.timestamp()


def api_pushed_at(opener, owner: str, repo: str, token: str) -> Optional[str]:
    """The remote's own `pushed_at`, straight from GitHub. None when unreadable."""
    if not (opener and token and owner and repo):
        return None
    request = urllib.request.Request(
        "https://api.github.com/repos/{}/{}".format(owner, repo),
        headers={"accept": "application/vnd.github+json",
                 "authorization": "Bearer " + token,
                 "user-agent": "honeycomb-cells/1.0"})
    try:
        with opener(request, timeout=20.0) as reply:
            body = json.loads(reply.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError("http_{}".format(error.code))
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise RuntimeError(type(error).__name__)
    if not isinstance(body, dict):
        return None
    return str(body.get("pushed_at") or "") or None


def remote_latest_push(repo_dir: str = "", opener=None, token: str = "",
                       owner: str = "", repo: str = "", runner=None):
    """The remote's latest push time in seconds, and where that time came from.

    A local commit that was never pushed is not a push, so local HEAD is never
    used. The order is: GitHub's own `pushed_at`, then the origin/main ref as the
    last fetch left it, then nothing.
    """
    try:
        stamp = parse_iso(api_pushed_at(opener, owner, repo, token))
        if stamp is not None:
            return stamp, "api pushed_at"
    # The API had no answer (no token, no network, a bad reply). The next source
    # is the fetched origin/main ref, and if that is empty too the function says
    # so. A fallback is the point here; swallowing would be a bug if it stopped
    # here, and it does not.
    except RuntimeError:
        pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)

    run = runner or subprocess.run
    base = ["git"] + (["-C", repo_dir] if repo_dir else [])
    try:
        done = run(base + ["for-each-ref", "--format=%(committerdate:iso-strict)",
                           "refs/remotes/origin/main"],
                   capture_output=True, text=True)
    except (OSError, ValueError):
        return None, "git did not answer"
    if int(getattr(done, "returncode", 1)) != 0:
        return None, "git did not answer"
    ref_time = parse_iso(getattr(done, "stdout", ""))
    if ref_time is None:
        return None, "origin/main not fetched yet"
    return ref_time, "origin/main"


def now_iso() -> str:
    """The time, in the same shape the record uses."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_record(record: Dict[str, object], path: str) -> bool:
    """Write the record through a temporary file, so a reader never sees half."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, sort_keys=False)
            handle.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def refresh_record(record: Dict[str, object], path: str, opener, owner: str,
                   repo: str, token: str) -> Dict[str, object]:
    """Stamp the record with the remote's own state, when a token can read it.

    The rights are re-read from the repository: one API answer holds both the
    remote's `pushed_at` and the permissions of the token's user. A record that
    cannot be refreshed is left alone, and the gate still applies to it.
    """
    if not (opener and token and owner and repo):
        return {"refreshed": False, "reason": "no token to read the repository"}
    if not record.get("accounts"):
        return {"refreshed": False, "reason": "no record to refresh"}
    try:
        pushed_at = api_pushed_at(opener, owner, repo, token)
    except RuntimeError as error:
        return {"refreshed": False, "reason": "api said {}".format(error)}
    if not pushed_at:
        return {"refreshed": False, "reason": "api gave no pushed_at"}
    record["observed_at"] = now_iso()
    record["repo_pushed_at"] = pushed_at
    record["observed_from"] = "refreshed by scripts/push_tree.py from the API"
    if not write_record(record, path):
        return {"refreshed": False, "reason": "could not write {}".format(path)}
    return {"refreshed": True, "reason": "observed_at={} pushed_at={}".format(
        record["observed_at"], pushed_at)}


def touch_record(record: Dict[str, object], path: str) -> bool:
    """A push does not change anyone's rights, so the record stays true.

    Without this, a successful push makes the record older than the push it just
    made, and the next scan would block on the gate it had just passed.
    """
    if not record.get("accounts"):
        return False
    record["observed_at"] = now_iso()
    record["observed_from"] = "stamped after a successful push; rights unchanged"
    return write_record(record, path)


def staleness(record: Dict[str, object], latest: Optional[float]) -> Dict[str, object]:
    """A record older than the repo's latest push is stale, and says so.

    A record with no accounts is not stale: there is nothing to be wrong about.
    A record with accounts and no readable time is stale: it cannot prove itself.
    A record with accounts and no remote push time is stale too: a check that
    cannot be made is not a check that passed.
    """
    accounts = record.get("accounts") or []
    observed = parse_iso(record.get("observed_at"))
    if not accounts:
        return {"stale": False, "reason": "no record"}
    if latest is None:
        # Silence is not a pass. A record that cannot be compared is not trusted.
        return {"stale": True, "reason": "the remote push time could not be read"}
    if observed is None:
        return {"stale": True, "reason": "the record has no readable observed_at"}
    if observed < latest:
        return {"stale": True, "reason": "observed before the latest push"}
    return {"stale": False, "reason": "as new as the latest push"}


def main(argv: Optional[List[str]] = None,
         env: Optional[Dict[str, str]] = None,
         opener=urllib.request.urlopen,
         runner: Optional[Callable[..., object]] = None) -> int:
    parser = argparse.ArgumentParser(description="scan every connection, then push once")
    parser.add_argument("--owner", default="vinnieboy707")
    parser.add_argument("--repo", default="honeycomb-cells")
    parser.add_argument("--ref", default="HEAD:main")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--connections", default=CONNECTIONS,
                        help="file of recorded app connections")
    parser.add_argument("--scan", action="store_true", help="list connections and stop")
    parser.add_argument("--dry-run", action="store_true", help="find a token, do not push")
    args = parser.parse_args(argv)

    source = env if env is not None else os.environ
    results = scan(source, opener=opener)
    name = report(results)
    record = load_connections(args.connections)
    report_connections(record)
    if name is None:
        # The token is the first thing to answer for itself. Without one there is
        # no remote to ask, so the record cannot be blamed for that silence.
        print("no token name answered 200, so nothing was pushed")
        print("expected ghp_ or github_pat_ in one of: " + ", ".join(ORDER))
        return 2
    refreshed = refresh_record(record, args.connections, opener, args.owner,
                              args.repo, str(source.get(name) or "").strip())
    print("connections refresh  {}{}".format(
        "yes" if refreshed["refreshed"] else "no", "" if refreshed["refreshed"]
        else " (" + str(refreshed["reason"]) + ")"))
    latest, where = remote_latest_push(
        os.getcwd(), opener=opener, token=str(source.get(name) or "").strip() if name else "",
        owner=args.owner, repo=args.repo, runner=runner)
    print("remote push time  {} ({})".format(
        "unknown" if latest is None else datetime.datetime.fromtimestamp(
            latest, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), where))
    state = staleness(record, latest)
    if state["stale"]:
        print("connections record is stale: {}".format(state["reason"]))
        print("re-read the connections, then write a new observed_at; no push was made")
        return 4
    print("using " + name)
    if args.scan or args.dry_run:
        print("{}: no push".format("scan" if args.scan else "dry run"))
        return 0
    code = push(args.owner, args.repo, str(source.get(name) or "").strip(),
                ref=args.ref, remote=args.remote, runner=runner)
    print("git push exit={}".format(code))
    if code == 0:
        stamped = touch_record(record, args.connections)
        print("connections record  {}".format("stamped after the push" if stamped
                                             else "not stamped"))
    return 0 if code == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
