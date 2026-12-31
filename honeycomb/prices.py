# PURPOSE: TWO-SOURCE PRICE — a price that two independent providers agree on, or a refusal.
"""TWO-SOURCE PRICE — a price that two independent providers agree on, or a refusal.

The money path hashes a price. One provider that is wrong once is used once, so
the dispatch asks the named sources, which share no host and no code path, and
needs two of them to agree inside MAX_DIVERGENCE_BPS.

What this module will not do:

    * it will not average, smooth or pick the better looking number;
    * it will not treat a failed read as a zero, or as agreement;
    * it will not hand back a price when fewer than two sources answered.

A failed or rate-limited read may fall back to the last good price for that
source and token, but only while it is younger than CACHE_MAX_AGE_SECONDS. The
answer always says whether each price was fresh or cached, and how old it was;
a cached price is never presented as a fresh one.

The first agreeing source's price is the one the trade hash uses, so the amount
at risk and the hash maths do not change.

Refusal codes, each a name and never a value:

    bad_target           not a 0x address
    no_source_config     config/price_sources.json is missing or unreadable
    not_independent      fewer than two sources, a shared host, or one listed twice
    unknown_source       a name this module has no reader for
    price_source_failed  fewer than two sources answered; the action waits
    price_divergence     no two prices are inside the bound

Standard library only. Read only: no key, no signer, no transaction.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from honeycomb.rotate import Dexscreener, SourceError

__all__ = [
    "MAX_DIVERGENCE_BPS",
    "CACHE_MAX_AGE_SECONDS",
    "SOURCES_NEEDED",
    "SOURCES_FILE",
    "PriceRefused",
    "GeckoTerminal",
    "DefiLlama",
    "read_dexscreener",
    "read_geckoterminal",
    "read_defillama",
    "READERS",
    "load_sources",
    "two_source_price",
    "remember",
    "cached",
    "clear_cache",
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES_FILE = os.path.join("config", "price_sources.json")

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

# At least this many sources must answer before a price can be used. With three
# named sources, two is the gate: one provider may be rate limited or asleep and
# the trade still has a cross-check.
SOURCES_NEEDED = 2

# 70 basis points is 0.70 % of the mid price, and the number comes from a
# measurement, not from a guess.
#
# Measured 2026-12-13, window 23:37:38Z to 23:39:00Z (82 s), sources
# Dexscreener, GeckoTerminal and DefiLlama, on the ten Base tokens of the
# keeper's SWAP_PATHS (aave-keeper-base src/flash.ts). 54 paired rounds over 9
# tokens; the tenth, USDbC, had no pair (Dexscreener no_pair, GeckoTerminal
# 429) and is left out, not replaced. The widest closest pair was wstETH at
# 46.26 bps; bound = 46.26 x 1.5 = 69.4, rounded up to 70. The full per-token
# table is in docs/skills/R4-measured-edge.md.
#
# PROVISIONAL until it is re-measured on a longer window: 82 s and n = 54 is a
# small sample, and GeckoTerminal answered http_429 on 50 of 60 reads, so most
# pairs are Dexscreener with DefiLlama. docs/PRICE-BOUND.md has the two commands
# for an hour-long sample and the recompute. The number is a ceiling on
# disagreement, not a profit target, and it never widens a gate.
MAX_DIVERGENCE_BPS = 70

# 90 seconds. A rate limit is routine here, not an outage: in the 2026-12-13
# sample GeckoTerminal answered http_429 on 43 of 72 reads, in runs of up to
# three rounds at 20 s apart, so the longest observed run was about 60 s. 90 s
# covers that run with 30 s to spare, and it is one tenth of the 15-minute
# window in which a passed proposal can still be dispatched, so a cached price
# can never outlive the vote that used it. Older than this is a FAILED read and
# the trade waits.
CACHE_MAX_AGE_SECONDS = 90

GECKO_URL = ("https://api.geckoterminal.com/api/v2/simple/networks/"
             "{network}/token_price/{address}")
LLAMA_URL = "https://coins.llama.fi/prices/current/{network}:{address}"

# The last good price for one (source, token). In memory, so a restart forgets
# it: a process that has just started has no cached price and must wait.
_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _key(source: str, token: str) -> Tuple[str, str]:
    return (str(source), str(token).lower())


def remember(source: str, token: str, price: float,
             read_ts: Optional[float] = None) -> None:
    """Keep the last good price for one source and token, with its read time."""
    _CACHE[_key(source, token)] = {
        "price": float(price),
        "read_ts": float(time.time() if read_ts is None else read_ts),
    }


def cached(source: str, token: str, now_ts: Optional[float] = None,
           max_age: float = CACHE_MAX_AGE_SECONDS) -> Optional[Dict[str, Any]]:
    """The cached price, only while it is younger than the ceiling. Else None."""
    entry = _CACHE.get(_key(source, token))
    if not entry:
        return None
    moment = float(time.time() if now_ts is None else now_ts)
    age = moment - float(entry["read_ts"])
    if age < 0 or age > float(max_age):
        return None
    return {"price": float(entry["price"]), "age_s": round(age, 1), "fresh": False}


def clear_cache() -> None:
    """Forget every cached price. A test needs a cold start, and so does a run."""
    _CACHE.clear()


class PriceRefused(RuntimeError):
    """A rule said no. The message holds a code, never a key or a secret."""

    def __init__(self, code: str, detail: str = "",
                 context: Optional[Dict[str, Any]] = None) -> None:
        self.code = code
        self.detail = detail
        self.context = dict(context or {})
        super().__init__("price refused: code={}{}".format(
            code, " detail=" + detail if detail else ""))


class GeckoTerminal:
    """One source. Its own host, its own call, no shared cache with a sibling."""

    HOST = "api.geckoterminal.com"

    def __init__(self, timeout: float = 20.0, opener: Any = None) -> None:
        self.timeout = float(timeout)
        self.opener = opener or urllib.request.urlopen

    def price(self, address: str, chain: str = "base") -> Dict[str, Any]:
        url = GECKO_URL.format(network=str(chain or "base").lower(), address=address)
        request = urllib.request.Request(url, headers={
            "accept": "application/json",
            "user-agent": "honeycomb-prices/1.0 (stdlib; read only)",
        })
        try:
            with self.opener(request, timeout=self.timeout) as reply:
                body = json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise SourceError("http_" + str(error.code), url)
        except urllib.error.URLError as error:
            raise SourceError("unreachable", "{} {}".format(url, error.reason))
        except (ValueError, OSError) as error:
            raise SourceError("bad_response", "{} {}".format(url, error))

        attributes = ((body or {}).get("data") or {}).get("attributes") or {}
        prices = attributes.get("token_prices") or {}
        raw = prices.get(address) or prices.get(str(address).lower())
        if raw in (None, ""):
            raise SourceError("no_price", url)
        value = float(raw)
        if value <= 0:
            raise SourceError("no_price", url)
        return {"price": value, "source": "geckoterminal", "host": self.HOST,
                "at": _now(), "detail": url}


class DefiLlama:
    """The third source: no key, its own host, its own call shape."""

    HOST = "coins.llama.fi"

    def __init__(self, timeout: float = 20.0, opener: Any = None) -> None:
        self.timeout = float(timeout)
        self.opener = opener or urllib.request.urlopen

    def price(self, address: str, chain: str = "base") -> Dict[str, Any]:
        network = str(chain or "base").lower()
        url = LLAMA_URL.format(network=network, address=address)
        request = urllib.request.Request(url, headers={
            "accept": "application/json",
            "user-agent": "honeycomb-prices/1.0 (stdlib; read only)",
        })
        try:
            with self.opener(request, timeout=self.timeout) as reply:
                body = json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise SourceError("http_" + str(error.code), url)
        except urllib.error.URLError as error:
            raise SourceError("unreachable", "{} {}".format(url, error.reason))
        except (ValueError, OSError) as error:
            raise SourceError("bad_response", "{} {}".format(url, error))

        coins = (body or {}).get("coins") or {}
        entry = coins.get("{}:{}".format(network, address))
        if entry is None:
            for key, value in coins.items():
                if str(key).lower() == "{}:{}".format(network, address).lower():
                    entry = value
                    break
        if not isinstance(entry, dict):
            raise SourceError("no_price", url)
        value = float(entry.get("price") or 0)
        if value <= 0:
            raise SourceError("no_price", url)
        return {"price": value, "source": "defillama", "host": self.HOST,
                "at": _now(), "detail": url}


def read_dexscreener(address: str, chain: str = "base",
                     timeout: float = 20.0) -> Dict[str, Any]:
    """The first source: the read the dispatch already used."""
    answer = Dexscreener(timeout=timeout).price(address, chain)
    value = float(answer.get("price") or 0)
    if value <= 0:
        raise SourceError("no_price", address)
    return {"price": value, "source": "dexscreener", "host": "api.dexscreener.com",
            "at": answer.get("at") or _now(), "detail": str(answer.get("source") or "")}


def read_geckoterminal(address: str, chain: str = "base",
                       timeout: float = 20.0) -> Dict[str, Any]:
    """The second source, through its own class and its own host."""
    return GeckoTerminal(timeout=timeout).price(address, chain)


def read_defillama(address: str, chain: str = "base",
                   timeout: float = 20.0) -> Dict[str, Any]:
    """The third source, through its own class and its own host."""
    return DefiLlama(timeout=timeout).price(address, chain)


READERS: Dict[str, Callable[[str, str, float], Dict[str, Any]]] = {
    "dexscreener": read_dexscreener,
    "geckoterminal": read_geckoterminal,
    "defillama": read_defillama,
}


def load_sources(root: Optional[str] = None) -> List[Dict[str, str]]:
    """Read the sources, and refuse a list that is not two independent ones."""
    path = os.path.join(root or ROOT, SOURCES_FILE)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise PriceRefused("no_source_config", "{} {}".format(SOURCES_FILE, error))
    rows = data.get("sources") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) < 2:
        raise PriceRefused("not_independent",
                           "two sources are needed, saw {}".format(
                               len(rows) if isinstance(rows, list) else 0))

    clean: List[Dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise PriceRefused("not_independent", "a source is not an object")
        name = str(row.get("name") or "").strip().lower()
        host = str(row.get("host") or "").strip().lower()
        if name not in READERS:
            raise PriceRefused("unknown_source", name or "(no name)")
        if not host:
            raise PriceRefused("not_independent", name + " has no host")
        clean.append({"name": name, "host": host})

    hosts = [row["host"] for row in clean]
    if len(set(hosts)) != len(hosts):
        raise PriceRefused("not_independent", "two sources share a host: " +
                           ", ".join(hosts))
    names = [row["name"] for row in clean]
    if len(set(names)) != len(names):
        raise PriceRefused("not_independent", "the same source is listed twice: " +
                           ", ".join(names))
    return clean


def _refusal(code: str, detail: str, reads: List[Dict[str, Any]],
             failed: Optional[Dict[str, str]] = None) -> PriceRefused:
    context = {
        "prices": {row["source"]: row["price"] for row in reads},
        "sources": [row["source"] for row in reads],
        "hosts": [row["host"] for row in reads],
        "ages_s": {row["source"]: row["age_s"] for row in reads},
        "fresh": {row["source"]: row["fresh"] for row in reads},
        "failed": dict(failed or {}),
        "bound_bps": MAX_DIVERGENCE_BPS,
        "cache_max_age_s": CACHE_MAX_AGE_SECONDS,
        "at": _now(),
        "code": code,
    }
    return PriceRefused(code, detail, context)


def two_source_price(address: str, chain: str = "base", timeout: float = 20.0,
                     readers: Optional[Dict[str, Any]] = None,
                     root: Optional[str] = None,
                     clock: Optional[Callable[[], float]] = None,
                     use_cache: bool = True) -> Dict[str, Any]:
    """Two of the named sources agree inside the bound, or a refusal.

    `readers` lets a test hand in fakes. The live path uses READERS, which is
    the only table the config may name. `clock` lets a test set the cache age.
    """
    target = str(address or "").strip()
    if not ADDRESS_RE.match(target):
        raise PriceRefused("bad_target", "a price needs a 0x address")

    sources = load_sources(root)
    table = dict(READERS)
    table.update(readers or {})
    moment = float((clock or time.time)())

    reads: List[Dict[str, Any]] = []
    failed: Dict[str, str] = {}

    def fall_back(name: str, host: str, code: str) -> None:
        """A failed or rate-limited read may use a young cache entry, never a zero."""
        if use_cache:
            hit = cached(name, target, moment)
            if hit is not None:
                reads.append({"source": name, "host": host, "price": hit["price"],
                              "fresh": False, "age_s": hit["age_s"],
                              "at": _now(), "why": code})
                return
        failed[name] = code

    for spec in sources:
        name = spec["name"]
        if name not in table:
            failed[name] = "unknown_source"
            continue
        try:
            answer = table[name](target, chain, timeout)
            price = float(answer.get("price") or 0)
            if price <= 0:
                raise SourceError("no_price", name)
        except (SourceError, PriceRefused) as error:
            fall_back(name, spec["host"], str(getattr(error, "code", "read_failed")))
            continue
        except Exception as error:  # noqa: BLE001 - a failed read is a reading
            fall_back(name, spec["host"], type(error).__name__)
            continue
        if use_cache:
            remember(name, target, price, moment)
        reads.append({"source": name, "host": spec["host"], "price": price,
                      "fresh": True, "age_s": 0.0, "at": answer.get("at") or _now()})

    if len(reads) < SOURCES_NEEDED:
        raise _refusal(
            "price_source_failed",
            "{} of {} sources answered, {} needed".format(
                len(reads), len(sources), SOURCES_NEEDED),
            reads, failed)

    # A pair with a fresh read beats a pair that is two cached prices, however
    # close those two are. Then the closest pair wins.
    best: Optional[Tuple[Tuple[int, float], Dict[str, Any], Dict[str, Any]]] = None
    for index in range(len(reads)):
        for other in range(index + 1, len(reads)):
            first, second = reads[index], reads[other]
            mid = (first["price"] + second["price"]) / 2.0
            apart = (abs(first["price"] - second["price"]) / mid * 10000.0
                     if mid > 0 else float("inf"))
            rank = (-(int(first["fresh"]) + int(second["fresh"])), apart)
            if best is None or rank < best[0]:
                best = (rank, first, second)

    (fresh_in_pair, spread_bps), first, second = best  # type: ignore[misc]
    _ = fresh_in_pair
    if spread_bps > MAX_DIVERGENCE_BPS:
        error = _refusal(
            "price_divergence",
            "closest pair {} bps apart, bound {}: {} at {}, {} at {}".format(
                round(spread_bps, 2), MAX_DIVERGENCE_BPS,
                first["source"], first["price"], second["source"], second["price"]),
            reads, failed)
        error.context["spread_bps"] = round(spread_bps, 4)
        raise error

    return {
        "ok": True,
        "price": first["price"],
        "verified_by": second["source"],
        "sources": [first["source"], second["source"]],
        "hosts": [first["host"], second["host"]],
        "spread_bps": round(spread_bps, 4),
        "bound_bps": MAX_DIVERGENCE_BPS,
        "cache_max_age_s": CACHE_MAX_AGE_SECONDS,
        "fresh": [first["fresh"], second["fresh"]],
        "used": [{"source": row["source"], "price": row["price"],
                  "fresh": row["fresh"], "age_s": row["age_s"]} for row in reads],
        "failed": dict(failed),
        "at": _now(),
    }


if __name__ == "__main__":  # pragma: no cover - a guard, not a command
    raise SystemExit("honeycomb.prices is a library: it prices nothing by itself")
