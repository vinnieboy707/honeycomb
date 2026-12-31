# PURPOSE: CELL COUNCIL — the vote gate that stands between a bot and real money.
"""CELL COUNCIL — the vote gate that stands between a bot and real money.

Chenzo's rule:

    every trade needs a majority vote
    work is verified before it is implemented, by 75% of all the bots
    VP allows a real mainnet execution only with a majority vote

Four jobs:

    open_proposal(...)  one proposal, voter count frozen now
    vote(...)           one vote per cell, append only
    close(...)          the state is computed from the votes, never stored
                        from a caller
    verify()            walk the hash chain and name the first break
    may_execute(...)    the gate: yes only for a passed trade, same hash,
                        no veto, closed inside the window

Design rules:

    * Two thresholds. A code change needs ceil(0.75 * voter_count) yes
      votes. A trade needs more yes than half. Both numbers live in the
      row, computed once at open, so a new cell cannot swing a vote.
    * A no, an abstain and a missing vote are all "not yes". Nothing is
      inferred and nothing is rounded down.
    * One owner veto and one governance veto. Either blocks a passed
      proposal. A veto does not have to wait for the votes.
    * Votes never change. A mistake is fixed by a new proposal.
    * The hash chain is the audit. Each row hashes its own content plus
      the hash of the row before it. One edited row breaks the walk.

Standard library only. No network here: this module is the rule engine.
The Supabase tables and functions in supabase/sql/council_vote.sql hold
the same rules for every writer.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

__all__ = [
    "KINDS",
    "VOTES",
    "STATES",
    "EXECUTOR_CELLS",
    "KEY_NAMES",
    "URL_NAMES",
    "CouncilRefused",
    "Decision",
    "votes_needed",
    "canonical",
    "chain_material",
    "chain_hash",
    "MemoryStore",
    "Council",
]

# Supabase has used more than one name for the same key and the same URL.
# Every name is accepted, in this fixed order, so the choice is reproducible.
KEY_NAMES = ("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY")
URL_NAMES = ("SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL")

KINDS = ("code_change", "trade")
VOTES = ("yes", "no", "abstain")
STATES = ("open", "passed", "blocked", "vetoed", "expired")

# A trade may only be proposed by a cell that can sign on that chain.
EXECUTOR_CELLS = (
    "CELL BASE-EXEC",
    "CELL ARB-EXEC",
    "CELL SOL-EXEC",
)

CELL_RE = re.compile(r"^CELL [A-Z0-9][A-Z0-9 -]{0,47}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

DEFAULT_TTL_MINUTES = 60
DEFAULT_WINDOW_MINUTES = 15
SEP = "\x1f"

# The immutable part of a row, in one order. Python and SQL must agree on
# this order and on this separator, or the chain cannot be walked by both.
PROPOSAL_FIELDS = (
    "kind",
    "title",
    "detail",
    "requested_by",
    "target_cell",
    "target_chain",
    "target_path",
    "target_contract",
    "change_hash",
    "voter_count",
    "rule",
    "votes_needed",
    "closes_at",
    "ts",
)
VOTE_FIELDS = (
    "proposal_id",
    "cell",
    "vote",
    "reason",
    "ts",
)


class CouncilRefused(RuntimeError):
    """A rule said no. The message holds a code, never a value."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(
            "council refused: code={}{}".format(
                code, " detail=" + detail if detail else ""
            )
        )


@dataclass(frozen=True)
class Decision:
    """The answer of the gate. `allowed` is the only yes."""

    allowed: bool
    code: str
    proposal_id: Optional[int] = None
    voter_count: Optional[int] = None
    yes: Optional[int] = None


