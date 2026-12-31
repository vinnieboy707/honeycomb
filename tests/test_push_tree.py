#!/usr/bin/env python3
# PURPOSE: Test file that checks test push tree for honeycomb.
"""One probe, every connection, and no token value in the output.

The scanner is used by the push path, so these tests hold the push path honest.
No network, no real token, and no test may print a token value.
"""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import push_tree  # noqa: E402

GOOD = "ghp_" + "a" * 36
FINE = "github_pat_" + "d" * 60
SUPABASE = "sbp_" + "b" * 40


class FakeReply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def read_json(path):
    """Read a JSON file and close it, so a test leaves no handle behind."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def opener_that_accepts(accepted):
    def opener(request, timeout=None):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if token in accepted:
            return FakeReply(json.dumps({"login": "vinnieboy707"}).encode("utf-8"))
        raise urllib.error.HTTPError(request.full_url, 401, "Bad credentials", {}, None)
    return opener


class Classification(unittest.TestCase):
    def test_each_kind_is_named(self):
        self.assertEqual(push_tree.classify(GOOD), "github-classic")
        self.assertEqual(push_tree.classify(FINE), "github-finegrained")
        self.assertEqual(push_tree.classify(SUPABASE), "supabase")
        self.assertEqual(push_tree.classify("nonsense"), "unknown")


class Scan(unittest.TestCase):
    def test_scan_covers_every_name_it_knows(self):
        results = push_tree.scan({}, opener=opener_that_accepts(set()))
        self.assertEqual([r.name for r in results], list(push_tree.ORDER))
        self.assertTrue(all(not r.ok for r in results))

    def test_a_supabase_token_is_labelled_and_does_not_block(self):
        env = {"GH_PUSH_TOKEN": SUPABASE, "GH_TOKEN": GOOD}
        name, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        self.assertEqual(name, "GH_TOKEN")
        supabase_row = [r for r in results if r.name == "GH_PUSH_TOKEN"][0]
        self.assertEqual(supabase_row.kind, "supabase")
        self.assertIn("Supabase token", str(supabase_row))

    def test_a_fine_grained_token_is_accepted(self):
        name, _ = push_tree.pick_token({"GITHUB_PAT": FINE},
                                       opener=opener_that_accepts({FINE}))
        self.assertEqual(name, "GITHUB_PAT")

    def test_the_first_working_name_wins_and_the_scan_does_not_stop_early(self):
        env = {"GH_PUSH_TOKEN": "ghp_" + "c" * 36, "GH_TOKEN": GOOD}
        name, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        self.assertEqual(name, "GH_TOKEN")
        # every connection is reported, so a later name is never left unread
        self.assertEqual(len(results), len(push_tree.ORDER))
        self.assertEqual(results[0].name, push_tree.ORDER[0])
        rejected = [r for r in results if r.name == "GH_PUSH_TOKEN"][0]
        self.assertEqual(rejected.status, 401)

    def test_the_line_shows_kind_and_length_never_the_value(self):
        env = {"GH_TOKEN": GOOD}
        _, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        line = [r for r in results if r.name == "GH_TOKEN"][0].line()
        self.assertIn("github-classic", line)
        self.assertIn(str(len(GOOD)), line)
        self.assertNotIn(GOOD, line)


def fake_git(remote_time="2026-12-12T11:00:00+00:00", push_code=0, calls=None):
    """A fake git that answers the remote-time question and the push."""
    def runner(command, **kwargs):
        if calls is not None:
            calls.append(command)
        if "for-each-ref" in command:
            return git_done(remote_time)(command)
        return git_done(code=push_code)(command)
    return runner


class Refresh(unittest.TestCase):
    RECORD = {"observed_at": "2026-12-12T12:00:00Z", "accounts": [{"account": "a"}]}

    def test_a_working_token_refreshes_the_record_from_the_api(self):
        # every read below goes through read_json so no file handle is left open
        def opener(request, timeout=None):
            return FakeReply(json.dumps({"pushed_at": "2026-12-12T12:30:00Z"}).encode())

        path = stale_record_file()
        try:
            record = read_json(path)
            answer = push_tree.refresh_record(record, path, opener, "o", "r", GOOD)
            self.assertTrue(answer["refreshed"])
            after = read_json(path)
            self.assertEqual(after["repo_pushed_at"], "2026-12-12T12:30:00Z")
            # the refreshed record no longer blocks the gate it just passed
            latest = push_tree.parse_iso("2026-12-12T12:30:00Z")
            self.assertFalse(push_tree.staleness(after, latest)["stale"])
        finally:
            os.remove(path)

    def test_without_a_token_the_record_is_left_alone(self):
        path = stale_record_file()
        try:
            record = read_json(path)
            answer = push_tree.refresh_record(record, path, None, "o", "r", "")
            self.assertFalse(answer["refreshed"])
            self.assertEqual(read_json(path)["observed_at"], "2026-12-12T12:00:00Z")
        finally:
            os.remove(path)

    def test_a_successful_push_stamps_the_record_so_it_does_not_block_itself(self):
        path = stale_record_file()
        try:
            record = read_json(path)
            self.assertTrue(push_tree.touch_record(record, path))
            after = read_json(path)
            self.assertFalse(push_tree.staleness(
                after, push_tree.parse_iso("2026-12-12T11:59:00Z"))["stale"])
        finally:
            os.remove(path)


class Reporting(unittest.TestCase):
    def test_a_missing_token_is_blamed_before_a_stale_record(self):
        # even with an old record, the reason printed must be the token
        path = stale_record_file()
        buffer = io.StringIO()
        old = sys.stdout
        sys.stdout = buffer
        try:
            code = push_tree.main(["--connections", path], env={},
                                  opener=opener_that_accepts(set()),
                                  runner=fake_git(remote_time=""))
        finally:
            sys.stdout = old
            os.remove(path)
        text = buffer.getvalue()
        self.assertEqual(code, 2)
        self.assertIn("no token name answered 200", text)
        self.assertNotIn("connections record is stale", text)

    def test_exit_two_when_no_token_works(self):
        code = push_tree.main(["--scan"], env={"GH_PUSH_TOKEN": SUPABASE},
                              opener=opener_that_accepts(set()),
                              runner=fake_git())
        self.assertEqual(code, 2)

    def test_scan_with_a_good_token_exits_zero_and_never_pushes(self):
        called = []
        code = push_tree.main(["--scan"], env={"GH_TOKEN": GOOD},
                              opener=opener_that_accepts({GOOD}),
                              runner=fake_git(calls=called))
        self.assertEqual(code, 0)
        self.assertFalse([c for c in called if "push" in c[0]])

    def test_a_failed_push_exits_three(self):
        code = push_tree.main([], env={"GH_TOKEN": GOOD},
                              opener=opener_that_accepts({GOOD}),
                              runner=fake_git(push_code=128))
        self.assertEqual(code, 3)

    def test_the_token_never_appears_in_the_git_command(self):
        seen = {}

        class Done:
            returncode = 0

        def runner(command, env=None, **kwargs):
            if "push" in command:
                seen["command"] = command
                seen["env"] = env
                return Done()
            return git_done("2026-12-12T11:00:00+00:00")(command)

        path = stale_record_file()
        try:
            push_tree.main(["--connections", path], env={"GH_TOKEN": GOOD},
                           opener=opener_that_accepts({GOOD}), runner=runner)
        finally:
            os.remove(path)
        self.assertNotIn(GOOD, " ".join(seen["command"]))
        self.assertEqual(seen["env"][push_tree.ENV_FOR_GIT], GOOD)


def git_done(out="", code=0):
    """A fake git result, so a test never runs the real git."""
    class Done:
        returncode = code
        stdout = out
        stderr = ""

    def make(command, **kwargs):
        return Done()
    return make


def stale_record_file():
    """Write a record that is older than the fake remote push, and return its path."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".stale_record.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"observed_at": "2026-12-12T12:00:00Z",
                   "accounts": [{"account": "a"}]}, handle)
    return path


