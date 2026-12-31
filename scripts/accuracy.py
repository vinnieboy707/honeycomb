#!/usr/bin/env python3
# PURPOSE: Operator script that runs accuracy for honeycomb.
"""accuracy.py — R8 accuracy and persistence, in one place.

The rule text is docs/skills/R8-accuracy-and-persistence.md. The parameters it
prints are docs/skills/retry-ladder.json, and this module reads that file; it
never restates a value.

It holds five things, and each has a test that fails when it is removed:

  Reading        a value with its source and read time, or FAILED with the error
  Ladder         rung 1 retry, rung 2 different method, rung 3 second source,
                 rung 4 report, inside the caps and inside the step budget
  money_claim    two independent sources agree, or the claim is refused
  send_step      a send is attempted once and never retried
  load_params    the one file, checked for every value it must carry
  validate_measurement  no four fields (n, window, source, bound), no number

Standard library only. It reads no network and writes nothing.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

PARAMS = os.path.join("docs", "skills", "retry-ladder.json")
REQUIRED = (
    "attemptsPerMethod",
    "methodsPerTarget",
    "totalAttemptsPerFact",
    "waitsMs",
    "timeoutsMs",
    "stepBudgetMs",
    "resendSends",
)


def find_root(start=None):
    """The nearest folder above this file that holds the parameter file."""
    walk = start or os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.exists(os.path.join(walk, PARAMS)):
            return walk
        parent = os.path.dirname(walk)
        if parent == walk:
            break
        walk = parent
    raise FileNotFoundError(f"{PARAMS} not found above {start or __file__}")


def load_params(root=None):
    """Read the one parameter file and refuse a file that is missing a value."""
    path = os.path.join(root or find_root(), PARAMS)
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)
    missing = [key for key in REQUIRED if key not in raw]
    if missing:
        raise ValueError(f"{PARAMS}: no {', '.join(missing)}")
    return raw


class Reading:
    """A number with its source and the time it was read, or a FAILED read.

    A failed read renders as FAILED with the error. It never renders as 0, as an
    empty list, or as "none found".
    """

    def __init__(self, value, source, read_at, secondary=False):
        if source is None or str(source).strip() == "":
            raise ValueError("a value with no source is not printed")
        self.value = value
        self.source = source
        self.read_at = read_at
        self.secondary = secondary
        self.error = None

    @classmethod
    def failed(cls, target, attempts, error):
        reading = cls.__new__(cls)
        reading.value = None
        reading.source = None
        reading.read_at = None
        reading.secondary = False
        reading.target = target
        reading.attempts = list(attempts)
        reading.error = str(error)
        return reading

    @property
    def ok(self):
        return self.error is None

    def render(self):
        if not self.ok:
            return f"FAILED: {self.error}"
        name = f"{self.source} (secondary)" if self.secondary else self.source
        return f"{self.value} (source: {name}, read: {self.read_at})"

    def __repr__(self):
        return self.render()


def _call_with_timeout(function, timeout_ms):
    """Run one call under its budget. A call past it fails closed as TIMEOUT."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(function, timeout_ms)
        try:
            return future.result(timeout=timeout_ms / 1000.0)
        except FutureTimeout as error:
            raise TimeoutError(f"no answer inside {timeout_ms} ms") from error
    finally:
        pool.shutdown(wait=False)


