"""Tests for CELL COUNCIL — the vote gate.

No network. No key. The store is memory. The clock is a list with one
datetime in it, so "too old" and "expired" are facts, not sleeps.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from honeycomb.council import (
    EXECUTOR_CELLS,
    Council,
    CouncilRefused,
    HttpTransport,
    MemoryStore,
    StoreUnavailable,
    chain_hash,
    store_from_env,
    votes_needed,
)

VOTERS = ("CELL COUNCIL", "CELL COMPLIANCE", "CELL MAINT", "CELL WATCH")
EXEC = "CELL BASE-EXEC"
HASH_A = "a" * 64
HASH_B = "b" * 64
START = datetime(2026, 12, 12, 10, 0, 0, tzinfo=timezone.utc)


def clock_at(moment: datetime):
    box = [moment]
    return box, lambda: box[0]


def make(cells=VOTERS, moment=START):
    box, now = clock_at(moment)
    return Council(store=MemoryStore(), cells=cells, now=now), box


class TestThresholds(unittest.TestCase):
    def test_code_change_rounds_up_at_small_voter_counts(self):
        # ceil(0.75 * n): 1, 2, 3, 3, 4, 5, 6, 8
        expected = [1, 2, 3, 3, 4, 5, 6, 8]
        got = [votes_needed("code_change", n) for n in (1, 2, 3, 4, 5, 6, 7, 10)]
        self.assertEqual(got, expected)

    def test_trade_needs_more_than_half(self):
        expected = [1, 2, 2, 3, 3, 4, 4, 6]
        got = [votes_needed("trade", n) for n in (1, 2, 3, 4, 5, 6, 7, 10)]
        self.assertEqual(got, expected)

    def test_a_proposal_stores_the_number_it_was_opened_with(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Add the lint rule", "CELL COMPLIANCE", HASH_A
        )
        self.assertEqual(gone["voter_count"], 4)
        self.assertEqual(gone["votes_needed"], 3)
        self.assertEqual(gone["rule"], "code_change_75pct")

    def test_a_frozen_voter_count_does_not_move_when_a_cell_joins(self):
        council, _ = make(cells=VOTERS)
        gone = council.open_proposal(
            "code_change", "Freeze the count", "CELL COMPLIANCE", HASH_A
        )
        council.cells = VOTERS + ("CELL NEW",)
        self.assertEqual(council.store.get(gone["id"])["voter_count"], 4)
        self.assertEqual(council.store.get(gone["id"])["votes_needed"], 3)

    def test_three_yes_out_of_four_passes_a_code_change(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Ship the check", "CELL COMPLIANCE", HASH_A
        )
        for cell in VOTERS[:3]:
            council.vote(gone["id"], cell, "yes")
        closed = council.close(gone["id"])
        self.assertEqual(closed["state"], "passed")

    def test_two_yes_and_one_abstain_blocks_a_code_change(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Ship the check", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "yes")
        council.vote(gone["id"], VOTERS[1], "yes")
        council.vote(gone["id"], VOTERS[2], "abstain")
        closed = council.close(gone["id"])
        self.assertEqual(closed["state"], "blocked")
        self.assertEqual(closed["counts"], {"yes": 2, "no": 0, "abstain": 1})
        self.assertEqual(closed["missing"], 1, "a missing vote is not a yes")


class TestRefusals(unittest.TestCase):
    def test_one_cell_cannot_vote_twice(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "One vote each", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "yes")
        with self.assertRaises(CouncilRefused) as caught:
            council.vote(gone["id"], VOTERS[0], "yes")
        self.assertEqual(caught.exception.code, "already_voted")

    def test_a_cell_outside_the_list_cannot_vote(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Outsider", "CELL COMPLIANCE", HASH_A
        )
        with self.assertRaises(CouncilRefused) as caught:
            council.vote(gone["id"], "CELL STRANGER", "yes")
        self.assertEqual(caught.exception.code, "not_a_voter")

    def test_a_vote_after_close_is_refused(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Late vote", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "yes")
        council.close(gone["id"])
        with self.assertRaises(CouncilRefused) as caught:
            council.vote(gone["id"], VOTERS[1], "yes")
        self.assertEqual(caught.exception.code, "proposal_closed")

    def test_a_vote_after_the_window_expires_the_proposal(self):
        council, box = make()
        gone = council.open_proposal(
            "code_change", "Too late", "CELL COMPLIANCE", HASH_A, ttl_minutes=10
        )
        box[0] = START + timedelta(minutes=11)
        with self.assertRaises(CouncilRefused) as caught:
            council.vote(gone["id"], VOTERS[0], "yes")
        self.assertEqual(caught.exception.code, "proposal_expired")
        self.assertEqual(council.store.get(gone["id"])["state"], "expired")

    def test_a_proposal_without_the_exact_hash_is_refused(self):
        council, _ = make()
        for bad, code in (("", "missing_hash"), ("0xabc", "bad_hash")):
            with self.assertRaises(CouncilRefused) as caught:
                council.open_proposal(
                    "code_change", "No hash", "CELL COMPLIANCE", bad
                )
            self.assertEqual(caught.exception.code, code)

    def test_a_trade_from_a_cell_that_cannot_sign_is_refused(self):
        council, _ = make()
        with self.assertRaises(CouncilRefused) as caught:
            council.open_proposal(
                "trade", "Swap on Base", "CELL BASE-HUNT", HASH_A
            )
        self.assertEqual(caught.exception.code, "requester_not_executor")

    def test_a_bad_vote_word_is_refused(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Word", "CELL COMPLIANCE", HASH_A
        )
        with self.assertRaises(CouncilRefused) as caught:
            council.vote(gone["id"], VOTERS[0], "maybe")
        self.assertEqual(caught.exception.code, "bad_vote")


class TestVeto(unittest.TestCase):
    def test_an_owner_veto_beats_a_full_yes(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Veto me", "CELL COMPLIANCE", HASH_A
        )
        for cell in VOTERS:
            council.vote(gone["id"], cell, "yes")
        closed = council.close(gone["id"], veto_owner="Chenzo")
        self.assertEqual(closed["state"], "vetoed")
        self.assertEqual(closed["veto_owner"], "Chenzo")

    def test_a_governance_veto_also_blocks(self):
        council, _ = make()
        gone = council.open_proposal(
            "trade", "Swap on Base", EXEC, HASH_B
        )
        for cell in VOTERS:
            council.vote(gone["id"], cell, "yes")
        closed = council.close(gone["id"], veto_governance="rule_gap")
        self.assertEqual(closed["state"], "vetoed")

    def test_a_veto_cannot_be_undone_by_close(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Veto me twice", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "yes")
        council.close(gone["id"], veto_owner="Chenzo")
        with self.assertRaises(CouncilRefused) as caught:
            council.close(gone["id"])
        self.assertEqual(caught.exception.code, "already_closed")


class TestChain(unittest.TestCase):
    def test_an_untouched_chain_verifies(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Chain", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "yes")
        council.close(gone["id"])
        self.assertIsNone(council.verify())

    def test_a_tampered_proposal_is_named_by_verify(self):
        council, _ = make()
        council.open_proposal("code_change", "One", "CELL COMPLIANCE", HASH_A)
        council.open_proposal("code_change", "Two", "CELL COMPLIANCE", HASH_B)
        council.store._proposals[1]["title"] = "Two, edited"
        break_at = council.verify()
        self.assertEqual(break_at["table"], "council_proposals")
        self.assertEqual(break_at["id"], 2)
        self.assertEqual(break_at["code"], "content_changed")

    def test_a_broken_link_is_named_by_verify(self):
        council, _ = make()
        council.open_proposal("code_change", "One", "CELL COMPLIANCE", HASH_A)
        council.open_proposal("code_change", "Two", "CELL COMPLIANCE", HASH_B)
        row = council.store._proposals[1]
        row["prev_hash"] = "f" * 64
        row["row_hash"] = chain_hash(row["prev_hash"], tuple(
            key for key in row if key in (
                "kind", "title", "detail", "requested_by", "target_cell",
                "target_chain", "target_path", "target_contract",
                "change_hash", "voter_count", "rule", "votes_needed",
                "closes_at", "ts",
            )
        ), row)
        break_at = council.verify()
        self.assertEqual(break_at["table"], "council_proposals")
        self.assertEqual(break_at["code"], "broken_link")

    def test_a_tampered_vote_is_named_by_verify(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Vote chain", "CELL COMPLIANCE", HASH_A
        )
        council.vote(gone["id"], VOTERS[0], "no")
        council.store._votes[0]["vote"] = "yes"
        break_at = council.verify()
        self.assertEqual(break_at["table"], "council_votes")
        self.assertEqual(break_at["code"], "content_changed")


class TestTheGate(unittest.TestCase):
    def _passed_trade(self, council, box):
        gone = council.open_proposal(
            "trade", "Repay on Base", EXEC, HASH_A, target_chain="base"
        )
        for cell in VOTERS:
            council.vote(gone["id"], cell, "yes")
        council.close(gone["id"])
        return gone

    def test_a_passed_trade_inside_the_window_says_yes(self):
        council, box = make()
        gone = self._passed_trade(council, box)
        decision = council.may_execute(EXEC, HASH_A)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.code, "ok")
        self.assertEqual(decision.proposal_id, gone["id"])
        self.assertEqual(decision.yes, 4)

    def test_an_open_trade_says_no(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Still open", EXEC, HASH_A)
        council.vote(gone["id"], VOTERS[0], "yes")
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "open")

    def test_a_vetoed_trade_says_no(self):
        council, _ = make()
        gone = self._passed_trade(council, None)
        council.store.set_state(gone["id"], "vetoed", veto_owner="Chenzo")
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "vetoed")

    def test_a_trade_closed_too_long_ago_says_no(self):
        council, box = make()
        self._passed_trade(council, box)
        box[0] = START + timedelta(minutes=16)
        decision = council.may_execute(EXEC, HASH_A, window_minutes=15)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "too_old")
        box[0] = START + timedelta(minutes=14)
        self.assertTrue(council.may_execute(EXEC, HASH_A, window_minutes=15).allowed)

    def test_a_different_trade_hash_says_no(self):
        council, _ = make()
        self._passed_trade(council, None)
        decision = council.may_execute(EXEC, HASH_B)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "no_match")

    def test_a_cell_that_cannot_sign_says_no(self):
        council, _ = make()
        self._passed_trade(council, None)
        decision = council.may_execute("CELL BASE-HUNT", HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "cell_cannot_execute")

    def test_a_malformed_hash_says_no(self):
        council, _ = make()
        self._passed_trade(council, None)
        self.assertEqual(council.may_execute(EXEC, "0xdead").code, "bad_hash")

    def test_a_blocked_trade_says_no(self):
        # Six voters, so a trade needs four yes votes. Three yes is a block.
        council, _ = make(cells=VOTERS + ("CELL NEW", "CELL NEWER"))
        gone = council.open_proposal("trade", "Blocked", EXEC, HASH_A)
        self.assertEqual(gone["votes_needed"], 4)
        for cell in VOTERS[:3]:
            council.vote(gone["id"], cell, "yes")
        council.vote(gone["id"], VOTERS[3], "no")
        council.close(gone["id"])
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "not_passed")

    def test_a_code_change_is_never_executable(self):
        council, _ = make()
        gone = council.open_proposal(
            "code_change", "Not a trade", "CELL COMPLIANCE", HASH_A
        )
        for cell in VOTERS:
            council.vote(gone["id"], cell, "yes")
        council.close(gone["id"])
        self.assertEqual(council.may_execute(EXEC, HASH_A).code, "no_match")

    def test_the_gate_needs_a_closed_at(self):
        council, _ = make()
        gone = self._passed_trade(council, None)
        council.store._proposals[-1]["closed_at"] = None
        self.assertEqual(council.may_execute(EXEC, HASH_A).code, "not_closed")
        self.assertEqual(gone["state"], "passed")


class TestStoredStateIsNotTrusted(unittest.TestCase):
    """R-COR-4: the outcome is recomputed from the vote rows, never read back.

    `state`, `closed_at` and the vetoes live outside the hash chain because a
    close writes them after the row is sealed. So the gate and verify() both
    recount the recorded votes against votes_needed(kind, voter_count).
    """

    def _forge_passed(self, council, gone):
        council.store.set_state(gone["id"], "passed", closed_at="2026-12-12T10:00:00Z")

    def test_a_forged_pass_with_no_votes_cannot_trade(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Forged", EXEC, HASH_A)
        self._forge_passed(council, gone)
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "not_passed")

    def test_a_forged_pass_is_named_by_verify(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Forged", EXEC, HASH_A)
        self._forge_passed(council, gone)
        break_at = council.verify()
        self.assertIsNotNone(break_at)
        self.assertEqual(break_at["table"], "council_proposals")
        self.assertEqual(break_at["id"], gone["id"])
        self.assertEqual(break_at["code"], "content_changed")
        self.assertEqual(break_at["field"], "state")

    def test_a_forged_pass_one_vote_short_cannot_trade(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Short", EXEC, HASH_A)
        self.assertEqual(gone["votes_needed"], 3)
        council.vote(gone["id"], VOTERS[0], "yes")
        council.vote(gone["id"], VOTERS[1], "yes")
        council.vote(gone["id"], VOTERS[2], "no")
        self._forge_passed(council, gone)
        self.assertEqual(council.may_execute(EXEC, HASH_A).code, "not_passed")

    def test_a_real_block_edited_to_pass_is_named_by_verify(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Blocked", EXEC, HASH_A)
        council.vote(gone["id"], VOTERS[0], "yes")
        closed = council.close(gone["id"])
        self.assertEqual(closed["state"], "blocked")
        self.assertIsNone(council.verify())
        council.store._proposals[-1]["state"] = "passed"
        self.assertEqual(council.verify()["field"], "state")
        self.assertFalse(council.may_execute(EXEC, HASH_A).allowed)

    def test_a_row_sealed_with_a_low_votes_needed_still_needs_the_rule(self):
        # A writer that seals votes_needed=1 into the chain cannot lower the bar:
        # the rule is recomputed from kind and voter_count.
        council, _ = make()
        row = {"kind": "trade", "title": "Low bar", "detail": "",
               "requested_by": EXEC, "target_cell": "", "target_chain": "",
               "target_path": "", "target_contract": "", "change_hash": HASH_A,
               "voter_count": 4, "rule": "trade_majority", "votes_needed": 1,
               "closes_at": "2026-12-12T11:00:00Z", "ts": "2026-12-12T10:00:00Z",
               "state": "open", "veto_owner": None, "veto_governance": None,
               "closed_at": None}
        gone = council.store.append_proposal(row)
        council.vote(gone["id"], VOTERS[0], "yes")
        self.assertEqual(council.close(gone["id"])["state"], "blocked")
        council.store._proposals[-1]["state"] = "passed"
        self.assertFalse(council.may_execute(EXEC, HASH_A).allowed)
        self.assertIn(council.verify()["field"], ("votes_needed", "state"))

    def test_a_vote_row_repeated_for_one_cell_counts_once(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Repeat", EXEC, HASH_A)
        council.vote(gone["id"], VOTERS[0], "yes")
        for _ in range(3):  # a writer that skips vote() and appends copies
            council.store.append_vote({"proposal_id": gone["id"], "cell": VOTERS[0],
                                       "vote": "yes", "reason": "", "ts": "2026-12-12T10:00:00Z"})
        self.assertEqual(council.close(gone["id"])["state"], "blocked")
        council.store._proposals[-1]["state"] = "passed"
        self.assertEqual(council.may_execute(EXEC, HASH_A).code, "not_passed")

    def test_a_broken_chain_anywhere_stops_the_gate(self):
        council, _ = make()
        council.open_proposal("code_change", "Other", "CELL COMPLIANCE", HASH_B)
        gone = council.open_proposal("trade", "Real", EXEC, HASH_A)
        for cell in VOTERS:
            council.vote(gone["id"], cell, "yes")
        council.close(gone["id"])
        self.assertTrue(council.may_execute(EXEC, HASH_A).allowed)
        council.store._proposals[0]["title"] = "Other, edited"
        decision = council.may_execute(EXEC, HASH_A)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "chain_broken")

    def test_count_votes_and_outcome_directly(self):
        from honeycomb.council import count_votes, outcome
        rows = [{"cell": "CELL A", "vote": "yes"}, {"cell": "cell a", "vote": "no"},
                {"cell": "CELL B", "vote": "maybe"}, {"cell": "CELL C", "vote": "abstain"},
                {"cell": "CELL D", "vote": "yes"}]
        self.assertEqual(count_votes(rows), {"yes": 2, "no": 0, "abstain": 1})
        row = {"kind": "trade", "voter_count": 4, "votes_needed": 3,
               "closes_at": "2026-12-12T11:00:00Z", "closed_at": "2026-12-12T10:30:00Z",
               "veto_owner": None, "veto_governance": None}
        self.assertEqual(outcome(row, rows)[0], "blocked")
        self.assertEqual(outcome(row, rows + [{"cell": "CELL E", "vote": "yes"}])[0], "passed")
        self.assertEqual(outcome(dict(row, closed_at="2026-12-12T11:00:01.5+00:00"),
                                 rows)[0], "expired")
        self.assertEqual(outcome(dict(row, veto_owner="Chenzo"), rows)[0], "vetoed")

    def test_a_genuine_pass_still_trades_and_verifies(self):
        council, _ = make()
        gone = council.open_proposal("trade", "Real", EXEC, HASH_A)
        for cell in VOTERS[:3]:
            council.vote(gone["id"], cell, "yes")
        self.assertEqual(council.close(gone["id"])["state"], "passed")
        self.assertIsNone(council.verify())
        decision = council.may_execute(EXEC, HASH_A)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.yes, 3)


class TestExecutorList(unittest.TestCase):
    def test_every_executor_cell_has_the_shape_of_a_cell_name(self):
        for cell in EXECUTOR_CELLS:
            self.assertTrue(cell.startswith("CELL "))
            self.assertIn("-EXEC", cell)


LEGACY_JWT = "eyJhbGciOiJIUzI1NiJ9.legacy.signature"
NEW_KEY = "sb_secret_" + "x" * 24


def sent_headers(key):
    """Headers that one select() puts on the wire. No network: urlopen is stubbed."""
    from unittest.mock import patch

    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"[]"

    def stub(request, timeout=None):
        seen.update(request.headers)
        return Reply()

    transport = HttpTransport("https://example.supabase.co", key)
    with patch("urllib.request.urlopen", stub):
        transport.select("council_proposals")
    return {str(name).lower(): value for name, value in seen.items()}


class TestKeyHeader(unittest.TestCase):
    def test_a_legacy_jwt_goes_on_apikey_and_on_bearer(self):
        headers = sent_headers(LEGACY_JWT)
        self.assertEqual(headers["apikey"], LEGACY_JWT)
        self.assertEqual(headers["authorization"], "Bearer " + LEGACY_JWT)

    def test_a_new_sb_secret_key_goes_on_apikey_only(self):
        headers = sent_headers(NEW_KEY)
        self.assertEqual(headers["apikey"], NEW_KEY)
        self.assertNotIn("authorization", headers)


class TestKeyNames(unittest.TestCase):
    def test_the_key_name_order_is_fixed_and_the_first_set_wins(self):
        from honeycomb.council import KEY_NAMES, URL_NAMES

        self.assertEqual(KEY_NAMES, ("SUPABASE_SECRET_KEY",
                                     "SUPABASE_SERVICE_ROLE_KEY",
                                     "SUPABASE_KEY"))
        self.assertEqual(URL_NAMES, ("SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL"))
        env = {"SUPABASE_URL": "https://a.example",
               "SUPABASE_KEY": "k-last",
               "SUPABASE_SERVICE_ROLE_KEY": "k-middle",
               "SUPABASE_SECRET_KEY": "k-first"}
        store = store_from_env(env)
        self.assertEqual(store.key_name, "SUPABASE_SECRET_KEY")
        self.assertEqual(store.transport.url, "https://a.example")

    def test_the_next_public_url_is_read_when_supabase_url_is_missing(self):
        env = {"NEXT_PUBLIC_SUPABASE_URL": "https://b.example",
               "SUPABASE_KEY": NEW_KEY}
        store = store_from_env(env)
        self.assertEqual(store.transport.url, "https://b.example")
        self.assertEqual(store.key_name, "SUPABASE_KEY")

    def test_no_key_and_no_url_still_says_db_unavailable(self):
        with self.assertRaises(StoreUnavailable) as caught:
            store_from_env({})
        self.assertEqual(caught.exception.code, "db_unavailable")


if __name__ == "__main__":
    unittest.main()
