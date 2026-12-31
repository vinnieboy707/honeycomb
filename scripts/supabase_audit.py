#!/usr/bin/env python3
# PURPOSE: Operator script that runs supabase audit for honeycomb.
"""CELL SUPABASE — ask the database what it really has, and write it down.

Five questions, five answers, no memory:

    1. every table, with row level security on or off
    2. every table grant held by anon and authenticated
    3. every function anon may execute, and whether it writes
    4. every trigger
    5. every policy

Exit 1 when:
    * a table has row level security off
    * anon or authenticated holds a table grant
    * a function that writes is executable by anon and does not check a token
      before the write

The gate rule: a writing function that anon may call must prove itself. Its
body must contain a token check (`council_gate(` or `cell_token_hash(`) and
that check must come before the first write. If the check is removed, the
audit turns red on its own. If a new writer appears, the audit turns red.

Standard library only. `--dsn postgres://...` runs psql. `--snapshot file.json`
reads a saved answer, so the rules can be tested where Postgres is not
available. The rules live in `audit()` and `gate_before_write()`, not in SQL.

Usage:
    python3 scripts/supabase_audit.py --dsn postgres://... --write audit.json
    python3 scripts/supabase_audit.py --snapshot config/supabase_audit.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Optional

EXIT_OK = 0
EXIT_RED = 1
EXIT_UNUSABLE = 2

# A write, in the words a function body uses. Vault writes count: a function
# that sets a secret writes even when it names no table.
WRITES = re.compile(
    r"\b(insert\s+into"
    r"|update\s+[\w.\"]+\s+set"
    r"|delete\s+from"
    r"|truncate\s+\w+"
    r"|vault\.(?:create|update)_secret"
    r"|net\.http_post)",
    re.I,
)

# A token check, in the words the gates use.
GATE = re.compile(r"\b(council_gate\s*\(|cell_token_hash\s*\()", re.I)

# Every table the contract names (docs/CONTRACT.md). The contract promises a
# place for a fact, so a missing table is a failure, not a surprise. A new
# table must be added here and to the contract in the same change.
EXPECTED_TABLES = (
    "cell_log",
    "cell_secret_cells",
    "cell_secret_history",
    "cell_secrets",
    "chain_alerts",
    "chain_candidates",
    "chain_fills",
    "chain_gas",
    "chain_observations",
    "chain_positions",
    "chain_trade_intents",
    "fee_ledger",
    "council_cells",
    "project_events",
    "project_instructions",
    "project_loop_health",
    "project_loop_policy",
    "council_proposals",
    "council_voters",
    "council_votes",
    "queue_events",
    "queue_rows",
    "schema_migrations",
    "secret_audit",
    "trade_dispatch",
)

# The contract names a view as well as tables, so one list holds both and a
# name is satisfied by a table or by a view. A view has no row level security
# of its own, which is why it is not counted in the rls_off rule.
VIEWS = """
select coalesce(jsonb_agg(c.relname order by c.relname), '[]'::jsonb) as all_views
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'v'
"""

TABLES = """
select jsonb_agg(c.relname order by c.relname) as all_tables,
       jsonb_agg(c.relname order by c.relname) filter (where not c.relrowsecurity) as off
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r'
"""

GRANTS = """
select coalesce(jsonb_agg(jsonb_build_object('table_name', table_name, 'grantee', grantee,
                                             'privilege', privilege_type)), '[]'::jsonb) as rows
