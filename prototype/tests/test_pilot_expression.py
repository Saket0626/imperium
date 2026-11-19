"""Synthetic audio/protocol/failure fixtures; no Hume credential or real audio."""

from collections import deque
from dataclasses import asdict, replace
from importlib.util import find_spec
import json
import struct
import threading
import time
import unittest
from unittest.mock import patch
import warnings

from imperium.pilot.audio import Mulaw16k, PcmFrame, PhoneMulawFrames, TurnBinding, decode_mulaw
from imperium.pilot.profiles import parse_preference_command
from imperium.pilot.expression import (
    AnalysisPermit,
    AnalysisUnavailable,
    CadenceAdjustment,
    ExpressionCue,
    ENDPOINT,
    ExpressionSidecar,
    HumeExpression,
    HumeSocket,
    cadence,
)


SESSION = "01926f3a-5b1c-7d2e-8f40-3a9b7c1d2e5f"
AUDIO = {"type": "audio/pcm", "encoding": "s16le", "sample_rate": 16000, "channels": 1}
BINDING = TurnBinding("local-session", "owner", "turn-1", 1)


class Wire:
    network = False

    def __init__(self, session=SESSION):
        self.events = deque(
            [
                json.dumps({"type": "session.created", "session_id": session}),
                json.dumps({"type": "session.updated", "audio": AUDIO, "measurement_timer_ms": 3000}),
            ]
        )
        self.sent, self.opens, self.closed = [], 0, False

    def open(self):
        self.opens += 1

    def send(self, value):
        self.sent.append(value)

    def receive(self, timeout):
        return self.events.popleft() if self.events else None

    def close(self):
        self.closed = True

    def result(self, *, start=0, end=100, measurement=0, **changes):
        self.events.append(
            json.dumps(
                {
                    "type": "measurement.result",
                    "measurement_id": measurement,
                    "utterance_id": 0,
                    "audio_start_ms": start,
                    "audio_end_ms": end,
                    "trigger": "interval",
                    "expressions": [{"name": "confusion", "probability": 0.85}],
                    "voice_attributes": [{"name": "quiet", "probability": 0.9}],
                    **changes,
                }
            )
        )


