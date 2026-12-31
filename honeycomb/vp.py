# PURPOSE: CELL VP — the cell that prepares reports and makes executive decisions.
"""CELL VP — the cell that prepares reports and makes executive decisions.

Chenzo's words:

    the main cell the vp the one that prepares reports for me and makes
    executive decisions, only allows real mainnet executions if they have
    a majority vote

Four jobs. No more.

    decide(action)      one decision, allowed or refused, one log row
    executive(action)   the class VP decides alone, recorded with its reason
    report(period)      one message built from what is really in the log
    escalate(item)      the one path to Chenzo: A, B, C, D, no default

What VP holds:

    no key
    no signer
    no contract handle

It asks the executor. The executor signs. That is the whole point of the
separation: the cell that decides must never be the cell that signs.

What VP may never decide alone:

    a mainnet action            (needs a passed vote)
    a contract change           (needs Chenzo)
    a cap raise or a floor cut  (needs Chenzo)
    a secret value write        (needs Chenzo)

Standard library only. No network here: the log and the council are given
to the object.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

__all__ = [
    "CLASSES",
    "ALONE",
    "HUMAN_ONLY",
    "VPRefused",
    "Outcome",
    "VP",
]

# The class of an action. Only mainnet needs a vote.
CLASSES = ("mainnet", "config", "ci", "docs", "local", "testnet")

# The class VP may decide alone.
ALONE = ("config", "ci", "docs", "local", "testnet")

# An action kind that always needs Chenzo, whatever its class.
HUMAN_ONLY = ("contract_change", "cap_raise", "floor_cut", "secret_write")

HASH_RE = re.compile(r"^[0-9a-f]{64}$")
EXECUTOR_DEFAULT = "CELL BASE-EXEC"

RULE_DECIDE = "vp.decide"
RULE_EXECUTIVE = "vp.executive"
RULE_ESCALATE = "vp.escalate"


class VPRefused(RuntimeError):
    """A rule said no. The message holds a code, never a value."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__("vp refused: code={}{}".format(code, " detail=" + detail if detail else ""))


@dataclass(frozen=True)
class Outcome:
    """One decision. `allowed` is the only yes."""

    allowed: bool
    code: str
    reasons: List[str] = field(default_factory=list)
    log_id: Optional[int] = None
    proposal_id: Optional[int] = None


