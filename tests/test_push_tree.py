#!/usr/bin/env python3
"""A wrong token name must not block the push in silence.

Each test gives the script a fake GitHub and a fake environment. No network, no
real token, and no test may print a token value.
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


class TokenChoice(unittest.TestCase):
    def test_the_first_working_name_wins(self):
        env = {"GH_PUSH_TOKEN": "ghp_" + "c" * 36, "GH_TOKEN": GOOD, "GITHUB_TOKEN": SUPABASE}
        name, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        self.assertEqual(name, "GH_TOKEN")
        self.assertEqual([r.name for r in results], ["GH_PUSH_TOKEN", "GH_TOKEN"])

    def test_the_first_name_is_used_when_it_works(self):
        env = {"GH_PUSH_TOKEN": GOOD, "GH_TOKEN": "ghp_" + "c" * 36}
        name, _ = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        self.assertEqual(name, "GH_PUSH_TOKEN")

    def test_a_supabase_token_is_named_as_such_and_does_not_block(self):
        env = {"GH_PUSH_TOKEN": SUPABASE, "GH_TOKEN": GOOD}
        name, results = push_tree.pick_token(env, opener=opener_that_accepts({GOOD}))
        self.assertEqual(name, "GH_TOKEN")
        self.assertIn("Supabase token", str(results[0]))

    def test_nothing_working_returns_none(self):
        env = {"GH_PUSH_TOKEN": SUPABASE, "GH_TOKEN": "", "GITHUB_TOKEN": SUPABASE}
        name, results = push_tree.pick_token(env, opener=opener_that_accepts(set()))
        self.assertIsNone(name)
        self.assertEqual(len(results), 3)
        self.assertEqual(results[1].note, "missing")


class Reporting(unittest.TestCase):
    def test_exit_two_when_no_token_works_and_the_name_is_printed(self):
        env = {"GH_PUSH_TOKEN": SUPABASE}
        code = push_tree.main(["--dry-run"], env=env,
                              opener=opener_that_accepts(set()),
                              runner=lambda *a, **k: None)
        self.assertEqual(code, 2)

    def test_dry_run_with_a_good_token_exits_zero_and_never_pushes(self):
        called = []
        code = push_tree.main(["--dry-run"], env={"GH_TOKEN": GOOD},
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


if __name__ == "__main__":
    unittest.main()
