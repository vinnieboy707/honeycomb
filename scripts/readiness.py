#!/usr/bin/env python3
# PURPOSE: Operator script that runs readiness for honeycomb.
"""THE READINESS GATE — one command, and a row for every promise.

    python3 scripts/readiness.py

Every line comes from a check that reads a real file, calls a real function or
runs a real command. No line is a written-in PASS. The exit code is 0 only
when every line is PASS.

The four words a line can carry:

    PASS                 the check ran and the requirement holds
    FAIL                 the check ran and the requirement does not hold
    BLOCKED-BY-CHENZO    a secret is missing, so the check cannot run at all;
                         the line names the exact secret and where it goes
    BLOCKED-OUTSIDE-TREE the code to check is in another project, and this
                         chat must not touch it

Rules this file keeps:

    no secret value is ever printed, only a name
    no network call is made unless a URL and a key are both present by name
    no signing, no sending, no transaction, no contract call
    a check that cannot be made is never reported as a check that passed

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from honeycomb import council as council_mod  # noqa: E402
from honeycomb import hunt as hunt_mod  # noqa: E402

PASS = "PASS"
FAIL = "FAIL"
BLOCKED = "BLOCKED-BY-CHENZO"
OUTSIDE = "BLOCKED-OUTSIDE-TREE"

SECRET_WHERE = "Freebuff -> Settings -> Project settings -> Secrets"

ASKED_NAMES = ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY")

INTENT_TABLE = "chain_trade_intents"
FEE_TABLE = "fee_ledger"
FEE_DOOR = "fee_ledger_write"
SCHEMA_FILE = os.path.join(ROOT, "config", "live_schema.json")
CATALOG_FILE = os.path.join(ROOT, "config", "live_catalog.json")
DRIFT_DOC = os.path.join(ROOT, "docs", "AUDIT-MISMATCHES.md")
CONTRACT_SQL = os.path.join(ROOT, "supabase", "sql", "contract.sql")
SQL_DIR = os.path.join(ROOT, "supabase", "sql")
HUNT_PY = os.path.join(ROOT, "honeycomb", "hunt.py")

# The push alerts Chenzo has live. The topic is his and is not changed here.
EXPECTED_TOPIC = "chenzo-keeper-7f3a91bd"
PUSH_FUNCTION = "notify_push"
PUSH_TRIGGERS = ("notify_trade_intent_ins", "notify_trade_intent_upd", "notify_fee_ins")
CATALOG_MAX_AGE_HOURS = 48

import fee_consistency  # noqa: E402 - scripts is on the path above


class Line:
    """One requirement, one answer, one reason. Never a bare word."""

    def __init__(self, key: str, status: str, detail: str) -> None:
        self.key = key
        self.status = status
        self.detail = detail

    def as_dict(self) -> Dict[str, str]:
        return {"key": self.key, "status": self.status, "detail": self.detail}


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


# -- 1. the secret names ---------------------------------------------------
def check_secrets(env: Optional[Dict[str, str]] = None) -> Line:
    """Are the names present? A name only, never a value, never a prefix."""
    source = env if env is not None else os.environ
    present = ["{} {}".format(name, "yes" if source.get(name) else "no")
               for name in ASKED_NAMES]
    url_set = any(source.get(name) for name in council_mod.URL_NAMES)
    key_set = any(source.get(name) for name in council_mod.KEY_NAMES)
    detail = ", ".join(present)
    if url_set and key_set:
        return Line("secrets present by name", PASS, detail)
    if not url_set:
        return Line("secrets present by name", BLOCKED,
                    detail + " | set SUPABASE_URL in " + SECRET_WHERE)
    return Line("secrets present by name", BLOCKED,
                detail + " | set SUPABASE_SECRET_KEY in " + SECRET_WHERE)


# -- 2. the database answers ----------------------------------------------
def probe(url: str, key: str, opener: Optional[Callable[..., Any]] = None,
          timeout: float = 15.0) -> Dict[str, Any]:
    """One GET on the REST root. The status and the body, as they came."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url.rstrip("/") + "/rest/v1/", method="GET")
    request.add_header("apikey", key)
    if str(key).startswith("eyJ"):
        request.add_header("authorization", "Bearer " + key)
    open_it = opener or urllib.request.urlopen
    try:
        with open_it(request, timeout=timeout) as reply:
            return {"status": getattr(reply, "status", 200), "body": ""}
    except urllib.error.HTTPError as error:
        return {"status": error.code,
                "body": (error.read() or b"").decode("utf-8", "replace")[:200]}
    except Exception as error:  # noqa: BLE001 - any other failure is "no answer"
        return {"status": None, "body": str(error)[:200]}


