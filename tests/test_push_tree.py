#!/usr/bin/env python3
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
        self.assertEqual(results[0].kind, "supabase")
        self.assertIn("Supabase token", str(results[0]))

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
        self.assertEqual(results[0].name, "GH_PUSH_TOKEN")
        self.assertEqual(results[0].status, 401)

    def test_the_line_shows_kind_and_length_never_the_value(self):
        env = {"GH_TOKEN": GOOD}
        _, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        line = [r for r in results if r.name == "GH_TOKEN"][0].line()
        self.assertIn("github-classic", line)
        self.assertIn(str(len(GOOD)), line)
        self.assertNotIn(GOOD, line)


class Reporting(unittest.TestCase):
    def test_exit_two_when_no_token_works(self):
        code = push_tree.main(["--scan"], env={"GH_PUSH_TOKEN": SUPABASE},
                              opener=opener_that_accepts(set()),
                              runner=lambda *a, **k: None)
        self.assertEqual(code, 2)

    def test_scan_with_a_good_token_exits_zero_and_never_pushes(self):
        called = []
        code = push_tree.main(["--scan"], env={"GH_TOKEN": GOOD},
                              opener=opener_that_accepts({GOOD}),
                              runner=lambda *a, **k: called.append(a))
        self.assertEqual(code, 0)
        self.assertEqual(called, [])

    def test_a_failed_push_exits_three(self):
        class Done:
            returncode = 128
        code = push_tree.main([], env={"GH_TOKEN": GOOD},
                              opener=opener_that_accepts({GOOD}),
                              runner=lambda *a, **k: Done())
        self.assertEqual(code, 3)

    def test_the_token_never_appears_in_the_git_command(self):
        seen = {}

        class Done:
            returncode = 0

        def runner(command, env=None):
            seen["command"] = command
            seen["env"] = env
            return Done()

        push_tree.main([], env={"GH_TOKEN": GOOD},
                       opener=opener_that_accepts({GOOD}), runner=runner)
        self.assertNotIn(GOOD, " ".join(seen["command"]))
        self.assertEqual(seen["env"][push_tree.ENV_FOR_GIT], GOOD)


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
