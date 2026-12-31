#!/usr/bin/env python3
# PURPOSE: CELL CORE-ROTATE — does moving the money into the top gainer pay, after cost?.
"""CELL CORE-ROTATE — does moving the money into the top gainer pay, after cost?

Chenzo's words:

    i want to constantly keep my crypto in a highest gainers bracket so i need
    it tracked on how much ive gained since i consolidated into a crypto and i
    must know when ive broke even and paid for the amount it cost me to swap
    the token and when it stops profiting everything is swapped into the next
    highest gainer

So this file answers three questions and nothing else:

    break_even(position)   the price that returns every cost, and the distance
    compare(position, other)  did the rotation beat holding, after every cost
    top_gainers(chain, window, limit)  the real ranked list, by contract

Price source, and exactly what is read from it:

    token price   GET https://api.dexscreener.com/latest/dex/tokens/<address>
    ranking       GET https://api.dexscreener.com/latest/dex/search?q=<query>

    fields read: pairs[].chainId, pairs[].dexId, pairs[].pairAddress,
                 pairs[].baseToken.address, pairs[].baseToken.symbol,
                 pairs[].priceUsd, pairs[].priceNative,
                 pairs[].liquidity.usd, pairs[].priceChange.h1/.h6/.h24,
                 pairs[].pairCreatedAt

    No key. No account. Public endpoint. The address decides the token, never
    the name. When the call fails the answer is the error, never a price.

There is no historical price endpoint on that source. So `compare_window` says
exactly that and returns nothing. `compare` uses two recorded positions and
their current prices, which is real arithmetic on real numbers.

It holds no key. It sends nothing. It never signs, approves or swaps.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from honeycomb.pace import Pacer, RateLimited
from typing import Any, Dict, List, Optional

__all__ = [
    "TOKEN_URL",
    "SEARCH_URL",
    "WINDOWS",
    "Position",
    "Dexscreener",
    "RotationStore",
    "break_even",
    "compare",
    "compare_window",
    "top_gainers",
    "GeckoTerminal",
    "WINDOW_HOURS",
]

TOKEN_URL = "https://api.dexscreener.com/latest/dex/tokens/{address}"
SEARCH_URL = "https://api.dexscreener.com/latest/dex/search?q={query}"

# The second source, and the only one that has history. GeckoTerminal, no key.
#   pools   GET https://api.geckoterminal.com/api/v2/networks/<chain>/tokens/<address>/pools
#           read data[].attributes.address, .name, .base_token_price_usd
#   candles GET https://api.geckoterminal.com/api/v2/networks/<chain>/pools/<pool>/ohlcv/hour?aggregate=1&limit=<n>
#           read data.attributes.ohlcv_list rows: [ts, open, high, low, close, volume]
GECKO_ROOT = "https://api.geckoterminal.com/api/v2"
GECKO_POOLS = GECKO_ROOT + "/networks/{network}/tokens/{address}/pools"
GECKO_OHLCV = GECKO_ROOT + "/networks/{network}/pools/{pool}/ohlcv/hour?aggregate=1&limit={limit}"
WINDOWS = ("h1", "h6", "h24")
CELL = "CELL CORE-ROTATE"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class Position:
    """One consolidation: what went in, what it cost, what it is worth now."""

    token: str
    address: str
    chain: str
    amount_in: Optional[float]
    fiat_in: Optional[float]
    swap_cost: Optional[float]
    fees_paid: float = 0.0
    entry_price: Optional[float] = None
    opened_at: str = ""
    price_now: Optional[float] = None

    def key(self) -> str:
        return "{}:{}".format(self.chain.lower(), self.address.lower())


class SourceError(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__("{} {}".format(code, detail).strip())


class Dexscreener:
    """The real source. No key. One URL per question, named in the docstring."""

    def __init__(self, timeout: float = 15.0, opener: Any = None,
                 pacer: Optional[Pacer] = None) -> None:
        self.timeout = float(timeout)
        self.opener = opener
        # every live call goes through the one shared brake and cache
        self.pacer = pacer or (Pacer(timeout=self.timeout) if opener is None else None)

    def _get(self, url: str) -> Dict[str, Any]:
        if self.pacer is not None:
            try:
                return self.pacer.get(url)
            except RateLimited as error:
                raise SourceError("rate_limited", str(error))
        request = urllib.request.Request(url, headers={
            "accept": "application/json",
            # the host answers 403 to the default python-urllib agent
            "user-agent": "honeycomb-rotate/1.0 (stdlib; read only)",
        })
        try:
            with self.opener(request, timeout=self.timeout) as reply:
                return json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise SourceError("http_" + str(error.code), url)
        except urllib.error.URLError as error:
            raise SourceError("unreachable", "{} {}".format(url, error.reason))
        except (ValueError, OSError) as error:
            raise SourceError("bad_response", "{} {}".format(url, error))

    @staticmethod
    def _deepest(pairs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """The pair with the most liquidity decides the price. Not the first."""
        if not pairs:
            return None
        return max(pairs, key=lambda p: float((p.get("liquidity") or {}).get("usd") or 0))

    def price(self, address: str, chain: str = "base") -> Dict[str, Any]:
        url = TOKEN_URL.format(address=address)
        data = self._get(url)
        pairs = [p for p in (data.get("pairs") or [])
                 if str(p.get("chainId", "")).lower() == chain.lower()
                 and str((p.get("baseToken") or {}).get("address", "")).lower() == address.lower()]
        pair = self._deepest(pairs)
        if pair is None:
            raise SourceError("no_pair", "{} on {}".format(address, chain))
        price = pair.get("priceUsd")
        if price in (None, ""):
            raise SourceError("no_price", url)
        return {
            "ok": True,
            "address": address,
            "chain": chain,
            "price": float(price),
            "symbol": (pair.get("baseToken") or {}).get("symbol", ""),
            "pair": pair.get("pairAddress", ""),
            "dex": pair.get("dexId", ""),
            "liquidity_usd": float((pair.get("liquidity") or {}).get("usd") or 0),
            "source": url,
            "at": _now(),
        }

    def gainers(self, chain: str, window: str = "h24", limit: int = 10,
                query: str = "base", min_liquidity: float = 50_000.0) -> Dict[str, Any]:
        if window not in WINDOWS:
            raise ValueError("window must be one of " + ", ".join(WINDOWS))
        url = SEARCH_URL.format(query=urllib.request.quote(query))
        data = self._get(url)
        best: Dict[str, Dict[str, Any]] = {}
        for pair in data.get("pairs") or []:
            if str(pair.get("chainId", "")).lower() != chain.lower():
                continue
            address = (pair.get("baseToken") or {}).get("address")
            if not address:
                continue
            liquidity = float((pair.get("liquidity") or {}).get("usd") or 0)
            if liquidity < min_liquidity:
                continue
            change = (pair.get("priceChange") or {}).get(window)
            if change is None:
                continue
            row = {
                "address": address,
                "symbol": (pair.get("baseToken") or {}).get("symbol", ""),
                "chain": chain,
                "price_usd": float(pair.get("priceUsd") or 0),
                "volume_usd": float((pair.get("volume") or {}).get("h24") or 0),
                "change_pct": float(change),
                "liquidity_usd": liquidity,
                "pair": pair.get("pairAddress", ""),
                "dex": pair.get("dexId", ""),
            }
            if address.lower() not in best or liquidity > best[address.lower()]["liquidity_usd"]:
                best[address.lower()] = row
        ranked = sorted(best.values(), key=lambda row: row["change_pct"], reverse=True)[: int(limit)]
        return {
            "ok": True,
            "chain": chain,
            "window": window,
            "at": _now(),
            "source": url,
            "scan": "search result, not the whole market",
            "rows": ranked,
        }


USER_AGENT = "honeycomb-rotate/1.0 (stdlib; read only)"


class GeckoTerminal:
    """The source with history. A hole in the candles is reported, not filled."""

    def __init__(self, timeout: float = 20.0, opener: Any = None,
                 pacer: Optional[Pacer] = None) -> None:
        self.timeout = float(timeout)
        self.opener = opener
        self.pacer = pacer or (Pacer(timeout=self.timeout) if opener is None else None)

    def _get(self, url: str) -> Dict[str, Any]:
        if self.pacer is not None:
            try:
                return self.pacer.get(url)
            except RateLimited as error:
                raise SourceError("rate_limited", str(error))
        request = urllib.request.Request(url, headers={"accept": "application/json",
                                                       "user-agent": USER_AGENT})
        try:
            with self.opener(request, timeout=self.timeout) as reply:
                return json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise SourceError("http_" + str(error.code), url)
        except urllib.error.URLError as error:
            raise SourceError("unreachable", "{} {}".format(url, error.reason))
        except (ValueError, OSError) as error:
            raise SourceError("bad_response", "{} {}".format(url, error))

    def pools(self, address: str, chain: str = "base") -> List[Dict[str, Any]]:
        url = GECKO_POOLS.format(network=chain.lower(), address=address)
        data = self._get(url)
        rows = []
        for item in data.get("data") or []:
            attrs = item.get("attributes") or {}
            if not attrs.get("address"):
                continue
            # the candles describe the base token. A pool where this token is
            # the quote one would give another token's price, so it is skipped.
            base = (((item.get("relationships") or {}).get("base_token") or {})
                    .get("data") or {}).get("id", "")
            if base.split("_")[-1].lower() != address.lower():
                continue
            rows.append({"address": attrs["address"], "name": attrs.get("name", ""),
                         "price_usd": float(attrs.get("base_token_price_usd") or 0),
                         "reserve_usd": float(attrs.get("reserve_in_usd") or 0),
                         "base_address": base.split("_")[-1]})
        if not rows:
            raise SourceError("no_base_pool",
                              "{} is only a quote token in the pools the host lists".format(address))
        # the deepest pool decides, never the first one the host happens to list
        return sorted(rows, key=lambda row: row["reserve_usd"], reverse=True)

    def history(self, address: str, chain: str = "base", hours: int = 168) -> Dict[str, Any]:
        pool = self.pools(address, chain)[0]
        url = GECKO_OHLCV.format(network=chain.lower(), pool=pool["address"], limit=int(hours))
        data = self._get(url)
        raw = ((data.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        seen: Dict[int, Dict[str, Any]] = {}
        for row in raw:
            if not row or len(row) < 6:
                continue
            stamp = int(row[0])
            seen[stamp] = {
                "ts": stamp,
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp)),
                "open": float(row[1]), "high": float(row[2]), "low": float(row[3]),
                "close": float(row[4]), "volume": float(row[5]),
            }
        candles = [seen[key] for key in sorted(seen)]
        gaps: List[str] = []
        for before, after in zip(candles, candles[1:]):
            step = after["ts"] - before["ts"]
            if step > 3600:
                gaps.append("{} to {}: {} hours".format(before["at"], after["at"], step // 3600 - 1))
        return {
            "ok": True,
            "address": address,
            "chain": chain,
            "pool": pool["address"],
            "pool_name": pool["name"],
            "asked": int(hours),
            "count": len(candles),
            "missing": max(0, int(hours) - len(candles)),
            "gaps": gaps,
            "candles": candles,
            "source": url,
            "at": _now(),
        }


def top_gainers(chain: str, window: str = "h24", limit: int = 10,
                source: Optional[Any] = None, query: str = "USDC base",
                min_liquidity: float = 50_000.0) -> Dict[str, Any]:
    """The real ranked list from the same source, by contract address.

    The source ranks nothing on its own: the search answer is the candidate
    set, and the window's change percent orders it. `query` is written into
    the answer so the scan is visible, and the answer says plainly that this
    is a search result, not the whole market.
    """
    return (source or Dexscreener()).gainers(chain, window, limit, query, min_liquidity)


def break_even(position: Position, price_now: Optional[float] = None) -> Dict[str, Any]:
    """The price that returns what went in plus every cost. Never guesses."""
    missing = []
    if position.amount_in is None or position.amount_in <= 0:
        missing.append("amount_in")
    if position.fiat_in is None:
        missing.append("fiat_in")
    if position.swap_cost is None:
        missing.append("swap_cost")
    if position.fees_paid is None:
        missing.append("fees_paid")
    if missing:
        return {
            "ok": False,
            "code": "incomplete",
            "missing": missing,
            "token": position.token,
            "address": position.address,
        }

    required = float(position.fiat_in) + float(position.swap_cost) + float(position.fees_paid)
    per_token = required / float(position.amount_in)
    answer: Dict[str, Any] = {
        "ok": True,
        "code": "ok",
        "token": position.token,
        "address": position.address,
        "chain": position.chain,
        "fiat_in": float(position.fiat_in),
        "swap_cost": float(position.swap_cost),
        "fees_paid": float(position.fees_paid),
        "required_fiat": required,
        "break_even_price": per_token,
        "entry_price": position.entry_price,
    }
    price = price_now if price_now is not None else position.price_now
    if price is None:
        answer["code"] = "no_price"
        answer["distance_pct"] = None
        return answer
    answer["price_now"] = float(price)
    answer["value_now"] = float(price) * float(position.amount_in)
    answer["gain_fiat"] = answer["value_now"] - required
    answer["distance_pct"] = (float(price) / per_token - 1.0) * 100.0
    return answer


def compare(position: Position, other: Position,
            price_now: Optional[float] = None,
            other_price_now: Optional[float] = None,
            window: str = "entry to now") -> Dict[str, Any]:
    """Did the rotation beat holding? Real numbers, or nothing."""
    rotated_price = price_now if price_now is not None else position.price_now
    held_price = other_price_now if other_price_now is not None else other.price_now
    missing = []
    if rotated_price is None:
        missing.append("price_now:{}".format(position.address))
    if held_price is None:
        missing.append("price_now:{}".format(other.address))
    if position.amount_in is None:
        missing.append("amount_in:{}".format(position.address))
    if other.amount_in is None:
        missing.append("amount_in:{}".format(other.address))
    if other.entry_price is None:
        missing.append("entry_price:{}".format(other.address))
    if missing:
        return {"ok": False, "code": "missing", "missing": missing, "window": window}

    rotated_value = float(rotated_price) * float(position.amount_in)
    held_value = float(held_price) * float(other.amount_in)
    cost = float(position.swap_cost or 0) + float(position.fees_paid or 0)
    return {
        "ok": True,
        "code": "ok",
        "window": window,
        "rotated": {"token": position.token, "address": position.address,
                    "value": rotated_value, "price": float(rotated_price)},
        "held": {"token": other.token, "address": other.address,
                 "value": held_value, "price": float(held_price)},
        "cost_paid": cost,
        "difference": rotated_value - held_value,
        "rotated_won": rotated_value > held_value,
        "sources": {"rotated": position.chain, "held": other.chain},
    }


WINDOW_HOURS = {"h1": 1, "h6": 6, "h24": 24, "d7": 168, "7d": 168}


def compare_window(position: Position, window: str = "d7",
                   other: Optional["Position"] = None,
                   source: Optional[Any] = None) -> Dict[str, Any]:
    """Did rotating beat holding, over a real window, after every cost?

    Two tokens, two candle series, the same window. A hole in either series
    stops the answer. Nothing is filled in and nothing is averaged.
    """
    hours = WINDOW_HOURS.get(str(window), None)
    if hours is None:
        return {"ok": False, "code": "bad_window", "window": window,
                "known": sorted(WINDOW_HOURS)}
    if other is None:
        return {"ok": False, "code": "no_reference", "window": window,
                "why": "a comparison needs the token he would have held instead",
                "address": position.address}

    gecko = source or GeckoTerminal()
    try:
        mine = gecko.history(position.address, position.chain, hours)
        theirs = gecko.history(other.address, other.chain, hours)
    except SourceError as error:
        return {"ok": False, "code": "source_failed", "window": window,
                "detail": str(error)[:200]}

    holes = []
    for name, series in (("rotated", mine), ("held", theirs)):
        if series["missing"] or series["gaps"]:
            holes.append({"side": name, "address": series["address"],
                          "count": series["count"], "asked": series["asked"],
                          "missing": series["missing"], "gaps": series["gaps"][:5]})
    if holes:
        return {"ok": False, "code": "window_has_holes", "window": window,
                "hours": hours, "holes": holes}

    # Both series must cover the same hours. Cut to the shared range, then
    # count the hours that range needs. A short side is a hole, not a rounding.
    start = max(mine["candles"][0]["ts"], theirs["candles"][0]["ts"])
    end = min(mine["candles"][-1]["ts"], theirs["candles"][-1]["ts"])
    needed = int((end - start) // 3600) + 1

    def cut(series: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [c for c in series["candles"] if start <= c["ts"] <= end]

    mine_cut, theirs_cut = cut(mine), cut(theirs)
    if len(mine_cut) < needed or len(theirs_cut) < needed:
        return {"ok": False, "code": "window_has_holes", "window": window, "hours": hours,
                "from": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
                "to": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end)),
                "holes": [{"side": "rotated", "count": len(mine_cut), "needed": needed},
                          {"side": "held", "count": len(theirs_cut), "needed": needed}]}

    def change(candles: List[Dict[str, Any]]) -> float:
        return (candles[-1]["close"] / candles[0]["open"] - 1.0) * 100.0

    rotated_pct = change(mine_cut)
    held_pct = change(theirs_cut)
    cost = float(position.swap_cost or 0) + float(position.fees_paid or 0)
    fiat_in = float(position.fiat_in or 0)
    cost_pct = (cost / fiat_in * 100.0) if fiat_in else 0.0
    net = rotated_pct - cost_pct
    return {
        "ok": True,
        "code": "ok",
        "window": window,
        "hours": hours,
        "from": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
        "to": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end)),
        "rotated": {"token": position.token, "address": position.address,
                    "change_pct": rotated_pct, "candles": len(mine_cut)},
        "held": {"token": other.token, "address": other.address,
                 "change_pct": held_pct, "candles": len(theirs_cut)},
        "cost_pct": cost_pct,
        "rotated_net_pct": net,
        "difference_pct": net - held_pct,
        "rotated_won": net > held_pct,
        "sources": {"rotated": mine["source"], "held": theirs["source"]},
    }


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS rotation_positions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    token       TEXT NOT NULL,
    address     TEXT NOT NULL,
    chain       TEXT NOT NULL,
    amount_in   REAL,
    fiat_in     REAL,
    swap_cost   REAL,
    fees_paid   REAL NOT NULL DEFAULT 0,
    entry_price REAL,
    break_even  REAL,
    opened_at   TEXT NOT NULL,
    at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rotation_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    address     TEXT NOT NULL,
    chain       TEXT NOT NULL,
    price       REAL NOT NULL,
    value       REAL NOT NULL,
    gain_fiat   REAL,
    gain_pct    REAL,
    source      TEXT NOT NULL,
    ts          TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS rotation_positions_no_update
BEFORE UPDATE ON rotation_positions
BEGIN SELECT RAISE(ABORT, 'rotation_positions is append only'); END;
CREATE TRIGGER IF NOT EXISTS rotation_positions_no_delete
BEFORE DELETE ON rotation_positions
BEGIN SELECT RAISE(ABORT, 'rotation_positions is append only'); END;
CREATE TRIGGER IF NOT EXISTS rotation_snapshots_no_update
BEFORE UPDATE ON rotation_snapshots
BEGIN SELECT RAISE(ABORT, 'rotation_snapshots is append only'); END;
CREATE TRIGGER IF NOT EXISTS rotation_snapshots_no_delete
BEFORE DELETE ON rotation_snapshots
BEGIN SELECT RAISE(ABORT, 'rotation_snapshots is append only'); END;
"""


