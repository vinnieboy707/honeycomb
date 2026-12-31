# PURPOSE: CELL LOGS — one writer for every log line, error and test result.
"""CELL LOGS — one writer for every log line, error and test result.

Two jobs:

    log(...)   write one row
    fail(...)  write one row with a repro block, and require the trace id

The rule that shapes this file: no value ever leaves the process in a row.
Before a row is built, every text field goes through `Redactor`. A key, a
private key, a token, a bearer header or a labelled secret becomes
`[redacted]`. If the text cannot be proven clean, the write is refused. An
unclean row is never written and never "best effort".

Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Callable

__all__ = [
    "LEVELS",
    "KINDS",
    "CHAINS",
    "PLACEHOLDER",
    "RedactionError",
    "Redactor",
    "LogRefused",
    "CellLog",
    "SqliteBackend",
    "SupabaseLogBackend",
    "env_digest",
    "client_from_env",
]

LEVELS = ("debug", "info", "warn", "error", "fatal")
KINDS = ("log", "error", "lint", "build", "test", "trade", "secret", "vote")
CHAINS = ("", "base", "arb", "sol")

PLACEHOLDER = "[redacted]"

_CELL = re.compile(r"^CELL [A-Z0-9][A-Z0-9 -]{0,47}$")

MAX_TEXT = 4000
MAX_DETAIL = 4000


class RedactionError(RuntimeError):
    """The text cannot be proven free of secret values. The write is refused."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__("redaction refused: code=" + code)


class LogRefused(RuntimeError):
    """A row was refused before any write. The message holds a code, never a value."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(
            "log refused: code={}{}".format(code, " detail=" + detail if detail else "")
        )


def env_digest(env: Optional[Dict[str, str]] = None) -> str:
    """Hash of the environment NAMES and the interpreter version. Never a value."""
    source = os.environ if env is None else env
    names = "\n".join(sorted(source.keys()))
    material = names + "|" + platform.python_version()
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# redaction
# --------------------------------------------------------------------------- #

class Redactor:
    """Finds secret-shaped text and replaces it. Fails closed."""

    # Substituted patterns. Order matters: the widest match goes first.
    PEM = re.compile(
        r"-----BEGIN[^\n]*PRIVATE KEY-----.*?-----END[^\n]*PRIVATE KEY-----",
        re.DOTALL,
    )
    AUTHZ = re.compile(r"(?i)\bauthorization\s*:\s*[^\r\n]+")
    BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]{8,}")
    LABEL = re.compile(
        r"(?i)\b(api[_-]?key|apikey|token|secret|password|passwd|pwd|"
        r"private[_-]?key|mnemonic|seed[_ ]?phrase)\b"
        r"(\s*[:=]\s*)"
        r"(['\"]?)"
        r"([^\s'\"]{6,})"
    )
    JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
    AKIA = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
    HEX64 = re.compile(r"\b0x[0-9a-fA-F]{64}\b")
    HEX = re.compile(r"\b[0-9a-fA-F]{64}\b")
    SK = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")

    # A pattern that still matches after substitution means the text was only
    # partly cleaned. Refuse, do not guess.
    RESIDUAL = (
        re.compile(r"-----BEGIN[^\n]*PRIVATE KEY"),
        re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]{8,}"),
        re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        re.compile(r"\b0x[0-9a-fA-F]{64}\b"),
        re.compile(r"\b[0-9a-fA-F]{64}\b"),
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        re.compile(r"(?i)\bauthorization\s*:(?!\s*\[redacted\])[^\r\n]*"),
        re.compile(
            r"(?i)\b(api[_-]?key|apikey|token|secret|password|passwd|pwd|"
            r"private[_-]?key|mnemonic|seed[_ ]?phrase)\b"
            r"(\s*[:=]\s*)(['\"]?)(?!\[redacted\])[^\s'\"]{6,}"
        ),
    )

    def _keep_label(self, match: "re.Match[str]") -> str:
        return "{}{}{}{}".format(match.group(1), match.group(2), match.group(3), PLACEHOLDER)

    def clean(self, text: str) -> str:
        if not isinstance(text, str):
            raise RedactionError("not_text")
        if "\x00" in text:
            raise RedactionError("binary")

        out = self.PEM.sub(PLACEHOLDER, text)
        out = self.AUTHZ.sub("authorization: " + PLACEHOLDER, out)
        out = self.BEARER.sub("bearer " + PLACEHOLDER, out)
        out = self.LABEL.sub(self._keep_label, out)
        out = self.JWT.sub(PLACEHOLDER, out)
        out = self.AKIA.sub(PLACEHOLDER, out)
        out = self.HEX64.sub(PLACEHOLDER, out)
        out = self.HEX.sub(PLACEHOLDER, out)
        out = self.SK.sub(PLACEHOLDER, out)

        for pattern in self.RESIDUAL:
            if pattern.search(out):
                raise RedactionError("residual_match")

        if len(out) > MAX_TEXT:
            out = out[:MAX_TEXT] + "...[truncated]"
        return out

    def is_clean(self, text: str) -> bool:
        try:
            self.clean(text)
        except RedactionError:
            return False
        return True

    def clean_obj(self, value: Any) -> Any:
        """Walk a plain value and clean every string. Refuses anything else."""
        if isinstance(value, str):
            return self.clean(value)
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, dict):
            return {str(k): self.clean_obj(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.clean_obj(item) for item in value]
        raise RedactionError("not_text")


# --------------------------------------------------------------------------- #
# backends
# --------------------------------------------------------------------------- #

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS cell_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT    NOT NULL,
    level         TEXT    NOT NULL,
    kind          TEXT    NOT NULL,
    source_cell   TEXT    NOT NULL,
    chain         TEXT    NOT NULL DEFAULT '',
    trace_id      TEXT    NOT NULL,
    span_id       TEXT    NOT NULL DEFAULT '',
    component     TEXT    NOT NULL DEFAULT 'honeycomb',
    command       TEXT    NOT NULL DEFAULT '',
    exit_code     INTEGER,
    duration_ms   REAL,
    message       TEXT    NOT NULL,
    error_type    TEXT    NOT NULL DEFAULT '',
    error_detail  TEXT    NOT NULL DEFAULT '',
    file          TEXT    NOT NULL DEFAULT '',
    line          INTEGER,
    context       TEXT    NOT NULL DEFAULT '{}',
    rule_id       TEXT    NOT NULL DEFAULT '',
    rule_version  TEXT    NOT NULL DEFAULT '',
    repro         TEXT    NOT NULL DEFAULT '{}',
    commit_sha    TEXT    NOT NULL DEFAULT '',
    artifact_hash TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_cell_log_cell_time ON cell_log (source_cell, ts DESC);
CREATE INDEX IF NOT EXISTS idx_cell_log_trace ON cell_log (trace_id);

CREATE TRIGGER IF NOT EXISTS cell_log_no_update
BEFORE UPDATE ON cell_log
BEGIN SELECT RAISE(ABORT, 'cell_log is append only'); END;

CREATE TRIGGER IF NOT EXISTS cell_log_no_delete
BEFORE DELETE ON cell_log
BEGIN SELECT RAISE(ABORT, 'cell_log is append only'); END;
"""


