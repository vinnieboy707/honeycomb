# PURPOSE: Test file that checks test supabase tools for honeycomb.
"""Tests for the two CELL SUPABASE tools.

Which tests touch a real database: none. Every test here runs against a
temporary sqlite file or a saved snapshot dict. The Postgres SQL was run
through the Supabase connector by the agent, not by these tests. The tests
prove the rules: a drift stops an apply, an unapplied file fails a check, a
table with row level security off fails the audit, an anon grant fails it,
a writing function given to anon fails it.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migrate = load("supabase_migrate", "scripts/supabase_migrate.py")
audit_mod = load("supabase_audit", "scripts/supabase_audit.py")


class FakeLog:
    def __init__(self):
        self.rows = []

    def log(self, message, **kwargs):
        self.rows.append({"message": message, **kwargs})
        return len(self.rows)


class TestMigrations(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.sql = os.path.join(self.directory, "sql")
        os.makedirs(self.sql)
        self.db = os.path.join(self.directory, "db.sqlite")
        self.runner = migrate.SqliteRunner(self.db)
        self.runner.execute(
            "create table if not exists schema_migrations ("
            " name text primary key, sha256 text not null,"
            " applied_at text, applied_by text not null)"
        )

    def tearDown(self):
        for base, _dirs, files in os.walk(self.directory, topdown=False):
            for name in files:
                os.remove(os.path.join(base, name))
            for name in _dirs:
                os.rmdir(os.path.join(base, name))
        os.rmdir(self.directory)

    def write(self, name, body):
        with open(os.path.join(self.sql, name), "w", encoding="utf-8") as handle:
            handle.write(body)

    def test_an_unapplied_file_fails_the_check(self):
        self.write("001_a.sql", "select 1;")
        state = migrate.check(self.runner, self.sql)
        self.assertFalse(state["ok"])
        self.assertEqual(state["unapplied"], ["001_a.sql"])

    def test_apply_writes_one_row_and_one_log_line_per_file(self):
        self.write("001_a.sql", "select 1;")
        self.write("002_b.sql", "select 2;")
        log = FakeLog()
        state = migrate.apply(self.runner, self.sql, log=log)
        self.assertTrue(state["ok"])
        self.assertEqual(state["applied_now"], ["001_a.sql", "002_b.sql"], "name order")
        self.assertEqual(len(log.rows), 2)
        self.assertEqual(log.rows[0]["rule_id"], "supabase.migrate")
        self.assertTrue(migrate.check(self.runner, self.sql)["ok"])

    def test_a_second_apply_does_nothing(self):
        self.write("001_a.sql", "select 1;")
        migrate.apply(self.runner, self.sql)
        state = migrate.apply(self.runner, self.sql)
        self.assertEqual(state["applied_now"], [])

    def test_a_changed_hash_fails_the_check(self):
        self.write("001_a.sql", "select 1;")
        migrate.apply(self.runner, self.sql)
        self.write("001_a.sql", "select 1; -- edited after apply\n")
        state = migrate.check(self.runner, self.sql)
        self.assertFalse(state["ok"])
        self.assertEqual(len(state["drifted"]), 1)
        self.assertNotEqual(state["drifted"][0]["applied"], state["drifted"][0]["on_disk"])

    def test_a_drift_stops_the_apply_hard(self):
        self.write("001_a.sql", "select 1;")
        migrate.apply(self.runner, self.sql)
        self.write("001_a.sql", "select 1; -- edited\n")
        self.write("002_b.sql", "select 2;")
        state = migrate.apply(self.runner, self.sql)
        self.assertFalse(state["ok"])
        self.assertEqual(state["code"], "drift")
        self.assertEqual(state["applied_now"], [], "nothing is applied on a drift")
        self.assertEqual(migrate.check(self.runner, self.sql)["unapplied"], ["002_b.sql"])

    def test_a_missing_migration_table_is_a_failure_not_an_empty_set(self):
        bare = migrate.SqliteRunner(os.path.join(self.directory, "bare.sqlite"))
        with self.assertRaises(RuntimeError) as caught:
            migrate.applied_rows(bare)
        self.assertIn("no_migration_table", str(caught.exception))

    def test_the_cli_exits_one_when_a_file_is_unapplied(self):
        self.write("001_a.sql", "select 1;")
        self.assertEqual(
            migrate.main(["check", "--dsn", "sqlite:" + self.db, "--dir", self.sql]), 1
        )

    def test_the_cli_exits_zero_when_all_is_applied(self):
        self.write("001_a.sql", "select 1;")
        self.assertEqual(
            migrate.main(["apply", "--dsn", "sqlite:" + self.db, "--dir", self.sql]), 0
        )
        self.assertEqual(
            migrate.main(["check", "--dsn", "sqlite:" + self.db, "--dir", self.sql]), 0
        )


class TestAuditRules(unittest.TestCase):
    def facts(self, tables=None, rls_off=None, grants=None, functions=None):
        return {
            "tables": tables if tables is not None else ["t"],
            "rls_off": rls_off or [],
            "grants": grants or [],
            "functions": functions or [],
            "triggers": [],
            "policies": [],
        }

    def test_a_clean_database_has_no_findings(self):
        facts = self.facts(functions=[{"name": "f", "arguments": "", "writes": False, "gated": False}])
        self.assertEqual(audit_mod.audit(facts), [])

    def test_a_table_with_rls_off_is_a_finding(self):
        findings = audit_mod.audit(self.facts(rls_off=["t"]))
        self.assertEqual([f["code"] for f in findings], ["rls_off"])

    def test_an_anon_table_grant_is_a_finding(self):
        findings = audit_mod.audit(
            self.facts(grants=[{"table_name": "t", "grantee": "anon", "privilege": "SELECT"}])
        )
        self.assertEqual([f["code"] for f in findings], ["table_grant"])

    def test_an_authenticated_table_grant_is_a_finding(self):
        findings = audit_mod.audit(
            self.facts(grants=[{"table_name": "t", "grantee": "authenticated", "privilege": "INSERT"}])
        )
        self.assertEqual([f["code"] for f in findings], ["table_grant"])

    def test_an_ungated_anon_writing_function_is_a_finding(self):
        findings = audit_mod.audit(
            self.facts(
                functions=[{"name": "cell_secret_set", "arguments": "", "writes": True, "gated": False, "anon": True}]
            )
        )
        self.assertEqual([f["code"] for f in findings], ["anon_writes"])

    def test_a_gated_anon_writing_function_passes(self):
        facts = self.facts(
            functions=[{"name": "council_open", "arguments": "", "writes": True, "gated": True, "anon": True}]
        )
        self.assertEqual(audit_mod.audit(facts), [])

    def test_a_writer_that_anon_cannot_call_is_not_a_finding(self):
        facts = self.facts(
            functions=[{"name": "chronos_watchdog", "arguments": "", "writes": True, "gated": False, "anon": False}]
        )
        self.assertEqual(audit_mod.audit(facts), [])

    def test_a_gate_after_the_write_does_not_count(self):
        body = "begin insert into public.t values (1); if public.council_gate('C', 'T') is not null then return; end if; end"
        self.assertFalse(audit_mod.gate_before_write(body), "a check after the write guards nothing")
        body = "begin if public.council_gate('C', 'T') is not null then return; end if; insert into public.t values (1); end"
        self.assertTrue(audit_mod.gate_before_write(body))
        body = "begin if (select public.cell_token_hash('T')) is null then return; end if; update public.t set a = 1; end"
        self.assertTrue(audit_mod.gate_before_write(body))

    def test_a_writing_function_is_detected_from_its_source(self):
        self.assertTrue(audit_mod.WRITES.search("begin insert into public.t values (1); end"))
        self.assertTrue(audit_mod.WRITES.search("BEGIN UPDATE public.t SET a = 1; END"))
        self.assertTrue(audit_mod.WRITES.search("perform vault.create_secret('x', 'y')"))
        self.assertFalse(audit_mod.WRITES.search("begin return 1; end"))

    def test_the_summary_counts_gated_and_ungated_writers(self):
        facts = self.facts(
            tables=["a", "b"], rls_off=["b"],
            grants=[{"table_name": "b", "grantee": "anon", "privilege": "SELECT"}],
            functions=[
                {"name": "council_open", "arguments": "", "writes": True, "gated": True, "anon": True},
                {"name": "cell_secret_set", "arguments": "", "writes": True, "gated": False, "anon": True},
            ],
        )
        text = audit_mod.summary(facts, audit_mod.audit(facts))
        self.assertIn("tables: 2", text)
        self.assertIn("tables with rls off: 1", text)
        self.assertIn("table grants to anon or authenticated: 1", text)
        self.assertIn("writing functions executable by anon: 2  gated: 1  ungated: 1", text)
        self.assertIn("findings: 3", text, "rls off, the grant and the ungated writer")

    def test_the_cli_exits_one_on_a_finding_and_zero_when_clean(self):
        directory = tempfile.mkdtemp()
        try:
            bad = os.path.join(directory, "bad.json")
            good = os.path.join(directory, "good.json")
            with open(bad, "w", encoding="utf-8") as handle:
                json.dump(self.facts(rls_off=["t"]), handle)
            with open(good, "w", encoding="utf-8") as handle:
                # a clean answer still has to hold every table the contract names
                json.dump(self.facts(tables=list(audit_mod.EXPECTED_TABLES)), handle)
            self.assertEqual(audit_mod.main(["--snapshot", bad]), 1)
            self.assertEqual(audit_mod.main(["--snapshot", good]), 0)
        finally:
            for name in os.listdir(directory):
                os.remove(os.path.join(directory, name))
            os.rmdir(directory)

    def test_a_missing_snapshot_is_not_a_pass(self):
        self.assertEqual(audit_mod.main(["--snapshot", "/tmp/none-such-file-9f3a.json"]), 2)


    def test_the_saved_answer_is_green_and_shows_the_gates(self):
        path = os.path.join(ROOT, "config", "supabase_audit.json")
        if not os.path.exists(path):
            self.skipTest("config/supabase_audit.json is not in this checkout")
        with open(path, "r", encoding="utf-8") as handle:
            facts = json.load(handle)
        self.assertEqual(audit_mod.audit(facts), [])
        self.assertEqual(audit_mod.counts(facts)["ungated"], 0)
        # The eleven anon-executable writers, each with its gate before the write.
        # A new writer, or a gate removed from one, changes this list and fails here.
        self.assertEqual(
            audit_mod.gated_list(facts),
            ["cell_log_write", "chain_alert_write", "chain_candidate_write",
             "chain_fill_write", "chain_gas_write", "chain_observation_write",
             "chain_position_write", "council_close", "council_open",
             "council_vote_cast", "trade_dispatch_write"],
        )


class TestTheRealTree(unittest.TestCase):
    def test_every_sql_file_in_the_repo_gets_a_migration_row_named_after_it(self):
        directory = os.path.join(ROOT, migrate.SQL_DIR)
        if not os.path.isdir(directory):
            self.skipTest("supabase/sql is not in this checkout")
        names = [row["name"] for row in migrate.migrations(directory)]
        self.assertIn("000_migrations.sql", names)
        self.assertEqual(names, sorted(names), "apply order is name order")

    def test_the_migration_table_revokes_anon(self):
        path = os.path.join(ROOT, migrate.SQL_DIR, "000_migrations.sql")
        if not os.path.exists(path):
            self.skipTest("000_migrations.sql is not in this checkout")
        with open(path, "r", encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("enable row level security", body)
        self.assertIn("revoke all on public.schema_migrations from anon, authenticated", body)

    def test_the_undo_file_names_every_revoked_function(self):
        path = os.path.join(ROOT, migrate.SQL_DIR, "grants_before.sql")
        if not os.path.exists(path):
            self.skipTest("grants_before.sql is not in this checkout")
        with open(path, "r", encoding="utf-8") as handle:
            body = handle.read()
        for name in (
            "chronos_watchdog", "chronos_retention", "chronos_prune_moves", "chronos_set_secret",
            "chronos_approve_device", "chronos_login_session", "chronos_revoke_device",
        ):
            self.assertIn("grant execute on function public.{}".format(name), body)

if __name__ == "__main__":
    unittest.main()
