# PURPOSE: Operator script that runs price bound for honeycomb.
"""PRICE-BOUND — turn a price sample into a recommended divergence bound.

It reads the file scripts/price_sample.py wrote and prints, for each token, the
paired rounds (n), the p50, p95 and max spread in bps, and one recommended bound
at the 99th percentile with a margin. It recommends only: it writes no file,
edits no source and changes no constant. A human reads the number and makes the
change as a deliberate step, with the sample pasted beside it.

Refused, with a message and exit 2, when the file is empty, when a line is not
JSON, or when no round has two prices for any token: a number from no data is
worse than no number.

Usage:
    python3 scripts/price_bound.py /tmp/prices.jsonl

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import OrderedDict
from typing import Any, Dict, List, Optional

# A bound at the 99th percentile of the observed spread, with 50 % on top, so a
# normal provider lag passes and a provider that is wrong does not.
MARGIN = 1.5
SMALL_SAMPLE = 20


class Refused(RuntimeError):
    """No number can be printed. The message says why."""


def load(path: str) -> List[Dict[str, Any]]:
    """Read the sample. A malformed line refuses the whole file."""
    if not os.path.exists(path):
        raise Refused("no such file: " + path)
    if os.path.getsize(path) == 0:
        raise Refused("the file is empty: no round to measure")
    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                row = json.loads(text)
            except ValueError:
                raise Refused("line {} is not JSON: {!r}".format(number, text[:60]))
            if not isinstance(row, dict) or "token" not in row or "source" not in row:
                raise Refused("line {} has no token or source".format(number))
            if "error" not in row:
                raise Refused("line {} has no error field, so it cannot be told "
                              "from a good read".format(number))
            rows.append(row)
    if not rows:
        raise Refused("the file has no line: it is empty")
    return rows


def spread_bps(prices: List[float]) -> Optional[float]:
    """The closest pair, in bps, as the gate measures it. None under two prices."""
    values = [value for value in prices if value and value > 0]
    if len(values) < 2:
        return None
    best = None
    for index in range(len(values)):
        for other in range(index + 1, len(values)):
            mid = (values[index] + values[other]) / 2.0
            apart = abs(values[index] - values[other]) / mid * 10000.0 if mid else None
            if apart is None:
                continue
            if best is None or apart < best:
                best = apart
    return best


def percentile(values: List[float], p: float) -> float:
    """Nearest rank. With few values the top percentile is the max, and it says so."""
    ordered = sorted(values)
    if not ordered:
        raise Refused("no value")
    rank = max(1, int(math.ceil(p / 100.0 * len(ordered))))
    return ordered[min(rank, len(ordered)) - 1]


def measure(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Per token: its spreads in bps, its rounds and its errors."""
    rounds: Dict[int, Dict[str, Dict[str, Any]]] = {}
    order: List[str] = []
    for row in rows:
        token = str(row["token"])
        if token not in order:
            order.append(token)
        round_number = int(row.get("round") or 0)
        rounds.setdefault(round_number, {}).setdefault(token, {})[
            str(row["source"])] = row

    spreads: Dict[str, List[float]] = OrderedDict((token, []) for token in order)
    errors: Dict[str, Dict[str, int]] = OrderedDict((token, {}) for token in order)
    for round_number in sorted(rounds):
        for token in order:
            reads = rounds[round_number].get(token) or {}
            prices = [float(read["price"]) for read in reads.values()
                      if read.get("error") in (None, "") and read.get("price")]
            apart = spread_bps(prices)
            if apart is not None:
                spreads[token].append(apart)
            for source, read in reads.items():
                if read.get("error") not in (None, ""):
                    key = "{} {}".format(source, read["error"])
                    errors[token][key] = errors[token].get(key, 0) + 1
    return {"order": order, "spreads": spreads, "errors": errors}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="recommend a price divergence bound from a sample file")
    parser.add_argument("sample", help="the file price_sample.py wrote")
    args = parser.parse_args(argv)

    try:
        rows = load(args.sample)
        measured = measure(rows)
    except (Refused, OSError) as error:
        print("price_bound: {}".format(error), file=sys.stderr)
        print("price_bound: no bound is recommended from this file", file=sys.stderr)
        return 2

    paired = [token for token in measured["order"] if measured["spreads"][token]]
    if not paired:
        print("price_bound: no round has two prices for any token", file=sys.stderr)
        print("price_bound: every read failed or only one source answered; "
              "no bound is recommended from this file", file=sys.stderr)
        return 2

    widest_p99 = 0.0
    smallest_n = None
    print("{:<10} {:>5} {:>8} {:>8} {:>8}".format("token", "n", "p50", "p95", "max"))
    for token in measured["order"]:
        values = measured["spreads"][token]
        if not values:
            detail = ", ".join("{} x{}".format(name, count) for name, count in
                              sorted(measured["errors"][token].items()))
            print("{:<10} {:>5}   no paired round{}".format(
                token, 0, ": " + detail if detail else ""))
            continue
        smallest_n = len(values) if smallest_n is None else min(smallest_n, len(values))
        widest_p99 = max(widest_p99, percentile(values, 99))
        print("{:<10} {:>5} {:>8.2f} {:>8.2f} {:>8.2f}".format(
            token, len(values), percentile(values, 50), percentile(values, 95),
            max(values)))

    recommended = int(math.ceil(widest_p99 * MARGIN)) if widest_p99 > 0 else 1
    print("")
    print("tokens with pairs: {} of {}".format(len(paired), len(measured["order"])))
    print("widest p99: {:.2f} bps, margin {:.1f} -> recommended bound {} bps".format(
        widest_p99, MARGIN, recommended))
    if smallest_n is not None and smallest_n < SMALL_SAMPLE:
        print("note: the smallest n is {}, under {}; treat the number as "
              "provisional and sample longer".format(smallest_n, SMALL_SAMPLE))
    print("this tool recommends only. Set MAX_DIVERGENCE_BPS by hand, with this "
          "output pasted beside it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
