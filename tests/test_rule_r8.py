#!/usr/bin/env python3
# PURPOSE: Test file that checks test rule r8 for honeycomb.
"""R8 accuracy and persistence: the tests that can fail.

Each test here breaks when the part of the rule it names is removed from
scripts/accuracy.py. Read docs/skills/R8-accuracy-and-persistence.md first.
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import accuracy  # noqa: E402


def raiser(message):
    def call(_timeout_ms):
        raise RuntimeError(message)
    return call


RULE_MAP = os.path.join(ROOT, "docs", "skills", "rule-tests.json")


class TestR8AccuracyAndPersistence(unittest.TestCase):
    def test_a_failed_read_renders_as_failed_never_as_zero_or_empty(self):
        """A stub that throws renders FAILED with the error, not "0 results"."""
        ladder = accuracy.Ladder("jobs", [("api", raiser("connection reset"))], sleep=lambda _s: None)
        reading = ladder.run()

        self.assertFalse(reading.ok)
        self.assertEqual(reading.render(), f"FAILED: {reading.error}")
        self.assertIn("connection reset", reading.render())
        for wrong in ("0 results", "0 jobs found", "none found", "[]"):
            self.assertNotIn(wrong, reading.render())
        self.assertIsNone(reading.value)

    def test_the_ladder_climbs_to_a_different_method_before_it_reports(self):
        """Rung 1 keeps the method, rung 2 changes it, rung 3 reaches a second source."""
        tried = []

        def method(name):
            def call(_timeout_ms):
                tried.append(name)
                raise RuntimeError(f"{name} did not answer")
            return call

        waits = []
        ladder = accuracy.Ladder(
            "fee",
            [("plain-fetch", method("plain-fetch")), ("json-api", method("json-api")), ("second-source", method("second-source"))],
            sleep=waits.append,
        )
        reading = ladder.run()

        self.assertEqual(tried, ["plain-fetch", "plain-fetch", "json-api", "json-api", "second-source", "second-source"])
        self.assertEqual(len(set(tried[:3])), 2, "the third attempt must use a different method")
        self.assertEqual(len(set(tried)), 3, "the third distinct method must be reached before any report")
        self.assertEqual(len(reading.attempts), 6)
        self.assertEqual(reading.rung, 4)
        self.assertEqual(waits, [1.0, 3.0, 9.0, 9.0, 9.0])
        for word in ("plain-fetch", "json-api", "second-source", "Unblock"):
            self.assertIn(word, reading.render())

    def test_the_caps_stop_the_seventh_attempt(self):
        """Two attempts per method, three methods, six in total: the seventh never runs."""
        calls = []
        params = accuracy.load_params(ROOT)
        self.assertEqual(params["attemptsPerMethod"] * params["methodsPerTarget"], params["totalAttemptsPerFact"])

        def counted(name):
            def call(_timeout_ms):
                calls.append(name)
                raise RuntimeError(f"{name} did not answer")
            return call

        ladder = accuracy.Ladder(
            "fact",
            [("a", counted("a")), ("b", counted("b")), ("c", counted("c")), ("d", counted("d"))],
            params=params,
            sleep=lambda _s: None,
        )
        reading = ladder.run()

        self.assertEqual(len(calls), 6)
        self.assertEqual(calls.count("a"), 2)
        self.assertEqual(calls.count("d"), 0, "a fourth method is past methodsPerTarget")
        self.assertEqual(len(reading.attempts), 6)

    def test_a_money_number_with_one_source_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            accuracy.money_claim("loan size", [("rpc", 1000)])
        self.assertIn("two independent sources", str(caught.exception))

        with self.assertRaises(ValueError):
            accuracy.money_claim("loan size", [("rpc", 1000), ("rpc", 1000)])

        self.assertEqual(accuracy.money_claim("loan size", [("rpc", 1000), ("api", 1000)])["value"], 1000)

    def test_two_disagreeing_sources_are_refused_with_both_printed(self):
        with self.assertRaises(ValueError) as caught:
            accuracy.money_claim("loan size", [("rpc", 1000), ("api", 1012)])
        text = str(caught.exception)
        self.assertIn("rpc says 1000", text)
        self.assertIn("api says 1012", text)
        self.assertIn("difference 12", text)

    def test_a_send_step_is_never_retried(self):
        calls = []

        def send(_timeout_ms):
            calls.append(1)
            raise RuntimeError("nonce too low")

        reading = accuracy.send_step(send)

        self.assertEqual(len(calls), 1, "a send is attempted once and never resent")
        self.assertEqual(reading.calls, 1)
        self.assertFalse(reading.ok)
        self.assertIn("FAILED", reading.render())
        self.assertIn("nonce too low", reading.render())

    def test_the_parameters_come_from_the_one_file(self):
        params = accuracy.load_params(ROOT)
        self.assertEqual(params["attemptsPerMethod"], 2)
        self.assertEqual(params["methodsPerTarget"], 3)
        self.assertEqual(params["totalAttemptsPerFact"], 6)
        self.assertEqual(params["waitsMs"], [1000, 3000, 9000])
        self.assertEqual(params["timeoutsMs"], [20000, 40000])
        self.assertEqual(params["stepBudgetMs"], 300000)
        self.assertFalse(params["resendSends"])


    def test_the_accuracy_module_path_is_named_in_the_rule_map(self):
        """R8 says rule-tests.json names the module. This proves the name and the file."""
        import json

        with open(RULE_MAP, "r", encoding="utf-8") as handle:
            mapping = json.load(handle)
        entries = [row for row in mapping.get("rules", []) if row.get("id") == "R8"]
        self.assertEqual(len(entries), 1, "R8 has no single entry in the rule map")
        module = entries[0].get("module")
        self.assertEqual(module, "scripts/accuracy.py", "R8 names no accuracy module")
        named = os.path.realpath(os.path.join(ROOT, module))
        self.assertTrue(os.path.isfile(named), "the named module does not exist")
        self.assertEqual(named, os.path.realpath(accuracy.__file__),
                         "the named module is not the one under test")


if __name__ == "__main__":
    unittest.main()