def canonical(value: Any) -> str:
    """One text form for any value, so two writers hash the same bytes."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return canonical(value)
    return str(value)


def chain_material(prev_hash: str, fields: Tuple[str, ...], row: Dict[str, Any]) -> str:
    parts = [prev_hash or "GENESIS"]
    parts.extend("{}={}".format(name, _text(row.get(name))) for name in fields)
    return "|".join(parts)


def chain_hash(prev_hash: str, fields: Tuple[str, ...], row: Dict[str, Any]) -> str:
    return hashlib.sha256(
        chain_material(prev_hash, fields, row).encode("utf-8")
    ).hexdigest()


def votes_needed(kind: str, voter_count: int) -> int:
    """The number of yes votes a proposal needs. Integer maths only.

    code_change: ceil(0.75 * n), written as (3n + 3) // 4
    trade:       more yes than half, written as n // 2 + 1
    """
    if kind not in KINDS:
        raise CouncilRefused("bad_kind", kind)
    count = int(voter_count)
    if count < 1:
        raise CouncilRefused("no_voters")
    if kind == "code_change":
        return (3 * count + 3) // 4
    return count // 2 + 1


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _cell(value: Any) -> str:
    cell = str(value or "").strip().upper()
    if not CELL_RE.match(cell):
        raise CouncilRefused("bad_cell", "a cell name looks like 'CELL BASE-HUNT'")
    return cell


class MemoryStore:
    """Rows in memory, same shape as the table. Used by the tests.

    A real deployment writes through supabase/sql/council_vote.sql. The
    chain is the same in both, so `verify()` reads the same answer.
    """

    def __init__(self) -> None:
        self._proposals: List[Dict[str, Any]] = []
        self._votes: List[Dict[str, Any]] = []

    # -- proposals -----------------------------------------------------
    def last_proposal_hash(self) -> str:
        return self._proposals[-1]["row_hash"] if self._proposals else "GENESIS"

    def append_proposal(self, row: Dict[str, Any]) -> Dict[str, Any]:
        stored = dict(row)
        stored["id"] = len(self._proposals) + 1
        stored["prev_hash"] = self.last_proposal_hash()
        stored["row_hash"] = chain_hash(stored["prev_hash"], PROPOSAL_FIELDS, stored)
        self._proposals.append(stored)
        return stored

    def proposals(self) -> List[Dict[str, Any]]:
        return [dict(row) for row in self._proposals]

    def get(self, proposal_id: int) -> Optional[Dict[str, Any]]:
        for row in self._proposals:
            if row["id"] == int(proposal_id):
                return dict(row)
        return None

    def set_state(
        self,
        proposal_id: int,
        state: str,
        veto_owner: Optional[str] = None,
        veto_governance: Optional[str] = None,
        closed_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        for row in self._proposals:
            if row["id"] == int(proposal_id):
                row["state"] = state
                row["veto_owner"] = veto_owner
                row["veto_governance"] = veto_governance
                row["closed_at"] = closed_at
                return dict(row)
        raise CouncilRefused("unknown_proposal", str(proposal_id))

    # -- votes ---------------------------------------------------------
    def last_vote_hash(self) -> str:
        return self._votes[-1]["row_hash"] if self._votes else "GENESIS"

    def append_vote(self, row: Dict[str, Any]) -> Dict[str, Any]:
        stored = dict(row)
        stored["id"] = len(self._votes) + 1
        stored["prev_hash"] = self.last_vote_hash()
        stored["row_hash"] = chain_hash(stored["prev_hash"], VOTE_FIELDS, stored)
        self._votes.append(stored)
        return stored

    def votes(self, proposal_id: Optional[int] = None) -> List[Dict[str, Any]]:
        rows = [dict(row) for row in self._votes]
        if proposal_id is None:
            return rows
        return [row for row in rows if row["proposal_id"] == int(proposal_id)]


class StoreUnavailable(RuntimeError):
    """The database is not reachable. This is a failure, not a refusal."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__("{}: {}".format(code, detail) if detail else code)
        self.code = code
        self.detail = detail


