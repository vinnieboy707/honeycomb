# PURPOSE: Test file that checks test loop for honeycomb.
"""Tests for CELL LOOP — the event loop that is part of the spine.

The decision is pure Python, so it is tested here without a database. The
SQL that carries the same rules live is read as text, and a rule that drifts
out of the file fails its test.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import unittest
from datetime import datetime, timedelta, timezone

from honeycomb.loop import (
    ACTIONS,
    CLOSED,
    POLICY,
    PROJECTS,
    age_seconds,
    decide,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL = os.path.join(ROOT, "supabase", "sql", "project_loop.sql")
DOC = os.path.join(ROOT, "docs", "CONTRACT.md")
NOW = datetime(2026, 12, 12, 14, 0, 0, tzinfo=timezone.utc)


def read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def beat(project, seconds_ago, errors=0):
    return {
        "project": project,
        "last_event": NOW - timedelta(seconds=seconds_ago),
        "errors_1h": errors,
        "open_instructions": 0,
    }


def health(**by_project):
    """The view returns one row per project. Every test starts from that.

    A keyword replaces the quiet time for one project: health(relay=400) means
    relay last beat 400 seconds ago and the other three beat 10 seconds ago.
    """
    rows = []
    for name in PROJECTS:
        age = by_project.get(name, 10)
        errors = by_project.get(name + "_errors", 0)
        rows.append({
            "project": name,
            "last_event": None if age is None else NOW - timedelta(seconds=age),
            "errors_1h": errors,
            "open_instructions": 0,
        })
    return rows


def open_row(project, action, hours_ago=0, row_id=1):
    return {
        "id": row_id,
        "project": project,
        "action": action,
        "state": "open",
        "created_at": NOW - timedelta(hours=hours_ago),
    }


class TestProjects(unittest.TestCase):
    def test_every_project_in_the_view_is_checked_once(self):
        decided = decide(health(chronos=400, relay=1000), [], now=NOW)
        self.assertEqual([d["project"] for d in decided], ["chronos", "relay"])

    def test_the_four_project_names_are_exactly_those_four(self):
        self.assertEqual(PROJECTS, ("chronos", "block_recovery", "honeycomb", "relay"))
        self.assertEqual(set(POLICY), set(PROJECTS))

    def test_the_sql_and_the_document_name_the_same_four(self):
        for path in (SQL, DOC):
            text = read(path)
            for name in PROJECTS:
                self.assertIn(name, text, "{} is missing from {}".format(name, path))

    def test_the_three_actions_are_the_three_conditions(self):
        self.assertEqual(ACTIONS, ("errors_present", "instruction_stuck", "heartbeat_missing"))
        sql = read(SQL)
        for action in ACTIONS:
            self.assertIn(action, sql)


class TestClosedIsFinal(unittest.TestCase):
    def test_closed_states_are_the_three_terminal_ones(self):
        self.assertEqual(CLOSED, ("done", "failed", "cancelled"))

    def test_the_close_door_refuses_a_row_that_is_already_closed(self):
        sql = read(SQL)
        close = sql.split("function public.loop_instruction_close")[1]
        self.assertIn("already_closed", close)
        self.assertRegex(close, r"if v_row\.state in \('done', 'failed', 'cancelled'\)")
        # the update only touches a live row, so a closed row cannot be reopened
        self.assertIn("where id = p_id and state in ('open', 'taken')", close)

    def test_the_close_door_refuses_a_state_that_is_not_terminal(self):
        close = read(SQL).split("function public.loop_instruction_close")[1]
        self.assertIn("if v_state not in ('done', 'failed', 'cancelled')", close)
        self.assertIn("'bad_state'", close)


class TestNoDuplicate(unittest.TestCase):
    def test_a_second_instruction_is_refused_while_one_is_open(self):
        sql = read(SQL)
        writer = sql.split("function public.loop_instruction_write")[1]
        self.assertIn("already_open", writer)
        self.assertRegex(writer, r"state in \('open', 'taken'\)")

    def test_the_feedback_function_skips_a_condition_that_is_open(self):
        body = read(SQL).split("function public.loop_feedback")[1]
        self.assertIn("never a second instruction", body)
        self.assertIn("continue", body)
        self.assertRegex(body, r"state in \('open', 'taken'\)")

    def test_the_python_decision_skips_an_open_instruction(self):
        rows = health(honeycomb=3600)
        decided = decide(rows, [open_row("honeycomb", "heartbeat_missing")], now=NOW)
        self.assertEqual([d["project"] for d in decided], [])

    def test_a_different_condition_is_not_a_duplicate(self):
        rows = health(honeycomb=3600, honeycomb_errors=2)
        decided = decide(rows, [open_row("honeycomb", "heartbeat_missing")], now=NOW)
        self.assertEqual([d["action"] for d in decided], ["errors_present"])


class TestTheDecision(unittest.TestCase):
    def test_a_silent_project_produces_exactly_one_open_instruction(self):
        decided = decide(health(chronos=400), [], now=NOW)
        self.assertEqual(len(decided), 1)
        self.assertEqual(decided[0]["project"], "chronos")
        self.assertEqual(decided[0]["action"], "heartbeat_missing")
        self.assertIn("400s", decided[0]["reason"])

    def test_a_project_with_no_error_and_a_recent_beat_produces_none(self):
        decided = decide(health(relay=10), [], now=NOW)
        self.assertEqual(decided, [])

    def test_a_project_that_never_wrote_an_event_gets_an_instruction(self):
        decided = decide(health(block_recovery=None), [], now=NOW)
        self.assertEqual(len(decided), 1)
        self.assertEqual(decided[0]["project"], "block_recovery")
        self.assertIn("no event", decided[0]["reason"])

    def test_a_project_that_keeps_failing_is_named_with_its_error_count(self):
        decided = decide(health(chronos=5, chronos_errors=7), [], now=NOW)
        self.assertEqual(len(decided), 1)
        self.assertEqual(decided[0]["action"], "errors_present")
        self.assertIn("7 error", decided[0]["reason"])

    def test_one_decision_per_project_even_when_two_conditions_hold(self):
        rows = health(honeycomb=3600, honeycomb_errors=3)
        open_rows = [open_row("honeycomb", "heartbeat_missing", hours_ago=9)]
        decided = decide(rows, open_rows, now=NOW)
        self.assertEqual(len(decided), 1, "one instruction per project per run")
        self.assertEqual(decided[0]["action"], "errors_present")

    def test_an_instruction_older_than_its_limit_is_called_stuck(self):
        open_rows = [open_row("relay", "heartbeat_missing", hours_ago=5, row_id=42)]
        decided = decide(health(), open_rows, now=NOW)
        self.assertEqual(len(decided), 1)
        self.assertEqual(decided[0]["action"], "instruction_stuck")
        self.assertIn("42", decided[0]["reason"])

    def test_a_quiet_project_at_the_edge_is_not_called_silent(self):
        expected = POLICY["chronos"]["expected_seconds"]
        decided = decide(health(chronos=expected), [], now=NOW)
        self.assertEqual(decided, [])

    def test_the_age_helper_reads_a_database_stamp_and_refuses_garbage(self):
        self.assertEqual(age_seconds(NOW - timedelta(seconds=30), NOW), 30)
        self.assertIsNone(age_seconds("not a time", NOW))
        self.assertIsNone(age_seconds(None, NOW))


if __name__ == "__main__":
    unittest.main()
