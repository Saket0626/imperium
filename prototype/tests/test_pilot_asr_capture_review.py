"""Capture review coordinator lifecycle; controlled decode fixtures only."""

import threading
import time
import unittest

from imperium.pilot.asr_capture_review import CaptureReviewScope, CaptureShadowCoordinator
from imperium.pilot.asr_final_review import MAX_PCM, FinalRecognitionReviewer
from imperium.pilot.audio import PcmFrame, TurnBinding


SCOPE = CaptureReviewScope(TurnBinding("session", "speaker", "turn", 3), "a" * 24, 4, 2, 1)
LATER = CaptureReviewScope(TurnBinding("session", "speaker", "later", 4), "b" * 24, 5, 2, 1)
OTHER = CaptureReviewScope(TurnBinding("session", "other-speaker", "turn", 3), "a" * 24, 4, 2, 1)


def frame(scope, start=0, data=b"\x01\x00" * 1600):
    return PcmFrame(scope.binding, start, 10.0, data)


def wait_for(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("coordinator worker did not finish")


class CaptureReviewCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.current = SCOPE

    def coordinator(self, decode):
        reviewer = FinalRecognitionReviewer(decode, clock=lambda: self.now)
        result = CaptureShadowCoordinator(reviewer, clock=lambda: self.now)
        self.addCleanup(result.close)
        return result

    def test_exact_frames_one_shot_suggestion_does_not_replace_primary(self):
        captured = []
        first = b"\x01\x00" * 1600
        tail = b"\x02\x00" * 37

        def decode(data):
            captured.append(data)
            return "What is the capital of France?"

        agent = self.coordinator(decode)
        self.assertTrue(agent.begin(SCOPE))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE, data=first)))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE, 1600, tail)))
        primary = "what did the capital of friend"
        self.assertTrue(agent.finish(SCOPE, primary, completed_at=self.now))
        self.assertEqual(agent.snapshot()["buffered_bytes"], 0)
        self.assertFalse(agent.finish(SCOPE, primary, completed_at=self.now))
        wait_for(lambda: not agent.snapshot()["worker_busy"])
        self.assertEqual(captured, [first + tail])
        result = agent.poll(SCOPE, primary, current=lambda scope: scope == self.current)
        self.assertEqual(result.primary, primary)
        self.assertEqual(result.alternate, "What is the capital of France?")
        self.assertEqual(result.scope, SCOPE)
        self.assertNotIn("France", repr(result))
        self.assertNotIn("friend", repr(agent.snapshot()))
        self.assertIsNone(agent.poll(SCOPE, primary, current=lambda _: True))
        self.assertEqual(agent.snapshot()["published"], 1)

    def test_late_scope_frames_ignored_and_wrong_speaker_or_gap_retires_capture(self):
        agent = self.coordinator(lambda _: "unused")
        self.assertTrue(agent.begin(SCOPE))
        self.assertFalse(agent.offer(LATER, frame(LATER)))
        self.assertEqual(agent.snapshot()["buffered_bytes"], 0)
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE)))
        self.assertFalse(agent.offer(SCOPE, frame(OTHER, 1600)))
        self.assertFalse(agent.snapshot()["capturing"])
        self.assertEqual(agent.snapshot()["buffered_bytes"], 0)
        self.assertFalse(agent.finish(SCOPE, "a", completed_at=self.now))
        self.assertTrue(agent.begin(SCOPE))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE)))
        self.assertFalse(agent.offer(SCOPE, frame(SCOPE, 0)))
        self.assertEqual(agent.snapshot()["overflow_or_gap"], 2)

    def test_overflow_discards_all_pcm_instead_of_truncating(self):
        agent = self.coordinator(lambda _: "unused")
        self.assertTrue(agent.begin(SCOPE))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE, 0, bytes(320000))))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE, 160000, bytes(MAX_PCM - 320000))))
        self.assertEqual(agent.snapshot()["buffered_bytes"], MAX_PCM)
        self.assertFalse(agent.offer(SCOPE, frame(SCOPE, MAX_PCM // 2, b"\x00\x00")))
        self.assertEqual(agent.snapshot()["buffered_bytes"], 0)
        self.assertFalse(agent.finish(SCOPE, "text", completed_at=self.now))
        self.assertEqual(agent.snapshot()["launched"], 0)

    def test_busy_retirement_drops_late_result_and_refuses_second_buffer(self):
        entered, release = threading.Event(), threading.Event()

        def decode(_):
            entered.set()
            release.wait(5)
            return "late alternate"

        agent = self.coordinator(decode)
        self.assertTrue(agent.begin(SCOPE))
        self.assertTrue(agent.offer(SCOPE, frame(SCOPE)))
        self.assertTrue(agent.finish(SCOPE, "first", completed_at=self.now))
        try:
            self.assertTrue(entered.wait(3))
            self.assertFalse(agent.retire(LATER))  # stale dismissal cannot affect active review
            self.assertTrue(agent.retire(SCOPE))
            self.assertFalse(agent.begin(LATER))  # in-flight native PCM still occupies the one slot
            self.assertFalse(agent.offer(LATER, frame(LATER)))
            self.assertEqual(agent.snapshot()["buffered_bytes"], 0)
        finally:
            release.set()
        wait_for(lambda: not agent.snapshot()["worker_busy"])
        self.assertIsNone(agent.poll(SCOPE, "first", current=lambda _: True))
        self.assertTrue(agent.begin(LATER))
        self.assertTrue(agent.offer(LATER, frame(LATER)))

    def test_edit_context_epoch_or_expiry_during_review_discards_result(self):
        for mode in ("edit", "context", "expire"):
            with self.subTest(mode=mode):
                self.now = 10.0
                agent = self.coordinator(lambda _: "different text")
                agent.begin(SCOPE)
                agent.offer(SCOPE, frame(SCOPE))
                agent.finish(SCOPE, "primary text", completed_at=self.now)
                wait_for(lambda: not agent.snapshot()["worker_busy"])
                if mode == "edit":
                    self.assertIsNone(agent.poll(SCOPE, "edited text", current=lambda _: True))
                elif mode == "context":
                    self.assertIsNone(agent.poll(SCOPE, "primary text", current=lambda _: False))
                else:
                    self.now = 12.1
                    self.assertIsNone(agent.poll(SCOPE, "primary text", current=lambda _: True))
                self.assertFalse(agent.snapshot()["review_pending"])
                self.assertEqual(agent.snapshot()["published"], 0)

    def test_retirement_between_host_check_and_result_take_is_safe(self):
        agent = self.coordinator(lambda _: "alternate")
        agent.begin(SCOPE)
        agent.offer(SCOPE, frame(SCOPE))
        agent.finish(SCOPE, "primary", completed_at=self.now)
        wait_for(lambda: not agent.snapshot()["worker_busy"])

        def current(_):
            agent.retire(SCOPE)
            return True

        self.assertIsNone(agent.poll(SCOPE, "primary", current=current))
        self.assertEqual(agent.snapshot()["published"], 0)

    def test_agreement_empty_alternate_or_decode_failure_never_suggest(self):
        def failed(_):
            raise RuntimeError("synthetic private text")

        for decode in (lambda _: "hello", lambda _: "", failed):
            with self.subTest(decode=decode):
                agent = self.coordinator(decode)
                agent.begin(SCOPE)
                agent.offer(SCOPE, frame(SCOPE))
                self.assertTrue(agent.finish(SCOPE, "hello", completed_at=self.now))
                wait_for(lambda: not agent.snapshot()["worker_busy"])
                self.assertIsNone(agent.poll(SCOPE, "hello", current=lambda _: True))
                self.assertFalse(agent.snapshot()["review_pending"])

    def test_close_does_not_wait_for_blocked_native_work_or_publish(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_):
            entered.set()
            release.wait(5)
            return "late alternate"

        agent = self.coordinator(blocked)
        agent.begin(SCOPE)
        agent.offer(SCOPE, frame(SCOPE))
        agent.finish(SCOPE, "primary", completed_at=self.now)
        try:
            self.assertTrue(entered.wait(3))
            self.assertFalse(agent.close(timeout=0.01))
            self.assertFalse(agent.begin(LATER))
            self.assertFalse(agent.offer(SCOPE, frame(SCOPE)))
        finally:
            release.set()
        wait_for(lambda: not agent.snapshot()["worker_busy"])
        self.assertTrue(agent.close())
        self.assertIsNone(agent.poll(SCOPE, "primary", current=lambda _: True))


if __name__ == "__main__":
    unittest.main()