class AudioTests(unittest.TestCase):
    def test_g711_reference_values_and_both_zero_codes(self):
        self.assertEqual(decode_mulaw(bytes([255, 127, 128, 0, 254])), [0, 0, 32124, -32124, 8])
        # Independent native codec oracle where available; production doesn't
        # depend on audioop, which was removed in Python 3.13.
        if find_spec("audioop"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                import audioop
            reference = struct.unpack("=256h", audioop.ulaw2lin(bytes(range(256)), 2))
            self.assertEqual(decode_mulaw(bytes(range(256))), list(reference))

    def test_resampling_preserves_sample_positions_and_is_chunk_invariant(self):
        data = bytes(range(256)) * 3
        whole = Mulaw16k()
        expected = whole.feed(data, source_start=0) + whole.flush()
        chunked, actual, position = Mulaw16k(), bytearray(), 0
        for size in [1, 7, 23, 1, 99, 200, 2, 435]:
            actual.extend(chunked.feed(data[position : position + size], source_start=position))
            position += size
        actual.extend(chunked.flush())
        self.assertEqual(bytes(actual), expected)
        self.assertEqual(chunked.output_samples, len(data) * 2)
        samples = struct.unpack("<" + "h" * (len(expected) // 2), expected)
        self.assertEqual(list(samples[::2]), decode_mulaw(data))
        self.assertEqual(samples[1], (samples[0] + samples[2]) // 2)
        self.assertEqual(chunked.flush(), b"")

    def test_audio_gap_or_malformed_pcm_cannot_silently_shift_alignment(self):
        decoder = Mulaw16k()
        decoder.feed(b"\xff", source_start=0)
        with self.assertRaises(ValueError):
            decoder.feed(b"\xff", source_start=2)
        self.assertEqual(decoder.input_samples, 1)
        for changes in ({"pcm": b"x"}, {"pcm": b""}, {"start_sample": -1}, {"captured_at": float("nan")}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                PcmFrame(
                    **({"binding": BINDING, "start_sample": 0, "captured_at": 1.0, "pcm": b"\0\0"} | changes)
                )
        self.assertNotIn("pcm=", repr(PcmFrame(BINDING, 0, 1.0, b"\1\2")))


class ExpressionTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.wire = Wire()
        self.permit = AnalysisPermit(BINDING.session, expires_at=1100.0, fixture=True)
        self.provider = HumeExpression(self.wire, self.permit, clock=lambda: self.now)
        self.addCleanup(self.provider.close)

    def frame(self, index=0, binding=BINDING):
        return PcmFrame(binding, index * 1600, 1000.0 + index * 0.1, b"\0\0" * 1600)

    def send(self, count=1, binding=BINDING):
        for i in range(count):
            self.now = 1000.0 + i * 0.1
            self.provider.send(self.frame(i, binding))
        self.now = 1000.0 + count * 0.1

    def fresh(self):
        self.provider.close()
        self.now = 1000.0
        self.wire = Wire()
        self.permit = AnalysisPermit(BINDING.session, expires_at=1100.0, fixture=True)
        self.provider = HumeExpression(self.wire, self.permit, clock=lambda: self.now)
        self.addCleanup(self.provider.close)
        self.provider.open()

    def test_disabled_preference_opens_nothing_and_fixture_permit_cannot_open_network(self):
        sidecar = ExpressionSidecar(self.provider, enabled=False)
        sidecar.start()
        self.assertFalse(sidecar.offer(self.frame()))
        self.assertEqual(self.wire.opens, 0)
        self.wire.network = True
        with self.assertRaisesRegex(AnalysisUnavailable, "live-gates-unverified"):
            self.provider.open()
        self.assertEqual(self.wire.opens, 0)

    def test_each_live_proof_is_separate_and_permit_is_single_use(self):
        self.wire.network = True
        proofs = dict(
            consent_id="manual-consent",
            access_verified=True,
            zero_cost_verified=True,
            retention_verified=True,
        )
        far_future = HumeExpression(
            self.wire,
            AnalysisPermit(BINDING.session, expires_at=1800000000.0, **proofs),
            clock=lambda: self.now,
        )
        with self.assertRaisesRegex(AnalysisUnavailable, "permit-unavailable"):
            far_future.open()
        for missing in proofs:
            values = proofs | {missing: None if missing == "consent_id" else False}
            provider = HumeExpression(
                self.wire,
                AnalysisPermit(BINDING.session, expires_at=1100.0, **values),
                clock=lambda: self.now,
            )
            with self.subTest(missing=missing), self.assertRaises(AnalysisUnavailable):
                provider.open()
        self.assertEqual(self.wire.opens, 0)
        provider = HumeExpression(
            self.wire, AnalysisPermit(BINDING.session, expires_at=1100.0, **proofs), clock=lambda: self.now
        )
        provider.open()
        with self.assertRaisesRegex(AnalysisUnavailable, "permit-unavailable"):
            provider.open()
        self.assertEqual(self.wire.opens, 1)
        provider.close()

    def test_protocol_binary_media_cue_binding_and_safe_adjustment(self):
        self.provider.open()
        self.assertEqual(
            json.loads(self.wire.sent[0]),
            {"type": "session.update", "audio": AUDIO, "measurement_timer_ms": 3000},
        )
        self.send(4)
        self.wire.result(start=0, end=300, future_field="ignored")
        cue = self.provider.poll()
        self.assertEqual(cue.binding, BINDING)
        self.assertEqual(cue.provider_session, SESSION)
        self.assertAlmostEqual(cue.captured_end_at, 1000.3)
        adjustment = cadence(cue, current=BINDING, now=self.now)
        self.assertEqual(
            asdict(adjustment),
            {"extra_silence_ms": 0, "speed_factor": 0.9, "simplify": True, "neutral_check_in": True},
        )
        self.assertNotIn("confusion", repr(cue))
        self.assertTrue(all(type(v) is bytes for v in self.wire.sent[1:]))
        self.assertEqual(
            cadence(cue, current=BINDING, now=self.now, explicit="talk faster"), CadenceAdjustment()
        )
        self.assertEqual(
            cadence(cue, current=replace(BINDING, generation=2), now=self.now), CadenceAdjustment()
        )
        self.assertEqual(cadence(cue, current=BINDING, now=1002.0), CadenceAdjustment())

    def test_recording_quality_flags_keep_cadence_neutral(self):
        self.provider.open()
        self.send(4)
        for measurement, attribute in enumerate(
            ("multiple speakers", "in a crowd", "background noise", "unintelligible")
        ):
            with self.subTest(attribute=attribute):
                self.wire.result(
                    end=400,
                    measurement=measurement,
                    expressions=[
                        {"name": "confusion", "probability": 0.95},
                        {"name": "hesitation", "probability": 0.9},
                    ],
                    voice_attributes=[{"name": attribute, "probability": 0.9}],
                )
                cue = self.provider.poll()
                self.assertEqual(cadence(cue, current=BINDING, now=self.now), CadenceAdjustment())

    def test_provider_window_cannot_exceed_ten_seconds(self):
        self.permit = AnalysisPermit(BINDING.session, expires_at=1100.0, max_audio_ms=20000, fixture=True)
        self.provider = HumeExpression(self.wire, self.permit, clock=lambda: self.now)
        self.addCleanup(self.provider.close)
        self.provider.open()
        self.send(105)
        self.wire.result(start=500, end=10500)
        self.assertEqual(self.provider.poll().start_ms, 500)
        self.wire.result(start=499, end=10500, measurement=1)
        with self.assertRaisesRegex(AnalysisUnavailable, "analysis-invalid-measurement"):
            self.provider.poll()

    def test_actual_phone_boundary_preserves_provider_window_alignment(self):
        self.provider.open()
        stream = PhoneMulawFrames(BINDING, 1000.0)
        data = bytes(range(160)) * 3
        frames = []
        for i in range(3):
            self.now = 1000.0 + (i + 1) * 0.02
            frame = stream.feed(data[i * 160 : (i + 1) * 160], source_start=i * 160)
            frames.append(frame)
            self.provider.send(frame)
        tail = stream.flush()
        self.provider.send(tail)
        frames.append(tail)
        pcm = b"".join(f.pcm for f in frames)
        decoder = Mulaw16k()
        self.assertEqual(pcm, decoder.feed(data, source_start=0) + decoder.flush())
        self.assertEqual(len(pcm), 480 * 4)
        self.wire.result(start=0, end=60)
        cue = self.provider.poll()
        self.assertAlmostEqual(cue.captured_end_at, 1000.06)
        self.assertEqual(cue.binding, BINDING)

    def test_current_opt_out_discards_queued_audio_before_provider_sends(self):
        entered, release, settled = threading.Event(), threading.Event(), threading.Event()
        original = self.wire.open
        original_close = self.wire.close

        def blocked():
            entered.set()
            release.wait(2)
            original()

        self.wire.open = blocked

        def closed():
            original_close()
            settled.set()

        self.wire.close = closed
        prefs = parse_preference_command("voice analysis on", {})["preferences"]
        sidecar = ExpressionSidecar.from_preferences(
            lambda: prefs, self.provider, current=lambda _: True, clock=lambda: self.now
        )
        self.addCleanup(lambda: (release.set(), sidecar.close()))
        sidecar.start()
        self.assertTrue(entered.wait(1))
        self.assertTrue(sidecar.offer(self.frame()))
        prefs = parse_preference_command("voice analysis off", prefs)["preferences"]
        release.set()
        self.assertTrue(settled.wait(1))
        self.assertIn(sidecar.snapshot()["status"], {"disabled", "unavailable"})
        self.assertFalse(any(type(v) is bytes for v in self.wire.sent))
        self.assertIsNone(sidecar.take(BINDING))

    def test_offering_pcm_never_reads_the_current_policy_on_the_producer(self):
        opening, release, revoked = threading.Event(), threading.Event(), threading.Event()
        rechecked = threading.Event()
        producer = threading.get_ident()
        open_wire = self.wire.open

        def blocked_open():
            opening.set()
            release.wait(2)
            open_wire()

        def policy():
            if threading.get_ident() == producer:
                raise AssertionError("PCM producer performed a policy read")
            if revoked.is_set():
                rechecked.set()
                return False
            return True

        self.wire.open = blocked_open
        sidecar = ExpressionSidecar(
            self.provider,
            enabled=True,
            current=lambda binding: binding == BINDING,
            clock=lambda: self.now,
            settings_current=policy,
        )
        worker = threading.Thread(target=sidecar.start)
        worker.start()
        try:
            self.assertTrue(opening.wait(1))
            self.assertTrue(sidecar.offer(self.frame()))
            revoked.set()
            release.set()
            self.assertTrue(rechecked.wait(1))
        finally:
            release.set()
            worker.join(2)
            self.assertTrue(sidecar.close())
        self.assertFalse(any(type(value) is bytes for value in self.wire.sent))
        self.assertEqual(sidecar.snapshot()["queued"], 0)

    def test_revocation_before_start_prevents_an_unserviced_media_queue(self):
        sidecar = ExpressionSidecar(
            self.provider,
            enabled=True,
            current=lambda _: True,
            clock=lambda: self.now,
            settings_current=lambda: False,
        )
        self.assertFalse(sidecar.start())
        self.assertFalse(sidecar.offer(self.frame()))
        self.assertEqual(sidecar.snapshot()["retired_by"], "disabled")
        self.assertEqual(sidecar.snapshot()["queued"], 0)
        self.assertEqual(self.wire.opens, 0)

    def test_worker_capacity_is_bounded_even_when_provider_is_stuck(self):
        release = threading.Event()
        sides = []
        self.addCleanup(lambda: (release.set(), [s.close() for s in sides]))
        for index in range(3):
            wire = Wire()
            entered = threading.Event()

            def blocked(entered=entered):
                entered.set()
                release.wait(2)

            wire.open = blocked
            provider = HumeExpression(
                wire, AnalysisPermit(BINDING.session, expires_at=1100.0, fixture=True), clock=lambda: self.now
            )
            side = ExpressionSidecar(provider, enabled=True, current=lambda _: True, clock=lambda: self.now)
            sides.append(side)
            if index < 2:
                self.assertTrue(side.start())
                self.assertTrue(entered.wait(1))
            else:
                self.assertFalse(side.start())
                self.assertEqual(side.snapshot()["status"], "capacity")
                self.assertFalse(entered.is_set())
        self.assertFalse(sides[0].close(timeout=0))
        self.assertFalse(sides[0].snapshot()["cleanup_complete"])
        release.set()
        self.assertTrue(all(side.close() for side in sides))

    def test_duplicate_out_of_order_mixed_turn_and_speaker_windows_are_dropped(self):
        self.provider.open()
        self.send(2)
        self.wire.result(measurement=2)
        self.assertIsNotNone(self.provider.poll())
        for measurement in (2, 1):
            self.wire.result(measurement=measurement)
            self.assertIsNone(self.provider.poll())
        other = replace(BINDING, speaker="other", turn="turn-2", generation=2)
        self.provider.send(PcmFrame(other, 3200, 1000.2, b"\0\0" * 1600))
        self.wire.result(start=100, end=300, measurement=3)
        self.assertIsNone(self.provider.poll())
        self.wire.result(start=200, end=300, measurement=4)
        self.assertEqual(self.provider.poll().binding, other)

    def test_expired_revoked_or_wrong_session_cannot_send_more_audio(self):
        self.provider.open()
        before = len(self.wire.sent)
        with self.assertRaises(AnalysisUnavailable):
            self.provider.send(self.frame(binding=replace(BINDING, session="another-session")))
        self.assertEqual(len(self.wire.sent), before)
        self.now = 1100.0
        with self.assertRaises(AnalysisUnavailable):
            self.provider.send(self.frame())
        with self.assertRaises(AnalysisUnavailable):
            self.provider.poll()
        self.assertEqual(len(self.wire.sent), before)

    def test_gap_stale_frame_and_media_cap_are_fail_closed(self):
        self.provider.open()
        self.send()
        with self.assertRaisesRegex(AnalysisUnavailable, "audio-gap"):
            self.provider.send(replace(self.frame(1), start_sample=99999))
        self.fresh()
        self.now = 1002.0
        with self.assertRaisesRegex(AnalysisUnavailable, "stale"):
            self.provider.send(self.frame(1))
        self.fresh()
        self.send(100)
        before = len(self.wire.sent)
        with self.assertRaisesRegex(AnalysisUnavailable, "media-cap"):
            self.provider.send(self.frame(100))
        self.assertEqual(len(self.wire.sent), before)
        self.assertTrue(self.wire.closed)

    def test_throttling_does_not_replay_frames_or_preserve_a_shifted_clock(self):
        self.provider.open()
        self.send()
        sent = list(self.wire.sent)
        self.wire.events.append('{"type":"error","code":"rate_limited","retryable":true}')
        with self.assertRaisesRegex(AnalysisUnavailable, "session-lost"):
            self.provider.poll()
        self.assertEqual(self.wire.sent, sent)

        with self.assertRaises(AnalysisUnavailable):
            self.provider.send(self.frame(1))
        self.assertEqual(self.wire.sent, sent)

    def test_malformed_results_fail_without_exposing_provider_content(self):
        for changes in (
            {"audio_end_ms": 999999},
            {"measurement_id": True},
            {"expressions": [{"name": "x", "probability": 1.5}]},
            {"voice_attributes": []},
        ):
            self.fresh()
            self.send()
            self.wire.result(**changes)
            if changes == {"voice_attributes": []}:
                # Unknown/empty score arrays are legitimate, not an inferred state.
                self.assertIsNotNone(self.provider.poll())
            else:
                with self.subTest(changes=changes), self.assertRaises(AnalysisUnavailable) as error:
                    self.provider.poll()
                self.assertEqual(str(error.exception), "analysis-invalid-measurement")
                self.assertTrue(self.wire.closed)
        self.fresh()
        self.send()
        self.wire.events.append('{"type":"measurement.result","type":"private-secret"}')
        with self.assertRaises(AnalysisUnavailable) as error:
            self.provider.poll()
        self.assertNotIn("private-secret", str(error.exception))

    def test_pacing_unknown_scores_and_fresh_provider_identity(self):
        self.provider.open()
        self.provider.send(self.frame())
        with self.assertRaisesRegex(AnalysisUnavailable, "faster-than-realtime"):
            self.provider.send(self.frame(1))
        self.fresh()
        self.send()
        self.wire.result(
            expressions=[{"name": "new-provider-label", "probability": 0.99}], voice_attributes=[]
        )
        cue = self.provider.poll()
        self.assertEqual(cadence(cue, current=BINDING, now=self.now), CadenceAdjustment())
        self.provider.close()
        next_wire = Wire("01926f3a-5b1c-7d2e-8f40-3a9b7c1d2e60")
        next_provider = HumeExpression(
            next_wire,
            AnalysisPermit(BINDING.session, expires_at=1100.0, fixture=True),
            clock=lambda: self.now,
        )
        next_provider.open()
        self.addCleanup(next_provider.close)
        newer = replace(BINDING, generation=2)
        next_provider.send(PcmFrame(newer, 1600, self.now, b"\0\0" * 1600))
        next_wire.result()
        next_cue = next_provider.poll()
        self.assertNotEqual(cue.provider_session, next_cue.provider_session)
        self.assertEqual(next_cue.measurement_id, 0)
        self.assertEqual(cadence(cue, current=newer, now=self.now), CadenceAdjustment())

    def test_sidecar_backpressure_and_stalled_provider_never_block_voice_producer(self):
        started, release = threading.Event(), threading.Event()
        base_open = self.wire.open

        def slow_open():
            started.set()
            release.wait(3)
            base_open()

        self.wire.open = slow_open
        sidecar = ExpressionSidecar(
            self.provider, enabled=True, current=lambda _: True, clock=lambda: self.now, capacity=2
        )
        self.addCleanup(lambda: (release.set(), sidecar.close()))
        sidecar.start()
        self.assertTrue(started.wait(1))
        began = time.monotonic()
        self.assertTrue(sidecar.offer(self.frame()))
        self.assertTrue(sidecar.offer(self.frame(1)))
        self.assertFalse(sidecar.offer(self.frame(2)))
        self.assertLess(time.monotonic() - began, 0.1)
        self.assertEqual(sidecar.snapshot()["status"], "backpressure")
        self.assertEqual(sidecar.snapshot()["queued"], 0)
        release.set()
        self.assertTrue(sidecar.close())
        self.assertEqual(sidecar.snapshot()["retired_by"], "backpressure")
        self.assertFalse(any(type(v) is bytes for v in self.wire.sent))
        self.assertNotIn("expressions", json.dumps(sidecar.snapshot()))

    def test_invalidated_sidecar_cannot_retain_an_offer_that_was_already_in_progress(self):
        checked, release = threading.Event(), threading.Event()
        received = []

        def current(_binding):
            checked.set()
            release.wait(2)
            return True

        sidecar = ExpressionSidecar(self.provider, enabled=True, current=current, clock=lambda: self.now)
        producer = threading.Thread(target=lambda: received.append(sidecar.offer(self.frame())))
        producer.start()
        try:
            self.assertTrue(checked.wait(1))
            sidecar.invalidate()
        finally:
            release.set()
            producer.join(3)
        self.addCleanup(sidecar.close)
        self.assertEqual(received, [False])
        self.assertEqual(sidecar.snapshot()["queued"], 0)

    def test_provider_result_returned_after_invalidation_is_discarded(self):
        entered, release = threading.Event(), threading.Event()
        cue = ExpressionCue(BINDING, SESSION, 0, 0, 100, self.now, {"hesitation": 0.9}, {})

        def late_poll():
            entered.set()
            release.wait(2)
            return cue

        sidecar = ExpressionSidecar(
            self.provider, enabled=True, current=lambda _: True, clock=lambda: self.now
        )
        with patch.object(self.provider, "poll", side_effect=late_poll):
            self.assertTrue(sidecar.start())
            try:
                self.assertTrue(entered.wait(1))
                sidecar.invalidate()
            finally:
                release.set()
                self.assertTrue(sidecar.close())
        self.assertEqual(sidecar.snapshot()["measurements"], 0)
        self.assertIsNone(sidecar.take(BINDING))

    def test_sidecar_pacing_accounts_for_send_time_and_scheduler_jitter(self):
        dispatched = []
        finished = threading.Event()
        send = self.wire.send

        def delayed_send(value):
            if isinstance(value, bytes):
                dispatched.append(self.now)
                # The fourth frame experiences an extended transport stall.
                self.now += 0.18 if len(dispatched) == 4 else 0.03
            send(value)
            if len(dispatched) == 8:
                finished.set()

        def delayed_wakeup(seconds):
            if seconds > 0:
                self.now += seconds + 0.01
            return False

        sidecar = ExpressionSidecar(
            self.provider, enabled=True, current=lambda _: True, clock=lambda: self.now
        )
        self.addCleanup(sidecar.close)
        for index in range(8):
            self.assertTrue(sidecar.offer(replace(self.frame(index), captured_at=999.55 + index * 0.1)))
        with (
            patch.object(self.wire, "send", side_effect=delayed_send),
            patch.object(sidecar._stop, "wait", side_effect=delayed_wakeup),
        ):
            self.assertTrue(sidecar.start())
            try:
                self.assertTrue(finished.wait(1), sidecar.snapshot())
            finally:
                self.assertTrue(sidecar.close())

        gaps = [round(after - before, 3) for before, after in zip(dispatched, dispatched[1:])]
        self.assertEqual(gaps, [0.11, 0.1, 0.1, 0.18, 0.11, 0.1, 0.1])

    def test_cancelled_cue_poll_does_not_report_permit_loss(self):
        entered, release = threading.Event(), threading.Event()
        poll = self.provider.poll

        def poll_during_retirement():
            entered.set()
            release.wait(2)
            return poll()

        sidecar = ExpressionSidecar(
            self.provider, enabled=True, current=lambda _: True, clock=lambda: self.now
        )
        with patch.object(self.provider, "poll", side_effect=poll_during_retirement):
            self.assertTrue(sidecar.start())
            try:
                self.assertTrue(entered.wait(1))
                sidecar.invalidate()
            finally:
                release.set()
                self.assertTrue(sidecar.close())
        self.assertIsNone(sidecar.snapshot()["failure_code"])

    @unittest.skipUnless(find_spec("websockets"), "optional expression transport dependency")
    def test_actual_loopback_websocket_handshake_and_binary_frames(self):
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        received = []
        finished = threading.Event()

        def handler(socket):
            try:
                socket.send(json.dumps({"type": "session.created", "session_id": SESSION}))
                received.append(json.loads(socket.recv()))
                socket.send(
                    json.dumps({"type": "session.updated", "audio": AUDIO, "measurement_timer_ms": 3000})
                )
                received.append(socket.recv())
                socket.send(
                    json.dumps(
                        {
                            "type": "measurement.result",
                            "measurement_id": 0,
                            "utterance_id": 0,
                            "audio_start_ms": 0,
                            "audio_end_ms": 100,
                            "trigger": "speech_ended",
                            "expressions": [],
                            "voice_attributes": [],
                        }
                    )
                )
                received.append(json.loads(socket.recv()))
                socket.send(
                    json.dumps({"type": "session.closed", "session_id": SESSION, "reason": "client_request"})
                )
            finally:
                finished.set()

        with serve(handler, "127.0.0.1", 0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.socket.getsockname()[1]

            def fixture_connect(uri, **kwargs):
                self.assertEqual(uri, ENDPOINT)
                self.assertEqual(kwargs["additional_headers"], {"X-Hume-Api-Key": "synthetic-key"})
                self.assertIsNone(kwargs["proxy"])
                self.assertEqual(kwargs["max_size"], 65536)
                return connect(f"ws://127.0.0.1:{port}", **kwargs)

            socket = HumeSocket("synthetic-key")
            permit = AnalysisPermit(
                BINDING.session,
                expires_at=1100.0,
                consent_id="synthetic-consent",
                access_verified=True,
                zero_cost_verified=True,
                retention_verified=True,
            )
            provider = HumeExpression(socket, permit, clock=lambda: self.now)
            with patch("websockets.sync.client.connect", side_effect=fixture_connect):
                provider.open()
                provider.send(self.frame())
                deadline = time.monotonic() + 2
                cue = None
                while cue is None and time.monotonic() < deadline:
                    cue = provider.poll()
                    if cue is None:
                        finished.wait(0.01)
                self.assertIsNotNone(cue)
                provider.close()
            self.assertTrue(finished.wait(1))
            server.shutdown()
            thread.join(1)
        self.assertEqual(received[0]["type"], "session.update")
        self.assertEqual(received[1], self.frame().pcm)
        self.assertEqual(received[2], {"type": "session.close"})


if __name__ == "__main__":
    unittest.main()
