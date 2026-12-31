# PURPOSE: Test file that checks test hunt for honeycomb.
"""Tests for CELL BASE-HUNT.

The hunter proposes. These tests prove that it refuses by rule, that it
cannot estimate a number without real depth, and that it holds no signing
or sending call.

No socket. The price source and the history source are fakes that return
what the real hosts return.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import tempfile
import unittest

from honeycomb.cell_log import CellLog, SqliteBackend
from honeycomb.council import Council, MemoryStore
from honeycomb.hunt import CELL, Hunter, ScreenRefused, trade_hash
from honeycomb.rotate import Position

USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
CBBTC = "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf"

CELLS = ("CELL VP", "CELL MAINT", "CELL SUPABASE", "CELL COMPLIANCE", "CELL GATEWAY")


class FakePrices:
    def __init__(self, rows):
        self.rows = rows

    def gainers(self, chain, window="h24", limit=10, query="", min_liquidity=0.0):
        return {"ok": True, "chain": chain, "window": window, "at": "2026-12-12T10:00:00Z",
                "source": "https://api.dexscreener.com/latest/dex/search?q=USDC%20base",
                "rows": self.rows[:limit]}


def row(address=USDC, pair="0xpool", token="USDC", price=1.0, liquidity=2_000_000.0,
        volume=5_000_000.0, change=4.0):
    return {"address": address, "symbol": token, "chain": "base", "price_usd": price,
            "change_pct": change, "liquidity_usd": liquidity, "pair": pair,
            "volume_usd": volume}


class FakeHistory:
    """Answers pools and history. Each address gets its own answer."""

    def __init__(self, pools=None, series=None):
        self.pools_by_address = pools or {}
        self.series_by_address = series or {}

    def pools(self, address, chain="base"):
        answer = self.pools_by_address.get(address)
        if answer is None:
            answer = [{"address": "0xpool", "name": "T / WETH", "price_usd": 1.0,
                       "reserve_usd": 2_000_000.0, "base_address": address}]
        return answer

    def history(self, address, chain="base", hours=24):
        answer = self.series_by_address.get(address)
        if answer is None:
            answer = {"count": int(hours), "asked": int(hours), "missing": 0, "gaps": []}
        return answer


def hunter(prices_rows=None, pools=None, series=None):
    # a real file, because ":memory:" is one database per connection
    path = os.path.join(tempfile.mkdtemp(), "hunt-log.db")
    return Hunter(prices=FakePrices(prices_rows or [row()]),
                  history_source=FakeHistory(pools, series),
                  log=CellLog(CELL, backend=SqliteBackend(path)))


class TestCandidates(unittest.TestCase):
    def test_a_thin_pool_is_refused_by_name(self):
        h = hunter([row(pair="0xdeep", token="THIN")],
                   pools={USDC: [{"address": "0xdeep", "name": "THIN / WETH",
                                  "price_usd": 1.0, "reserve_usd": 10_000.0,
                                  "base_address": USDC}]})
        answer = h.candidates("base", "h24", 5, min_liquidity=100_000.0,
                              min_volume=1_000.0, hours=6)
        self.assertEqual(answer["accepted"], [])
        self.assertEqual(answer["refused"][0]["rule"], "thin_liquidity")
        self.assertEqual(answer["counts"]["thin_liquidity"], 1)

    def test_a_wrong_base_token_is_refused(self):
        h = hunter([row(pair="0xdeep", token="OTHER")],
                   pools={USDC: [{"address": "0xdeep", "name": "OTHER / WETH",
                                  "price_usd": 1.0, "reserve_usd": 2_000_000.0,
                                  "base_address": CBBTC}]})
        answer = h.candidates("base", "h24", 5, min_liquidity=1.0, min_volume=1.0, hours=6)
        self.assertEqual(answer["refused"][0]["rule"], "wrong_base_token")

    def test_a_pool_that_is_not_the_deepest_is_refused(self):
        h = hunter([row(pair="0xshallow", token="SHAL")],
                   pools={USDC: [{"address": "0xdeep", "name": "SHAL / WETH",
                                  "price_usd": 1.0, "reserve_usd": 9_000_000.0,
                                  "base_address": USDC}]})
        answer = h.candidates("base", "h24", 5, min_liquidity=1.0, min_volume=1.0, hours=6)
        self.assertEqual(answer["refused"][0]["rule"], "not_deepest_pool")
        self.assertIn("0xshallow", answer["refused"][0]["detail"])

    def test_a_window_with_holes_is_refused(self):
        h = hunter([row(pair="0xdeep", token="HOLE")],
                   pools={USDC: [{"address": "0xdeep", "name": "HOLE / WETH",
                                  "price_usd": 1.0, "reserve_usd": 2_000_000.0,
                                  "base_address": USDC}]},
                   series={USDC: {"count": 4, "asked": 24, "missing": 20,
                                  "gaps": ["a to b: 3 hours"]}})
        answer = h.candidates("base", "h24", 5, min_liquidity=1.0, min_volume=1.0, hours=24)
        self.assertEqual(answer["refused"][0]["rule"], "window_has_holes")
        self.assertIn("20 of 24", answer["refused"][0]["detail"])

    def test_a_thin_volume_is_refused(self):
        h = hunter([row(pair="0xdeep", token="QUIET", volume=1_000.0)],
                   pools={USDC: [{"address": "0xdeep", "name": "QUIET / WETH",
                                  "price_usd": 1.0, "reserve_usd": 2_000_000.0,
                                  "base_address": USDC}]})
        answer = h.candidates("base", "h24", 5, min_liquidity=1.0,
                              min_volume=250_000.0, hours=6)
        self.assertEqual(answer["refused"][0]["rule"], "thin_volume")

    def test_a_candidate_that_passes_every_rule_is_accepted(self):
        h = hunter([row(pair="0xdeep", token="GOOD")],
                   pools={USDC: [{"address": "0xdeep", "name": "GOOD / WETH",
                                  "price_usd": 1.0, "reserve_usd": 2_000_000.0,
                                  "base_address": USDC}]})
        answer = h.candidates("base", "h24", 5, min_liquidity=1.0, min_volume=1.0, hours=6)
        self.assertEqual(len(answer["accepted"]), 1)
        self.assertEqual(answer["accepted"][0]["token"], "GOOD")
        self.assertEqual(answer["accepted"][0]["candles"], 6)

    def test_every_refusal_is_a_log_row_with_its_rule(self):
        h = hunter([row(pair="0xdeep", token="THIN")],
                   pools={USDC: [{"address": "0xdeep", "name": "THIN / WETH",
                                  "price_usd": 1.0, "reserve_usd": 5.0,
                                  "base_address": USDC}]})
        h.candidates("base", "h24", 5, min_liquidity=100_000.0, min_volume=1.0, hours=6)
        rows = h.log.backend.recent(limit=10, failing_only=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rule_id"], "thin_liquidity")
        self.assertEqual(rows[0]["source_cell"], CELL)


class TestScreen(unittest.TestCase):
    def candidate(self, liquidity=1_000_000.0, price=2.0, candles=24):
        return {"token": "TKN", "address": USDC, "chain": "base", "pool": "0xpool",
                "price": price, "liquidity_usd": liquidity, "volume_usd": 9e6,
                "change_pct": 5.0, "candles": candles, "hours": 24}

    def test_the_hand_arithmetic(self):
        # amount 1000.00, depth 1,000,000.00
        # slippage = 1000 / 1,001,000 * 100 = 0.0999000999 %
        # slippage in dollars = 0.999000999
        # fee 30 bps = 3.00 ; gas 0.50 -> cost 4.499000999
        # cost percent = 0.4499000999 %
        # cost percent  = 0.4499000999 %
        # break even price = 2.00 / (1 - 0.004499000999) = 2.0090386669...
        answer = hunter().screen(self.candidate(), Position(token="USD", address=USDC,
                                                           chain="base", amount_in=1.0,
                                                           fiat_in=1000.0, swap_cost=0.0),
                                 amount_usd=1000.0, fee_bps=30.0, gas_usd=0.50)
        self.assertAlmostEqual(answer["slippage_pct"], 0.0999000999, places=6)
        self.assertAlmostEqual(answer["fee_usd"], 3.0, places=6)
        self.assertAlmostEqual(answer["total_cost_usd"], 4.499000999, places=5)
        self.assertAlmostEqual(answer["break_even_price"], 2.0090386669, places=6)
        self.assertEqual(answer["series_candles"], 24)

    def test_slippage_cannot_be_estimated_without_depth(self):
        with self.assertRaises(ScreenRefused) as caught:
            hunter().screen(self.candidate(liquidity=0.0),
                            Position(token="USD", address=USDC, chain="base", amount_in=1.0,
                                     fiat_in=1000.0, swap_cost=0.0),
                            amount_usd=1000.0, fee_bps=30.0, gas_usd=0.5)
        self.assertEqual(caught.exception.code, "cannot_estimate_slippage")

    def test_a_missing_fee_is_named_not_defaulted(self):
        with self.assertRaises(ScreenRefused) as caught:
            hunter().screen(self.candidate(),
                            Position(token="USD", address=USDC, chain="base", amount_in=1.0,
                                     fiat_in=1000.0, swap_cost=0.0),
                            amount_usd=1000.0, gas_usd=0.5)
        self.assertEqual(caught.exception.code, "unknown_fee")


class TestPropose(unittest.TestCase):
    def setUp(self):
        self.h = hunter()
        self.council = Council(store=MemoryStore(), cells=CELLS)
        self.candidate = {"token": "TKN", "address": CBBTC, "chain": "base", "pool": "0xpool",
                          "price": 2.0, "liquidity_usd": 1_000_000.0, "candles": 24, "hours": 24}
        self.position = Position(token="USD", address=USDC, chain="base", amount_in=1.0,
                                 fiat_in=1000.0, swap_cost=1.0)

    def test_the_proposal_it_opens_is_a_trade_and_stays_open(self):
        answer = self.h.propose(self.candidate, self.position, "gainers screen",
                                council=self.council, amount_usd=1000.0,
                                route="USDC>cbBTC")
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["proposal"]["kind"], "trade")
        self.assertEqual(answer["proposal"]["state"], "open")
        self.assertEqual(answer["proposal"]["requested_by"], "CELL BASE-EXEC")
        self.assertEqual(answer["proposal"]["change_hash"], answer["trade_hash"])
        self.assertEqual(len(answer["trade_hash"]), 64)

    def test_the_target_hash_changes_when_the_amount_changes(self):
        one = trade_hash("base", CBBTC, 1000.0, "USDC>cbBTC", 2.0)
        two = trade_hash("base", CBBTC, 1001.0, "USDC>cbBTC", 2.0)
        self.assertNotEqual(one, two)

    def test_the_hunter_cannot_open_a_trade_itself(self):
        answer = self.h.propose(self.candidate, self.position, "self", council=self.council,
                                amount_usd=1000.0, route="A>B", opened_by=CELL)
        self.assertFalse(answer["ok"], "the hunter opened a trade in its own name")
        self.assertEqual(answer["code"], "requester_not_executor")


class TestNoKey(unittest.TestCase):
    def test_the_module_has_no_signing_or_sending_call(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "honeycomb", "hunt.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        for word in ("eth_sign", "sendRawTransaction", "signTransaction", "privateKey"):
            self.assertNotIn(word, source, "hunt.py must not hold " + word)

    def test_the_hunter_holds_no_key(self):
        self.assertFalse(hasattr(hunter(), "sign"))
        self.assertFalse(hasattr(hunter(), "send"))


if __name__ == "__main__":
    unittest.main()
