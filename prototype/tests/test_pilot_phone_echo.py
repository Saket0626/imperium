"""Phone echo uses a bounded submitted waveform and preserves unrelated PCM."""

import random
import struct
import unittest

from imperium.pilot.audio import Mulaw16k, PcmFrame, TurnBinding
from imperium.pilot.phone_echo import PhoneEcho


class PhoneEchoTests(unittest.TestCase):
    def setUp(self):
        self.echo = PhoneEcho()
        self.binding = TurnBinding("session", "owner-route", "turn", 0)
        self.audio = random.Random(22).randbytes(640)

    def frame(self, data, at=10.4):
        samples = Mulaw16k().feed(data, source_start=0)
        return PcmFrame(self.binding, 1600, at, samples)

    def test_attenuated_echo_alignment_crosses_submitted_packet_boundary(self):
        self.echo.submitted(self.audio[:320], 10.0)
        self.echo.submitted(self.audio[320:], 10.04)
        source = self.frame(self.audio[231:392])
        scaled = struct.pack("<320h", *(round(sample / 2) for sample in struct.unpack("<320h", source.pcm)))
        frame = PcmFrame(self.binding, source.start_sample, source.captured_at, scaled)
        residual = self.echo.reduce(frame, 10.5)
        self.assertEqual(
            (residual.binding, residual.start_sample, residual.captured_at),
            (
                frame.binding,
                frame.start_sample,
                frame.captured_at,
            ),
        )
        self.assertEqual(residual.samples, frame.samples)
        self.assertLessEqual(max(abs(s) for s in struct.unpack("<320h", residual.pcm)), 1)
        self.assertEqual(self.echo.snapshot()["frames"], 1)

    def test_quiet_overlap_remains_in_the_residual_and_stronger_overlap_passes_through(self):
        # Use a reference with a resolved sign on the whole analysis window.
        # Speech near zero can change the sign anchor and pass through unmodified.
        loud = bytes(v & 0xAF for v in self.audio)
        self.echo.submitted(loud, 10.0)
        source = self.frame(loud[121:282])
        raw = struct.unpack("<320h", source.pcm)
        quiet = [200 if n % 39 < 19 else -200 for n in range(320)]
        clean = [round(sample * 0.55) for sample in raw]
        frame = PcmFrame(
            self.binding, 0, 10.4, struct.pack("<320h", *(x + y for x, y in zip(clean, quiet, strict=True)))
        )
        filtered = self.echo.reduce(frame, 10.5)
        difference = struct.unpack("<320h", filtered.pcm)
        self.assertLess(sum((x - y) ** 2 for x, y in zip(difference, quiet, strict=True)), 320 * 55**2)
        strong = PcmFrame(
            self.binding,
            0,
            10.4,
            struct.pack("<320h", *(x + 18 * y for x, y in zip(clean, quiet, strict=True))),
        )
        self.assertIs(self.echo.reduce(strong, 10.5), strong)

    def test_only_current_submitted_samples_are_eligible(self):
        self.echo.submitted(self.audio[:320], 10.0)
        future = self.frame(self.audio[411:572])
        self.assertIs(self.echo.reduce(future, 10.4), future)
        self.echo.submitted(self.audio[320:], 10.04)
        self.assertIsNot(self.echo.reduce(future, 10.4), future)
        self.assertIs(self.echo.reduce(future, 11.4), future)
        self.echo.submitted(self.audio, 11.5)
        self.echo.reset()
        self.assertIs(self.echo.reduce(future, 11.6), future)
        self.assertEqual(self.echo.reference, [])
        self.assertEqual(self.echo.signs, b"")

    def test_busy_stream_keeps_a_bounded_reference(self):
        for index in range(100):
            self.echo.submitted(self.audio[:320], 10 + index * 0.02)
        self.assertLessEqual(len(self.echo.reference), 8000)
        self.assertEqual(len(self.echo.reference), len(self.echo.signs))