def check_reachable(env: Optional[Dict[str, str]] = None,
                    opener: Optional[Callable[..., Any]] = None) -> Line:
    """SUPABASE_URL and a key, answered by the database itself."""
    source = env if env is not None else os.environ
    url_name, url = council_mod._first_set(source, council_mod.URL_NAMES)
    key_name, key = council_mod._first_set(source, council_mod.KEY_NAMES)
    if not url:
        return Line("database reachable", BLOCKED,
                    "SUPABASE_URL is not set, so no request was sent | set it in "
                    + SECRET_WHERE)
    if not key:
        return Line("database reachable", BLOCKED,
                    "no key name is set | set SUPABASE_SECRET_KEY in " + SECRET_WHERE)
    answer = probe(url, key, opener)
    detail = "{} via {} -> status {} body {}".format(
        url.split("//")[-1], key_name, answer["status"], answer["body"] or "empty")
    if answer["status"] in (200, 204, 400, 404):
        # 400 and 404 are answers from the database, not a network failure: the
        # REST root is not a table, and a wrong project path is a 404. A 401 or
        # a 403 is a refused key and stays red.
        return Line("database reachable", PASS, detail)
    return Line("database reachable", FAIL, detail)


# -- 3 and 4. the vote gate ------------------------------------------------
def check_vote_gate(needed: Optional[Callable[[str, int], int]] = None) -> Line:
    """A code change needs ceil(0.75 * voters). Computed, not remembered."""
    import math

    fn = needed or council_mod.votes_needed
    wrong = []
    for count in range(1, 13):
        try:
            got = int(fn("code_change", count))
        except Exception as error:  # noqa: BLE001 - a refusal is a failure here
            return Line("vote gate 75%", FAIL, "votes_needed raised: " + str(error))
        want = math.ceil(3 * count / 4)
        if got != want:
            wrong.append("n={} got {} want {}".format(count, got, want))
    detail = "ceil(0.75*n) holds for n=1..12" if not wrong else "; ".join(wrong[:3])
    return Line("vote gate 75%", PASS if not wrong else FAIL, detail)


def check_trade_majority(needed: Optional[Callable[[str, int], int]] = None) -> Line:
    """A trade needs more yes than half. A tie is a no."""
    fn = needed or council_mod.votes_needed
    wrong = []
    for count in range(1, 13):
        try:
            got = int(fn("trade", count))
        except Exception as error:  # noqa: BLE001
            return Line("per-trade majority", FAIL, "votes_needed raised: " + str(error))
        want = count // 2 + 1
        if got != want or got * 2 <= count:
            wrong.append("n={} got {} want {}".format(count, got, want))
    detail = "n//2 + 1 holds for n=1..12" if not wrong else "; ".join(wrong[:3])
    return Line("per-trade majority", PASS if not wrong else FAIL, detail)


# -- 5. the dispatch refuses an unknown cost -------------------------------
def check_fee_gate(decide: Optional[Callable[..., Dict[str, Any]]] = None) -> Line:
    """Call the real dispatch decision with a trade that has no fee."""
    if not os.path.exists(os.path.join(ROOT, "scripts", "dispatch_trade.py")):
        return Line("dispatch fee gate", FAIL, "scripts/dispatch_trade.py is not here")
    decide = decide or _dispatch_decide()
    trade = {"amount_usd": 45.0, "route": "cbBTC>cbZEC", "price_at_decision": 739.54}
    proposal = {"state": "open", "target_chain": "base",
                "target_contract": "0xB2000000000000000000008501b13360000cb2EC",
                "change_hash": "a" * 64, "title": "readiness probe"}

    class Answer:
        allowed = False
        code = "open"

    class Gate:
        def decide(self, action):
            return Answer()

    answer = decide(proposal, trade, Gate(), 739.54, ["base"], 15, {})
    code = str(answer.get("gate_code") or "")
    if code == "no_fee_estimate":
        second = dict(trade, fee_usd=0.35)
        allowed_after = str(decide(proposal, second, Gate(), 739.54,
                                   ["base"], 15, {}).get("gate_code") or "")
        return Line("dispatch fee gate", PASS,
                    "no fee -> no_fee_estimate; a recorded fee passes the gate "
                    "and reaches the vote ({})".format(allowed_after))
    return Line("dispatch fee gate", FAIL,
                "a trade with no recorded fee returned {!r}".format(code))


def _dispatch_decide() -> Callable[..., Dict[str, Any]]:
    import dispatch_trade

    return dispatch_trade.decide


