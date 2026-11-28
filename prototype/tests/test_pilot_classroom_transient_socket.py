"""Authenticated local socket: exact reviewed transient result, never a saved reply."""

from contextlib import contextmanager
import json
import threading
import time
import unittest
from unittest.mock import patch

from websockets.exceptions import ConnectionClosedOK
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.transient_read import TransientReadSlot
import test_pilot_classroom_transient_workflow as workflow
import test_pilot_google_classroom_provider as fixture


@contextmanager
def room(pilot):
    lab = BrowserVoiceLab(pilot, "owner", port=0, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            if lab.local_review_worker:
                lab.local_review_worker.join(5)
            server.shutdown()
            thread.join(3)


class ClassroomTransientSocketTests(unittest.TestCase):
    def setUp(self):
        self.case = workflow.ClassroomTransientWorkflowTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.f.pilot.sms_adapter = None

    def send(self, wire, **frame):
        wire.send(json.dumps(frame))

    def get(self, wire, kind, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                frame = json.loads(wire.recv(timeout=min(2, max(0.01, deadline - time.monotonic()))))
            except TimeoutError:
                continue
            if frame["type"] == kind:
                return frame
        self.fail(f"No {kind} frame")

    def review(self, lab, wire, http):
        self.send(wire, token=lab.token, studio_protocol="vance-studio-v1")
        self.get(wire, "ready")
        self.send(wire, type="text", text=workflow.EXACT, request="1" * 24)
        turn = self.get(wire, "turn")
        reply = self.get(wire, "reply")
        action = reply["action_id"]
        self.send(wire, type="local-review-prepare", action_id=action)
        review = self.get(wire, "local-review")["review"]
        self.assertEqual(review["arguments"], fixture.PAGE_ARGS)
        self.assertFalse(http.calls)
        self.send(wire, type="local-review-approve", action_id=action, digest=review["digest"])
        return action, review["digest"], turn["generation"]

    def no_literal(self, value):
        encoded = json.dumps(value)
        for literal in (
            fixture.PRIVATE_TITLE,
            fixture.PRIVATE_COURSE,
            fixture.WORK,
            fixture.OTHER,
            fixture.TOKEN,
        ):
            self.assertNotIn(literal, encoded)

    def assert_no_transient(self, wire, seconds=0.8):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                frame = json.loads(wire.recv(timeout=max(0.01, deadline - time.monotonic())))
            except TimeoutError:
                break
            self.assertNotEqual(frame["type"], "studio-transient-read")
            self.no_literal(frame)

    def test_exact_wire_one_use_generic_status_and_out_of_band_revoke(self):
        case = self.case
        with case.server() as http, room(case.f.pilot) as lab:
            with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:
                action, digest, generation = self.review(lab, wire, http)
                approved = self.get(wire, "local-review-result")
                self.assertEqual(approved["status"], "approved")
                self.no_literal(approved)
                status = self.get(wire, "local-review-result")
                self.assertEqual(status["status"], "verified", status)
                self.no_literal(status)
                frame = self.get(wire, "studio-transient-read")
                self.assertEqual(
                    (frame["action_id"], frame["digest"], frame["generation"]), (action, digest, generation)
                )
                self.assertEqual(frame["projection"]["coursework"][0]["title"]["text"], fixture.PRIVATE_TITLE)
                self.assertEqual(frame["projection"]["course"]["name"]["text"], fixture.PRIVATE_COURSE)
                self.assertNotIn(fixture.WORK, json.dumps(frame))
                self.assertEqual(len(http.calls), 7)
                self.send(wire, type="local-review-status", action_id=action, digest=digest)
                self.no_literal(self.get(wire, "local-review-result"))
                self.assert_no_transient(wire)
                self.assertTrue(case.revoke())
                try:
                    retired = self.get(wire, "studio-transient-retired", timeout=4)
                except ConnectionClosedOK as ended:
                    # Existing grant revision policy may invalidate the
                    # entire authenticated browser session. Clean disconnect
                    # is also a required transient-view retirement gate.
                    self.assertEqual(ended.rcvd.code, 1000)
                else:
                    self.assertEqual((retired["action_id"], retired["digest"]), (action, digest))
                    self.no_literal(retired)
                self.assertEqual(len(http.calls), 7)
        case.assert_no_source_persistence()
        self.assertEqual(case.f.pilot.reasoner.calls, 0)

    def test_retire_between_commit_and_presentation_drops_one_use_view(self):
        case = self.case
        committed, release = threading.Event(), threading.Event()
        original = TransientReadSlot.publish

        def hold(slot, projected, audit):
            result = original(slot, projected, audit)
            committed.set()
            if not release.wait(10):
                raise AssertionError("fixture did not release worker")
            return result

        with (
            patch.object(TransientReadSlot, "publish", hold),
            case.server() as http,
            room(case.f.pilot) as lab,
        ):
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:
                    action, _, _ = self.review(lab, wire, http)
                    self.assertTrue(committed.wait(12))
                    self.assertEqual(case.store.task(action)["state"], "verified")
                    self.send(wire, type="studio-transient-retire")
                    self.send(wire, type="studio-state")
                    self.no_literal(self.get(wire, "studio-state"))
                    release.set()
                    status = self.get(wire, "local-review-result")
                    self.assertEqual(status["status"], "verified")
                    self.no_literal(status)
                    self.assert_no_transient(wire)
            finally:
                release.set()
        case.assert_no_source_persistence()
        self.assertEqual(case.f.pilot.reasoner.calls, 0)

    def test_missing_view_capture_retires_exact_waiting_review_without_http(self):
        case = self.case
        with (
            patch("imperium.pilot.transient_read.capture", return_value=None),
            case.server([]) as http,
            room(case.f.pilot) as lab,
        ):
            with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:
                action, _, _ = self.review(lab, wire, http)
                status = self.get(wire, "local-review-result")
                self.assertEqual(status["status"], "temporary-view-unavailable")
                self.assertEqual(status["activity"]["state"], "cancelled")
                self.assertEqual(case.store.task(action)["state"], "cancelled")
                self.assertFalse(http.calls)
                self.assert_no_transient(wire)
        self.assertEqual(case.f.pilot.reasoner.calls, 0)

    def test_normal_private_normal_socket_after_transient_view(self):
        case = self.case
        with case.server() as http, room(case.f.pilot) as lab:
            with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:
                self.send(
                    wire,
                    token=lab.token,
                    studio_protocol="vance-studio-v1",
                    playback_protocol="vance-status-playback-v1",
                    work_progress_protocol="vance-foreground-work-v1",
                    work_result_protocol="vance-foreground-result-v1",
                    company_status_protocol="vance-company-status-v1",
                )
                self.get(wire, "ready")

                def turn(text, request):
                    self.send(wire, type="text", text=text, request=request)
                    started = self.get(wire, "turn")
                    reply = self.get(wire, "reply")
                    self.assertEqual(reply["generation"], started["generation"])
                    self.send(
                        wire,
                        type="reply-presentation",
                        generation=reply["generation"],
                        request=request,
                        mode="text",
                    )
                    self.send(
                        wire,
                        type="reply-displayed",
                        generation=reply["generation"],
                        request=request,
                        characters=len(reply["text"]),
                    )
                    return reply

                request = "1" * 24
                first = turn(workflow.EXACT, request)
                action = first["action_id"]
                self.send(wire, type="local-review-prepare", action_id=action)
                review = self.get(wire, "local-review")["review"]
                self.send(wire, type="local-review-approve", action_id=action, digest=review["digest"])
                self.assertEqual(self.get(wire, "local-review-result")["status"], "approved")
                self.assertEqual(self.get(wire, "local-review-result")["status"], "verified")
                self.get(wire, "studio-transient-read")
                self.assertEqual(len(http.calls), 7)
                self.send(wire, type="studio-transient-retire")
                self.send(wire, type="cancel-reply", request=request)
                private_request = "2" * 24
                private = turn("Company on habitat", private_request)
                self.assertTrue(private["company"]["active"])
                self.send(wire, type="studio-state")
                self.assertEqual(
                    self.get(wire, "studio-state")["studio"]["connection_directory"]["visibility"], "private"
                )
                self.send(wire, type="cancel-reply", request=private_request)
                normal = turn("Company off", "3" * 24)
                self.assertFalse(normal["company"]["active"])
                self.send(wire, type="studio-state")
                self.assertEqual(
                    self.get(wire, "studio-state")["studio"]["connection_directory"]["visibility"], "normal"
                )
                self.assert_no_transient(wire)
                self.assertEqual(len(http.calls), 7)
        case.assert_no_source_persistence()


if __name__ == "__main__":
    unittest.main()
