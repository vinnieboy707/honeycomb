"""CELL MU — real AST code audit (mind state §1.1: audit -> AST code audit).

Uses `ast.parse` on every Python file it finds. A finding is only emitted when
the node or line actually exists in the file — there are no canned findings and
no invented line numbers.
"""

from __future__ import annotations

import ast
import os
import time
from typing import Any, Dict, List

from .scanner import EXCLUDED_DIRS

SEVERITY_POINTS = {"high": 10, "medium": 5, "low": 2, "info": 1}
MAX_FINDINGS = 300
SKIP_FILE_BYTES = 2_000_000
LONG_FUNCTION_LINES = 60

TODO_MARKERS = ("TODO", "FIXME", "XXX", "HACK")


class AuditError(Exception):
    """Raised when there is nothing real to audit."""


def iter_python_files(root: str, max_files: int = 400) -> List[str]:
    found: List[str] = []
    if os.path.isfile(root):
        return [root] if root.endswith(".py") else []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in EXCLUDED_DIRS and not d.startswith(".")
        ]
        for fn in sorted(filenames):
            if fn.endswith(".py"):
                found.append(os.path.join(dirpath, fn))
                if len(found) >= max_files:
                    return found
    return found


def _add(findings: List[Dict[str, Any]], rule: str, severity: str, line: int,
         message: str, path: str) -> None:
    if len(findings) >= MAX_FINDINGS:
        return
    findings.append({
        "rule": rule,
        "severity": severity,
        "line": int(line or 0),
        "message": message,
        "file": path,
    })


def audit_source(source: str, path: str = "<string>") -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        _add(findings, "syntax-error", "high", exc.lineno or 0,
             "cannot parse: {}".format(exc.msg), path)
        return findings
    except (ValueError, UnicodeDecodeError) as exc:
        _add(findings, "decode-error", "high", 0, str(exc), path)
        return findings

    lines = source.splitlines()

    def node_line(node: ast.AST) -> int:
        return int(getattr(node, "lineno", 0) or 0)

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                _add(findings, "bare-except", "high", node_line(node),
                     "'except:' catches everything including KeyboardInterrupt; name the exception",
                     path)
            body = node.body
            if len(body) == 1 and isinstance(body[0], ast.Pass):
                _add(findings, "except-pass", "high", node_line(node),
                     "exception swallowed by 'pass'", path)

        if isinstance(node, ast.Call):
            fname = None
            if isinstance(node.func, ast.Name):
                fname = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fname = node.func.attr
            if fname in ("eval", "exec"):
                _add(findings, "dynamic-exec", "high", node_line(node),
                     "{}() executes arbitrary code; treat input as hostile".format(fname), path)
            if fname == "system" and isinstance(node.func, ast.Attribute):
                base = getattr(node.func.value, "id", "")
                if base == "os":
                    _add(findings, "os-system", "medium", node_line(node),
                         "os.system() shells out; prefer subprocess with an argument list", path)
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    _add(findings, "shell-true", "medium", node_line(node),
                         "subprocess(shell=True) invites injection", path)
            if fname == "assert" or (isinstance(node.func, ast.Name) and node.func.id == "assert"):
                pass

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None
            ]
            for default in defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    _add(findings, "mutable-default", "medium", node_line(node),
                         "mutable default argument is shared across calls", path)
                elif isinstance(default, ast.Call) and isinstance(default.func, ast.Name) \
                        and default.func.id in ("list", "dict", "set"):
                    _add(findings, "mutable-default", "medium", node_line(node),
                         "mutable default argument is shared across calls", path)
            if ast.get_docstring(node) is None and not node.name.startswith("_"):
                _add(findings, "missing-docstring", "info", node_line(node),
                     "public {} '{}' has no docstring".format(
                         "async function" if isinstance(node, ast.AsyncFunctionDef) else "function",
                         node.name), path)
            end = int(getattr(node, "end_lineno", node_line(node)) or node_line(node))
            length = max(0, end - node_line(node) + 1)
            if length > LONG_FUNCTION_LINES:
                _add(findings, "long-function", "low", node_line(node),
                     "'{}' spans {} lines (> {})".format(node.name, length, LONG_FUNCTION_LINES),
                     path)
            if getattr(node, "returns", None) is None and not node.name.startswith("_"):
                pass

        if isinstance(node, ast.ClassDef):
            if ast.get_docstring(node) is None:
                _add(findings, "missing-docstring", "info", node_line(node),
                     "class '{}' has no docstring".format(node.name), path)

    for idx, line in enumerate(lines, start=1):
        upper = line.upper()
        for marker in TODO_MARKERS:
            if marker in upper and ("#" in line):
                _add(findings, "todo-marker", "info", idx,
                     "{} marker left in source".format(marker), path)
                break

    if ast.get_docstring(tree) is None:
        _add(findings, "missing-docstring", "info", 1,
             "module has no docstring", path)

    return findings


def audit_code(target: str = ".", max_files: int = 400) -> Dict[str, Any]:
    started = time.perf_counter()
    root = os.path.abspath(os.path.expanduser(str(target).strip() or "."))
    if not os.path.exists(root):
        raise AuditError("path does not exist: {}".format(root))

    files = iter_python_files(root, max_files=max_files)
    if not files:
        raise AuditError(
            "no Python source found under {} — this auditor parses Python ASTs only, "
            "so there is nothing honest to report".format(root)
        )

    all_findings: List[Dict[str, Any]] = []
    per_file: List[Dict[str, Any]] = []
    unreadable: List[str] = []
    total_lines = 0

    for path in files:
        try:
            if os.path.getsize(path) > SKIP_FILE_BYTES:
                unreadable.append("{} (larger than {} bytes)".format(path, SKIP_FILE_BYTES))
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                source = fh.read()
        except OSError as exc:
            unreadable.append("{} ({})".format(path, exc))
            continue
        total_lines += source.count("\n") + 1
        rel = os.path.relpath(path, root) if os.path.isdir(root) else os.path.basename(path)
        file_findings = audit_source(source, rel)
        all_findings.extend(file_findings)
        per_file.append({
            "file": rel,
            "findings": len(file_findings),
            "lines": source.count("\n") + 1,
        })

    by_severity: Dict[str, int] = {"high": 0, "medium": 0, "low": 0, "info": 0}
    by_rule: Dict[str, int] = {}
    weighted = 0
    for f in all_findings:
        by_severity[f["severity"]] = by_severity.get(f["severity"], 0) + 1
        by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
        weighted += SEVERITY_POINTS.get(f["severity"], 1)

    files_scanned = len(per_file)
    penalty = round(weighted / max(1, files_scanned), 2)
    risk_score = max(0, min(100, int(round(100 - penalty * 4))))

    worst = sorted(
        per_file, key=lambda d: d["findings"], reverse=True
    )[:10]

    return {
        "target": root,
        "engine": "python ast (real parse)",
        "files_scanned": files_scanned,
        "total_lines": total_lines,
        "findings_total": len(all_findings),
        "findings_by_severity": by_severity,
        "findings_by_rule": dict(sorted(by_rule.items(), key=lambda kv: -kv[1])),
        "risk_score": risk_score,
        "risk_score_formula": "100 - (weighted_points / files_scanned) * 4, clamped 0..100",
        "weighted_points": weighted,
        "worst_files": worst,
        "unreadable": unreadable[:20],
        "findings": all_findings[:MAX_FINDINGS],
        "findings_capped": len(all_findings) >= MAX_FINDINGS,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
        "audited_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
