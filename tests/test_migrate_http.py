# PURPOSE: Test file that checks test migrate http for honeycomb.
"""Tests for the runner that reaches Supabase without psql.

No network: the opener is a stand-in that records the request and answers with
bytes. The rules proved here: the token is read by name, a missing token is a
named failure, a refusal keeps its status, and an apply writes its own row.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location(
    "supabase_migrate", os.path.join(ROOT, "scripts", "supabase_migrate.py"))
migrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migrate)

REF = "cgahfflzotplqsanetbb"
TOKEN = "sbp_" + "0" * 40


class Reply:
    def __init__(self, body=b"[]", status=201):
        self.body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


class Recorder:
    """Stands in for urlopen: records the request, answers with one reply."""

    def __init__(self, body=b"[]", status=201, fail=None):
        self.body = body
        self.status = status
        self.fail = fail
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.fail is not None:
            raise self.fail
        return Reply(self.body, self.status)


class TestTheRunner(unittest.TestCase):
    def test_the_token_is_read_by_name_and_never_from_a_file(self):
        name, value = migrate.access_token({"SUPABASE_ACCESS_TOKEN": TOKEN})
        self.assertEqual(name, "SUPABASE_ACCESS_TOKEN")
        self.assertEqual(value, TOKEN)
        self.assertEqual(migrate.access_token({}), ("", ""))

    def test_the_project_ref_comes_from_its_own_name_or_the_url_host(self):
        self.assertEqual(migrate.project_ref({"SUPABASE_PROJECT_REF": REF}), REF)
        self.assertEqual(
            migrate.project_ref({"SUPABASE_URL": "https://{}.supabase.co".format(REF)}), REF)
        self.assertEqual(migrate.project_ref({}), "")

    def test_http_dsn_builds_a_runner_from_the_environment(self):
        runner = migrate.runner_from(
            "http:", {"SUPABASE_ACCESS_TOKEN": TOKEN,
                      "SUPABASE_URL": "https://{}.supabase.co".format(REF)})
        self.assertIsInstance(runner, migrate.HttpRunner)
        self.assertEqual(runner.project_ref, REF)
        self.assertIn(REF, runner.url)

    def test_no_token_is_a_named_failure_that_names_the_variable(self):
        with self.assertRaises(RuntimeError) as caught:
            migrate.runner_from("http:", {"SUPABASE_URL": "https://x.supabase.co"})
        self.assertIn("no_management_token", str(caught.exception))
        self.assertIn("SUPABASE_ACCESS_TOKEN", str(caught.exception))

    def test_no_project_ref_is_a_named_failure(self):
        with self.assertRaises(RuntimeError) as caught:
            migrate.runner_from("http:", {"SUPABASE_ACCESS_TOKEN": TOKEN})
        self.assertIn("no_project_ref", str(caught.exception))

    def test_a_query_posts_the_sql_with_the_token_on_the_header(self):
        recorder = Recorder(body=json.dumps([{"name": "a.sql", "sha256": "b" * 64}]).encode())
        runner = migrate.HttpRunner(REF, TOKEN, opener=recorder)
        rows = runner.query("select name, sha256 from public.schema_migrations")
        self.assertEqual(rows, [{"name": "a.sql", "sha256": "b" * 64}])
        request = recorder.requests[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, runner.url)
        self.assertEqual(request.get_header("Authorization"), "Bearer " + TOKEN)
        self.assertEqual(json.loads(request.data.decode()), {
            "query": "select name, sha256 from public.schema_migrations"})

    def test_a_refusal_keeps_its_status_and_its_body(self):
        failure = urllib.error.HTTPError(
            "https://api.supabase.com", 401, "Unauthorized", {},
            io.BytesIO(b'{"message":"Unauthorized"}'))
        runner = migrate.HttpRunner(REF, TOKEN, opener=Recorder(fail=failure))
        with self.assertRaises(RuntimeError) as caught:
            runner.execute("select 1")
        self.assertIn("http_401", str(caught.exception))
        self.assertIn("Unauthorized", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_an_empty_body_is_no_rows_not_an_error(self):
        runner = migrate.HttpRunner(REF, TOKEN, opener=Recorder(body=b""))
        self.assertEqual(runner.query("select 1"), [])


class FakeHttp:
    """A runner that answers the migration table from memory."""

    def __init__(self, applied=None):
        self.applied = dict(applied or {})
        self.executed = []

    def query(self, sql):
        if "schema_migrations" in sql:
            return [{"name": name, "sha256": sha} for name, sha in self.applied.items()]
        return []

    def execute(self, sql):
        self.executed.append(sql)
        if "insert into public.schema_migrations" in sql:
            name = sql.split("values ('", 1)[1].split("'", 1)[0]
            sha = sql.split("', '", 1)[1].split("'", 1)[0]
            self.applied[name] = sha


class TestApplyWritesItsOwnRow(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.sql = os.path.join(self.directory, "sql")
        os.makedirs(self.sql)
        with open(os.path.join(self.sql, "one.sql"), "w", encoding="utf-8") as handle:
            handle.write("create table if not exists public.one (id int);\n")
        with open(os.path.join(self.sql, "two.sql"), "w", encoding="utf-8") as handle:
            handle.write("create table if not exists public.two (id int);\n")

    def test_an_apply_writes_the_row_itself(self):
        runner = FakeHttp()
        state = migrate.apply(runner, self.sql, by="cell-supabase-http")
        self.assertTrue(state["ok"])
        self.assertEqual(sorted(state["applied_now"]), ["one.sql", "two.sql"])
        self.assertEqual(sorted(runner.applied), ["one.sql", "two.sql"])
        inserts = [sql for sql in runner.executed if "insert into public.schema_migrations" in sql]
        self.assertEqual(len(inserts), 2)
        self.assertIn("cell-supabase-http", inserts[0])

    def test_a_second_apply_writes_nothing(self):
        runner = FakeHttp()
        migrate.apply(runner, self.sql)
        before = len(runner.executed)
        state = migrate.apply(runner, self.sql)
        self.assertEqual(state["applied_now"], [])
        self.assertEqual(len(runner.executed), before)

    def test_only_names_one_file_and_leaves_the_others_alone(self):
        runner = FakeHttp()
        state = migrate.apply(runner, self.sql, only="two.sql", by="cell-supabase-http")
        self.assertTrue(state["ok"])
        self.assertEqual(state["applied_now"], ["two.sql"])
        self.assertEqual(list(runner.applied), ["two.sql"])
        self.assertIn("only", state)

    def test_only_with_a_name_that_is_not_there_is_a_named_failure(self):
        state = migrate.apply(FakeHttp(), self.sql, only="gone.sql")
        self.assertFalse(state["ok"])
        self.assertEqual(state["code"], "no_such_file")

    def test_a_drift_stops_every_apply(self):
        runner = FakeHttp({"one.sql": "f" * 64})
        state = migrate.apply(runner, self.sql)
        self.assertFalse(state["ok"])
        self.assertEqual(state["code"], "drift")
        self.assertEqual(runner.executed, [])


class TestNeverApplyAndRecord(unittest.TestCase):
    """grants_before.sql must never run, and a live file can get its row."""

    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.sql = os.path.join(self.directory, "sql")
        os.makedirs(self.sql)
        with open(os.path.join(self.sql, "one.sql"), "w", encoding="utf-8") as handle:
            handle.write("create table if not exists public.one (id int);\n")
        with open(os.path.join(self.sql, "grants_before.sql"), "w", encoding="utf-8") as handle:
            handle.write("grant execute on function public.chronos_retention() to anon;\n")

    def test_the_undo_file_is_named_and_not_called_unapplied(self):
        runner = FakeHttp()
        migrate.record(runner, self.sql)
        state = migrate.check(runner, self.sql)
        self.assertEqual(state["unapplied"], [])
        self.assertEqual(state["never_apply"], ["grants_before.sql"])
        self.assertTrue(state["ok"])

    def test_apply_never_runs_the_undo_file(self):
        runner = FakeHttp()
        state = migrate.apply(runner, self.sql)
        self.assertEqual(state["applied_now"], ["one.sql"])
        self.assertNotIn("grant execute", " ".join(runner.executed).lower())

    def test_apply_naming_the_undo_file_is_a_refusal(self):
        state = migrate.apply(FakeHttp(), self.sql, only="grants_before.sql")
        self.assertFalse(state["ok"])
        self.assertEqual(state["code"], "never_apply")

    def test_record_writes_a_row_that_says_it_did_not_run_the_file(self):
        runner = FakeHttp()
        state = migrate.record(runner, self.sql, by="cell-supabase")
        self.assertEqual(state["recorded"], ["one.sql"])
        self.assertIn("grants_before.sql", state["skipped"])
        inserts = [sql for sql in runner.executed if "schema_migrations" in sql]
        self.assertEqual(len(inserts), 1)
        self.assertIn("not run by this command", inserts[0])
        self.assertNotIn("grant execute", " ".join(runner.executed).lower())

    def test_record_refuses_the_undo_file_by_name(self):
        state = migrate.record(FakeHttp(), self.sql, only="grants_before.sql")
        self.assertFalse(state["ok"])
        self.assertEqual(state["code"], "never_apply")

    def test_record_writes_nothing_for_a_file_that_has_a_row(self):
        runner = FakeHttp()
        migrate.record(runner, self.sql)
        before = len(runner.executed)
        state = migrate.record(runner, self.sql)
        self.assertEqual(state["recorded"], [])
        self.assertEqual(len(runner.executed), before)


if __name__ == "__main__":
    unittest.main()
