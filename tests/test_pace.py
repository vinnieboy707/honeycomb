# PURPOSE: Test file that checks test pace for honeycomb.
"""Tests for the one shared brake and cache. No socket.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import email.message
import io
import json
import os
import tempfile
import unittest
import urllib.error

from honeycomb.pace import Pacer, RateLimited, TTL, kind_of

CANDLES = "https://api.geckoterminal.com/api/v2/networks/base/pools/0xp/ohlcv/hour?limit=24"
POOLS = "https://api.geckoterminal.com/api/v2/networks/base/tokens/0xt/pools"
SEARCH = "https://api.dexscreener.com/latest/dex/search?q=USDC%20base"


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds


class Opener:
    """Answers with the same body, and counts how often it was asked."""

    def __init__(self, body=None, fail_once_429=None):
        self.body = body or {"ok": True}
        self.calls = 0
        self.fail_once_429 = fail_once_429

    def __call__(self, request, timeout=None):
        self.calls += 1
        if self.fail_once_429 is not None and self.calls == 1:
            headers = email.message.Message()
            headers["Retry-After"] = str(self.fail_once_429)
            raise urllib.error.HTTPError(request.full_url, 429, "slow down", headers, None)
        return io.BytesIO(json.dumps(self.body).encode("utf-8"))


def pacer(opener, clock, ceiling=8.0, min_interval=0.4):
    return Pacer(cache_dir=os.path.join(tempfile.mkdtemp(), "cache"),
                 min_interval=min_interval, ceiling=ceiling,
                 opener=opener, clock=clock, sleep=clock.sleep)


class TestKind(unittest.TestCase):
    def test_each_url_gets_its_kind_and_its_life(self):
        self.assertEqual(kind_of(CANDLES), "candles")
        self.assertEqual(kind_of(POOLS), "pools")
        self.assertEqual(kind_of(SEARCH), "search")
        self.assertEqual(TTL["candles"], 300)
        self.assertEqual(TTL["pools"], 600)
        self.assertEqual(TTL["search"], 60)


class TestCache(unittest.TestCase):
    def test_the_second_call_is_served_from_cache(self):
        clock, opener = Clock(), Opener()
        p = pacer(opener, clock)
        first = p.get(CANDLES)
        second = p.get(CANDLES)
        self.assertEqual(first, second)
        self.assertEqual(opener.calls, 1, "the host was asked twice")
        self.assertEqual(p.stats["hits"], 1)
        self.assertEqual(p.stats["calls"], 1)

    def test_a_candle_answer_expires_after_five_minutes(self):
        clock, opener = Clock(), Opener()
        p = pacer(opener, clock)
        p.get(CANDLES)
        clock.t += TTL["candles"] + 1
        p.get(CANDLES)
        self.assertEqual(opener.calls, 2)
        self.assertEqual(p.stats["hits"], 0)

    def test_a_pool_answer_lives_longer_than_a_search_answer(self):
        clock, opener = Clock(), Opener()
        p = pacer(opener, clock)
        p.get(POOLS)
        p.get(SEARCH)
        clock.t += TTL["search"] + 1
        p.get(SEARCH)
        p.get(POOLS)
        self.assertEqual(opener.calls, 3, "the pool list should still be cached")


class TestPacing(unittest.TestCase):
    def test_two_calls_are_spaced_by_the_minimum_interval(self):
        clock, opener = Clock(), Opener()
        p = pacer(opener, clock, min_interval=0.5)
        p.get(CANDLES)
        p.get(POOLS)
        self.assertEqual(len(clock.slept), 1)
        self.assertAlmostEqual(clock.slept[0], 0.5, places=6)


class TestRetry(unittest.TestCase):
    def test_one_retry_after_a_429_and_the_wait_is_honoured(self):
        clock, opener = Clock(), Opener(fail_once_429=1)
        p = pacer(opener, clock)
        body = p.get(CANDLES)
        self.assertTrue(body["ok"])
        self.assertEqual(p.stats["retries"], 1)
        self.assertEqual(opener.calls, 2)
        self.assertIn(1.0, clock.slept)

    def test_a_wait_past_the_ceiling_is_refused_not_slept(self):
        clock, opener = Clock(), Opener(fail_once_429=100)
        p = pacer(opener, clock, ceiling=8.0)
        with self.assertRaises(RateLimited) as caught:
            p.get(CANDLES)
        self.assertEqual(caught.exception.status, 429)
        self.assertAlmostEqual(caught.exception.wait, 100.0)
        self.assertEqual(clock.slept, [], "it slept past the ceiling")
        self.assertEqual(opener.calls, 1, "it retried anyway")

    def test_no_second_retry(self):
        class Always429:
            def __init__(self):
                self.calls = 0

            def __call__(self, request, timeout=None):
                self.calls += 1
                headers = email.message.Message()
                headers["Retry-After"] = "1"
                raise urllib.error.HTTPError(request.full_url, 429, "slow", headers, None)

        clock, opener = Clock(), Always429()
        p = pacer(opener, clock)
        with self.assertRaises(RateLimited):
            p.get(CANDLES)
        self.assertEqual(opener.calls, 2)


if __name__ == "__main__":
    unittest.main()
