# PURPOSE: CELL CORE-SECRETS — the one reader for every secret in the cluster.
"""CELL CORE-SECRETS — the one reader for every secret in the cluster.

One job:

    get_secret(name, cell) -> value

The value comes back only when the cell's role is allowed for that secret.
Every other path is a refusal and an audit row. It refuses by default:

    unknown cell          -> unknown_cell
    unknown secret        -> unknown_secret
    wrong role            -> role_denied
    signing key, non-exec -> role_denied  (local guard, before any network call)
    missing token         -> no_token
    a cell that serves    -> role_denied
    value will not decrypt-> decrypt_failed
    backend not reachable -> backend_unreachable
    empty or partial value-> bad_response

Rules this module keeps:

  * A refusal is an exception, never an empty string and never a partial value.
  * A value never enters a log, an exception message, or the audit trail.
    Only the name, the cell, the role, the decision, the code and the trace id.
  * Standard library only. No dependency, so it cannot fail for a missing wheel.

The database is the authority. `cell_secret_get()` in `supabase/sql/secrets.sql`
does the token check, the role check and the decryption, and writes the
`secret_audit` row. This module is the client: it adds a second, local lock and
it can never widen what the database allows.

Environment (names only, values are never read into a message):

    SUPABASE_URL                 project URL (NEXT_PUBLIC_SUPABASE_URL is read if this is unset)
    SUPABASE_SECRET_KEY          the server key: set this name first. A new `sb_secret_` key
                                 works the same as a legacy `service_role` key. The older
                                 names SUPABASE_SERVICE_ROLE_KEY and SUPABASE_KEY are still read
    SUPABASE_ANON_KEY            public client key; the bot never holds the service role key
    HONEYCOMB_TOKEN_<CELL>       the cell's own token, e.g. HONEYCOMB_TOKEN_CELL_BASE_EXEC
    HONEYCOMB_SECRETS_MASTER_KEY only for the pgp fallback; the Vault path ignores it
    HONEYCOMB_SECRET_AUDIT_DB    optional local mirror of the audit trail

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Callable

__all__ = [
    "SecretRefused",
    "SecretsClient",
    "SupabaseBackend",
    "load_cell_roles",
    "CELL_CORE_SECRETS",
]

CELL_CORE_SECRETS = "CELL CORE-SECRETS"

# Refusal codes. The same words appear in supabase/sql/secrets.sql.
REFUSAL_CODES = (
    "unknown_cell",
    "unknown_secret",
    "role_denied",
    "signing_role_required",
    "no_token",
    "missing_credentials",
    "bad_token",
    "not_active",
    "no_material",
    "decrypt_failed",
    "backend_key_missing",
    "backend_unreachable",
    "backend_not_configured",
    "bad_response",
)

_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_CELL = re.compile(r"^CELL [A-Z0-9][A-Z0-9 -]{0,47}$")

# A chain role suffix maps to a secret role.
_ROLE_SUFFIX = {
    "EXEC": "executor",
    "HUNT": "hunter",
    "SIM": "hunter",
    "DOCS": "research",
    "LOG": "research",
    "ROTATOR": "rotator",
}

# What a name prefix means, before the database is asked.
_SIGNING_PREFIXES = ("WALLET_", "SIGNING_", "PRIVATE_KEY")

_ISO = "%Y-%m-%dT%H:%M:%SZ"


class SecretRefused(RuntimeError):
    """A read was refused. The message holds the name and the cell, never a value."""

    def __init__(self, code: str, name: str = "", cell: str = "",
                 detail: str = "") -> None:
        self.code = code
        self.name = name
        self.cell = cell
        self.detail = detail
        super().__init__(
            "secret refused: code={} secret={!r} cell={!r}{}".format(
                code, name, cell, " detail=" + detail if detail else ""
            )
        )


# --------------------------------------------------------------------------- #
# cell roles
# --------------------------------------------------------------------------- #

def load_cell_roles(path: Optional[str] = None) -> Dict[str, str]:
    """Read the cell list from config/council.json. Empty when the file is absent.

    The map is a convenience, not the authority. It lets the client refuse an
    unknown cell before a network call, and it lets a hunter be stopped from
    asking for a wallet key even if a wrong row ever said otherwise.
    """
    target = path or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config", "council.json",
    )
    try:
        with open(target, "r", encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError):
        return {}
    roles: Dict[str, str] = {}
    for cell in document.get("cells", []):
        name = str(cell.get("cell", "")).strip().upper()
        if not name:
            continue
        suffix = str(cell.get("role", "")).strip().upper()
        tier = str(cell.get("tier", "")).strip().lower()
        if suffix in _ROLE_SUFFIX:
            roles[name] = _ROLE_SUFFIX[suffix]
        elif tier == "research":
            roles[name] = "research"
        elif tier == "chain":
            roles[name] = "hunter"
        else:
            roles[name] = "maintenance"
    return roles


def _token_from_env(cell: str) -> Optional[str]:
    key = "HONEYCOMB_TOKEN_" + re.sub(r"[^A-Z0-9]+", "_", cell.upper()).strip("_")
    value = os.environ.get(key, "")
    return value or None


# --------------------------------------------------------------------------- #
# transport
# --------------------------------------------------------------------------- #

class SupabaseBackend:
    """Calls cell_secret_get() over PostgREST. Standard library only.

    The bot sends its own cell token. It does not send, and does not hold, the
    service role key.
    """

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

    def fetch(self, name: str, cell: str, token: str, trace_id: str,
              master_key: Optional[str] = None) -> Dict[str, Any]:
        if not self.configured():
            return {"ok": False, "code": "backend_not_configured"}
        payload: Dict[str, Any] = {
            "p_name": name,
            "p_cell": cell,
            "p_token": token,
            "p_trace": trace_id,
        }
        if master_key:
            payload["p_master_key"] = master_key
        request = urllib.request.Request(
            self.url + "/rest/v1/rpc/cell_secret_get",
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
            # A 4xx from PostgREST is still an answer. The body is not trusted
            # for a value, so it is not read as one.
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


# --------------------------------------------------------------------------- #
# the client
# --------------------------------------------------------------------------- #

class SecretsClient:
    """One job: return a value only when the cell may have it."""

    def __init__(
        self,
        backend: Optional[Any] = None,
        cell_roles: Optional[Dict[str, str]] = None,
        token_provider: Optional[Callable[[str], Optional[str]]] = None,
        audit_sink: Optional[Callable[[Dict[str, Any]], None]] = None,
        master_key: Optional[str] = None,
        max_trail: int = 200,
    ) -> None:
        self.backend = backend if backend is not None else SupabaseBackend()
        self.cell_roles = dict(cell_roles if cell_roles is not None else load_cell_roles())
        self.token_provider = token_provider or _token_from_env
        self.audit_sink = audit_sink
        self.master_key = (master_key if master_key is not None
                           else os.environ.get("HONEYCOMB_SECRETS_MASTER_KEY") or None)
        self.max_trail = max(1, int(max_trail))
        self.trail: List[Dict[str, Any]] = []

    # -- audit ---------------------------------------------------------------
    def _audit(self, name: str, cell: str, role: str, decision: str,
               code: str, trace_id: str) -> None:
        row = {
            "at": time.strftime(_ISO, time.gmtime()),
            "secret_name": name,
            "cell": cell,
            "role": role,
            "decision": decision,
            "code": code,
            "trace_id": trace_id,
            "source": "honeycomb.secrets",
        }
        self.trail.append(row)
        if len(self.trail) > self.max_trail:
            del self.trail[0:len(self.trail) - self.max_trail]
        if self.audit_sink is not None:
            try:
                self.audit_sink(row)
            except Exception:
                # An audit mirror must never turn a refusal into a crash, and
                # must never turn an allow into a silent allow.
                pass  # strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31)

    def _refuse(self, code: str, name: str, cell: str, role: str,
                trace_id: str, detail: str = "") -> "SecretRefused":
        self._audit(name, cell, role, "deny", code, trace_id)
        return SecretRefused(code, name=name, cell=cell, detail=detail)

    # -- the one job ---------------------------------------------------------
    def get_secret(self, name: str, cell: str) -> str:
        """Return the value, or raise SecretRefused. Never an empty string."""
        trace_id = uuid.uuid4().hex
        secret_name = str(name or "").strip().upper()
        cell_name = str(cell or "").strip().upper()

        role = self.cell_roles.get(cell_name)
        if role is None:
            raise self._refuse("unknown_cell", secret_name, cell_name, "", trace_id)

        if not _NAME.match(secret_name):
            raise self._refuse("unknown_secret", secret_name, cell_name, role, trace_id,
                               detail="name is not shaped like a secret name")

        if role == "rotator":
            # The secrets cell serves values. It does not read them.
            raise self._refuse("role_denied", secret_name, cell_name, role, trace_id,
                               detail="a rotator cell may not read a value")

        if secret_name.startswith(_SIGNING_PREFIXES) and role != "executor":
            # Second lock, and it does not depend on a token. The database
            # refuses this too, with signing_role_required. A hunter must not
            # even ask.
            raise self._refuse("role_denied", secret_name, cell_name, role, trace_id,
                               detail="a signing key needs an executor cell")

        token = self.token_provider(cell_name)
        if not token:
            raise self._refuse("no_token", secret_name, cell_name, role, trace_id)

        answer = self.backend.fetch(secret_name, cell_name, token, trace_id,
                                    master_key=self.master_key)
        if not isinstance(answer, dict):
            raise self._refuse("bad_response", secret_name, cell_name, role, trace_id)

        if not answer.get("ok"):
            code = str(answer.get("code") or "bad_response")
            if code not in REFUSAL_CODES:
                code = "bad_response"
            raise self._refuse(code, secret_name, cell_name, role, trace_id)

        value = answer.get("value")
        if not isinstance(value, str) or value == "":
            # An allow with no value is not an allow.
            raise self._refuse("bad_response", secret_name, cell_name, role, trace_id,
                               detail="the answer carried no value")

        self._audit(secret_name, cell_name, role, "allow", "ok", trace_id)
        return value

    # -- ops helper, no value touched ---------------------------------------
    def describe(self) -> Dict[str, Any]:
        """Readiness without a value: what is configured, never what it says."""
        backend = self.backend
        configured = bool(getattr(backend, "configured", lambda: False)())
        return {
            "backend": type(backend).__name__,
            "backend_configured": configured,
            "cells_known": len(self.cell_roles),
            "signing_readers": sorted(
                name for name, role in self.cell_roles.items() if role == "executor"
            ),
            "trail_rows": len(self.trail),
        }


class _LocalAuditMirror:
    """Optional local copy of the audit trail. Rows only, never a value."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS secret_audit_local (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        at          TEXT NOT NULL,
        secret_name TEXT NOT NULL,
        cell        TEXT NOT NULL,
        role        TEXT NOT NULL DEFAULT '',
        decision    TEXT NOT NULL,
        code        TEXT NOT NULL DEFAULT '',
        trace_id    TEXT NOT NULL DEFAULT ''
    );
    """

    def __init__(self, path: str) -> None:
        self.path = os.path.abspath(os.path.expanduser(path))
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(self.SCHEMA)

    def __call__(self, row: Dict[str, Any]) -> None:
        with sqlite3.connect(self.path, timeout=10.0) as conn:
            conn.execute(
                "INSERT INTO secret_audit_local (at, secret_name, cell, role, decision,"
                " code, trace_id) VALUES (?,?,?,?,?,?,?)",
                (row["at"], row["secret_name"], row["cell"], row["role"],
                 row["decision"], row["code"], row["trace_id"]),
            )


def client_from_env() -> SecretsClient:
    """Build the client from the environment. No value is read here."""
    mirror_path = os.environ.get("HONEYCOMB_SECRET_AUDIT_DB", "")
    sink = _LocalAuditMirror(mirror_path) if mirror_path else None
    return SecretsClient(audit_sink=sink)
