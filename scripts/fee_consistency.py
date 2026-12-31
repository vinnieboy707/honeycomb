#!/usr/bin/env python3
# PURPOSE: Operator script that runs fee consistency for honeycomb.
"""THE FEE CONSISTENCY CHECK — does the money record agree with itself?

Two rules, both read-only:

    1. an intent in a sent or filled state has at least one fee row
    2. every fee row points at a real transaction: 0x and 64 hex characters

An intent is a trade in `chain_trade_intents`. Its cost is a row in
`fee_ledger` with the same `trade_hash`. An intent that was sent or filled and
has no fee row is a spent trade with no record of what it spent, and the
profit built on it is a guess.

    python3 scripts/fee_consistency.py                     read the live tables
    python3 scripts/fee_consistency.py --fixture rows.json read a recorded pair
    python3 scripts/fee_consistency.py --json               machine output

Exit codes:

    0   no findings
    1   at least one finding
    2   the rows could not be read at all

The fixture is `{"intents": [...], "fees": [...]}`. Nothing here writes,
signs, sends, or calls a contract. Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TX_RE = re.compile(r"^0x[0-9a-f]{64}$")

# The two states that mean the trade left the head and touched the chain.
SENT_STATES = ("sent", "filled")

INTENTS = "chain_trade_intents"
FEES = "fee_ledger"


def _text(row: Dict[str, Any], name: str) -> str:
    value = row.get(name)
    return str(value if value is not None else "").strip()


def check(intents: List[Dict[str, Any]],
          fees: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """The two rules. A finding is a failure, not a warning."""
    findings: List[Dict[str, str]] = []

    by_trade: Dict[str, int] = {}
    for fee in fees:
        if not isinstance(fee, dict):
            continue
        key = _text(fee, "trade_hash").lower()
        if key:
            by_trade[key] = by_trade.get(key, 0) + 1

    for intent in intents:
        if not isinstance(intent, dict):
            continue
        state = _text(intent, "state").lower()
        if state not in SENT_STATES:
            continue
        digest = _text(intent, "trade_hash").lower()
        if by_trade.get(digest, 0) == 0:
            findings.append({
                "code": "intent_without_fee",
                "target": digest or "(no trade_hash)",
                "why": "the intent is {} and no fee_ledger row names it".format(state),
            })

    for fee in fees:
        if not isinstance(fee, dict):
            findings.append({"code": "bad_fee_row", "target": "?",
                             "why": "a fee row is not an object"})
            continue
        tx = _text(fee, "tx_hash").lower()
        if not TX_RE.match(tx):
            findings.append({
                "code": "bad_tx_hash",
                "target": tx or "(none)",
                "why": "a fee row must point at 0x and 64 hex characters",
            })

    return findings


def rows_from(transport: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Read both tables through the store's transport. Read only.

    The order column is named per table: `chain_trade_intents` has no `id` (its
    key is `trade_hash`), so a request ordered by `id` is a 400 from the API,
    not an empty table.
    """
    return (transport.select(INTENTS, order="trade_hash.asc"),
            transport.select(FEES, order="ts.asc"))


def rows_from_fixture(path: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    with open(path, "r", encoding="utf-8") as handle:
        body = json.load(handle)
    if not isinstance(body, dict):
        raise ValueError("the fixture needs an object with intents and fees")
    return list(body.get("intents") or []), list(body.get("fees") or [])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="the fee record against itself")
    parser.add_argument("--fixture", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.fixture:
        try:
            intents, fees = rows_from_fixture(args.fixture)
        except (OSError, ValueError) as error:
            print("FAILED fee_consistency: cannot read the fixture: {}".format(error))
            return 2
        source = args.fixture
    else:
        from honeycomb.council import StoreUnavailable, store_from_env

        try:
            intents, fees = rows_from(store_from_env().transport)
        except StoreUnavailable as error:
            print("FAILED fee_consistency: cannot read the tables: {}".format(error))
            print("FAILED: this gate cannot run here, and it is not a pass.")
            return 2
        source = "the live project"

    findings = check(intents, fees)
    if args.json:
        print(json.dumps({"source": source, "intents": len(intents),
                          "fees": len(fees), "findings": findings}, indent=2))
    else:
        sent = sum(1 for row in intents
                   if isinstance(row, dict)
                   and _text(row, "state").lower() in SENT_STATES)
        print("{}: {} intent(s), {} sent or filled, {} fee row(s)".format(
            source, len(intents), sent, len(fees)))
        for finding in findings:
            print("FAIL {:<20} {:<70} {}".format(
                finding["code"], finding["target"][:70], finding["why"]))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
