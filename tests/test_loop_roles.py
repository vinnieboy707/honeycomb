# PURPOSE: Test file that checks test loop roles for honeycomb.
"""Tests for the role mapping that lets a project write at all.

A project name is not a cell role, and the token check is not widened to make
it one. Each project borrows one of the five existing roles, and the door
derives the cell name itself, so a token for one project cannot write for
another. These tests read the SQL that carries the rule.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import unittest

from honeycomb.loop import (
    CELL_ROLES,
    LOCAL_PROJECTS,
    PROJECTS,
    ROLES,
    TRUSTED_CALLERS,
    cell_name,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_PATH = os.path.join(ROOT, "supabase", "sql", "project_loop.sql")
DOC_PATH = os.path.join(ROOT, "docs", "CONTRACT.md")

MAPPING = {
    "chronos": "executor",
    "block_recovery": "maintenance",
    "honeycomb": "research",
    "relay": "rotator",
}

DOORS = ("loop_event_write", "loop_instruction_write", "loop_instruction_close")


def read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def door_body(sql, name):
    """The body of one function, from its create line to the end of the block."""
    start = sql.index("function public." + name)
    return sql[start:sql.index("end $fn$;", start)]


class TestTheMapping(unittest.TestCase):
    def test_the_mapping_is_one_role_per_project(self):
        self.assertEqual(ROLES, MAPPING)

    def test_the_four_projects_are_the_spine_projects(self):
        self.assertEqual(set(MAPPING), set(PROJECTS))

    def test_every_role_is_one_of_the_five_the_check_allows(self):
        self.assertEqual(CELL_ROLES,
                         ("executor", "hunter", "research", "maintenance", "rotator"))
        for project, role in MAPPING.items():
            self.assertIn(role, CELL_ROLES, project)

    def test_a_project_name_is_never_itself_a_role(self):
        for project in PROJECTS:
            self.assertNotIn(project, CELL_ROLES)

    def test_the_cell_name_is_derived_and_upper(self):
        self.assertEqual(cell_name("chronos"), "CELL CHRONOS")
        self.assertEqual(cell_name(" block_recovery "), "CELL BLOCK_RECOVERY")

    def test_the_policy_table_holds_the_mapping(self):
        sql = read(SQL_PATH)
        self.assertRegex(sql, r"role\s+text not null")
        self.assertIn("not a new role", sql)
        for project, role in MAPPING.items():
            self.assertRegex(
                sql, r"\('{0}', '{1}',".format(re.escape(project), role),
                "{} is not mapped to {} in the seed".format(project, role))

    def test_the_document_names_every_pair(self):
        doc = read(DOC_PATH)
        for project, role in MAPPING.items():
            self.assertIn("`{}` | `{}`".format(project, role), doc)


class TestOneTokenCannotBeAnother(unittest.TestCase):
    def test_one_project_token_cannot_write_for_another(self):
        """The core rule: the cell comes from the project, never from a caller."""
        sql = read(SQL_PATH)
        for door in DOORS:
            body = door_body(sql, door)
            self.assertRegex(
                body, r"v_cell\s*:=\s*'CELL '\s*\|\|\s*upper\(",
                "{} does not derive the cell from the project".format(door))
            self.assertRegex(
                body, r"council_gate\(v_cell, p_token\)",
                "{} does not check the token against the derived cell".format(door))
            self.assertNotRegex(
                body, r"council_gate\(p_cell",
                "{} takes the cell from the caller".format(door))

    def test_no_door_takes_a_cell_or_a_role_from_the_caller(self):
        sql = read(SQL_PATH)
        for door in DOORS:
            signature = sql[sql.index("function public." + door):
                            sql.index(") returns jsonb", sql.index("function public." + door))]
            self.assertNotIn("p_cell", signature, door)
            self.assertNotIn("p_role", signature, door)

    def test_every_door_checks_the_mapped_role_and_refuses_bad_role(self):
        sql = read(SQL_PATH)
        for door in DOORS:
            body = door_body(sql, door)
            self.assertIn("from public.project_loop_policy where project", body, door)
            self.assertIn("'bad_role'", body, door)
            self.assertRegex(body, r"c\.role = v_role", door)

    def test_the_gate_comes_before_the_write_in_every_door(self):
        sql = read(SQL_PATH)
        for door in ("loop_event_write", "loop_instruction_write"):
            body = door_body(sql, door)
            gate = body.index("council_gate(v_cell, p_token)")
            write = body.index("insert into public.")
            self.assertLess(gate, write, "{} writes before the gate".format(door))


class TestTrust(unittest.TestCase):
    """Trust is where the code runs, not which project it claims to be."""

    def test_the_local_projects_are_the_three_on_his_own_machines(self):
        self.assertEqual(LOCAL_PROJECTS, ("chronos", "block_recovery", "honeycomb"))
        self.assertNotIn("relay", LOCAL_PROJECTS, "the relay is the external caller")

    def test_the_trusted_callers_are_the_service_key_and_its_owner(self):
        self.assertEqual(TRUSTED_CALLERS,
                         ("service_role", "postgres", "supabase_admin"))

    def test_the_sql_marks_exactly_the_three_local_projects_as_trusted(self):
        sql = read(SQL_PATH)
        self.assertRegex(sql, r"trusted_local\s+boolean not null default false")
        for project in LOCAL_PROJECTS:
            self.assertRegex(sql, r"\('{}', '\w+', true,".format(project),
                             "{} is not trusted local".format(project))
        self.assertRegex(sql, r"\('relay', 'rotator', false,")

    def test_a_service_role_write_names_its_project_and_needs_no_token(self):
        """The row still names the project; only the cell check is skipped."""
        sql = read(SQL_PATH)
        for door in DOORS:
            body = door_body(sql, door)
            self.assertIn("current_setting('role'", body, door)
            self.assertIn("trusted_local", body, door)
            self.assertIn("coalesce(v_local, false)", body, door)
        event = door_body(sql, "loop_event_write")
        self.assertIn("insert into public.project_events (project,", event)
        self.assertIn("values (v_project,", event)

    def test_a_claim_of_one_project_with_another_project_token_is_still_refused(self):
        """The refusal proven live must stay proved, for the external caller."""
        sql = read(SQL_PATH)
        self.assertRegex(sql, r"\('relay', 'rotator', false,")
        for door in DOORS:
            body = door_body(sql, door)
            self.assertIn("'bad_token'", body, door)
            self.assertIn("CELL ' || upper(", body, door)

    def test_the_document_states_the_rule_in_one_place(self):
        doc = read(DOC_PATH)
        self.assertIn("who is trusted, and why", doc)
        self.assertIn("where the code runs, not which project it claims to be", doc)
        self.assertIn("removed", doc)

    def test_the_three_local_cells_are_deleted_and_the_relay_cell_stays(self):
        sql = read(SQL_PATH)
        self.assertIn("delete from public.cell_secret_cells", sql)
        self.assertRegex(
            sql, r"cell in \('CELL CHRONOS', 'CELL BLOCK_RECOVERY', 'CELL HONEYCOMB'\)")
        deletion = sql.split("delete from public.cell_secret_cells")[1]
        self.assertNotIn("CELL RELAY", deletion.split(";")[0])


if __name__ == "__main__":
    unittest.main()