class Ladder:
    """The four rungs, inside the caps the parameter file sets.

    methods is a list of (label, call). Each call takes the timeout in
    milliseconds and returns a value or raises. The first method is the plain
    read, the second is a different method, the third is the second source.
    """

    def __init__(self, target, methods, params=None, sleep=None, clock=None,
                 monotonic=None):
        self.target = target
        self.methods = list(methods)
        self.params = params or load_params()
        self._sleep = sleep or (lambda seconds: time.sleep(seconds))
        self._clock = clock or (lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self._monotonic = monotonic or time.monotonic
        self.attempts = []
        self.started = None

    def _over_budget(self):
        """True when the step budget is spent. 300 s by default, from the file."""
        if self.started is None:
            return False
        spent_ms = (self._monotonic() - self.started) * 1000.0
        return spent_ms >= float(self.params["stepBudgetMs"])

    def _timeout_for(self, attempt):
        timeouts = self.params["timeoutsMs"]
        return timeouts[min(attempt, len(timeouts) - 1)]

    def _wait_for(self):
        """The wait before the next attempt: 1 s, 3 s, then 9 s for every one after."""
        waits = self.params["waitsMs"]
        milliseconds = waits[min(len(self.attempts) - 1, len(waits) - 1)]
        self._sleep(milliseconds / 1000.0)
        return milliseconds

    def run(self):
        if self.params.get("resendSends"):
            raise ValueError("a ladder never resends a send")
        self.started = self._monotonic()
        chosen = self.methods[: self.params["methodsPerTarget"]]
        limit = self.params["totalAttemptsPerFact"]
        for index, (label, call) in enumerate(chosen):
            for attempt in range(self.params["attemptsPerMethod"]):
                if len(self.attempts) >= limit:
                    return self._report()
                if self._over_budget():
                    return self._budget_report()
                if attempt > 0 or index > 0:
                    self._wait_for()
                timeout_ms = self._timeout_for(attempt)
                try:
                    value = _call_with_timeout(call, timeout_ms)
                except Exception as error:  # a failed read is a reading, never a zero
                    self.attempts.append({
                        "method": label,
                        "attempt": attempt + 1,
                        "rung": max(index, 1),
                        "timeoutMs": timeout_ms,
                        "error": f"{type(error).__name__}: {error}",
                    })
                    continue
                return Reading(value, label, self._clock(), secondary=index == 2)
        return self._report()

    def _budget_report(self):
        """The step budget is spent. Report what was tried; do not keep climbing."""
        tried = "; ".join(
            f"{row['method']} attempt {row['attempt']}: {row['error']}"
            for row in self.attempts) or "nothing was tried"
        report = Reading.failed(
            self.target, self.attempts,
            f"step budget {self.params['stepBudgetMs']} ms spent after "
            f"{len(self.attempts)} attempt(s). Tried: {tried}",
        )
        report.rung = 4
        return report

    def _report(self):
        tried = "; ".join(
            f"{row['method']} attempt {row['attempt']}: {row['error']}" for row in self.attempts
        ) or "nothing was tried"
        methods = sorted({row["method"] for row in self.attempts})
        missing = f"{self.target} was read by {len(methods)} method(s) and failed"
        unblock = f"give {self.target} a source that answers, or name the fact it is missing"
        report = Reading.failed(
            self.target,
            self.attempts,
            f"{missing}. Tried: {tried}. Unblock: {unblock}",
        )
        report.rung = 4
        return report


NUMBER_FIELDS = ("n", "window", "source", "bound")


def validate_measurement(value, n=None, window=None, source=None, bound=None):
    """Every number carries n, window, source and bound. No four, no number.

    R4: a value without its sample count, its time window, where it came from
    and its limit is refused by name, not softened and not printed.
    """
    given = {"n": n, "window": window, "source": source, "bound": bound}
    missing = [name for name in NUMBER_FIELDS
               if given[name] is None or (isinstance(given[name], str)
                                          and not given[name].strip())]
    if missing:
        raise ValueError(
            f"a number with no {', '.join(missing)} is not printed")
    try:
        count = int(n)
    except (TypeError, ValueError):
        raise ValueError("n must be a whole number of samples") from None
    if count < 1:
        raise ValueError("n must be at least 1")
    return {"value": value, "n": count, "window": str(window).strip(),
            "source": str(source).strip(), "bound": str(bound).strip()}


def money_claim(target, sources):
    """Two independent sources agree, or the claim is refused with both printed.

    sources is a list of (name, value). One source, two readings of one source,
    or two sources that disagree all refuse. Nothing is returned in their place.
    """
    rows = [(str(name), value) for name, value in sources]
    names = [name for name, _ in rows]
    if len(rows) < 2 or len(set(names)) < 2:
        raise ValueError(
            f"{target}: a number that moves money needs two independent sources, saw "
            + (", ".join(names) if names else "none")
        )
    first_name, first = rows[0]
    for second_name, second in rows[1:]:
        if second != first:
            raise ValueError(
                f"{target}: sources disagree: {first_name} says {first}, "
                f"{second_name} says {second}; difference {abs(first - second)}"
            )
    return {"value": first, "sources": names[:2]}


def send_step(send, timeout_ms=None):
    """Attempt a send once. A failure is reported and never repeated.

    A retry never resends a payment, a transaction or an order. The one call
    here is the whole rule: there is no loop to climb.
    """
    budget = timeout_ms if timeout_ms is not None else load_params()["timeoutsMs"][0]
    calls = {"n": 0}

    def once(ms):
        calls["n"] += 1
        return send(ms)

    try:
        value = _call_with_timeout(once, budget)
    except Exception as error:
        reading = Reading.failed("send", [{"method": "send", "attempt": 1, "error": str(error)}], str(error))
        reading.calls = calls["n"]
        return reading
    reading = Reading(value, "send", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    reading.calls = calls["n"]
    return reading
