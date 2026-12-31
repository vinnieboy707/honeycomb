#!/usr/bin/env python3
# PURPOSE: Operator script that runs gate sheet for honeycomb.
"""THE GATE SHEET — the only source of the gate codes, names and rules.

GATES holds (code, name, rule), one per enforcement rule the drift proof in
docs/AUDIT-MISMATCHES.md holds (E1-E19). FILES lists the files that carry the
map and its evidence. refusals() lists what the map refuses to do.

The page docs/system-map.html types the codes by hand; test/system-map.test.js
holds the typed rows to this sheet. Standard library only.
"""
from __future__ import annotations

GATES = [
    ('DSP-001', 'vote threshold for a code change', 'A code change needs ceil(0.75 * voters), not half.'),
    ('DSP-002', 'trade threshold', 'A trade needs more yes than half, never a tie.'),
    ('DSP-003', 'no, abstain and missing votes', 'A no, an abstain and a missing vote are all not yes.'),
    ('DSP-004', 'veto blocks a full yes', 'One owner veto or one governance veto blocks a full yes.'),
    ('DSP-005', 'release to a signing cell', 'Only a cell that can sign may be released to execute.'),
    ('DSP-006', 'release window', 'A passed trade is released only inside the window.'),
    ('DSP-007', 'disabled chain refusal', 'The dispatch refuses a chain that is not enabled.'),
    ('DSP-008', 'missing trade record refusal', 'The dispatch refuses a trade with no recorded amount, route and price.'),
    ('DSP-009', 'moved price refusal', 'A price move invalidates the voted hash, so the trade is refused.'),
    ('DSP-010', 'missing fee estimate refusal', 'A trade with no fee estimate is refused, never treated as free.'),
    ('DSP-011', 'zero fee refusal', 'A fee of zero is not a recorded estimate.'),
    ('DSP-012', 'dispatch never signs or sends', 'The dispatch holds no signing or sending call.'),
    ('DSP-013', 'contract writer token check', 'Every contract writer checks the token before it writes.'),
    ('DSP-014', 'loop door derives cell', 'A loop door derives the cell from the project, never from the caller.'),
    ('DSP-015', 'trust follows the machine', 'Trust follows the machine: three local projects, the relay is not one.'),
    ('DSP-016', 'trusted write names project', 'A trusted write still names the project that wrote it.'),
    ('DSP-017', 'missing contract table is red', 'A table the contract names and the database lacks is red.'),
    ('DSP-018', 'non-zero checkpoint is red', 'A checkpoint whose command exits non-zero is red, never a fake green.'),
    ('DSP-019', 'escalation has no default', 'An escalation to Chenzo carries no default answer.'),
]

FILES = [
    ('docs/system-map.html', 'the page: typed gate rows, state cards and the map diagram'),
    ('scripts/gate_sheet.py', 'the only source of GATES, FILES and refusals'),
    ('scripts/system_map.py', 'the server: serves the page and the read-only /live/ routes'),
    ('docs/AUDIT-MISMATCHES.md', 'the drift table E1-E19 written by scripts/mutation_proof.py'),
    ('scripts/mutation_proof.py', 'the mutation proof for every E row'),
    ('tests/test_system_map.py', 'the Python tests for the file and chain read endpoints'),
    ('tests/test_system_map_claims.py', 'the tests that hold the page write claims to the SQL and code'),
    ('test/system-map.test.js', 'the Node tests: routes exist and page served; typed rows match the sheet'),
    ('config/queue', 'the queue rows served by /live/queue'),
    ('supabase/sql', 'the contract SQL the drift proof tests'),
]


def refusals():
    """What the map refuses to do."""
    return [
        "no key, no paid host and no private endpoint: public read-only routes only",
        "no write, sign, send or transaction",
        "no number on a failed read: a missing or damaged file shows its error",
        "no blank page: a missing docs/system-map.html answers 500 map_missing with its path",
        "no invented route answer: an unknown /live route answers 404 no_such_live_route and a POST answers 405 read_only",
        "no second copy of the gates: page rows must match gate_sheet.py",
    ]
