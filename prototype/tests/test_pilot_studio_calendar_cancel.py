"""Current selected exact VANCE-created personal event -> separate destructive review."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from imperium.pilot import studio_calendar_cancel as cancel, studio_calendar_entry as entry, local_review
from imperium.pilot.google import GoogleConnector, CALENDAR_EVENTS
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_local_review import LocalReviewTests
from test_pilot_calendar_cancel_provider import CancelHTTP

FORM = {
    "summary": "Owner-created event",
    "start": "2026-11-16T13:00:00-06:00",
    "end": "2026-11-16T13:30:00-06:00",
    "timezone": "America/Chicago",
}
LIST_ARGS = {
    "calendar_id": "primary",
    "time_min": "2026-11-16T00:00:00-06:00",
    "time_max": "2026-11-17T00:00:00-06:00",
}


class CalendarCancellationTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.session.close()
        f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        f.pilot.calendar_cancel_service = cancel.Service(
            "owner",
            f.tokens,
            lambda owner: GoogleConnector(owner, f.tokens, session=f.http, clock=f.store.clock),
        )
        self.create = self.reviewed(entry.command(FORM), "calendar.create")
        self.event_id = f.store.task(self.create)["result"]["external_id"]
        self.remote = f.http.events[("primary", self.event_id)]
        self.remote.update(organizer={"self": True}, creator={"self": True}, eventType="default")
        neighbor = deepcopy(self.remote) | {
            "id": "neighbor",
            "start": {"dateTime": "2026-11-16T14:00:00-06:00"},
            "end": {"dateTime": "2026-11-16T14:30:00-06:00"},
        }
        f.http.events[("primary", "neighbor")] = neighbor
        self.neighbor = deepcopy(neighbor)
        self.transport = CancelHTTP(f.http)
        self.patch = patch.object(f.http, "request", side_effect=self.transport.request)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        f.model.plan = {"reply": "", "action": {"name": "calendar.list", "arguments": LIST_ARGS}}
        self.source = self.reviewed("Plan my day today", "calendar.list")
        self.view = cancel.preview(
            f.session, f.session.context_generation(), f.session.generation, self.source
        )
        self.assertIsNotNone(self.view, f.store.task(self.source))
        self.assertEqual([x["event_id"] for x in self.view["events"]], [self.event_id])
        target = self.view["events"][0]
        self.form = (
            {k: self.view[k] for k in ("source_action_id", "source_digest")}
            | {k: target[k] for k in ("event_id", "event_digest")}
            | {"confirmed_removal": True}
        )
        self.before = deepcopy(f.http.calls)

    def reviewed(self, text, operation):
        result = self.f.turn(text)
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        r = local_review.prepare(self.f.session, a)
        self.assertEqual(r["operation"], operation)
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "verified")
        return a

    def turn(self, form=None, text=None):
        with patch.object(self.f.model, "respond", side_effect=AssertionError("cancel reached model")):
            return self.f.turn(
                text if text is not None else cancel.command(self.form if form is None else form)
            )

    def propose(self):
        result = self.turn()
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        r = local_review.prepare(self.f.session, a)
        self.assertIsNotNone(r)
        self.assertEqual(r["operation"], "calendar.cancel")
        self.assertEqual(r["arguments"]["event_id"], self.event_id)
        self.assertEqual(r["arguments"]["summary"], FORM["summary"])
        self.assertEqual(r["arguments"]["etag"], '"v1"')
        self.assertEqual(self.f.http.calls, self.before)
        return a, r

    def approve(self, a, r):
        self.assertFalse(self.f.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(local_review.approve(self.f.session, a, "0" * 64), "unavailable")
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")

    def test_exact_separate_review_one_delete_verified_and_neighbor_untouched(self):
        self.assertNotIn("calendar.cancel", self.f.pilot.model_capabilities("owner"))
        a, r = self.propose()
        self.approve(a, r)

        def durable():
            task = self.f.store.task(a)
            self.assertEqual((task["state"], task["stage"]), ("running", "issuing"))
            from imperium.pilot.calendar_cancel_provider import operation_digest

            subject = self.f.tokens.load("owner")["subject"]
            self.assertEqual(
                self.f.tokens.operation("owner", a, operation_digest("owner", r["arguments"], subject))[
                    "state"
                ],
                "reserved",
            )

        self.transport.before_delete = durable
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        task = self.f.store.task(a)
        self.assertEqual(task["state"], "verified", task)
        self.assertTrue(task["result"]["data"]["provider_accepted"])
        self.assertEqual(self.transport.effects, 1)
        self.assertEqual(
            self.f.http.events[("primary", self.event_id)], {"id": self.event_id, "status": "cancelled"}
        )
        self.assertEqual(self.f.http.events[("primary", "neighbor")], self.neighbor)
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertIsNone(self.turn()["action_id"])
        self.assertEqual(self.transport.effects, 1)

    def test_wrong_event_digest_and_protected_creation_refused(self):
        self.assertIsNone(self.turn(self.form | {"event_id": "neighbor"})["action_id"])
        self.assertIsNone(self.turn(self.form | {"source_digest": "a" * 64})["action_id"])
        self.assertIsNone(self.turn(self.form | {"event_digest": "b" * 64})["action_id"])
        self.assertEqual(self.transport.effects, 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_revocation_after_approval_refuses_delete(self):
        a, r = self.propose()
        self.approve(a, r)
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != CALENDAR_EVENTS]})
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.transport.effects, 0)
        self.assertEqual(self.f.http.calls, self.before)

    def test_uncertain_404_readback_explicit_checked_get_only(self):
        a, r = self.propose()
        self.approve(a, r)
        self.transport.readback_mode = "missing"
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.store.task(a)["state"], "uncertain")
        self.assertEqual(self.transport.effects, 1)
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.transport.readback_mode = None
        answer = self.turn(text=cancel.CHECK_PREFIX + a)
        self.assertIsNone(answer["action_id"])
        self.assertEqual(self.f.store.task(a)["state"], "verified", answer)
        self.assertEqual(self.transport.effects, 1)

    def test_stale_source_or_absent_fixture_service_refused(self):
        service = self.f.pilot.calendar_cancel_service
        self.f.pilot.calendar_cancel_service = None
        self.assertIsNone(self.turn()["action_id"])
        self.f.pilot.calendar_cancel_service = service
        self.f.now = self.view["expires_at"] + 1
        self.assertIsNone(
            cancel.preview(
                self.f.session, self.f.session.context_generation(), self.f.session.generation, self.source
            )
        )
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(self.transport.effects, 0)

    def test_protected_original_receipt_erasure_blocks_approved_dispatch(self):
        a, r = self.propose()
        self.approve(a, r)
        self.f.tokens.erase_operations("owner", [self.create])
        self.assertTrue(self.f.tokens.erased("owner", self.create))
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(self.transport.effects, 0)

    def test_remote_version_changed_after_approval_no_delete(self):
        a, r = self.propose()
        self.approve(a, r)
        self.remote["etag"] = '"changed"'
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertNotEqual(self.f.store.task(a)["state"], "verified")
        self.assertEqual(self.transport.effects, 0)
        self.assertEqual(self.transport.delete_calls, [])
        self.assertEqual(self.remote["status"], "confirmed")

    def test_carrier_raw_form_inert(self):
        self.assertEqual(
            self.f.store.receive("owner", "cancel-sms-fixture", cancel.command(self.form)), "accepted"
        )
        with patch.object(self.f.model, "respond", side_effect=AssertionError("carrier reached model")):
            self.assertTrue(self.f.pilot.run_once())
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(self.transport.effects, 0)
