#!/usr/bin/env python3
# PURPOSE: Test file that checks test render docs for honeycomb.
"""The documents are build products, and only one verb writes them.

The trap this guards: a bare run of render_docs.py once read the data, printed
"ok" lines and wrote nothing, so a stale document passed for a fresh one for a
whole turn. So a bare run must write, and `check` must not. Both are proved
here against copies of the two documents, never against the real ones.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import render_docs  # noqa: E402

MARK = "| Q-999 | stale row that the data does not have |\n"


class RenderAndCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.work = tempfile.mkdtemp(prefix="render-docs-")
        self.queue = os.path.join(self.work, "QUEUE.md")
        self.council = os.path.join(self.work, "COUNCIL.md")
        shutil.copyfile(render_docs.QUEUE_MD, self.queue)
        shutil.copyfile(render_docs.COUNCIL_MD, self.council)
        self.saved = (render_docs.QUEUE_MD, render_docs.COUNCIL_MD)
        render_docs.QUEUE_MD = self.queue
        render_docs.COUNCIL_MD = self.council

    def tearDown(self) -> None:
        render_docs.QUEUE_MD, render_docs.COUNCIL_MD = self.saved
        shutil.rmtree(self.work, ignore_errors=True)

    def stale_queue(self) -> None:
        with open(self.queue, "a", encoding="utf-8") as handle:
            handle.write(MARK)

    def read(self, path: str) -> str:
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def run_quiet(self, argv: list) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return render_docs.main(argv)

    def test_a_bare_run_writes_both_documents(self) -> None:
        self.stale_queue()
        code = self.run_quiet([])
        self.assertEqual(code, 0, "a bare run must render and succeed")
        self.assertNotIn("Q-999", self.read(self.queue))
        self.assertIn("# The execution queue", self.read(self.queue))
        self.assertIn("| Cell | Tier | Chain | Status | Vote | Sign | Job |",
                      self.read(self.council))

    def test_check_writes_nothing(self) -> None:
        self.stale_queue()
        before = self.read(self.queue)
        code = self.run_quiet(["check"])
        self.assertEqual(code, 0, "check must pass: every file is under the byte limit")
        self.assertEqual(self.read(self.queue), before)
        self.assertIn("Q-999", self.read(self.queue))


if __name__ == "__main__":
    unittest.main()
