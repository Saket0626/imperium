"""Incremental phone output queue backpressure, generation and tail fences."""

from threading import Event
import time
import unittest

from imperium.pilot.phone_output import PhoneOutputQueue


class Renderer:
    def __init__(self, packets, *, pause=None, after=None):
        self.packets = packets
        self.pause = pause
        self.after = after
        self.closed = Event()
        self.offered = 0

    def phone_chunks(self, _text, *, current):
        try:
            for packet in self.packets:
                if not current():
                    return
                self.offered += 1
                yield packet
            if self.pause is not None:
                while current() and not self.pause.wait(0.01):
                    pass
            if self.after:
                raise RuntimeError("synthetic-render-failure")
        finally:
            self.closed.set()


def wait(check, seconds=2):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        value = check()
        if value:
            return value
        time.sleep(0.005)
    raise AssertionError("condition timeout")


class PhoneOutputQueueTests(unittest.TestCase):
    def test_early_packet_then_bounded_backpressure_and_exact_generation(self):
        renderer = Renderer([bytes([i]) * 320 for i in range(6)] + [b"a"])
        stream = PhoneOutputQueue(renderer, "fixture", generation=3)
        try:
            wait(lambda: renderer.offered >= 3)
            self.assertEqual(renderer.offered, 3)  # two queued and one producer-held
            self.assertIsNone(stream.take(2))
            self.assertEqual(stream.state(2), "retired")
            actual = []
            for i in range(7):
                packet = wait(lambda: stream.take(3))
                self.assertEqual((packet.generation, packet.start_sample), (3, i * 320))
                actual.append(packet.audio)
            wait(lambda: stream.state(3) == "render-drained")
            self.assertEqual(actual, renderer.packets)
        finally:
            self.assertTrue(stream.retire())
        self.assertTrue(renderer.closed.is_set())

    def test_midstream_retirement_drops_all_queued_data(self):
        renderer = Renderer([b"x" * 320] * 10)
        stream = PhoneOutputQueue(renderer, "fixture", generation=7)
        wait(lambda: renderer.offered >= 3)
        self.assertIsNotNone(stream.take(7))
        self.assertTrue(stream.retire())
        self.assertIsNone(stream.take(7))
        self.assertEqual(stream.state(7), "retired")
        self.assertTrue(renderer.closed.is_set())

    def test_tail_held_until_source_finishes_and_never_on_failure(self):
        paused = Event()
        renderer = Renderer([b"a" * 320, b"b"], pause=paused)
        stream = PhoneOutputQueue(renderer, "fixture", generation=5)
        try:
            first = wait(lambda: stream.take(5))
            self.assertEqual(first.audio, b"a" * 320)
            wait(lambda: renderer.offered == 2)
            self.assertIsNone(stream.take(5))
            self.assertEqual(stream.state(5), "pending")
            paused.set()
            self.assertEqual(wait(lambda: stream.take(5)).audio, b"b")
            wait(lambda: stream.state(5) == "render-drained")
        finally:
            self.assertTrue(stream.retire())
        for payload, failure in (
            ([b"a", b"b" * 320], False),
            ([b"a"], True),
            ([], False),
            ([b"x" * 321], False),
        ):
            with self.subTest(payload_lengths=[len(x) for x in payload], failure=failure):
                stream = PhoneOutputQueue(Renderer(payload, after=failure), "fixture", generation=6)
                try:
                    wait(lambda: stream.state(6) == "failed")
                    self.assertIsNone(stream.take(6))
                finally:
                    self.assertTrue(stream.retire())

    def test_partial_full_packet_does_not_claim_render_drained_after_failure(self):
        release = Event()
        stream = PhoneOutputQueue(
            Renderer([b"x" * 320, b"y" * 320], pause=release, after=True), "fixture", generation=2
        )
        try:
            self.assertEqual(wait(lambda: stream.take(2)).audio, b"x" * 320)
            release.set()
            wait(lambda: stream.state(2) == "failed")
            self.assertIsNone(stream.take(2))  # known failure fences queued audio
        finally:
            self.assertTrue(stream.retire())

    def test_uncooperative_source_remains_retired_until_worker_reaped(self):
        entered, release, closed = Event(), Event(), Event()

        class StalledRenderer:
            def phone_chunks(self, _text, *, current):
                try:
                    entered.set()
                    release.wait(2)  # deliberate uncooperative fixture
                    yield b"x" * 320
                finally:
                    closed.set()

        stream = PhoneOutputQueue(StalledRenderer(), "fixture", generation=9)
        try:
            self.assertTrue(entered.wait(1))
            self.assertFalse(stream.retire())
            self.assertEqual(stream.state(9), "retired")
            self.assertIsNone(stream.take(9))
        finally:
            release.set()
            self.assertTrue(stream.retire())
        self.assertTrue(closed.is_set())
        self.assertIsNone(stream.take(9))


if __name__ == "__main__":
    unittest.main()
