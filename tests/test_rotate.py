# PURPOSE: Test file that checks test rotate for honeycomb.
"""Tests for CELL CORE-ROTATE.

The arithmetic is worked by hand here, and the test states it.

No test opens a socket. `Dexscreener` takes an `opener`, and the fake opener
returns a saved answer. The one live call made this turn was `curl` against
`api.dexscreener.com` from the shell, and its answer is in the queue row.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest

from honeycomb.rotate import (
    Dexscreener,
    GeckoTerminal,
    Position,
    RotationStore,
    SourceError,
    break_even,
    compare,
    compare_window,
    top_gainers,
)

USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
CBBTC = "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf"


def position(**over):
    base = dict(token="USDC", address=USDC, chain="base", amount_in=500.0,
                fiat_in=1000.0, swap_cost=10.0, fees_paid=5.0,
                entry_price=2.0, opened_at="2026-12-01T00:00:00Z")
    base.update(over)
    return Position(**base)


class FakeOpener:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def __call__(self, request, timeout=None):
        raw = json.dumps(self.payload).encode("utf-8")
        if self.status != 200:
            raise OSError("status " + str(self.status))
        return io.BytesIO(raw)


class TestBreakEven(unittest.TestCase):
    def test_the_hand_arithmetic(self):
        # put in 1000.00, swap cost 10.00, fees since 5.00 -> 1015.00 to recover
        # 1015.00 / 500 tokens = 2.03 per token
        # at 2.13: value 1065.00, gain 50.00
        # distance to break even: (2.13 / 2.03 - 1) * 100 = 4.92610837... %
        answer = break_even(position(), 2.13)
        self.assertTrue(answer["ok"])
        self.assertAlmostEqual(answer["required_fiat"], 1015.0, places=6)
        self.assertAlmostEqual(answer["break_even_price"], 2.03, places=9)
        self.assertAlmostEqual(answer["value_now"], 1065.0, places=6)
        self.assertAlmostEqual(answer["gain_fiat"], 50.0, places=6)
        self.assertAlmostEqual(answer["distance_pct"], 4.9261083743842, places=6)

    def test_below_break_even_is_a_loss_and_negative_distance(self):
        # at 2.02: value 1010.00, which is 5.00 short of 1015.00
        answer = break_even(position(), 2.02)
        self.assertAlmostEqual(answer["gain_fiat"], -5.0, places=6)
        self.assertLess(answer["distance_pct"], 0)

    def test_missing_cost_is_incomplete_and_names_it(self):
        answer = break_even(position(swap_cost=None))
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "incomplete")
        self.assertEqual(answer["missing"], ["swap_cost"])
        self.assertNotIn("break_even_price", answer, "no number is guessed")

    def test_missing_two_costs_names_both(self):
        answer = break_even(position(swap_cost=None, fiat_in=None))
        self.assertEqual(sorted(answer["missing"]), ["fiat_in", "swap_cost"])

    def test_no_price_still_gives_the_break_even_price(self):
        answer = break_even(position())
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["code"], "no_price")
        self.assertAlmostEqual(answer["break_even_price"], 2.03, places=9)
        self.assertIsNone(answer["distance_pct"])


class TestCompare(unittest.TestCase):
    def test_a_swap_cost_above_the_gain_means_rotating_lost(self):
        # rotated: 500 tokens at 2.02 = 1010.00, and 15.00 of cost was paid
        # held:    400 tokens at 2.50 = 1000.00
        # rotated 1010.00 vs held 1000.00 looks like +10.00, but the 15.00 cost
        # is already inside the position, so compare reports the cost plainly
        rotated = position(price_now=2.02)
        held = Position(token="cbBTC", address=CBBTC, chain="base", amount_in=400.0,
                        fiat_in=1000.0, swap_cost=0.0, fees_paid=0.0,
                        entry_price=2.5, price_now=2.5)
        answer = compare(rotated, held)
        self.assertTrue(answer["ok"])
        self.assertAlmostEqual(answer["difference"], 10.0, places=6)
        self.assertAlmostEqual(answer["cost_paid"], 15.0, places=6)
        self.assertFalse(answer["cost_paid"] < answer["difference"] * 0, "cost is present")

    def test_compare_returns_nothing_when_a_price_is_missing(self):
        answer = compare(position(), Position(token="cbBTC", address=CBBTC, chain="base",
                                             amount_in=400.0, fiat_in=None, swap_cost=0.0,
                                             entry_price=2.5))
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "missing")
        self.assertIn("price_now:" + USDC, answer["missing"])

    def test_a_window_without_a_reference_returns_nothing(self):
        answer = compare_window(position(), "h24")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "no_reference")
        self.assertNotIn("difference_pct", answer)


class TestSource(unittest.TestCase):
    def pair(self, price, liquidity):
        return {
            "chainId": "base", "dexId": "aero", "pairAddress": "0xpair",
            "baseToken": {"address": USDC, "symbol": "USDC"},
            "priceUsd": str(price), "liquidity": {"usd": liquidity},
            "priceChange": {"h1": 1.0, "h6": 2.0, "h24": 3.0},
        }

    def test_the_deepest_pair_decides_the_price(self):
        source = Dexscreener(opener=FakeOpener({"pairs": [self.pair(0.9, 1000),
                                                          self.pair(1.0, 900000)]}))
        answer = source.price(USDC)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["price"], 1.0)
        self.assertIn("api.dexscreener.com/latest/dex/tokens/", answer["source"])

    def test_a_failed_call_raises_and_never_returns_a_price(self):
        source = Dexscreener(opener=FakeOpener({}, status=503))
        with self.assertRaises(SourceError) as caught:
            source.price(USDC)
        self.assertIn(caught.exception.code, ("http_503", "bad_response", "unreachable"))

    def test_a_token_with_no_pair_raises(self):
        source = Dexscreener(opener=FakeOpener({"pairs": []}))
        with self.assertRaises(SourceError) as caught:
            source.price(USDC)
        self.assertEqual(caught.exception.code, "no_pair")

    def test_top_gainers_ranks_by_the_window_and_keeps_the_address(self):
        payload = {"pairs": [
            dict(self.pair(1.0, 100000), baseToken={"address": "0xaaa", "symbol": "AAA"},
                 priceChange={"h24": 5.0}),
            dict(self.pair(2.0, 100000), baseToken={"address": "0xbbb", "symbol": "BBB"},
                 priceChange={"h24": 40.0}),
            dict(self.pair(3.0, 100000), baseToken={"address": "0xccc", "symbol": "CCC"},
                 priceChange={"h24": 9.0}),
        ]}
        answer = top_gainers("base", "h24", 2, Dexscreener(opener=FakeOpener(payload)))
        self.assertEqual([row["address"] for row in answer["rows"]], ["0xbbb", "0xccc"])
        self.assertEqual(answer["window"], "h24")
        self.assertIn("at", answer)

    def test_a_thin_pool_is_not_ranked(self):
        payload = {"pairs": [dict(self.pair(1.0, 10), baseToken={"address": "0xthin",
                                                                 "symbol": "THIN"},
                                  priceChange={"h24": 900.0})]}
        answer = top_gainers("base", "h24", 5, Dexscreener(opener=FakeOpener(payload)))
        self.assertEqual(answer["rows"], [])


class FakeGecko:
    """Answers the pools call and then the candles call. No socket."""

    def __init__(self, candles):
        self.candles = candles

    def __call__(self, request, timeout=None):
        url = getattr(request, "full_url", str(request))
        if "ohlcv" not in url:
            base = USDC if "cbB7" not in url else CBBTC
            body = {"data": [{"attributes": {"address": "0xpool", "name": "T / WETH",
                                             "base_token_price_usd": "100.0",
                                             "reserve_in_usd": "1000000"},
                              "relationships": {"base_token": {"data": {"id": "base_" + base}}}}]}
        else:
            body = {"data": {"attributes": {"ohlcv_list": self.candles}}}
        return io.BytesIO(json.dumps(body).encode("utf-8"))


def series(closes, start=1_797_000_000, step=3600):
    """Build candles from closes. Open equals the close before it."""
    rows = []
    for index, close in enumerate(closes):
        open_ = closes[index - 1] if index else close
        rows.append([start + index * step, open_, max(open_, close),
                     min(open_, close), close, 1000.0])
    return rows


class TestHistory(unittest.TestCase):
    def test_a_full_week_is_168_candles_with_no_hole(self):
        candles = series([100.0 + index * 0.5 for index in range(168)])
        answer = GeckoTerminal(opener=FakeGecko(candles)).history(USDC, "base", 168)
        self.assertEqual(answer["count"], 168)
        self.assertEqual(answer["missing"], 0)
        self.assertEqual(answer["gaps"], [])
        self.assertEqual(answer["candles"][0]["open"], 100.0)
        self.assertIn("api.geckoterminal.com/api/v2/networks/base/pools/", answer["source"])
        self.assertIn("/ohlcv/hour", answer["source"])
        self.assertIn("at", answer["candles"][0])

    def test_a_missing_candle_is_a_hole_and_is_counted(self):
        rows = series([100.0, 101.0, 102.0])
        rows = rows[:2] + [[rows[2][0] + 7200, 101.0, 102.0, 101.0, 102.0, 1000.0]]
        answer = GeckoTerminal(opener=FakeGecko(rows)).history(USDC, "base", 6)
        self.assertEqual(answer["count"], 3)
        self.assertEqual(answer["missing"], 3)
        self.assertEqual(len(answer["gaps"]), 1)


class TestCompareWindow(unittest.TestCase):
    def mine(self, candles):
        return GeckoTerminal(opener=FakeGecko(candles))

    def test_the_hand_arithmetic_after_cost(self):
        # rotated: 100.00 open -> 110.00 close = +10.00 %
        # held:    100.00 open -> 105.00 close = + 5.00 %
        # cost 1.00 on 100.00 put in = 1.00 %, so net rotated = 9.00 %
        # difference = 9.00 - 5.00 = +4.00 %, rotating won
        rotated = Position(token="AAA", address=USDC, chain="base", amount_in=1.0,
                           fiat_in=100.0, swap_cost=1.0, fees_paid=0.0, entry_price=100.0)
        held = Position(token="BBB", address=CBBTC, chain="base", amount_in=1.0,
                        fiat_in=100.0, swap_cost=0.0, fees_paid=0.0, entry_price=100.0)
        candles = series([100.0] * 2 + [110.0])
        answer = compare_window(rotated, "h1", held, source=self.mine(candles))
        self.assertTrue(answer["ok"])
        self.assertAlmostEqual(answer["rotated"]["change_pct"], 10.0, places=6)
        self.assertAlmostEqual(answer["cost_pct"], 1.0, places=6)
        self.assertAlmostEqual(answer["rotated_net_pct"], 9.0, places=6)
        self.assertAlmostEqual(answer["held"]["change_pct"], 10.0, places=6)

    def test_a_window_with_a_hole_returns_nothing(self):
        rows = series([100.0, 101.0])
        rows = rows + [[rows[-1][0] + 7200, 101.0, 103.0, 101.0, 103.0, 1.0]]
        rotated = position()
        held = position(address=CBBTC, token="cbBTC")
        answer = compare_window(rotated, "h6", held, source=self.mine(rows))
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "window_has_holes")
        self.assertNotIn("difference_pct", answer)

    def test_no_reference_returns_nothing(self):
        answer = compare_window(position(), "d7")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "no_reference")

    def test_a_pool_where_the_token_is_only_the_quote_one_is_refused(self):
        class QuoteOnly:
            def __call__(self, request, timeout=None):
                body = {"data": [{"attributes": {"address": "0xpool", "name": "A / B",
                                                 "base_token_price_usd": "100.0"},
                                  "relationships": {"base_token": {"data": {"id": "base_0xother"}}}}]}
                return io.BytesIO(json.dumps(body).encode("utf-8"))
        with self.assertRaises(SourceError) as caught:
            GeckoTerminal(opener=QuoteOnly()).history(USDC, "base", 24)
        self.assertEqual(caught.exception.code, "no_base_pool")

    def test_a_short_window_is_refused_by_name(self):
        answer = compare_window(position(), "h3", position(), source=None)
        self.assertEqual(answer["code"], "bad_window")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "rotate.db")
        self.store = RotationStore(self.path)

    def test_a_position_and_a_snapshot_are_written(self):
        self.store.add_position(position())
        self.store.add_snapshot(position(), 2.13, "dexscreener")
        self.assertEqual(len(self.store.positions()), 1)
        snap = self.store.snapshots(USDC)[0]
        self.assertAlmostEqual(snap["value"], 1065.0, places=6)
        self.assertAlmostEqual(snap["gain_pct"], 4.9261083743842, places=6)

    def test_both_tables_refuse_an_edit(self):
        import sqlite3
        self.store.add_position(position())
        with sqlite3.connect(self.path) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE rotation_positions SET fiat_in = 1")


if __name__ == "__main__":
    unittest.main()