class HttpTransport:
    """Talk to Supabase over its REST API with the standard library only.

    rpc(name, args) calls a Postgres function; select(table) reads rows back.
    The key comes from the environment and is never written anywhere.

    Header rule: the key always goes on `apikey`. It goes on
    `Authorization: Bearer` only when it is a legacy JWT, because a new key
    starts with `sb_secret_` and is an opaque string, not a JWT.
    """

    def __init__(self, url: str, key: str, timeout: float = 20.0) -> None:
        self.url = str(url).rstrip("/")
        self.key = key
        self.key_name = ""
        self.timeout = timeout

    def _open(self, request: Any) -> Any:
        import urllib.request

        request.add_header("apikey", self.key)
        if str(self.key).startswith("eyJ"):
            # a legacy JWT is a signed token, so Bearer is correct for it
            request.add_header("authorization", "Bearer " + self.key)
        request.add_header("content-type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as reply:
                body = reply.read().decode("utf-8")
        except Exception as error:  # noqa: BLE001 - any failure is the same failure
            raise StoreUnavailable("db_unreachable", str(error))
        if not body:
            return None
        import json as _json

        return _json.loads(body)

    def rpc(self, name: str, args: Dict[str, Any]) -> Any:
        import json as _json
        import urllib.request

        request = urllib.request.Request(
            "{}/rest/v1/rpc/{}".format(self.url, name),
            data=_json.dumps(args).encode("utf-8"), method="POST")
        return self._open(request)

    def select(self, table: str, order: str = "id.asc") -> List[Dict[str, Any]]:
        import urllib.request

        request = urllib.request.Request(
            "{}/rest/v1/{}?select=*&order={}".format(self.url, table, order), method="GET")
        return list(self._open(request) or [])

    def insert(self, table: str, row: Dict[str, Any]) -> Any:
        import json as _json
        import urllib.request

        request = urllib.request.Request(
            "{}/rest/v1/{}".format(self.url, table),
            data=_json.dumps(row).encode("utf-8"), method="POST")
        request.add_header("prefer", "return=representation")
        return self._open(request)


class SupabaseStore:
    """The same interface as MemoryStore, against the real tables.

    Reads give the table's own ids and hashes. Writes go through the council
    functions, so the chain trigger, the freeze trigger and the vote rules all
    still apply. Nothing here writes a row directly into council_proposals.
    """

    def __init__(self, transport: Any, tokens: Optional[Dict[str, str]] = None) -> None:
        self.transport = transport
        self.tokens = dict(tokens or {})

    def _token(self, cell: str) -> str:
        token = self.tokens.get(str(cell).strip().upper())
        if not token:
            raise StoreUnavailable("no_token", "no token held for " + str(cell))
        return token

    def last_proposal_hash(self) -> str:
        rows = self.proposals()
        return str(rows[-1]["row_hash"]) if rows else "GENESIS"

    def append_proposal(self, row: Dict[str, Any]) -> Dict[str, Any]:
        answer = self.transport.rpc("council_open", {
            "p_cell": row["requested_by"], "p_token": self._token(row["requested_by"]),
            "p_kind": row["kind"], "p_title": row["title"],
            "p_change_hash": row["change_hash"], "p_detail": row.get("detail", ""),
            "p_target_cell": row.get("target_cell", ""),
            "p_target_chain": row.get("target_chain", ""),
            "p_target_path": row.get("target_path", ""),
            "p_target_contract": row.get("target_contract", "")})
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise StoreUnavailable(str((answer or {}).get("code", "open_failed")),
                                   str(answer))
        stored = self.get(int(answer["id"]))
        if stored is None:
            raise StoreUnavailable("row_not_found", str(answer.get("id")))
        return stored

    def proposals(self) -> List[Dict[str, Any]]:
        return [dict(row) for row in self.transport.select("council_proposals")]

    def get(self, proposal_id: int) -> Optional[Dict[str, Any]]:
        for row in self.proposals():
            if int(row["id"]) == int(proposal_id):
                return dict(row)
        return None

    def set_state(self, proposal_id: int, state: str, veto_owner: Optional[str] = None,
                  veto_governance: Optional[str] = None,
                  closed_at: Optional[str] = None) -> Dict[str, Any]:
        row = self.get(proposal_id)
        if row is None:
            raise StoreUnavailable("unknown_proposal", str(proposal_id))
        answer = self.transport.rpc("council_close", {
            "p_cell": row["requested_by"], "p_token": self._token(row["requested_by"]),
            "p_proposal_id": int(proposal_id), "p_veto_owner": veto_owner,
            "p_veto_governance": veto_governance})
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise StoreUnavailable(str((answer or {}).get("code", "close_failed")),
                                   str(answer))
        return self.get(proposal_id) or row

    def last_vote_hash(self) -> str:
        rows = self.votes()
        return str(rows[-1]["row_hash"]) if rows else "GENESIS"

    def append_vote(self, row: Dict[str, Any]) -> Dict[str, Any]:
        cell = row["cell"]
        answer = self.transport.rpc("council_vote_cast", {
            "p_cell": cell, "p_token": self._token(cell),
            "p_proposal_id": int(row["proposal_id"]), "p_vote": row["vote"],
            "p_reason": row.get("reason", "")})
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise StoreUnavailable(str((answer or {}).get("code", "vote_failed")),
                                   str(answer))
        return dict(answer)

    def votes(self, proposal_id: Optional[int] = None) -> List[Dict[str, Any]]:
        rows = [dict(row) for row in self.transport.select("council_votes")]
        if proposal_id is None:
            return rows
        return [row for row in rows if int(row["proposal_id"]) == int(proposal_id)]


def _first_set(source: Dict[str, str], names: Sequence[str]) -> Tuple[str, str]:
    """The first name that holds a value, and that name. Never the value."""
    for name in names:
        value = str(source.get(name) or "").strip()
        if value:
            return name, value
    return "", ""


def store_from_env(env: Optional[Dict[str, str]] = None,
                   tokens: Optional[Dict[str, str]] = None) -> SupabaseStore:
    """The database store, or a named failure. Never a silent memory store.

    Supabase has used more than one name for the same key and the same URL, so
    every name is accepted. The order is fixed, so the choice is reproducible:

        key  SUPABASE_SECRET_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_KEY
        url  SUPABASE_URL, NEXT_PUBLIC_SUPABASE_URL
    """
    import os as _os

    source = env if env is not None else _os.environ
    url_name, url = _first_set(source, URL_NAMES)
    key_name, key = _first_set(source, KEY_NAMES)
    if not url or not key:
        raise StoreUnavailable(
            "db_unavailable",
            "one of {} and one of {} are not set".format(
                ", ".join(URL_NAMES), ", ".join(KEY_NAMES)),
        )
    transport = HttpTransport(url, key)
    transport.key_name = key_name
    store = SupabaseStore(transport, tokens=tokens)
    store.key_name = key_name
    print("db key name: {} (the value is not printed)".format(key_name))
    return store


def tokens_from_env(env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Cell tokens for the store, from the environment as JSON. Never a file."""
    import json as _json
    import os as _os

    source = env if env is not None else _os.environ
    raw = str(source.get("HONEYCOMB_CELL_TOKENS") or "").strip()
    if not raw:
        return {}
    try:
        return {str(k).strip().upper(): str(v) for k, v in _json.loads(raw).items()}
    except Exception:  # noqa: BLE001 - a broken map is no map, and the store says so
        return {}


class Council:
    """The rules. One object, one clock, one store."""

    def __init__(
        self,
        store: Optional[MemoryStore] = None,
        cells: Optional[Tuple[str, ...]] = None,
        now: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.store = store if store is not None else MemoryStore()
        self.cells = tuple(_cell(cell) for cell in (cells or _cells_from_env()))
        self.now = now or (lambda: datetime.now(timezone.utc))

    # -- open ----------------------------------------------------------
    def open_proposal(
        self,
        kind: str,
        title: str,
        requested_by: str,
        change_hash: str,
        detail: str = "",
        target_cell: str = "",
        target_chain: str = "",
        target_path: str = "",
        target_contract: str = "",
        ttl_minutes: int = DEFAULT_TTL_MINUTES,
        voter_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        if kind not in KINDS:
            raise CouncilRefused("bad_kind", str(kind))
        clean_title = str(title or "").strip()
        if not clean_title:
            raise CouncilRefused("bad_title")
        requester = _cell(requested_by)

        target_hash = str(change_hash or "").strip().lower()
        if not target_hash:
            raise CouncilRefused("missing_hash", "a proposal needs the exact change")
        if not HASH_RE.match(target_hash):
            raise CouncilRefused("bad_hash", "64 lowercase hex characters")

        if kind == "trade" and requester not in EXECUTOR_CELLS:
            raise CouncilRefused("requester_not_executor", requester)

        frozen = int(voter_count if voter_count is not None else len(self.cells))
        needed = votes_needed(kind, frozen)
        rule = "code_change_75pct" if kind == "code_change" else "trade_majority"

        stamp = _iso(self.now())
        closes = _iso(
            _parse(stamp) + timedelta(minutes=max(1, int(ttl_minutes)))
        )

        row = {
            "kind": kind,
            "title": clean_title[:200],
            "detail": str(detail or "")[:2000],
            "requested_by": requester,
            "target_cell": _text(target_cell).upper(),
            "target_chain": _text(target_chain).lower(),
            "target_path": _text(target_path),
            "target_contract": _text(target_contract).lower(),
            "change_hash": target_hash,
            "voter_count": frozen,
            "rule": rule,
            "votes_needed": needed,
            "closes_at": closes,
            "ts": stamp,
            "state": "open",
            "veto_owner": None,
            "veto_governance": None,
            "closed_at": None,
        }
        return self.store.append_proposal(row)

    # -- vote ----------------------------------------------------------
    def vote(
        self,
        proposal_id: int,
        cell: str,
        vote: str,
        reason: str = "",
    ) -> Dict[str, Any]:
        proposal = self.store.get(proposal_id)
        if proposal is None:
            raise CouncilRefused("unknown_proposal", str(proposal_id))
        if proposal["state"] != "open":
            raise CouncilRefused("proposal_closed", proposal["state"])

        now = self.now()
        if now > _parse(proposal["closes_at"]):
            # The window is part of the rule, not a suggestion.
            self.store.set_state(proposal["id"], "expired", closed_at=_iso(now))
            raise CouncilRefused("proposal_expired")

        voter = _cell(cell)
        if voter not in self.cells:
            raise CouncilRefused("not_a_voter", voter)

        choice = str(vote or "").strip().lower()
        if choice not in VOTES:
            raise CouncilRefused("bad_vote", str(vote))

        for row in self.store.votes(proposal["id"]):
            if row["cell"] == voter:
                raise CouncilRefused("already_voted", voter)

        stamp = _iso(now)
        return self.store.append_vote(
            {
                "proposal_id": proposal["id"],
                "cell": voter,
                "vote": choice,
                "reason": str(reason or "")[:1000],
                "ts": stamp,
            }
        )

    # -- close ---------------------------------------------------------
    def close(
        self,
        proposal_id: int,
        veto_owner: Optional[str] = None,
        veto_governance: Optional[str] = None,
    ) -> Dict[str, Any]:
        proposal = self.store.get(proposal_id)
        if proposal is None:
            raise CouncilRefused("unknown_proposal", str(proposal_id))
        if proposal["state"] != "open":
            raise CouncilRefused("already_closed", proposal["state"])

        rows = self.store.votes(proposal["id"])
        counts = {"yes": 0, "no": 0, "abstain": 0}
        for row in rows:
            counts[row["vote"]] += 1
        missing = max(0, proposal["voter_count"] - len(rows))

        stamp = _iso(self.now())
        owner = _text(veto_owner).strip() or None
        govern = _text(veto_governance).strip() or None

        if owner or govern:
            state = "vetoed"
        elif _parse(stamp) > _parse(proposal["closes_at"]):
            state = "expired"
        elif counts["yes"] >= proposal["votes_needed"]:
            state = "passed"
        else:
            state = "blocked"

        row = self.store.set_state(
            proposal["id"],
            state,
            veto_owner=owner,
            veto_governance=govern,
            closed_at=stamp,
        )
        row["counts"] = counts
        row["missing"] = missing
        return row

    # -- verify --------------------------------------------------------
    def verify(self) -> Optional[Dict[str, Any]]:
        """Walk both chains. Return the first break, or None."""
        for table, rows, fields in (
            ("council_proposals", self.store.proposals(), PROPOSAL_FIELDS),
            ("council_votes", self.store.votes(), VOTE_FIELDS),
        ):
            expected_prev = "GENESIS"
            for row in rows:
                if row["prev_hash"] != expected_prev:
                    return {
                        "table": table,
                        "id": row["id"],
                        "code": "broken_link",
                    }
                recomputed = chain_hash(row["prev_hash"], fields, row)
                if recomputed != row["row_hash"]:
                    return {
                        "table": table,
                        "id": row["id"],
                        "code": "content_changed",
                    }
                expected_prev = row["row_hash"]
        return None

    # -- the gate ------------------------------------------------------
    def may_execute(
        self,
        cell: str,
        trade_hash: str,
        window_minutes: int = DEFAULT_WINDOW_MINUTES,
    ) -> Decision:
        """The only yes for real money.

        Yes when: a trade proposal with this exact hash is passed, has no
        veto, and closed inside the window. Everything else is no, with a
        code that says why.
        """
        try:
            voter = _cell(cell)
        except CouncilRefused:
            return Decision(False, "bad_cell")
        if voter not in EXECUTOR_CELLS:
            return Decision(False, "cell_cannot_execute")

        target = str(trade_hash or "").strip().lower()
        if not HASH_RE.match(target):
            return Decision(False, "bad_hash")

        now = self.now()
        window = timedelta(minutes=max(1, int(window_minutes)))
        seen: List[Dict[str, Any]] = []
        reason = "no_match"

        for proposal in self.store.proposals():
            if proposal["kind"] != "trade" or proposal["change_hash"] != target:
                continue
            seen.append(proposal)
            if proposal["veto_owner"] or proposal["veto_governance"]:
                reason = "vetoed"
                continue
            if proposal["state"] == "open":
                reason = "open"
                continue
            if proposal["state"] != "passed":
                reason = "not_passed"
                continue
            closed = proposal.get("closed_at")
            if not closed:
                reason = "not_closed"
                continue
            if now - _parse(closed) > window:
                reason = "too_old"
                continue
            return Decision(
                True,
                "ok",
                proposal_id=proposal["id"],
                voter_count=proposal["voter_count"],
                yes=self._yes_count(proposal["id"]),
            )

        return Decision(False, reason)

    def _yes_count(self, proposal_id: int) -> int:
        return sum(
            1 for row in self.store.votes(proposal_id) if row["vote"] == "yes"
        )


def _cells_from_env() -> Tuple[str, ...]:
    """The voting cells, from one variable. Names only, never a value."""
    raw = os.environ.get("HONEYCOMB_COUNCIL_CELLS", "")
    names = tuple(
        part.strip().upper() for part in raw.split(",") if part.strip()
    )
    if names:
        return names
    return ("CELL COUNCIL", "CELL COMPLIANCE", "CELL MAINT", "CELL WATCH")
