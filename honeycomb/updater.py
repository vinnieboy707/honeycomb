# PURPOSE: Perform_system_update — real self-update against the git working tree.
"""perform_system_update — real self-update against the git working tree.

The canon maps "update" to perform_system_update("."). This implementation is
literal: it inspects the checkout, fetches, and fast-forwards, then reports the
actual command output and the real before/after commit SHAs. When there is no
git checkout it says so and changes nothing — it never pretends to have updated.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Any, Dict, List


def _run(root: str, args: List[str], timeout: int = 90) -> Dict[str, Any]:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            ["git", "-C", root] + args,
            capture_output=True, text=True, timeout=timeout, env=env,
        )
        return {
            "cmd": "git " + " ".join(args),
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:8000],
            "stderr": (proc.stderr or "").strip()[:8000],
        }
    except subprocess.TimeoutExpired:
        return {"cmd": "git " + " ".join(args), "returncode": 124,
                "stdout": "", "stderr": "timed out after {}s".format(timeout)}
    except FileNotFoundError:
        return {"cmd": "git", "returncode": 127, "stdout": "",
                "stderr": "git binary not found on PATH"}
    except OSError as exc:
        return {"cmd": "git " + " ".join(args), "returncode": 1,
                "stdout": "", "stderr": str(exc)}


def perform_system_update(root: str = ".", fetch: bool = True) -> Dict[str, Any]:
    started = time.perf_counter()
    path = os.path.abspath(os.path.expanduser(str(root).strip() or "."))

    if shutil.which("git") is None:
        return {
            "ok": False,
            "action": "self-update",
            "root": path,
            "updated": False,
            "reason": "git is not installed on this host; nothing was changed",
            "remedy": "apt-get install -y git  (or dnf/pacman equivalent)",
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    if not os.path.isdir(os.path.join(path, ".git")):
        probe = _run(path, ["rev-parse", "--is-inside-work-tree"])
        if probe["returncode"] != 0:
            return {
                "ok": False,
                "action": "self-update",
                "root": path,
                "updated": False,
                "reason": "not a git checkout: self-update only pulls a git working tree",
                "probe": probe,
                "remedy": (
                    "install from the repo (install.sh clones it) or run "
                    "`git clone https://github.com/vinnieboy707/honeycomb-mcp-server` "
                    "and start the server from that directory"
                ),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            }

    steps: List[Dict[str, Any]] = []
    before = _run(path, ["rev-parse", "HEAD"])
    steps.append(before)
    branch = _run(path, ["rev-parse", "--abbrev-ref", "HEAD"])
    steps.append(branch)
    status = _run(path, ["status", "--porcelain"])
    steps.append(status)
    dirty = bool(status["stdout"])

    if fetch:
        steps.append(_run(path, ["fetch", "--all", "--prune"], timeout=120))

    upstream = _run(path, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    steps.append(upstream)

    pull = None
    if upstream["returncode"] == 0 and not dirty:
        pull = _run(path, ["pull", "--ff-only"], timeout=120)
        steps.append(pull)
    elif dirty:
        pull = {"returncode": 1, "stdout": "",
                "stderr": "working tree has local changes; refusing to pull over them",
                "cmd": "git pull --ff-only (skipped)"}
    else:
        pull = {"returncode": 1, "stdout": "",
                "stderr": "no upstream branch configured for this checkout",
                "cmd": "git pull --ff-only (skipped)"}

    after = _run(path, ["rev-parse", "HEAD"])
    steps.append(after)
    changed = (
        before["returncode"] == 0 and after["returncode"] == 0
        and before["stdout"] != after["stdout"]
    )

    return {
        "ok": pull is not None and pull["returncode"] == 0,
        "action": "self-update",
        "root": path,
        "branch": branch["stdout"],
        "dirty_worktree": dirty,
        "fetch": fetch,
        "pull": pull,
        "before_commit": before["stdout"][:12],
        "after_commit": after["stdout"][:12],
        "updated": changed,
        "steps": steps,
        "reason": (
            "fast-forwarded to the latest upstream commit"
            if changed else
            (pull["stderr"] or "already up to date")
        ),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
    }
