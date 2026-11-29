"""Deterministic complete-wave gain invariants, no native/audio devices."""

import random
import struct
import unittest
import wave

import buffered_stock_gain as gain


def pcm(values):
    return b"".join(struct.pack("<h", value) for value in values)


class BufferedStockGainTests(unittest.TestCase):
    def test_quiet_selected_voice_gains_whole_clip_only(self):
        original = pcm([0, 1000, -400, 200, -1100, 0] * 100)
        result = gain.apply(original, gain.SELECTED)
        self.assertGreater(result.gain, 1.25)
        self.assertLessEqual(result.gain, gain.MAX_GAIN)
        self.assertEqual(result.before.samples, result.after.samples)
        self.assertEqual(len(result.pcm), len(original))
        self.assertEqual(
            gain.samples(result.pcm),
            gain.samples(pcm(round(x * result.gain) for x in gain.samples(original))),
        )
        self.assertEqual(gain.read_wav(gain.wav(result.pcm)), result.pcm)
        self.assertLessEqual(result.after.peak, gain.PEAK_CEILING)

    def test_no_change_other_stock_silence_and_near_ceiling(self):
        quiet = pcm([1000, -500, 0] * 100)
        for voice in ("pocket-george", "pocket-alba", "pocket-anna", "unknown"):
            result = gain.apply(quiet, voice)
            self.assertIs(result.pcm, quiet)
            self.assertEqual(result.gain, 1.0)
        for values in ([0] * 100, [10, -10] * 50, [32767, -32768] + [70] * 300, [5000, -5000] * 100):
            original = pcm(values)
            result = gain.apply(original, gain.SELECTED)
            self.assertEqual(result.gain, 1.0)
            self.assertIs(result.pcm, original)

    def test_peak_limited_constant_gain_never_clips(self):
        original = pcm([19000, -17000] + [500, -400, 0] * 1000)
        result = gain.apply(original, gain.SELECTED)
        self.assertAlmostEqual(result.gain, gain.PEAK_CEILING / 19000)
        self.assertEqual(result.after.peak, gain.PEAK_CEILING)
        for source, adjusted in zip(gain.samples(original), gain.samples(result.pcm), strict=True):
            self.assertEqual(adjusted, round(source * result.gain))
        rng = random.Random(114)
        for _ in range(30):
            maximum = rng.randrange(500, 32000)
            original = pcm([maximum, -maximum] + [rng.randrange(-800, 801) for _ in range(1000)])
            result = gain.apply(original, gain.SELECTED)
            self.assertEqual(result.after.samples, result.before.samples)
            if result.gain > 1:
                self.assertLessEqual(result.after.peak, gain.PEAK_CEILING)
                self.assertTrue(
                    all(
                        y == round(x * result.gain)
                        for x, y in zip(gain.samples(original), gain.samples(result.pcm), strict=True)
                    )
                )
            else:
                self.assertIs(result.pcm, original)

    def test_closed_wav_format_and_truncation(self):
        source = gain.wav(pcm([600, -1200] * 24))
        self.assertEqual(len(gain.read_wav(source)), 96)
        for invalid in (source[:-1], source + b"extra", b"wrong", b""):
            with self.assertRaises((ValueError, wave.Error, EOFError)):
                gain.read_wav(invalid)
        for invalid in (b"", b"x", bytearray(b"\x01\x00"), b"\x00" * (gain.MAX_SAMPLES * 2 + 2)):
            with self.assertRaises(ValueError):
                gain.apply(invalid, gain.SELECTED)


if __name__ == "__main__":
    unittest.main()