class Staleness(unittest.TestCase):
    RECORD = {"observed_at": "2026-12-12T12:00:00Z", "accounts": [{"account": "a"}]}

    def test_older_than_the_latest_push_is_stale(self):
        latest = push_tree.parse_iso("2026-12-12T12:30:00Z")
        state = push_tree.staleness(self.RECORD, latest)
        self.assertTrue(state["stale"])
        self.assertIn("before the latest push", state["reason"])

    def test_newer_than_the_latest_push_is_not_stale(self):
        latest = push_tree.parse_iso("2026-12-12T11:00:00Z")
        self.assertFalse(push_tree.staleness(self.RECORD, latest)["stale"])

    def test_a_record_without_accounts_is_not_stale(self):
        latest = push_tree.parse_iso("2099-01-01T00:00:00Z")
        self.assertFalse(push_tree.staleness({"accounts": []}, latest)["stale"])

    def test_an_unreadable_time_is_stale_when_accounts_exist(self):
        state = push_tree.staleness({"observed_at": "yesterday", "accounts": [{}]}, 1.0)
        self.assertTrue(state["stale"])
        self.assertIn("no readable observed_at", state["reason"])

    def test_git_iso_dates_are_read_both_ways(self):
        self.assertEqual(push_tree.parse_iso("2026-12-12T12:00:00+00:00"),
                         push_tree.parse_iso("2026-12-12T12:00:00Z"))

    def test_the_scan_exits_four_when_the_remote_is_newer_and_does_not_push(self):
        commands = []

        def runner(command, **kwargs):
            commands.append(command)
            if "for-each-ref" in command:
                return git_done("2026-12-12T12:30:00+00:00")(command)
            return git_done()(command)

        path = stale_record_file()
        try:
            code = push_tree.main(["--connections", path], env={"GH_TOKEN": GOOD},
                                  opener=opener_that_accepts({GOOD}), runner=runner)
        finally:
            os.remove(path)
        self.assertEqual(code, 4)
        self.assertFalse(any("push" in c for c in commands))

    def test_a_local_commit_that_was_never_pushed_does_not_make_it_stale(self):
        # origin/main is older than the record, HEAD is newer: only origin/main counts
        def runner(command, **kwargs):
            if "for-each-ref" in command:
                return git_done("2026-12-12T11:00:00+00:00")(command)
            return git_done("2026-12-12T23:00:00+00:00")(command)

        latest, source = push_tree.remote_latest_push(os.getcwd(), runner=runner)
        self.assertEqual(source, "origin/main")
        self.assertFalse(push_tree.staleness(Staleness.RECORD, latest)["stale"])

    def test_a_remote_push_newer_than_the_record_is_stale(self):
        def runner(command, **kwargs):
            return git_done("2026-12-12T12:30:00+00:00")(command)

        latest, source = push_tree.remote_latest_push(os.getcwd(), runner=runner)
        self.assertEqual(source, "origin/main")
        self.assertTrue(push_tree.staleness(Staleness.RECORD, latest)["stale"])

    def test_the_api_pushed_at_wins_over_the_local_ref(self):
        def opener(request, timeout=None):
            return FakeReply(json.dumps({"pushed_at": "2026-12-12T13:00:00Z"}).encode())

        def runner(command, **kwargs):
            return git_done("2026-12-12T11:00:00+00:00")(command)

        latest, source = push_tree.remote_latest_push(
            os.getcwd(), opener=opener, token=GOOD, owner="o", repo="r", runner=runner)
        self.assertEqual(source, "api pushed_at")
        self.assertTrue(push_tree.staleness(Staleness.RECORD, latest)["stale"])

    def test_an_api_error_falls_back_to_the_local_ref(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 403, "no", {}, None)

        def runner(command, **kwargs):
            return git_done("2026-12-12T12:30:00+00:00")(command)

        latest, source = push_tree.remote_latest_push(
            os.getcwd(), opener=opener, token=GOOD, owner="o", repo="r", runner=runner)
        self.assertEqual(source, "origin/main")
        self.assertTrue(push_tree.staleness(Staleness.RECORD, latest)["stale"])

    def test_no_remote_ref_is_unknown_and_stale(self):
        def runner(command, **kwargs):
            return git_done("")(command)

        latest, source = push_tree.remote_latest_push(os.getcwd(), runner=runner)
        self.assertIsNone(latest)
        self.assertEqual(source, "origin/main not fetched yet")
        state = push_tree.staleness(Staleness.RECORD, latest)
        self.assertTrue(state["stale"])
        self.assertIn("could not be read", state["reason"])

    def test_an_unknown_remote_time_is_stale_when_accounts_exist(self):
        state = push_tree.staleness(Staleness.RECORD, None)
        self.assertTrue(state["stale"])

    def test_an_unknown_remote_time_is_not_stale_when_nothing_is_recorded(self):
        self.assertFalse(push_tree.staleness({"accounts": []}, None)["stale"])


