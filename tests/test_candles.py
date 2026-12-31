# PURPOSE: Test file that checks test candles for honeycomb.
"""Tests for candles built from Swap logs. No socket: the pacer is a fake.

The arithmetic is worked by hand in the test that checks it.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from honeycomb.candles import SWAP_TOPIC, Candles, find_block, sqrt_to_price

POOL = "0xe7030be388b8e247abe0c9fa876673e83fbcbd3c"
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
CBZEC = "0xb2000000000000000000008501b13360000cb2ec"


class FakePacer:
    """Answers the four RPC methods from a table. Counts every call."""

    def __init__(self, head=10_000, block_ts=None, logs=None, token0=CBZEC):
        self.head = head
        self.block_ts = block_ts or {}
        self.logs = logs or []
        self.token0_address = token0
        self.calls = []

    def post(self, url, payload):
        if isinstance(payload, list):
            return [{"result": self._block(int(item["params"][0], 16))} for item in payload]
        method, params = payload["method"], payload["params"]
        self.calls.append(method)
        if method == "eth_blockNumber":
            return {"result": hex(self.head)}
        if method == "eth_getBlockByNumber":
            return {"result": self._block(int(params[0], 16))}
        if method == "eth_getLogs":
            low = int(params[0]["fromBlock"], 16)
            high = int(params[0]["toBlock"], 16)
            return {"result": [log for log in self.logs
                               if low <= int(log["blockNumber"], 16) <= high]}
        if method == "eth_call":
            return {"result": "0x" + "0" * 24 + self.token0_address[2:]}
        raise AssertionError("unexpected method " + method)

    def _block(self, number):
        stamp = self.block_ts.get(number)
        if stamp is None:
            # bisection asks about blocks between the ones we listed: give them
            # a real timestamp by interpolating between the nearest known blocks
            keys = sorted(self.block_ts)
            if not keys:
                stamp = number * 2
            elif number <= keys[0]:
                stamp = self.block_ts[keys[0]] - (keys[0] - number) * 2
            elif number >= keys[-1]:
                stamp = self.block_ts[keys[-1]] + (number - keys[-1]) * 2
            else:
                lower = max(k for k in keys if k <= number)
                upper = min(k for k in keys if k >= number)
                span = max(1, upper - lower)
                step = (self.block_ts[upper] - self.block_ts[lower]) / float(span)
                stamp = int(self.block_ts[lower] + (number - lower) * step)
        return {"number": hex(number), "timestamp": hex(stamp)}


def swap_log(block, sqrt_price, amount1):
    def word(value):
        return format(value if value >= 0 else value + 2 ** 256, "064x")
    data = "0x" + word(0) + word(amount1) + word(sqrt_price) + word(0) + word(0)
    return {"blockNumber": hex(block), "data": data, "topics": [SWAP_TOPIC]}


class TestPrice(unittest.TestCase):
    def test_a_known_sqrt_price_gives_the_expected_price(self):
        # sqrtPriceX96 = 2**96 * 3 / 2  ->  raw = (3/2)**2 = 2.25
        # both tokens 18 decimals -> price = 2.25 token1 per token0
        self.assertAlmostEqual(sqrt_to_price(int(2 ** 96 * 1.5), 18, 18), 2.25, places=9)

    def test_decimals_adjust_the_right_way_token0_longer(self):
        # raw 2.25, token0 has 6 decimals and token1 has 18:
        # price = 2.25 * 10**(6-18) = 2.25e-12 token1 per token0
        self.assertAlmostEqual(sqrt_to_price(int(2 ** 96 * 1.5), 6, 18), 2.25e-12, places=20)

    def test_decimals_adjust_the_right_way_token1_longer(self):
        # raw 2.25, token0 18, token1 6 -> 2.25 * 10**12
        self.assertAlmostEqual(sqrt_to_price(int(2 ** 96 * 1.5), 18, 6), 2.25e12, places=3)


class TestWindow(unittest.TestCase):
    def test_the_swap_before_the_hour_and_the_one_on_it_land_in_different_hours(self):
        base = 1_797_000_000 // 3600 * 3600
        ts = {100: base - 1, 101: base + 60, 102: base + 3700, 103: base + 7300}
        pacer = FakePacer(head=103, block_ts=ts, token0=CBZEC,
                          logs=[swap_log(100, 2 ** 96, 10 ** 6),
                                swap_log(101, 2 ** 96, 10 ** 6),
                                swap_log(102, 2 ** 96, 10 ** 6)])
        built = Candles(pacer=pacer, cache_dir=tempfile.mkdtemp()).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=2, refresh=True)
        filled = [b for b in built["series"] if not b["empty"]]
        self.assertEqual(len(filled), 2, "two different hours were expected")
        self.assertGreaterEqual(filled[0]["trades"], 1)

    def test_bisection_finds_the_last_block_at_or_before_the_time(self):
        stamps = {1: 100, 2: 200, 3: 300, 4: 400, 5: 500}
        ask = lambda number: stamps[number]
        self.assertEqual(find_block(ask, 300, 5), 3)
        self.assertEqual(find_block(ask, 301, 5), 3)
        self.assertEqual(find_block(ask, 500, 5), 5)
        self.assertEqual(find_block(ask, 50, 5), 1)


class TestBuckets(unittest.TestCase):
    def test_an_hour_with_no_trade_is_an_empty_bucket_not_a_gap(self):
        base = 1_797_000_000 // 3600 * 3600
        ts = {50: base, 51: base + 7200}
        pacer = FakePacer(head=51, block_ts=ts, token0=CBZEC,
                          logs=[swap_log(50, 2 ** 96, 10 ** 6),
                                swap_log(51, 2 ** 96, 10 ** 6)])
        built = Candles(pacer=pacer, cache_dir=tempfile.mkdtemp()).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=3, refresh=True)
        self.assertEqual(built["count"] + built["empty_buckets"], built["asked"])
        self.assertGreater(built["empty_buckets"], 0)
        self.assertEqual(built["gaps"], [], "a quiet hour was called a gap")
        self.assertTrue(any(b["empty"] and b["trades"] == 0 for b in built["series"]))

    def test_one_candle_carries_volume_in_usd(self):
        base = 1_797_000_000 // 3600 * 3600
        pacer = FakePacer(head=61, block_ts={60: base + 60, 61: base + 3700},
                          token0=CBZEC, logs=[swap_log(60, 2 ** 96 * 2, 250_000_000)])
        built = Candles(pacer=pacer, cache_dir=tempfile.mkdtemp()).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=1, refresh=True)
        candle = built["series"][-1]
        # sqrtPriceX96 = 2 * 2**96 -> raw = 4 ; token0 8 decimals, token1 6:
        # price = 4 * 10**(8-6) = 400 token1 per token0, so usd = 1/400 = 0.0025
        # volume: 250,000,000 raw token1 / 10**6 = 250.00 USD
        self.assertAlmostEqual(candle["volume_usd"], 250.0, places=6)
        self.assertAlmostEqual(candle["close"], 0.0025, places=9)


class TestCache(unittest.TestCase):
    def test_a_cached_series_plus_a_top_up_equals_a_full_rebuild(self):
        base = 1_797_000_000 // 3600 * 3600
        stamps = {}
        logs = []
        for index in range(6):
            block = 100 + index
            stamps[block] = base + index * 3600
            logs.append(swap_log(block, 2 ** 96, 10 ** 6))

        full_pacer = FakePacer(head=105, block_ts=stamps, token0=CBZEC, logs=logs)
        full = Candles(pacer=full_pacer, cache_dir=tempfile.mkdtemp()).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=6, refresh=True)

        cache_dir = tempfile.mkdtemp()
        first = Candles(pacer=FakePacer(head=102, block_ts=stamps, token0=CBZEC,
                                        logs=logs), cache_dir=cache_dir).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=6, refresh=True)
        second_pacer = FakePacer(head=105, block_ts=stamps, token0=CBZEC, logs=logs)
        second = Candles(pacer=second_pacer, cache_dir=cache_dir).build(
            "base", POOL, CBZEC, USDC, 8, 6, hours=6)
        self.assertGreater(second["cache_reused_buckets"], 0, "the cache was not read")
        self.assertEqual(second["count"], full["count"])
        self.assertEqual([b["ts"] for b in second["series"]],
                         [b["ts"] for b in full["series"]])
        closes_full = [round(b["close"], 9) for b in full["series"] if not b["empty"]]
        closes_second = [round(b["close"], 9) for b in second["series"] if not b["empty"]]
        self.assertEqual(closes_second, closes_full)


if __name__ == "__main__":
    unittest.main()
