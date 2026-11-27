"""A disposable native child plus descendant; no browser or provider required."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from studio_fixture_process import owned_process


@unittest.skipUnless(os.name == "nt", "Windows child-job accounting test")
class OwnedFixtureProcessTests(unittest.TestCase):
    def test_owned_root_and_grandchild_closed_without_touching_unrelated_child(self):
        with TemporaryDirectory(prefix="vance-fixture-process-test-") as folder:
            marker = Path(folder) / "child.json"
            program = """import json, os, pathlib, subprocess, sys, time
child=subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
pathlib.Path(sys.argv[1]).write_text(json.dumps({'root':os.getpid(),'descendant':child.pid}))
time.sleep(120)
"""
            outside = subprocess.Popen(
                [sys._base_executable, "-c", "import time; time.sleep(120)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            owned = None
            report = None
            try:
                owned = owned_process([sys._base_executable, "-c", program, str(marker)])
                deadline = time.monotonic() + 10
                while not marker.is_file() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker.is_file(), "owned child never wrote fixture marker")
                pids = json.loads(marker.read_text())
                self.assertNotEqual(pids["root"], pids["descendant"])
                self.assertGreaterEqual(owned.counts()["active"], 2)
                report = owned.close()
                owned = None
                self.assertEqual(report["mechanism"], "windows-child-job")
                self.assertTrue(report["verified_closed"])
                self.assertEqual(report["after"]["active"], 0)
                self.assertGreaterEqual(report["after"]["total"], 2)
                self.assertIsNone(outside.poll(), "unrelated synthetic process was terminated")
            finally:
                if owned is not None:
                    owned.close()
                if outside.poll() is None:
                    outside.terminate()
                outside.wait(timeout=5)

    def test_invalid_executable_fails_before_any_fixture_process(self):
        with TemporaryDirectory(prefix="vance-fixture-invalid-") as folder:
            with self.assertRaises(OSError):
                owned_process([str(Path(folder) / "not-a-real.exe")])