class AppConnections(unittest.TestCase):
    def test_a_missing_record_is_empty_not_an_error(self):
        record = push_tree.load_connections("/no/such/file.json")
        self.assertEqual(record["accounts"], [])
        self.assertEqual(push_tree.connection_lines(record), ["app connections  none recorded"])

    def test_the_repository_record_lists_every_account(self):
        record = push_tree.load_connections()
        self.assertEqual(len(record["accounts"]), 3)
        self.assertTrue(record["observed_at"])
        for entry in record["accounts"]:
            self.assertTrue(entry["permissions"]["push"])
            self.assertFalse(entry["git_push"])

    def test_a_line_names_the_rights_and_the_push_answer(self):
        record = {"observed_at": "t", "accounts": [
            {"account": "a", "login": "l",
             "permissions": {"push": True, "admin": False},
             "can_write_files": True, "git_push": False}]}
        line = push_tree.connection_lines(record)[0]
        self.assertIn("a", line)
        self.assertIn("push", line)
        self.assertNotIn("admin", line)
        self.assertIn("git push no", line)

    def test_the_scan_prints_the_app_side_too(self):
        buffer = io.StringIO()
        old = sys.stdout
        sys.stdout = buffer
        try:
            push_tree.main(["--scan"], env={"GH_TOKEN": GOOD},
                           opener=opener_that_accepts({GOOD}),
                           runner=lambda *a, **k: None)
        finally:
            sys.stdout = old
        text = buffer.getvalue()
        self.assertIn("app connections", text)
        self.assertIn("github_rayan-gasp", text)
        self.assertNotIn(GOOD, text)


if __name__ == "__main__":
    unittest.main()
