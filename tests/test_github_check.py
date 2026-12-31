# PURPOSE: Test file that checks test github check for honeycomb.
"""Tests for CELL GITHUB's check.

Which tests touch GitHub: none. Every call goes to FakeTransport. No network.
The live results in the queue row came from the connector, not from this file.

The rules under test: a differing sha fails, a matching sha passes, a missing
token refuses, and a 403 body is reported and not swallowed.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import base64
import importlib.util
import hashlib
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


git = load("github_check", "scripts/github_check.py")


class FakeTransport:
    """Same shape as Transport. No socket is opened."""

    def __init__(self, files=None, put_status=200, get_status=200, put_body="", drop_content=False, store_as=None):
        self.files = dict(files or {})          # path -> bytes
        self.put_status = put_status
        self.get_status = get_status
        self.put_body = put_body
        self.drop_content = drop_content        # a write that does not take
        self.store_as = store_as                # a server that stores other bytes
        self.calls = []

    def call(self, method, url, payload=None):
        self.calls.append({"method": method, "url": url, "payload": payload})
        path = url.split("/contents/")[-1].split("?")[0] if "/contents/" in url else url
        self.files = {k.rsplit("/", 1)[-1]: v for k, v in self.files.items()}
        path = path.rsplit("/", 1)[-1]  # the fake keys files by name, not by full local path
        if method == "GET":
            if self.get_status != 200:
                return self.get_status, '{"message": "refused by the fake"}'
            if path not in self.files or self.drop_content:
                return 404, '{"message": "Not Found"}'
            raw = self.files[path]
            return 200, json.dumps({
                "sha": hashlib.sha1(raw).hexdigest(),
                "size": len(raw),
                "content": base64.b64encode(raw).decode("ascii"),
            })
        if method == "PUT":
            if self.put_status not in (200, 201):
                return self.put_status, self.put_body
            if not self.drop_content:
                self.files[path] = self.store_as if self.store_as is not None else base64.b64decode(payload["content"])
            return self.put_status, json.dumps({"content": {"path": path}})
        return 405, "no"


class TestShaCompare(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = "docs/x.md"
        self.body = b"# x\n\none line.\n"
        with open(os.path.join(self.directory, "x.md"), "wb") as handle:
            handle.write(self.body)

    def tearDown(self):
        for name in os.listdir(self.directory):
            os.remove(os.path.join(self.directory, name))
        os.rmdir(self.directory)

    def local(self):
        return os.path.join(self.directory, "x.md")

    def test_a_matching_sha_passes(self):
        transport = FakeTransport({self.path: self.body})
        result = git.push(self.local(), transport)
        self.assertTrue(result["ok"])
        self.assertEqual(result["local"], result["remote"])

    def test_a_differing_sha_fails_and_prints_both(self):
        transport = FakeTransport({}, store_as=b"# x\n\nthe server stored other bytes.\n")
        result = git.push(self.local(), transport)
        self.assertFalse(result["ok"], "the bytes that came back are not the bytes written")
        self.assertNotEqual(result["local"], result["remote"])

    def test_a_dropped_write_is_not_a_push(self):
        transport = FakeTransport({}, drop_content=True)
        result = git.push(self.local(), transport)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["remote"])

    def test_verify_names_the_file_that_differs(self):
        transport = FakeTransport({self.path: b"# x\n\nother bytes.\n"})
        rows = git.verify([self.local()], transport)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["ok"])
        self.assertEqual(rows[0]["status"], 200)

    def test_verify_passes_when_the_bytes_match(self):
        transport = FakeTransport({self.path: self.body})
        self.assertTrue(git.verify([self.local()], transport)[0]["ok"])

    def test_the_cli_exits_one_on_a_difference(self):
        transport = FakeTransport({}, store_as=b"# x\n\nother.\n")
        original = git.Transport
        git.Transport = lambda token: transport
        os.environ["GITHUB_TOKEN"] = "fake-token"
        try:
            self.assertEqual(git.main(["push", self.local()]), 1)
            self.assertEqual(git.main(["verify", self.local()]), 1)
        finally:
            git.Transport = original
            del os.environ["GITHUB_TOKEN"]

    def test_the_cli_exits_zero_when_they_match(self):
        transport = FakeTransport({self.path: self.body})
        original = git.Transport
        git.Transport = lambda token: transport
        os.environ["GITHUB_TOKEN"] = "fake-token"
        try:
            self.assertEqual(git.main(["push", self.local()]), 0)
            self.assertEqual(git.main(["verify", self.local()]), 0)
        finally:
            git.Transport = original
            del os.environ["GITHUB_TOKEN"]


class TestRefusals(unittest.TestCase):
    def test_a_missing_token_refuses_with_a_clear_message(self):
        self.assertIsNone(git.require_token({}))
        self.assertIsNone(git.require_token({"GITHUB_TOKEN": "   "}))
        self.assertEqual(git.require_token({"GITHUB_TOKEN": "abc"}), "abc")

    def test_the_cli_refuses_without_a_token(self):
        saved = os.environ.pop("GITHUB_TOKEN", None)
        try:
            self.assertEqual(git.main(["tree"]), 2)
        finally:
            if saved is not None:
                os.environ["GITHUB_TOKEN"] = saved

    def test_a_403_body_is_reported_and_not_swallowed(self):
        body = '{"message":"Resource not accessible by integration","status":"403"}'
        transport = FakeTransport({}, put_status=403, put_body=body)
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, "x.md")
        with open(path, "wb") as handle:
            handle.write(b"# x\n")
        original = git.Transport
        git.Transport = lambda token: transport
        os.environ["GITHUB_TOKEN"] = "fake-token"
        try:
            result = git.push(path, transport)
            self.assertFalse(result["ok"])
            self.assertEqual(result["steps"][0]["status"], 403)
            self.assertIn("not accessible", result["steps"][0]["body"])
            self.assertEqual(git.main(["push", path]), 1)
        finally:
            git.Transport = original
            del os.environ["GITHUB_TOKEN"]
            os.remove(path)
            os.rmdir(directory)

    def test_a_network_error_is_reported(self):
        transport = FakeTransport({}, put_status=0, put_body="network error: timed out")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "x.md")
            with open(path, "wb") as handle:
                handle.write(b"# x\n")
            result = git.push(path, transport)
            self.assertFalse(result["ok"])
            self.assertIn("network error", result["steps"][0]["body"])


class TestTree(unittest.TestCase):
    def test_the_tree_lists_blobs_with_a_sha_and_a_size(self):
        class TreeTransport:
            def call(self, method, url, payload=None):
                return 200, json.dumps({"tree": [
                    {"path": "docs/x.md", "type": "blob", "sha": "abcdef1234", "size": 42},
                    {"path": "docs", "type": "tree", "sha": "ffff", "size": 0},
                ]})

        status, entries, _body = git.tree(TreeTransport())
        self.assertEqual(status, 200)
        blobs = [e for e in entries if e["type"] == "blob"]
        self.assertEqual(len(blobs), 1)
        self.assertEqual(blobs[0]["size"], 42)

    def test_the_cli_prints_the_tree(self):
        class TreeTransport:
            def call(self, method, url, payload=None):
                return 200, json.dumps({"tree": [
                    {"path": "a.md", "type": "blob", "sha": "1234567890", "size": 7},
                ]})

        original = git.Transport
        git.Transport = lambda token: TreeTransport()
        os.environ["GITHUB_TOKEN"] = "fake-token"
        try:
            self.assertEqual(git.main(["tree"]), 0)
        finally:
            git.Transport = original
            del os.environ["GITHUB_TOKEN"]


if __name__ == "__main__":
    unittest.main()
