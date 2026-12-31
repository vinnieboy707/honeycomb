# PURPOSE: Test file that checks test checkpoints for honeycomb.
"""Tests for scripts/check_checkpoints.py.

The point of these tests: a fake green must be impossible. A row that points
at a missing file, or at a command that does not exist, must fail. It must
never pass by default.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "check_checkpoints.py")

spec = importlib.util.spec_from_file_location("check_checkpoints", SCRIPT)
checkpoints = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checkpoints)


def row(cell="CELL TEST", state="live", checkpoint=None, **extra):
    data = {"cell": cell, "state": state}
    if checkpoint is not None:
        data["checkpoint"] = checkpoint
    data.update(extra)
    return data


class TestRunRow(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        for name in os.listdir(self.root):
            os.remove(os.path.join(self.root, name))
        os.rmdir(self.root)

    def test_a_live_row_with_a_passing_checkpoint_passes(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "command", "cmd": "python3 -c \"print('ok')\""}),
            self.root,
        )
        self.assertIs(result["ok"], True)
        self.assertEqual(result["code"], "ok")

    def test_a_live_row_with_no_checkpoint_fails(self):
        result = checkpoints.run_row(row(), self.root)
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "no_checkpoint")

    def test_a_live_row_whose_command_does_not_exist_fails(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "command", "cmd": "this-binary-does-not-exist-9f3a"}),
            self.root,
        )
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "no_command")

    def test_a_missing_file_fails(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "file", "path": "not-here.py"}), self.root
        )
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "missing_file")

    def test_a_present_file_passes(self):
        name = "here.py"
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as handle:
            handle.write("x = 1\n")
        result = checkpoints.run_row(row(checkpoint={"kind": "file", "path": name}), self.root)
        self.assertIs(result["ok"], True)

    def test_a_non_zero_exit_fails(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "command", "cmd": "python3 -c \"raise SystemExit(3)\""}),
            self.root,
        )
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "bad_exit")

    def test_the_expected_exit_code_is_honoured(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "command", "cmd": "python3 -c \"raise SystemExit(3)\"", "exit": 3}),
            self.root,
        )
        self.assertIs(result["ok"], True)

    def test_missing_expected_output_fails(self):
        result = checkpoints.run_row(
            row(checkpoint={"kind": "command", "cmd": "python3 -c \"print('a')\"", "stdout_contains": "z"}),
            self.root,
        )
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "missing_output")

    def test_a_row_without_a_cell_name_fails(self):
        result = checkpoints.run_row(row(cell=""), self.root)
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "bad_row")

    def test_an_unknown_state_fails(self):
        result = checkpoints.run_row(row(state="maybe"), self.root)
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "bad_state")


class TestVoters(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.pass_cmd = {"kind": "command", "cmd": "python3 -c \"print('ok')\""}

    def tearDown(self):
        for name in os.listdir(self.root):
            os.remove(os.path.join(self.root, name))
        os.rmdir(self.root)

    def test_a_declared_row_is_not_a_voter(self):
        config = {
            "checkpoints": [
                row(cell="CELL LIVE", checkpoint=self.pass_cmd),
                row(cell="CELL DECLARED", state="declared", checkpoint=self.pass_cmd),
            ]
        }
        results = checkpoints.run_all(config, self.root)
        voters = [r["cell"] for r in results if r["state"] == "live" and r["ok"] is True]
        self.assertEqual(voters, ["CELL LIVE"])

    def test_a_failing_live_row_is_not_a_voter(self):
        config = {
            "checkpoints": [
                row(cell="CELL LIVE", checkpoint=self.pass_cmd),
                row(cell="CELL BROKEN", checkpoint={"kind": "file", "path": "gone.py"}),
            ]
        }
        results = checkpoints.run_all(config, self.root)
        voters = [r["cell"] for r in results if r["state"] == "live" and r["ok"] is True]
        self.assertEqual(voters, ["CELL LIVE"])

    def test_main_exits_one_when_a_live_row_fails(self):
        path = os.path.join(self.root, "c.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {"checkpoints": [row(checkpoint={"kind": "file", "path": "gone.py"})]},
                handle,
            )
        self.assertEqual(checkpoints.main(["--config", path, "--root", self.root]), 1)

    def test_main_exits_zero_when_every_live_row_passes(self):
        path = os.path.join(self.root, "c.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"checkpoints": [row(checkpoint=self.pass_cmd)]}, handle)
        self.assertEqual(checkpoints.main(["--config", path, "--root", self.root]), 0)

    def test_an_unreadable_config_is_not_a_pass(self):
        self.assertEqual(
            checkpoints.main(["--config", os.path.join(self.root, "nope.json"), "--root", self.root]),
            2,
        )


class TestTheRealFile(unittest.TestCase):
    def test_the_config_parses_and_every_row_has_the_five_fields(self):
        path = os.path.join(os.path.dirname(HERE), "config", "checkpoints.json")
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
        rows = config["checkpoints"]
        self.assertGreater(len(rows), 0)
        for entry in rows:
            for field in ("cell", "owns", "checkpoint", "pass", "state"):
                self.assertIn(field, entry, "{} has no {}".format(entry.get("cell"), field))
            self.assertIn(entry["state"], ("live", "declared"))

    def test_every_operational_cell_in_the_council_has_a_row(self):
        base = os.path.dirname(HERE)
        with open(os.path.join(base, "config", "council.json"), "r", encoding="utf-8") as handle:
            council = json.load(handle)
        wanted = {
            c["cell"]
            for c in council["cells"]
            if c.get("status") in ("operational", "external")
        }
        with open(os.path.join(base, "config", "checkpoints.json"), "r", encoding="utf-8") as handle:
            have = {r["cell"] for r in json.load(handle)["checkpoints"]}
        self.assertEqual(wanted - have, set(), "an operational cell has no checkpoint row")


if __name__ == "__main__":
    unittest.main()