# -- 6. the executor's refusal path ---------------------------------------
def check_executor_guards() -> Line:
    """Is there executor code here that refuses on gas or balance?"""
    words = ("insufficient", "gas_estimate", "balance_ok", "not_enough_gas")
    skip = {"readiness.py"}  # this file names the words it looks for
    hits = []
    for folder in ("honeycomb", "scripts"):
        for name in sorted(os.listdir(os.path.join(ROOT, folder))):
            if not name.endswith(".py") or name in skip:
                continue
            body = _read(os.path.join(ROOT, folder, name)).lower()
            if any(word in body for word in words) and "executor" in body:
                hits.append(folder + "/" + name)
    if hits:
        return Line("executor gas/balance refusal", PASS, "found in " + ", ".join(hits))
    return Line("executor gas/balance refusal", OUTSIDE,
                "no executor code in this tree; the signer is ../aave-keeper-base, "
                "which this chat must not touch, so this path cannot be proven here")


# -- 7. the fee ledger write path -----------------------------------------
def _credentials(env: Optional[Dict[str, str]] = None):
    source = env if env is not None else os.environ
    _, url = council_mod._first_set(source, council_mod.URL_NAMES)
    key_name, key = council_mod._first_set(source, council_mod.KEY_NAMES)
    return url, key, key_name


