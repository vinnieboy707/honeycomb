# PURPOSE: CELL XIII — SQLite Persistent Vault Engine & 10-Steps-Ahead Router.
"""CELL XIII — SQLite Persistent Vault Engine & 10-Steps-Ahead Router.

Per the runbook: "Persistent SQLite vault (vault_store.db) for chat history,
key-value memory and 10-steps-ahead plans", and the troubleshooting taxonomy
entry "SQLite WAL lock error -> PRAGMA journal_mode=WAL, timeout=10.0".

The vault is real state: every router execution is written to chat_history, the
plan table holds the ten-steps-ahead projection, and the cell registry lives in
the same durable store so a cell hot-swap survives a restart.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    iso         TEXT    NOT NULL,
    prompt      TEXT    NOT NULL,
    intent      TEXT    NOT NULL,
    ok          INTEGER NOT NULL,
    summary     TEXT    NOT NULL DEFAULT '',
    payload     TEXT    NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS memory (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt       TEXT NOT NULL,
    created_at   REAL NOT NULL,
    iso          TEXT NOT NULL,
    steps        TEXT NOT NULL,
    current_step INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cells (
    name          TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL,
    notes         TEXT NOT NULL DEFAULT '',
    registered_at REAL NOT NULL,
    updated_at    REAL NOT NULL,
    revisions     INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_chat_ts ON chat_history(ts DESC);
"""

ISO = "%Y-%m-%dT%H:%M:%SZ"


def utc_now_iso() -> str:
    return time.strftime(ISO, time.gmtime())


class Vault:
    """Thread-safe SQLite vault. WAL mode, 10 second timeout, busy_timout 10s."""

    def __init__(self, path: str = "vault_store.db") -> None:
        self.path = os.path.abspath(os.path.expanduser(path))
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.path,
            timeout=10.0,              # runbook: timeout=10.0
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")   # runbook: WAL
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=10000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        self.opened_at = time.time()

    # -- plumbing ------------------------------------------------------------
    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _query(self, sql: str, params: tuple = ()) -> List[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def journal_mode(self) -> str:
        rows = self._query("PRAGMA journal_mode")
        return str(rows[0][0]).lower() if rows else "unknown"

    def integrity_check(self) -> str:
        rows = self._query("PRAGMA integrity_check")
        return str(rows[0][0]) if rows else "unknown"

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            # A failed checkpoint costs a slower next open, not data: every write
            # is already committed, and SQLite replays the WAL itself. It must
            # not stop close(), which is the only thing that releases the file.
            except sqlite3.Error:
                pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)
            self._conn.close()

    # -- chat history --------------------------------------------------------
    def log_chat(
        self,
        prompt: str,
        intent: str,
        ok: bool,
        summary: str = "",
        payload: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = time.time()
        cur = self._execute(
            "INSERT INTO chat_history (ts, iso, prompt, intent, ok, summary, payload)"
            " VALUES (?,?,?,?,?,?,?)",
            (
                now,
                utc_now_iso(),
                prompt[:8000],
                intent,
                1 if ok else 0,
                (summary or "")[:2000],
                json.dumps(payload if payload is not None else {}, default=str)[:200000],
            ),
        )
        return int(cur.lastrowid or 0)

    def recent_chat(self, limit: int = 20) -> List[Dict[str, Any]]:
        rows = self._query(
            "SELECT id, iso, prompt, intent, ok, summary FROM chat_history"
            " ORDER BY id DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        )
        return [dict(r) for r in rows]

    def chat_count(self) -> int:
        rows = self._query("SELECT COUNT(*) FROM chat_history")
        return int(rows[0][0]) if rows else 0

    # -- key/value memory ----------------------------------------------------
    def remember(self, key: str, value: Any) -> Dict[str, Any]:
        key = (key or "").strip()
        if not key:
            raise ValueError("memory key must be non-empty")
        stored = value if isinstance(value, str) else json.dumps(value, default=str)
        self._execute(
            "INSERT INTO memory (key, value, updated_at) VALUES (?,?,?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
            " updated_at=excluded.updated_at",
            (key, stored, time.time()),
        )
        return {"key": key, "value": stored, "stored": True}

    def recall(self, key: str) -> Optional[Dict[str, Any]]:
        rows = self._query(
            "SELECT key, value, updated_at FROM memory WHERE key = ?", (key,)
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "key": row["key"],
            "value": row["value"],
            "updated_at": row["updated_at"],
            "iso": time.strftime(ISO, time.gmtime(row["updated_at"])),
        }

    def forget(self, key: str) -> bool:
        cur = self._execute("DELETE FROM memory WHERE key = ?", (key,))
        return cur.rowcount > 0

    def list_memory(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self._query(
            "SELECT key, value, updated_at FROM memory ORDER BY updated_at DESC LIMIT ?",
            (max(1, min(int(limit), 1000)),),
        )
        return [
            {
                "key": r["key"],
                "value": r["value"],
                "iso": time.strftime(ISO, time.gmtime(r["updated_at"])),
            }
            for r in rows
        ]

    # -- 10-steps-ahead ------------------------------------------------------
    def save_plan(self, prompt: str, steps: List[str]) -> Dict[str, Any]:
        if not steps:
            raise ValueError("plan needs at least one step")
        now = time.time()
        cur = self._execute(
            "INSERT INTO plans (prompt, created_at, iso, steps, current_step)"
            " VALUES (?,?,?,?,0)",
            (prompt[:4000], now, utc_now_iso(), json.dumps(steps[:10])),
        )
        return {
            "id": int(cur.lastrowid or 0),
            "prompt": prompt,
            "steps": steps[:10],
            "current_step": 0,
            "iso": time.strftime(ISO, time.gmtime(now)),
        }

    def latest_plan(self) -> Optional[Dict[str, Any]]:
        rows = self._query(
            "SELECT id, prompt, created_at, iso, steps, current_step FROM plans"
            " ORDER BY id DESC LIMIT 1"
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "id": row["id"],
            "prompt": row["prompt"],
            "iso": row["iso"],
            "steps": json.loads(row["steps"]),
            "current_step": row["current_step"],
        }

    def advance_plan(self) -> Optional[Dict[str, Any]]:
        plan = self.latest_plan()
        if not plan:
            return None
        nxt = min(plan["current_step"] + 1, len(plan["steps"]))
        self._execute(
            "UPDATE plans SET current_step = ? WHERE id = ?", (nxt, plan["id"])
        )
        plan["current_step"] = nxt
        return plan

    # -- stats ---------------------------------------------------------------
    def stats(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "journal_mode": self.journal_mode(),
            "timeout_seconds": 10.0,
            "chat_rows": self.chat_count(),
            "memory_keys": len(self.list_memory(1000)),
            "plans": int(self._query("SELECT COUNT(*) FROM plans")[0][0]),
            "cells": int(self._query("SELECT COUNT(*) FROM cells")[0][0]),
            "size_bytes": os.path.getsize(self.path) if os.path.exists(self.path) else 0,
        }
