# PURPOSE: CELL HUB — the one client for the project loop hub, over the Supabase REST API.
"""CELL HUB — the one client for the project loop hub, over the Supabase REST API.

The hub is the Chronos Supabase project. Its contract is the migration
`server/migrations/2026-12-14-project-loop.sql` in chronos-console: two tables
(`project_events`, `project_instructions`), one view (`loop_health`) and three
doors, every one a Postgres function called at `/rest/v1/rpc/<name>`:

    loop_event_write(p_project, p_kind, p_severity, p_mode, p_subject,
                     p_payload, p_correlation_id, p_idempotency_key)
    loop_instruction_write(p_to_project, p_from, p_action, p_reason,
                           p_payload, p_correlation_id)
    loop_instruction_close(p_id, p_project, p_status, p_result)

`loop_event_write` and `loop_instruction_close` are granted to `service_role`
only, so this client runs with the service key, on the owner's own machine.

Two names, read from the environment and nowhere else:

    HUB_SUPABASE_URL    the hub project's URL
    HUB_SUPABASE_KEY    its service key (legacy JWT or sb_secret_...)

Header rule, the same as `honeycomb/council.py`: the key always goes on
`apikey`. It goes on `Authorization: Bearer` only when it is a legacy JWT,
because a new `sb_secret_` key is not a JWT and the gateway refuses it there.

The key is never printed, never logged and never put in an error message.
Standard library only.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Mapping, Optional

__all__ = ["URL_NAME", "KEY_NAME", "HubUnavailable", "HubClient", "from_env"]

URL_NAME = "HUB_SUPABASE_URL"
KEY_NAME = "HUB_SUPABASE_KEY"


class HubUnavailable(RuntimeError):
    """The hub did not answer, or answered with something that is not JSON.

    The message names the door and the HTTP status. It never holds the key.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__("{}: {}".format(code, detail) if detail else code)
        self.code = code
        self.detail = detail


class HubClient:
    """rpc(name, args) calls a door; select(relation, query) reads rows."""

    def __init__(self, url: str, key: str, timeout: float = 20.0,
                 opener: Optional[Callable[..., Any]] = None) -> None:
        self.url = str(url or "").rstrip("/")
        self._key = str(key or "")
        self.timeout = float(timeout)
        self.opener = opener or urllib.request.urlopen

    def __repr__(self) -> str:  # never the key
        return "HubClient(url={!r})".format(self.url)

    def headers(self) -> Dict[str, str]:
        out = {
            "apikey": self._key,
            "content-type": "application/json",
            "accept": "application/json",
        }
        if self._key.startswith("eyJ"):
            # a legacy JWT is a signed token, so Bearer is correct for it
            out["authorization"] = "Bearer " + self._key
        return out

    def _send(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        data = None if body is None else json.dumps(body, sort_keys=True).encode("utf-8")
        request = urllib.request.Request(self.url + path, data=data, method=method,
                                         headers=self.headers())
        try:
            with self.opener(request, timeout=self.timeout) as reply:
                raw = reply.read()
        except urllib.error.HTTPError as error:
            text = ""
            try:
                text = error.read().decode("utf-8", "replace")[:300]
            except Exception:  # noqa: BLE001 - the status is enough
                text = ""
            finally:
                error.close()
            raise HubUnavailable("http_{}".format(error.code), "{} {}".format(path.split("?")[0], text))
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise HubUnavailable("unreachable", "{} {}".format(path.split("?")[0],
                                                               type(error).__name__))
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise HubUnavailable("bad_response", path.split("?")[0])

    def rpc(self, name: str, args: Dict[str, Any]) -> Any:
        return self._send("POST", "/rest/v1/rpc/" + name, args)

    def select(self, relation: str, query: Mapping[str, str]) -> List[Dict[str, Any]]:
        rows = self._send("GET", "/rest/v1/{}?{}".format(relation, urllib.parse.urlencode(query)))
        if not isinstance(rows, list):
            raise HubUnavailable("bad_response", relation)
        return [row for row in rows if isinstance(row, dict)]

    # -- the three doors, spelt once ---------------------------------
    def event(self, project: str, kind: str, severity: str, mode: str, subject: str,
              payload: Dict[str, Any], idempotency_key: str,
              correlation_id: Optional[str] = None) -> Dict[str, Any]:
        return _answer(self.rpc("loop_event_write", {
            "p_project": project,
            "p_kind": kind,
            "p_severity": severity,
            "p_mode": mode,
            "p_subject": str(subject)[:200],
            "p_payload": payload,
            "p_correlation_id": correlation_id,
            "p_idempotency_key": idempotency_key,
        }))

    def instruct(self, to_project: str, sender: str, action: str, reason: str,
                 payload: Dict[str, Any], correlation_id: Optional[str] = None) -> Dict[str, Any]:
        return _answer(self.rpc("loop_instruction_write", {
            "p_to_project": to_project,
            "p_from": sender,
            "p_action": action,
            "p_reason": str(reason)[:500],
            "p_payload": payload,
            "p_correlation_id": correlation_id,
        }))

    def close(self, instruction_id: int, project: str, status: str,
              result: Dict[str, Any]) -> Dict[str, Any]:
        return _answer(self.rpc("loop_instruction_close", {
            "p_id": int(instruction_id),
            "p_project": project,
            "p_status": status,
            "p_result": result,
        }))


def _answer(data: Any) -> Dict[str, Any]:
    """A door answers one jsonb object. PostgREST may wrap it in a list."""
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        return {"ok": False, "code": "bad_response"}
    return data


def from_env(env: Optional[Mapping[str, str]] = None, **kwargs: Any) -> Optional[HubClient]:
    """A client when both names are set, otherwise None: the loop is off."""
    source = os.environ if env is None else env
    url = str(source.get(URL_NAME) or "").strip()
    key = str(source.get(KEY_NAME) or "").strip()
    if not url or not key:
        return None
    return HubClient(url, key, **kwargs)
