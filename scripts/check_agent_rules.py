#!/usr/bin/env python3
# PURPOSE: Operator script that runs check agent rules for honeycomb.
"""check-agent-rules.py — fails when the agent rules and the tree disagree.

Run with no arguments from the repository root:

    python3 scripts/check_agent_rules.py

Exit 0 means the tree is consistent. Exit 1 means it is not, and every failure
prints as `path:line: message`.

It fails when:

  1. the root AGENTS.md is missing;
  2. a folder that holds a money path has no AGENTS.md;
  3. an AGENTS.md or TRIGGERS.md points at a file that does not exist;
  4. a rule id in docs/skills/TRIGGERS.md has no file under docs/skills/;
  5. an AGENTS.md states a chain id or a contract address that the repo's own
     config, catalog or code does not contain.
  6. the shared skill blocks (STRICT-MODE.md, CLOUD-RESOURCES.md) are not
     byte-identical across the six repos;
  7. a skill file named in a link in TRIGGERS.md does not exist.

Standard library only. It reads. It writes nothing.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys

CONFIG = {"moneyFolders": ["honeycomb","scripts","canon"], "authority": ["config/council.json","config/council/chains.json","honeycomb/candles.py"]}

ROOT = os.getcwd()
SKILLS = "docs/skills"
TRIGGERS = "docs/skills/TRIGGERS.md"
RULE_NAMES = ["", "money-safe-coding", "honeycomb-ops", "keeper-health-and-repair",
              "measured-edge", "doc-to-policy", "chain-onboarding", "profit-and-positions"]

# A chain name in the code is evidence of its numeric id.
CHAIN_NAMES = [("base mainnet", "8453"), ("arbitrum one", "42161"), ("arbitrum", "42161"),
               ("base", "8453"), ("optimism", "10"), ("polygon", "137"),
               ("avalanche", "43114"), ("bnb", "56")]
CHAIN_IDS = ["8453", "42161", "11155111", "43114", "137", "56", "324"]

SKIP_DIRS = {".git", "node_modules", "lib", "out", "dist", "__pycache__", ".venv", "venv"}

failures = []


def fail(path, line, message):
    failures.append(f"{path}:{line}: {message}")


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        return handle.read()


def line_of(text, index):
    return text[:index].count("\n") + 1


def exists(path):
    return os.path.exists(os.path.join(ROOT, path))


def agent_files():
    found = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in names:
            if name == "AGENTS.md":
                found.append(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, "/"))
    return sorted(found)


# 1. the root file
if not exists("AGENTS.md"):
    fail("AGENTS.md", 1, "missing: the repository root has no AGENTS.md")

# 2. every money folder has a local contract
for folder in CONFIG["moneyFolders"]:
    if not exists(folder):
        fail(folder, 1, "money folder does not exist — update CONFIG['moneyFolders']")
        continue
    local = f"{folder}/AGENTS.md"
    if not exists(local):
        fail(local, 1, f"missing: {folder}/ holds a money path, a vote path, a doc ingest or a scanner")

# 3. a pointer must land on a file
if not exists(TRIGGERS):
    fail(TRIGGERS, 1, "missing: every repo carries a trigger table")

files = [TRIGGERS] + agent_files()
files = [f for f in files if exists(f)]
POINTER = re.compile(r"(?:^|[\s(`'\"])((?:[\w.-]+/)*[\w.-]*AGENTS\.md|docs/skills/[\w.-]+\.md)", re.M)

for path in files:
    text = read(path)
    for match in POINTER.finditer(text):
        target = match.group(1)
        if not exists(target):
            fail(path, line_of(text, match.start()), f"points at {target}, which does not exist")

# 4. every rule id in the trigger table has a rule file
if exists(TRIGGERS):
    if not exists(SKILLS):
        fail(SKILLS, 1, "missing: the long-form rule files")
    else:
        text = read(TRIGGERS)
        ids = sorted({m.group(1) for m in re.finditer(r"\bR([1-7])\b", text)})
        names = os.listdir(os.path.join(ROOT, SKILLS))
        for rid in ids:
            prefix = f"R{rid}-"
            if not any(n.startswith(prefix) and n.endswith(".md") for n in names):
                line = next((i + 1 for i, l in enumerate(text.split("\n")) if f"R{rid}" in l), 1)
                fail(TRIGGERS, line, f"names R{rid} but {SKILLS}/R{rid}-{RULE_NAMES[int(rid)]}.md is missing")

# 5. the facts in a doc are the facts in the repo
addresses = set()
chains = set()
for path in CONFIG["authority"]:
    if not exists(path):
        fail(path, 1, "authority file does not exist — update CONFIG['authority']")
        continue
    text = read(path).lower()
    addresses.update(re.findall(r"0x[0-9a-f]{40}", text))
    for name, cid in CHAIN_NAMES:
        if name in text:
            chains.add(cid)
    chains.update(re.findall(r'"chain_?id"\s*:\s*"?(\d+)"?', text))

authority = ", ".join(CONFIG["authority"])
for path in files:
    text = read(path)
    for match in re.finditer(r"0x[0-9a-fA-F]{40}", text):
        if match.group(0).lower() not in addresses:
            fail(path, line_of(text, match.start()), f"address {match.group(0)} is not in {authority}")
    for match in re.finditer(r"\b(8453|42161|11155111|43114|137|56|324)\b", text):
        if match.group(1) not in chains:
            fail(path, line_of(text, match.start()), f"chain id {match.group(1)} is not in {authority}")
    for match in re.finditer(r"chain id\s+`?(\d+)`?", text, re.I):
        if match.group(1) in CHAIN_IDS and match.group(1) not in chains:
            fail(path, line_of(text, match.start()), f"chain id {match.group(1)} is not in {authority}")

# 6. the shared skill blocks are the same in all six repos
SHARED = ["docs/skills/STRICT-MODE.md", "docs/skills/CLOUD-RESOURCES.md"]
SIBLINGS = ["honeycomb", "honeycomb-cells", "honeycomb-mcp-server",
            "chronos-console", "chronos-arb-contracts", "aave-keeper-base"]


def digest(path):
    with open(os.path.join(ROOT, path), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


shared = {}
for shared_path in SHARED:
    if not exists(shared_path):
        fail(shared_path, 1, "missing: the shared block every repo carries")
    else:
        shared[shared_path] = digest(shared_path)

compared = 0
for sibling in SIBLINGS:
    folder = os.path.join(ROOT, "..", sibling)
    if not os.path.isdir(folder) or os.path.basename(ROOT) == sibling:
        continue
    for shared_path, sha in shared.items():
        other = os.path.join(folder, shared_path)
        if not os.path.exists(other):
            fail(shared_path, 1, f"missing in the sibling repo {sibling}")
            continue
        with open(other, "rb") as handle:
            other_sha = hashlib.sha256(handle.read()).hexdigest()
        if other_sha != sha:
            fail(shared_path, 1, f"differs from {sibling}/{shared_path}: {sha[:12]} here, {other_sha[:12]} there")
    compared += 1

# 7. every skill file named in the trigger table exists
if exists(TRIGGERS):
    text = read(TRIGGERS)
    for match in re.finditer(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)", text):
        target = os.path.normpath(os.path.join(SKILLS, match.group(1))).replace(os.sep, "/")
        if not exists(target):
            fail(TRIGGERS, line_of(text, match.start()), f"points at {target}, which does not exist")

if shared:
    line = " · ".join(f"{os.path.basename(p)} {s[:12]}" for p, s in shared.items())
    print(f"shared: {line} ({compared} sibling repo(s) compared)")

# 8. every rule this repo carries has a test that can fail
# Chenzo's standing rule: a rule with no test is a defect. The map and its
# canary live in scripts/check-rule-tests.mjs, so this file asks that one, and
# reports its lines here rather than printing two different answers.
RULE_TESTS = "scripts/check-rule-tests.mjs"
if not exists(RULE_TESTS):
    fail(RULE_TESTS, 1, "missing: the rule-test gate that proves every rule has a test")
else:
    try:
        done = subprocess.run(["node", RULE_TESTS], cwd=ROOT, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        fail(RULE_TESTS, 1, "could not run: {}".format(error))
    else:
        if done.returncode != 0:
            for line in (done.stderr or done.stdout or "").strip().splitlines():
                fail(RULE_TESTS, 1, line.strip())

# report
if failures:
    for failure in failures:
        print(failure, file=sys.stderr)
    print(f"check-agent-rules: {len(failures)} failure(s)", file=sys.stderr)
    sys.exit(1)
print(f"check-agent-rules: ok — {len(files)} rule file(s), {len(CONFIG['moneyFolders'])} money folder(s)")
