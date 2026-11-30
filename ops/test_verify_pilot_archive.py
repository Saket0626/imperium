"""Synthetic tests of exact package audit boundaries, no provider or build."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from verify_pilot_archive import archive_paths, extract, parity, _test_environment, fixture_summary


class ArchiveAuditTests(unittest.TestCase):
    def test_report_distinguishes_passed_skipped_and_expected_failures(self):
        self.assertEqual(fixture_summary("Ran 55 tests in 23.697s\n\nOK (skipped=2)\n"), {
            "tests": 55, "passed_tests": 53, "skipped_tests": 2, "expected_failures": 0,
            "fixture_test_seconds": 23.697,
        })
        self.assertEqual(fixture_summary("Ran 8 tests in 0.5s\nOK (skipped=1, expected failures=2)\n")["passed_tests"], 5)
        self.assertEqual(fixture_summary("Ran 3 tests in 0.5s\nOK\n")["passed_tests"], 3)
        self.assertEqual(fixture_summary("test_alpha (fixture.Sample.test_alpha) ... ok\ntest_beta (fixture.Sample.test_beta) ... skipped 'optional'\nRan 2 tests in 0.4s\nOK (skipped=1)\n")["passed_tests"], 1)
        for log in ("Ran 4 tests in 1s\nOK (skipped=4)\n", "Ran 4 tests in 1s\nOK (skipped=1, skipped=2)\n",
                    "Ran 3 tests in 1s\nFAILED (failures=1)\n", "Ran 2 tests in 1s\nOK (unexpected successes=1)\n"):
            self.assertIsNone(fixture_summary(log))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        package = self.source / "prototype/imperium/pilot"
        (package / "voice_lab/assets").mkdir(parents=True)
        self.files = {"imperium/pilot/a.py": b"# exact source\n",
                      "imperium/pilot/voice_lab/ui.js": b"'use strict';\n",
                      "imperium/pilot/voice_lab/assets/font.woff2": b"fake font fixture"}
        for path, raw in self.files.items():
            (self.source / "prototype" / path).write_bytes(raw)
        self.wheel = self.root / "wheel.whl"

    def write(self, files):
        with ZipFile(self.wheel, "w") as out:
            for name, raw in files.items():
                out.writestr(name, raw)
            out.writestr("vance_pilot.dist-info/METADATA", b"binding doesn't compare wheel metadata")

    def test_exact_coverage_and_bytes_bidirectional(self):
        self.write(self.files)
        self.assertEqual(parity(self.source, self.wheel), 3)
        self.write(self.files | {"imperium/pilot/extra.py": b"extra"})
        with self.assertRaisesRegex(ValueError, "coverage-mismatch"):
            parity(self.source, self.wheel)
        self.write({key: val for key, val in self.files.items() if not key.endswith("woff2")})
        with self.assertRaisesRegex(ValueError, "coverage-mismatch"):
            parity(self.source, self.wheel)
        self.write(self.files | {"imperium/pilot/a.py": b"changed"})
        with self.assertRaisesRegex(ValueError, "byte-mismatch"):
            parity(self.source, self.wheel)

    def test_archive_aliases_and_escape_rejected_before_any_extraction(self):
        archive_paths(["a/", "a/b.py", "b.py"])
        for names in (["../outside"], ["/absolute"], ["a\\b"], ["C:/a"], ["a//b"], ["a/./b"],
                      ["A/x", "a/X"], ["a", "a/"], ["a\x00b"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                archive_paths(names)
        with ZipFile(self.wheel, "w") as out:
            symlink = ZipInfo("pointer")
            symlink.create_system = 3
            symlink.external_attr = 0o120777 << 16
            out.writestr(symlink, "../outside")
        destination = self.root / "extract"
        destination.mkdir()
        with self.assertRaisesRegex(ValueError, "symlink"):
            extract(self.wheel, destination)
        self.assertEqual(list(destination.iterdir()), [])

    def test_fixture_environment_drops_source_and_provider_variables(self):
        with patch.dict("os.environ", {"PYTHONPATH": "mutable", "HUME_API_KEY": "fixture-secret",
                                       "BANDWIDTH_ACCOUNT_ID": "fixture-account", "OTHER_ACCESS_TOKEN": "dummy",
                                       "GOOGLE_OAUTH_CLIENT_ID": "dummy"}, clear=True):
            env = _test_environment(self.wheel, self.source)
        self.assertNotIn("mutable", env["PYTHONPATH"])
        for key in ("HUME_API_KEY", "BANDWIDTH_ACCOUNT_ID", "OTHER_ACCESS_TOKEN", "GOOGLE_OAUTH_CLIENT_ID"):
            self.assertNotIn(key, env)
        self.assertTrue(env["PYTHONPATH"].startswith(str(self.wheel)))
        self.assertEqual(env["PIP_NO_INDEX"], "1")


if __name__ == "__main__":
    unittest.main()
