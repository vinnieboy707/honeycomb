# PURPOSE: Test file that checks test solana archive for honeycomb.
"""Tests for the sourcing check on canon/solana/.

The point of these tests: a number with no URL or no fetch date must turn the
check red, and a deliberately broken copy of the real archive must turn it red
too. If a broken copy could pass, the check would only be a claim about itself.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_solana_archive as gate  # noqa: E402

ARCHIVE = os.path.join(ROOT, "canon", "solana")

CLAIMS_HEAD = (
    "| # | Claim | Value | Source URL | Fetched |\n"
    "| --- | --- | --- | --- | --- |\n"
)
INDEX_HEAD = (
    "| # | Source | URL | Fetched | One line: what it teaches |\n"
    "| --- | --- | --- | --- | --- |\n"
)
GOOD_CLAIM = ("| A1 | Base fee per signature | 5,000 lamports | "
              "https://solana.com/docs/core/fees | 2026-12-13 |\n")
GOOD_INDEX = ("| 1 | Solana docs — Fees | https://solana.com/docs/core/fees | "
              "2026-12-13 | the two-part fee model |\n")


def write(directory, name, body):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


def mini_archive(claims=None, index=None):
    """A small archive in a fresh directory: claims and index as given."""
    directory = tempfile.mkdtemp()
    write(directory, "claims.md",
          CLAIMS_HEAD + (GOOD_CLAIM if claims is None else claims))
    write(directory, "00-index.md",
          INDEX_HEAD + (GOOD_INDEX if index is None else index))
    return directory


def cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def set_cell(line, column, value):
    parts = cells(line)
    parts[column] = value
    return "| " + " | ".join(parts) + " |\n"


def replace_row(path, prefix, column, value):
    """Change one cell of the first row that starts with prefix. Returns the id."""
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.readlines()
    for index, line in enumerate(lines):
        if line.strip().startswith(prefix):
            lines[index] = set_cell(line, column, value)
            with open(path, "w", encoding="utf-8") as handle:
                handle.writelines(lines)
            return cells(line)[0]
    raise AssertionError("no row starts with {!r}".format(prefix))


def run_main(*argv):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = gate.main(list(argv))
    return code, buffer.getvalue()


class TestTheRealArchive(unittest.TestCase):
    def test_every_claim_has_a_url_and_a_date_and_every_source_a_url(self):
        findings = gate.check(ARCHIVE)
        self.assertEqual(findings, [],
                         "the archive drifted: {}".format(findings[:3]))

    def test_the_archive_has_many_rows_so_a_pass_is_not_vacuous(self):
        claims = os.path.join(ARCHIVE, "claims.md")
        with open(claims, "r", encoding="utf-8") as handle:
            rows = [line for line in handle if gate.CLAIM_ROW.match(line.strip())]
        self.assertGreater(len(rows), 50)

    def test_the_exit_code_is_zero(self):
        code, output = run_main("--archive", ARCHIVE)
        self.assertEqual(code, 0, output)


class TestAClaim(unittest.TestCase):
    def findings(self, claims):
        directory = mini_archive(claims=claims)
        return gate.check_claims(os.path.join(directory, "claims.md"))

    def test_a_claim_with_no_url_fails(self):
        row = set_cell(GOOD_CLAIM, 3, "")
        found = self.findings(row)
        self.assertEqual([f["code"] for f in found], ["claim_without_url"])
        self.assertEqual(found[0]["where"], "A1")

    def test_a_claim_with_a_url_that_is_not_a_url_fails(self):
        row = set_cell(GOOD_CLAIM, 3, "solana docs")
        self.assertEqual([f["code"] for f in self.findings(row)],
                         ["claim_without_url"])

    def test_a_claim_with_no_fetch_date_fails(self):
        row = set_cell(GOOD_CLAIM, 4, "")
        found = self.findings(row)
        self.assertEqual([f["code"] for f in found], ["claim_without_date"])
        self.assertEqual(found[0]["where"], "A1")

    def test_a_claim_with_an_em_dash_date_fails(self):
        row = set_cell(GOOD_CLAIM, 4, gate.NONE)
        self.assertEqual([f["code"] for f in self.findings(row)],
                         ["claim_without_date"])

    def test_a_date_that_is_not_a_real_day_fails(self):
        row = set_cell(GOOD_CLAIM, 4, "2026-02-31")
        found = self.findings(row)
        self.assertEqual([f["code"] for f in found], ["claim_bad_date"])

    def test_a_date_with_a_time_is_accepted(self):
        row = set_cell(GOOD_CLAIM, 4, "2026-12-13 05:34:34 UTC")
        self.assertEqual(self.findings(row), [])

    def test_a_url_with_a_source_note_is_accepted(self):
        row = set_cell(GOOD_CLAIM, 3,
                       "https://solana.com/docs/core/fees (src repo `core/fees/index.mdx`)")
        self.assertEqual(self.findings(row), [])

    def test_same_as_another_claim_is_resolved(self):
        second = ("| A2 | Base fee burned | 50% | same as A1 | 2026-12-13 |\n")
        self.assertEqual(self.findings(GOOD_CLAIM + second), [])

    def test_a_reference_to_a_claim_that_is_not_there_fails(self):
        row = "| A2 | Base fee burned | 50% | same as Z9 | 2026-12-13 |\n"
        found = self.findings(GOOD_CLAIM + row)
        self.assertEqual([f["code"] for f in found], ["claim_source_unknown"])
        self.assertEqual(found[0]["where"], "A2")

    def test_a_reference_to_a_claim_with_no_url_fails(self):
        broken = set_cell(GOOD_CLAIM, 3, "")
        row = "| A2 | Base fee burned | 50% | same as A1 | 2026-12-13 |\n"
        found = self.findings(broken + row)
        self.assertEqual(sorted(f["where"] for f in found), ["A1", "A2"])
        self.assertEqual({f["code"] for f in found}, {"claim_without_url"})

    def test_a_reference_loop_fails(self):
        first = set_cell(GOOD_CLAIM, 3, "same as A2")
        second = "| A2 | Base fee burned | 50% | same as A1 | 2026-12-13 |\n"
        found = self.findings(first + second)
        self.assertEqual({f["code"] for f in found}, {"claim_source_loop"})
        self.assertEqual({f["where"] for f in found}, {"A1", "A2"})

    def test_a_row_that_says_the_source_gives_none_may_carry_no_source(self):
        row = ("| A7 | Typical priority fee | **the source gives none** | "
               + gate.NONE + " | " + gate.NONE + " |\n")
        self.assertEqual(self.findings(row), [])

    def test_a_row_with_no_source_must_say_so_in_words(self):
        row = ("| A7 | Typical priority fee | small | "
               + gate.NONE + " | " + gate.NONE + " |\n")
        codes = [f["code"] for f in self.findings(row)]
        self.assertIn("claim_without_url", codes)

    def test_a_row_with_the_wrong_number_of_cells_fails(self):
        row = "| A9 | short row | 1 | 2026-12-13 |\n"
        codes = [f["code"] for f in self.findings(row)]
        self.assertIn("bad_row_shape", codes)
        self.assertNotIn("A9", [f["where"] for f in self.findings(GOOD_CLAIM + row)
                                if f["code"] != "bad_row_shape"])

    def test_the_same_id_twice_fails(self):
        found = self.findings(GOOD_CLAIM + GOOD_CLAIM)
        self.assertEqual([f["code"] for f in found], ["duplicate_claim_id"])

    def test_an_empty_table_fails_rather_than_passing_quietly(self):
        self.assertEqual([f["code"] for f in self.findings("")],
                         ["no_claim_rows"])


class TestAnIndexSource(unittest.TestCase):
    def findings(self, index):
        directory = mini_archive(index=index)
        return gate.check_index(os.path.join(directory, "00-index.md"))

    def test_a_source_with_no_url_fails(self):
        row = set_cell(GOOD_INDEX, 2, "")
        found = self.findings(row)
        self.assertEqual([f["code"] for f in found], ["index_source_without_url"])
        self.assertIn("source 1", found[0]["where"])

    def test_a_source_with_a_relative_url_fails(self):
        row = set_cell(GOOD_INDEX, 2, "/docs/core/fees")
        self.assertEqual([f["code"] for f in self.findings(row)],
                         ["index_source_without_url"])

    def test_an_empty_index_fails_rather_than_passing_quietly(self):
        self.assertEqual([f["code"] for f in self.findings("")],
                         ["no_source_rows"])


class TestADeliberatelyBrokenCopy(unittest.TestCase):
    """The red case: the real archive, copied, then broken on purpose."""

    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.copy = os.path.join(self.directory, "solana")
        shutil.copytree(ARCHIVE, self.copy)

    def test_the_copy_starts_clean(self):
        self.assertEqual(gate.check(self.copy), [],
                         "the copy was already red before it was broken")

    def test_a_claim_that_lost_its_url_turns_the_copy_red(self):
        claim_id = replace_row(os.path.join(self.copy, "claims.md"),
                               "| A1 |", 3, "")
        findings = gate.check(self.copy)
        self.assertTrue(findings, "a claim with no URL passed")
        self.assertIn(claim_id, [f["where"] for f in findings])
        self.assertIn("claim_without_url", [f["code"] for f in findings])

    def test_a_claim_that_lost_its_date_turns_the_copy_red(self):
        claim_id = replace_row(os.path.join(self.copy, "claims.md"),
                               "| H13 |", 4, "")
        findings = gate.check(self.copy)
        self.assertTrue(findings, "a claim with no fetch date passed")
        self.assertIn(claim_id, [f["where"] for f in findings])
        self.assertIn("claim_without_date", [f["code"] for f in findings])

    def test_an_index_source_that_lost_its_url_turns_the_copy_red(self):
        source_id = replace_row(os.path.join(self.copy, "00-index.md"),
                                "| 12 |", 2, "no-url")
        findings = gate.check(self.copy)
        self.assertTrue(findings, "an index source with no URL passed")
        self.assertTrue(any(f["where"].startswith("source {}".format(source_id))
                            for f in findings),
                        "the finding does not name source {}".format(source_id))
        self.assertIn("index_source_without_url", [f["code"] for f in findings])

    def test_the_broken_copy_exits_one_and_the_clean_copy_exits_zero(self):
        code, _ = run_main("--archive", self.copy)
        self.assertEqual(code, 0)
        replace_row(os.path.join(self.copy, "claims.md"), "| B1 |", 3, "")
        code, output = run_main("--archive", self.copy)
        self.assertEqual(code, 1, output)
        self.assertIn("claim_without_url", output)

    def test_an_archive_that_is_not_there_exits_two(self):
        code, output = run_main("--archive", os.path.join(self.directory, "gone"))
        self.assertEqual(code, 2, output)
        self.assertIn("cannot read the archive", output)


if __name__ == "__main__":
    unittest.main()
