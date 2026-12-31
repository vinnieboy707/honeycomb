# PURPOSE: CELL LOOP RUN — Honeycomb reviews the hub: step 7 of the project loop.
"""CELL LOOP RUN — Honeycomb reviews the hub: step 7 of the project loop.

One pass, every five minutes, from `systemd/honeycomb-loop@.timer`:

    python3 -m honeycomb.loop run              one pass, writes to the hub
    python3 -m honeycomb.loop run --dry-run    reads, prints, writes nothing

What one pass does, in order:

    1. read `loop_health`, the open `project_instructions` and the last hour
       of `project_events` from the hub
    2. for each other project whose state is `errors`, `quiet` or `stuck`, the
       VP decides, and at most one instruction per project and action goes out
       through `loop_instruction_write`
    3. pick up Honeycomb's own open `escalate` instructions, act on each one
       (a `finding`, or a `proposal` for the owner), and close it through
       `loop_instruction_close`
    4. write Honeycomb's own heartbeat

The hub's states `errors`, `stuck` and `quiet` are the same three conditions
that `loop.decide()` finds, counted by the view instead of in Python. For
`errors` and `quiet` the action names are the hub timer's (`investigate`,
`restart`, see `STATE_ACTION`), so the two writers never duplicate each other.

Never a money action. The VP never instructs a trade, a go-live or funding.
When the only way forward is one of those (a money instruction sits stuck, or
an escalation asks for one), it is raised to the owner as a `proposal` event,
severity `warn`, with the A to D question from `VP.escalate()` and no default.

Off when `HUB_SUPABASE_URL` or `HUB_SUPABASE_KEY` is not set: one line, exit 0.
Every event carries an idempotency key, so a pass that runs twice writes once.
Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from honeycomb.hub import HubClient, HubUnavailable, from_env
from honeycomb.loop import age_seconds
from honeycomb.vp import VP, VPRefused

__all__ = [
    "SELF",
    "SENDER",
    "STATE_ACTION",
    "is_money",
    "plan",
    "run",
    "main_run",
]

SELF = "honeycomb"        # the project this head writes as
SENDER = "honeycomb_vp"   # from_actor on every instruction it writes
ESCALATE = "escalate"     # the action the hub's timer sends to this project

# The hub's state -> the action name. `errors` and `quiet` use the same names
# as the hub's own timer (`loop_feedback()` in chronos-console: `investigate`,
# `restart`), so the hub's one-open-instruction-per-action rule keeps the two
# writers from ever sending the same project two instructions for one problem.
# `stuck` keeps the loop.ACTIONS name: the hub answers a stuck instruction by
# escalating to this head, not by writing to the stuck project.
STATE_ACTION: Dict[str, str] = {
    "errors": "investigate",
    "stuck": "instruction_stuck",
    "quiet": "restart",
}
assert set(STATE_ACTION) == {"errors", "stuck", "quiet"}

# A money action, by its whole name or by one of its words. The VP never
# writes one; it raises it to the owner.
MONEY_NAMES = frozenset({"go_live", "cap_raise", "floor_cut", "mainnet"})
MONEY_WORDS = frozenset({
    "trade", "trades", "trading", "fund", "funds", "funding", "withdraw",
    "transfer", "deposit", "swap", "spend", "pay", "payment", "buy", "sell",
    "execute", "execution", "live", "sign", "send",
})


def is_money(*texts: Any) -> bool:
    """True when any action name given is, or contains, a money word."""
    for text in texts:
        name = str(text or "").strip().lower()
        if not name:
            continue
        if name in MONEY_NAMES:
            return True
        if set(re.split(r"[^a-z0-9]+", name)) & MONEY_WORDS:
            return True
    return False


def _stamp(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def _payload_of(row: Dict[str, Any]) -> Dict[str, Any]:
    payload = row.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = {}
    return payload if isinstance(payload, dict) else {}


def plan(health: Iterable[Dict[str, Any]], open_rows: Iterable[Dict[str, Any]],
         events: Iterable[Dict[str, Any]], now: datetime) -> List[Dict[str, Any]]:
    """What the VP should do for each project, pure: no network, no clock.

    One item per project in state errors, quiet or stuck (never this head
    itself). `step` is `instruct`, `propose` (a money action, to the owner) or
    `skip` (an instruction for that action is already open).
    """
    opened = [row for row in open_rows if isinstance(row, dict)]
    recent = [row for row in events if isinstance(row, dict)]
    items: List[Dict[str, Any]] = []
    for row in health:
        if not isinstance(row, dict):
            continue
        project = str(row.get("project") or "").strip()
        state = str(row.get("state") or "").strip()
        if not project or project == SELF or state not in STATE_ACTION:
            continue
        action = STATE_ACTION[state]
        mine = [r for r in opened if str(r.get("to_project") or "") == project]
        payload: Dict[str, Any] = {
            "state": state,
            "decided_by": "CELL VP",
            "decided_at": _stamp(now),
            "quiet_seconds": row.get("quiet_seconds"),
            "expected_seconds": row.get("expected_seconds"),
            "errors_last_hour": row.get("errors_last_hour"),
            "open_instructions": row.get("open_instructions"),
        }
        step = "instruct"
        if state == "errors":
            errors = [e for e in recent if str(e.get("project") or "") == project
                      and str(e.get("severity") or "") in ("error", "fatal")]
            subjects = [str(e.get("subject") or "")[:80] for e in errors[:3]]
            payload["recent_errors"] = [{"id": e.get("id"), "kind": e.get("kind"),
                                         "subject": str(e.get("subject") or "")[:120]}
                                        for e in errors[:5]]
            reason = "{} error(s) in the last hour".format(int(row.get("errors_last_hour") or 0))
            if subjects:
                reason += ": " + "; ".join(subjects)
        elif state == "quiet":
            quiet = row.get("quiet_seconds")
            reason = ("no heartbeat on record" if quiet is None else
                      "last heartbeat {}s ago, expected every {}s".format(
                          quiet, row.get("expected_seconds")))
        else:
            oldest = None
            for r in mine:
                age = age_seconds(r.get("created_at"), now)
                if age is not None and (oldest is None or age > oldest[0]):
                    oldest = (age, r)
            if oldest is None:
                reason = "an open instruction is past its limit"
            else:
                held = oldest[1]
                payload["stuck_instruction"] = {"id": held.get("id"), "action": held.get("action"),
                                                "age_seconds": oldest[0]}
                reason = "instruction {} ({}) open for {:.1f}h".format(
                    held.get("id"), held.get("action"), oldest[0] / 3600.0)
                if is_money(held.get("action"), _payload_of(held).get("action")):
                    step = "propose"
        if step == "instruct" and any(str(r.get("action") or "") == action for r in mine):
            step = "skip"
        items.append({"project": project, "state": state, "action": action,
                      "reason": reason[:500], "payload": payload, "step": step})
    return items


def _proposal(vp: VP, title: str, question: str) -> Dict[str, Any]:
    asked = vp.escalate({
        "title": title[:150],
        "question": question[:300],
        "options": [
            "Do it yourself, from the portal, after reading the numbers",
            "Refuse it: close the instruction as refused",
            "Leave it open and look again on the next report",
        ],
    })
    return {"question": asked["message"], "letters": asked["letters"], "default": None}


def run(client: Optional[HubClient], now: Optional[datetime] = None, dry_run: bool = False,
        vp: Optional[VP] = None) -> Dict[str, Any]:
    """One pass. Returns what it read, decided and wrote; never the key."""
    if client is None:
        return {"off": True, "ok": True,
                "line": "loop off: HUB_SUPABASE_URL and HUB_SUPABASE_KEY are not both set"}
    moment = now or datetime.now(timezone.utc)
    cell = vp or VP()
    stamp = moment.strftime("%Y%m%dT%H%M")
    correlation = str(uuid.uuid4())
    out: Dict[str, Any] = {"off": False, "ok": True, "dry_run": dry_run, "instructed": [],
                           "skipped": [], "proposed": [], "refused": [], "escalations": [],
                           "failures": [], "heartbeat": None}

    try:
        health = client.select("loop_health", {"select": "*", "order": "project.asc"})
        open_rows = client.select("project_instructions", {
            "select": "id,created_at,to_project,from_actor,action,reason,payload,status",
            "status": "eq.open", "order": "created_at.asc", "limit": "500"})
        events = client.select("project_events", {
            "select": "id,ts,project,kind,severity,mode,subject",
            "ts": "gte." + _stamp(moment - timedelta(hours=1)),
            "order": "ts.desc", "limit": "200"})
    except HubUnavailable as error:
        out["ok"] = False
        out["failures"].append({"step": "read", "code": error.code})
        return out
    out["read"] = {"projects": len(health), "open_instructions": len(open_rows),
                   "events_last_hour": len(events)}

    def write_event(kind: str, severity: str, subject: str, payload: Dict[str, Any],
                    key: str) -> Optional[Dict[str, Any]]:
        if dry_run:
            return {"ok": True, "dry_run": True, "kind": kind, "key": key}
        try:
            answer = client.event(SELF, kind, severity, "live", subject, payload, key, correlation)
        except HubUnavailable as error:
            out["failures"].append({"step": kind, "key": key, "code": error.code})
            return None
        if not answer.get("ok"):
            out["failures"].append({"step": kind, "key": key, "code": answer.get("code")})
            return None
        return answer

    # 2. the VP decides on each project that is not ok
    for item in plan(health, open_rows, events, moment):
        target = "{}:{}".format(item["project"], item["action"])
        if item["step"] == "skip":
            out["skipped"].append({"target": target, "code": "already_open"})
            continue
        if item["step"] == "propose":
            held = item["payload"].get("stuck_instruction") or {}
            body = dict(item["payload"])
            body.update(_proposal(cell, "Owner decision: {} {}".format(item["project"], held.get("action")),
                                  "A money instruction is stuck: {}. The VP does not act on money.".format(
                                      item["reason"])))
            answer = write_event("proposal", "warn",
                                 "owner decision: {} {} is stuck".format(item["project"], held.get("action")),
                                 body, "vp:proposal:{}:{}".format(item["project"], held.get("id")))
            if answer is not None:
                out["proposed"].append({"target": target, "event": answer.get("id"),
                                        "duplicate": answer.get("duplicate")})
            continue
        if is_money(item["action"]):  # never reached by the three actions; a guard
            out["refused"].append({"target": target, "code": "money_action"})
            continue
        decision = cell.decide({"class": "config", "kind": "loop_instruction",
                                "target": target, "reason": item["reason"]})
        if not decision.allowed:
            out["refused"].append({"target": target, "code": decision.code})
            continue
        if dry_run:
            out["instructed"].append({"target": target, "reason": item["reason"], "dry_run": True})
            continue
        try:
            answer = client.instruct(item["project"], SENDER, item["action"], item["reason"],
                                     item["payload"], correlation)
        except HubUnavailable as error:
            out["failures"].append({"step": "instruct", "target": target, "code": error.code})
            continue
        if answer.get("ok"):
            out["instructed"].append({"target": target, "id": answer.get("id")})
        elif answer.get("code") == "already_open":
            out["skipped"].append({"target": target, "code": "already_open", "id": answer.get("id")})
        else:
            out["failures"].append({"step": "instruct", "target": target, "code": answer.get("code")})

    # 3. this head's own escalations: act, then close each one
    by_project = {str(r.get("project") or ""): r for r in health if isinstance(r, dict)}
    for row in open_rows:
        if str(row.get("to_project") or "") != SELF or str(row.get("action") or "") != ESCALATE:
            continue
        ident = row.get("id")
        asked = _payload_of(row)
        about = str(asked.get("project") or asked.get("to_project") or "").strip()
        wanted = str(asked.get("action") or asked.get("requested_action") or "").strip()
        state = by_project.get(about, {}).get("state")
        base = {"instruction_id": ident, "from": row.get("from_actor"),
                "reason": str(row.get("reason") or "")[:300], "project": about or None,
                "project_state": state, "asked_action": wanted or None}
        if is_money(wanted, asked.get("kind")):
            kind, severity = "proposal", "warn"
            body = dict(base)
            body.update(_proposal(cell, "Owner decision: {} {}".format(about or "a project", wanted),
                                  "The hub escalated a money action: {}. The VP does not act on money.".format(
                                      str(row.get("reason") or wanted)[:200])))
            subject = "owner decision: {} asks for {}".format(about or "a project", wanted)
            result_status = "escalated_to_owner"
        else:
            kind, severity = "finding", "warn"
            body = dict(base)
            body["recent_events"] = [
                {"id": e.get("id"), "kind": e.get("kind"), "severity": e.get("severity"),
                 "subject": str(e.get("subject") or "")[:120]}
                for e in events if str(e.get("project") or "") == about][:5]
            body["verdict"] = ("{} is {}; the VP reviewed the last hour and records it".format(about, state)
                               if about else "the escalation names no project; recorded as read")
            subject = "VP review of escalation {}: {} is {}".format(ident, about or "?", state or "unknown")
            result_status = "reviewed"
        answer = write_event(kind, severity, subject, body, "escalate:{}:{}".format(ident, kind))
        if answer is None:
            continue  # left open: the next pass tries again
        entry = {"instruction": ident, "kind": kind, "event": answer.get("id")}
        if not dry_run:
            try:
                closed = client.close(int(ident), SELF, "done",
                                      {"by": "CELL VP", "outcome": result_status,
                                       "event_id": answer.get("id"), "event_kind": kind})
            except HubUnavailable as error:
                out["failures"].append({"step": "close", "instruction": ident, "code": error.code})
                continue
            if not closed.get("ok") and closed.get("code") != "already_closed":
                out["failures"].append({"step": "close", "instruction": ident, "code": closed.get("code")})
                continue
            entry["closed"] = closed.get("status") or closed.get("code")
        out["escalations"].append(entry)

    # 4. this head's own heartbeat, then one alert if anything failed
    summary = {"instructed": len(out["instructed"]), "skipped": len(out["skipped"]),
               "proposed": len(out["proposed"]), "refused": len(out["refused"]),
               "escalations": len(out["escalations"]), "failures": len(out["failures"]),
               "read": out["read"]}
    beat = write_event("heartbeat", "info", "honeycomb review pass", summary, "heartbeat:" + stamp)
    out["heartbeat"] = None if beat is None else beat.get("id", "dry_run")
    if out["failures"]:
        write_event("alert", "warn", "honeycomb review pass: {} write(s) failed".format(len(out["failures"])),
                    {"failures": out["failures"][:10]}, "alert:" + stamp)
        out["ok"] = False
    return out


def _line(result: Dict[str, Any]) -> str:
    if result.get("off"):
        return result["line"]
    if "read" not in result:
        return "loop run: hub read failed: {}".format(
            ", ".join(str(f.get("code")) for f in result["failures"]))
    return ("loop run{}: {} project(s), {} open instruction(s); instructed {}, already open {}, "
            "to the owner {}, refused {}, escalations closed {}, failures {}, heartbeat {}").format(
        " (dry run, nothing written)" if result.get("dry_run") else "",
        result["read"]["projects"], result["read"]["open_instructions"],
        len(result["instructed"]), len(result["skipped"]), len(result["proposed"]),
        len(result["refused"]), len(result["escalations"]), len(result["failures"]),
        result["heartbeat"])


def main_run(dry_run: bool = False, as_json: bool = False, env: Optional[Dict[str, str]] = None) -> int:
    try:
        result = run(from_env(env), dry_run=dry_run)
    except VPRefused as error:
        print("loop run: the VP refused: {}".format(error.code))
        return 1
    print(json.dumps(result, sort_keys=True, default=str) if as_json else _line(result))
    return 0 if result.get("ok") else 1
