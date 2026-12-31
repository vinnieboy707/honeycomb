# PURPOSE: Test file that checks test rule guards for honeycomb.
"""R8 step budget and R4 four-field numbers: two rules that had no code.

Each test fails when its guard is removed from scripts/accuracy.py.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import accuracy  # noqa: E402


def params(**overrides):
    base = {
        "attemptsPerMethod": 2,
        "methodsPerTarget": 3,
        "totalAttemptsPerFact": 6,
        "waitsMs": [1000, 3000, 9000],
        "timeoutsMs": [20000, 40000],
        "stepBudgetMs": 300000,
        "resendSends": False,
    }
    base.update(overrides)
    return base


def slow(_timeout_ms):
    import time
    time.sleep(0.05)
    raise RuntimeError("still nothing")


class TestStepBudget(unittest.TestCase):
    def test_the_budget_stops_the_ladder_before_the_attempt_cap(self):
        ladder = accuracy.Ladder("fee", [("api", slow)], params=params(stepBudgetMs=5),
                                 sleep=lambda _s: None)
        reading = ladder.run()
        self.assertFalse(reading.ok)
        self.assertIn("step budget", reading.error)
        self.assertLess(len(reading.attempts), 6, "the ladder climbed past its budget")
        self.assertGreaterEqual(len(reading.attempts), 1)

    def test_a_read_inside_the_budget_still_succeeds(self):
        ladder = accuracy.Ladder("fee", [("api", lambda _ms: 12.5)],
                                 params=params(stepBudgetMs=60000), sleep=lambda _s: None)
        reading = ladder.run()
        self.assertTrue(reading.ok)
        self.assertEqual(reading.value, 12.5)


class TestTheFourFieldNumber(unittest.TestCase):
    def test_a_complete_number_passes(self):
        answer = accuracy.validate_measurement(42.0, n=8, window="2 min",
                                               source="dexscreener+geckoterminal",
                                               bound="50 bps")
        self.assertEqual(answer["value"], 42.0)
        self.assertEqual(answer["n"], 8)

    def test_a_number_missing_any_one_field_is_refused_and_named(self):
        full = dict(n=8, window="2 min", source="dexscreener", bound="50 bps")
        for field in accuracy.NUMBER_FIELDS:
            given = dict(full)
            given[field] = "" if field != "n" else None
            with self.assertRaises(ValueError) as caught:
                accuracy.validate_measurement(42.0, **given)
            self.assertIn(field, str(caught.exception))

    def test_a_sample_count_that_is_not_a_count_is_refused(self):
        for bad in (0, -1, "many"):
            with self.assertRaises(ValueError):
                accuracy.validate_measurement(1.0, n=bad, window="1 min",
                                              source="s", bound="b")


if __name__ == "__main__":
    unittest.main()
