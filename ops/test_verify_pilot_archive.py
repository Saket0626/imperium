"""Synthetic tests of exact package audit boundaries, no provider or build."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from verify_pilot_archive import (archive_paths, extract, parity, _test_environment, fixture_summary,
                                  failed_fixture_summary, prepare_windows_launcher_fixture)
from types import SimpleNamespace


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

    def test_failed_summary_never_treats_subtest_instances_as_distinct_passes(self):
        summary = failed_fixture_summary("Ran 5 tests in 12.5s\nFAILED (failures=9, skipped=1)\n")
        self.assertEqual(summary["tests"], 5)
        self.assertEqual(summary["failure_instances"], 9)
        self.assertNotIn("passed_tests", summary)
        self.assertEqual(summary["skipped_tests"], 1)
        self.assertIsNone(failed_fixture_summary("Ran 5 tests in 1s\nFAILED (unknown=2)\n"))

    def test_launcher_fixture_copies_only_entry_and_path_only_dependency_pointer(self):
        source, installed = self.root / "archive-source", self.root / "installed-venv"
        source.mkdir()
        (source / "prototype").mkdir()
        (installed / "Scripts").mkdir(parents=True)
        (installed / "Lib/site-packages").mkdir(parents=True)
        exe = installed / "Scripts/python.exe"
        exe.write_bytes(b"exact-synthetic-entry")
        (installed / "pyvenv.cfg").write_text("home = fixture", encoding="utf8")
        with patch("verify_pilot_archive.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="archive launcher interpreter and source verified\n")) as run:
            result = prepare_windows_launcher_fixture(source, installed)
        fixture = source / ".venv"
        self.assertTrue(result["entry_point_byte_match"] and result["exact_archive_source_import"])
        self.assertFalse(result["dependency_install"])
        self.assertEqual((fixture / "Scripts/python.exe").read_bytes(), exe.read_bytes())
        self.assertEqual((fixture / "Lib/site-packages/vance-archive-dependencies.pth").read_text().strip(),
                         str((installed / "Lib/site-packages").resolve()))
        self.assertEqual(run.call_args.kwargs["env"]["PYTHONPATH"], str(source / "prototype"))
        with self.assertRaisesRegex(ValueError, "launcher-fixture-environment-unavailable"):
            prepare_windows_launcher_fixture(source, installed)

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
