# PURPOSE: CELL OMEGA — Dynamic Honeycomb Cell Registry (hot-swap).
"""CELL OMEGA — Dynamic Honeycomb Cell Registry (hot-swap).

The 21 cells from mind state §2 are seeded into the durable vault as real rows:
each has a name, its title from the canon, its own status and its own notes.
`register_honeycomb_cell` hot-swaps an existing cell (status/notes/title) or
registers a new one; nothing is a string bullet in a constant list.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from .vault import Vault, utc_now_iso

# The 21 canonical cells, quoted from mind state §2 of the canon. The canon
# files are not in this repo, so no comment here names one.
# status: "operational" = real code in this build; "external" = real, but the
# code lives in another repo; "split" = the old cell divides into new cells;
# "declared" = named and planned, no code; "parked" = kept as a record, no
# code. These five words are the ones docs/COUNCIL.md §4 defines, and the
# status here must match the council row for the same cell.
CANONICAL_CELLS: List[Dict[str, str]] = [
    {
        "name": "CELL ALPHA",
        "title": "ArbiBot HFT Arbitrage & Flash Loan Fleet",
        "status": "split",
        "notes": "Split cell: one executor per chain. CELL BASE-EXEC is external — the live keeper in vinnieboy707/aave-keeper-base. CELL ARB-EXEC and CELL SOL-EXEC are declared.",
    },
    {
        "name": "CELL BETA",
        "title": "Apex Master MCP Server & Orchestration Stack",
        "status": "operational",
        "notes": "Realised by this server: JSON-RPC 2.0 MCP over stdio, POST /mcp and GET /sse, one process serving both transports.",
    },
    {
        "name": "CELL GAMMA",
        "title": "Q>1 Technical Web3 Apparel & Embedded NFC",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL DELTA",
        "title": "Hydra Enterprise / NoMask 1.1 Assistant",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL EPSILON",
        "title": "Lovable AI Schematic Processing Engine",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL ZETA",
        "title": "Geodesic & Perspective Physics Calculator Engine",
        "status": "operational",
        "notes": "Tool geodesic_calculator: haversine on a sphere, Vincenty inverse on the WGS84 ellipsoid (distance + both bearings), and perspective apparent-size projection. Pure math, no network.",
    },
    {
        "name": "CELL THETA",
        "title": "Pickle Rick Genius & Tactical Persona Engine",
        "status": "operational",
        "notes": "Realised as the [pickle-rick-c137] result signature and the pickle_rick_terminal.py REPL; the sigil is attached to genuine execution output, never to invented output.",
    },
    {
        "name": "CELL IOTA",
        "title": "Universal AI Framework Bridge & Middleware Adapter",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL KAPPA",
        "title": "APEX Sovereign v4 Maximum & Revenue Automator v2",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL LAMBDA",
        "title": "Apex Enterprise Validation & Certification Suite v1.0",
        "status": "declared",
        "notes": "Declared cell: the council maps it to CELL COUNCIL, where certification is a vote record. Validation itself runs in audit_code and the test suite.",
    },
    {
        "name": "CELL MU",
        "title": "MCP Stack for Extreme Code Auditing & Editing",
        "status": "operational",
        "notes": "Tool audit_code: real ast.parse walk over .py files with rule findings (syntax errors, bare except, except-pass, eval/exec, os.system, mutable defaults, long functions, missing docstrings, TODO markers) and a computed risk score.",
    },
    {
        "name": "CELL NU",
        "title": "Capital Acquisition, Credit Engineering & Bank Underwriting",
        "status": "parked",
        "notes": "Parked canon record. No code in this build; the council row in config/council/parked.json carries the reason.",
    },
    {
        "name": "CELL XI",
        "title": "Pickle Rick Agentic Terminal & VIP CLI Combine Wormhole",
        "status": "operational",
        "notes": "pickle_rick_terminal.py: real REPL that POSTs each line to /chat and prints live execution results under [pickle-rick-c137].",
    },
    {
        "name": "CELL XII",
        "title": "Universal Cross-Shell Framework & Pre-Resolved Error Taxonomy",
        "status": "operational",
        "notes": "No troubleshooting scripts are in this repo. The error handling lives in the server: port failover 8080 to 8081 in honeycomb/httpd.py, and WAL mode with an integrity check in honeycomb/vault.py.",
    },
    {
        "name": "CELL XIII",
        "title": "SQLite Persistent Vault Engine & 10-Steps-Ahead Router",
        "status": "operational",
        "notes": "vault_store.db in WAL mode with timeout=10.0: chat_history, key/value memory, and the 10-steps-ahead plan table; tools vault_store/vault_recall/plan_steps_ahead.",
    },
    {
        "name": "CELL XIV",
        "title": "Root PDF & Markdown Operational Canon Vault",
        "status": "declared",
        "notes": "Declared cell, Markdown only: canon/solana/ holds nine numbered pages, claims.md and not-fetched.md, and scripts/check_solana_archive.py gates them.",
    },
    {
        "name": "CELL XV",
        "title": "APEX Enterprise Engineering Governance Framework v3.0",
        "status": "operational",
        "notes": "Every shaped value in /chat telemetry is marked UNVERIFIED EXECUTABLE CONTENT (honeycomb/router.py). No auth-token layer and no deployment script are in this repo.",
    },
    {
        "name": "CELL XVI",
        "title": "Master MCP Configuration Stack (37 Servers)",
        "status": "operational",
        "notes": "config/honeycomb_mcp_manifest.json holds exactly 37 server rows for Claude Desktop / Claude Code / Cursor / Windsurf. It is a manifest to copy from — this program starts none of them.",
    },
    {
        "name": "CELL XVII",
        "title": "Chaos Engineering & Troubleshooting Error Resolution Library",
        "status": "operational",
        "notes": "scripts/run_chaos_suite.py is here, but the three chaos cases it runs under scripts/chaos/ are not in this repo, so the suite cannot run.",
    },
    {
        "name": "CELL XVIII",
        "title": "Enterprise Production Environment & Containerization Suite",
        "status": "operational",
        "notes": "Dockerfile (multi-stage, non-root runtime) and the systemd/ units for maintenance and position snapshots are in this repo. docker-compose.yml, nginx.conf, deploy_production.sh and install.sh are not.",
    },
    {
        "name": "CELL OMEGA",
        "title": "Dynamic Honeycomb Cell Registry",
        "status": "operational",
        "notes": "This registry: register_honeycomb_cell / remove_honeycomb_cell / list_honeycomb_cells, persisted in vault_store.db so a hot-swap survives restart.",
    },
]


class CellRegistry:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self.seed_canon()

    def seed_canon(self) -> int:
        """Insert the canon cells once. Existing rows (and their hot-swaps) win."""
        added = 0
        now = time.time()
        for cell in CANONICAL_CELLS:
            cur = self.vault._execute(
                "INSERT OR IGNORE INTO cells"
                " (name, title, status, notes, registered_at, updated_at, revisions)"
                " VALUES (?,?,?,?,?,?,1)",
                (cell["name"], cell["title"], cell["status"], cell["notes"], now, now),
            )
            added += cur.rowcount if cur.rowcount > 0 else 0
        return added

    def register(
        self,
        name: str,
        title: str = "",
        status: str = "operational",
        notes: str = "",
    ) -> Dict[str, Any]:
        name = (name or "").strip().upper()
        if not name:
            raise ValueError("cell name must be non-empty")
        if not name.startswith("CELL "):
            name = "CELL " + name
        now = time.time()
        existing = self.get(name)
        if existing:
            new_title = title.strip() or existing["title"]
            new_status = (status or existing["status"]).strip()
            new_notes = notes.strip() or existing["notes"]
            self.vault._execute(
                "UPDATE cells SET title=?, status=?, notes=?, updated_at=?,"
                " revisions=revisions+1 WHERE name=?",
                (new_title, new_status, new_notes, now, name),
            )
            cell = self.get(name)
            return {
                "action": "hot-swapped",
                "cell": cell,
                "previous": existing,
                "iso": utc_now_iso(),
            }
        self.vault._execute(
            "INSERT INTO cells (name, title, status, notes, registered_at, updated_at,"
            " revisions) VALUES (?,?,?,?,?,?,1)",
            (name, title.strip() or name.title(), status.strip() or "operational",
             notes.strip(), now, now),
        )
        return {"action": "registered", "cell": self.get(name), "iso": utc_now_iso()}

    def remove(self, name: str) -> Dict[str, Any]:
        name = (name or "").strip().upper()
        if not name.startswith("CELL ") and name:
            name = "CELL " + name
        existing = self.get(name)
        if not existing:
            return {"action": "not-found", "name": name, "removed": False,
                    "cell_count": self.count()}
        self.vault._execute("DELETE FROM cells WHERE name=?", (name,))
        return {"action": "removed", "name": name, "removed": True,
                "previous": existing, "cell_count": self.count()}

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        rows = self.vault._query(
            "SELECT name, title, status, notes, registered_at, updated_at, revisions"
            " FROM cells WHERE name=?",
            (name,),
        )
        if not rows:
            return None
        r = rows[0]
        return {
            "name": r["name"],
            "title": r["title"],
            "status": r["status"],
            "notes": r["notes"],
            "revisions": r["revisions"],
            "registered_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                           time.gmtime(r["registered_at"])),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                        time.gmtime(r["updated_at"])),
        }

    def list_cells(self) -> List[Dict[str, Any]]:
        rows = self.vault._query(
            "SELECT name, title, status, notes, revisions, updated_at FROM cells"
            " ORDER BY registered_at ASC, name ASC"
        )
        return [
            {
                "name": r["name"],
                "title": r["title"],
                "status": r["status"],
                "notes": r["notes"],
                "revisions": r["revisions"],
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                            time.gmtime(r["updated_at"])),
            }
            for r in rows
        ]

    def count(self) -> int:
        return int(self.vault._query("SELECT COUNT(*) FROM cells")[0][0])

    def summary(self) -> Dict[str, Any]:
        cells = self.list_cells()
        by_status: Dict[str, int] = {}
        for c in cells:
            by_status[c["status"]] = by_status.get(c["status"], 0) + 1
        return {
            "cell_count": len(cells),
            "canon_cell_count": len(CANONICAL_CELLS),
            "by_status": by_status,
            "cells": cells,
        }
