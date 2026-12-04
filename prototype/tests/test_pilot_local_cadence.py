"""Synthetic PCM/VAD fault tests for the opt-in local acoustic timing lane."""

import struct
import threading
import time
import unittest

from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.expression import CadenceAdjustment
from imperium.pilot.local_cadence import LocalAcousticCadence
from imperium.pilot.profiles import validate_communication
from imperium.pilot.voice_activity import WINDOW_SAMPLES


BINDING = TurnBinding("fixture-session", "unverified-input", "capture-1", 1)
OTHER = TurnBinding("fixture-session", "unverified-input", "capture-2", 2)
NEUTRAL = CadenceAdjustment()
COMMUNICATION = validate_communication({})


class FixtureVad:
    """Deterministic VAD boundary for reliability/fault cases, not speech claims."""

    def __init__(self, block=None):
        self.block = block
        self.closed = False

    def stream(self):
        return self

    def probability(self, pcm):
        if self.block is not None:
            self.block.wait(2)
        amplitude = max(abs(value) for (value,) in struct.iter_unpack("<h", pcm))
        if amplitude == 777:
            return 0.5
        return 0.95 if amplitude >= 800 or amplitude == 200 else 0.05

    def close(self):
        self.closed = True


def samples(amplitude):
    return struct.pack("<hh", amplitude, -amplitude) * (WINDOW_SAMPLES // 2)


class LocalCadenceTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.current = True
        self.reliable = True

    def adapter(self, *, opt_in=True, factory=None):
        vad = factory or FixtureVad()
        value = LocalAcousticCadence(
            BINDING,
            vad,
            opt_in=opt_in,
            current=lambda binding: self.current and binding == BINDING,
            reliable_source=lambda _binding: self.reliable,
            clock=lambda: self.now,
        )
        self.addCleanup(value.close)
        return value, vad

    def replay(self, adapter, amplitudes, *, source_reliable=True):
        start = adapter.next_sample
        anchor = adapter.anchor if adapter.anchor is not None else self.now
        for amplitude in amplitudes:
            captured = anchor + start / 16000
            self.now = captured + WINDOW_SAMPLES / 16000
            self.assertTrue(
                adapter.offer(
                    PcmFrame(BINDING, start, captured, samples(amplitude)), source_reliable=source_reliable
                )
            )
            start += WINDOW_SAMPLES
            deadline = time.monotonic() + 2
            while adapter.counts["processed"] < adapter.counts["offered"] and time.monotonic() < deadline:
                time.sleep(0.001)
            self.assertEqual(adapter.counts["processed"], adapter.counts["offered"])

    def test_internal_pauses_only_and_explicit_preferences(self):
        adapter, _ = self.adapter()
        paced = ([1500] * 10 + [0] * 12) * 3 + [1500] * 12
        self.replay(adapter, paced)
        cue = adapter.delivery(BINDING, COMMUNICATION)
        self.assertEqual(cue.extra_silence_ms, 200)
        self.assertEqual(cue.speed_factor, 0.9)
        self.assertFalse(cue.simplify or cue.neutral_check_in)
        explicit = validate_communication(
            {"voice": {"speed": 1.0, "speed_explicit": True, "patience_ms": 900}}
        )
        self.assertEqual(adapter.delivery(BINDING, explicit), NEUTRAL)
        self.assertEqual(adapter.delivery(BINDING, COMMUNICATION, explicit_patience=True).extra_silence_ms, 0)
        self.assertEqual(adapter.delivery(OTHER, COMMUNICATION), NEUTRAL)
        self.now += 2
        self.assertEqual(adapter.delivery(BINDING, COMMUNICATION), NEUTRAL)
        self.assertNotIn("rms", adapter.snapshot())
        self.assertNotIn("cue", adapter.snapshot())

    def test_neutral_normal_quiet_noise_clipping_uncertainty(self):
        cases = {
            "normal": ([1500] * 18 + [0] * 3) * 3 + [1500] * 10,
            "quiet": ([200] * 18 + [0] * 3) * 3 + [200] * 10,
            "trailing": [1500] * 30 + [0] * 30,
            "noisy": ([1500] * 10 + [500] * 12) * 3 + [1500] * 12,
            "clipped": ([32767] * 10 + [0] * 12) * 3 + [32767] * 12,
            "ambiguous": ([1500] * 10 + [777] * 25 + [0] * 8) * 3 + [1500] * 12,
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                adapter, _ = self.adapter()
                self.replay(adapter, data)
                self.assertEqual(adapter.delivery(BINDING, COMMUNICATION), NEUTRAL)
                self.assertTrue(adapter.close())

    def test_optout_and_known_overlap_retire_without_stale_cue(self):
        off, vad = self.adapter(opt_in=False)
        frame = PcmFrame(BINDING, 0, self.now, samples(1500))
        self.assertFalse(off.offer(frame))
        self.assertFalse(vad.closed)
        self.assertEqual(off.delivery(BINDING, COMMUNICATION), NEUTRAL)
        adapter, _ = self.adapter()
        self.replay(adapter, ([1500] * 10 + [0] * 12) * 3 + [1500] * 12)
        self.assertEqual(adapter.delivery(BINDING, COMMUNICATION).extra_silence_ms, 200)
        # Foreign late frames do not retire a valid current capture.
        self.assertFalse(adapter.offer(PcmFrame(OTHER, 0, self.now, samples(1500)), source_reliable=False))
        self.assertTrue(adapter.enabled)
        # Known overlap in the active capture retires any cached cue now.
        mixed = PcmFrame(BINDING, adapter.next_sample, self.now, samples(1500))
        self.assertFalse(adapter.offer(mixed, source_reliable=False))
        self.assertEqual(adapter.delivery(BINDING, COMMUNICATION), NEUTRAL)
        self.assertEqual(adapter.snapshot()["mode"], "local-cadence-source-uncertain")
        opted_out, _ = self.adapter()
        self.replay(opted_out, ([1500] * 10 + [0] * 12) * 3 + [1500] * 12)
        self.assertEqual(opted_out.delivery(BINDING, COMMUNICATION).extra_silence_ms, 200)
        self.assertEqual(opted_out.delivery(BINDING, COMMUNICATION, allow=False), NEUTRAL)
        self.assertEqual(opted_out.delivery(BINDING, COMMUNICATION), NEUTRAL)
        self.assertFalse(opted_out.enabled)

    def test_context_discontinuity_and_backlog_fail_closed(self):
        adapter, _ = self.adapter()
        self.replay(adapter, [1500] * 8)
        self.current = False
        self.assertEqual(adapter.delivery(BINDING, COMMUNICATION), NEUTRAL)
        self.assertFalse(adapter.offer(PcmFrame(BINDING, adapter.next_sample, self.now, samples(1500))))
        self.current = True
        discontinuous, _ = self.adapter()
        self.assertFalse(discontinuous.offer(PcmFrame(BINDING, 512, self.now, samples(1500))))
        self.assertEqual(discontinuous.delivery(BINDING, COMMUNICATION), NEUTRAL)
        block = threading.Event()
        blocked, vad = self.adapter(factory=FixtureVad(block))
        anchor = self.now
        accepted = []
        try:
            for index in range(10):
                captured = anchor + index * WINDOW_SAMPLES / 16000
                self.now = captured + WINDOW_SAMPLES / 16000
                accepted.append(
                    blocked.offer(PcmFrame(BINDING, index * WINDOW_SAMPLES, captured, samples(1500)))
                )
            self.assertIn(False, accepted)
            self.assertEqual(blocked.snapshot()["mode"], "local-cadence-backlog")
            self.assertEqual(blocked.delivery(BINDING, COMMUNICATION), NEUTRAL)
        finally:
            block.set()
            self.assertTrue(blocked.close(timeout=1))
        self.assertTrue(vad.closed)


if __name__ == "__main__":
    unittest.main()