class RotationStore:
    """Two append-only tables and the two writes. No edit path exists."""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.executescript(SQLITE_SCHEMA)

    def add_position(self, position: Position) -> int:
        answer = break_even(position)
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            cursor = conn.execute(
                "INSERT INTO rotation_positions (token, address, chain, amount_in, fiat_in,"
                " swap_cost, fees_paid, entry_price, break_even, opened_at, at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (position.token, position.address, position.chain, position.amount_in,
                 position.fiat_in, position.swap_cost, position.fees_paid,
                 position.entry_price, answer.get("break_even_price"),
                 position.opened_at or _now(), _now()),
            )
            return int(cursor.lastrowid)

    def add_snapshot(self, position: Position, price: float, source: str) -> Dict[str, Any]:
        answer = break_even(position, price)
        value = price * float(position.amount_in or 0)
        gain = answer.get("gain_fiat")
        pct = answer.get("distance_pct")
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.execute(
                "INSERT INTO rotation_snapshots (address, chain, price, value, gain_fiat,"
                " gain_pct, source, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (position.address, position.chain, price, value, gain, pct, source, _now()),
            )
        return {"ok": True, "price": price, "value": value, "gain_fiat": gain,
                "gain_pct": pct, "source": source}

    def positions(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(
                "SELECT * FROM rotation_positions ORDER BY id").fetchall()]

    def snapshots(self, address: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM rotation_snapshots"
        params: List[Any] = []
        if address:
            query += " WHERE lower(address) = lower(?)"
            params.append(address)
        query += " ORDER BY id"
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(query, params).fetchall()]
