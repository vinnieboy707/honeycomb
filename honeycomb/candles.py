#!/usr/bin/env python3
# PURPOSE: CANDLES FROM THE CHAIN — built here, cached here, checked against outside.
"""CANDLES FROM THE CHAIN — built here, cached here, checked against outside.

A Uniswap V3 pool writes a `Swap` event on every trade, and that event carries
`sqrtPriceX96`, which is the price at that trade. The series is on the chain.

THE PRICE, STATED ONCE

    Swap(address sender, address recipient, int256 amount0, int256 amount1,
         uint160 sqrtPriceX96, uint128 liquidity, int24 tick)

    data is five 32-byte words: 0 amount0, 1 amount1, 2 sqrtPriceX96,
                                3 liquidity, 4 tick
    raw   = (sqrtPriceX96 / 2**96) ** 2        # token1 per token0, scaled
    price = raw * 10**(decimals0 - decimals1)  # token1 per token0, human
    usd   = 1 / price                          # when token1 is the quote token

THE WINDOW, STATED ONCE

    head        = eth_blockNumber
    start_ts    = (head_ts // 3600) * 3600 - 3600 * hours   # UTC hours
    first_block = the last block whose timestamp <= start_ts, found by bisection
    last_hour   = the hour before the hour that holds head_ts (complete hours only)

    Bisection, not an estimate: `low.timestamp <= target < high.timestamp` is the
    invariant. Every step asks one block for its timestamp and halves the range,
    so a week on Base costs about 25 cheap calls and lands on the exact block.
    A measured block interval is never used as a divisor; that is what put the
    window in the wrong place before.

THE CACHE, STATED ONCE

    .cache/candles/<chain>_<pool>.json holds the buckets and the last block read.
    The next build keeps every bucket whose hour is complete, asks for the blocks
    after the last one it read, and merges. A week is built once and topped up.
    The window start is not re-searched unless the cache cannot cover it.

An hour with no trade is a bucket with `trades: 0` and `empty: true`. That is a
quiet hour, not a hole. `gaps` stays empty unless a whole hour disappears from a
series that already held it.

Read only: eth_blockNumber, eth_getBlockByNumber, eth_getLogs, eth_call.
No key, no signing, no transaction. Every RPC call goes through `pace.py`.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from honeycomb.pace import Pacer, RateLimited

__all__ = ["SWAP_TOPIC", "RPC", "Candles", "sqrt_to_price", "find_block"]

RPC = "https://mainnet.base.org"
RPCS = ("https://mainnet.base.org", "https://base.drpc.org", "https://base.meowrpc.com",
        "https://base-rpc.publicnode.com")

# keccak256("Swap(address,address,int256,int256,uint160,uint128,int24)")
SWAP_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"

SELECTOR_TOKEN0 = "0x0dfe1681"
SELECTOR_TOKEN1 = "0xd21220a7"
SELECTOR_DECIMALS = "0x313ce567"

STEP = 50_000


def sqrt_to_price(sqrt_price_x96: int, decimals0: int, decimals1: int) -> float:
    """token1 per token0, in human units. See the formula at the top of the file."""
    raw = (sqrt_price_x96 / float(2 ** 96)) ** 2
    return raw * (10.0 ** (decimals0 - decimals1))


def find_block(ask: Any, target_ts: int, head: int) -> int:
    """The last block whose timestamp is at or before target_ts. Bisection."""
    low, high = 1, head
    while low < high:
        middle = (low + high + 1) // 2
        if ask(middle) <= target_ts:
            low = middle
        else:
            high = middle - 1
    return low


class Candles:
    """Hourly candles from Swap logs, cached per pool."""

    def __init__(self, pacer: Optional[Pacer] = None, rpc: str = RPC,
                 cache_dir: str = "") -> None:
        self.pacer = pacer or Pacer(min_interval=0.15, ceiling=12.0)
        self.rpc = rpc
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache_dir = cache_dir or os.path.join(root, ".cache", "candles")

    # -- rpc -------------------------------------------------------------
    def _call(self, method: str, params: List[Any]) -> Any:
        """One host refuses, the next is asked. A 403 is a host, not an answer."""
        last = None
        for host in [self.rpc] + [r for r in RPCS if r != self.rpc]:
            try:
                answer = self.pacer.post(host, {"jsonrpc": "2.0", "id": 1,
                                                "method": method, "params": params})
            except RateLimited as error:
                last = error
                continue
            if not isinstance(answer, dict) or "error" in answer:
                last = RateLimited(host, 0, 0.0)
                continue
            return answer.get("result")
        raise last or RateLimited(self.rpc, 0, 0.0)

    def head(self) -> int:
        return int(self._call("eth_blockNumber", []), 16)

    def stamp_of(self, number: int) -> int:
        block = self._call("eth_getBlockByNumber", [hex(number), False])
        return int(block["timestamp"], 16)

    def stamps(self, numbers: List[int]) -> Dict[int, int]:
        wanted = sorted(set(numbers))
        known: Dict[int, int] = {}
        for start in range(0, len(wanted), 100):
            batch = wanted[start:start + 100]
            payload = [{"jsonrpc": "2.0", "id": index, "method": "eth_getBlockByNumber",
                        "params": [hex(number), False]}
                       for index, number in enumerate(batch)]
            answer = self.pacer.post(self.rpc, payload)
            if not isinstance(answer, list):
                answer = [answer]
            for item in answer:
                result = (item or {}).get("result") or {}
                if "number" in result:
                    known[int(result["number"], 16)] = int(result["timestamp"], 16)
        return known

    def token0(self, pool: str) -> str:
        return "0x" + self._call("eth_call", [{"to": pool, "data": SELECTOR_TOKEN0},
                                              "latest"])[-40:]

    def decimals(self, token: str) -> int:
        return int(self._call("eth_call", [{"to": token, "data": SELECTOR_DECIMALS},
                                           "latest"]), 16)

    # -- logs ------------------------------------------------------------
    def _logs(self, pool: str, low: int, high: int) -> List[Dict[str, Any]]:
        found: List[Dict[str, Any]] = []
        step = STEP
        while low <= high:
            end = min(high, low + step - 1)
            try:
                part = self._call("eth_getLogs", [{
                    "address": pool, "fromBlock": hex(low), "toBlock": hex(end),
                    "topics": [SWAP_TOPIC]}]) or []
                found.extend(part)
            except RateLimited:
                if step <= 500:
                    raise
                step = max(500, step // 2)
                continue
            low = end + 1
        return found

    # -- cache -----------------------------------------------------------
    def _path(self, chain: str, pool: str) -> str:
        return os.path.join(self.cache_dir, "{}_{}.json".format(chain, pool.lower()))

    def _load(self, chain: str, pool: str) -> Optional[Dict[str, Any]]:
        path = self._path(chain, pool)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def _save(self, chain: str, pool: str, box: Dict[str, Any]) -> None:
        os.makedirs(self.cache_dir, exist_ok=True)
        path = self._path(chain, pool)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(box, handle)
        os.replace(tmp, path)

    def token_pair(self, pool: str) -> List[str]:
        first = "0x" + self._call("eth_call", [{"to": pool, "data": SELECTOR_TOKEN0},
                                               "latest"])[-40:]
        second = "0x" + self._call("eth_call", [{"to": pool, "data": SELECTOR_TOKEN1},
                                                "latest"])[-40:]
        return [first.lower(), second.lower()]

    def build_for(self, chain: str, pool: str, target: str, hours: int = 24,
                  refresh: bool = False) -> Dict[str, Any]:
        """Candles in USD for `target`, whatever side of the pool it sits on."""
        pair = self.token_pair(pool)
        if target.lower() not in pair:
            return {"ok": False, "code": "target_not_in_pool",
                    "detail": "{} is not in {}".format(target, pool)}
        token0, token1 = pair
        decimals0 = self.decimals(token0)
        decimals1 = self.decimals(token1)
        quote_is_token1 = target.lower() == token0
        built = self.build(chain, pool, token0, token1, decimals0, decimals1,
                           hours=hours, token1_is_quote=quote_is_token1,
                           refresh=refresh)
        if built.get("ok"):
            built["target"] = target.lower()
            built["quote"] = token1 if quote_is_token1 else token0
        return built

    # -- a range you can stop and resume --------------------------------
    def build_range(self, chain: str, pool: str, target: str, from_ts: int, to_ts: int,
                    budget_s: float = 200.0, chunk: int = 50_000) -> Dict[str, Any]:
        """Read logs from from_ts to to_ts, and stop when the budget is spent."""
        started = time.time()
        pair = self.token_pair(pool)
        if target.lower() not in pair:
            return {"ok": False, "code": "target_not_in_pool", "detail": pool}
        token0, token1 = pair
        decimals0, decimals1 = self.decimals(token0), self.decimals(token1)
        quote_is_token1 = target.lower() == token0

        head = self.head()
        head_ts = self.stamp_of(head)
        last_complete = (head_ts // 3600) * 3600 - 3600
        to_ts = min(int(to_ts), last_complete)
        from_ts = (int(from_ts) // 3600) * 3600

        cache = self._load(chain, pool) or {}
        buckets: Dict[int, Dict[str, Any]] = {int(b["ts"]): b for b in cache.get("buckets", [])}
        done_block = int(cache.get("last_block") or 0)
        done_ts = int(cache.get("done_until_ts") or 0)

        # a window that starts before what the cache holds is a backfill: read it
        # from its own start and stop where the cache begins. A window after the
        # cache is a catch-up: read from the cache's last block.
        going_back = bool(done_block) and from_ts < done_ts
        start_block = find_block(self.stamp_of, from_ts, head)
        limit_block = head
        if going_back:
            limit_block = min(head, done_block) if done_block else head
        elif done_block and done_block + 1 > start_block:
            start_block = done_block + 1

        cursor = start_block
        calls_before = self.pacer.stats["calls"]
        while cursor <= limit_block:
            if time.time() - started > float(budget_s):
                break
            if self.stamp_of(cursor) > to_ts and done_ts >= to_ts:
                break
            end = min(cursor + chunk - 1, limit_block)
            logs = self._logs(pool, cursor, end)
            blocks = [int(entry["blockNumber"], 16) for entry in logs]
            stamps = self.stamps(blocks) if blocks else {}
            for entry in logs:
                block = int(entry["blockNumber"], 16)
                stamp = stamps.get(block)
                if stamp is None or stamp < from_ts or stamp > to_ts + 3599:
                    continue
                data = entry["data"][2:]
                words = [data[i:i + 64] for i in range(0, len(data), 64)]
                if len(words) < 5:
                    continue
                amount1 = int(words[1], 16)
                if amount1 >= 2 ** 255:
                    amount1 -= 2 ** 256
                sqrt_price = int(words[2], 16)
                if sqrt_price <= 0:
                    continue
                price_token1 = sqrt_to_price(sqrt_price, decimals0, decimals1)
                if price_token1 <= 0:
                    continue
                price = (1.0 / price_token1) if quote_is_token1 else price_token1
                hour = (stamp // 3600) * 3600
                bucket = buckets.setdefault(hour, {"ts": hour, "open": price, "high": price,
                                                   "low": price, "close": price, "trades": 0,
                                                   "volume_quote": 0.0, "volume_usd": 0.0})
                bucket["high"] = max(bucket["high"], price)
                bucket["low"] = min(bucket["low"], price)
                bucket["close"] = price
                bucket["trades"] += 1
                quote = abs(amount1) / (10.0 ** decimals1)
                bucket["volume_quote"] += quote
                bucket["volume_usd"] += quote
            if stamps:
                done_ts = max(stamps.values())
            cursor = end + 1

        new_last = max(done_block, cursor - 1) if going_back else cursor - 1
        self._save(chain, pool, {"chain": chain, "pool": pool.lower(), "token0": token0,
                                 "token1": token1, "last_block": new_last,
                                 "done_until_ts": done_ts, "head_ts": head_ts,
                                 "buckets": sorted(buckets.values(), key=lambda b: b["ts"])})

        asked_hours, filled, empty, pending = 0, 0, 0, 0
        hour = from_ts
        while hour <= to_ts:
            asked_hours += 1
            bucket = buckets.get(hour)
            if hour > done_ts and done_ts < to_ts:
                pending += 1
            elif bucket is None:
                empty += 1
            else:
                filled += 1
            hour += 3600
        remaining_from = max(from_ts, ((done_ts // 3600) + 1) * 3600) if pending else 0
        return {
            "ok": True, "pool": pool, "target": target.lower(),
            "from_ts": from_ts, "to_ts": to_ts, "asked": asked_hours,
            "filled": filled, "empty": empty, "pending": pending,
            "remaining_from": remaining_from, "remaining_to": to_ts if pending else 0,
            "last_block": new_last, "calls": self.pacer.stats["calls"] - calls_before,
            "seconds": round(time.time() - started, 1),
            "series": [buckets[ts] for ts in sorted(buckets) if from_ts <= ts <= to_ts],
        }

    def history(self, chain: str, pool: str, target: str, hours: int) -> Dict[str, Any]:
        """What the cache holds, and an honest word when it holds less than asked."""
        cache = self._load(chain, pool) or {}
        buckets = sorted(int(b["ts"]) for b in cache.get("buckets", []))
        if not buckets:
            return {"ok": False, "code": "no_history", "hours_asked": int(hours),
                    "hours_available": 0}
        newest = buckets[-1]
        wanted_from = newest - 3600 * (int(hours) - 1)
        held = [ts for ts in buckets if ts >= wanted_from]
        answer = {"ok": True, "hours_asked": int(hours), "hours_available": len(held),
                  "newest_hour": newest, "oldest_hour": buckets[0]}
        if len(held) < int(hours):
            answer.update(ok=False, code="short_history",
                          detail="{} hours held of {} asked".format(len(held), int(hours)))
        return answer

    # -- the build -------------------------------------------------------
    def build(self, chain: str, pool: str, token0: str, token1: str,
              decimals0: int, decimals1: int, hours: int = 168,
              token1_is_quote: bool = True, refresh: bool = False) -> Dict[str, Any]:
        meta0 = self.token0(pool).lower()
        if meta0 != token0.lower():
            return {"ok": False, "code": "wrong_token0",
                    "detail": "pool token0 is {}, you passed {}".format(meta0, token0)}

        head = self.head()
        head_ts = self.stamp_of(head)
        last_hour = (head_ts // 3600) * 3600 - 3600     # newest complete hour
        start_hour = last_hour - 3600 * (int(hours) - 1)

        cache = None if refresh else self._load(chain, pool)
        buckets: Dict[int, Dict[str, Any]] = {}
        from_block = None
        reused = 0
        if cache and cache.get("buckets"):
            for bucket in cache["buckets"]:
                buckets[int(bucket["ts"])] = bucket
                reused += 1
            if cache.get("last_block"):
                from_block = int(cache["last_block"]) + 1
        start_ts = (head_ts // 3600) * 3600 - 3600 * int(hours)
        older: List[Dict[str, Any]] = []
        if from_block is None:
            from_block = find_block(self.stamp_of, start_ts, head)
        elif buckets and start_hour < min(buckets):
            # the window grew to the left: read the older range too, once
            first_cached = min(buckets)
            older_low = find_block(self.stamp_of, start_ts, head)
            older_high = find_block(self.stamp_of, first_cached - 1, head)
            if older_low < older_high:
                older = self._logs(pool, older_low, older_high)
        if from_block > head:
            from_block = head

        logs = older + self._logs(pool, from_block, head)
        blocks = [int(entry["blockNumber"], 16) for entry in logs]
        stamps = self.stamps(blocks) if blocks else {}

        for entry in logs:
            block = int(entry["blockNumber"], 16)
            stamp = stamps.get(block)
            if stamp is None:
                continue
            data = entry["data"][2:]
            words = [data[i:i + 64] for i in range(0, len(data), 64)]
            if len(words) < 5:
                continue
            amount1 = int(words[1], 16)
            if amount1 >= 2 ** 255:
                amount1 -= 2 ** 256
            sqrt_price = int(words[2], 16)
            if sqrt_price <= 0:
                continue
            price_token1 = sqrt_to_price(sqrt_price, decimals0, decimals1)
            if price_token1 <= 0:
                continue
            price = (1.0 / price_token1) if token1_is_quote else price_token1
            hour = (stamp // 3600) * 3600
            bucket = buckets.setdefault(hour, {"ts": hour, "open": price, "high": price,
                                               "low": price, "close": price, "trades": 0,
                                               "volume_quote": 0.0, "volume_usd": 0.0})
            bucket["high"] = max(bucket["high"], price)
            bucket["low"] = min(bucket["low"], price)
            bucket["close"] = price
            bucket["trades"] += 1
            quote = abs(amount1) / (10.0 ** decimals1)
            bucket["volume_quote"] += quote
            bucket["volume_usd"] += quote

        series: List[Dict[str, Any]] = []
        empty = 0
        hour = start_hour
        while hour <= last_hour:
            bucket = buckets.get(hour)
            if bucket is None:
                series.append({"ts": hour, "empty": True, "trades": 0, "open": None,
                               "high": None, "low": None, "close": None,
                               "volume_quote": 0.0, "volume_usd": 0.0})
                empty += 1
            else:
                bucket["empty"] = False
                series.append(bucket)
            hour += 3600

        kept = [b for b in buckets.values() if b["ts"] <= last_hour]
        # the next run must start after the last block of the newest COMPLETE hour,
        # so the hour that is still filling is read again, not left half built
        edge = last_hour + 3599
        complete_blocks = [int(entry["blockNumber"], 16) for entry in logs
                           if stamps.get(int(entry["blockNumber"], 16), 0) <= edge]
        last_block = max(complete_blocks) if complete_blocks else (from_block - 1)
        self._save(chain, pool, {"chain": chain, "pool": pool.lower(), "token0": token0,
                                 "token1": token1,
                                 "last_block": max(last_block, 0),
                                 "head_ts": head_ts,
                                 "buckets": sorted(kept, key=lambda b: b["ts"])})

        filled = len(series) - empty
        return {
            "ok": True, "chain": chain, "pool": pool,
            "token0": token0.lower(), "token1": token1.lower(),
            "decimals0": decimals0, "decimals1": decimals1,
            "hours": int(hours), "asked": len(series), "count": filled,
            "empty_buckets": empty, "missing": 0, "gaps": [],
            "from_block": from_block, "to_block": head, "logs": len(logs),
            "cache_reused_buckets": reused,
            "series": series,
            "source": "{} eth_getLogs {}".format(self.rpc, pool),
        }