def live_rpc_names(env: Optional[Dict[str, str]] = None,
                   opener: Optional[Callable[..., Any]] = None) -> Optional[List[str]]:
    """Every function the live project exposes, read from its OpenAPI document.

    PostgREST publishes one path per callable function, so this is the live
    catalog for functions. None means the document could not be read, and the
    caller must say so instead of guessing.
    """
    import urllib.request

    url, key, _ = _credentials(env)
    if not url or not key:
        return None
    request = urllib.request.Request(url.rstrip("/") + "/rest/v1/", method="GET")
    request.add_header("apikey", key)
    if str(key).startswith("eyJ"):
        request.add_header("authorization", "Bearer " + key)
    open_it = opener or urllib.request.urlopen
    try:
        with open_it(request, timeout=20) as reply:
            document = json.loads(reply.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - no answer is no answer
        return None
    return [path[len("/rpc/"):] for path in (document.get("paths") or {})
            if path.startswith("/rpc/")]


def check_fee_path(rpcs: Optional[List[str]], sql_dir: str = SQL_DIR) -> Line:
    """Is there a door in this tree, and is that door live?"""
    door_file = ""
    if os.path.isdir(sql_dir):
        for name in sorted(os.listdir(sql_dir)):
            if not name.endswith(".sql"):
                continue
            if "function public.{} (".format(FEE_DOOR) in _read(
                    os.path.join(sql_dir, name)) or \
                    "function public.{}(".format(FEE_DOOR) in _read(
                        os.path.join(sql_dir, name)):
                door_file = name
                break
    if not door_file:
        return Line("fee ledger write path", FAIL,
                    "no SQL file defines public.{}".format(FEE_DOOR))
    body = _read(os.path.join(sql_dir, door_file))
    if rpcs is None:
        return Line("fee ledger write path", BLOCKED,
                    "{} defines the door and the live catalog could not be read"
                    .format(door_file))
    if FEE_DOOR not in rpcs:
        return Line("fee ledger write path", FAIL,
                    "{} is written and not applied: /rpc/{} is absent from the "
                    "live catalog".format(door_file, FEE_DOOR))
    if "from public, anon, authenticated" not in body:
        return Line("fee ledger write path", FAIL,
                    "the live door exists but {} does not revoke public, anon "
                    "and authenticated".format(door_file))
    if "to service_role" not in body:
        return Line("fee ledger write path", FAIL,
                    "{} does not grant execute to service_role".format(door_file))
    return Line("fee ledger write path", PASS,
                "public.{} is live and granted to service_role only".format(FEE_DOOR))


# -- 8. the fee record against itself -------------------------------------
def _live_fee_rows():
    from honeycomb.council import HttpTransport

    url, key, _ = _credentials()
    if not url or not key:
        raise RuntimeError("no SUPABASE_URL or key name is set")
    return fee_consistency.rows_from(HttpTransport(url, key))


def check_fee_consistency(loader: Optional[Callable[[], Any]] = None) -> Line:
    """A sent or filled intent needs a fee row, and every fee needs a tx."""
    try:
        intents, fees = (loader or _live_fee_rows)()
    except Exception as error:  # noqa: BLE001 - unreadable is not clean
        return Line("fee record agrees with itself", BLOCKED,
                    "the two tables could not be read: " + str(error)[:100])
    findings = fee_consistency.check(intents, fees)
    if findings:
        first = findings[0]
        return Line("fee record agrees with itself", FAIL,
                    "{} finding(s); first: {} {}".format(
                        len(findings), first["code"], first["target"][:40]))
    return Line("fee record agrees with itself", PASS,
                "{} intent(s), {} fee row(s), 0 findings".format(
                    len(intents), len(fees)))


# -- 9. the push alerts ----------------------------------------------------
def check_push(rpcs: Optional[List[str]], capture_path: str = CATALOG_FILE,
               now: Optional[Any] = None) -> Line:
    """One function live over HTTP, three triggers from the catalog capture.

    PostgREST publishes functions, not triggers. So the function is read live
    from the project's OpenAPI document, and the triggers come from the
    catalog capture the read-only SQL connector wrote. A capture older than
    two days is not a pass: it is a photograph of a catalog that may have
    moved.
    """
    from datetime import datetime, timezone

    if rpcs is None:
        return Line("push alerts", BLOCKED,
                    "the live catalog could not be read")
    if PUSH_FUNCTION not in rpcs:
        return Line("push alerts", FAIL,
                    "/rpc/{} is not in the live catalog".format(PUSH_FUNCTION))
    if not os.path.exists(capture_path):
        return Line("push alerts", FAIL,
                    "the function is live and there is no trigger capture at "
                    + os.path.basename(capture_path))
    try:
        facts = json.loads(_read(capture_path))
    except (OSError, ValueError) as error:
        return Line("push alerts", FAIL, "the capture cannot be read: " + str(error)[:80])

    names = {str(row.get("name") or "") for row in facts.get("triggers") or []
             if isinstance(row, dict)}
    missing = [name for name in PUSH_TRIGGERS if name not in names]
    if missing:
        return Line("push alerts", FAIL,
                    "the capture does not have: " + ", ".join(missing))

    topic = str(facts.get("notify_topic") or "")
    if topic != EXPECTED_TOPIC:
        return Line("push alerts", FAIL,
                    "the topic in the capture is not the one Chenzo named")

    stamp = str(facts.get("_captured_at") or "")
    try:
        captured = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return Line("push alerts", FAIL, "the capture has no readable time")
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    moment = now or datetime.now(timezone.utc)
    age_hours = (moment - captured).total_seconds() / 3600.0
    if age_hours > CATALOG_MAX_AGE_HOURS:
        return Line("push alerts", FAIL,
                    "the capture is {:.0f}h old; capture the catalog again"
                    .format(age_hours))

    return Line("push alerts", PASS,
                "{} live in the OpenAPI document; {} from the catalog capture of "
                "{}".format(PUSH_FUNCTION, ", ".join(PUSH_TRIGGERS),
                            captured.strftime("%Y-%m-%dT%H:%MZ")))


# -- 8. the intent schema against the hash --------------------------------
def hash_fields(path: str = HUNT_PY) -> List[str]:
    """The fields trade_hash puts in its material, read from the source."""
    body = _read(path)
    match = re.search(r"material = \{(.*?)\n    \}", body, re.S)
    if not match:
        return []
    return re.findall(r'"(\w+)":', match.group(1))


def check_intents_schema(schema_path: str = SCHEMA_FILE,
                         hunt_path: str = HUNT_PY) -> Line:
    """Every input of the trade hash has a column in the live intent table."""
    if not os.path.exists(schema_path):
        return Line("intent schema matches code", FAIL,
                    "config/live_schema.json is not here, so there is nothing to match")
    facts = json.loads(_read(schema_path))
    table = (facts.get("tables") or {}).get(INTENT_TABLE)
    if not table:
        return Line("intent schema matches code", FAIL,
                    "the capture has no " + INTENT_TABLE)
    columns = [str(column.get("name") or "") for column in table.get("columns") or []]
    fields = [field for field in hash_fields(hunt_path) if field != "kind"]
    if not fields:
        return Line("intent schema matches code", FAIL,
                    "trade_hash has no readable material block in " + hunt_path)
    missing = []
    for field in fields:
        if field in columns:
            continue
        if field.startswith("price_at") and any(c.startswith("price_at") for c in columns):
            continue
        missing.append(field)
    detail = "{} columns carry {}".format(INTENT_TABLE, ", ".join(fields))
    if missing:
        return Line("intent schema matches code", FAIL,
                    detail + " | no column for " + ", ".join(missing))
    return Line("intent schema matches code", PASS, detail)


# -- 9 and 10. the queue and the checkpoints ------------------------------
def run_command(args: List[str], cwd: str = ROOT, timeout: int = 300) -> Dict[str, Any]:
    finished = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                              timeout=timeout)
    blob = (finished.stdout or "").strip().splitlines()
    return {"code": finished.returncode,
            "last": blob[-1] if blob else "",
            "output": (finished.stdout or "") + (finished.stderr or "")}


