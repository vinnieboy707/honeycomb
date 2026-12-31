# PURPOSE: Test file that checks test systemd units for honeycomb.
"""Every systemd unit can start, and every file it names exists.

A unit that cannot start is worse than a missing one, because it looks
installed. `User=%i` is the instance name, and it is only valid inside a
template unit whose file name holds an `@`. That was the bug: a plain
`.service` file that systemd refuses to start.

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNITS = os.path.join(ROOT, "systemd")


def unit_files() -> list[str]:
    return sorted(glob.glob(os.path.join(UNITS, "*.service"))
                  + glob.glob(os.path.join(UNITS, "*.timer")))


def read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class TestSystemdUnits(unittest.TestCase):
    def test_a_unit_that_uses_the_instance_specifier_is_a_template(self):
        found = []
        for path in unit_files():
            text = read(path)
            if "%i" in text:
                found.append(os.path.basename(path))
                self.assertIn("@.", os.path.basename(path),
                              "{} uses %i but its name is not a template".format(path))
        self.assertTrue(found, "no unit uses %i, so this test proves nothing")

    def test_every_timer_names_a_service_that_exists(self):
        timers = sorted(glob.glob(os.path.join(UNITS, "*.timer")))
        self.assertTrue(timers, "no timer in systemd/")
        for path in timers:
            match = re.search(r"(?m)^Unit=(.+)$", read(path))
            self.assertIsNotNone(match, "{} has no Unit=".format(path))
            name = match.group(1).strip()
            wanted = (name.split("@")[0] + "@.service") if "%i" in name else name
            self.assertTrue(os.path.isfile(os.path.join(UNITS, wanted)),
                            "{} names {}, which systemd/ does not hold".format(path, name))

    def test_every_service_sets_a_user(self):
        for path in sorted(glob.glob(os.path.join(UNITS, "*.service"))):
            self.assertRegex(read(path), r"(?m)^User=\S+",
                             "{} has no User=, so it would run as root".format(path))

    def test_every_exec_start_names_a_file_in_this_repo(self):
        for path in unit_files():
            for match in re.finditer(r"(?m)^ExecStart=(.+)$", read(path)):
                argv = match.group(1).split()
                for part in argv:
                    if part.startswith("/opt/honeycomb/"):
                        relative = part[len("/opt/honeycomb/"):]
                        self.assertTrue(
                            os.path.isfile(os.path.join(ROOT, relative)),
                            "{} runs {}, which this repo does not hold".format(path, part))
                for part in argv:
                    if part == "-m":
                        name = argv[argv.index(part) + 1]
                        relative = name.replace(".", "/") + ".py"
                        self.assertTrue(
                            os.path.isfile(os.path.join(ROOT, relative)),
                            "{} runs -m {}, which this repo does not hold".format(path, name))

    def test_the_docs_name_only_units_that_exist(self):
        """docs/COMPONENTS.md step 8 and 9 asked for units that were not here."""
        docs = os.path.join(ROOT, "docs", "COMPONENTS.md")
        for name in re.findall(r"(?m)^\| \d+ \|.*?`(systemd/[^`]+)`", read(docs)):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, name)),
                            "COMPONENTS.md names {}, which does not exist".format(name))


if __name__ == "__main__":
    unittest.main()
