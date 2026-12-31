#!/usr/bin/env python3
# PURPOSE: Operator script that runs build candles for honeycomb.
"""THE CANDLE BUILDER — one bounded pass, resumable, and forward from now on.

    # build what fits in 200 seconds, then run it again to continue
    python3 scripts/build_candles.py --pool 0xe703… --token 0xB200… \
        --from 2026-12-05T00:00Z --to 2026-12-12T00:00Z --max-seconds 200

    # one hour of new history, run by hand or from a timer you install for
    # one pool and one token. No timer for this script is in this repo.
    python3 scripts/build_candles.py --pool 0xe703… --token 0xB200… --catch-up

A week at 0.2-second blocks is millions of blocks of logs. No five-minute
command holds that, so this script takes a cap, builds what fits, saves the
cache and prints exactly how many hours are left and from when.

`--catch-up` builds every complete hour between the newest cached hour and
now. Run hourly, that is one hour of logs: cheap, and history accrues forward
by itself. Backfill is optional; time passing is enough.

Exit 0 when it built, when it finished, or when there was nothing to do
(`up to date`). Exit 1 when the pool or the token could not be read.

Read only: eth_blockNumber, eth_getBlockByNumber, eth_getLogs, eth_call.
No key, no signing, no transaction.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honeycomb.candles import Candles  # noqa: E402
from honeycomb.pace import Pacer, RateLimited  # noqa: E402


def stamp(iso: str) -> int:
    text = str(iso).strip().replace("Z", "").replace("+00:00", "")
    for shape in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(text, shape).replace(
                tzinfo=timezone.utc).timestamp())
        except ValueError:
            continue
    raise SystemExit("cannot read the time: " + iso)


def hours(ts: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(ts))


def main(argv: argparse.Namespace) -> int:
    pacer = Pacer(min_interval=kwargs_interval(argv), ceiling=12.0)
    candles = Candles(pacer=pacer, cache_dir=argv.cache_dir or "")

    head = candles.head()
    head_ts = candles.stamp_of(head)
    newest_complete = (head_ts // 3600) * 3600 - 3600

    cache = candles._load(argv.chain, argv.pool) or {}
    cached_hours = sorted(int(b["ts"]) for b in cache.get("buckets", []))

    if argv.catch_up:
        from_ts = (cached_hours[-1] + 3600) if cached_hours else newest_complete - 3600
        to_ts = newest_complete
        if from_ts > to_ts:
            print("up to date: newest cached hour is {}, nothing complete after it".format(
                hours(cached_hours[-1]) if cached_hours else "none"))
            return 0
    else:
        if not (argv.start and argv.end):
            print("give --from and --to, or --catch-up")
            return 2
        from_ts, to_ts = stamp(argv.start), stamp(argv.end)

    started = time.time()
    try:
        answer = candles.build_range(argv.chain, argv.pool, argv.token, from_ts, to_ts,
                                     budget_s=argv.max_seconds, chunk=argv.chunk)
    except RateLimited as error:
        print("FAIL the RPC refused: {}".format(error))
        return 1

    if not answer.get("ok"):
        print("FAIL {}".format(answer.get("code")))
        return 1

    print("pool {}  {} -> {}".format(answer["pool"], hours(answer["from_ts"]),
                                     hours(answer["to_ts"])))
    print("asked {}  filled {}  empty {}  pending {}".format(
        answer["asked"], answer["filled"], answer["empty"], answer["pending"]))
    print("calls {}  seconds {}".format(answer["calls"], answer["seconds"]))
    if answer["pending"]:
        print("still missing {} hour(s), from {} to {}".format(
            answer["pending"], hours(answer["remaining_from"]), hours(answer["remaining_to"])))
    else:
        print("up to date for this range")
    return 0


def kwargs_interval(argv: argparse.Namespace) -> float:
    return float(argv.interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="build candle hours in bounded passes")
    parser.add_argument("--pool", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--chain", default="base")
    parser.add_argument("--from", dest="start", default="")
    parser.add_argument("--to", dest="end", default="")
    parser.add_argument("--catch-up", action="store_true")
    parser.add_argument("--max-seconds", type=float, default=200.0)
    parser.add_argument("--chunk", type=int, default=50_000)
    parser.add_argument("--interval", type=float, default=0.1)
    parser.add_argument("--cache-dir", default="")
    sys.exit(main(parser.parse_args()))
