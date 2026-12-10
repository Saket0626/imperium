"""Synthetic regression inputs for the capture grader. No board or pack measurements."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from grade_power_capture import grade


class CaptureGraderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.csv"

    def capture(self, count=1000, step=1e-9, change=None):
        with self.path.open("w", newline="", encoding="utf8") as stream:
            stream.write("time_s,pack_mA,vin_V,vpre_V,vload_V,enable_V\n")
            for i in range(count):
                row = [format(i * step, ".12g"), 18, 3.0, 2.50, 2.49, 0.2]
                if change and i == count // 2:
                    column, value = change
                    row[column] = value
                stream.write(",".join(map(str, row)) + "\n")
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def check(self, digest, mode="normal"):
        return grade(self.path, digest, mode, 0.5, 0.002)["failed_limits"]

    def test_clean_and_guarded_dc(self):
        self.assertEqual(self.check(self.capture()), [])
        self.assertIn("regulated DC voltage", self.check(self.capture(change=(3, 2.461))))
        self.assertIn("regulator enable low", self.check(self.capture(change=(5, 0.301)), "asserted"))
        self.assertIn("shutdown logic low", self.check(self.capture(change=(5, 0.349)), "asserted"))

    def test_full_window_keeps_one_overcurrent_sample(self):
        self.assertIn("pack peak", self.check(self.capture(100001, change=(1, 39.6)), "peak"))

    def test_short_slow_or_mismatched_capture(self):
        short = self.capture()
        with self.assertRaisesRegex(ValueError, "Fast peak window"):
            self.check(short, "peak")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.check("0" * 64)
        with self.assertRaisesRegex(ValueError, "gap"):
            self.check(self.capture(step=2e-8))

    def test_invalid_samples(self):
        for change, error in [((1, "NaN"), "Non-finite"), ((0, 0), "Non-increasing")]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                self.check(self.capture(change=change))


if __name__ == "__main__":
    unittest.main()