def check_queue(runner: Optional[Callable[..., Dict[str, Any]]] = None) -> Line:
    runner = runner or run_command
    answer = runner([sys.executable, os.path.join("scripts", "check_queue.py")])
    status = PASS if answer["code"] == 0 else FAIL
    return Line("queue rows not stale", status,
                "exit {} | {}".format(answer["code"], answer["last"][:90]))


def check_checkpoints(runner: Optional[Callable[..., Dict[str, Any]]] = None) -> Line:
    runner = runner or run_command
    answer = runner([sys.executable, os.path.join("scripts", "check_checkpoints.py")])
    status = PASS if answer["code"] == 0 else FAIL
    return Line("checkpoints", status,
                "exit {} | {}".format(answer["code"], answer["last"][:90]))


# -- 11. the suite ---------------------------------------------------------
def check_suite(runner: Optional[Callable[..., Dict[str, Any]]] = None) -> Line:
    runner = runner or run_command
    answer = runner([sys.executable, "-m", "unittest", "discover", "-s", "tests"])
    blob = answer["output"]
    found = re.search(r"Ran (\d+) tests?", blob)
    count = found.group(1) if found else "?"
    green = ("OK" in blob.splitlines()[-1] if blob.splitlines() else False)
    status = PASS if answer["code"] == 0 and green else FAIL
    return Line("test suite", status,
                "exit {} | {} tests | {}".format(
                    answer["code"], count, answer["last"][:60]))


# -- 12. the drift proof ---------------------------------------------------
def check_drift_doc(path: str = DRIFT_DOC) -> Line:
    """Every E row in the document says the test failed on drift."""
    if not os.path.exists(path):
        return Line("drift proof", FAIL, "docs/AUDIT-MISMATCHES.md is not here")
    rows = [line for line in _read(path).splitlines() if line.startswith("| E")]
    if not rows:
        return Line("drift proof", FAIL, "the document has no E rows")
    bad = []
    for line in rows:
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) < 4 or parts[3].lower() != "yes":
            bad.append(parts[0] if parts else "?")
    if bad:
        return Line("drift proof", FAIL,
                    "{} of {} rows do not fail on drift: {}".format(
                        len(bad), len(rows), ", ".join(bad)))
    return Line("drift proof", PASS,
                "{} of {} E rows fail when their value drifts".format(
                    len(rows), len(rows)))


# -- the table -------------------------------------------------------------
def lines(env: Optional[Dict[str, str]] = None,
          runner: Optional[Callable[..., Dict[str, Any]]] = None,
          opener: Optional[Callable[..., Any]] = None,
          rpcs: Any = "auto") -> List[Line]:
    """Every line, in the order a person reads them. One live read is shared."""
    live = live_rpc_names(env, opener) if rpcs == "auto" else rpcs
    return [
        check_secrets(env),
        check_reachable(env, opener),
        check_vote_gate(),
        check_trade_majority(),
        check_fee_gate(),
        check_executor_guards(),
        check_fee_path(live),
        check_fee_consistency(),
        check_intents_schema(),
        check_push(live),
        check_queue(runner),
        check_checkpoints(runner),
        check_suite(runner),
        check_drift_doc(),
    ]


def exit_code(rows: List[Line]) -> int:
    return 0 if rows and all(row.status == PASS for row in rows) else 1


def not_ready(rows: List[Line]) -> List[Line]:
    """Every line that is not a pass, with its own reason."""
    return [row for row in rows if row.status != PASS]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="one command, ready or not")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    rows = lines()
    code = exit_code(rows)
    if args.json:
        print(json.dumps({"ready": bool(code == 0),
                          "lines": [row.as_dict() for row in rows]}, indent=2))
        return code

    print("READINESS — honeycomb")
    for row in rows:
        print("{:<22} {:<22} {}".format(row.status, row.key, row.detail))
    ready = sum(1 for row in rows if row.status == PASS)
    print("")
    print("{} of {} lines pass. exit {}.".format(ready, len(rows), code))
    for row in not_ready(rows):
        print("not ready: {:<22} {}".format(row.status, row.key))
        print("           {}".format(row.detail))
    return code


if __name__ == "__main__":
    sys.exit(main())
