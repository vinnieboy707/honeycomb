"""Honeycomb Cloud MCP Cluster Server (v22.0.0-real-execution).

Built to the two surviving canon documents:

  * HONEYCOMB-v22-mindstate.md   (v22.0.0-real-execution)
  * HONEYCOMB-runbook-v15.md     (v15.0.0-master-canon)

Architect: Vinny (Founder & CTO / vinnieboy707)

Everything in this package is Python standard library only. There are no
third-party runtime dependencies, so `python3 honeycomb_mcp_server.py
--hybrid 8080` cannot fail on a clean machine for a missing wheel.
"""

from __future__ import annotations

# --- Canon identity (quoted from HONEYCOMB-v22-mindstate.md) -----------------
VERSION = "22.0.0-real-execution"
RUNBOOK_VERSION = "15.0.0-master-canon"
ARCHITECT = "Vinny / vinnieboy707 (Founder & CTO)"
SERVER_NAME = "honeycomb-cloud-mcp"

# Web UI identity (mind state §1.3): prompt vinny@gcloud-sovereign:~$,
# results printed under [pickle-rick-c137].
PROMPT_USER_HOST = "vinny@gcloud-sovereign"
AGENT_SIGIL = "[pickle-rick-c137]"

# Cell count from mind state §2 (CELL ALPHA .. CELL OMEGA = 21).
CELL_COUNT = 21

DEFAULT_PORT = 8080
FAILOVER_PORT = 8081

__all__ = [
    "VERSION",
    "RUNBOOK_VERSION",
    "ARCHITECT",
    "SERVER_NAME",
    "PROMPT_USER_HOST",
    "AGENT_SIGIL",
    "CELL_COUNT",
    "DEFAULT_PORT",
    "FAILOVER_PORT",
]
