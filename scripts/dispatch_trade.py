#!/usr/bin/env python3
"""THE DISPATCH — the first gap in the chain, closed in code.

    hunter proposes  ->  council votes  ->  VP releases  ->  executor signs

This file is the caller between the council and VP. Q-034 named it as missing:
"a caller that reads a passed proposal and calls may_execute with its hash".

    python3 scripts/dispatch_trade.py --proposals /tmp/proposals.json \\
        --trades /tmp/trades.json --db dispatch.db

What it does, per proposal:

    1. reads the trade proposals that are open or passed
    2. asks VP, class mainnet, with the proposal hash and the executor cell
    3. writes one `dispatch` row: proposal id, trade hash, gate code, allowed, time

What it refuses, and each refusal is a named code:

    chain_not_enabled   the chain is not in --chains
    no_trade_record     no recorded amount, route and price to check the hash against
    no_price            the price source gave nothing, so nothing is assumed
    price_unverified    one of the two price sources failed, or the two disagree
                        by more than the bound in honeycomb/prices.py
    no_fee_estimate     the trade carries no recorded fee, so the cost is unknown;
                        a fee of NaN or infinity is no fee (R-COR-5)
    price_moved         the hash at today's price is not the hash that was voted on
    too_old             passed, but closed longer ago than the window
    not_passed          the gate says the vote did not pass
    fee_write_failed    the fee row the trade carries was refused by the fee door

The gate row goes to public.trade_dispatch through its own door
(`trade_dispatch_write`), as docs/CONTRACT.md 248 says. When a live store is
used, that row is the only record: the local sqlite table is the offline path,
for `--proposals`, and it is not written when the ledger is.

The fee is a gate input, not part of the trade hash. The hash says which
trade was voted on: chain, target, amount, route and price. The fee says what
the trade costs today. If the fee is not recorded, the cost is unknown, and an
unknown cost is a refusal, never a zero.

It sends nothing. It signs nothing. It holds no key. The executor is a
separate piece and it is not this file.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import inspect
import json
import math
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honeycomb.cell_log import CellLog, SqliteBackend  # noqa: E402
from honeycomb.council import (Council, MemoryStore, StoreUnavailable,  # noqa: E402
                               store_from_env, tokens_from_env)
from honeycomb.fees import FeeRefused, record_from_env  # noqa: E402
from honeycomb.hunt import trade_hash  # noqa: E402
from honeycomb.prices import PriceRefused, two_source_price  # noqa: E402
from honeycomb.vp import VP  # noqa: E402

CELL = "CELL VP"
DISPATCH_RPC = "trade_dispatch_write"

SCHEMA = """
CREATE TABLE IF NOT EXISTS dispatch (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id  INTEGER NOT NULL,
    trade_hash   TEXT    NOT NULL,
    gate_code    TEXT    NOT NULL,
    allowed      INTEGER NOT NULL,
    chain        TEXT    NOT NULL DEFAULT '',
    target       TEXT    NOT NULL DEFAULT '',
    at           TEXT    NOT NULL
);
CREATE TRIGGER IF NOT EXISTS dispatch_no_update BEFORE UPDATE ON dispatch
BEGIN SELECT RAISE(ABORT, 'dispatch is append only'); END;
CREATE TRIGGER IF NOT EXISTS dispatch_no_delete BEFORE DELETE ON dispatch
BEGIN SELECT RAISE(ABORT, 'dispatch is append only'); END;
"""


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_row(db: str, row: Dict[str, Any]) -> int:
    with sqlite3.connect(db, timeout=10.0) as conn:
        conn.executescript(SCHEMA)
        cursor = conn.execute(
            "INSERT INTO dispatch (proposal_id, trade_hash, gate_code, allowed, chain,"
            " target, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["proposal_id"], row["trade_hash"], row["gate_code"],
             1 if row["allowed"] else 0, row.get("chain", ""), row.get("target", ""),
             row["at"]))
        return int(cursor.lastrowid)


def write_ledger(store: Any, row: Dict[str, Any],
                 tokens: Optional[Dict[str, str]] = None,
                 cell: str = CELL) -> Dict[str, Any]:
    """Write the gate row to public.trade_dispatch through its door.

    Returns {"ok": bool, "code": str}. It never raises, it never falls back to
    the local table, and it never reports a row it did not write.
    """
    transport = getattr(store, "transport", None)
    if transport is None:
        return {"ok": False, "code": "no_transport"}
    token = (tokens or {}).get(cell)
    if not token:
        return {"ok": False, "code": "no_token"}
    try:
        answer = transport.rpc(DISPATCH_RPC, {
            "p_cell": cell,
            "p_token": token,
            "p_row": {
                "proposal_id": int(row["proposal_id"]),
                "trade_hash": str(row["trade_hash"]),
                "gate_code": str(row["gate_code"]),
                "source_project": "honeycomb",
            },
        })
    except StoreUnavailable as error:
        return {"ok": False, "code": error.code}
    except Exception:  # noqa: BLE001 - any failure is the same failure
        return {"ok": False, "code": "dispatch_write_failed"}
    if not isinstance(answer, dict) or not answer.get("ok"):
        return {"ok": False,
                "code": str((answer or {}).get("code") or "dispatch_write_failed")}
    return {"ok": True, "code": "ok", "id": answer.get("id")}


def record_fee(row: Any,
               writer: Optional[Callable[[Dict[str, Any]], Any]] = None) -> Dict[str, Any]:
    """Write one fee row through the fee door. Returns {"ok", "code"}.

    This is the one call site of honeycomb.fees in this repo. A refusal is a
    named code, never a quiet skip: a trade whose cost was not recorded must not
    look released.
    """
    if not isinstance(row, dict):
        return {"ok": False, "code": "bad_fee_row"}
    if writer is None:
        writer = record_from_env
    try:
        answer = writer(row)
    except FeeRefused as error:
        return {"ok": False, "code": error.code}
    except StoreUnavailable as error:
        return {"ok": False, "code": error.code}
    except Exception:  # noqa: BLE001 - any failure is the same failure
        return {"ok": False, "code": "fee_write_failed"}
    if not isinstance(answer, dict) or not answer.get("ok"):
        return {"ok": False,
                "code": str((answer or {}).get("code") or "fee_write_failed")}
    return {"ok": True, "code": "ok", "inserted": answer.get("inserted")}


def build_vp(council: Council, log: CellLog) -> VP:
    """Give VP what its constructor asks for, by name, and nothing else."""
    wanted = {"council": council, "log": log, "store": council.store}
    names = inspect.signature(VP.__init__).parameters
    return VP(**{key: value for key, value in wanted.items() if key in names})


def decide(proposal: Dict[str, Any], trade: Optional[Dict[str, Any]],
           vp: VP, price: Optional[float], chains: List[str],
           window_minutes: int, hashes: Dict[str, Any]) -> Dict[str, Any]:
    """Refuse with a named code, or ask VP for a mainnet yes.

    In order: chain_not_enabled, no_trade_record, no_price (missing or not a
    finite number), no_fee_estimate (missing, not a finite number, or <= 0),
    no_trade_record (amount or route missing, or amount not finite),
    price_moved, too_old; then VP decides. NaN and infinity never pass a
    numeric check here (R-COR-5).
    """
    target = str(proposal.get("target_contract") or "")
    chain = str(proposal.get("target_chain") or "").lower()
    digest = str(proposal.get("change_hash") or "")

    if chain not in chains:
        return {"gate_code": "chain_not_enabled", "allowed": False}
    if not trade:
        return {"gate_code": "no_trade_record", "allowed": False}
    try:
        price_ok = price is not None and math.isfinite(float(price))
    except (TypeError, ValueError):
        price_ok = False
    if not price_ok:
        return {"gate_code": "no_price", "allowed": False}
    fee = trade.get("fee_usd")
    try:
        fee_value = float(fee)
    except (TypeError, ValueError):
        return {"gate_code": "no_fee_estimate", "allowed": False}
    if not math.isfinite(fee_value) or fee_value <= 0:
        return {"gate_code": "no_fee_estimate", "allowed": False}
    # A row without its amount or its route is not a trade record. A missing
    # key is a refusal with a name, never a KeyError on the way to the hash.
    amount = trade.get("amount_usd")
    route = str(trade.get("route") or "").strip()
    if amount is None or str(amount).strip() == "" or not route:
        return {"gate_code": "no_trade_record", "allowed": False}
    try:
        amount_usd = float(amount)
    except (TypeError, ValueError):
        return {"gate_code": "no_trade_record", "allowed": False}
    if not math.isfinite(amount_usd):
        return {"gate_code": "no_trade_record", "allowed": False}
    moved = trade_hash(chain, target, amount_usd, route, price)
    if moved != digest:
        return {"gate_code": "price_moved", "allowed": False}
    if proposal.get("state") == "passed" and proposal.get("closed_at"):
        closed = datetime.strptime(proposal["closed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - closed > timedelta(minutes=window_minutes):
            return {"gate_code": "too_old", "allowed": False}

    outcome = vp.decide({
        "class": "mainnet", "kind": "trade", "target": target, "hash": digest,
        "reason": "dispatch: {}".format(proposal.get("title", "")),
        "executor": "CELL BASE-EXEC", "chain": chain,
    })
    return {"gate_code": outcome.code, "allowed": bool(outcome.allowed)}


def main(argv: argparse.Namespace) -> int:
    # The real rows, with the database's own ids. A JSON file is only used when
    # a caller asks for it by name, and it is not the live path.
    if argv.proposals:
        store = MemoryStore()
        with open(argv.proposals, "r", encoding="utf-8") as handle:
            rows = json.load(handle)
        for row in rows:
            store.append_proposal({key: value for key, value in row.items()
                                   if key not in ("id", "prev_hash", "row_hash")})
    else:
        try:
            store = store_from_env()
        except StoreUnavailable as error:
            print("FAIL {} cannot read council_proposals: {}".format(error.code, error.detail))
            return 2

    council = Council(store=store, cells=tuple(argv.cells))
    log = CellLog(CELL, backend=SqliteBackend(argv.log_db))
    vp = build_vp(council, log)

    trades: Dict[str, Any] = {}
    if argv.trades and os.path.exists(argv.trades):
        with open(argv.trades, "r", encoding="utf-8") as handle:
            trades = {str(key): value for key, value in json.load(handle).items()}

    chains = [part.strip().lower() for part in argv.chains.split(",") if part.strip()]
    tokens = tokens_from_env()
    live = hasattr(store, "transport")
    seen = 0
    ledger_failed = 0
    fee_failed = 0
    for proposal in store.proposals():
        if proposal.get("kind") != "trade":
            continue
        if proposal.get("state") not in ("open", "passed"):
            continue
        seen += 1
        target = str(proposal.get("target_contract") or "")
        chain_name = str(proposal.get("target_chain") or "base")
        trade_row = trades.get(str(proposal["id"]))
        answer = None

        if chain_name.lower() not in chains:
            answer = {"gate_code": "chain_not_enabled", "allowed": False}
        else:
            # Two independent sources, or no price at all. A price one source
            # could not confirm is not a price, and the reads are kept.
            price = None
            try:
                quote = two_source_price(target, chain_name, timeout=argv.timeout)
                price = quote["price"]
                # Fresh or cached, and how old. A cached price is never logged
                # as a fresh one.
                log.log("price ok: {} from {} ({} bps, {})".format(
                            price, quote["verified_by"], quote["spread_bps"],
                            "fresh" if all(quote["fresh"]) else "cached"),
                        level="info", kind="trade", rule_id="dispatch.price",
                        context={"price": price,
                                 "sources": quote["sources"],
                                 "verified_by": quote["verified_by"],
                                 "spread_bps": quote["spread_bps"],
                                 "bound_bps": quote["bound_bps"],
                                 "fresh": quote["fresh"],
                                 "used": quote["used"],
                                 "failed": quote["failed"],
                                 "at": quote["at"]})
            except PriceRefused as error:
                print("FAIL {} no verified price: {} {}".format(
                    proposal["id"], error.code, error.detail))
                log.log("price refused: " + error.code, level="warn", kind="trade",
                        rule_id="dispatch.price", context=error.context)
                answer = {"gate_code": "price_unverified", "allowed": False}
            if answer is None:
                answer = decide(proposal, trade_row, vp, price, chains,
                                int(argv.window), {})

        # The cost the trade carries, written through the fee door. A refused
        # fee row turns the release into a refusal: a trade whose cost was not
        # recorded must not leave a row that looks successful.
        if answer["allowed"] and isinstance(trade_row, dict) and "fee_row" in trade_row:
            written_fee = record_fee(trade_row.get("fee_row"))
            if not written_fee["ok"]:
                print("FAIL {} fee not written: {}".format(
                    proposal["id"], written_fee["code"]))
                answer = {"gate_code": "fee_write_failed", "allowed": False}
                fee_failed += 1

        row = {"proposal_id": proposal["id"],
               "trade_hash": proposal.get("change_hash", ""),
               "gate_code": answer["gate_code"], "allowed": answer["allowed"],
               "chain": proposal.get("target_chain", ""), "target": target,
               "at": now_iso()}

        if live:
            # The ledger row, through its door. No fallback: a gate row the
            # ledger did not take is a failure and the exit code says so.
            recorded = write_ledger(store, row, tokens)
            if not recorded["ok"]:
                print("FAIL {} trade_dispatch not written: {}".format(
                    proposal["id"], recorded["code"]))
                ledger_failed += 1
        else:
            write_row(argv.db, row)
        print("{:<4} {:<20} allowed={} {}".format(
            proposal["id"], answer["gate_code"], answer["allowed"],
            target[:12]))

    where = "public.trade_dispatch" if live else argv.db
    print("{} proposal(s) read, dispatch rows to {} ({} ledger failure(s), "
          "{} fee failure(s))".format(seen, where, ledger_failed, fee_failed))
    return 1 if (ledger_failed or fee_failed) else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="hand a passed trade to VP, and stop there")
    parser.add_argument("--proposals", default="")
    parser.add_argument("--trades", default="")
    parser.add_argument("--db", default="dispatch.db",
                        help="the local append-only table, used only for --proposals")
    parser.add_argument("--log-db", default="vault_store.db")
    parser.add_argument("--chains", default="base")
    parser.add_argument("--cells", nargs="*", default=["CELL VP", "CELL SUPABASE",
                                                       "CELL GATEWAY", "CELL MAINT",
                                                       "CELL COMPLIANCE"])
    parser.add_argument("--window", type=int, default=15)
    parser.add_argument("--timeout", type=float, default=20.0)
    sys.exit(main(parser.parse_args()))
