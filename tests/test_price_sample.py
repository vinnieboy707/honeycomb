# PURPOSE: Test file that checks test price sample for honeycomb.
"""price_sample: one line per token and source, a 429 as an error, exit 0.

Each test fails when its guard is removed from scripts/price_sample.py.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import price_sample  # noqa: E402
from honeycomb.rotate import SourceError  # noqa: E402

FLASH = """
const TOKENS: Record<string, Address> = {
  WETH: '0x4200000000000000000000000000000000000006',
  USDC: '0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913',
};
const SINGLE_HOP: AllowedPath[] = [
  { label: 'WETH \u2192 USDC, 0.05%', fee: 500 },
  { label: 'USDC \u2192 WETH, 0.05%', fee: 500 },
].map(({ label, fee }) => label);
"""


def reader(name, value=None, error=None):
    def call(address, chain, timeout):
        if error is not None:
            raise SourceError(error, "stub " + name)
        return {"price": value, "source": name, "host": "h-" + name, "at": "t"}
    return call


def trio(dex=100.0, gecko=100.0, llama=100.0, gecko_error=None, llama_error=None):
    return {"dexscreener": reader("dexscreener", dex),
            "geckoterminal": reader("geckoterminal", gecko, gecko_error),
            "defillama": reader("defillama", llama, llama_error)}


def ticking(start=1000.0, step=1.0):
    now = [start]

    def clock():
        now[0] += step
        return now[0]
    return clock


class TestTheTokensComeFromTheKeeper(unittest.TestCase):
    def test_the_tokens_are_the_ones_its_paths_use(self):
        tokens = price_sample.route_tokens(FLASH)
        self.assertEqual([row["token"] for row in tokens], ["WETH", "USDC"])
        self.assertEqual(tokens[0]["address"], "0x4200000000000000000000000000000000000006")

    def test_a_two_hop_label_with_a_fee_after_each_token_still_parses(self):
        text = FLASH.replace(
            "{ label: 'USDC \u2192 WETH, 0.05%', fee: 500 },",
            "{ label: 'USDC \u2192 WETH 0.01% \u2192 USDC 0.05%', fee: 100 },")
        self.assertEqual([row["token"] for row in price_sample.route_tokens(text)],
                         ["WETH", "USDC"])

    def test_a_path_with_an_unknown_token_is_refused(self):
        broken = FLASH.replace("{ label: 'WETH \u2192 USDC, 0.05%', fee: 500 },",
                               "{ label: 'WETH \u2192 NOPE, 0.05%', fee: 500 },")
        with self.assertRaises(price_sample.SampleRefused):
            price_sample.route_tokens(broken)

    def test_a_key_is_sent_but_never_printed_or_written(self):
        seen = {}

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *rest):
                return False

        payload = json.dumps({"content": __import__("base64")
                              .b64encode(FLASH.encode()).decode()}).encode()
        original = price_sample.urllib.request.urlopen

        def fake(request, timeout=None):
            seen["url"] = request.full_url
            seen["auth"] = request.get_header("Authorization")
            return Reply(payload)

        os.environ["GITHUB_TOKEN"] = "ghp_testvalue"
        price_sample.urllib.request.urlopen = fake
        try:
            text = price_sample.fetch_flash()
        finally:
            price_sample.urllib.request.urlopen = original
            del os.environ["GITHUB_TOKEN"]
        self.assertIn("WETH", text)
        self.assertEqual(seen["auth"], "Bearer ghp_testvalue")
        self.assertNotIn("ghp_testvalue", seen["url"])


class TestOneLinePerRead(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.out = os.path.join(self.folder, "prices.jsonl")

    def run_sample(self, readers, rounds=2):
        tokens = price_sample.route_tokens(FLASH)
        code = price_sample.sample(self.out, 3600, 0.0, tokens=tokens,
                                   readers=readers, rounds=rounds,
                                   clock=ticking(), sleep=lambda s: None,
                                   echo=lambda line: None)
        with open(self.out, "r", encoding="utf-8") as handle:
            return code, [json.loads(line) for line in handle if line.strip()]

    def test_every_round_writes_a_line_for_every_token_and_source(self):
        code, rows = self.run_sample(trio(), rounds=2)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 2 * 3 * 2)      # rounds x sources x tokens
        self.assertEqual({row["source"] for row in rows},
                         {"dexscreener", "geckoterminal", "defillama"})
        for row in rows:
            for field in ("at", "round", "token", "address", "source", "price",
                          "fresh", "cached", "age_s", "error"):
                self.assertIn(field, row)
            self.assertIsNone(row["error"])
            self.assertTrue(row["fresh"])
            self.assertFalse(row["cached"])

    def test_a_429_is_an_error_line_not_a_missing_round(self):
        code, rows = self.run_sample(trio(gecko_error="http_429"))
        self.assertEqual(code, 0, "a source failure must not change the exit code")
        gecko = [row for row in rows if row["source"] == "geckoterminal"]
        self.assertEqual(len(gecko), 4, "a rate-limited read lost its line")
        for row in gecko:
            self.assertEqual(row["error"], "http_429")
            self.assertIsNone(row["price"])
            self.assertFalse(row["fresh"])

    def test_every_source_failing_still_writes_every_line_and_exits_zero(self):
        code, rows = self.run_sample(trio(gecko_error="http_429",
                                          llama_error="unreachable"), rounds=1)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 6)
        self.assertEqual(len([row for row in rows if row["error"]]), 4)


class TestTheCommandLine(unittest.TestCase):
    def test_a_duration_of_zero_is_refused(self):
        with redirect_stdout(io.StringIO()):
            code = price_sample.main(["--out", "/tmp/x.jsonl", "--duration", "0"])
        self.assertEqual(code, 2)

    def test_a_flash_file_that_is_missing_is_refused(self):
        with redirect_stdout(io.StringIO()):
            code = price_sample.main(["--out", "/tmp/x.jsonl", "--duration", "5",
                                      "--flash", "/tmp/does-not-exist.ts"])
        self.assertEqual(code, 2)

    def test_a_short_run_writes_the_file_from_a_local_flash(self):
        folder = tempfile.mkdtemp()
        flash = os.path.join(folder, "flash.ts")
        with open(flash, "w", encoding="utf-8") as handle:
            handle.write(FLASH)
        out = os.path.join(folder, "p.jsonl")
        fakes = trio()
        original = price_sample.prices.READERS
        price_sample.prices.READERS = fakes
        try:
            with redirect_stdout(io.StringIO()):
                code = price_sample.main(["--out", out, "--duration", "5", "--gap", "0",
                                          "--rounds", "1", "--flash", flash])
        finally:
            price_sample.prices.READERS = original
        self.assertEqual(code, 0)
        with open(out, "r", encoding="utf-8") as handle:
            self.assertEqual(len([line for line in handle if line.strip()]), 6)


if __name__ == "__main__":
    unittest.main()
