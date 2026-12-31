# PURPOSE: Test file that checks test secrets for honeycomb.
"""Tests for CELL CORE-SECRETS (honeycomb/secrets.py).

No network. No real key. No real token. The values used here are obviously
fake strings, and the ciphertext is a stand-in string, not an encrypted one.

The fake backend stands in for `cell_secret_get()` in Supabase and returns the
same JSON shape the SQL function returns, including the refusal codes. That is
what these tests prove: the client refuses in every case, writes one audit row
either way, and never lets a value reach a message, a trail row or an empty
return.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

import unittest

from honeycomb.secrets import (
    SecretRefused,
    SecretsClient,
    SupabaseBackend,
    load_cell_roles,
)

# Cell -> role. The real map comes from config/council.json. These are the
# roles the spec gives those cells.
CELLS = {
    "CELL BASE-EXEC": "executor",
    "CELL BASE-HUNT": "hunter",
    "CELL RESEARCH": "research",
    "CELL MAINT": "maintenance",
    "CELL CORE-SECRETS": "rotator",
}

TOKENS = {
    "CELL BASE-EXEC": "fake-token-executor-not-a-real-token",
    "CELL BASE-HUNT": "fake-token-hunter-not-a-real-token",
    "CELL MAINT": "fake-token-maintenance-not-a-real-token",
    "CELL RESEARCH": "fake-token-research-not-a-real-token",
}

# Obviously fake values. Nothing here is a key, and nothing is encrypted.
FAKE_RPC_VALUE = "FAKE-rpc-endpoint-value-for-test-only"
FAKE_WALLET_VALUE = "FAKE-wallet-value-for-test-only"


class FakeBackend:
    """Stands in for cell_secret_get() in Supabase.

    `rows` is the cell_secrets table. `code` forces a refusal so a failure can
    be proved without a real tampered ciphertext.
    """

    def __init__(self, rows, tokens=None):
        self.rows = rows
        self.tokens = dict(TOKENS if tokens is None else tokens)
        self.calls = []

    def fetch(self, name, cell, token, trace_id, master_key=None):
        self.calls.append({"name": name, "cell": cell, "trace": trace_id})
        if self.tokens.get(cell) != token:
            return {"ok": False, "code": "bad_token"}
        row = self.rows.get(name)
        if row is None:
            return {"ok": False, "code": "unknown_secret"}
        if row.get("code"):
            return {"ok": False, "code": row["code"]}
        if row.get("state", "active") != "active":
            return {"ok": False, "code": "not_active"}
        if row["kind"] == "signing" and cell != "CELL BASE-EXEC":
            return {"ok": False, "code": "signing_role_required"}
        if row["role"] != "all" and row["role"] != CELLS.get(cell):
            return {"ok": False, "code": "role_denied"}
        return {"ok": True, "name": name, "scope": row.get("scope", "global"),
                "version": row.get("version", 1), "value": row["value"]}


def rows():
    return {
        "RPC_BASE_PRIMARY": {"role": "hunter", "kind": "rpc",
                             "value": FAKE_RPC_VALUE},
        "WALLET_BASE_EXECUTOR": {"role": "executor", "kind": "signing",
                                 "value": FAKE_WALLET_VALUE},
        "RELAY_TOKEN": {"role": "maintenance", "kind": "token", "value": "FAKE-relay"},
        "DECLARED_ONLY": {"role": "all", "kind": "api", "value": "", "state": "declared"},
    }


def build(rows_override=None, tokens=None, token_provider=None):
    backend = FakeBackend(rows_override if rows_override is not None else rows(), tokens)
    client = SecretsClient(
        backend=backend,
        cell_roles=dict(CELLS),
        token_provider=token_provider or (lambda cell: TOKENS.get(cell)),
    )
    return client, backend


class TestRefusals(unittest.TestCase):
    def test_allowed_read_returns_the_value_and_audits_allow(self):
        client, backend = build()
        value = client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(value, FAKE_RPC_VALUE)
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(client.trail[-1]["decision"], "allow")
        self.assertEqual(client.trail[-1]["code"], "ok")
        self.assertTrue(client.trail[-1]["trace_id"])

    def test_denied_role_is_refused(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RELAY_TOKEN", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "role_denied")
        self.assertEqual(client.trail[-1]["decision"], "deny")
        self.assertEqual(client.trail[-1]["code"], "role_denied")
        self.assertEqual(len(backend.calls), 1)

    def test_unknown_secret_is_refused(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("NOT_A_SECRET", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "unknown_secret")
        self.assertEqual(client.trail[-1]["decision"], "deny")

    def test_bad_token_is_refused(self):
        client, backend = build(token_provider=lambda cell: "wrong-token")
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "bad_token")
        self.assertEqual(client.trail[-1]["decision"], "deny")

    def test_tampered_ciphertext_is_refused(self):
        # The row stands for a value whose ciphertext no longer decrypts. The
        # database answers decrypt_failed. The client must not guess.
        broken = rows()
        broken["RPC_BASE_PRIMARY"]["code"] = "decrypt_failed"
        client, backend = build(broken)
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "decrypt_failed")
        self.assertEqual(client.trail[-1]["code"], "decrypt_failed")

    def test_unknown_cell_is_refused_before_any_call(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL NOPE")
        self.assertEqual(caught.exception.code, "unknown_cell")
        self.assertEqual(backend.calls, [])
        self.assertEqual(client.trail[-1]["decision"], "deny")

    def test_missing_token_is_refused_before_any_call(self):
        client, backend = build(token_provider=lambda cell: None)
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "no_token")
        self.assertEqual(backend.calls, [])

    def test_hunter_may_not_even_ask_for_a_signing_key(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("WALLET_BASE_EXECUTOR", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "role_denied")
        self.assertEqual(backend.calls, [],
                         "the local lock must stop the call, not just the answer")

    def test_maintenance_and_research_may_not_read_a_signing_key(self):
        for cell in ("CELL MAINT", "CELL RESEARCH"):
            client, backend = build()
            with self.assertRaises(SecretRefused) as caught:
                client.get_secret("WALLET_BASE_EXECUTOR", cell)
            self.assertEqual(caught.exception.code, "role_denied")
            self.assertEqual(backend.calls, [])

    def test_executor_may_read_a_signing_key(self):
        client, backend = build()
        value = client.get_secret("WALLET_BASE_EXECUTOR", "CELL BASE-EXEC")
        self.assertEqual(value, FAKE_WALLET_VALUE)
        self.assertEqual(len(backend.calls), 1)

    def test_the_secrets_cell_cannot_read_its_own_store(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL CORE-SECRETS")
        self.assertEqual(caught.exception.code, "role_denied")
        self.assertEqual(backend.calls, [])

    def test_declared_secret_with_no_value_is_refused(self):
        client, backend = build()
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("DECLARED_ONLY", "CELL MAINT")
        self.assertEqual(caught.exception.code, "not_active")

    def test_empty_value_from_the_backend_is_refused(self):
        empty = rows()
        empty["RPC_BASE_PRIMARY"] = {"role": "hunter", "kind": "rpc", "value": ""}
        client, backend = build(empty)
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "bad_response")
        self.assertEqual(client.trail[-1]["decision"], "deny")

    def test_unreachable_backend_is_a_refusal_not_a_crash(self):
        class Down:
            def fetch(self, *a, **k):
                return {"ok": False, "code": "backend_unreachable"}

        client = SecretsClient(backend=Down(), cell_roles=dict(CELLS),
                               token_provider=lambda cell: TOKENS.get(cell))
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertEqual(caught.exception.code, "backend_unreachable")

    def test_backend_without_configuration_never_leaves_the_process(self):
        backend = SupabaseBackend(url="", anon_key="")
        self.assertFalse(backend.configured())
        answer = backend.fetch("RPC_BASE_PRIMARY", "CELL BASE-HUNT", "t", "trace")
        self.assertEqual(answer, {"ok": False, "code": "backend_not_configured"})


class TestNoValueLeaks(unittest.TestCase):
    def test_no_value_in_the_exception_text(self):
        broken = rows()
        broken["RPC_BASE_PRIMARY"]["code"] = "decrypt_failed"
        client, _ = build(broken)
        with self.assertRaises(SecretRefused) as caught:
            client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        self.assertNotIn(FAKE_RPC_VALUE, str(caught.exception))

    def test_no_value_in_the_audit_trail(self):
        client, _ = build()
        client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        with self.assertRaises(SecretRefused):
            client.get_secret("RELAY_TOKEN", "CELL BASE-HUNT")
        for row in client.trail:
            self.assertNotIn(FAKE_RPC_VALUE, repr(row))
            self.assertNotIn(FAKE_WALLET_VALUE, repr(row))
            self.assertEqual(sorted(row), ["at", "cell", "code", "decision", "role",
                                           "secret_name", "source", "trace_id"])

    def test_an_audit_sink_receives_every_decision(self):
        seen = []
        backend = FakeBackend(rows())
        client = SecretsClient(
            backend=backend, cell_roles=dict(CELLS),
            token_provider=lambda cell: TOKENS.get(cell),
            audit_sink=seen.append,
        )
        client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT")
        with self.assertRaises(SecretRefused):
            client.get_secret("RPC_BASE_PRIMARY", "CELL MAINT")
        self.assertEqual([row["decision"] for row in seen], ["allow", "deny"])

    def test_a_broken_audit_sink_does_not_change_the_answer(self):
        def sink(row):
            raise RuntimeError("mirror is down")

        backend = FakeBackend(rows())
        client = SecretsClient(backend=backend, cell_roles=dict(CELLS),
                               token_provider=lambda cell: TOKENS.get(cell),
                               audit_sink=sink)
        self.assertEqual(client.get_secret("RPC_BASE_PRIMARY", "CELL BASE-HUNT"),
                         FAKE_RPC_VALUE)


class TestDescribe(unittest.TestCase):
    def test_describe_shows_readiness_and_no_value(self):
        client, _ = build()
        summary = client.describe()
        self.assertFalse(summary["backend_configured"])
        self.assertEqual(summary["cells_known"], len(CELLS))
        self.assertEqual(summary["signing_readers"], ["CELL BASE-EXEC"])
        self.assertNotIn("value", summary)


class TestCouncilRoles(unittest.TestCase):
    def test_load_cell_roles_reads_the_council_config(self):
        roles = load_cell_roles()
        if not roles:
            self.skipTest("config/council.json is not present")
        self.assertEqual(roles.get("CELL BASE-EXEC"), "executor")
        self.assertEqual(roles.get("CELL BASE-HUNT"), "hunter")
        self.assertEqual(roles.get("CELL RESEARCH"), "research")


if __name__ == "__main__":
    unittest.main()
