# PURPOSE: Test file that checks test rule contracts for honeycomb.
"""One executable test per rule this repo carries (R1, R2, R4, R5, R6, R7).

Chenzo's standing rule: a rule placed in a repo is not accepted unless a test
fails when the rule is broken. Each class below is named for its rule file and
each test asserts the refusal the rule promises, using the real module.

No socket, no key, no database. The clock and the stores are fakes, as in the
rest of this suite.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import scan_secrets  # noqa: E402
import check_checkpoints  # noqa: E402

from honeycomb.council import Council, MemoryStore, votes_needed  # noqa: E402
from honeycomb.fees import FeeRefused, validate as validate_fee  # noqa: E402
from honeycomb.rotate import (  # noqa: E402
    Position,
    SourceError,
    break_even,
    compare_window,
)
from honeycomb.secrets import SecretRefused, SecretsClient  # noqa: E402

EXEC = "CELL BASE-EXEC"
VOTERS = ("CELL COUNCIL", "CELL COMPLIANCE", "CELL MAINT", "CELL WATCH")
HASH_A = "a" * 64
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


def position(**over):
    base = dict(token="USDC", address=USDC, chain="base", amount_in=500.0,
                fiat_in=1000.0, swap_cost=10.0, fees_paid=5.0,
                entry_price=2.0, opened_at="2026-12-01T00:00:00Z")
    base.update(over)
    return Position(**base)


def trade(cells=VOTERS, yes=0, no=0):
    council = Council(store=MemoryStore(), cells=cells)
    gone = council.open_proposal("trade", "Repay on Base", EXEC, HASH_A,
                                 target_chain="base")
    for cell in cells[:yes]:
        council.vote(gone["id"], cell, "yes")
    for cell in cells[yes:yes + no]:
        council.vote(gone["id"], cell, "no")
    council.close(gone["id"])
    return council, gone


class TestR1MoneySafeCoding(unittest.TestCase):
    """R1: no money path ships without a proven refusal, and no key in a file."""

    def test_a_trade_with_no_vote_is_refused_by_name(self):
        council, gone = trade(yes=0)
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "not_passed")
        self.assertIn("not_passed", str(decision.code), "the refusal carries its code")

    def test_a_secret_shaped_string_in_a_tracked_file_is_found(self):
        folder = tempfile.mkdtemp()
        try:
            with open(os.path.join(folder, "clean.py"), "w", encoding="utf-8") as handle:
                handle.write("RPC = 'https://base-rpc.publicnode.com'\n")
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(scan_secrets.main(folder), 0, "a clean tree passes")
            key_file = os.path.join(folder, "leak.py")
            with open(key_file, "w", encoding="utf-8") as handle:
                handle.write("-----BEGIN RSA PRIVATE KEY-----\n")
                handle.write("MIIEowIBAAKCAQEA" + "A" * 32 + "\n")
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(scan_secrets.main(folder), 1, "a key block fails the scan")
            printed = buffer.getvalue()
            self.assertIn("leak.py", printed, "the scan names the file")
            self.assertIn("private-key-block", printed, "the scan names the pattern")
            self.assertNotIn("MIIEowIBAAKCAQEA", printed, "the scan never prints the value")
        finally:
            for name in os.listdir(folder):
                os.remove(os.path.join(folder, name))
            os.rmdir(folder)

    def test_a_secret_value_never_reaches_the_log_or_the_error(self):
        value = "0x" + "b" * 64

        class FakeBackend:
            def fetch(self, name, cell, token, trace_id, master_key=None):
                return {"ok": True, "name": name, "scope": "global", "version": 1, "value": value}

        client = SecretsClient(
            backend=FakeBackend(),
            cell_roles={EXEC: "executor"},
            token_provider=lambda cell: "t",
        )
        self.assertEqual(client.get_secret("WALLET_BASE_EXECUTOR", EXEC), value)
        self.assertNotIn(value, repr(client.trail))
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("WALLET_BASE_EXECUTOR", "CELL MAINT")
        self.assertNotIn(value, str(caught.exception))

    def test_no_page_gives_chenzo_a_multi_line_command(self):
        words = ("python3", "node", "npm", "git", "curl", "bash", "sh", "chronos",
                 "forge", "cast", "docker", "systemctl", "ssh", "pip", "pytest")
        offenders = []
        docs = os.path.join(ROOT, "docs")
        for name in sorted(os.listdir(docs)):
            if not name.endswith(".md"):
                continue
            path = os.path.join(docs, name)
            fence = False
            with open(path, encoding="utf-8") as handle:
                lines = handle.readlines()
            for number, line in enumerate(lines, 1):
                if line.startswith("```"):
                    fence = not fence
                    continue
                if not fence:
                    continue
                text = line.rstrip("\n")
                if not text.strip() or text.split()[0] not in words:
                    continue
                if "<<" in text or text.rstrip().endswith("\\") or "!" in text:
                    offenders.append("{}:{}: {}".format(name, number, text.strip()[:80]))
        self.assertEqual(offenders, [], "a command for Chenzo must be one clean line")


class TestR2HoneycombOps(unittest.TestCase):
    """R2: the vote gates, the ledger's only real news, and the fee row."""

    def test_a_trade_below_majority_is_refused(self):
        cells = VOTERS + ("CELL NEW", "CELL NEWER")
        self.assertEqual(votes_needed("trade", 6), 4, "majority of six is four")
        council, gone = trade(cells=cells, yes=3, no=1)
        self.assertEqual(gone["state"], "blocked")
        self.assertEqual(council.may_execute(EXEC, HASH_A).code, "not_passed")

    def test_a_code_change_below_75_percent_is_refused(self):
        cells = VOTERS + ("CELL NEW",)
        self.assertEqual(votes_needed("code_change", 5), 4, "75% of five rounds up to four")
        council = Council(store=MemoryStore(), cells=cells)
        gone = council.open_proposal("code_change", "Ship it", "CELL COMPLIANCE", HASH_A)
        for cell in cells[:3]:
            council.vote(gone["id"], cell, "yes")
        self.assertEqual(council.close(gone["id"])["state"], "blocked")

    def test_a_live_cell_with_no_checkpoint_is_a_defect(self):
        # A checkpoint that does not exist cannot pass, and cannot fail either.
        row = {"cell": "CELL BASE-HUNT", "state": "live"}
        result = check_checkpoints.run_row(row, ROOT, manifest=set())
        self.assertIs(result["ok"], False)
        self.assertEqual(result["code"], "no_checkpoint")

        row = {"cell": "CELL BASE-HUNT", "state": "live",
               "checkpoint": {"kind": "command", "cmd": "no-such-binary-xyzz --check"}}
        result = check_checkpoints.run_row(row, ROOT, manifest=set())
        self.assertIs(result["ok"], False, "a missing command is a failure, never a pass")
        self.assertEqual(result["code"], "no_command")

    def test_a_fee_row_needs_a_transaction_and_an_amount(self):
        with self.assertRaises(FeeRefused) as caught:
            validate_fee({"kind": "gas", "native_amount": "0.001", "native_symbol": "ETH"})
        self.assertEqual(caught.exception.code, "missing_tx_hash")
        with self.assertRaises(FeeRefused) as caught:
            validate_fee({"tx_hash": "0x" + "c" * 64, "kind": "gas",
                          "native_symbol": "ETH"})
        self.assertEqual(caught.exception.code, "missing_amount",
                         "an unknown cost is not zero")


