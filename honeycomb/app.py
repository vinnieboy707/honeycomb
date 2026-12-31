# PURPOSE: Application state: vault, cell registry, limiter, router, MCP handler.
"""Application state: vault, cell registry, limiter, router, MCP handler."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

from . import ARCHITECT, VERSION
from .cells import CellRegistry
from .mcp import McpServer
from .ratelimit import SlidingWindowLimiter
from .router import Router
from .vault import Vault


class HoneycombApp:
    """One process, one vault, one registry, one router, one MCP handler."""

    def __init__(
        self,
        root: Optional[str] = None,
        vault_path: Optional[str] = None,
        host: str = "0.0.0.0",
        port: int = 8080,
        rate_limit: int = 120,
        rate_window: float = 60.0,
        log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.root = os.path.abspath(root or os.path.dirname(os.path.dirname(__file__)))
        self.update_root = self.root
        self.host = host
        self.port = port
        self.started_at = time.time()
        self.architect = ARCHITECT
        self.version = VERSION
        self._log = log or self._default_log
        self._log_lock = threading.Lock()

        default_vault = os.path.join(self.root, "vault_store.db")
        self.vault_path = os.path.abspath(
            vault_path or os.environ.get("HONEYCOMB_VAULT") or default_vault
        )
        self.vault = Vault(self.vault_path)
        self.cells = CellRegistry(self.vault)
        self.limiter = SlidingWindowLimiter(limit=rate_limit, window_seconds=rate_window)
        self.manifest_path = os.path.join(self.root, "config", "honeycomb_mcp_manifest.json")
        self.router = Router(self)
        self.mcp = McpServer(self)

    # -- logging -------------------------------------------------------------
    @staticmethod
    def _default_log(message: str) -> None:
        sys.stderr.write(message + "\n")
        sys.stderr.flush()

    def log(self, message: str) -> None:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._log_lock:
            self._log("{} {}".format(stamp, message))

    # -- config manifest (CELL XVI) -----------------------------------------
    def load_manifest(self) -> Dict[str, Any]:
        try:
            with open(self.manifest_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError) as exc:
            self.log("manifest unreadable at {}: {}".format(self.manifest_path, exc))
            return {}

    # -- lifecycle -----------------------------------------------------------
    def close(self) -> None:
        try:
            self.vault.close()
        except Exception as exc:  # never fail shutdown on the vault
            self.log("vault close error: {}".format(exc))

    def describe(self) -> Dict[str, Any]:
        return {
            "root": self.root,
            "vault": self.vault.stats(),
            "cells": self.cells.count(),
            "rate_limit": self.limiter.stats(),
            "manifest": self.manifest_path,
            "pid": os.getpid(),
        }
