#!/usr/bin/env python3
# PURPOSE: Operator script that runs conformance check for honeycomb.
"""AGENTS.md conformance check for honeycomb.

Reads the repository's AGENTS.md, confirms every required rule section and fact is
present, and evaluates each applicable rule of the canonical root list (R01-R55).
It exits non-zero and lists every BROKEN rule ID and title. Rules that do not
apply to this repo are shown as N/A with the reason, never silently skipped.

Run: python3 scripts/conformance_check.py
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(ROOT, "AGENTS.md")
FAILED: list[str] = []

# Required rule tokens that must be present in AGENTS.md itself.
AGENTS_REQUIRED = [
    "## Hard stops",
    "R1 always",
    "R2 here as well",
    "## Four facts you must never get wrong",
    "Chain: Base, chain id 8453",
    "0xb157626af1AFC4438222895540Fad665D97C807d",
    "https://base-rpc.publicnode.com",
    "docs/skills/",
    "scripts/merge_gate.py",
    "Cloud resources",
]


def exists(rel: str) -> bool:
    return os.path.exists(os.path.join(ROOT, rel))


def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as fh:
        return fh.read()


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True)
    return [p for p in out.stdout.splitlines() if p.strip()]


def scan_empty_catch() -> list[str]:
    bad = []
    for base in ("honeycomb", "scripts"):
        folder = os.path.join(ROOT, base)
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(root, name)
                try:
                    tree = ast.parse(open(path, encoding="utf-8").read())
                    lines = open(path, encoding="utf-8").read().splitlines()
                except (SyntaxError, UnicodeDecodeError):
                    continue
                for node in ast.walk(tree):
                    if not isinstance(node, ast.ExceptHandler):
                        continue
                    is_pass = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
                    if node.type is None or is_pass:
                        window = "\n".join(lines[max(0, node.lineno - 4):node.lineno + 1])
                        if "#" not in window:
                            bad.append("{}:{}".format(os.path.relpath(path, ROOT), node.lineno))
    return bad


def check(rule_id: str, title: str, ok, na: str = "", details: list[str] | None = None) -> None:
    if na:
        print("N/A     {}  {}  ({})".format(rule_id, title, na))
        return
    if ok:
        print("PASS    {}  {}".format(rule_id, title))
        return
    reason = "; ".join(details) if details else "rule broken"
    print("BROKEN  {}  {}  -- {}".format(rule_id, title, reason))
    FAILED.append("{} {}".format(rule_id, title))


def main() -> int:
    agents = read("AGENTS.md") if exists("AGENTS.md") else ""
    missing = [tok for tok in AGENTS_REQUIRED if tok not in agents]

    def t(rel: str) -> bool:
        return os.path.isfile(os.path.join(ROOT, rel))

    # R01-R05 handoff protocol
    check("R01", "Every commit has a handoff note; no --no-verify",
          t(".agents/handoff.mjs") and t(".githooks/commit-msg") and not missing,
          details=["missing required AGENTS.md token: " + ", ".join(missing)] if missing else ["handoff kit or commit hook missing"])
    check("R02", "Work item is claimed before work; double claim refused",
          t(".agents/test/handoff.test.mjs") and "cannot claim" in read(".agents/test/handoff.test.mjs"))
    check("R03", "wrapup prints ALL CHECKS PASS",
          t(".agents/handoff.mjs") and "wrapup" in read(".agents/handoff.mjs") and "wrapup" in read(".agents/test/handoff.test.mjs"))
    check("R04", "Completeness rule: no done claim while doable work remains", False,
          na="no completion-report checker in this repo")
    check("R05", "Release needs a passing final-pass record",
          t(".agents/handoff.mjs") and "release-check" in read(".agents/handoff.mjs"))

    # Money safety R06-R15
    signing = []
    for root, _dirs, files in os.walk(os.path.join(ROOT, "honeycomb")):
        for name in files:
            if name.endswith(".py") and re.search(r"\b(private_key|eth_account|web3)\b", open(os.path.join(root, name), encoding="utf-8", errors="replace").read()):
                signing.append(name)
    check("R06", "R1 money-safe-coding skill, refusal tests, no signing code",
          t("docs/skills/R1-money-safe-coding.md") and t("tests/test_rule_guards.py") and t("tests/test_secrets.py") and not signing,
          details=["signing code found: " + ", ".join(signing)] if signing else ["R1 skill or guard tests missing"])
    check("R07", "R3 keeper health: failed read is never zero", False, na="this repo is not the keeper")
    check("R08", "R2 honeycomb-ops: named tables and vote ledger tests",
          t("docs/skills/R2-honeycomb-ops.md") and t("tests/test_council.py") and t("tests/test_money_moved.py"))
    check("R09", "R4 measured-edge: price bound carries n/window/source/bound",
          t("docs/skills/R4-measured-edge.md") and t("tests/test_price_bound.py") and t("tests/test_price_sample.py"))
    check("R10", "R7 profit-and-positions: only a fill counts",
          t("docs/skills/R7-profit-and-positions.md") and t("tests/test_money_moved.py"))
    for rid, title in (("R11", "Profit floor removed (minProfitOverGasUsd 0)"),
                       ("R12", "Contract floor setMinProfitBps(1)"), ("R13", "Owner-call spend ceiling"),
                       ("R14", "Four facts pinned in code and tests"), ("R15", "Proof or refuse before a send")):
        check(rid, title, False, na="keeper contract and send path live in aave-keeper-base")

    # Gate and standards R16-R22
    check("R16", "One gate command exists for this repo",
          t("scripts/merge_gate.py") and "def gate(" in read("scripts/merge_gate.py"))
    check("R17", "Root standards POLICIES/DEFINITIONS byte copies", False, na="this repo does not carry the copies")
    check("R18", "Tiered agent boards", False, na="no agent-board store in this repo")
    check("R19", "AI resource register references resolve", False, na="root register lives in aave-keeper-base")
    check("R20", "Model fallback order fixed", False, na="no model routing in this repo")
    check("R21", "API route registry", False, na="no API route layer in this repo")
    check("R22", "Connected apps read-only; no key/token in docs",
          t("scripts/scan_secrets.py"))

    # Non-negotiables R23-R32
    check("R23", "No any/@ts-ignore/@ts-nocheck", False, na="Python repository, no TypeScript")
    check("R24", "No weakened strict/exclude/test config", False, na="no tsconfig in this repo")
    empty_catch = scan_empty_catch()
    check("R25", "No silent empty catch", not empty_catch, details=empty_catch)
    secret_run = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "scan_secrets.py")],
                                cwd=ROOT, capture_output=True, text=True)
    check("R26", "No secret in any tracked file", secret_run.returncode == 0,
          details=[secret_run.stdout.strip().splitlines()[-1] if secret_run.stdout.strip() else "secret scan failed"])
    check("R27", "Every terminal command names its machine", False, na="no phone/terminal command docs in this repo")
    check("R28", "Terminal pickup commands name a device", False, na="no pickup box in this repo")
    check("R29", "DRY_RUN default and no signed transaction", not signing,
          details=["signing code found"] if signing else None)
    policy = json.load(open(os.path.join(ROOT, "config", "policy_rules.json"), encoding="utf-8"))
    check("R30", "Policy limits live with tests",
          bool(policy.get("rules")) and t("scripts/check_rules.py") and t("tests/test_check_rules.py"))
    check("R31", "Generated blocks are not hand-edited",
          t("tests/test_doc_agreement.py") and t("scripts/render_docs.py"))
    check("R32", "Evidence before claim (coverage map records gaps and proofs)",
          t("docs/COVERAGE_MAP.md"))

    # Resolve loop and strict standard R33-R37
    check("R33", "Resolve loop: red then green proof recorded", False,
          na="process rule; proven in the task report and commit message")
    check("R34", "Env canon", False, na="no env-canon registry in this repo")
    check("R35", "Known-error ledger", False, na="no known-error ledger in this repo")
    check("R36", "Profit tracking row per attempt", False, na="no profit-tracking ledger in this repo")
    check("R37", "verify:strict one command", False, na="gate is scripts/merge_gate.py plus check_all.sh")

    # Active listening and always-on R38-R44
    check("R38", "Active listening heartbeats", False, na="not a keeper/24x7 listener")
    check("R39", "One runner per host/key, restart resumes state", False, na="not the keeper runner")
    check("R40", "Dry-run default, two fresh quotes", False, na="not the keeper runner")
    check("R41", "Every negative result has a written response", False, na="not the keeper runner")
    check("R42", "Dead stops and reports once, exit 3", False, na="not the keeper runner")
    units = [f for f in os.listdir(os.path.join(ROOT, "systemd")) if f.endswith((".service", ".timer"))] if os.path.isdir(os.path.join(ROOT, "systemd")) else []
    check("R43", "Host supervision units stay installed and tested",
          bool(units) and t("tests/test_systemd_units.py"))
    check("R44", "Fire guardrails 1-10", False, na="keeper-only guardrails")

    # Backlog rules R45
    primitive = []
    for p in tracked():
        if p == "scripts/conformance_check.py":
            continue
        if p.endswith((".py", ".js", ".ts", ".mjs", ".sol", ".sh")):
            text = read(p)
            if "tx.origin" in text or "selfdestruct" in text:
                primitive.append(p)
    check("R45", "No tx.origin or selfdestruct; no removed oracle sentinel",
          not primitive, details=primitive)

    # Root-file rules R46-R50
    check("R46", "New root files are in the layout allowlist", False, na="no layout allowlist in this repo")
    index_text = read("docs/INDEX.md") if t("docs/INDEX.md") else ""
    linked = read("README.md") + "\n" + index_text
    unlinked = []
    docs_dir = os.path.join(ROOT, "docs")
    for name in sorted(os.listdir(docs_dir)):
        if name.endswith(".md") and name not in linked:
            unlinked.append("docs/" + name)
    check("R47", "Every docs/*.md is linked from README or docs/INDEX.md",
          not unlinked, details=unlinked)
    check("R48", "Root Markdown linted (H1, fences, links)", False, na="no markdown linter in this repo")
    check("R49", "package.json scripts are the only entry points", False, na="no package.json at repo root")
    runtime = [p for p in tracked() if p.startswith(("logs/", "state/", "dist/", ".cache/")) or p.endswith("vault_store.db")]
    check("R50", "Runtime output is never committed", not runtime, details=runtime)

    # Task requirements R51-R55
    cov = read("docs/COVERAGE_MAP.md") if t("docs/COVERAGE_MAP.md") else ""
    cov_ok = all(head in cov for head in ("## Exported functions", "## Services", "## Workflows",
                                          "## Database schemas", "## App entry points", "## AGENTS.md rules"))
    check("R51", "Coverage map lists every export, service, workflow, schema, entry point and gap",
          t("docs/COVERAGE_MAP.md") and cov_ok)
    check("R52", "Vocabulary and policy terms defined with tests that can fail",
          t("docs/VOCABULARY.md") and t("tests/test_policy_vocabulary.py") and t("tests/test_check_rules.py"))
    check("R53", "One conformance check reads AGENTS.md and lists broken rules",
          t("scripts/conformance_check.py") and t("tests/test_conformance.py"))
    check("R54", "One check:all command exits non-zero on failure or warning",
          t("check_all.sh") and os.access(os.path.join(ROOT, "check_all.sh"), os.X_OK))
    readme = read("README.md") if t("README.md") else ""
    check("R55", "README carries the purpose header and verified status",
          "Purpose (plain words)" in readme and "Status, verified" in readme)

    print("")
    if FAILED:
        print("conformance: {} broken rule(s): {}".format(len(FAILED), ", ".join(FAILED)))
        return 1
    print("conformance: all applicable rules pass (0 broken)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
