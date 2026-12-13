"""TWO-SOURCE PRICE — a price two independent providers agree on, or a refusal.

The money path hashes a price. One provider that is wrong once is used once, so
the dispatch asks two providers that share no host and no code path, and refuses
when they disagree by more than MAX_DIVERGENCE_BPS.

What this module will not do:

    * it will not average, smooth or pick the better looking number;
    * it will not treat a failed read as a zero, or as agreement;
    * it will not hand back the first price when the second one failed.

The first source's price is the one the trade hash uses, so the amount at risk
and the hash maths do not change. The second source can only refuse.

Refusal codes, each a name and never a value:

    bad_target           not a 0x address
    no_source_config     config/price_sources.json is missing or unreadable
    not_independent      fewer than two sources, a shared host, or one listed twice
    unknown_source       a name this module has no reader for
    price_source_failed  one read failed; the action waits, it does not spend
    price_divergence     the two prices are further apart than the bound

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
    "SOURCES_FILE",
    "PriceRefused",
    "GeckoTerminal",
    "read_dexscreener",
    "read_geckoterminal",
    "READERS",
    "load_sources",
    "two_source_price",
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES_FILE = os.path.join("config", "price_sources.json")

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

# 50 basis points is 0.50 % of the mid price, and the number comes from a
# measurement, not from a guess.
#
# Measured 2026-12-13, window 23:24:52Z to 23:30:36Z (5 min 44 s), sources
# Dexscreener (api.dexscreener.com) and GeckoTerminal (api.geckoterminal.com),
# on four Base tokens (cbBTC, WETH, USDC and the route target this repo prices):
# 29 paired reads, median 16.1 bps, p95 32.4 bps, worst 32.4 bps. 43 of 72
# reads had no pair because GeckoTerminal answered http_429; the sample is the
# reads that did answer, so it is biased toward the times the second source was
# free. Bound = worst seen x 1.5 = 48.6, rounded up to 50.
#
# PROVISIONAL: n = 29 is under 30, and the 429s censor the sample. Re-measure on
# the real routes as their tokens are named; set the bound again from that run
# and keep this comment with the new date. The number is a ceiling on
# disagreement, not a profit target, and it never widens a gate.
MAX_DIVERGENCE_BPS = 50

GECKO_URL = ("https://api.geckoterminal.com/api/v2/simple/networks/"
             "{network}/token_price/{address}")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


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
    """The second source. Different provider, different host, no shared cache.

    It is written here on purpose: it must not reuse Dexscreener's reader, its
    host, its pacer or its cache, or the two reads would be one read.
    """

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


READERS: Dict[str, Callable[[str, str, float], Dict[str, Any]]] = {
    "dexscreener": read_dexscreener,
    "geckoterminal": read_geckoterminal,
}


def load_sources(root: Optional[str] = None) -> List[Dict[str, str]]:
    """Read the two sources, and refuse a list that is not two independent ones."""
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
             failed: str = "", why: str = "") -> PriceRefused:
    context = {
        "prices": {row["source"]: row["price"] for row in reads},
        "sources": [row["source"] for row in reads] + ([failed] if failed else []),
        "hosts": [row["host"] for row in reads],
        "bound_bps": MAX_DIVERGENCE_BPS,
        "at": _now(),
        "code": code,
    }
    if failed:
        context["failed"] = failed
        context["why"] = why
    return PriceRefused(code, detail, context)


def two_source_price(address: str, chain: str = "base", timeout: float = 20.0,
                     readers: Optional[Dict[str, Any]] = None,
                     root: Optional[str] = None) -> Dict[str, Any]:
    """Two reads that agree inside the bound, or a refusal. Never a guess.

    `readers` lets a test hand in fakes. The live path uses READERS, which is
    the only table the config may name.
    """
    target = str(address or "").strip()
    if not ADDRESS_RE.match(target):
        raise PriceRefused("bad_target", "a price needs a 0x address")

    sources = load_sources(root)
    table = dict(READERS)
    table.update(readers or {})

    reads: List[Dict[str, Any]] = []
    for spec in sources[:2]:
        name = spec["name"]
        if name not in table:
            raise PriceRefused("unknown_source", name)
        try:
            answer = table[name](target, chain, timeout)
        except (SourceError, PriceRefused) as error:
            code = str(getattr(error, "code", "read_failed"))
            raise _refusal("price_source_failed",
                           "{} said {}".format(name, code), reads,
                           failed=name, why=code) from None
        except Exception as error:  # noqa: BLE001 - a failed read is a reading
            raise _refusal("price_source_failed",
                           "{} said {}".format(name, type(error).__name__), reads,
                           failed=name, why=type(error).__name__) from None
        price = float(answer.get("price") or 0)
        if price <= 0:
            raise _refusal("price_source_failed",
                           "{} gave no price".format(name), reads,
                           failed=name, why="no_price")
        reads.append({"source": name, "host": spec["host"], "price": price,
                      "at": answer.get("at") or _now(),
                      "detail": str(answer.get("detail") or "")})

    first, second = reads[0], reads[1]
    mid = (first["price"] + second["price"]) / 2.0
    spread = abs(first["price"] - second["price"])
    spread_bps = (spread / mid) * 10000.0 if mid > 0 else float("inf")

    if spread_bps > MAX_DIVERGENCE_BPS:
        error = _refusal(
            "price_divergence",
            "{} bps apart, bound {}: {} at {}, {} at {}".format(
                round(spread_bps, 2), MAX_DIVERGENCE_BPS,
                first["source"], first["price"], second["source"], second["price"]),
            reads)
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
        "at": _now(),
        "reads": reads,
    }


if __name__ == "__main__":  # pragma: no cover - a guard, not a command
    raise SystemExit("honeycomb.prices is a library: it prices nothing by itself")
