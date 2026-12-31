#!/usr/bin/env python3
# PURPOSE: Operator script that runs rotate report for honeycomb.
"""THE ROTATION REPORT — one position, real prices, every line sourced.

    python3 scripts/rotate_report.py --position config/rotate/position.json
    python3 scripts/rotate_report.py --token cbBTC \
        --address 0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf \
        --amount 0.001 --fiat-in 45 --swap-cost 0.90 --fees 0.30 --entry-price 45000

Prints:

    what went in, what it is worth now, the gain in dollars and percent
    the break-even price and the distance to it
    the top three gainers right now, with their Base contract addresses

Every price line carries the source and the time it was read. If a price cannot
be read, the line says the error and no number is printed. The words
"not financial advice" appear only when the report printed something.

Read only. No key. No swap, no approval, no transaction.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honeycomb.rotate import (  # noqa: E402
    Dexscreener,
    Position,
    SourceError,
    break_even,
    top_gainers,
)

NOT_ADVICE = "not financial advice: this is a record of prices, nothing more"


def money(value: float) -> str:
    return "{:,.2f}".format(value)


def load(argv: argparse.Namespace) -> Position:
    if argv.position:
        with open(argv.position, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return Position(**data)
    return Position(
        token=argv.token, address=argv.address, chain=argv.chain,
        amount_in=argv.amount, fiat_in=argv.fiat_in, swap_cost=argv.swap_cost,
        fees_paid=argv.fees, entry_price=argv.entry_price,
        opened_at=argv.opened_at,
    )


def main(argv: argparse.Namespace) -> int:
    position = load(argv)
    source = Dexscreener(timeout=argv.timeout)
    printed = 0
    problem = 0

    price = None
    try:
        quote = source.price(position.address, position.chain)
        price = quote["price"]
        print("{} on {}: {} {}".format(position.token, position.chain,
                                      money(price), "USD"))
        print("  price source: {} read at {}".format(quote["source"], quote["at"]))
        print("  pair: {} on {} liquidity {} USD".format(
            quote["pair"], quote["dex"], money(quote["liquidity_usd"])))
        printed += 1
    except SourceError as error:
        print("{} price: not read. {} {}".format(position.token, error.code, error.detail))
        problem = 1

    answer = break_even(position, price)
    if not answer["ok"]:
        print("break even: incomplete. costs unknown: {}".format(", ".join(answer["missing"])))
        problem = 1
    else:
        print("put in: {} USD; swap cost {} USD; fees since {} USD".format(
            money(answer["fiat_in"]), money(answer["swap_cost"]), money(answer["fees_paid"])))
        print("total to recover: {} USD over {} tokens".format(
            money(answer["required_fiat"]), position.amount_in))
        print("break even price: {} USD".format(money(answer["break_even_price"])))
        if answer["distance_pct"] is not None:
            print("now: value {} USD, gain {} USD, distance to break even {:+.2f}%".format(
                money(answer["value_now"]), money(answer["gain_fiat"]),
                answer["distance_pct"]))
            if answer["entry_price"]:
                entry_value = float(answer["entry_price"]) * float(position.amount_in)
                pct = (answer["gain_fiat"] / answer["required_fiat"]) * 100.0 if answer["required_fiat"] else 0.0
                print("entry value: {} USD; gain on the money put in: {:+.2f}%".format(
                    money(entry_value), pct))
            printed += 2
        else:
            print("now: no price yet, so no distance. the break even price stands.")

    try:
        gainers = top_gainers(position.chain, argv.window, argv.limit, source)
        print("top {} gainers on {} by {} at {}".format(
            argv.limit, gainers["chain"], gainers["window"], gainers["at"]))
        print("  source: {} ({})".format(gainers["source"], gainers["scan"]))
        for row in gainers["rows"]:
            print("  {:+.2f}%  {}  {}  liquidity {} USD".format(
                row["change_pct"], row["symbol"], row["address"], money(row["liquidity_usd"])))
        printed += 1 if gainers["rows"] else 0
    except SourceError as error:
        print("gainers: not read. {} {}".format(error.code, error.detail))
        problem = 1

    if printed:
        print(NOT_ADVICE)
    return 1 if problem else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="one rotation position, real prices")
    parser.add_argument("--position", help="a JSON file with the Position fields")
    parser.add_argument("--token"), parser.add_argument("--address")
    parser.add_argument("--chain", default="base")
    parser.add_argument("--amount", type=float), parser.add_argument("--fiat-in", type=float)
    parser.add_argument("--swap-cost", type=float), parser.add_argument("--fees", type=float, default=0.0)
    parser.add_argument("--entry-price", type=float), parser.add_argument("--opened-at", default="")
    parser.add_argument("--window", default="h24")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    if not args.position and not (args.token and args.address):
        parser.error("give --position, or --token and --address")
    sys.exit(main(args))
