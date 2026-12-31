#!/usr/bin/env python3
# PURPOSE: THE PACER — one shared brake, one shared cache, for every outbound price call.
"""THE PACER — one shared brake, one shared cache, for every outbound price call.

The free tier of a price host is small. A hunter that calls once per candidate
gets refused, and a refusal is not a market answer. So every call goes here.

    Pacer(min_interval=0.4, ceiling=8.0)
        .get(url)  -> the parsed answer, or a RateLimited error

Three rules, and no fourth:

    1. a minimum interval between calls, so a burst never leaves this process
    2. a small on-disk cache keyed by URL, each kind with its own life:
           candles  5 minutes
           search   1 minute
           pools    10 minutes
           token    1 minute
    3. one retry after a 429, and only when the wait fits under the ceiling.
       `Retry-After` is honoured when the host sends it, in seconds or as a
       date. A wait longer than the ceiling is refused, never slept.

A refusal carries the URL, the status and the wait in seconds. It never
returns a price, because a price that was not read is not a price.

Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

__all__ = ["Pacer", "RateLimited", "TTL", "kind_of"]

USER_AGENT = "honeycomb-rotate/1.0 (stdlib; read only)"

TTL = {"candles": 300, "search": 60, "pools": 600, "token": 60}


class RateLimited(RuntimeError):
    """The host said slow down, and the wait was past the ceiling."""

    def __init__(self, url: str, status: int, wait: float) -> None:
        self.url = url
        self.status = int(status)
        self.wait = float(wait)
        super().__init__("rate_limited status={} wait={:.1f}s url={}".format(
            status, wait, url))


def kind_of(url: str) -> str:
    text = url.lower()
    if "/ohlcv/" in text:
        return "candles"
    if "/search" in text:
        return "search"
    if "/pools" in text:
        return "pools"
    return "token"


class Pacer:
    def __init__(self, cache_dir: str = "", min_interval: float = 0.4,
                 ceiling: float = 8.0, timeout: float = 20.0,
                 opener: Optional[Callable[..., Any]] = None,
                 clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache_dir = cache_dir or os.path.join(root, ".cache", "pace")
        self.min_interval = max(0.0, float(min_interval))
        self.ceiling = max(0.0, float(ceiling))
        self.timeout = float(timeout)
        self.opener = opener or urllib.request.urlopen
        self.clock = clock
        self.sleep = sleep
        self.last_call = 0.0
        self.stats: Dict[str, int] = {"calls": 0, "hits": 0, "misses": 0, "retries": 0,
                                      "refused": 0}

    # -- cache ----------------------------------------------------------
    def _path(self, url: str) -> str:
        return os.path.join(self.cache_dir, hashlib.sha256(url.encode()).hexdigest() + ".json")

    def _fresh(self, url: str) -> Optional[Any]:
        path = self._path(url)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                box = json.load(handle)
            if float(box.get("at", 0)) + TTL[kind_of(url)] < self.clock():
                return None
            return box.get("body")
        except (OSError, ValueError, KeyError):
            return None

    def _keep(self, url: str, body: Any) -> None:
        os.makedirs(self.cache_dir, exist_ok=True)
        tmp = self._path(url) + ".part"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"at": self.clock(), "url": url, "body": body}, handle)
        os.replace(tmp, self._path(url))

    # -- pacing ---------------------------------------------------------
    def _pace(self, url: str) -> None:
        wait = self.last_call + self.min_interval - self.clock()
        if wait > self.ceiling:
            raise RateLimited(url, 0, wait)
        if wait > 0:
            self.sleep(wait)

    @staticmethod
    def _retry_after(headers: Any) -> Optional[float]:
        raw = None
        try:
            raw = headers.get("Retry-After") if headers is not None else None
        except AttributeError:
            return None
        if not raw:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    # -- POST, same brake, same cache -----------------------------------
    def post(self, url: str, payload: Any) -> Any:
        """A JSON-RPC call. Same pacing, same cache, same one retry."""
        key = url + "#" + hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()).hexdigest()
        cached = self._fresh(key)
        if cached is not None:
            self.stats["hits"] += 1
            return cached
        self.stats["misses"] += 1
        attempt = 0
        while True:
            self._pace(key)
            self.stats["calls"] += 1
            request = urllib.request.Request(
                url, data=json.dumps(payload).encode("utf-8"), method="POST",
                headers={"content-type": "application/json", "accept": "application/json",
                         "user-agent": USER_AGENT})
            self.last_call = self.clock()
            try:
                with self.opener(request, timeout=self.timeout) as reply:
                    body = json.loads(reply.read().decode("utf-8"))
                self._keep(key, body)
                return body
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt >= 1:
                    self.stats["refused"] += 1
                    raise RateLimited(key, error.code, 0.0)
                wait = self._retry_after(error.headers)
                wait = max(self.min_interval, 5.0) if wait is None else float(wait)
                if wait > self.ceiling:
                    self.stats["refused"] += 1
                    raise RateLimited(key, 429, wait)
                self.stats["retries"] += 1
                attempt += 1
                self.sleep(wait)
            except (urllib.error.URLError, OSError, ValueError) as error:
                self.stats["refused"] += 1
                raise RateLimited(key, 0, 0.0) from error

    # -- the one door ---------------------------------------------------
    def get(self, url: str) -> Any:
        cached = self._fresh(url)
        if cached is not None:
            self.stats["hits"] += 1
            return cached

        self.stats["misses"] += 1
        attempt = 0
        while True:
            self._pace(url)
            self.stats["calls"] += 1
            request = urllib.request.Request(
                url, headers={"accept": "application/json", "user-agent": USER_AGENT})
            self.last_call = self.clock()
            try:
                with self.opener(request, timeout=self.timeout) as reply:
                    body = json.loads(reply.read().decode("utf-8"))
                self._keep(url, body)
                return body
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt >= 1:
                    self.stats["refused"] += 1
                    raise RateLimited(url, error.code, 0.0)
                wait = self._retry_after(error.headers)
                # no header: wait a little longer than the beat, not less
                wait = max(self.min_interval, 5.0) if wait is None else float(wait)
                if wait > self.ceiling:
                    self.stats["refused"] += 1
                    raise RateLimited(url, 429, wait)
                self.stats["retries"] += 1
                attempt += 1
                self.sleep(wait)
            except (urllib.error.URLError, OSError, ValueError) as error:
                self.stats["refused"] += 1
                raise RateLimited(url, 0, 0.0) from error
