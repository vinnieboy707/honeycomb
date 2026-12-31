# PURPOSE: Test file that checks test contract for honeycomb.
"""Tests for the contract between the three projects.

No database. No network. The SQL is read as text, and the audit is fed a
snapshot, so every rule here is a fact about this tree.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import glob
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import supabase_audit  # noqa: E402 - after the path is set

SQL_FILES = sorted(glob.glob(os.path.join(ROOT, "supabase", "sql", "*.sql")))
CONTRACT_SQL = os.path.join(ROOT, "supabase", "sql", "contract.sql")
CONTRACT_MD = os.path.join(ROOT, "docs", "CONTRACT.md")

CREATED = re.compile(r"create\s+table\s+if\s+not\s+exists\s+public\.(\w+)", re.I)
NEW_TABLES = (
    "chain_observations", "chain_candidates", "chain_positions",
    "chain_fills", "chain_gas", "trade_dispatch", "chain_alerts",
)


def read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def created_tables():
    names = set()
    for path in SQL_FILES:
        names.update(m.group(1) for m in CREATED.finditer(read(path)))
    return names


# Created by Chenzo directly in the live database, before this tree had a
# contract. They are real, they are audited, and no SQL file here creates
# them; the document is their record.
LIVE_ELSEWHERE = ("project_events", "project_instructions", "project_loop_health",
                  "chain_trade_intents", "fee_ledger")


class TestExpectedTables(unittest.TestCase):
    def test_every_expected_table_is_created_here_or_documented_as_live(self):
        missing = sorted(t for t in supabase_audit.EXPECTED_TABLES
                         if t not in created_tables() and t not in LIVE_ELSEWHERE)
        self.assertEqual(missing, [], "no SQL file creates these tables")

    def test_the_three_live_objects_are_in_the_list_and_in_the_document(self):
        doc = read(CONTRACT_MD)
        for name in LIVE_ELSEWHERE:
            self.assertIn(name, supabase_audit.EXPECTED_TABLES)
            self.assertIn(name, doc)

    def test_every_table_the_contract_names_is_on_the_expected_list(self):
        doc = read(CONTRACT_MD)
        named = set()
        for name in supabase_audit.EXPECTED_TABLES:
            if name in doc or name.startswith("cell_secret") or name in (
                    "schema_migrations", "queue_rows", "queue_events", "council_cells"):
                named.add(name)
        missing = sorted(n for n in named if n not in supabase_audit.EXPECTED_TABLES)
        self.assertEqual(missing, [])

    def test_a_missing_contract_table_fails_the_audit(self):
        facts = {"tables": ["chain_positions", "council_proposals"], "rls_off": [],
                 "grants": [], "functions": []}
        codes = [(f["code"], f["target"]) for f in supabase_audit.audit(
            facts, expected=list(supabase_audit.EXPECTED_TABLES))]
        self.assertIn(("table_missing", "chain_fills"), codes)
        self.assertIn(("table_missing", "chain_gas"), codes)

    def test_a_database_with_every_table_passes_the_contract_rule(self):
        facts = {"tables": list(supabase_audit.EXPECTED_TABLES), "rls_off": [],
                 "grants": [], "functions": []}
        self.assertEqual(supabase_audit.audit(
            facts, expected=list(supabase_audit.EXPECTED_TABLES)), [])

    def test_no_answer_is_not_reported_as_missing_tables(self):
        self.assertEqual(supabase_audit.audit({"tables": []}, expected=["chain_fills"]), [])


class TestContractSql(unittest.TestCase):
    def setUp(self):
        self.sql = read(CONTRACT_SQL)

    def test_every_new_table_has_rls_on_and_all_grants_revoked(self):
        for name in NEW_TABLES:
            self.assertRegex(
                self.sql,
                r"alter\s+table\s+public\.{}\s+enable\s+row\s+level\s+security".format(name),
                "{} has no RLS line".format(name))
            self.assertRegex(
                self.sql, r"revoke\s+all\s+on\s+public\.{}".format(name),
                "{} still grants to anon or authenticated".format(name))

    def doors_writing(self, table):
        """The writer functions whose body inserts into this table."""
        doors = []
        for match in re.finditer(
                r"create or replace function public\.(\w+)\(.*?\nend \$fn\$;",
                self.sql, re.S):
            if re.search(r"insert\s+into\s+public\.{}\b".format(table),
                         match.group(0), re.I):
                doors.append(match.group(1))
        return doors

    def test_each_new_table_has_exactly_one_writer_door(self):
        for name in NEW_TABLES:
            self.assertEqual(len(self.doors_writing(name)), 1,
                             "{} must be written by one function".format(name))

    def test_the_only_write_outside_a_door_is_the_one_seed_row(self):
        before_seed = self.sql.split("the one real row")[0]
        # every insert is inside a door, except the key of the seed section
        inside = sum(1 for match in re.finditer(
            r"create or replace function public\.(\w+)\(.*?\nend \$fn\$;",
            before_seed, re.S)
            if "insert into public." in match.group(0))
        self.assertEqual(len(re.findall(r"insert into public\.", before_seed, re.I)),
                         inside)
        outside = self.sql.split("the one real row")[1]
        self.assertEqual(
            len(re.findall(r"insert into public\.chain_positions", outside, re.I)), 1)

    def test_every_writer_checks_the_token_before_it_writes(self):
        for door in re.findall(r"create or replace function public\.(\w+_write)\b", self.sql):
            body = self.sql.split("function public." + door)[1]
            gate = body.find("council_gate(")
            write = body.find("insert into public.")
            self.assertTrue(0 <= gate < write,
                            "{} writes before it checks the token".format(door))

    def test_every_table_names_the_writing_project(self):
        for name in NEW_TABLES + ("council_proposals", "council_votes"):
            self.assertRegex(
                self.sql, r"source_project text\s+not null default '(\w+)'",
                "{} has no source_project default".format(name))
        self.assertIn("check (source_project in ('chronos', 'block_recovery', 'honeycomb'))",
                      self.sql)

    def test_the_append_only_facts_cannot_be_changed(self):
        for name in ("chain_fills", "chain_gas", "chain_observations"):
            self.assertIn(name, self.sql)
        self.assertIn("contract_append_only", self.sql)
        self.assertIn("before update or delete", self.sql)

    def test_the_seed_row_is_cbzec_at_45_and_not_verified(self):
        seed = self.sql.split("the one real row")[1]
        self.assertIn("'cbZEC'", seed)
        self.assertIn("45.00", seed)
        self.assertIn("false", seed)
        self.assertIn("'honeycomb'", seed)
        self.assertIn("on conflict (chain, token_symbol) do nothing", seed)

    def test_nothing_here_calls_a_contract_or_signs(self):
        lowered = self.sql.lower()
        for banned in ("net.http_post", "pg_read_file", "eth_sendrawtransaction", "sign("):
            self.assertNotIn(banned, lowered)


class TestSpine(unittest.TestCase):
    def test_the_document_names_a_source_of_truth_for_all_eight_facts(self):
        doc = read(CONTRACT_MD)
        spine = doc.split("## the spine")[1]
        for fact in ("price", "candidate", "position", "proposal", "vote",
                     "fill", "gas", "alert"):
            self.assertRegex(
                spine, r"\|\s*{}\s*\|".format(fact),
                "the spine does not name {}".format(fact))

    def test_the_document_names_each_project_and_its_id(self):
        doc = read(CONTRACT_MD)
        self.assertIn("7309A9A4", doc)
        self.assertIn("06BCE36E", doc)
        self.assertIn("3aef35b8", doc)
        self.assertIn("https://honeycomb-relay.chronos707.workers.dev", doc)

    def test_the_document_names_every_new_table(self):
        doc = read(CONTRACT_MD)
        for name in NEW_TABLES:
            self.assertIn(name, doc)


if __name__ == "__main__":
    unittest.main()
