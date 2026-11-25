"""The second provider can use the same authenticated local exact-review path."""

import json
import threading
import unittest
from unittest.mock import patch

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot import canvas_provider as canvas, local_review, studio_activity
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.studio_state import snapshot
import test_pilot_canvas_workflow as workflow
from test_pilot_canvas_provider import COURSE_PATH, ASSIGNMENT_PATH, course, assignment, response
from test_pilot_reasoning import Response


class CanvasStudioTests(unittest.TestCase):
    def setUp(self):
        self.fixture = workflow.CanvasPilotTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        # Studio's exact local mode has no carrier/outbox adapter.
        self.fixture.pilot.sms_adapter = None
        self.session = LocalVoiceSession(self.fixture.pilot, "owner")
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)

        # The authenticated voice path uses the cancellable local streaming
        # model transport. Replace only that transport, retaining the actual
        # ChatReasoner serialization/validation and provider HTTP adapter.
        def model_transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return self.fixture.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        transport = patch("imperium.pilot.reasoning._stream_local", side_effect=model_transport)
        transport.start()
        self.addCleanup(transport.stop)

    def plan(self, operation, arguments):
        self.fixture.reasoning.response = Response(
            {"reply": "Not completed.", "action": {"name": operation, "arguments": arguments}}
        )

    def turn(self, text):
        generation, event, token = self.session.begin(text)
        return self.session.generate(text, generation, event, token)

    def test_local_canvas_scoped_approval_read_and_rejoined_detail(self):
        fixture = self.fixture
        self.plan(canvas.COURSES, {})
        with fixture.server(
            [response(COURSE_PATH, [course(42, "Physics"), course(77, "Chemistry")])]
        ) as provider:
            result = self.turn("List my Canvas courses")
            self.assertIn("action_id", result)
            action = result["action_id"]
            self.assertIsNotNone(action, result)
            self.assertEqual(result["timing"]["planning_path"], "canvas-scoped-review")
            review = local_review.prepare(self.session, action)
            self.assertEqual(review["operation"], canvas.COURSES)
            self.assertEqual(review["arguments"], {})
            self.assertEqual(provider.requests, [])
            self.assertEqual(local_review.approve(self.session, action, review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(fixture.pilot, "owner", action))
            status = local_review.status(self.session, action)
            self.assertTrue(status["verified"], status)
            self.assertIn("Physics", status["receipt"])
            self.assertIn("Chemistry", status["receipt"])
            self.assertEqual(len(provider.requests), 1)
            self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
            self.session.close()
            other = LocalVoiceSession(fixture.pilot, "owner")
            other.local_review_enabled = True
            self.addCleanup(other.close)
            summary = snapshot(other, external_execution=True)
            self.assertEqual(summary["canvas"]["state"], "connected")
            self.assertEqual(summary["google"]["state"], "unavailable")
            self.assertTrue(next(t for t in summary["tasks"] if t["id"] == action)["details_available"])
            detail = studio_activity.detail(other, action, 0)
            self.assertTrue(detail["verified"])
            self.assertEqual(detail["result"]["provider"], "canvas")
            self.assertEqual(detail["result"], status["result"])
            self.assertTrue(detail["read_only"])
            self.assertIsNone(local_review.prepare(other, action))
            self.assertEqual(len(provider.requests), 1)
        with fixture.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0], 0)

    def test_wrong_course_and_revocation_never_dispatch(self):
        fixture = self.fixture
        self.plan(canvas.ASSIGNMENTS, {"course_id": "77"})
        bad = self.turn("List Canvas assignments for course 42")
        self.assertIsNone(bad["action_id"])
        self.assertIn("course ID", bad["text"])
        self.plan(canvas.ASSIGNMENTS, {"course_id": "42"})
        result = self.turn("List Canvas assignments for course 42")
        action = result["action_id"]
        review = local_review.prepare(self.session, action)
        self.assertEqual(review["arguments"], {"course_id": "42"})
        fixture.revoke()
        self.assertEqual(local_review.approve(self.session, action, review["digest"]), "unavailable")
        self.assertFalse(local_review.run_approved(fixture.pilot, "owner", action))
        self.assertIsNone(local_review.status(self.session, action))

    def test_authenticated_canvas_only_websocket_review_and_exact_receipt(self):
        fixture = self.fixture
        self.plan(canvas.ASSIGNMENTS, {"course_id": "42"})
        lab = BrowserVoiceLab(fixture.pilot, "owner", port=0, local_reviews=True)

        def expect(wire, kind):
            for _ in range(20):
                value = json.loads(wire.recv(timeout=8))
                if value["type"] == kind:
                    return value
            self.fail(f"Missing {kind}")

        with fixture.server(
            [
                response(COURSE_PATH, [course(42, "Physics")]),
                response(ASSIGNMENT_PATH, [assignment(52, name="Lab report")]),
            ]
        ) as provider:
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                        def send(value):
                            wire.send(json.dumps(value))

                        send({"token": lab.token, "studio_protocol": "vance-studio-v1"})
                        ready = expect(wire, "ready")
                        self.assertTrue(ready["local_review"])
                        self.assertEqual(ready["studio"]["canvas"]["state"], "connected")
                        send(
                            {
                                "type": "text",
                                "text": "List Canvas assignments for course 42",
                                "request": "a" * 24,
                            }
                        )
                        reply = expect(wire, "reply")
                        action = reply["action_id"]
                        send({"type": "local-review-prepare", "action_id": action})
                        review = expect(wire, "local-review")["review"]
                        self.assertEqual(review["arguments"], {"course_id": "42"})
                        self.assertEqual(provider.requests, [])
                        send(
                            {"type": "local-review-approve", "action_id": action, "digest": review["digest"]}
                        )
                        self.assertEqual(expect(wire, "local-review-result")["status"], "approved")
                        result = expect(wire, "local-review-result")["activity"]
                        self.assertTrue(result["verified"], result)
                        self.assertIn("Lab report", result["receipt"])
                        self.assertEqual(len(provider.requests), 2)
                        send({"type": "studio-action-detail", "action_id": action, "scope": 0})
                        detail = expect(wire, "studio-action-detail")["detail"]
                        self.assertTrue(detail["read_only"])
                        self.assertEqual(detail["result"]["operation"], canvas.ASSIGNMENTS)
                        self.assertEqual(len(provider.requests), 2)
                finally:
                    lab.idle.wait(5)
                    server.shutdown()
                    thread.join(5)
