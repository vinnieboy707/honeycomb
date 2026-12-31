#!/usr/bin/env python3
# PURPOSE: Operator script that runs scan secrets for honeycomb.
"""No secret value in the tree. Exit 1 when one is found.

The scan reads text files that ship. It skips what is rebuilt or mirrored:
.git, __pycache__, node_modules, .cache (the RPC cache) and .checkout (the
fetched copy of this same tree).

Two patterns are shaped to the thing they catch, not to a single line:

  * a private key block, header and body on more than one line
  * a 64-hex string only when a word like private, secret or key is near it,
    because a transaction hash and an event topic are public values

Standard library only. No network. It prints the path and the pattern name,
never the value it found.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import os
import re
import sys

SKIP = {".git", "__pycache__", "node_modules", ".cache", ".checkout"}
SUFFIXES = (".py", ".md", ".json", ".sql", ".yml", ".toml", ".sh", ".txt", ".env")
PATTERNS = [
    ("private-key-block",
     re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*\n\s*[A-Za-z0-9+/=]{32,}")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("hex-key-word", re.compile(
        r"(?i)(private|secret|seed|mnemonic)[^\n]{0,40}\b0x[0-9a-f]{64}\b")),
]
NEAR = re.compile(r"(?i)\b(private|secret)\b")


def main(root: str = ".") -> int:
    bad = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in files:
            if not name.endswith(SUFFIXES):
                continue
            path = os.path.join(base, name)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                    text = handle.read()
            except OSError:
                continue
            for label, pattern in PATTERNS:
                if pattern.search(text):
                    bad.append("{}: {}".format(path, label))
                    break
            else:
                for found in re.finditer(r"\b0x[0-9a-fA-F]{64}\b", text):
                    line = text[max(0, found.start() - 120):found.start()]
                    if NEAR.search(line):
                        bad.append("{}: hex-value-near-secret-word".format(path))
                        break
    for line in bad:
        print("FAIL " + line)
    print("secret scan: {} file(s) with a match".format(len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
