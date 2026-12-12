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

from honeycomb.loop import CELL_ROLES, PROJECTS, ROLES, cell_name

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


if __name__ == "__main__":
    unittest.main()
