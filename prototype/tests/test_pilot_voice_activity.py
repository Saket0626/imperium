from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

import test_pilot_voice_analysis as fixtures
from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.voice_activity import SpeechActivity, SileroActivity


class Predictor:
    def __init__(self, result=1.0):
        self.result = result
        self.calls = 0
        self.closed = False

    def probability(self, pcm):
        self.calls += 1
        return self.result

    def close(self):
        self.closed = True


def wait_for(predicate):
    limit = time.monotonic() + 1
    while not predicate() and time.monotonic() < limit:
        time.sleep(0.001)
    if not predicate():
        raise AssertionError("activity-test-barrier-timeout")


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.binding = TurnBinding("session", "unverified", "capture", 1)
        self.now, self.valid = 1000.0, True
        self.position = 0

    def actor(self, predictor=None):
        predictor = predictor or Predictor()
        actor = SpeechActivity(
            self.binding,
            lambda: predictor,
            current=lambda b: self.valid and b == self.binding,
            clock=lambda: self.now,
        )
        self.addCleanup(lambda: actor.close(0.5))
        return actor, predictor

    def feed(self, actor, samples=1600):
        frame = PcmFrame(self.binding, self.position, 1000 + self.position / 16000, bytes(samples * 2))
        self.position += samples
        self.now = 1000 + self.position / 16000
        offered = actor.counts["offered"]
        self.assertTrue(actor.offer(frame))
        wait_for(lambda: actor.counts["processed"] > offered or actor.done.is_set())

    def test_exact_windows_and_partial_tail_never_padded(self):
        actor, predictor = self.actor()
        self.feed(actor, 1600)
        self.feed(actor, 1)
        self.assertEqual(predictor.calls, 3)
        self.assertTrue(actor.close(0.5))
        self.assertTrue(predictor.closed)

    def test_activity_transition_has_binding_and_exact_source_window(self):
        actor, _ = self.actor()
        self.feed(actor)
        (observation,) = actor.drain()
        self.assertEqual(
            (observation.phase, observation.start_sample, observation.end_sample), ("speech", 0, 1536)
        )
        self.assertEqual(observation.binding, self.binding)

    def test_silence_requires_six_low_windows(self):
        actor, predictor = self.actor()
        self.feed(actor)
        actor.drain()
        predictor.result = 0.0
        self.feed(actor)
        self.assertEqual(actor.drain(), [])
        self.feed(actor)
        self.assertEqual([o.phase for o in actor.drain()], ["silence"])

    def test_source_chunking_does_not_change_window_boundaries(self):
        results = []
        for chunk in (512, 1600):
            self.position = 0
            actor, _ = self.actor()
            for _ in range(4):
                self.feed(actor, chunk)
            results.append([(o.phase, o.start_sample, o.end_sample) for o in actor.drain()])
            actor.close(0.5)
        self.assertEqual(results[0], results[1])

    def test_foreign_binding_and_oversize_frames_are_ignored(self):
        actor, _ = self.actor()
        for frame in (
            PcmFrame(replace(self.binding, turn="other"), 0, 1000.0, bytes(3200)),
            PcmFrame(self.binding, 0, 1000.0, bytes(3202)),
        ):
            self.assertFalse(actor.offer(frame))
        self.assertEqual(actor.counts["offered"], 0)

    def test_source_gap_disables_only_activity(self):
        actor, predictor = self.actor()
        self.assertTrue(actor.offer(PcmFrame(self.binding, 1600, 1000.0, bytes(3200))))
        self.assertTrue(actor.done.wait(1))
        self.assertEqual(actor.status, "activity-gap-or-stale")
        self.assertTrue(predictor.closed)
        self.assertEqual(actor.drain(), [])

    def test_timestamp_discontinuity_is_not_repaired(self):
        actor, _ = self.actor()
        self.feed(actor)
        self.assertTrue(actor.offer(PcmFrame(self.binding, 1600, 1000.0, bytes(3200))))
        self.assertTrue(actor.done.wait(1))
        self.assertEqual(actor.status, "activity-gap-or-stale")

    def test_old_media_is_rejected_and_queue_cleared(self):
        actor, _ = self.actor()
        self.now = 1002.0
        actor.offer(PcmFrame(self.binding, 0, 1000.0, bytes(3200)))
        self.assertTrue(actor.done.wait(1))
        self.assertEqual(actor.snapshot()["stale"], 1)
        self.assertTrue(actor.input.empty())

    def test_late_prediction_cannot_look_fresh_at_publication(self):
        predictor = Predictor()

        def slow(pcm):
            self.now += 1.0
            return 1.0

        predictor.probability = slow
        actor, _ = self.actor(predictor)
        self.feed(actor)
        self.assertTrue(actor.done.wait(1))
        self.assertEqual(actor.drain(), [])
        self.assertEqual(actor.status, "activity-gap-or-stale")

    def test_invalid_provider_results_disable_without_logging_payloads(self):
        for value in (True, float("nan"), float("inf"), -1.0, 1.1, "secret"):
            self.position = 0
            actor, _ = self.actor(Predictor(value))
            self.feed(actor)
            self.assertTrue(actor.done.wait(1))
            self.assertEqual(actor.status, "activity-unavailable")
            self.assertNotIn("secret", str(actor.snapshot()))

    def test_provider_exception_is_sanitized(self):
        predictor = Predictor()

        def fail(pcm):
            raise ValueError("private content")

        predictor.probability = fail
        actor, _ = self.actor(predictor)
        self.feed(actor)
        self.assertTrue(actor.done.wait(1))
        self.assertEqual(actor.status, "activity-unavailable")

    def test_backlog_close_is_bounded_and_late_result_is_fenced(self):
        entered, release = threading.Event(), threading.Event()
        predictor = Predictor()

        def block(pcm):
            entered.set()
            release.wait(1)
            return 1.0

        predictor.probability = block
        actor, _ = self.actor(predictor)
        self.addCleanup(release.set)
        self.assertTrue(actor.offer(PcmFrame(self.binding, 0, 1000.0, bytes(3200))))
        self.assertTrue(entered.wait(1))
        for i in range(1, 4):
            self.assertTrue(actor.offer(PcmFrame(self.binding, i * 1600, 1000 + i * 0.1, bytes(3200))))
        self.assertFalse(actor.offer(PcmFrame(self.binding, 6400, 1000.4, bytes(3200))))
        self.assertFalse(actor.close())
        self.assertEqual(actor.status, "activity-backlog")
        release.set()
        self.assertTrue(actor.done.wait(1))
        self.assertTrue(actor.input.empty())
        self.assertEqual(actor.drain(), [])

    def test_capture_change_drops_completed_observations(self):
        actor, _ = self.actor()
        self.feed(actor)
        self.valid = False
        self.assertEqual(actor.drain(), [])

    def test_observations_expire_without_replay(self):
        actor, _ = self.actor()
        self.feed(actor)
        self.now += 1.0
        self.assertEqual(actor.drain(), [])

    def test_delivery_deadline_uses_source_time_as_well_as_completion_time(self):
        predictor = Predictor()

        def delayed(pcm):
            self.now = 1000.632
            return 1.0

        predictor.probability = delayed
        actor, _ = self.actor(predictor)
        self.feed(actor)
        self.now = 1000.946
        self.assertEqual(actor.drain(), [])

    def test_output_is_bounded_and_does_not_retain_scores_or_pcm(self):
        predictor = Predictor()
        actor, _ = self.actor(predictor)
        for _ in range(10):
            predictor.result = 1.0
            for _ in range(3):
                self.feed(actor, 512)
            predictor.result = 0.0
            for _ in range(6):
                self.feed(actor, 512)
        self.assertEqual(len(actor.output), 8)
        self.assertLessEqual(len(actor.drain()), 8)  # Older observations also expire.
        self.assertGreater(actor.counts["observations_dropped"], 0)
        self.assertEqual(
            set(actor.snapshot()),
            {"mode", "offered", "processed", "windows", "stale", "observations_dropped", "cleanup_complete"},
        )

    def test_model_bytes_are_verified_before_optional_runtime_load(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "model.onnx"
            with self.assertRaisesRegex(ValueError, "unavailable"):
                SileroActivity(path)
            path.write_bytes(b"no")
            with self.assertRaisesRegex(ValueError, "unavailable"):
                SileroActivity(path)
            path.write_bytes(bytes(2327524))
            with self.assertRaisesRegex(ValueError, "hash"):
                SileroActivity(path)


class ActivityTransportTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def test_real_capture_shadow_never_proposes_or_stops_reply(self):
        with self.lab(None, activity_factory=Predictor) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            activity = self.until(ws, "speech-activity")
            self.assertEqual(activity["mode"], "shadow")
            self.assertEqual(activity["capture"], self.capture_id)
            self.assertFalse(any(e["type"] in {"interrupted", "turn", "reply"} for e in self.events))
            self.send(ws, {"type": "mic-finish"})
            self.assertTrue(self.until(ws, "transcript")["text"])
            self.assertEqual(self.store.history("owner"), [])
        self.assertTrue(lab.activity_stats["cleanup_complete"])

    def test_provider_loss_keeps_recognition_and_text_available(self):
        class Broken(Predictor):
            def probability(self, pcm):
                raise ValueError("private provider content")

        with self.lab(None, activity_factory=Broken) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            event = self.until(ws, "speech-activity-unavailable")
            self.assertEqual(set(event), {"type", "capture"})
            self.send(ws, {"type": "mic-finish"})
            self.until(ws, "transcript")
            self.send(ws, {"type": "text", "text": "hello"})
            self.until(ws, "reply")

    def test_blocked_worker_is_not_replaced_until_cleanup(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        created = []

        class Blocked(Predictor):
            def probability(self, pcm):
                entered.set()
                release.wait(2)
                return 1.0

        def factory():
            stream = Blocked()
            created.append(stream)
            return stream

        with self.lab(None, activity_factory=factory) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.assertTrue(entered.wait(1))
            for _ in range(2):
                self.send(ws, {"type": "mic-start", "auto": False})
                self.until(ws, "speech-activity-unavailable")
                self.audio(ws, bytes(3200))
                self.until(ws, "transcript")
            self.assertEqual(len(created), 1)
            release.set()
            self.assertTrue(lab.activity.done.wait(1))
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "speech-activity")
            self.assertEqual(len(created), 2)
            self.assertTrue(created[0].closed)


if __name__ == "__main__":
    unittest.main()
