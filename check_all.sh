#!/usr/bin/env bash
# PURPOSE: Check:all for honeycomb — every check, non-zero on any failure or warning.
# check:all for honeycomb — every check, non-zero on any failure or warning.
set -uo pipefail
cd "$(dirname "$0")"
fail=0

run() {
  local name="$1"; shift
  local log
  log="$(mktemp)"
  "$@" >"$log" 2>&1
  local code=$?
  if grep -Eq '(^|[[:space:]])(WARNING|Warning)([[:space:]:]|$)|[A-Za-z]+Warning:' "$log"; then
    echo "FAIL  $name (warning in output)"
    grep -E '(^|[[:space:]])(WARNING|Warning)([[:space:]:]|$)|[A-Za-z]+Warning:' "$log" | head -5
    code=1
  fi
  if [ "$code" -ne 0 ]; then
    echo "FAIL  $name exit $code"
    tail -20 "$log"
    fail=1
  else
    echo "PASS  $name exit 0"
  fi
  rm -f "$log"
}

run "unit tests (-X dev -W error)" python3 -X dev -W error -m unittest discover -s tests
run "handoff kit tests" node --test .agents/test/handoff.test.mjs
run "agent rules guard" python3 scripts/check_agent_rules.py
run "rule tests guard" node scripts/check-rule-tests.mjs
run "secret scan" python3 scripts/scan_secrets.py
run "conformance check" python3 scripts/conformance_check.py
run "merge gate" python3 scripts/merge_gate.py

if [ "$fail" -ne 0 ]; then
  echo "check:all FAILED"
  exit 1
fi
echo "check:all PASSED"
exit 0
