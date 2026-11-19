"""Bounded decoder ordering, cancellation, freshness and private-data disposal."""

import json
import threading
import time
import unittest

from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.recognition import RecognitionError, RecognitionWorker
from imperium.pilot.voice_capture import CaptureError, CaptureStream, packet


class Decoder:
    def __init__(self):
        self.calls = []
        self.entered, self.release = threading.Event(), threading.Event()
        self.release.set()
        self.failed = False

    def reset(self):
        self.calls.append("reset")

    def feed(self, pcm):
        self.calls.append(pcm[0])
        self.entered.set()
        if not self.release.wait(3):
            raise RuntimeError("fixture release missing")
        if self.failed:
            raise RuntimeError("PRIVATE PROVIDER EXCEPTION")
        return True, "PRIVATE RESULT " + str(pcm[0])

    def flush(self):
        self.calls.append("flush")
        return "tail"

    def timing(self):
        return {"asr_feed_ms": 3, "asr_feed_calls": 1, "asr_flush_ms": 2, "private": "PRIVATE"}


class RecognitionWorkerTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.binding = TurnBinding("fixture-session", "fixture-owner", "fixture-turn", 1)
        self.decoder = Decoder()
        self.worker = RecognitionWorker(self.decoder, clock=lambda: self.now)
        self.addCleanup(self.cleanup_worker)
        self.worker.start("capture-one", self.binding)

    def cleanup_worker(self):
        self.decoder.release.set()
        self.worker.close()
        self.assertTrue(self.worker.done.wait(3))

    def frame(self, value=1, binding=None):
        return PcmFrame(binding or self.binding, 0, 1000.0, bytes([value, 0]) * 1600)

    def result(self):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            results = self.worker.drain()
            if results:
                self.assertEqual(len(results), 1)
                return results[0]
            time.sleep(0.002)
        self.fail("recognition result missing")

    def test_order_and_host_acknowledgment_precede_more_decoding(self):
        self.worker.offer("capture-one", self.frame(1))
        self.worker.offer("capture-one", self.frame(2))
        self.assertTrue(self.worker.finish("capture-one"))
        self.assertFalse(self.worker.finish("capture-one"))
        self.assertFalse(self.worker.offer("capture-one", self.frame(3)))
        first = self.result()
        self.assertNotIn(2, self.decoder.calls)
        self.worker.acknowledge(first, reset_segment=True)
        second = self.result()
        self.assertEqual(second.text, "PRIVATE RESULT 2")
        self.assertNotIn("flush", self.decoder.calls)
        self.worker.acknowledge(second)
        final = self.result()
        self.assertEqual((final.kind, final.text), ("flush", "tail"))
        self.assertEqual(self.decoder.calls, ["reset", 1, "reset", 2, "flush"])
        self.assertNotIn("private", final.timing)
        self.worker.acknowledge(final)

    def test_cancel_and_close_fence_an_inflight_call_without_false_cleanup(self):
        self.decoder.release.clear()
        self.worker.offer("capture-one", self.frame())
        self.assertTrue(self.decoder.entered.wait(1))
        self.worker.cancel()
        self.assertFalse(self.worker.close(timeout=0.01))
        self.assertFalse(self.worker.done.is_set())
        self.assertEqual(self.worker.drain(), [])
        self.decoder.release.set()
        self.assertTrue(self.worker.done.wait(2))
        self.assertEqual(self.worker.drain(), [])
        self.assertTrue(self.worker.snapshot()["closed"])

    def test_new_capture_waits_for_old_call_and_cannot_receive_its_text(self):
        self.decoder.release.clear()
        self.worker.offer("capture-one", self.frame(1))
        self.assertTrue(self.decoder.entered.wait(1))
        self.worker.cancel()
        self.worker.start("capture-two", self.binding)
        self.worker.offer("capture-two", self.frame(2))
        self.assertNotIn(2, self.decoder.calls)
        self.decoder.release.set()
        result = self.result()
        self.assertEqual(result.capture, "capture-two")
        self.assertEqual(result.text, "PRIVATE RESULT 2")
        self.worker.acknowledge(result)

    def test_input_queue_is_bounded_while_decoder_is_held(self):
        self.decoder.release.clear()
        self.worker.offer("capture-one", self.frame())
        self.assertTrue(self.decoder.entered.wait(1))
        for _ in range(8):
            self.worker.offer("capture-one", self.frame())
        with self.assertRaisesRegex(RecognitionError, "capture-recognition-backlog"):
            self.worker.offer("capture-one", self.frame())
        self.assertEqual(self.worker.snapshot()["queued"], 8)

    def test_finish_can_queue_behind_eight_accepted_frames_during_a_decode(self):
        self.decoder.release.clear()
        self.worker.offer("capture-one", self.frame(1))
        self.assertTrue(self.decoder.entered.wait(1))
        for value in range(2, 10):
            self.assertTrue(self.worker.offer("capture-one", self.frame(value)))
        self.assertTrue(self.worker.finish("capture-one"))
        self.assertFalse(self.worker.finish("capture-one"))
        self.assertFalse(self.worker.offer("capture-one", self.frame(10)))
        self.decoder.release.set()
        for value in range(1, 10):
            result = self.result()
            self.assertEqual(result.text, f"PRIVATE RESULT {value}")
            self.worker.acknowledge(result)
        final = self.result()
        self.assertEqual((final.kind, final.text), ("flush", "tail"))
        self.worker.acknowledge(final)
        self.assertEqual(self.decoder.calls, ["reset", *range(1, 10), "flush"])

    def test_ordinary_partials_can_pipeline_without_retaining_pcm(self):
        self.worker.start("capture-two", self.binding, ordered_host=False)
        self.decoder.feed = lambda pcm: (False, str(pcm[0]))
        for value in range(1, 5):
            frame = PcmFrame(self.binding, (value - 1) * 1600, self.now, self.frame(value).pcm)
            self.assertTrue(self.worker.offer("capture-two", frame))
        end = time.monotonic() + 1
        results = []
        while len(results) < 4 and time.monotonic() < end:
            results.extend(self.worker.drain())
            time.sleep(0.002)
        self.assertEqual(
            [(item.text, item.source_end_sample) for item in results],
            [(str(value), value * 1600) for value in range(1, 5)],
        )
        self.assertFalse(self.worker.snapshot()["waiting_for_host"])

    def test_pipelined_results_still_stop_at_the_bounded_host_queue(self):
        self.worker.start("capture-two", self.binding, ordered_host=False)
        self.decoder.release.clear()
        feed = self.decoder.feed
        self.decoder.feed = lambda pcm: (False, feed(pcm)[1])
        self.worker.offer("capture-two", self.frame(1))
        self.assertTrue(self.decoder.entered.wait(1))
        for value in range(2, 10):
            self.assertTrue(self.worker.offer("capture-two", self.frame(value)))
        self.decoder.release.set()
        end = time.monotonic() + 1
        state = self.worker.snapshot()
        while not state["waiting_for_host"] and time.monotonic() < end:
            time.sleep(0.002)
            state = self.worker.snapshot()
        self.assertEqual((state["decoded"], state["queued_results"], state["queued"]), (8, 8, 1))
        results = self.worker.drain()
        self.worker.acknowledge(results[-1])
        self.assertEqual(self.result().text, "PRIVATE RESULT 9")

    def test_stale_before_decode_does_not_reach_provider(self):
        self.now += 1.01
        self.worker.offer("capture-one", self.frame())
        result = self.result()
        self.assertEqual(result.error, "capture-recognition-stale")
        self.assertNotIn(1, self.decoder.calls)
        self.worker.acknowledge(result)

    def test_queue_and_host_wait_are_measured_independently_of_decoder_work(self):
        self.worker.offer("capture-one", self.frame(1))
        first = self.result()
        self.worker.offer("capture-one", self.frame(2))
        self.now += 1.1
        self.worker.acknowledge(first)
        stale = self.result()
        self.assertEqual(stale.error, "capture-recognition-stale")
        measured = self.worker.snapshot()
        self.assertAlmostEqual(measured["last_queued_frame_age_ms"], 0)
        self.assertAlmostEqual(measured["last_feed_queue_wait_ms"], 1100)
        self.assertAlmostEqual(measured["max_feed_queue_wait_ms"], 1100)
        self.assertAlmostEqual(measured["last_host_ack_wait_ms"], 1100)
        self.assertAlmostEqual(measured["max_host_ack_wait_ms"], 1100)
        self.assertAlmostEqual(measured["last_frame_age_ms"], 1100)
        self.assertNotIn(2, self.decoder.calls)
        self.worker.acknowledge(stale)

    def test_slow_current_operation_is_not_mistaken_for_cancelled_audio(self):
        self.decoder.release.clear()
        self.worker.offer("capture-one", self.frame())
        self.assertTrue(self.decoder.entered.wait(1))
        self.now += 1.01
        self.decoder.release.set()
        result = self.result()
        self.assertIsNone(result.error)
        self.assertEqual(result.text, "PRIVATE RESULT 1")
        self.worker.acknowledge(result)

    def test_finish_after_user_silence_does_not_expire_already_decoded_audio(self):
        self.worker.offer("capture-one", self.frame())
        first = self.result()
        self.worker.acknowledge(first)
        self.now += 3
        self.assertTrue(self.worker.finish("capture-one"))
        final = self.result()
        self.assertIsNone(final.error)
        self.assertEqual((final.kind, final.text), ("flush", "tail"))
        self.worker.acknowledge(final)

    def test_decoder_failure_is_sanitized_and_fresh_capture_can_recover(self):
        self.decoder.failed = True
        self.worker.offer("capture-one", self.frame())
        result = self.result()
        self.assertEqual(result.error, "capture-recognition-failed")
        self.assertNotIn("PRIVATE", json.dumps(self.worker.snapshot()))
        self.worker.acknowledge(result)
        self.decoder.failed = False
        self.worker.start("capture-two", self.binding)
        self.worker.offer("capture-two", self.frame(2))
        recovered = self.result()
        self.assertEqual(recovered.text, "PRIVATE RESULT 2")
        self.assertNotIn("PRIVATE", repr(recovered))
        self.worker.acknowledge(recovered)

    def test_wrong_binding_is_rejected_before_decoder(self):
        other = TurnBinding("another-session", "fixture-owner", "fixture-turn", 1)
        with self.assertRaisesRegex(RecognitionError, "capture-recognition-binding"):
            self.worker.offer("capture-one", self.frame(binding=other))
        self.assertNotIn(1, self.decoder.calls)
        with self.assertRaisesRegex(RecognitionError, "capture-recognition-frame"):
            self.worker.offer("capture-one", PcmFrame(self.binding, 0, 1000, bytes(6400)))

    def test_ingress_failure_snapshot_separates_packet_age_from_decoder_work(self):
        capture = "a" * 24
        stream = CaptureStream(capture, self.binding, "pcm16", clock=lambda: self.now)
        stream.offer(packet(capture, 0, 0, bytes(3200)))
        self.now += 1.2
        with self.assertRaisesRegex(CaptureError, "capture-media-budget-or-stale"):
            stream.offer(packet(capture, 1, 1600, bytes(3200)))
        snapshot = stream.snapshot()
        self.assertEqual(snapshot["failure"], "capture-media-budget-or-stale")
        self.assertAlmostEqual(snapshot["last_packet_age_ms"], 1200)
        self.assertEqual(snapshot["received"], 1)
        self.assertEqual(snapshot["buffered_bytes"], 0)
