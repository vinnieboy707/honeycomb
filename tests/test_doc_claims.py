# PURPOSE: Test file that checks test doc claims for honeycomb.
"""No doc may claim CI gates this repo, and no missing credential may read green.

Two claims that cost money when they are wrong:

  1. that a push is checked by CI. On this account no runner is assigned, so a
     job starts nowhere and the only gate is `scripts/merge_gate.py`.
  2. that `scripts/fee_consistency.py` passing means the fee rows agree. Without
     credentials it exits 2 with `db_unavailable`, which is a missing read.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A present-tense claim that CI gates, runs or blocks something. The word CI
# must be the subject: "CI gates", "CI runs", "CI will fail". A plan ("make CI
# run") and a note about a past run ("the CI's first run will be red") are not
# claims that CI gates anything.
GATING = re.compile(
    r"(?<!make )(?<!let )\bCI\b(?:'s)?\s+"
    r"(?:(?:is|are|must|will|can|does)\s+)?"
    r"(gates?|gated|blocks|blocking|protects?|approves?|requires?|runs|checks|verifies|passes|fails)\b",
    re.IGNORECASE,
)

# A sentence that also says out loud that no runner exists is the honest form.
QUALIFIED = ("no runner", "0 steps", "never", "cannot", "does not", "absent",
             "locked", "billing", "local gate", "merge_gate", "without",
             "not ", "none is", "records a run")

FEE_WORDS = ("db_unavailable", "missing credential")


def documents():
    found = ["AGENTS.md", "honeycomb/AGENTS.md", "scripts/AGENTS.md", "canon/AGENTS.md"]
    found += [os.path.relpath(path, ROOT) for path in
              sorted(glob.glob(os.path.join(ROOT, "docs", "*.md")))]
    found += [os.path.relpath(path, ROOT) for path in
              sorted(glob.glob(os.path.join(ROOT, "docs", "skills", "*.md")))]
    return [path for path in found if os.path.isfile(os.path.join(ROOT, path))]


class TestNoDocClaimsCIGates(unittest.TestCase):
    def test_no_page_says_ci_gates_this_repo(self):
        offenders = []
        for path in documents():
            with open(os.path.join(ROOT, path), "r", encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if "CI" not in line:
                        continue
                    if not GATING.search(line):
                        continue
                    lowered = line.lower()
                    if any(word in lowered for word in QUALIFIED):
                        continue
                    offenders.append("{}:{}: {}".format(path, number, line.strip()[:120]))
        self.assertEqual(offenders, [], "a page claims CI gates this repo")

    def test_the_rule_is_stated_somewhere(self):
        with open(os.path.join(ROOT, "AGENTS.md"), "r", encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("no runner", text.lower())
        self.assertIn("merge_gate.py", text)


class TestTheFeeCheckIsNotAGreen(unittest.TestCase):
    def test_the_doc_says_a_missing_credential_is_not_a_pass(self):
        with open(os.path.join(ROOT, "scripts", "AGENTS.md"), "r", encoding="utf-8") as handle:
            text = handle.read()
        for word in FEE_WORDS:
            self.assertIn(word, text)

    def test_the_check_exits_2_with_db_unavailable_when_the_key_is_missing(self):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("SUPABASE_") and key != "NEXT_PUBLIC_SUPABASE_URL"}
        done = subprocess.run([sys.executable, "scripts/fee_consistency.py"],
                              cwd=ROOT, capture_output=True, text=True, env=env,
                              timeout=120)
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("db_unavailable", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
