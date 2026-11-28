"""One-use public-coordinate review, actual disposable HTTP and cancellation."""

import json
import threading
import unittest

from imperium.pilot import nws_public_provider as nws
from imperium.pilot.studio_nws_public import CONFIRM, PREVIEW, RETIRE, RESULT, PublicForecastPanel
from test_pilot_nws_public_provider import ARGS, GRID, POINT, UA
import test_pilot_nws_public_provider as forecast_fixture


class StudioPublicForecastTests(unittest.TestCase):
    def setUp(self):
        self.fixture = forecast_fixture.ForecastFixture()
        self.fixture.setUp()
        self.scope = 2
        self.generation = 7
        self.active = True
        self.frames = []
        self.done = threading.Event()
        self.panel = PublicForecastPanel(
            "a" * 32,
            UA,
            nws.NwsRateGate(),
            lambda scope, generation: self.active and (scope, generation) == (self.scope, self.generation),
            self.publish,
        )
        self.addCleanup(self.panel.close)

    def publish(self, panel, review, frame, audit):
        if panel.current(review):
            self.frames.append((frame, audit))
        self.done.set()

    def preview(self, args=None, request="b" * 24):
        return self.panel.preview(
            {
                "type": PREVIEW,
                "request": request,
                "scope": 2,
                "generation": 7,
                "args": dict(ARGS if args is None else args),
            }
        )

    def confirm_frame(self, preview, **overrides):
        return {
            "type": CONFIRM,
            "request": "c" * 24,
            "scope": 2,
            "generation": 7,
            "preview_request": preview["request"],
            "review_id": preview["review"]["review_id"],
            "args": dict(preview["review"]["args"]),
            "public_location_reviewed": True,
            **overrides,
        }

    def test_actual_two_fixed_gets_after_exact_confirm_and_generic_audit(self):
        h = self.fixture
        with h.server(h.row(h.points), h.row(h.forecast)):
            pre = self.preview()
            self.assertEqual(pre["review"]["args"], ARGS)
            self.assertFalse(h.calls)
            frame = self.confirm_frame(pre)
            self.assertIsNone(self.panel.confirm(frame))
            self.assertTrue(self.done.wait(3))
            self.assertEqual(len(self.frames), 1)
            result, audit = self.frames[0]
            self.assertEqual(result["type"], RESULT)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["request"], frame["request"])
            self.assertEqual(result["review_id"], frame["review_id"])
            self.assertEqual(result["view"]["latitude"], ARGS["latitude"])
            self.assertEqual(result["view"]["forecast"]["returned_periods"], 2)
            self.assertTrue(0 < result["display_ms"] <= 60000)
            self.assertEqual(
                set(audit),
                {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"},
            )
            self.assertNotIn(ARGS["latitude"], json.dumps(audit))
            self.assertEqual(self.panel.confirm(frame)["status"], "unavailable")
            self.assertEqual([call[0] for call in h.calls], [POINT, GRID])

    def test_preview_only_and_invalid_or_changed_exact_ack_never_dispatch(self):
        h = self.fixture
        pre = self.preview()
        self.assertIsNone(self.panel.confirm(self.confirm_frame(pre, public_location_reviewed=False)))
        self.assertEqual(
            self.panel.confirm(self.confirm_frame(pre, args=dict(ARGS, periods=True)))["status"],
            "unavailable",
        )
        self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
        invalid = self.preview(dict(ARGS, latitude="39.74565"))
        self.assertIsNone(invalid["review"])
        pre = self.preview()
        self.assertEqual(self.panel.confirm(self.confirm_frame(pre, generation=8))["status"], "unavailable")
        self.generation = 8
        self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
        self.assertFalse(h.calls)
        self.assertFalse(self.frames)

    def test_retire_during_first_get_stops_second_request_and_no_publication(self):
        h = self.fixture
        entered, release = threading.Event(), threading.Event()

        def pause():
            entered.set()
            release.wait(3)

        with h.server(h.row(h.points, callback=pause), h.row(h.forecast)):
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            try:
                self.assertTrue(entered.wait(2))
                self.panel.retire(
                    {"type": RETIRE, "scope": 2, "generation": 7, "preview_request": pre["request"]}
                )
            finally:
                release.set()
            self.assertTrue(self.panel.close(timeout=3))
            self.assertEqual([call[0] for call in h.calls], [POINT])
            self.assertFalse(self.frames)

    def test_throttle_and_expired_review_no_retry(self):
        h = self.fixture
        with h.server(h.row({}, status=429, headers={"Retry-After": "120"})):
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            self.assertTrue(self.done.wait(3))
            result, audit = self.frames[0]
            self.assertEqual(
                (result["status"], result["view"], result["display_ms"], audit), ("throttled", None, 0, None)
            )
            self.assertEqual(len(h.calls), 1)
        mono = [1.0]
        with_event = PublicForecastPanel(
            "a" * 32, UA, nws.NwsRateGate(), lambda *_: True, self.publish, monotonic=lambda: mono[0]
        )
        self.addCleanup(with_event.close)
        pre = with_event.preview(
            {"type": PREVIEW, "request": "b" * 24, "scope": 2, "generation": 7, "args": ARGS}
        )
        mono[0] += 121
        self.assertEqual(with_event.confirm(self.confirm_frame(pre))["status"], "unavailable")
        self.assertEqual(len(h.calls), 1)


if __name__ == "__main__":
    unittest.main()
