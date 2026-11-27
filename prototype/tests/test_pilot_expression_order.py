"""Deterministic provider-neutral cue ordering, races and fail-neutral delivery.

No live provider, microphone, audio retention, model or clinical labels. The
synthetic cue maps are deliberately scripted, not actual expression inference.
"""

from dataclasses import replace
import json
import queue
import threading
import time
import unittest

from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.expression import (
    AnalysisPermit,
    CadenceAdjustment,
    ExpressionCue,
    ExpressionSidecar,
    HumeExpression,
    cadence,
)
from test_pilot_expression import Wire, SESSION

BINDING = TurnBinding("fixture-session", "fixture-input", "fixture-turn", 1)
OTHER = replace(BINDING, speaker="other-fixture-input", turn="new-turn", generation=2)
PROVIDER_SESSION = "fixture-provider-session-a"
NOW = 1000.0


def cue(
    measurement=0,
    *,
    binding=BINDING,
    provider_session=PROVIDER_SESSION,
    start=0,
    end=100,
    captured_end=NOW,
    expressions=None,
    attributes=None,
):
    return ExpressionCue(
        binding,
        provider_session,
        measurement,
        start,
        end,
        captured_end,
        {} if expressions is None else expressions,
        {} if attributes is None else attributes,
    )


class FixtureProvider:
    """Bounded no-network provider; retain no input bytes or output score logs."""

    def __init__(self):
        self.results = queue.Queue(maxsize=8)
        self.opened = threading.Event()
        self.sent = threading.Event()
        self.revoked = False
        self.closed = False
        self.authorize = lambda binding: not self.revoked
        self.revoke_failure = False

    def open(self):
        self.opened.set()

    def send(self, frame):
        self.sent.set()

    def poll(self):
        try:
            return self.results.get_nowait()
        except queue.Empty:
            return None

    def authorized(self, binding):
        return self.authorize(binding)

    def revoke(self):
        self.revoked = True
        if self.revoke_failure:
            raise RuntimeError("private-fixture-exception")

    def close(self):
        self.closed = True
        return True


class ExpressionOrderingTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.current = BINDING
        self.provider = FixtureProvider()
        self.sidecar = ExpressionSidecar(
            self.provider,
            enabled=True,
            current=lambda binding: binding == self.current,
            clock=lambda: self.now,
        )
        self.addCleanup(self.sidecar.close)

    def start(self):
        self.assertTrue(self.sidecar.start())
        self.assertTrue(self.provider.opened.wait(1))
        self.assertTrue(self.sidecar.offer(PcmFrame(BINDING, 0, self.now - 0.1, bytes(3200))))
        self.assertTrue(self.provider.sent.wait(1))

    def wait_count(self, key, count):
        deadline = time.monotonic() + 1.5
        while self.sidecar.snapshot()[key] < count and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(self.sidecar.snapshot()[key], count, self.sidecar.snapshot())

    def push(self, value, key="measurements", count=1):
        self.provider.results.put_nowait(value)
        self.wait_count(key, count)

    def test_current_session_latest_window_wins_after_duplicate_regression_and_future(self):
        self.start()
        # Newest currently reliable cue is neutral. A later arrival with a
        # newer ID but earlier window must not impose stale hesitation.
        self.push(cue(4, end=300, captured_end=NOW - 0.1))
        late = cue(5, end=200, captured_end=NOW - 0.2, expressions={"hesitation": 0.95})
        self.push(late, "cue_dropped_order", 1)
        self.push(cue(5, end=400, captured_end=NOW, expressions={"confusion": 0.99}), "cue_dropped_order", 2)
        self.push(cue(3, end=500, captured_end=NOW, expressions={"confusion": 0.99}), "cue_dropped_order", 3)
        self.push(
            cue(6, end=500, captured_end=NOW + 0.1, expressions={"confusion": 0.99}), "cue_dropped_age", 1
        )
        current = self.sidecar.take(BINDING, retain=True)
        self.assertEqual(current.measurement_id, 4)
        self.assertEqual(cadence(current, current=BINDING, now=self.now), CadenceAdjustment())
        # Same end can be refined by a strictly newer current measurement;
        # later chronological windows are not suppressed by ignored future cues.
        self.push(cue(7, end=300, captured_end=NOW - 0.1, expressions={"confusion": 0.85}), count=2)
        self.assertEqual(
            cadence(self.sidecar.take(BINDING, retain=True), current=BINDING, now=self.now).speed_factor, 0.9
        )
        self.push(cue(8, end=400, captured_end=NOW), count=3)
        self.assertEqual(
            cadence(self.sidecar.take(BINDING, retain=True), current=BINDING, now=self.now),
            CadenceAdjustment(),
        )
        self.assertEqual(self.sidecar.snapshot()["queued"], 0)

    def test_provider_session_change_retires_old_cue_and_no_reconnect(self):
        self.start()
        self.push(cue(0, expressions={"hesitation": 0.9}))
        self.assertEqual(
            cadence(self.sidecar.take(BINDING, retain=True), current=BINDING, now=self.now).extra_silence_ms,
            200,
        )
        self.provider.results.put_nowait(
            cue(1, provider_session="fixture-reconnected-b", expressions={"confusion": 0.9})
        )
        deadline = time.monotonic() + 1.5
        while self.sidecar.snapshot()["failure_code"] is None and time.monotonic() < deadline:
            time.sleep(0.005)
        state = self.sidecar.snapshot()
        self.assertEqual(state["failure_code"], "analysis-provider-session-changed")
        self.assertEqual(state["retired_by"], "unavailable")
        self.assertIsNone(self.sidecar.take(BINDING))
        self.assertFalse(self.sidecar.offer(PcmFrame(BINDING, 1600, NOW, bytes(3200))))
        self.assertFalse(self.sidecar.start())
        self.assertTrue(self.sidecar.close())
        self.assertTrue(self.provider.revoked and self.provider.closed)
        self.assertNotIn("fixture-reconnected-b", json.dumps(state))

    def test_binding_change_cannot_revive_stale_speaker_or_generation(self):
        self.start()
        self.push(cue(1, expressions={"confusion": 0.99}))
        self.current = OTHER
        # Old binding's later result (even a different provider session) is
        # simply stale, not authority over the new current input.
        self.push(
            cue(2, provider_session="retired-fixture-provider", expressions={"hesitation": 0.99}),
            "cue_dropped_binding",
            1,
        )
        self.assertIsNone(self.sidecar.take(OTHER))
        self.push(cue(3, binding=OTHER, start=100, end=200, captured_end=NOW), count=2)
        self.assertEqual(self.sidecar.take(OTHER).binding, OTHER)
        self.assertNotIn("retired-fixture-provider", json.dumps(self.sidecar.snapshot()))

    def test_take_race_never_returns_superseded_or_double_consumed_snapshot(self):
        self.start()
        self.push(cue(1, expressions={"hesitation": 0.99}))
        entered, released = threading.Event(), threading.Event()
        self.addCleanup(released.set)

        def authorized(_binding):
            entered.set()
            released.wait(1.5)
            return True

        self.provider.authorize = authorized
        result = []
        thread = threading.Thread(target=lambda: result.append(self.sidecar.take(BINDING, retain=True)))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.push(cue(2, start=100, end=200, captured_end=NOW), count=2)
        finally:
            released.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual([item.measurement_id if item else None for item in result], [2])
        self.assertEqual(self.sidecar.snapshot()["cue_superseded_at_take"], 1)
        self.assertEqual(self.sidecar.snapshot()["cue_fresh_substitution"], 1)
        self.assertEqual(self.sidecar.take(BINDING).measurement_id, 2)
        self.assertIsNone(self.sidecar.take(BINDING))

    def test_expiry_watermark_and_copied_scores_remain_private(self):
        self.start()
        value = {"confusion": 0.85}
        self.push(cue(1, expressions=value))
        value["confusion"] = 0
        value["raw-private-fixture-label"] = 0.99
        stored = self.sidecar.take(BINDING, retain=True)
        self.assertEqual(cadence(stored, current=BINDING, now=self.now).speed_factor, 0.9)
        self.assertNotIn("raw-private-fixture-label", repr(stored))
        self.now += 1.51
        self.assertIsNone(self.sidecar.take(BINDING, retain=True))
        self.push(cue(2, end=200, captured_end=NOW), "cue_dropped_age", 1)
        self.assertIsNone(self.sidecar.take(BINDING))
        # Fresh window can recover on the same authorized session; an expired
        # or discarded cue never resets measurement/window watermarks.
        self.push(cue(3, end=300, captured_end=self.now), count=2)
        self.assertEqual(self.sidecar.take(BINDING).measurement_id, 3)
        self.push(cue(2, end=400, captured_end=self.now), "cue_dropped_order", 1)
        self.assertIsNone(self.sidecar.take(BINDING))
        self.assertNotIn("confusion", json.dumps(self.sidecar.snapshot()))

    def test_malformed_generic_cue_and_authorization_failure_fail_neutral(self):
        self.start()
        self.push(cue(1, expressions={"hesitation": 0.9}))

        def failure(_binding):
            raise RuntimeError("private-fixture-auth-error")

        self.provider.authorize = failure
        self.assertIsNone(self.sidecar.take(BINDING, retain=True))
        self.assertEqual(self.sidecar.snapshot()["cue_authorization_unavailable"], 1)
        self.provider.authorize = lambda _: True
        self.provider.results.put_nowait(cue(2, end=200, expressions={"confusion": float("nan")}))
        deadline = time.monotonic() + 1.5
        while self.sidecar.snapshot()["failure_code"] is None and time.monotonic() < deadline:
            time.sleep(0.005)
        state = self.sidecar.snapshot()
        self.assertEqual(state["failure_code"], "analysis-invalid-provider-cue")
        self.assertIsNone(self.sidecar.take(BINDING))
        self.assertNotIn("private-fixture", json.dumps(state))
        self.assertTrue(self.sidecar.close())

    def test_binding_change_inside_authorization_check_stays_neutral(self):
        self.start()
        self.push(cue(1, expressions={"hesitation": 0.9}))

        def change(_binding):
            self.current = OTHER
            return True

        self.provider.authorize = change
        self.assertIsNone(self.sidecar.take(BINDING, retain=True))
        self.assertIsNone(self.sidecar.take(OTHER))

    def test_revoke_failure_reports_unverified_cleanup_and_discards_cue(self):
        self.start()
        self.push(cue(1, expressions={"hesitation": 0.9}))
        self.provider.revoke_failure = True
        self.sidecar.invalidate()
        self.assertFalse(self.sidecar.close())
        self.assertFalse(self.sidecar.snapshot()["cleanup_complete"])
        self.assertEqual(self.sidecar.snapshot()["queued"], 0)
        self.assertIsNone(self.sidecar.take(BINDING))
        self.assertNotIn("private-fixture", json.dumps(self.sidecar.snapshot()))

    def test_paired_scripted_decisions_fresh_lag_overlap_and_explicit_override(self):
        # Real Hume parser envelopes (synthetic Wire, zero PCM) with exact
        # capture window positions; compare current delivery with cue-free
        # baseline. No speech synthesis or subjective rating is implied.
        wire = Wire()
        provider = HumeExpression(
            wire, AnalysisPermit(BINDING.session, expires_at=NOW + 60, fixture=True), clock=lambda: self.now
        )
        self.addCleanup(provider.close)
        provider.open()
        for index in range(3):
            self.now = NOW + index * 0.1
            provider.send(PcmFrame(BINDING, index * 1600, self.now, bytes(3200)))
        self.now = NOW + 0.3
        sidecar = ExpressionSidecar(
            provider, enabled=True, current=lambda binding: binding == BINDING, clock=lambda: self.now
        )
        self.addCleanup(sidecar.close)
        scenarios = (
            (0, 200, {"hesitation": 0.9}, {}, 200, 1.0),
            (1, 100, {"confusion": 0.99}, {}, 200, 1.0),  # newer ID, older window ignored
            (2, 300, {"confusion": 0.9}, {"multiple speakers": 0.9}, 0, 1.0),
            (3, 300, {"confusion": 0.9}, {}, 0, 0.9),
        )
        for identifier, end, expressions, attributes, silence, speed in scenarios:
            with self.subTest(identifier=identifier):
                wire.result(
                    start=0,
                    end=end,
                    measurement=identifier,
                    expressions=[{"name": key, "probability": value} for key, value in expressions.items()],
                    voice_attributes=[
                        {"name": key, "probability": value} for key, value in attributes.items()
                    ],
                )
                sidecar._publish_cue(provider.poll())
                selected = sidecar.take(BINDING, retain=True)
                baseline = cadence(None, current=BINDING, now=self.now)
                delivered = cadence(selected, current=BINDING, now=self.now)
                self.assertEqual(baseline, CadenceAdjustment())
                self.assertEqual((delivered.extra_silence_ms, delivered.speed_factor), (silence, speed))
                self.assertEqual(cadence(selected, current=BINDING, now=self.now, explicit=True), baseline)
        self.assertEqual(sidecar.snapshot()["cue_dropped_order"], 1)
        # Slow reasoning consumes no additional cue time. An expired cue
        # matches baseline even if the provider is subsequently unavailable.
        self.now += 1.6
        self.assertEqual(cadence(sidecar.take(BINDING), current=BINDING, now=self.now), CadenceAdjustment())
        wire.events.append('{"type":"error","code":"rate_limit"}')
        with self.assertRaises(Exception):
            provider.poll()
        self.assertIsNone(sidecar.take(BINDING))
        self.assertEqual(cadence(None, current=BINDING, now=self.now), CadenceAdjustment())
        self.assertEqual(provider.provider_session, SESSION)


if __name__ == "__main__":
    unittest.main()
