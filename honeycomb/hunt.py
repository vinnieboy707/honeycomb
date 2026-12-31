#!/usr/bin/env python3
# PURPOSE: CELL BASE-HUNT — the hunter. It proposes. It never acts.
"""CELL BASE-HUNT — the hunter. It proposes. It never acts.

What it may do:

    candidates(chain, window, limit)  the search answer, filtered by named rules
    screen(candidate, position)       the cost of the move, and the break even
    propose(candidate, position, ...) a trade proposal, open, with its exact hash

What it may never do:

    sign        no key, no signer, no wallet
    send        no transaction, no approval, no swap
    vote        the hunter is not a voter and never casts one
    close       it cannot close its own proposal

Every refusal is a rule with a name, and every refusal is written to
`cell_log` so the maintenance cell can count which rule fires most:

    not_deepest_pool    the pool the price came from is not the deepest one
    wrong_base_token    the pool prices another token as its base
    thin_liquidity      the deepest pool holds less than the floor
    thin_volume         less than the floor traded in the window
    window_has_holes    the candle series is missing an hour
    source_unavailable  the host refused or timed out, and nothing is assumed

The price source is the same one `honeycomb/rotate.py` already names:

    GET https://api.dexscreener.com/latest/dex/search?q=<query>
        pairs[].chainId, .pairAddress, .baseToken.address, .priceUsd,
        .liquidity.usd, .volume.h24, .priceChange.h24
    GET https://api.geckoterminal.com/api/v2/networks/<chain>/tokens/<address>/pools
        data[].attributes.address, .reserve_in_usd, .name,
        relationships.base_token.data.id
    GET .../networks/<chain>/pools/<pool>/ohlcv/hour?aggregate=1&limit=<n>
        data.attributes.ohlcv_list rows [ts, open, high, low, close, volume]

Slippage is never a default. It comes from measured pool depth or it is not
given at all. The same for the fee and the gas: a missing number stops the
answer with a code that names it.

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from honeycomb.cell_log import CellLog, SqliteBackend
from honeycomb.council import (Council, CouncilRefused, StoreUnavailable,
                               store_from_env, tokens_from_env)
from honeycomb.rotate import Dexscreener, GeckoTerminal, Position, SourceError

__all__ = [
    "CELL",
    "RULES",
    "Candidate",
    "ScreenRefused",
    "Hunter",
    "trade_hash",
]

CELL = "CELL BASE-HUNT"

RULES = (
    "not_deepest_pool",
    "wrong_base_token",
    "thin_liquidity",
    "thin_volume",
    "window_has_holes",
    "source_unavailable",
)


@dataclass
class Candidate:
    token: str
    address: str
    chain: str
    pool: str
    pool_name: str
    price: float
    liquidity_usd: float
    volume_usd: float
    change_pct: float
    candles: int
    hours: int

    def as_row(self) -> Dict[str, Any]:
        return {
            "token": self.token, "address": self.address, "chain": self.chain,
            "pool": self.pool, "pool_name": self.pool_name, "price": self.price,
            "liquidity_usd": self.liquidity_usd, "volume_usd": self.volume_usd,
            "change_pct": self.change_pct, "candles": self.candles, "hours": self.hours,
        }


class ScreenRefused(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__("screen refused: {} {}".format(code, detail).strip())


def trade_hash(chain: str, target: str, amount_usd: float, route: str,
               price: float) -> str:
    """The exact trade, in one hash. Change the amount and the hash changes."""
    material = {
        "chain": str(chain).lower(),
        "target": str(target).lower(),
        "amount_usd": round(float(amount_usd), 6),
        "route": str(route),
        "price_at_decision": float(price),
        "kind": "trade",
    }
    text = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Hunter:
    """Proposes only. Every no is a rule and a log row."""

    def __init__(self, prices: Optional[Any] = None, history_source: Optional[Any] = None,
                 log: Optional[CellLog] = None, chain: str = "base",
                 candles: Optional[Any] = None) -> None:
        from honeycomb.candles import Candles
        from honeycomb.pace import Pacer
        shared = Pacer()
        self.prices = prices or Dexscreener(pacer=shared)
        self.history_source = history_source or GeckoTerminal(pacer=shared)
        # the primary candle series is built here, from Swap logs on the chain
        self.candles = candles or Candles(pacer=shared)
        self.log = log or CellLog(CELL, backend=SqliteBackend())
        self.chain = chain

    # -- internals ------------------------------------------------------
    def _refuse(self, code: str, address: str, token: str = "", detail: str = "") -> Dict[str, Any]:
        if code not in RULES:
            raise ValueError("unknown rule " + str(code))
        self.log.log(
            "candidate refused: " + code,
            kind="log", chain=self.chain, component="hunter", rule_id=code,
            context={"address": address, "token": token, "detail": detail[:200]},
        )
        return {"ok": False, "rule": code, "address": address, "token": token,
                "detail": detail}

    def candidates(self, chain: Optional[str] = None, window: str = "h24",
                   limit: int = 10, min_liquidity: float = 100_000.0,
                   min_volume: float = 250_000.0, hours: int = 24,
                   query: str = "USDC base") -> Dict[str, Any]:
        """The real candidates, and the rule that refused each of the others."""
        net = (chain or self.chain).lower()
        try:
            answer = self.prices.gainers(net, window, max(int(limit) * 3, 12), query,
                                        min_liquidity=0.0)
        except SourceError as error:
            return {"ok": False, "code": "source_unavailable", "detail": str(error)[:200]}

        accepted: List[Dict[str, Any]] = []
        refused: List[Dict[str, Any]] = []
        for row in answer.get("rows") or []:
            if len(accepted) >= int(limit):
                break
            address, token = row["address"], row["symbol"]
            # the cheap tests first: both numbers come with the search answer,
            # so a token that fails here never costs a pool call
            if float(row.get("liquidity_usd") or 0) < float(min_liquidity):
                refused.append(self._refuse(
                    "thin_liquidity", address, token,
                    "search liquidity {:,.0f} under floor {:,.0f}".format(
                        float(row.get("liquidity_usd") or 0), float(min_liquidity))))
                continue
            if float(row.get("volume_usd") or 0) < float(min_volume):
                refused.append(self._refuse(
                    "thin_volume", address, token,
                    "volume {:,.0f} under floor {:,.0f}".format(
                        float(row.get("volume_usd") or 0), float(min_volume))))
                continue
            try:
                pools = self.history_source.pools(address, net)
            except SourceError as error:
                refused.append(self._refuse("source_unavailable", address, token, str(error)))
                continue
            deepest = pools[0]
            if deepest["address"].lower() != str(row.get("pair", "")).lower():
                refused.append(self._refuse(
                    "not_deepest_pool", address, token,
                    "listed pair {} is not the deepest pool {}".format(
                        row.get("pair", ""), deepest["address"])))
                continue
            base = deepest.get("base_address", "")
            if base and base.lower() != address.lower():
                refused.append(self._refuse("wrong_base_token", address, token,
                                             "pool base is " + base))
                continue
            if float(deepest.get("reserve_usd") or 0) < float(min_liquidity):
                refused.append(self._refuse(
                    "thin_liquidity", address, token,
                    "reserve {:,.0f} under floor {:,.0f}".format(
                        float(deepest.get("reserve_usd") or 0), float(min_liquidity))))
                continue
            mine = None
            try:
                mine = self.candles.build_for(net, deepest["address"], address, int(hours))
            except Exception as error:                     # RPC said no
                mine = {"ok": False, "code": "rpc", "detail": str(error)[:120]}
            hours_used = 0
            if mine.get("ok"):
                filled = [b for b in mine["series"] if not b["empty"]]
                hours_used = len(filled)
                series = {"count": mine["count"], "asked": mine["asked"],
                          "missing": mine["missing"], "gaps": mine["gaps"]}
                # like for like: only the last 24 hours, and only if there are 24
                last24 = [b for b in mine["series"] if not b["empty"]][-24:]
                ours_usd = sum(b["volume_usd"] for b in last24) if len(last24) >= 24 else 0.0
            else:
                ours_usd = 0.0
                # the outside source is a cross-check now, never the reason to refuse
                try:
                    series = self.history_source.history(address, net, int(hours))
                except SourceError:
                    refused.append(self._refuse(
                        "source_unavailable", address, token,
                        "own candles: {} and the cross-check did not answer".format(
                            mine.get("code", "unknown"))))
                    continue
            if ours_usd and ours_usd < float(min_volume):
                refused.append(self._refuse(
                    "thin_volume", address, token,
                    "own candles: {:,.0f} USD over {} hours".format(ours_usd, int(hours))))
                continue
            if series["missing"] or series["gaps"]:
                refused.append(self._refuse(
                    "window_has_holes", address, token,
                    "{} of {} hours missing".format(series["missing"], series["asked"])))
                continue
            if not hours_used:
                hours_used = int(series.get("count") or 0)
            accepted.append(Candidate(
                token=token, address=address, chain=net, pool=deepest["address"],
                pool_name=deepest.get("name", ""), price=float(row["price_usd"]),
                liquidity_usd=float(deepest.get("reserve_usd") or 0),
                volume_usd=float(row.get("volume_usd") or 0),
                change_pct=float(row.get("change_pct") or 0),
                candles=series["count"], hours=hours_used).as_row())

        return {"ok": True, "chain": net, "window": window, "hours": int(hours),
                "at": answer.get("at", ""), "source": answer.get("source", ""),
                "floors": {"liquidity_usd": float(min_liquidity), "volume_usd": float(min_volume)},
                "accepted": accepted, "refused": refused,
                "counts": {rule: sum(1 for r in refused if r["rule"] == rule) for rule in RULES}}

    # -- one candidate, one question ------------------------------------
    def screen(self, candidate: Dict[str, Any], position: Position,
               amount_usd: float, fee_bps: Optional[float] = None,
               gas_usd: Optional[float] = None) -> Dict[str, Any]:
        """Cost of the move and the price that returns it. No default numbers."""
        price = float(candidate.get("price") or 0)
        liquidity = float(candidate.get("liquidity_usd") or 0)
        if price <= 0:
            raise ScreenRefused("no_price", str(candidate.get("address", "")))
        if liquidity <= 0:
            raise ScreenRefused("cannot_estimate_slippage", str(candidate.get("address", "")))
        if fee_bps is None:
            raise ScreenRefused("unknown_fee", "pass the pool fee in bps, never a default")
        if gas_usd is None:
            raise ScreenRefused("unknown_gas", "pass the real gas cost, never a default")

        # x*y=k on one side: a trade of size a against depth L moves the price by
        # roughly a / (L + a). Stated here so the number can be checked by hand.
        amount = float(amount_usd)
        slippage_pct = amount / (liquidity + amount) * 100.0
        slippage_usd = amount * slippage_pct / 100.0
        fee_usd = amount * float(fee_bps) / 10000.0
        total_cost = fee_usd + slippage_usd + float(gas_usd)
        if total_cost >= amount:
            raise ScreenRefused("cost_exceeds_amount", "{:.2f} of {:.2f}".format(total_cost, amount))
        break_even_price = price / (1.0 - total_cost / amount)

        return {
            "ok": True,
            "token": candidate.get("token", ""),
            "address": candidate.get("address", ""),
            "chain": candidate.get("chain", ""),
            "price_now": price,
            "amount_usd": amount,
            "fee_bps": float(fee_bps),
            "fee_usd": fee_usd,
            "slippage_pct": slippage_pct,
            "slippage_usd": slippage_usd,
            "gas_usd": float(gas_usd),
            "total_cost_usd": total_cost,
            "total_cost_pct": total_cost / amount * 100.0,
            "break_even_price": break_even_price,
            "rise_needed_pct": (break_even_price / price - 1.0) * 100.0,
            "liquidity_usd": liquidity,
            "series_candles": int(candidate.get("candles") or 0),
        }

    # -- the proposal ---------------------------------------------------
    def propose(self, candidate: Dict[str, Any], position: Position, reason: str,
                council: Optional[Council] = None, amount_usd: Optional[float] = None,
                route: str = "", opened_by: str = "CELL BASE-EXEC") -> Dict[str, Any]:
        """Open a trade proposal. The hunter does not vote and cannot close it."""
        amount = float(amount_usd if amount_usd is not None else (position.fiat_in or 0))
        price = float(candidate.get("price") or 0)
        if price <= 0:
            raise ScreenRefused("no_price", str(candidate.get("address", "")))
        if amount <= 0:
            raise ScreenRefused("no_amount", "the amount to move is unknown")
        clean_route = route or "{}>{}".format(position.token or "USD", candidate.get("token", ""))
        digest = trade_hash(candidate.get("chain", ""), candidate.get("address", ""),
                            amount, clean_route, price)
        detail = ("hunter {} proposes. target {} {} at {}, amount {:.2f} USD, route {}, "
                  "reason: {}").format(self.log.source_cell, candidate.get("token", ""),
                                       candidate.get("address", ""), price, amount,
                                       clean_route, reason)
        if council is None:
            try:
                council = Council(store=store_from_env(tokens=tokens_from_env()))
            except StoreUnavailable as error:
                return {"ok": False, "code": error.code, "detail": error.detail,
                        "trade_hash": digest, "opened_by": opened_by}
        try:
            row = council.open_proposal(
                kind="trade", title="rotate into " + str(candidate.get("token", "?")),
                requested_by=opened_by, change_hash=digest, detail=detail[:500],
                target_cell=opened_by, target_chain=str(candidate.get("chain", "")).lower(),
                target_contract=str(candidate.get("address", "")).lower())
        except CouncilRefused as refused:
            return {"ok": False, "code": refused.code, "detail": refused.detail,
                    "trade_hash": digest, "opened_by": opened_by}
        trade_row = {"trade_hash": digest, "chain": str(candidate.get("chain", "")).lower(),
                     "target": str(candidate.get("address", "")).lower(),
                     "amount_usd": amount, "route": clean_route,
                     "price_at_proposal": price,
                     "candle_ts": candidate.get("candle_ts") or None,
                     "state": "proposed"}
        written = None
        transport = getattr(council.store, "transport", None)
        if transport is not None and hasattr(transport, "insert"):
            try:
                transport.insert("chain_trades", trade_row)
                written = True
            except StoreUnavailable as error:
                written = error.code
        return {"ok": True, "proposal": row, "trade_hash": digest, "chain_trade": written,
                "target": candidate.get("address", ""), "amount_usd": amount,
                "route": clean_route, "price_at_decision": price,
                "hunter": self.log.source_cell, "state": row.get("state")}
