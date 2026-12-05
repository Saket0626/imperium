"""Phone output stream preserves exact codec bytes, bounds and cancellation."""

import hashlib
import random
import struct
import unittest
from unittest.mock import patch

from imperium.pilot.audio import Pcm24kToMulaw
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech


class PhoneOutputStreamTests(unittest.TestCase):
    def test_all_signed_samples_match_reference_quantization(self):
        # SHA-256 independently generated from the existing audioop phone
        # lab codec over every signed 16-bit value in increasing order.
        encoded = bytes(Pcm24kToMulaw._encode(x) for x in range(-32768, 32768))
        self.assertEqual(
            hashlib.sha256(encoded).hexdigest(),
            "81d633c9e6972a18c74a58720b96cb8ca0bdd096d4060b646dd708c3b846019a",
        )

    def test_chunk_boundaries_keep_absolute_phase_and_final_count(self):
        rng = random.Random(42)
        values = [rng.randrange(-32768, 32768) for _ in range(16003)]
        raw = struct.pack(f"<{len(values)}h", *values)
        expected = bytes(Pcm24kToMulaw._encode(x) for x in values[::3])
        for step in (1, 2, 3, 17, 320, 2048):
            with self.subTest(chunk_samples=step):
                encoder = Pcm24kToMulaw()
                actual = b"".join(
                    encoder.feed(raw[i * 2 : (i + step) * 2], source_start=i)
                    for i in range(0, len(values), step)
                )
                encoder.finish()
                self.assertEqual(actual, expected)
                self.assertEqual(encoder.output_samples, (len(values) + 2) // 3)

    def test_invalid_gaps_duplicates_bounds_and_end_are_rejected(self):
        encoder = Pcm24kToMulaw()
        with self.assertRaisesRegex(ValueError, "invalid-phone-output-end"):
            encoder.finish()
        self.assertEqual(encoder.feed(b"\x00\x00", source_start=0), b"\xff")
        for pcm, start in (
            (b"\0\0", 0),
            (b"\0\0", 2),
            (b"\0", 1),
            (b"", 1),
            (bytearray(2), 1),
            (b"\0\0", True),
        ):
            with (
                self.subTest(start=start, pcm_type=type(pcm)),
                self.assertRaisesRegex(ValueError, "invalid-phone-output-frame"),
            ):
                encoder.feed(pcm, source_start=start)
        self.assertEqual(encoder.source_samples, 1)
        # Reach exactly 20 seconds without permitting the next sample.
        for _ in range(2):
            encoder.feed(bytes(320000), source_start=encoder.source_samples)
        encoder.feed(bytes(319998), source_start=encoder.source_samples)
        with self.assertRaises(ValueError):
            encoder.feed(b"\0\0", source_start=encoder.source_samples)
        encoder.finish()
        with self.assertRaises(ValueError):
            encoder.finish()
        with self.assertRaises(ValueError):
            encoder.feed(b"\0\0", source_start=encoder.source_samples)

    def test_packetization_emits_40ms_blocks_and_exact_short_tail(self):
        selected = PocketSpeech(12345)
        raw = struct.pack("<3001h", *range(3001))
        boundaries = [raw[:14], raw[14:1900], raw[1900:4002], raw[4002:]]
        with patch.object(selected, "stream", return_value=(x for x in boundaries)):
            packets = list(selected.phone_chunks("fixture", current=lambda: True))
        self.assertEqual([len(p) for p in packets], [320, 320, 320, 41])
        values = struct.unpack("<3001h", raw)
        self.assertEqual(b"".join(packets), bytes(Pcm24kToMulaw._encode(x) for x in values[::3]))

    def test_cancelled_generator_never_yields_pending_or_late_audio(self):
        selected = PocketSpeech(12345)
        current = True
        closed = []

        def frames():
            try:
                yield bytes(4096)
                yield bytes(4096)
            finally:
                closed.append(True)

        with patch.object(selected, "stream", return_value=frames()):
            packets = selected.phone_chunks("fixture", current=lambda: current)
            self.assertEqual(len(next(packets)), 320)
            current = False
            with self.assertRaisesRegex(LocalSpeechError, "stale-local-speech"):
                next(packets)
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main()