class SqliteBackend:
    """Local table, same columns and the same append-only triggers."""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        if path != ":memory:":
            parent = os.path.dirname(os.path.abspath(os.path.expanduser(path)))
            if parent:
                os.makedirs(parent, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SQLITE_SCHEMA)

    def write(self, row: Dict[str, Any]) -> int:
        columns = [
            "ts", "level", "kind", "source_cell", "chain", "trace_id", "span_id",
            "component", "command", "exit_code", "duration_ms", "message",
            "error_type", "error_detail", "file", "line", "context", "rule_id",
            "rule_version", "repro", "commit_sha", "artifact_hash",
        ]
        values = []
        for column in columns:
            value = row.get(column)
            if column in ("context", "repro") and not isinstance(value, str):
                value = json.dumps(value, sort_keys=True)
            values.append(value)
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            cursor = conn.execute(
                "INSERT INTO cell_log ({}) VALUES ({})".format(
                    ", ".join(columns), ", ".join("?" for _ in columns)
                ),
                values,
            )
            return int(cursor.lastrowid)

    def recent(self, limit: int = 200, failing_only: bool = True,
               since: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM cell_log WHERE 1=1"
        params: List[Any] = []
        if since:
            query += " AND ts >= ?"
            params.append(since)
        if failing_only:
            query += (" AND (level IN ('error','fatal') OR kind = 'error'"
                      " OR (exit_code IS NOT NULL AND exit_code <> 0))")
        query += " ORDER BY ts DESC LIMIT ?"
        params.append(int(limit))
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute(query, params).fetchall()]
        for row in rows:
            for key in ("context", "repro"):
                if isinstance(row.get(key), str):
                    try:
                        row[key] = json.loads(row[key])
                    # A row written before this reader existed, or by a hand, can
                    # hold plain text here. That text is shown as it is; a
                    # decode failure is not a reason to hide the row.
                    except ValueError:
                        pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)
        return rows


