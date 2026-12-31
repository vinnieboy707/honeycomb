#!/usr/bin/env python3
# PURPOSE: Operator script that runs archive done for honeycomb.
"""Close the finished queue rows and keep their record, compressed.

    python3 scripts/archive_done.py

A row in state `done` leaves the live queue and goes into
`config/queue/archive/done-<date>.json.gz`. The archive holds the whole row:
id, ask, cell, state, next and evidence. gzip is in the standard library, so
nothing is installed and no network is used.

The live files are repacked with the renderer's own pack(), so every file stays
under the 4096-byte limit and the writer stays one piece of code.

The archive is the record. Do not delete it, and do not hand-edit it: the row
you remove from the queue is read back from this file.

Standard library only. No secret values.

Architect: Vinny (Founder & CTO / vinnie707).
"""

from __future__ import annotations

import glob
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from render_docs import (LIMIT, QUEUE_DIR, ROOT, pack, write_json)  # noqa: E402

GROUPS = ("governance", "data", "chains", "ops")


def group_files(group: str):
    return sorted(glob.glob(os.path.join(QUEUE_DIR, group + ".json")) +
                  glob.glob(os.path.join(QUEUE_DIR, group + "_[0-9]*.json")))


def main() -> int:
    done = []
    live = {}
    for group in GROUPS:
        keep = []
        for path in group_files(group):
            with open(path, "r", encoding="utf-8") as handle:
                rows = json.load(handle).get("rows") or []
            for row in rows:
                (done if row.get("state") == "done" else keep).append(row)
        live[group] = keep

    if not done:
        print("nothing to close: no row is done")
        return 0

    archive_dir = os.path.join(QUEUE_DIR, "archive")
    os.makedirs(archive_dir, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d", time.gmtime())
    path = os.path.join(archive_dir, "done-{}.json.gz".format(stamp))
    body = json.dumps({"archived_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "count": len(done),
                       "rows": sorted(done, key=lambda r: int(r["id"].split("-")[1]))},
                      indent=2, ensure_ascii=False) + "\n"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(body)
    print("archived {} done rows to {} ({} bytes compressed)".format(
        len(done), os.path.relpath(path, ROOT), os.path.getsize(path)))

    for group in GROUPS:
        written = {}
        for name, chunk in pack(live[group], group, lambda c, g=group: {
                "kind": "queue-group", "group": g, "rows": c}).items():
            target = os.path.join(QUEUE_DIR, name + ".json")
            written[target] = write_json(target, {"kind": "queue-group",
                                                  "group": group, "rows": chunk})
        for old in group_files(group):
            if old not in written:
                os.remove(old)
        for target, size in sorted(written.items()):
            flag = "ok" if size <= LIMIT else "TOO BIG"
            print("{:<32} {:>5} bytes  {}".format(os.path.basename(target), size, flag))
    print("live rows: {}".format(sum(len(rows) for rows in live.values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
