"""Real directory scan (mind state §1.1: scan my directories -> real counts).

No mock data: every number returned here came from an actual `os.scandir` walk
of the requested path on this machine. If the path does not exist, that is
reported as an error rather than smoothed over with sample values.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from typing import Any, Dict, List

EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", "dist",
    "build", ".next", ".nuxt", ".cache", "target", ".idea", ".gradle",
    ".terraform", "site-packages", ".venv312",
}

TEXT_EXT_LIMIT = 25


class ScanError(Exception):
    """Raised when the scan cannot be performed for real."""


def confine_path(root: str, path: Any = ".") -> str:
    """Return the real path of `path` inside `root`, or raise ScanError.

    A relative `path` is taken from `root`, not from the process's working
    directory. Symlinks and `..` are resolved first, so neither can step out.
    Anything that lands outside `root` is refused with the code
    `path_outside_root` (R-SEC-1: the HTTP/MCP surface lists files under one
    configured root only, HONEYCOMB_SCAN_ROOT, else the app's own root).
    """
    if not root:
        raise ScanError("path_outside_root: no scan root is configured")
    base = os.path.realpath(str(root))
    raw = os.path.expanduser(str(path if path is not None else ".").strip() or ".")
    target = os.path.realpath(os.path.join(base, raw))
    if os.path.commonpath([base, target]) != base:
        raise ScanError("path_outside_root: {} is outside the scan root {}".format(target, base))
    return target


def _human(n: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(n)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return "{:.1f} {}".format(size, unit) if unit != "B" else "{} B".format(int(size))
        size /= 1024.0
    return "{} B".format(int(n))


def scan_directory(
    root: str = ".",
    max_depth: int = 6,
    max_files: int = 2000,
    include_hidden: bool = False,
    follow_symlinks: bool = False,
) -> Dict[str, Any]:
    """Walk `root` with os.scandir and return real counts, sizes and paths.

    Does not confine `root` itself: callers on the HTTP/MCP surface pass it
    through confine_path first. Raises ScanError when the path does not exist.
    """
    started = time.perf_counter()
    expanded = os.path.expanduser(str(root).strip() or ".")
    abspath = os.path.abspath(expanded)

    if not os.path.exists(abspath):
        raise ScanError("path does not exist: {}".format(abspath))
    if not os.path.isdir(abspath):
        if os.path.isfile(abspath):
            st = os.stat(abspath)
            return {
                "root": abspath,
                "kind": "file",
                "files": 1,
                "directories": 0,
                "bytes": st.st_size,
                "bytes_human": _human(st.st_size),
                "file_list": [os.path.basename(abspath)],
                "by_extension": {os.path.splitext(abspath)[1] or "<none>": 1},
                "largest_files": [{"path": os.path.basename(abspath), "bytes": st.st_size}],
                "file_list_truncated": False,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
        raise ScanError("path is not a directory: {}".format(abspath))

    file_count = 0
    dir_count = 0
    total_bytes = 0
    ext_counts: Counter = Counter()
    sized: List[Dict[str, Any]] = []
    listing: List[str] = []
    truncated = False
    skipped_symlinks = 0
    excluded = 0
    denied: List[str] = []
    deepest = 0

    stack = [(abspath, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > deepest:
            deepest = depth
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except PermissionError:
            denied.append(os.path.relpath(current, abspath))
            continue
        except OSError:
            denied.append(os.path.relpath(current, abspath))
            continue

        for entry in sorted(entries, key=lambda e: e.name):
            name = entry.name
            if not include_hidden and name.startswith(".") and name not in (".env.example",):
                if entry.is_dir(follow_symlinks=False):
                    excluded += 1
                continue
            try:
                is_link = entry.is_symlink()
                if is_link:
                    skipped_symlinks += 1
                    if not follow_symlinks:
                        continue
                if entry.is_dir(follow_symlinks=follow_symlinks):
                    if name in EXCLUDED_DIRS:
                        excluded += 1
                        continue
                    dir_count += 1
                    if depth + 1 <= max_depth:
                        stack.append((entry.path, depth + 1))
                    continue
                if not entry.is_file(follow_symlinks=follow_symlinks):
                    continue
                st = entry.stat(follow_symlinks=follow_symlinks)
            except OSError:
                denied.append(os.path.relpath(entry.path, abspath))
                continue

            file_count += 1
            total_bytes += st.st_size
            ext = os.path.splitext(name)[1].lower() or "<none>"
            ext_counts[ext] += 1
            rel = os.path.relpath(entry.path, abspath)
            sized.append({"path": rel, "bytes": st.st_size})
            if len(listing) < max_files:
                listing.append(rel)
            else:
                truncated = True

    sized.sort(key=lambda d: d["bytes"], reverse=True)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

    return {
        "root": abspath,
        "kind": "directory",
        "files": file_count,
        "directories": dir_count,
        "bytes": total_bytes,
        "bytes_human": _human(total_bytes),
        "deepest_level": deepest,
        "by_extension": dict(ext_counts.most_common(TEXT_EXT_LIMIT)),
        "distinct_extensions": len(ext_counts),
        "largest_files": sized[:10],
        "file_list": listing,
        "file_list_truncated": truncated,
        "max_files": max_files,
        "max_depth": max_depth,
        "skipped_symlinks": skipped_symlinks,
        "excluded_dirs": excluded,
        "permission_denied": denied[:25],
        "elapsed_ms": elapsed_ms,
        "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "engine": "python os.scandir (real walk)",
    }
