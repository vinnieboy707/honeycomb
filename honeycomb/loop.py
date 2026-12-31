# PURPOSE: CELL LOOP — what the head should tell each project to do next.
"""CELL LOOP — what the head should tell each project to do next.

The contract (docs/CONTRACT.md) says every project writes one stream of
events and reads one stream of instructions. This module is the decision:
for each project, look at the health row and the open instructions, and
decide at most one thing.

The order of the decision, first match wins, so one project never gets two
instructions for one run:

    1. errors_1h above zero     action errors_present
    2. an open instruction      action instruction_stuck
       older than its limit
    3. no event, or an event    action heartbeat_missing
       older than its interval

Never a second instruction for the same project and action while one is
still open. A closed instruction is final and is never reopened.

Standard library only. No network, no token, no clock of its own: the caller
gives the time.

The caller: `honeycomb/hub_loop.py`, run as `python3 -m honeycomb.loop run`
every five minutes by `systemd/honeycomb-loop@.timer`. It talks to the hub (the
Chronos Supabase project, doors `loop_event_write`, `loop_instruction_write`,
`loop_instruction_close`, view `loop_health`), not to the older copy of the
doors in `supabase/sql/project_loop.sql`. The hub's view counts the same three
conditions this module finds (its `state` is `errors`, `stuck` or `quiet`), so
the caller reads that state and writes the action names in `ACTIONS` below;
`decide()` stays the tested reference for the rules. `main()` below is only the
command line; this module itself still opens no connection.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

__all__ = [
    "PROJECTS",
    "POLICY",
    "ROLES",
    "CELL_ROLES",
    "LOCAL_PROJECTS",
    "TRUSTED_CALLERS",
    "ACTIONS",
    "CLOSED",
    "decide",
    "age_seconds",
    "main",
]

# The four projects. `relay` is the outbound mouth, and it is a project like
# the other three: it beats, it fails, and it can be told what to do.
PROJECTS = ("chronos", "block_recovery", "honeycomb", "relay")

# The three things the loop may say. The action is also the key that stops a
# second instruction: one open row per project per action.
ACTIONS = ("errors_present", "instruction_stuck", "heartbeat_missing")

# A state a closed row may hold. `open` and `taken` are the only live states.
CLOSED = ("done", "failed", "cancelled")

# How long each project may stay quiet, and how long an open instruction may
# sit before it is called stuck. The rows in project_loop_policy hold the same
# numbers; this is the default the tests use.
POLICY: Dict[str, Dict[str, int]] = {
    "chronos": {"expected_seconds": 300, "instruction_limit_hours": 2},
    "block_recovery": {"expected_seconds": 300, "instruction_limit_hours": 2},
    "honeycomb": {"expected_seconds": 600, "instruction_limit_hours": 4},
    "relay": {"expected_seconds": 900, "instruction_limit_hours": 4},
}


# The five roles the token check already allows. A project name is not a role,
# so each project borrows one of these. It is a mapping, not a new role: no
# check is widened and no role is added.
CELL_ROLES = ("executor", "hunter", "research", "maintenance", "rotator")

# Trust is where the code runs, not which project it claims to be. These three
# run on Chenzo's own machines and already hold the service key, so the service
# key is the trust. The relay runs on Cloudflare and must never hold a master
# key, so it keeps a cell token.
LOCAL_PROJECTS = ("chronos", "block_recovery", "honeycomb")
TRUSTED_CALLERS = ("service_role", "postgres", "supabase_admin")
ROLES: Dict[str, str] = {
    "chronos": "executor",
    "block_recovery": "maintenance",
    "honeycomb": "research",
    "relay": "rotator",
}


def cell_name(project: str) -> str:
    """The cell a project's token must belong to. Never taken from a caller."""
    return "CELL " + str(project or "").strip().upper()


def _as_time(value: Any) -> Optional[datetime]:
    """A datetime from what a database or a test hands over. None stays None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            moment = datetime.fromisoformat(text.replace(" ", "T", 1))
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def age_seconds(value: Any, now: datetime) -> Optional[int]:
    """Seconds between a stamp and now. None when the stamp cannot be read."""
    moment = _as_time(value)
    if moment is None:
        return None
    return int((now - moment).total_seconds())


def decide(
    health: Iterable[Dict[str, Any]],
    open_rows: Iterable[Dict[str, Any]],
    now: Optional[datetime] = None,
    policy: Optional[Dict[str, Dict[str, int]]] = None,
) -> List[Dict[str, Any]]:
    """One instruction per project at most, in the order of PROJECTS.

    `health` is what project_loop_health returned: one row per project with
    last_event, errors_1h and open_instructions. `open_rows` is every
    project_instructions row whose state is open or taken.
    """
    moment = now or datetime.now(timezone.utc)
    limits = dict(POLICY)
    if policy:
        for name, values in policy.items():
            limits[name] = dict(values)

    by_project = {
        str(row.get("project") or "").strip(): row
        for row in health
        if isinstance(row, dict)
    }
    open_by_key = {}
    for row in open_rows:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("project") or "").strip(), str(row.get("action") or "").strip())
        open_by_key.setdefault(key, []).append(row)

    decided: List[Dict[str, Any]] = []
    for project in PROJECTS:
        row = by_project.get(project) or {}
        limits_for = limits.get(project) or POLICY[project]
        expected = int(limits_for["expected_seconds"])
        stuck_after = int(limits_for["instruction_limit_hours"]) * 3600

        action = ""
        reason = ""

        errors = int(row.get("errors_1h") or 0)
        if errors > 0:
            action = "errors_present"
            reason = "{} error(s) in the last hour".format(errors)
        else:
            oldest = None
            for key, rows in open_by_key.items():
                if key[0] != project:
                    continue
                for open_row in rows:
                    age = age_seconds(open_row.get("created_at"), moment)
                    if age is None:
                        continue
                    if oldest is None or age > oldest[0]:
                        oldest = (age, open_row)
            if oldest is not None and oldest[0] > stuck_after:
                action = "instruction_stuck"
                reason = "instruction {} is open after {:.1f}h, limit {}h".format(
                    oldest[1].get("id"), oldest[0] / 3600.0,
                    limits_for["instruction_limit_hours"])
            else:
                age = age_seconds(row.get("last_event"), moment)
                if age is None:
                    action = "heartbeat_missing"
                    reason = "no event on record for this project"
                elif age > expected:
                    action = "heartbeat_missing"
                    reason = "last event {}s ago, expected every {}s".format(age, expected)

        if not action:
            continue
        if open_by_key.get((project, action)):
            continue  # one open instruction per condition, never a second

        decided.append({
            "project": project,
            "action": action,
            "reason": reason,
            "payload": {
                "expected_seconds": expected,
                "instruction_limit_hours": int(limits_for["instruction_limit_hours"]),
                "errors_1h": errors,
                "last_event": str(row.get("last_event") or ""),
                "decided_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        })

    return decided


def main(argv: Optional[List[str]] = None) -> int:
    """`python3 -m honeycomb.loop run`: one review pass against the hub."""
    parser = argparse.ArgumentParser(
        prog="python3 -m honeycomb.loop",
        description="One review pass against the project loop hub. Off when "
                    "HUB_SUPABASE_URL or HUB_SUPABASE_KEY is not set.")
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--dry-run", action="store_true",
                        help="read the hub and print the decisions; write nothing")
    parser.add_argument("--json", action="store_true", help="print the whole result as JSON")
    args = parser.parse_args(argv)
    from honeycomb.hub_loop import main_run  # the network lives there, not here

    return main_run(dry_run=args.dry_run, as_json=args.json)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
