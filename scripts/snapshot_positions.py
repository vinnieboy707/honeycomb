#!/usr/bin/env python3
# PURPOSE: Operator script that runs snapshot positions for honeycomb.
"""THE HOURLY SNAPSHOT — one pass, every open position, one row each.

    python3 scripts/snapshot_positions.py
    python3 scripts/snapshot_positions.py --db /opt/honeycomb/rotate.db

For every row in `rotation_positions`: read the price now, write one row in
`rotation_snapshots` with the price, the value, the gain, the source and the
time. No loop, no sleep, no daemon. A systemd timer starts it once an hour:

    sudo install -m 644 systemd/honeycomb-rotate-snapshot.service \\
        systemd/honeycomb-rotate-snapshot.timer /etc/systemd/system/ && \\
        sudo systemctl enable --now honeycomb-rotate-snapshot.timer

Exit 0 when every position is priced. Exit 1 when a position cannot be
priced, and the name of each one is printed. A failed price is never written
as a zero and never estimated.

Read only on the chain. No key, no swap, no approval, no transaction.
Standard library only.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honeycomb.rotate import Dexscreener, RotationStore, SourceError  # noqa: E402

DEFAULT_DB = os.environ.get("HONEYCOMB_ROTATE_DB", "rotate.db")


def main(argv: argparse.Namespace) -> int:
    store = RotationStore(argv.db)
    rows = store.positions()
    if not rows:
        print("no position to price in {}".format(argv.db))
        return 0

    source = Dexscreener(timeout=argv.timeout)
    failed = []
    for row in rows:
        try:
            quote = source.price(row["address"], row["chain"])
        except SourceError as error:
            failed.append(row)
            print("FAIL {:<10} {} {} {}".format(row["token"], row["address"],
                                                error.code, error.detail)[:200])
            continue
        written = store.add_snapshot(
            type("P", (), {"token": row["token"], "address": row["address"],
                           "chain": row["chain"], "amount_in": row["amount_in"],
                           "fiat_in": row["fiat_in"], "swap_cost": row["swap_cost"],
                           "fees_paid": row["fees_paid"], "entry_price": row["entry_price"],
                           "opened_at": row["opened_at"], "price_now": None})(),
            quote["price"], quote["source"],
        )
        print("ok   {:<10} price {:,.6f} value {:,.2f} gain {} at {}".format(
            row["token"], written["price"], written["value"],
            "{:+.2f}%".format(written["gain_pct"]) if written["gain_pct"] is not None else "incomplete",
            quote["at"]))

    print("{} position(s), {} written, {} failed".format(len(rows), len(rows) - len(failed), len(failed)))
    for row in failed:
        print("FAIL {}".format(row["address"]))
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="one pass over every open position")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--timeout", type=float, default=20.0)
    sys.exit(main(parser.parse_args()))