class SupabaseLogBackend:
    """Calls cell_log_write() and cell_log_read() over PostgREST."""

    def __init__(self, url: Optional[str] = None, anon_key: Optional[str] = None,
                 timeout: float = 10.0,
                 opener: Optional[Callable[..., Any]] = None) -> None:
        self.url = (url if url is not None else os.environ.get("SUPABASE_URL", "")).rstrip("/")
        self.anon_key = (anon_key if anon_key is not None
                         else os.environ.get("SUPABASE_ANON_KEY", ""))
        self.timeout = float(timeout)
        self.opener = opener or urllib.request.urlopen

    def configured(self) -> bool:
        return bool(self.url and self.anon_key)

    def _rpc(self, name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.configured():
            return {"ok": False, "code": "backend_not_configured"}
        request = urllib.request.Request(
            self.url + "/rest/v1/rpc/" + name,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "apikey": self.anon_key,
                "authorization": "Bearer " + self.anon_key,
                "content-type": "application/json",
                "accept": "application/json",
            },
        )
        try:
            with self.opener(request, timeout=self.timeout) as response:
                body = response.read()
        except urllib.error.HTTPError:
            return {"ok": False, "code": "backend_unreachable"}
        except (urllib.error.URLError, OSError, ValueError):
            return {"ok": False, "code": "backend_unreachable"}
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {"ok": False, "code": "bad_response"}
        if isinstance(data, list):
            data = data[0] if data else {}
        if not isinstance(data, dict):
            return {"ok": False, "code": "bad_response"}
        return data

    def write(self, row: Dict[str, Any], cell: str = "", token: str = "") -> Dict[str, Any]:
        return self._rpc("cell_log_write",
                         {"p_cell": cell, "p_token": token, "p_row": row})

    def recent(self, limit: int = 200, failing_only: bool = True,
               since: Optional[str] = None,
               cell: str = "", token: str = "") -> List[Dict[str, Any]]:
        answer = self._rpc("cell_log_read", {
            "p_cell": cell, "p_token": token, "p_limit": int(limit),
            "p_since": since, "p_failing": bool(failing_only),
        })
        if not answer.get("ok"):
            raise LogRefused(str(answer.get("code") or "read_failed"))
        rows = answer.get("rows") or []
        return [row for row in rows if isinstance(row, dict)]


# --------------------------------------------------------------------------- #
# the writer
# --------------------------------------------------------------------------- #

