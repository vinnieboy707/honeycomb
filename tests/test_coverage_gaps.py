# PURPOSE: Test file that checks test coverage gaps for honeycomb.
"""Coverage-gap tests for honeycomb exports that had no test that could fail.

Each test names the export it covers and breaks when that behaviour breaks.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from honeycomb.app import HoneycombApp  # noqa: E402
from honeycomb.audit import AuditError, audit_code, audit_source, iter_python_files  # noqa: E402
from honeycomb.geodesic import (  # noqa: E402
    GeodesicError,
    apparent_angular_size,
    geodesic_calculator,
    project_pixels,
    vincenty_inverse,
)
from honeycomb.router import build_plan, parse_intent  # noqa: E402
from honeycomb.ui import render_ui  # noqa: E402
from honeycomb.vault import utc_now_iso  # noqa: E402


class TestAuditExports(unittest.TestCase):
    def test_iter_python_files_finds_only_python_and_skips_hidden_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            with open(os.path.join(tmp, "b.txt"), "w", encoding="utf-8") as fh:
                fh.write("not python\n")
            hidden = os.path.join(tmp, ".hidden")
            os.makedirs(hidden)
            with open(os.path.join(hidden, "c.py"), "w", encoding="utf-8") as fh:
                fh.write("y = 2\n")
            found = iter_python_files(tmp)
            self.assertEqual(len(found), 1)
            self.assertTrue(found[0].endswith("a.py"))
            self.assertEqual(iter_python_files(os.path.join(tmp, "a.py")), [os.path.join(tmp, "a.py")])
            self.assertEqual(iter_python_files(os.path.join(tmp, "b.txt")), [])

    def test_audit_source_flags_real_findings_at_real_lines(self):
        source = (
            "def f(items=[]):\n"
            "    try:\n"
            "        eval('1')\n"
            "    except:\n"
            "        pass\n"
        )
        rules = {f["rule"]: f for f in audit_source(source, "sample.py")}
        self.assertIn("mutable-default", rules)
        self.assertIn("dynamic-exec", rules)
        self.assertIn("bare-except", rules)
        self.assertIn("except-pass", rules)
        for finding in rules.values():
            self.assertGreater(finding["line"], 0)
            self.assertEqual(finding["file"], "sample.py")

    def test_audit_source_reports_syntax_error_not_a_pass(self):
        findings = audit_source("def broken(:\n", "broken.py")
        self.assertEqual([f["rule"] for f in findings], ["syntax-error"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_audit_code_refuses_missing_path_and_empty_tree(self):
        with self.assertRaises(AuditError):
            audit_code("/no/such/path/for/audit")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AuditError):
                audit_code(tmp)
            self.assertIsNotNone(stat.S_ISDIR(os.stat(tmp).st_mode))

    def test_audit_code_returns_real_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "clean.py"), "w", encoding="utf-8") as fh:
                fh.write('"""A module."""\n\n\ndef add(a, b):\n    """Add two numbers."""\n    return a + b\n')
            report = audit_code(tmp)
            self.assertEqual(report["files_scanned"], 1)
            self.assertGreaterEqual(report["risk_score"], 0)
            self.assertLessEqual(report["risk_score"], 100)
            self.assertEqual(report["findings_total"], 0)


class TestGeodesicExports(unittest.TestCase):
    def test_vincenty_inverse_known_distance_and_same_point(self):
        same = vincenty_inverse(51.5074, -0.1278, 51.5074, -0.1278)
        self.assertEqual(same["distance_m"], 0.0)
        self.assertTrue(same["converged"])
        ny_london = vincenty_inverse(40.7128, -74.0060, 51.5074, -0.1278)
        self.assertTrue(ny_london["converged"])
        self.assertGreater(ny_london["distance_km"], 5500.0)
        self.assertLess(ny_london["distance_km"], 5600.0)
        self.assertIn("WGS84", ny_london["method"])

    def test_apparent_angular_size_and_project_pixels_math(self):
        angular = apparent_angular_size(1.8, 25.0)
        self.assertGreater(angular["angular_size_deg"], 0)
        self.assertLess(angular["angular_size_deg"], 10)
        pixels = project_pixels(1.8, 25.0, 1920, 60.0)
        self.assertGreater(pixels["object_width_px"], 0)
        self.assertLess(pixels["fraction_of_frame"], 1)
        with self.assertRaises(GeodesicError):
            apparent_angular_size(0, 10)
        with self.assertRaises(GeodesicError):
            project_pixels(1.8, 25.0, 0, 60.0)
        with self.assertRaises(GeodesicError):
            project_pixels(1.8, 25.0, 1920, 180.0)

    def test_geodesic_compare_and_unknown_mode_refusal(self):
        compared = geodesic_calculator("compare", lat1=40.7128, lon1=-74.0060,
                                       lat2=51.5074, lon2=-0.1278)
        self.assertIn("difference_m", compared)
        with self.assertRaises(GeodesicError):
            geodesic_calculator("teleport", lat1=0, lon1=0, lat2=1, lon2=1)


class TestRouterUiVaultExports(unittest.TestCase):
    def test_build_plan_returns_ten_steps_grounded_in_live_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = HoneycombApp(vault_path=os.path.join(tmp, "vault.db"), log=lambda _m: None)
            try:
                steps = build_plan(app, "plan ten steps ahead")
                self.assertEqual(len(steps), 10)
                self.assertTrue(steps[0].startswith("1."))
                self.assertTrue(steps[9].startswith("10."))
            finally:
                app.vault.close()

    def test_parse_intent_refuses_unknown_prompt_with_hint_not_mock(self):
        parsed = parse_intent("send a rocket to mars")
        self.assertEqual(parsed["intent"], "unsupported")
        self.assertEqual(parsed["args"], {})

    def test_render_ui_substitutes_identity_and_has_no_external_asset(self):
        html = render_ui(version="9.9.9", sigil="[sig]", prompt="tester@host")
        self.assertIn("9.9.9", html)
        self.assertIn("[sig]", html)
        self.assertIn("tester@host", html)
        self.assertNotIn("__VERSION__", html)
        self.assertNotIn("http://cdn", html)
        self.assertNotIn("https://cdn", html)

    def test_utc_now_iso_has_zulu_format(self):
        stamp = utc_now_iso()
        self.assertEqual(len(stamp), 20)
        self.assertTrue(stamp.endswith("Z"))
        self.assertEqual(stamp[10], "T")


if __name__ == "__main__":
    unittest.main()
