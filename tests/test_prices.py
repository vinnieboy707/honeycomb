"""The two-source price: agreement, the bound, and a failed read that stays FAILED.

Each test fails when its guard is removed from honeycomb/prices.py.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import inspect
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from honeycomb import prices  # noqa: E402
from honeycomb.rotate import SourceError  # noqa: E402

TARGET = "0xB2000000000000000000008501b13360000cb2EC"
AT = "2026-12-13T00:00:00Z"


def reader(name, value=None, error=None):
    def call(address, chain, timeout):
        if error is not None:
            raise SourceError(error, "stub " + name)
        return {"price": value, "source": name, "host": "host-" + name,
                "at": AT, "detail": "stub " + name}
    return call


def quote(first=100.0, second=100.0, first_error=None, second_error=None):
    return prices.two_source_price(
        TARGET, "base", 1.0,
        readers={"dexscreener": reader("dexscreener", first, first_error),
                 "geckoterminal": reader("geckoterminal", second, second_error)})


class TestTwoSourcePrice(unittest.TestCase):
    def test_two_agreeing_sources_let_the_action_through(self):
        answer = quote(739.54, 739.54)
        self.assertTrue(answer["ok"])
        # The first source sets the price, so the trade hash and the amount at
        # risk do not change when a second source is added.
        self.assertEqual(answer["price"], 739.54)
        self.assertEqual(answer["verified_by"], "geckoterminal")
        self.assertEqual(answer["sources"], ["dexscreener", "geckoterminal"])
        self.assertEqual(answer["bound_bps"], prices.MAX_DIVERGENCE_BPS)

    def test_a_gap_above_the_bound_is_refused_with_both_prices_recorded(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            quote(100.0, 101.2)
        error = caught.exception
        self.assertEqual(error.code, "price_divergence")
        self.assertEqual(error.context["prices"],
                         {"dexscreener": 100.0, "geckoterminal": 101.2})
        self.assertEqual(error.context["sources"], ["dexscreener", "geckoterminal"])
        self.assertEqual(error.context["bound_bps"], prices.MAX_DIVERGENCE_BPS)
        self.assertTrue(error.context["spread_bps"] > prices.MAX_DIVERGENCE_BPS)
        self.assertTrue(error.context["at"], "the refusal carries no read time")
        self.assertIn("101.2", error.detail)

    def test_a_gap_inside_the_bound_is_allowed(self):
        answer = quote(100.0, 100.25)  # about 25 bps, inside 50
        self.assertTrue(answer["ok"])
        self.assertTrue(0 < answer["spread_bps"] <= prices.MAX_DIVERGENCE_BPS)

    def test_the_bound_is_the_line_and_not_a_wider_one(self):
        """Just inside passes, just outside refuses, so the constant is used."""
        inside = 100.0 * (1 + (prices.MAX_DIVERGENCE_BPS - 10) / 10000.0)
        outside = 100.0 * (1 + (prices.MAX_DIVERGENCE_BPS + 10) / 10000.0)
        self.assertTrue(quote(100.0, inside)["ok"])
        with self.assertRaises(prices.PriceRefused) as caught:
            quote(100.0, outside)
        self.assertEqual(caught.exception.code, "price_divergence")

    def test_one_failed_source_blocks_the_action_as_failed_not_as_zero(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            quote(100.0, second_error="unreachable")
        error = caught.exception
        self.assertEqual(error.code, "price_source_failed")
        self.assertEqual(error.context["failed"], "geckoterminal")
        self.assertEqual(error.context["why"], "unreachable")
        # The price that did arrive is kept, and no zero is invented anywhere.
        self.assertEqual(error.context["prices"], {"dexscreener": 100.0})
        self.assertNotIn(0, error.context["prices"].values())
        self.assertNotIn(0.0, error.context["prices"].values())

    def test_the_first_source_failing_is_also_a_refusal(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            quote(first_error="http_503")
        self.assertEqual(caught.exception.code, "price_source_failed")
        self.assertEqual(caught.exception.context["failed"], "dexscreener")
        self.assertEqual(caught.exception.context["prices"], {})

    def test_an_address_that_is_not_a_contract_is_refused(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.two_source_price("not-an-address", "base", 1.0)
        self.assertEqual(caught.exception.code, "bad_target")


class TestTheTwoSourcesAreIndependent(unittest.TestCase):
    """The config and the code must not make two reads into one read."""

    def setUp(self):
        with open(os.path.join(ROOT, "config", "price_sources.json"),
                  "r", encoding="utf-8") as handle:
            self.config = json.load(handle)
        self.sources = self.config["sources"]

    def test_the_config_names_two_sources(self):
        self.assertGreaterEqual(len(self.sources), 2)

    def test_the_two_sources_do_not_share_a_host(self):
        hosts = [row["host"].lower() for row in self.sources]
        self.assertEqual(len(set(hosts)), len(hosts), "two sources share a host: " + str(hosts))

    def test_the_two_sources_do_not_share_a_reader(self):
        readers = [row["reader"] for row in self.sources]
        self.assertEqual(len(set(readers)), len(readers), "the same reader twice: " + str(readers))
        for path in readers:
            module, _, name = path.rpartition(".")
            self.assertIn(name, [key for key in dir(prices)] if module == "honeycomb.prices"
                          else dir(__import__(module, fromlist=[name])))

    def test_the_second_reader_does_not_call_the_first_one(self):
        second = inspect.getsource(prices.read_geckoterminal)
        first = inspect.getsource(prices.read_dexscreener)
        self.assertIn("GeckoTerminal", second)
        self.assertNotIn("Dexscreener", second, "the second source runs the first one's code")
        self.assertIn("Dexscreener", first)
        self.assertNotEqual(prices.GeckoTerminal.HOST, "api.dexscreener.com")
        self.assertNotEqual(prices.READERS["geckoterminal"], prices.READERS["dexscreener"])

    def test_a_config_that_lists_one_host_twice_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        path = os.path.join(folder, "config", "price_sources.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"sources": [
                {"name": "dexscreener", "host": "api.dexscreener.com"},
                {"name": "geckoterminal", "host": "api.dexscreener.com"}]}, handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "not_independent")

    def test_a_config_with_one_source_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        path = os.path.join(folder, "config", "price_sources.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"sources": [{"name": "dexscreener", "host": "api.dexscreener.com"}]},
                      handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "not_independent")

    def test_a_source_the_code_cannot_read_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        path = os.path.join(folder, "config", "price_sources.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"sources": [{"name": "dexscreener", "host": "a"},
                                   {"name": "made-up", "host": "b"}]}, handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "unknown_source")


if __name__ == "__main__":
    unittest.main()
