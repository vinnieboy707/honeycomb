# PURPOSE: Test file that checks test hub loop for honeycomb.
"""Tests for the review pass against the project loop hub (honeycomb/hub_loop.py).

The hub here is `DoorsHub`, an in-memory stand-in that keeps the three door
rules of chronos-console `server/migrations/2026-12-14-project-loop.sql`:
a kind outside the project's list is refused, an idempotency key is stored
once, one open instruction per project and action, a close happens once and
only by the project the instruction is for. It stands in for the hub's REST
API; `tests/test_hub_http.py` runs the real client against a local HTTP
server, and the PR says how the owner proves the live hub with one command.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

from honeycomb import hub_loop
from honeycomb.hub import HubUnavailable, from_env
from honeycomb.loop import ACTIONS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)

KINDS = {
    "chronos": {"heartbeat", "opportunity", "shadow_run", "execution", "study_result",
                "mode_change", "alert", "status"},
    "honeycomb": {"heartbeat", "finding", "proposal", "vote", "alert", "status"},
    "research": {"heartbeat", "finding", "rival_seen", "plan", "alert", "status"},
}


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


class DoorsHub:
    """The hub's tables and doors, in memory, with the migration's rules."""

    def __init__(self, health, instructions=(), events=(), fail_reads=False):
        self.health = [dict(row) for row in health]
        self.instructions = [dict(row) for row in instructions]
        self.events = [dict(row) for row in events]
        self.fail_reads = fail_reads
        self.next_id = 1000
        self.calls = []

    def select(self, relation, query):
        self.calls.append(("select", relation))
        if self.fail_reads:
            raise HubUnavailable("unreachable", relation)
        if relation == "loop_health":
            return [dict(row) for row in self.health]
        if relation == "project_instructions":
            return [dict(row) for row in self.instructions if row["status"] == "open"]
        if relation == "project_events":
            return [dict(row) for row in self.events]
        raise AssertionError(relation)

    def event(self, project, kind, severity, mode, subject, payload, key, correlation=None):
        self.calls.append(("event", kind, key))
        if kind not in KINDS.get(project, set()):
            return {"ok": False, "code": "kind_not_allowed"}
        if mode not in ("live", "shadow", "mock"):
            return {"ok": False, "code": "bad_mode"}
        for row in self.events:
            if row["project"] == project and row.get("idempotency_key") == key:
                return {"ok": True, "id": row["id"], "duplicate": True}
        self.next_id += 1
        self.events.append({"id": self.next_id, "project": project, "kind": kind,
                            "severity": severity, "mode": mode, "subject": subject,
                            "payload": payload, "idempotency_key": key})
        return {"ok": True, "id": self.next_id, "duplicate": False}

    def instruct(self, to_project, sender, action, reason, payload, correlation=None):
        self.calls.append(("instruct", to_project, action))
        for row in self.instructions:
            if row["to_project"] == to_project and row["action"] == action and row["status"] == "open":
                return {"ok": False, "code": "already_open", "id": row["id"]}
        self.next_id += 1
        self.instructions.append({"id": self.next_id, "to_project": to_project, "from_actor": sender,
                                  "action": action, "reason": reason, "payload": payload,
                                  "status": "open", "created_at": iso(NOW)})
        return {"ok": True, "id": self.next_id}

    def close(self, ident, project, status, result):
        self.calls.append(("close", ident, status))
        if status not in ("done", "refused"):
            return {"ok": False, "code": "bad_status"}
        for row in self.instructions:
            if row["id"] == ident:
                if row["to_project"] != project:
                    return {"ok": False, "code": "not_yours"}
                if row["status"] != "open":
                    return {"ok": False, "code": "already_closed"}
                row["status"] = status
                row["result"] = result
                return {"ok": True, "id": ident, "status": status}
        return {"ok": False, "code": "unknown_instruction"}

    def written(self, kind):
        return [row for row in self.events if row["project"] == "honeycomb" and row["kind"] == kind]


def health_row(project, state, **extra):
    row = {"project": project, "state": state, "enabled": True, "expected_seconds": 300,
           "quiet_seconds": 10, "errors_last_hour": 0, "open_instructions": 0}
    row.update(extra)
    return row


ALL_OK = [health_row(name, "ok") for name in ("chronos", "keeper", "honeycomb", "research", "relay")]


class TestThePlan(unittest.TestCase):
    def test_errors_and_quiet_use_the_hub_timer_names_so_nothing_is_sent_twice(self):
        self.assertEqual(hub_loop.STATE_ACTION["errors"], "investigate")
        self.assertEqual(hub_loop.STATE_ACTION["quiet"], "restart")
        self.assertEqual(hub_loop.STATE_ACTION["stuck"], "instruction_stuck")

    def test_only_errors_quiet_and_stuck_are_acted_on_and_never_this_head(self):
        health = [health_row("chronos", "errors", errors_last_hour=2),
                  health_row("keeper", "quiet", quiet_seconds=900),
                  health_row("research", "ok"),
                  health_row("portal", "unwatched"),
                  health_row("relay", "disabled"),
                  health_row("honeycomb", "quiet", quiet_seconds=5000)]
        items = hub_loop.plan(health, [], [], NOW)
        self.assertEqual([(i["project"], i["action"]) for i in items],
                         [("chronos", "investigate"), ("keeper", "restart")])

    def test_an_open_instruction_for_the_same_action_is_skipped(self):
        open_rows = [{"id": 7, "to_project": "keeper", "action": "restart",
                      "created_at": iso(NOW - timedelta(minutes=3)), "status": "open"}]
        items = hub_loop.plan([health_row("keeper", "quiet", quiet_seconds=900)], open_rows, [], NOW)
        self.assertEqual(items[0]["step"], "skip")

    def test_the_errors_reason_names_the_recent_error_subjects(self):
        events = [{"id": 1, "project": "chronos", "severity": "error", "kind": "alert",
                   "subject": "rpc refused"},
                  {"id": 2, "project": "chronos", "severity": "info", "kind": "heartbeat",
                   "subject": "beat"}]
        item = hub_loop.plan([health_row("chronos", "errors", errors_last_hour=1)], [], events, NOW)[0]
        self.assertIn("rpc refused", item["reason"])
        self.assertEqual([e["id"] for e in item["payload"]["recent_errors"]], [1])

    def test_a_stuck_money_instruction_goes_to_the_owner_not_back_out(self):
        open_rows = [{"id": 9, "to_project": "chronos", "action": "go_live",
                      "created_at": iso(NOW - timedelta(hours=5)), "status": "open"}]
        item = hub_loop.plan([health_row("chronos", "stuck")], open_rows, [], NOW)[0]
        self.assertEqual(item["step"], "propose")
        self.assertEqual(item["payload"]["stuck_instruction"]["id"], 9)

    def test_money_words(self):
        for name in ("trade", "go_live", "funding", "fund_wallet", "withdraw_profit",
                     "cap_raise", "execute_route"):
            self.assertTrue(hub_loop.is_money(name), name)
        for name in ACTIONS + ("escalate", "restart", "rotate_rpc", ""):
            self.assertFalse(hub_loop.is_money(name), name)


class TestOnePass(unittest.TestCase):
    def test_off_when_the_env_is_not_set(self):
        self.assertIsNone(from_env({}))
        self.assertIsNone(from_env({"HUB_SUPABASE_URL": "https://x.supabase.co"}))
        out = io.StringIO()
        with redirect_stdout(out):
            code = hub_loop.main_run(env={})
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().count("\n"), 1)
        self.assertIn("loop off", out.getvalue())

    def test_the_command_line_is_off_without_the_env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("HUB_SUPABASE")}
        done = subprocess.run([sys.executable, "-m", "honeycomb.loop", "run"], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip().splitlines(),
                         ["loop off: HUB_SUPABASE_URL and HUB_SUPABASE_KEY are not both set"])

    def test_a_healthy_hub_gets_only_a_heartbeat(self):
        hub = DoorsHub(ALL_OK)
        result = hub_loop.run(hub, now=NOW)
        self.assertTrue(result["ok"])
        self.assertEqual([c[0] for c in hub.calls if c[0] != "select"], ["event"])
        beats = hub.written("heartbeat")
        self.assertEqual(len(beats), 1)
        self.assertEqual(beats[0]["idempotency_key"], "heartbeat:20261215T1200")
        self.assertEqual(beats[0]["mode"], "live")

    def test_one_instruction_per_project_and_action_and_a_second_pass_adds_none(self):
        health = [health_row("chronos", "errors", errors_last_hour=3),
                  health_row("keeper", "quiet", quiet_seconds=900),
                  health_row("honeycomb", "ok")]
        hub = DoorsHub(health)
        first = hub_loop.run(hub, now=NOW)
        self.assertEqual(sorted(i["target"] for i in first["instructed"]),
                         ["chronos:investigate", "keeper:restart"])
        for row in hub.instructions:
            self.assertEqual(row["from_actor"], "honeycomb_vp")
            self.assertEqual(row["payload"]["decided_by"], "CELL VP")
        second = hub_loop.run(hub, now=NOW)
        self.assertEqual(second["instructed"], [])
        self.assertEqual(len(second["skipped"]), 2)
        self.assertEqual(len([r for r in hub.instructions if r["status"] == "open"]), 2)
        self.assertEqual(len(hub.written("heartbeat")), 1, "same minute, same key, one row")

    def test_the_door_saying_already_open_is_a_skip_not_a_failure(self):
        hub = DoorsHub([health_row("keeper", "quiet", quiet_seconds=900)])
        hub.instructions.append({"id": 5, "to_project": "keeper", "action": "restart",
                                 "status": "open", "created_at": iso(NOW)})
        hub.select = lambda relation, query: ([] if relation != "loop_health"
                                              else [health_row("keeper", "quiet", quiet_seconds=900)])
        result = hub_loop.run(hub, now=NOW)
        self.assertTrue(result["ok"])
        self.assertEqual(result["skipped"], [{"target": "keeper:restart",
                                              "code": "already_open", "id": 5}])

    def test_a_stuck_money_instruction_is_a_proposal_to_the_owner_and_no_instruction(self):
        hub = DoorsHub([health_row("chronos", "stuck")], instructions=[
            {"id": 9, "to_project": "chronos", "from_actor": "owner", "action": "go_live",
             "status": "open", "created_at": iso(NOW - timedelta(hours=5)), "payload": {}}])
        result = hub_loop.run(hub, now=NOW)
        self.assertEqual(result["instructed"], [])
        self.assertNotIn("instruct", [c[0] for c in hub.calls])
        proposals = hub.written("proposal")
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["severity"], "warn")
        self.assertEqual(proposals[0]["idempotency_key"], "vp:proposal:chronos:9")
        self.assertIsNone(proposals[0]["payload"]["default"])
        self.assertIn("A: ", proposals[0]["payload"]["question"])
        hub_loop.run(hub, now=NOW + timedelta(minutes=5))
        self.assertEqual(len(hub.written("proposal")), 1, "the same proposal is written once")

    def test_an_escalation_is_reviewed_written_and_closed_once(self):
        hub = DoorsHub([health_row("keeper", "errors", errors_last_hour=4)], instructions=[
            {"id": 21, "to_project": "honeycomb", "from_actor": "loop_feedback", "action": "escalate",
             "reason": "keeper errors for 3 passes", "payload": {"project": "keeper",
                                                                 "action": "errors_present"},
             "status": "open", "created_at": iso(NOW)}])
        result = hub_loop.run(hub, now=NOW)
        self.assertTrue(result["ok"], result["failures"])
        findings = hub.written("finding")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["idempotency_key"], "escalate:21:finding")
        self.assertEqual(findings[0]["payload"]["project_state"], "errors")
        row = [r for r in hub.instructions if r["id"] == 21][0]
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["result"]["event_id"], findings[0]["id"])
        self.assertIn(("close", 21, "done"), hub.calls)
        again = hub_loop.run(hub, now=NOW + timedelta(minutes=5))
        self.assertEqual(again["escalations"], [])

    def test_an_escalation_that_asks_for_money_becomes_a_proposal(self):
        hub = DoorsHub(ALL_OK, instructions=[
            {"id": 22, "to_project": "honeycomb", "from_actor": "loop_feedback", "action": "escalate",
             "reason": "chronos asks to trade", "payload": {"project": "chronos", "action": "trade"},
             "status": "open", "created_at": iso(NOW)}])
        result = hub_loop.run(hub, now=NOW)
        self.assertEqual(hub.written("finding"), [])
        proposal = hub.written("proposal")[0]
        self.assertEqual(proposal["severity"], "warn")
        self.assertEqual(proposal["idempotency_key"], "escalate:22:proposal")
        self.assertEqual([r for r in hub.instructions if r["id"] == 22][0]["result"]["outcome"],
                         "escalated_to_owner")
        self.assertEqual(result["escalations"][0]["kind"], "proposal")
        self.assertNotIn("instruct", [c[0] for c in hub.calls])

    def test_an_escalation_whose_event_fails_stays_open_and_the_pass_says_so(self):
        hub = DoorsHub(ALL_OK, instructions=[
            {"id": 23, "to_project": "honeycomb", "action": "escalate", "reason": "x",
             "payload": {"project": "keeper"}, "status": "open", "created_at": iso(NOW)}])
        real = hub.event

        def refuse_findings(project, kind, *rest):
            if kind == "finding":
                return {"ok": False, "code": "bad_field"}
            return real(project, kind, *rest)

        hub.event = refuse_findings
        result = hub_loop.run(hub, now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual([r for r in hub.instructions if r["id"] == 23][0]["status"], "open")
        self.assertEqual(len(hub.written("alert")), 1)

    def test_an_escalation_for_another_project_is_not_picked_up(self):
        hub = DoorsHub(ALL_OK, instructions=[
            {"id": 24, "to_project": "chronos", "action": "escalate", "reason": "x",
             "payload": {}, "status": "open", "created_at": iso(NOW)}])
        hub_loop.run(hub, now=NOW)
        self.assertNotIn("close", [c[0] for c in hub.calls])

    def test_an_unreachable_hub_writes_nothing_and_exits_red(self):
        hub = DoorsHub(ALL_OK, fail_reads=True)
        result = hub_loop.run(hub, now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual([c[0] for c in hub.calls], ["select"])

    def test_dry_run_reads_and_writes_nothing(self):
        hub = DoorsHub([health_row("chronos", "errors", errors_last_hour=1)], instructions=[
            {"id": 25, "to_project": "honeycomb", "action": "escalate", "reason": "x",
             "payload": {"project": "chronos"}, "status": "open", "created_at": iso(NOW)}])
        result = hub_loop.run(hub, now=NOW, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertEqual(len(result["instructed"]), 1)
        self.assertEqual({c[0] for c in hub.calls}, {"select"})

    def test_every_event_this_head_writes_carries_a_key(self):
        hub = DoorsHub([health_row("chronos", "stuck")], instructions=[
            {"id": 9, "to_project": "chronos", "action": "trade", "status": "open",
             "created_at": iso(NOW - timedelta(hours=5)), "payload": {}},
            {"id": 26, "to_project": "honeycomb", "action": "escalate", "reason": "x",
             "payload": {"project": "chronos"}, "status": "open", "created_at": iso(NOW)}])
        hub_loop.run(hub, now=NOW)
        mine = [row for row in hub.events if row["project"] == "honeycomb"]
        self.assertGreaterEqual(len(mine), 3)
        for row in mine:
            self.assertTrue(row["idempotency_key"])
            self.assertLessEqual(len(row["idempotency_key"]), 128)


if __name__ == "__main__":
    unittest.main()
