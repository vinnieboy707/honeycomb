# PURPOSE: Test file that checks test price bound for honeycomb.
"""price_bound: per-token spread, a recommended bound, and no number from no data.

Each test fails when its guard is removed from scripts/price_bound.py.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import price_bound  # noqa: E402


def row(round_number, token, source, price=None, error=None):
    return {"at": "2026-12-13T00:00:00Z", "round": round_number, "token": token,
            "address": "0x" + "0" * 40, "source": source, "price": price,
            "fresh": error is None, "cached": False, "age_s": 0.0, "error": error}


def write(rows, raw=None):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "s.jsonl")
    with open(path, "w", encoding="utf-8") as handle:
        if raw is not None:
            handle.write(raw)
        else:
            for entry in rows:
                handle.write(json.dumps(entry) + "\n")
    return path


def good_rounds(count=4):
    rows = []
    for number in range(1, count + 1):
        rows.append(row(number, "WETH", "dexscreener", 100.0))
        rows.append(row(number, "WETH", "geckoterminal", 100.1))
        rows.append(row(number, "WETH", "defillama", 130.0))
        rows.append(row(number, "USDbC", "dexscreener", error="no_pair"))
        rows.append(row(number, "USDbC", "geckoterminal", error="http_429"))
        rows.append(row(number, "USDbC", "defillama", 1.0))
    return rows


class TestItRefusesToInvent(unittest.TestCase):
    def run_main(self, path):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = price_bound.main([path])
        return code, out.getvalue(), err.getvalue()

    def test_an_empty_file_gives_no_number(self):
        code, out, err = self.run_main(write([], raw=""))
        self.assertEqual(code, 2)
        self.assertNotIn("bps", out)
        self.assertIn("empty", err)

    def test_a_file_with_no_line_gives_no_number(self):
        code, out, err = self.run_main(write([], raw="\n\n"))
        self.assertEqual(code, 2)
        self.assertNotIn("bps", out)
        self.assertIn("no line", err)

    def test_a_malformed_line_is_named_and_gives_no_number(self):
        code, out, err = self.run_main(write([], raw='{"token": "WETH"\n'))
        self.assertEqual(code, 2)
        self.assertNotIn("bps", out)
        self.assertIn("line 1 is not JSON", err)

    def test_a_missing_file_gives_no_number(self):
        code, out, err = self.run_main("/tmp/there-is-no-sample-here.jsonl")
        self.assertEqual(code, 2)
        self.assertNotIn("bps", out)
        self.assertIn("no such file", err)

    def test_a_file_with_no_pair_gives_no_number(self):
        rows = [row(1, "USDbC", "dexscreener", error="no_pair"),
                row(1, "USDbC", "defillama", 1.0)]
        code, out, err = self.run_main(write(rows))
        self.assertEqual(code, 2)
        self.assertNotIn("bps", out)
        self.assertIn("no round has two prices", err)


class TestTheNumbersItPrints(unittest.TestCase):
    def run_main(self, path):
        out = io.StringIO()
        with redirect_stdout(out):
            code = price_bound.main([path])
        return code, out.getvalue()

    def test_it_prints_n_and_the_spread_percentiles_per_token(self):
        code, out = self.run_main(write(good_rounds(4)))
        self.assertEqual(code, 0)
        weth = [line for line in out.splitlines() if line.startswith("WETH")][0]
        parts = weth.split()
        self.assertEqual(parts[1], "4")                 # n
        self.assertIn("10.00", parts[2])                # p50, ~9.995 bps
        self.assertIn("10.00", parts[3])                # p95
        self.assertIn("10.00", parts[4])                # max

    def test_a_token_with_no_pair_is_named_with_its_errors(self):
        code, out = self.run_main(write(good_rounds(4)))
        self.assertEqual(code, 0)
        usdbc = [line for line in out.splitlines() if line.startswith("USDbC")][0]
        self.assertIn("no paired round", usdbc)
        self.assertIn("no_pair", usdbc)
        self.assertIn("http_429", usdbc)

    def test_the_bound_is_the_widest_p99_with_the_margin(self):
        code, out = self.run_main(write(good_rounds(4)))
        self.assertEqual(code, 0)
        # p99 of ten bps is ten bps; 10 x 1.5 = 15
        self.assertIn("recommended bound 15 bps", out)
        self.assertIn("recommends only", out)

    def test_a_small_sample_says_it_is_provisional(self):
        code, out = self.run_main(write(good_rounds(2)))
        self.assertEqual(code, 0)
        self.assertIn("provisional", out)


class TestItChangesNothing(unittest.TestCase):
    def test_the_input_file_is_unchanged_and_nothing_else_is_written(self):
        path = write(good_rounds(3))
        folder = os.path.dirname(path)
        with open(path, "rb") as handle:
            before = hashlib.sha256(handle.read()).hexdigest()
        listing = sorted(os.listdir(folder))
        with redirect_stdout(io.StringIO()):
            price_bound.main([path])
        with open(path, "rb") as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), before)
        self.assertEqual(sorted(os.listdir(folder)), listing,
                         "price_bound wrote a file; it must only recommend")


if __name__ == "__main__":
    unittest.main()
