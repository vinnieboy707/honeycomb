#!/usr/bin/env python3
# PURPOSE: Operator script that runs run chaos suite for honeycomb.
"""Run the whole chaos suite for real and print one summary table.

    python3 scripts/run_chaos_suite.py

Each script starts its own server on a free port, measures something, and exits
0 only when the measured behaviour matches the runbook. Safe to re-run.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUITE = [
    ("sqlite lock storm", ["scripts/chaos/sqlite_lock_storm.py",
                           "--threads", "8", "--writes", "50"]),
    ("port collision failover", ["scripts/chaos/port_collision.py"]),
    ("rate limit flood", ["scripts/chaos/rate_limit_flood.py"]),
]


def main() -> int:
    print("honeycomb chaos suite — {}".format(ROOT))
    print("=" * 68)
    results = []
    started_all = time.perf_counter()
    for name, script in SUITE:
        print("\n>>> {}  ({})".format(name, " ".join(script)))
        started = time.perf_counter()
        proc = subprocess.run([sys.executable] + script, cwd=ROOT,
                              capture_output=True, text=True)
        elapsed = time.perf_counter() - started
        output = (proc.stdout or "") + (proc.stderr or "")
        print(output.rstrip())
        results.append((name, proc.returncode, elapsed))

    print("\n" + "=" * 68)
    print("{:<28} {:>8} {:>10}".format("scenario", "result", "seconds"))
    print("-" * 68)
    failures = 0
    for name, code, elapsed in results:
        verdict = "PASS" if code == 0 else ("SKIP" if code == 2 else "FAIL")
        if code not in (0, 2):
            failures += 1
        print("{:<28} {:>8} {:>10.2f}".format(name, verdict, elapsed))
    print("-" * 68)
    print("{:.2f}s total · {} scenario(s) failed".format(
        time.perf_counter() - started_all, failures))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