class VP:
    """One cell, four jobs, one log."""

    def __init__(
        self,
        log: Any = None,
        council: Any = None,
        store: Any = None,
        cell: str = "CELL VP",
        now: Optional[Any] = None,
    ) -> None:
        self.log = log
        self.council = council
        self.store = store if store is not None else (log.backend if log is not None else None)
        self.cell = cell
        self.now = now or (lambda: datetime.now(timezone.utc))

    # -- one decision --------------------------------------------------
    def decide(self, action: Dict[str, Any]) -> Outcome:
        """Decide one action. Every answer writes exactly one log row."""
        klass = str(action.get("class") or "").strip().lower()
        target = str(action.get("target") or "").strip()
        reason = str(action.get("reason") or "").strip()
        change_hash = str(action.get("hash") or "").strip().lower()

        if klass not in CLASSES:
            return self._log(
                False, "bad_class", ["class is one of " + ", ".join(CLASSES)], action
            )
        if not target:
            return self._log(False, "bad_target", ["an action needs a target"], action)

        if klass != "mainnet":
            return self.executive(action)

        reasons = ["class is mainnet", "a mainnet action needs a passed vote"]
        if not change_hash:
            return self._log(False, "missing_hash", reasons + ["no hash given"], action)
        if not HASH_RE.match(change_hash):
            return self._log(False, "bad_hash", reasons + ["hash is not 64 hex"], action)
        if self.council is None:
            return self._log(False, "no_council", reasons + ["no council wired"], action)

        executor = str(action.get("executor") or EXECUTOR_DEFAULT)
        decision = self.council.may_execute(executor, change_hash)
        reasons.append("gate said {}".format(decision.code))
        return self._log(
            bool(decision.allowed),
            "ok" if decision.allowed else decision.code,
            reasons,
            action,
            proposal_id=getattr(decision, "proposal_id", None),
        )

    # -- the class VP decides alone ------------------------------------
    def executive(self, action: Dict[str, Any]) -> Outcome:
        """A config, ci, docs, local or testnet action. Recorded, no vote."""
        klass = str(action.get("class") or "").strip().lower()
        target = str(action.get("target") or "").strip()
        kind = str(action.get("kind") or "").strip().lower()
        reason = str(action.get("reason") or "").strip()

        if klass == "mainnet":
            return self._log(
                False, "needs_vote", ["mainnet is never an executive action"], action
            )
        if klass not in ALONE:
            return self._log(
                False, "bad_class", ["class is not one VP may decide"], action
            )
        if kind in HUMAN_ONLY:
            return self._log(
                False, "needs_letter", ["{} needs Chenzo".format(kind)], action
            )
        if not target:
            return self._log(False, "bad_target", ["an action needs a target"], action)
        if not reason:
            return self._log(False, "no_reason", ["an executive action needs a reason"], action)

        return self._log(
            True, "ok", ["class {} is VP's to decide".format(klass), "reason given"], action
        )

    # -- one report ----------------------------------------------------
    def report(self, period: str = "day") -> str:
        """One message from the log and the council. No number it cannot count."""
        span = str(period or "day").strip().lower()
        window = {"day": 1, "week": 7, "month": 30}.get(span)
        if window is None and span != "all":
            raise VPRefused("bad_period", "day, week, month or all")

        since = None
        if window is not None:
            since = (self.now() - timedelta(days=window)).strftime("%Y-%m-%dT%H:%M:%SZ")

        rows = self._rows(since)
        allowed = [r for r in rows if (r.get("context") or {}).get("allowed") is True]
        refused = [r for r in rows if (r.get("context") or {}).get("allowed") is False]
        failures = [r for r in rows if r.get("level") in ("error", "fatal")]
        toward_human = [
            r for r in refused if (r.get("context") or {}).get("code") == "needs_letter"
        ]
        by_gate = [
            r for r in refused
            if str(r.get("rule_id") or "") == RULE_DECIDE
            and (r.get("context") or {}).get("class") == "mainnet"
        ]

        lines: List[str] = []
        lines.append("CELL VP report — {}".format(span))
        lines.append("window: {}".format(since if since else "everything on record"))
        lines.append("")
        if not rows:
            lines.append("log rows: 0")
            lines.append("decisions: 0 allowed, 0 refused")
            lines.append("failures: 0")
            lines.append("waiting on Chenzo: 0")
            lines.append("refused by the vote gate: 0")
            lines.append("")
            lines.append("Nothing is on record for this window. This is an empty report, not a clean one.")
            return "\n".join(lines)

        lines.append("log rows: {}".format(len(rows)))
        lines.append("decisions: {} allowed, {} refused".format(len(allowed), len(refused)))
        lines.append("failures: {}".format(len(failures)))
        lines.append("waiting on Chenzo: {}".format(len(toward_human)))
        lines.append("refused by the vote gate: {}".format(len(by_gate)))

        if failures:
            lines.append("")
            lines.append("what failed:")
            for row in failures[:10]:
                lines.append(
                    "  {} {} {}".format(
                        row.get("ts", ""), row.get("source_cell", ""), str(row.get("message", ""))[:100]
                    )
                )

        if toward_human:
            lines.append("")
            lines.append("what waits on Chenzo:")
            for row in toward_human[:10]:
                lines.append(
                    "  {} {}".format(
                        row.get("ts", ""), str((row.get("context") or {}).get("target", ""))[:100]
                    )
                )

        proposals = self._proposals()
        if proposals is not None:
            lines.append("")
            lines.append("proposals on record: {}".format(len(proposals)))
            states: Dict[str, int] = {}
            for row in proposals:
                states[row["state"]] = states.get(row["state"], 0) + 1
            for state in sorted(states):
                lines.append("  {}: {}".format(state, states[state]))
        else:
            lines.append("")
            lines.append("proposals on record: not read (no council store wired)")

        return "\n".join(lines)

    # -- the one path to Chenzo ----------------------------------------
    def escalate(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """One message, A to D, no default. Records that it asked."""
        title = str(item.get("title") or "").strip()
        question = str(item.get("question") or "").strip()
        options: Sequence[Any] = item.get("options") or []

        if not title:
            raise VPRefused("bad_title")
        if not question:
            raise VPRefused("no_question")
        if not isinstance(options, (list, tuple)) or len(options) < 2 or len(options) > 4:
            raise VPRefused("bad_options", "two to four options")

        letters = ("A", "B", "C", "D")[: len(options)]
        rendered: List[str] = []
        for letter, option in zip(letters, options):
            if isinstance(option, dict):
                if option.get("default") or option.get("recommended"):
                    raise VPRefused("no_default", "an escalation carries no default")
                label = str(option.get("label") or "").strip()
            else:
                label = str(option).strip()
            if not label:
                raise VPRefused("bad_options", "an option has no text")
            rendered.append("{}: {}".format(letter, label))

        message = "\n".join(
            [title, "", question, ""] + rendered + ["", "Answer one letter."]
        )

        log_id = None
        if self.log is not None:
            log_id = self.log.log(
                "asked Chenzo: " + title,
                rule_id=RULE_ESCALATE,
                context={"letters": list(letters), "question": question[:200]},
                level="warn",
            )

        return {"message": message, "letters": list(letters), "log_id": log_id}

    # -- internals -----------------------------------------------------
    def _rows(self, since: Optional[str]) -> List[Dict[str, Any]]:
        if self.store is None:
            return []
        try:
            rows = self.store.recent(limit=500, failing_only=False, since=since)
        except TypeError:
            rows = self.store.recent(limit=500, failing_only=False)
        except Exception:
            return []
        return [row for row in rows if isinstance(row, dict)]

    def _proposals(self) -> Optional[List[Dict[str, Any]]]:
        if self.council is None:
            return None
        store = getattr(self.council, "store", None)
        if store is None or not hasattr(store, "proposals"):
            return None
        try:
            return list(store.proposals())
        except Exception:
            return None

    def _log(
        self,
        allowed: bool,
        code: str,
        reasons: List[str],
        action: Dict[str, Any],
        proposal_id: Optional[int] = None,
    ) -> Outcome:
        log_id = None
        if self.log is not None:
            context = {
                "allowed": bool(allowed),
                "code": code,
                "class": str(action.get("class") or "").lower(),
                "kind": str(action.get("kind") or ""),
                "target": str(action.get("target") or "")[:200],
                "hash": str(action.get("hash") or ""),
                "reasons": list(reasons),
                "proposal_id": proposal_id,
            }
            message = "{} {}: {}".format("allow" if allowed else "refuse", code, context["target"])
            log_id = self.log.log(
                message,
                trace_id=uuid.uuid4().hex,
                rule_id=RULE_DECIDE if context["class"] == "mainnet" else RULE_EXECUTIVE,
                context=context,
                level="info" if allowed else "warn",
            )
        return Outcome(
            allowed=bool(allowed),
            code=code,
            reasons=list(reasons),
            log_id=log_id,
            proposal_id=proposal_id,
        )
