"""Unplayed-tail assembler contract; not a native speech quality test."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

from probe_tontaube_flash_native import HOP, render


@unittest.skipUnless(np is not None, "isolated NumPy voice environment required")
class NativeFlashRenderTests(unittest.TestCase):
    def engine(self, bad=False):
        class Fixture:
            def stream(self, text, *, seed, boundary):
                assert boundary() == 0 and seed == 0 and text == "synthetic"
                yield 0, np.full(HOP, 0.1, dtype=np.float32)
                yield HOP, np.full(HOP, 0.2, dtype=np.float32)
                yield HOP * 2, np.full(HOP, 0.3, dtype=np.float32)
                assert boundary() == HOP
                yield (0 if bad else HOP * 2), np.full(HOP, 0.4, dtype=np.float32)
                yield HOP * 3, np.full(HOP, 0.5, dtype=np.float32)

        return Fixture()

    def test_replace_only_unplayed_tail_and_preserve_exact_pcm(self):
        pcm, report = render(self.engine(), "synthetic")
        samples = np.frombuffer(pcm, dtype="<i2")
        for index, amplitude in enumerate((0.1, 0.2, 0.4, 0.5)):
            self.assertTrue(np.all(samples[index * HOP : (index + 1) * HOP] == int(amplitude * 32767)))
        self.assertEqual(report["replacements"], 1)
        self.assertEqual(report["samples"], HOP * 4)

    def test_never_rewrite_committed_audio(self):
        with self.assertRaisesRegex(ValueError, "behind-committed-boundary"):
            render(self.engine(bad=True), "synthetic")
