"""Phone echo uses a bounded submitted waveform and preserves unrelated PCM."""

import random
import struct
import unittest

from imperium.pilot.audio import Mulaw16k, PcmFrame, TurnBinding, decode_mulaw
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

    def test_clipped_echo_is_removed_without_rewriting_unrelated_clipped_audio(self):
        self.echo.submitted(self.audio, 10.0)

        def clipped(data):
            samples = [max(-1250, min(1250, round(sample * 0.55))) for sample in decode_mulaw(data)]
            pcm = [sample for a, b in zip(samples, samples[1:]) for sample in (a, (a + b) // 2)]
            return PcmFrame(self.binding, 0, 10.4, struct.pack("<320h", *pcm))

        returned = clipped(self.audio[121:282])
        residual = self.echo.reduce(returned, 10.5)
        self.assertLessEqual(max(abs(s) for s in struct.unpack("<320h", residual.pcm)), 1)
        unrelated = clipped(random.Random(23).randbytes(161))
        self.assertIs(self.echo.reduce(unrelated, 10.5), unrelated)

    def test_recent_alignment_preserves_mixed_speech_on_the_same_stream(self):
        self.echo.submitted(self.audio, 10.0)
        first = self.frame(self.audio[111:272])
        clean = struct.pack("<320h", *(round(sample * 0.55) for sample in struct.unpack("<320h", first.pcm)))
        self.echo.reduce(PcmFrame(self.binding, 1600, 10.4, clean), 10.5)

        next_frame = self.frame(self.audio[271:432])
        caller = [1200 if i % 37 < 19 else -1200 for i in range(320)]
        raw = struct.unpack("<320h", next_frame.pcm)
        mixed = struct.pack("<320h", *(round(sample * 0.55) + voice for sample, voice in zip(raw, caller)))
        observed = PcmFrame(self.binding, 1920, 10.42, mixed)
        residual = self.echo.reduce(observed, 10.52)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(struct.unpack("<320h", residual.pcm), caller)), 1)
        self.assertEqual(self.echo.snapshot()["continued_frames"], 1)
        unrelated = self.frame(random.Random(23).randbytes(161))
        unrelated = PcmFrame(self.binding, 1920, 10.42, unrelated.pcm)
        self.assertIs(self.echo.reduce(unrelated, 10.52), unrelated)
        other = PcmFrame(TurnBinding("other", "owner-route", "turn", 0), 1920, 10.42, mixed)
        self.assertIs(self.echo.reduce(other, 10.52), other)

    def test_quiet_echo_can_continue_a_recent_alignment_without_reseeding_it(self):
        quiet_reference = bytes((value & 0x8F) | 0x60 for value in self.audio[:161])
        signal = self.audio[:160] + quiet_reference
        self.echo.submitted(signal, 10.0)
        quiet = struct.unpack("<320h", self.frame(quiet_reference).pcm)
        caller = [32 if index % 37 < 19 else -32 for index in range(320)]
        mixed = [round(sample * 0.55) + voice for sample, voice in zip(quiet, caller, strict=True)]
        observed = PcmFrame(self.binding, 1920, 10.42, struct.pack("<320h", *mixed))
        self.assertLess(sum(sample**2 for sample in mixed[::2]), 160 * 300**2)
        self.assertIs(self.echo.reduce(observed, 10.5), observed)
        self.assertIsNone(self.echo._current.alignment)

        loud = struct.unpack("<320h", self.frame(signal[:161]).pcm)
        clean = struct.pack("<320h", *(round(sample * 0.55) for sample in loud))
        self.echo.reduce(PcmFrame(self.binding, 1600, 10.4, clean), 10.5)
        alignment = self.echo._current.alignment
        residual = self.echo.reduce(observed, 10.52)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(struct.unpack("<320h", residual.pcm), caller)), 1)
        self.assertEqual(self.echo._current.alignment, alignment)
        unrelated = PcmFrame(self.binding, 1920, 10.42, struct.pack("<320h", *(-sample for sample in mixed)))
        self.assertIs(self.echo.reduce(unrelated, 10.52), unrelated)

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
        self.assertEqual(self.echo._current.signs, b"")

    def test_delayed_readback_uses_strong_waveform_matches_and_expires(self):
        self.echo._current._numeric = None
        self.echo.keep_readback_until(20.0)
        self.echo.submitted(self.audio, 10.0)
        source = self.frame(self.audio[113:274], at=14.0)
        scaled = struct.pack(
            "<320h", *(round(sample * 0.55) for sample in struct.unpack("<320h", source.pcm))
        )
        returned = PcmFrame(self.binding, source.start_sample, source.captured_at, scaled)
        residual = self.echo.reduce(returned, 14.02)
        self.assertLessEqual(max(abs(s) for s in struct.unpack("<320h", residual.pcm)), 1)
        self.assertEqual(self.echo.snapshot()["delayed_readback_frames"], 1)
        unrelated = self.frame(random.Random(23).randbytes(161), at=14.1)
        self.assertIs(self.echo.reduce(unrelated, 14.12), unrelated)
        self.echo.expire_readback(20.0)
        self.assertEqual(self.echo.reference, [])
        self.assertIs(self.echo.reduce(returned, 20.0), returned)

    def test_readback_cache_retains_at_most_eight_seconds(self):
        self.echo.keep_readback_until(30.0)
        for index in range(225):
            self.echo.submitted(self.audio[:320], 10 + index * 0.04)
        self.assertEqual(len(self.echo.reference), 64000)
        self.assertEqual(len(self.echo.reference), len(self.echo._current.signs))
        self.echo.expire_readback(30.0)
        self.assertEqual(self.echo.reference, [])

    def test_competing_speech_requires_a_second_consistent_echo_fit(self):
        if self.echo._current._numeric is None:
            self.skipTest("requires the optional voice-lab numerical dependency")
        self.echo.submitted(self.audio, 10.0)
        noise = random.Random(25)
        frames = []
        for index, start in enumerate((27, 187)):
            phone = self.frame(self.audio[start : start + 161])
            signal = struct.unpack("<320h", phone.pcm)
            caller = [noise.randint(-4000, 4000) for _ in signal]
            mixed = [round(0.35 * sample) + voice for sample, voice in zip(signal, caller, strict=True)]
            frame = PcmFrame(self.binding, 1600 + 320 * index, 10.4, struct.pack("<320h", *mixed))
            frames.append((frame, caller, mixed))
        first, _, _ = frames[0]
        second, caller, mixed = frames[1]
        self.assertIs(self.echo.reduce(first, 10.5), first)
        other_binding = TurnBinding("other", "owner-route", "turn", 0)
        other_stream = PcmFrame(other_binding, second.start_sample, second.captured_at, second.pcm)
        self.assertIs(self.echo.reduce(other_stream, 10.52), other_stream)
        self.echo.reset()
        self.echo.submitted(self.audio, 10.0)
        self.assertIs(self.echo.reduce(first, 10.5), first)
        residual = self.echo.reduce(second, 10.52)
        self.assertIsNot(residual, second)
        raw = struct.unpack("<320h", residual.pcm)
        after = sum((one - other) ** 2 for one, other in zip(raw, caller, strict=True))
        before = sum((one - other) ** 2 for one, other in zip(mixed, caller, strict=True))
        self.assertLess(after, 0.1 * before)
        self.assertEqual(self.echo.snapshot()["mixed_frames"], 1)
        self.assertEqual(self.echo.last_mixed_sample, second.start_sample + second.samples)
        self.echo.reset()
        self.assertEqual(self.echo.last_mixed_sample, 0)

    def test_strong_initial_echo_can_be_confirmed_by_two_parts_of_one_frame(self):
        if self.echo._current._numeric is None:
            self.skipTest("requires the optional voice-lab numerical dependency")
        self.echo.submitted(self.audio, 10.0)
        raw = struct.unpack("<320h", self.frame(self.audio[111:272]).pcm)
        noise = random.Random(23)
        caller = [noise.randint(-1100, 1100) for _ in raw]
        mixed = [round(0.35 * sample) + voice for sample, voice in zip(raw, caller, strict=True)]
        frame = PcmFrame(self.binding, 1600, 10.4, struct.pack("<320h", *mixed))
        filtered = struct.unpack("<320h", self.echo.reduce(frame, 10.5).pcm)
        before = sum((a - b) ** 2 for a, b in zip(mixed, caller, strict=True))
        after = sum((a - b) ** 2 for a, b in zip(filtered, caller, strict=True))
        self.assertLess(after, before * 0.01)
        self.assertEqual(self.echo.snapshot()["mixed_frames"], 1)

    def test_busy_stream_keeps_a_bounded_reference(self):
        for index in range(100):
            self.echo.submitted(self.audio[:320], 10 + index * 0.02)
        self.assertLessEqual(len(self.echo.reference), 8000)
        self.assertEqual(len(self.echo.reference), len(self.echo._current.signs))

    def test_replacing_readback_keeps_only_one_old_reference_until_expiry(self):
        self.echo.keep_readback_until(20.0)
        self.echo.submitted(self.audio, 10.0)
        returned = self.frame(self.audio[113:274], at=14.0)
        self.echo.replace_reply(13.0)
        replacement = random.Random(36).randbytes(640)
        self.echo.submitted(replacement, 14.0)
        recent = self.frame(replacement[221:382], at=14.4)
        unrelated = self.frame(random.Random(39).randbytes(161), at=14.4)

        self.assertEqual(self.echo.reduce(recent, 14.45).pcm, bytes(640))
        self.assertEqual(self.echo.reduce(returned, 14.45).pcm, bytes(640))
        self.assertIs(self.echo.reduce(unrelated, 14.45), unrelated)
        self.assertEqual(self.echo.snapshot()["replaced_readback_frames"], 1)

        self.echo.expire_readback(20.0)
        self.assertIs(self.echo.reduce(returned, 20.0), returned)
        self.echo.replace_reply(21.0)
        self.echo.keep_readback_until(30.0)
        self.echo.submitted(self.audio, 21.0)
        self.echo.replace_reply(24.0)
        self.echo.keep_readback_until(35.0)
        self.echo.submitted(replacement, 24.0)
        self.assertIs(self.echo.reduce(returned, 25.0), returned)
        self.echo.replace_reply(25.1)
        self.echo.reset()
        self.assertIs(self.echo.reduce(recent, 25.2), recent)