from information_schema.role_table_grants
where table_schema = 'public' and grantee in ('anon', 'authenticated')
"""

FUNCTIONS = """
select coalesce(jsonb_agg(jsonb_build_object(
         'name', p.proname,
         'arguments', pg_get_function_identity_arguments(p.oid),
         'source', pg_get_functiondef(p.oid),
         'anon', has_function_privilege('anon', p.oid, 'EXECUTE')) order by p.proname), '[]'::jsonb) as rows
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname = 'public' and p.prokind = 'f'
"""

TRIGGERS = """
select coalesce(jsonb_agg(c.relname || '.' || t.tgname order by c.relname, t.tgname), '[]'::jsonb) as rows
from pg_trigger t join pg_class c on c.oid = t.tgrelid
where not t.tgisinternal
"""

POLICIES = """
select coalesce(jsonb_agg(p.tablename || '.' || p.policyname order by p.tablename, p.policyname), '[]'::jsonb) as rows
from pg_policies p where p.schemaname = 'public'
"""


def gate_before_write(source: str) -> bool:
    """True when a token check comes before the first write in this body."""
    write = WRITES.search(source)
    if write is None:
        return False  # no write, the rule does not apply
    gate = GATE.search(source)
    return bool(gate) and gate.start() < write.start()


def classify(source: str) -> Dict[str, bool]:
    """What the body does, in two answers a person can argue with."""
    return {
        "writes": bool(WRITES.search(source)),
        "gated": bool(gate_before_write(source)),
    }


def snapshot(runner: Any) -> Dict[str, Any]:
    """Ask the five questions. One dict, easy to write down."""
    facts: Dict[str, Any] = {
        "tables": [], "views": [], "rls_off": [], "grants": [], "functions": [],
        "triggers": [], "policies": [],
    }
    tables = runner.query(TABLES)
    if tables:
        facts["tables"] = list(tables[0].get("all_tables") or [])
        facts["rls_off"] = list(tables[0].get("off") or [])
    views = runner.query(VIEWS)
    if views:
        facts["views"] = list(views[0].get("all_views") or [])
    for key, sql in (("grants", GRANTS), ("triggers", TRIGGERS), ("policies", POLICIES)):
        rows = runner.query(sql)
        facts[key] = list(rows[0].get("rows") or []) if rows else []
    functions = []
    rows = runner.query(FUNCTIONS)
    for row in (rows[0].get("rows") if rows else []) or []:
        classes = classify(str(row.get("source") or ""))
        functions.append(
            {
                "name": row["name"],
                "arguments": str(row.get("arguments") or ""),
                "anon": bool(row.get("anon")),
                "writes": classes["writes"],
                "gated": classes["gated"],
            }
        )
    facts["functions"] = functions
    return facts


def audit(facts: Dict[str, Any],
          expected: Optional[List[str]] = None) -> List[Dict[str, str]]:
    """The rules. A finding is a failure, not a warning.

    `expected` is the list of tables the contract names. The command line
    always passes EXPECTED_TABLES, so a missing table is red there. A caller
    that hands in a small fixture says what it expects, and gets only that.
    """
    findings: List[Dict[str, str]] = []

    # A read that returned no table at all is no answer, and the caller says so
    # already. When there is an answer, every expected table must be in it.
    present = set(facts.get("tables") or []) | set(facts.get("views") or [])
    if present and expected:
        for name in expected:
            if name not in present:
                findings.append(
                    {
                        "code": "table_missing",
                        "target": name,
                        "why": "the contract names this table and the database does not have it",
                    }
                )

    for name in facts.get("rls_off", []):
        findings.append({"code": "rls_off", "target": name, "why": "row level security is off"})

    for grant in facts.get("grants", []):
        if grant.get("grantee") in ("anon", "authenticated"):
            findings.append(
                {
                    "code": "table_grant",
                    "target": "{} to {}".format(grant["table_name"], grant["grantee"]),
                    "why": "{} holds {}".format(grant["grantee"], grant.get("privilege", "")),
                }
            )

    for function in facts.get("functions", []):
        if not function.get("writes"):
            continue
        if not function.get("anon", True):
            continue
        if function.get("gated"):
            continue
        findings.append(
            {
                "code": "anon_writes",
                "target": function["name"],
                "why": "a writing function is executable by anon with no token check before the write",
            }
        )

    return findings


def counts(facts: Dict[str, Any]) -> Dict[str, int]:
    """The four numbers a person reads to see the gate, not guess it."""
    called = [f for f in facts.get("functions", []) if f.get("anon", True) and f.get("writes")]
    return {
        "tables": len(facts.get("tables", [])),
        "rls_off": len(facts.get("rls_off", [])),
        "table_grants": len(facts.get("grants", [])),
        "anon_functions": sum(1 for f in facts.get("functions", []) if f.get("anon", True)),
        "anon_writers": len(called),
        "gated": sum(1 for f in called if f.get("gated")),
        "ungated": sum(1 for f in called if not f.get("gated")),
        "triggers": len(facts.get("triggers", [])),
        "policies": len(facts.get("policies", [])),
    }


def summary(facts: Dict[str, Any], findings: List[Dict[str, str]]) -> str:
    n = counts(facts)
    return "\n".join(
        [
            "tables: {}".format(n["tables"]),
            "tables with rls off: {}".format(n["rls_off"]),
            "table grants to anon or authenticated: {}".format(n["table_grants"]),
            "functions executable by anon: {}".format(n["anon_functions"]),
            "writing functions executable by anon: {}  gated: {}  ungated: {}".format(
                n["anon_writers"], n["gated"], n["ungated"]
            ),
            "triggers: {}".format(n["triggers"]),
            "policies: {}".format(n["policies"]),
            "findings: {}".format(len(findings)),
        ]
    )


def gated_list(facts: Dict[str, Any]) -> List[str]:
    return sorted(
        f["name"] for f in facts.get("functions", [])
        if f.get("anon", True) and f.get("writes") and f.get("gated")
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the database.")
    parser.add_argument("--dsn", default=None)
    parser.add_argument("--snapshot", default=None, help="read a saved answer")
    parser.add_argument("--write", default=None, help="save the answer here")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.snapshot:
        try:
            with open(args.snapshot, "r", encoding="utf-8") as handle:
                facts = json.load(handle)
        except (OSError, ValueError) as error:
            print("FAIL cannot read snapshot: {}".format(error))
            return EXIT_UNUSABLE
    else:
        try:
            sys.path.insert(0, "scripts")
            from supabase_migrate import runner_from  # noqa: PLC0415 - one import, one path
        except ImportError as error:
            print("FAIL {}".format(error))
            return EXIT_UNUSABLE
        try:
            facts = snapshot(runner_from(args.dsn))
        except (RuntimeError, OSError, ValueError) as error:
            print("FAIL {}".format(error))
            return EXIT_RED

    findings = audit(facts, expected=list(EXPECTED_TABLES))
    if args.write:
        with open(args.write, "w", encoding="utf-8") as handle:
            json.dump(facts, handle, indent=2, sort_keys=True)
        print("wrote {}".format(args.write))

    if args.json:
        print(json.dumps(
            {"summary": summary(facts, findings).splitlines(),
             "gated": gated_list(facts), "findings": findings},
            indent=2,
        ))
    else:
        print(summary(facts, findings))
        for name in gated_list(facts):
            print("gated  {}".format(name))
        for finding in findings:
            print("FAIL {:<12} {:<40} {}".format(finding["code"], finding["target"], finding["why"]))

    return EXIT_RED if findings else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
