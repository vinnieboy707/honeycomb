# PURPOSE: Test file that checks test prices for honeycomb.
"""The price gate: two of three agree, a cache with a life, and no invented zero.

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


def three(dex=None, gecko=None, llama=None,
          dex_error=None, gecko_error=None, llama_error=None):
    return {"dexscreener": reader("dexscreener", dex, dex_error),
            "geckoterminal": reader("geckoterminal", gecko, gecko_error),
            "defillama": reader("defillama", llama, llama_error)}


class TestTwoOfThree(unittest.TestCase):
    def setUp(self):
        prices.clear_cache()

    def test_all_three_agreeing_let_the_action_through(self):
        answer = prices.two_source_price(TARGET, "base", 1.0,
                                         readers=three(100.0, 100.0, 100.0),
                                         use_cache=False)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["price"], 100.0)
        self.assertEqual(answer["sources"], ["dexscreener", "geckoterminal"])

    def test_two_agreeing_sources_win_when_the_third_is_far_away(self):
        """The gate needs two of three, so one bad provider cannot block or move it."""
        answer = prices.two_source_price(TARGET, "base", 1.0,
                                         readers=three(100.0, 100.1, 130.0),
                                         use_cache=False)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["sources"], ["dexscreener", "geckoterminal"])
        self.assertEqual(answer["price"], 100.0)
        self.assertTrue(answer["spread_bps"] < prices.MAX_DIVERGENCE_BPS)

    def test_two_agreeing_sources_later_in_the_list_also_count(self):
        answer = prices.two_source_price(TARGET, "base", 1.0,
                                         readers=three(dex_error="http_500", gecko=100.0,
                                                       llama=100.2),
                                         use_cache=False)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["sources"], ["geckoterminal", "defillama"])

    def test_one_answer_alone_waits(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.two_source_price(TARGET, "base", 1.0,
                                    readers=three(100.0, gecko_error="http_429",
                                                  llama_error="unreachable"),
                                    use_cache=False)
        error = caught.exception
        self.assertEqual(error.code, "price_source_failed")
        self.assertEqual(error.context["prices"], {"dexscreener": 100.0})
        self.assertEqual(sorted(error.context["failed"]), ["defillama", "geckoterminal"])
        self.assertIn("2 needed", error.detail)

    def test_no_answer_is_a_refusal_not_a_zero(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.two_source_price(TARGET, "base", 1.0,
                                    readers=three(dex_error="x", gecko_error="y",
                                                  llama_error="z"), use_cache=False)
        self.assertEqual(caught.exception.code, "price_source_failed")
        self.assertEqual(caught.exception.context["prices"], {})

    def test_no_two_sources_inside_the_bound_is_a_refusal_with_every_price(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.two_source_price(TARGET, "base", 1.0,
                                    readers=three(100.0, 130.0, 160.0), use_cache=False)
        error = caught.exception
        self.assertEqual(error.code, "price_divergence")
        self.assertEqual(len(error.context["prices"]), 3)
        self.assertTrue(error.context["spread_bps"] > prices.MAX_DIVERGENCE_BPS)

    def test_an_address_that_is_not_a_contract_is_refused(self):
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.two_source_price("not-an-address", "base", 1.0, use_cache=False)
        self.assertEqual(caught.exception.code, "bad_target")


class TestTheCacheHasALife(unittest.TestCase):
    def setUp(self):
        prices.clear_cache()
        self.now = [1000.0]

    def clock(self):
        return self.now[0]

    def read(self, readers):
        return prices.two_source_price(TARGET, "base", 1.0, readers=readers,
                                       clock=self.clock)

    def test_a_rate_limited_source_may_use_a_young_cached_price(self):
        self.read(three(100.0, 100.0, 100.0))          # fills the cache
        self.now[0] += 30.0
        # 100.05 is 5 bps from the cached 100.0, so the pair is inside the bound.
        answer = self.read(three(100.05, gecko_error="http_429", llama_error="http_429"))
        self.assertTrue(answer["ok"])
        used = {row["source"]: row for row in answer["used"]}
        self.assertTrue(used["dexscreener"]["fresh"])
        self.assertFalse(used["geckoterminal"]["fresh"])
        self.assertEqual(used["geckoterminal"]["age_s"], 30.0)
        self.assertEqual(answer["fresh"], [True, False])

    def test_a_cache_older_than_the_life_is_a_failed_read(self):
        self.read(three(100.0, 100.0, 100.0))
        self.now[0] += prices.CACHE_MAX_AGE_SECONDS + 1
        with self.assertRaises(prices.PriceRefused) as caught:
            self.read(three(101.0, gecko_error="http_429", llama_error="http_429"))
        error = caught.exception
        self.assertEqual(error.code, "price_source_failed")
        self.assertEqual(sorted(error.context["failed"]), ["defillama", "geckoterminal"])
        self.assertNotIn(0, error.context["prices"].values())

    def test_a_fresh_read_beats_two_cached_values(self):
        """Two stale prices that agree must not outrank one fresh read."""
        self.read(three(100.0, 100.0, 100.0))
        self.now[0] += 20.0
        answer = self.read(three(100.05, gecko_error="http_429", llama_error="http_429"))
        self.assertIn("dexscreener", answer["sources"])
        self.assertTrue(answer["used"][0]["fresh"])

    def test_a_cached_price_is_never_shown_as_fresh(self):
        self.read(three(100.0, 100.0, 100.0))
        self.now[0] += 10.0
        answer = self.read(three(100.0, gecko_error="http_429", llama_error="http_429"))
        cached = [row for row in answer["used"] if row["source"] == "geckoterminal"][0]
        self.assertFalse(cached["fresh"])
        self.assertGreater(cached["age_s"], 0)

    def test_a_fresh_read_replaces_the_cached_one(self):
        self.read(three(100.0, 100.0, 100.0))
        self.now[0] += 10.0
        self.read(three(120.0, 120.0, 120.0))
        self.now[0] += 5.0
        answer = self.read(three(120.0, gecko_error="http_429",
                                 llama_error="http_429"))
        used = {row["source"]: row for row in answer["used"]}
        self.assertEqual(used["geckoterminal"]["price"], 120.0)
        self.assertEqual(used["geckoterminal"]["age_s"], 5.0)

    def test_the_life_is_a_named_constant_with_a_reason(self):
        self.assertIsInstance(prices.CACHE_MAX_AGE_SECONDS, int)
        self.assertGreater(prices.CACHE_MAX_AGE_SECONDS, 0)
        source = inspect.getsource(prices)
        self.assertIn("CACHE_MAX_AGE_SECONDS = %d" % prices.CACHE_MAX_AGE_SECONDS, source)
        self.assertIn("longest observed run", source)


class TestTheSourcesAreIndependent(unittest.TestCase):
    """The config and the code must not make two reads into one read."""

    def setUp(self):
        with open(os.path.join(ROOT, "config", "price_sources.json"),
                  "r", encoding="utf-8") as handle:
            self.config = json.load(handle)
        self.sources = self.config["sources"]

    def test_the_config_names_at_least_two_sources(self):
        self.assertGreaterEqual(len(self.sources), 2)

    def test_the_sources_do_not_share_a_host(self):
        hosts = [row["host"].lower() for row in self.sources]
        self.assertEqual(len(set(hosts)), len(hosts), "two sources share a host: " + str(hosts))

    def test_the_sources_do_not_share_a_reader(self):
        readers = [row["reader"] for row in self.sources]
        self.assertEqual(len(set(readers)), len(readers), "the same reader twice: " + str(readers))

    def test_no_reader_calls_another_one(self):
        first = inspect.getsource(prices.read_dexscreener)
        second = inspect.getsource(prices.read_geckoterminal)
        third = inspect.getsource(prices.read_defillama)
        self.assertIn("Dexscreener", first)
        self.assertIn("GeckoTerminal", second)
        self.assertIn("DefiLlama", third)
        for name, body in (("geckoterminal", second), ("defillama", third)):
            for other in ("Dexscreener", "GeckoTerminal", "DefiLlama"):
                if other.lower() in name:
                    continue
                self.assertNotIn(other, body, "{} runs {}'s code".format(name, other))
        hosts = {prices.GeckoTerminal.HOST, prices.DefiLlama.HOST, "api.dexscreener.com"}
        self.assertEqual(len(hosts), 3)

    def test_a_config_that_lists_one_host_twice_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        with open(os.path.join(folder, "config", "price_sources.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"sources": [
                {"name": "dexscreener", "host": "api.dexscreener.com"},
                {"name": "geckoterminal", "host": "api.dexscreener.com"}]}, handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "not_independent")

    def test_a_config_with_one_source_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        with open(os.path.join(folder, "config", "price_sources.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"sources": [{"name": "dexscreener", "host": "api.dexscreener.com"}]},
                      handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "not_independent")

    def test_a_source_the_code_cannot_read_is_refused(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "config"))
        with open(os.path.join(folder, "config", "price_sources.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"sources": [{"name": "dexscreener", "host": "a"},
                                   {"name": "made-up", "host": "b"}]}, handle)
        with self.assertRaises(prices.PriceRefused) as caught:
            prices.load_sources(folder)
        self.assertEqual(caught.exception.code, "unknown_source")


if __name__ == "__main__":
    unittest.main()
