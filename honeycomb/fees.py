"""CELL FEE — the writer for the money that a trade spent.

The door is `public.fee_ledger_write(jsonb)`, from
`supabase/sql/fee_ledger_door.sql`. It is service role only, so this module
talks to it through the same store the rest of the head uses. There is no
token here on purpose: a token belongs to the external relay, and the executor
is not the relay.

This module repeats the door's checks before the call. A bad row never goes on
the wire, and the reason comes back as a name, not as a database error.

What it refuses, and each one is the door's own code:

    not_service_role   the caller is not the service key
    missing_tx_hash    no transaction to tie the cost to
    bad_tx_hash        not 0x and 64 hex characters
    missing_kind       no kind of cost
    bad_kind           a kind the table's check does not allow
    missing_amount     no native amount
    bad_amount         the amount is not a number
    negative_amount    a fee cannot be a refund
    missing_symbol     no native symbol, so the amount means nothing
    bad_project        not one of the four projects
    bad_chain          no chain

A retry is safe: the table holds one row per (tx_hash, kind), and the door
answers `{"ok": true, "inserted": false}` the second time.

Standard library only. No signing, no sending, no transaction.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import math
import os
import re
from typing import Any, Dict, Optional, Tuple

__all__ = [
    "FEE_KINDS",
    "PROJECTS",
    "TX_RE",
    "FeeRefused",
    "validate",
    "record",
    "record_from_env",
    "money_moved",
]

# The table's own check, copied so the refusal names the problem.
FEE_KINDS = (
    "gas",
    "swap_fee",
    "flash_loan_fee",
    "bridge_fee",
    "withdrawal_fee",
    "slippage",
    "other",
)

PROJECTS = ("chronos", "block_recovery", "honeycomb", "relay")
TX_RE = re.compile(r"^0x[0-9a-f]{64}$")
DOOR = "fee_ledger_write"


class FeeRefused(RuntimeError):
    """A rule said no. The message holds a code, never a value."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__("fee refused: code={}{}".format(
            code, " detail=" + detail if detail else ""))


def _text(row: Dict[str, Any], name: str, default: str = "") -> str:
    value = row.get(name)
    return str(value if value is not None else default).strip()


def validate(row: Dict[str, Any]) -> Dict[str, Any]:
    """Return the row as the door wants it, or raise FeeRefused with a code.

    `native_amount` must be a finite number >= 0: NaN and +/-infinity are
    `bad_amount` (R-COR-5), because float() reads them but no one paid them.
    `usd_at_time`, when given, must be a finite number too, else `bad_usd`.
    """
    tx = _text(row, "tx_hash").lower()
    if not tx:
        raise FeeRefused("missing_tx_hash", "a fee needs the transaction it paid for")
    if not TX_RE.match(tx):
        raise FeeRefused("bad_tx_hash", "0x and 64 lowercase hex characters")

    kind = _text(row, "kind").lower()
    if not kind:
        raise FeeRefused("missing_kind", "gas, a fee, slippage or other")
    if kind not in FEE_KINDS:
        raise FeeRefused("bad_kind", ", ".join(FEE_KINDS))

    raw = row.get("native_amount")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise FeeRefused("missing_amount", "an unknown cost is not zero")
    try:
        amount = float(raw)
    except (TypeError, ValueError):
        raise FeeRefused("bad_amount", "a number") from None
    if not math.isfinite(amount):
        raise FeeRefused("bad_amount", "a finite number, not NaN or infinity")
    if amount < 0:
        raise FeeRefused("negative_amount", "a fee cannot be a refund")

    symbol = _text(row, "native_symbol")
    if not symbol:
        raise FeeRefused("missing_symbol", "ETH, MATIC, SOL ...")

    project = _text(row, "project", "block_recovery").lower() or "block_recovery"
    if project not in PROJECTS:
        raise FeeRefused("bad_project", ", ".join(PROJECTS))

    chain = _text(row, "chain", "base").lower()
    if not chain:
        raise FeeRefused("bad_chain", "base today")

    clean: Dict[str, Any] = {
        "project": project,
        "chain": chain,
        "kind": kind,
        "tx_hash": tx,
        "native_amount": str(amount),
        "native_symbol": symbol,
    }
    usd = row.get("usd_at_time")
    if usd is not None and str(usd).strip() != "":
        try:
            usd_value = float(usd)
        except (TypeError, ValueError):
            raise FeeRefused("bad_usd", "a number") from None
        if not math.isfinite(usd_value):
            raise FeeRefused("bad_usd", "a finite number, not NaN or infinity")
    for name in ("trade_hash", "usd_at_time", "price_source", "tax_year"):
        value = row.get(name)
        if value is not None and str(value).strip() != "":
            clean[name] = value
    if row.get("deductible") is not None:
        clean["deductible"] = bool(row["deductible"])
    if isinstance(row.get("detail"), dict):
        clean["detail"] = row["detail"]
    return clean


def money_moved(intent: Any, fees: Any) -> Dict[str, Any]:
    """Did money move? Yes only for a `sent` intent with a fee row that names it.

    R2 names three kinds of real news and one answer that needs both halves: a
    sent intent plus a fee_ledger row is yes, and anything else is no. A row
    that cannot be read is refused, never counted as no.
    """
    if not isinstance(intent, dict):
        raise FeeRefused("bad_intent", "an intent row is needed")
    state = str(intent.get("state") or "").strip().lower()
    digest = str(intent.get("trade_hash") or "").strip().lower()
    if not digest:
        raise FeeRefused("missing_trade_hash", "an intent needs the trade it names")
    if fees is None:
        raise FeeRefused("no_fee_rows", "the fee rows were not read")
    paired = [row for row in fees
              if isinstance(row, dict)
              and str(row.get("trade_hash") or "").strip().lower() == digest]
    answer = {"moved": False, "state": state, "trade_hash": digest,
              "fees": len(paired)}
    if state != "sent":
        answer["why"] = "the intent is {} and only sent with a fee row is yes".format(
            state or "(no state)")
        return answer
    if not paired:
        answer["why"] = "the intent is sent and no fee_ledger row names it"
        return answer
    answer["moved"] = True
    answer["why"] = "sent with {} fee row(s)".format(len(paired))
    return answer


def record(store: Any, row: Dict[str, Any]) -> Dict[str, Any]:
    """Write one fee through the door. Returns the door's answer, or raises."""
    clean = validate(row)
    answer = store.transport.rpc(DOOR, {"p_row": clean})
    if not isinstance(answer, dict):
        raise FeeRefused("bad_answer", "the door answered {!r}".format(type(answer)))
    if not answer.get("ok"):
        raise FeeRefused(str(answer.get("code") or "write_failed"),
                         "the door refused the row")
    return answer


def record_from_env(row: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """The same write, using the service key from the environment by name."""
    from honeycomb.council import store_from_env

    return record(store_from_env(env), row)


if __name__ == "__main__":  # pragma: no cover - a guard, not a command
    raise SystemExit("honeycomb.fees is a library: it writes no row by itself")