class CellLog:
    """One writer for one cell. Build, clean, then write."""

    def __init__(self, source_cell: str, backend: Optional[Any] = None,
                 token_provider: Optional[Callable[[str], Optional[str]]] = None,
                 redactor: Optional[Redactor] = None) -> None:
        cell = str(source_cell or "").strip().upper()
        if not _CELL.match(cell):
            raise LogRefused("bad_cell", "a cell name looks like 'CELL BASE-HUNT'")
        self.source_cell = cell
        self.backend = backend if backend is not None else SqliteBackend()
        self.token_provider = token_provider or self._token_from_env
        self.redactor = redactor or Redactor()

    @staticmethod
    def _token_from_env(cell: str) -> Optional[str]:
        key = "HONEYCOMB_TOKEN_" + re.sub(r"[^A-Z0-9]+", "_", cell.upper()).strip("_")
        return os.environ.get(key) or None

    # -- internals ----------------------------------------------------------
    def _text(self, value: Any, limit: int = MAX_TEXT) -> str:
        if value is None:
            return ""
        try:
            clean = self.redactor.clean(str(value))
        except RedactionError as error:
            raise LogRefused("redaction_failed", error.code)
        return clean[:limit]

    def _prepare(self, level: str, kind: str, message: str, trace_id: Optional[str],
                 chain: str, component: str, command: str, exit_code: Optional[int],
                 duration_ms: Optional[float], error_type: str, error_detail: str,
                 file: str, line: Optional[int], context: Optional[Dict[str, Any]],
                 rule_id: str, rule_version: str, repro: Optional[Dict[str, Any]],
                 commit_sha: str, artifact_hash: str, span_id: str) -> Dict[str, Any]:
        level = str(level or "info").lower()
        kind = str(kind or "log").lower()
        if level not in LEVELS:
            raise LogRefused("bad_level")
        if kind not in KINDS:
            raise LogRefused("bad_kind")
        chain = str(chain or "").lower()
        if chain not in CHAINS:
            raise LogRefused("bad_chain")

        trace = str(trace_id or "").strip() or uuid.uuid4().hex

        repro_obj: Dict[str, Any] = {}
        if repro is not None:
            try:
                repro_obj = self.redactor.clean_obj(dict(repro))
            except RedactionError as error:
                raise LogRefused("redaction_failed", error.code)

        if level in ("error", "fatal"):
            missing = [key for key in ("command", "commit_sha", "env_digest", "input_hash")
                       if not str(repro_obj.get(key, "")).strip()]
            if missing:
                raise LogRefused("incomplete_repro", "missing " + ", ".join(missing))

        try:
            context_obj = self.redactor.clean_obj(dict(context or {}))
        except RedactionError as error:
            raise LogRefused("redaction_failed", error.code)

        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "level": level,
            "kind": kind,
            "source_cell": self.source_cell,
            "chain": chain,
            "trace_id": trace,
            "span_id": self._text(span_id, 120),
            "component": self._text(component, 60) or "honeycomb",
            "command": self._text(command, 500),
            "exit_code": None if exit_code is None else int(exit_code),
            "duration_ms": None if duration_ms is None else float(duration_ms),
            "message": self._text(message) or "(no message)",
            "error_type": self._text(error_type, 120),
            "error_detail": self._text(error_detail, MAX_DETAIL),
            "file": self._text(file, 300),
            "line": None if line is None else int(line),
            "context": context_obj,
            "rule_id": self._text(rule_id, 60),
            "rule_version": self._text(rule_version, 20),
            "repro": repro_obj,
            "commit_sha": self._text(commit_sha, 64),
            "artifact_hash": self._text(artifact_hash, 64),
        }
        return row

    def _write(self, row: Dict[str, Any]) -> int:
        backend = self.backend
        try:
            if hasattr(backend, "token_provider") or isinstance(backend, SupabaseLogBackend):
                token = self.token_provider(self.source_cell)
                if not token:
                    raise LogRefused("no_token")
                answer = backend.write(row, cell=self.source_cell, token=token)
                if not answer.get("ok"):
                    raise LogRefused(str(answer.get("code") or "write_failed"))
                return int(answer.get("id") or 0)
            return int(backend.write(row))
        except LogRefused:
            raise
        except Exception:
            raise LogRefused("write_failed")

    # -- the two jobs -------------------------------------------------------
    def log(self, message: str, *, level: str = "info", kind: str = "log",
            trace_id: Optional[str] = None, chain: str = "", component: str = "honeycomb",
            command: str = "", exit_code: Optional[int] = None,
            duration_ms: Optional[float] = None, error_type: str = "",
            error_detail: str = "", file: str = "", line: Optional[int] = None,
            context: Optional[Dict[str, Any]] = None, rule_id: str = "",
            rule_version: str = "", repro: Optional[Dict[str, Any]] = None,
            commit_sha: str = "", artifact_hash: str = "",
            span_id: str = "") -> int:
        row = self._prepare(level, kind, message, trace_id, chain, component, command,
                            exit_code, duration_ms, error_type, error_detail, file,
                            line, context, rule_id, rule_version, repro,
                            commit_sha, artifact_hash, span_id)
        return self._write(row)

    def fail(self, message: str, *, trace_id: str, repro: Dict[str, Any],
             level: str = "error", kind: str = "error", **rest: Any) -> int:
        """A failure needs a trace id and a full repro block, or it is not written."""
        if not str(trace_id or "").strip():
            raise LogRefused("missing_trace")
        if not isinstance(repro, dict) or not repro:
            raise LogRefused("incomplete_repro", "no repro block")
        missing = [key for key in ("command", "commit_sha", "env_digest", "input_hash")
                   if not str(repro.get(key, "")).strip()]
        if missing:
            raise LogRefused("incomplete_repro", "missing " + ", ".join(missing))
        return self.log(message, level=level, kind=kind, trace_id=trace_id,
                        repro=repro, **rest)


def client_from_env(source_cell: str) -> CellLog:
    """A backend from the environment: Supabase when set, local sqlite otherwise."""
    backend = SupabaseLogBackend()
    if backend.configured():
        return CellLog(source_cell, backend=backend)
    path = os.environ.get("HONEYCOMB_CELL_LOG_DB", "vault_store.db")
    return CellLog(source_cell, backend=SqliteBackend(path))
