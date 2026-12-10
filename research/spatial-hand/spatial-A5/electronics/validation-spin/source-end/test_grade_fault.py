"""Synthetic inputs exercise the file grader, never hardware acceptance."""
import csv
import hashlib
from pathlib import Path
import tempfile
import unittest

from grade_fault import COLUMNS, grade


class FaultCaptureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.csv"

    def make(self, fault=None):
        with self.path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLUMNS)
            for ns in range(-10001, 70002):
                flowing = ns < 600 or (fault == "restart" and ns >= 67000)
                flow = (30.1 if 0 <= ns < 600 else 18.0) if flowing else .02
                if fault == "manual" and flowing:
                    flow = 18.0
                pack = flow + .72
                if ns == 100 and fault == "spike":
                    pack = 40.01
                t = ns * 1e-9 if fault != "missing" or ns != 345 else 0
                w.writerow([format(t, ".12g"), 4.2, pack, flow, 3.8 if flowing else .02])
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def check(self, sha):
        return grade(self.path, sha, .10, .002, 2e-9)

    def test_event_and_digest(self):
        sha = self.make()
        self.assertFalse(self.check(sha)["failed"])
        with self.assertRaisesRegex(ValueError, "SHA"):
            self.check("0"*64)

    def test_manual_disarm_without_fault(self):
        self.assertIn("witnessed pickup before switch-off", self.check(self.make("manual"))["failed"])

    def test_one_sample_peak(self):
        self.assertIn("40 mA input peak", self.check(self.make("spike"))["failed"])

    def test_rearm_and_time_error(self):
        self.assertIn("source isolation and 10 us hold", self.check(self.make("restart"))["failed"])
        with self.assertRaisesRegex(ValueError, "Time"):
            self.check(self.make("missing"))
