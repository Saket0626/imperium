"""Pure sample-domain checks for the research-only leading PCM analysis."""

import struct
import unittest

from probe_native_leading_silence import RATE, describe, exact_zero_cut, quiet_research_cut


def pcm(values):
    return struct.pack(f"<{len(values)}h", *values)


class LeadingSilenceTests(unittest.TestCase):
    def test_zero_prefix_preserves_every_nonzero_and_all_remaining_samples(self):
        raw = pcm([0] * 480 + [1, -2, 0, 65, 1024, 0])
        report, suffix = describe(raw, exact_zero_cut(raw))
        self.assertEqual(report["cut_samples"], 480)
        self.assertEqual(report["removed_nonzero_samples"], 0)
        self.assertEqual(suffix, raw[960:])

    def test_zero_cut_is_bounded_and_never_discards_whole_clip(self):
        self.assertEqual(exact_zero_cut(pcm([0] * RATE)), RATE // 2)
        self.assertEqual(exact_zero_cut(pcm([0])), 0)
        self.assertEqual(exact_zero_cut(pcm([1] + [0] * RATE)), 0)

    def test_quiet_cut_does_not_claim_nonzero_audio_is_silence(self):
        raw = pcm([40] * (RATE * 660 // 1000) + [1000] * 960)
        cut, detected = quiet_research_cut(raw)
        report, suffix = describe(raw, cut)
        self.assertEqual(detected, RATE * 660 // 1000)
        self.assertEqual(cut, RATE // 2)
        self.assertEqual(report["removed_nonzero_samples"], cut)
        self.assertEqual(report["removed_peak"], 40)
        self.assertEqual(suffix, raw[cut * 2 :])
        self.assertEqual(exact_zero_cut(raw), 0)

    def test_early_strong_sample_and_insufficient_guard_abstain(self):
        raw = pcm([0] * 20 + [129] + [40] * RATE)
        self.assertEqual(quiet_research_cut(raw), (0, 0))
        raw = pcm([20] * (RATE * 120 // 1000) + [1000] * 480)
        self.assertEqual(quiet_research_cut(raw)[0], 0)

    def test_invalid_raw_alignment_and_cut_rejected(self):
        for raw in (b"", b"\x00", b"\x00" * (8 * RATE * 2 + 2)):
            with self.assertRaises(ValueError):
                exact_zero_cut(raw)
        with self.assertRaises(ValueError):
            describe(pcm([0, 1]), 2)


if __name__ == "__main__":
    unittest.main()