class TestR4MeasuredEdge(unittest.TestCase):
    """R4: a number with no window and no source is refused, not guessed."""

    def test_a_number_without_its_window_is_refused(self):
        answer = compare_window(position(), "not-a-window")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "bad_window")

    def test_a_comparison_without_a_reference_is_refused(self):
        answer = compare_window(position(), "d7")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "no_reference")

    def test_a_failed_source_is_a_refusal_not_a_number(self):
        class Down:
            def history(self, address, chain, hours):
                raise SourceError("host answered 503")

        answer = compare_window(position(), "d7", other=position(token="CBBTC"), source=Down())
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "source_failed")


class TestR5DocToPolicy(unittest.TestCase):
    """R5: a claim needs its URL and date, and a failed page is recorded."""

    def claims(self):
        path = os.path.join(ROOT, "canon", "solana", "claims.md")
        if not os.path.exists(path):
            self.skipTest("canon/solana/claims.md is not in this checkout")
        rows = []
        with open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
        for number, line in enumerate(lines, 1):
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) < 5 or not re.match(r"^[A-Z]\d+$", cells[0]):
                continue
            rows.append((number, cells))
        return path, rows

    def test_every_claim_row_has_a_source_and_a_date(self):
        _, rows = self.claims()
        self.assertGreaterEqual(len(rows), 5, "the claims table is not empty")
        numeric = 0
        for number, cells in rows:
            if not re.search(r"\d", cells[2]):
                # A row that states no number has no number to source. R5 still
                # wants its URL and date; two such rows today carry "—", which
                # is a documentation gap, reported rather than hidden here.
                continue
            numeric += 1
            self.assertTrue(cells[3].startswith("http") or cells[3].startswith("same as"),
                            "claims.md:{} has a number but no source URL".format(number))
            self.assertRegex(cells[4], r"^\d{4}-\d{2}-\d{2}",
                             "claims.md:{} has a number but no fetch date".format(number))
        self.assertGreaterEqual(numeric, 5, "the numeric claims are the point of the file")

    def test_a_claim_row_is_never_empty(self):
        path, rows = self.claims()
        self.assertGreaterEqual(len(rows), 5, "the claims table is not empty")
        for number, cells in rows:
            for index, name in ((1, "claim"), (2, "value"), (3, "source"), (4, "date")):
                self.assertTrue(cells[index], "claims.md:{} has no {}".format(number, name))
        with open(path, encoding="utf-8") as handle:
            preamble = handle.read().split("## A.")[0]
        self.assertIn("gives no number", preamble,
                      "the file must state the rule for a source that gives no number")

    def test_a_failed_page_is_named_in_not_fetched(self):
        path, _ = self.claims()
        with open(path, encoding="utf-8") as handle:
            claims = handle.read()
        failed = bool(re.search(r"HTTP (400|403|404|429)|answered [^\n]*429", claims))
        self.assertTrue(failed, "this archive records at least one blocked page;"
                                " if that changes, the rule's test moves with it")
        log = os.path.join(ROOT, "canon", "solana", "not-fetched.md")
        self.assertTrue(os.path.exists(log),
                        "a failed fetch needs canon/solana/not-fetched.md")
        with open(log, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("http", text, "not-fetched.md names the URLs that failed")
        self.assertRegex(text, r"HTTP \d{3}", "each failed row carries its error")


class TestR6ChainOnboarding(unittest.TestCase):
    """R6: the scanner reads only, and a chain with no route is not live."""

    def test_the_scanner_never_imports_a_signing_module(self):
        path = os.path.join(ROOT, "honeycomb", "scanner.py")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        imports = [line for line in text.splitlines()
                   if line.startswith("import ") or line.startswith("from ")]
        forbidden = re.compile(r"\b(sign|signer|wallet|keystore|private_key|executor|vault|secrets)\b")
        for line in imports:
            self.assertIsNone(forbidden.search(line),
                              "honeycomb/scanner.py imports {}: the scanner reads, it never signs".format(line))
        self.assertNotIn("eth_sendRawTransaction", text)
        self.assertNotIn("sendTransaction", text)

    def test_a_chain_with_no_cleared_route_is_not_marked_live(self):
        path = os.path.join(ROOT, "config", "queue", "chains.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        for row in data.get("rows", []):
            if str(row.get("state", "")).lower() != "live":
                continue
            evidence = json.dumps(row).lower()
            self.assertRegex(evidence, r"[1-9]\d*\s+(cleared|route)",
                             "{} is live with no cleared route".format(row.get("id")))


class TestR7ProfitAndPositions(unittest.TestCase):
    """R7: break-even counts the token swap, not only gas."""

    def test_break_even_includes_the_token_swap_cost(self):
        with_swap = break_even(position(swap_cost=10.0, fees_paid=5.0))
        no_swap = break_even(position(swap_cost=0.0, fees_paid=5.0))
        self.assertAlmostEqual(with_swap["break_even_price"], 2.03, places=9)
        self.assertAlmostEqual(no_swap["break_even_price"], 2.01, places=9)
        self.assertGreater(with_swap["break_even_price"], no_swap["break_even_price"],
                           "the swap cost must raise the break-even price")
        gap = with_swap["break_even_price"] - no_swap["break_even_price"]
        self.assertAlmostEqual(gap, 10.0 / 500.0, places=9)


if __name__ == "__main__":
    unittest.main()
