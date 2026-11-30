"""Native-route synthetic Calendar continuity, exact reviewed Gmail outcomes."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from uuid import uuid4
from zoneinfo import ZoneInfo

from imperium.pilot import local_review, native_mail_review
from imperium.pilot.google import CALENDAR_URL
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import identity
from test_pilot_google import Response
import test_pilot_messages as imessage_fixture
import test_pilot_rbm as rcs_fixture


class CalendarOfferNativeWorkflowTests(unittest.TestCase):
    def fixture(self, transport):
        f = rcs_fixture.RbmTests() if transport == "RCS" else imessage_fixture.SharedMessagesTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        if transport == "iMessage":
            f.channel = f.make_channel(strict=True)
            f.pilot = f.make_pilot()
        session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        session.local_review_enabled = True
        self.addCleanup(session.close)
        zone = ZoneInfo("America/Chicago")
        day = (datetime.fromtimestamp(f.now, zone) + timedelta(days=1)).date()
        start = datetime.fromisoformat(f"{day}T08:00:00").replace(tzinfo=zone)
        busy_start = (start + timedelta(hours=1)).astimezone(timezone.utc).isoformat()
        busy_end = (start + timedelta(hours=2)).astimezone(timezone.utc).isoformat()

        def read(method, url, kwargs):
            self.assertEqual((method, url), ("POST", CALENDAR_URL + "/freeBusy"))
            return Response(
                {
                    "timeMin": kwargs["json"]["timeMin"],
                    "timeMax": kwargs["json"]["timeMax"],
                    "calendars": {"primary": {"busy": [{"start": busy_start, "end": busy_end}]}},
                }
            )

        f.http.override = read
        f.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "date", "value": day.isoformat()},
                    "start_time": "08:00",
                    "end_time": "12:00",
                    "timezone": "America/Chicago",
                },
            },
        }
        request = f"Check my Calendar availability on {day.strftime('%B')} {day.day}, {day.year} between 8 AM and noon."
        source = session.generate(request, *session.begin(request))["action_id"]
        review = local_review.prepare(session, source)
        self.assertEqual(local_review.approve(session, source, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.pilot, "owner", source))
        self.assertEqual(f.store.task(source)["state"], "verified")
        self.assertEqual(len(f.http.calls), 1)
        return f, source

    def incoming(self, f, transport, event, text):
        f.now += 1
        if transport == "RCS":
            self.assertEqual(f.incoming(event, text), "accepted")
        else:
            f.intake(event, text, sent_at=f.now)
        receipt = f.channel._receipt_id(identity(event) if transport == "RCS" else event)
        return identity("owner", "conversation", receipt)

    def output(self, f, transport):
        return f.requests if transport == "RCS" else f.outbox

    def accept_delivery(self, f, transport, operation, *, deliver=True):
        f.now += 1
        if transport == "iMessage":
            guid = str(uuid4())
            self.assertEqual(f.delivery(operation, status="accepted", guid=guid), "reconciled")
            if deliver:
                self.assertEqual(f.delivery(operation, guid=guid), "reconciled")
                self.assertEqual(f.delivery(operation, guid=guid), "duplicate")
        elif deliver:
            self.assertEqual(f.delivery(operation), "reconciled")
            self.assertEqual(f.delivery(operation), "duplicate")
        f.now += 1

    def run_exact(self, transport):
        f, source = self.fixture(transport)
        before = deepcopy(f.http.calls)
        model_count = len(f.model_inputs)
        status = self.incoming(f, transport, "status", "Open times for calendar check " + source)
        f.drain()
        reply_id, reply = self.output(f, transport)[-1]
        self.assertIn("Open times:", reply)
        self.assertEqual(
            f.store.task(status)["result"]["presentation"]["work_status"]["resolution"], "saved-open-times"
        )
        self.accept_delivery(f, transport, reply_id)
        request = self.incoming(f, transport, "offer", "Offer both to joe@example.test")
        f.drain()
        offer = f.store.task(request)
        action = offer["result"].get("action")
        self.assertIsNotNone(action, offer)
        task = f.store.task(action)
        args = task["args"]["arguments"]
        self.assertEqual(task["args"]["calendar_offer"]["transport"], transport)
        self.assertEqual(task["args"]["calendar_offer"]["binding"], f.channel.binding())
        self.assertTrue(task["args"]["approval_required"])
        self.assertEqual(args["to"], "joe@example.test")
        self.assertIn("8:00 AM", args["body"])
        self.assertIn("10:00 AM", args["body"])
        review_id, body = self.output(f, transport)[-1]
        self.assertEqual(f.store.task(review_id)["sms_review_action"], action)
        self.assertEqual(task["args"]["review_format"], native_mail_review.VERSION)
        rendered = native_mail_review.details("gmail.send", args)
        self.assertIsNotNone(rendered)
        self.assertIn(rendered, body)
        self.assertEqual(native_mail_review.recover_details("gmail.send", rendered), args)
        self.assertIn("APPROVE " + action, body)
        self.assertEqual(f.http.calls, before)
        self.assertEqual(len(f.model_inputs), model_count)
        self.assertFalse(f.store.approve("owner", action))
        self.accept_delivery(f, transport, review_id)
        before_reply = len(self.output(f, transport))
        self.incoming(f, transport, "approve", "APPROVE " + action)
        f.drain()
        final_replies = self.output(f, transport)[before_reply:]
        self.assertTrue(
            any(
                "I sent your email to joe@example.test" in body
                and "recipient delivery is unconfirmed" in body
                for _, body in final_replies
            )
        )
        for operation, _ in final_replies:
            self.accept_delivery(f, transport, operation)
            self.assertEqual(f.store.task(operation)["state"], "delivered")
        self.assertEqual(f.store.task(action)["state"], "verified")
        self.assertEqual(f.http.send_count, 1)
        mime = f.http.parsed("sent1")
        self.assertEqual(str(mime["To"]), args["to"])
        self.assertEqual(str(mime["Subject"]), args["subject"])
        self.assertEqual(mime.get_body().get_content().replace("\r\n", "\n").strip(), args["body"])
        repeat_start = len(self.output(f, transport))
        self.incoming(f, transport, "repeat-approve", "APPROVE " + action)
        f.drain()
        for operation, _ in self.output(f, transport)[repeat_start:]:
            self.accept_delivery(f, transport, operation)
        self.assertEqual(f.http.send_count, 1)
        self.assertEqual(len(f.model_inputs), model_count)
        self.assertEqual(f.sms_attempts, [])
        return f, source, action

    def test_signed_rcs_local_to_text_exact_review(self):
        self.run_exact("RCS")

    def test_strict_imessage_local_to_text_exact_review(self):
        self.run_exact("iMessage")

    def test_rotated_native_route_cannot_approve_old_exact_offer(self):
        for transport in ("RCS", "iMessage"):
            with self.subTest(transport=transport):
                f, source = self.fixture(transport)
                self.incoming(f, transport, "status", "Open times for calendar check " + source)
                f.drain()
                self.accept_delivery(f, transport, self.output(f, transport)[-1][0])
                request = self.incoming(f, transport, "offer", "Offer both to joe@example.test")
                f.drain()
                action = f.store.task(request)["result"]["action"]
                self.accept_delivery(f, transport, self.output(f, transport)[-1][0])
                f.grant = (
                    replace(f.grant, revision="fixture-rotated") if transport == "RCS" else "fixture-rotated"
                )
                self.incoming(f, transport, "stale-approve", "APPROVE " + action)
                f.drain()
                self.assertEqual(f.store.task(action)["state"], "proposed")
                self.assertEqual(f.http.send_count, 0)
                self.assertEqual(f.sms_attempts, [])

    def test_native_provider_acceptance_without_delivery_is_not_reference(self):
        for transport in ("RCS", "iMessage"):
            with self.subTest(transport=transport):
                f, source = self.fixture(transport)
                self.incoming(f, transport, "status", "Open times for calendar check " + source)
                f.drain()
                reply_id, _ = self.output(f, transport)[-1]
                self.accept_delivery(f, transport, reply_id, deliver=False)
                event = self.incoming(f, transport, "offer", "Offer both to joe@example.test")
                f.drain()
                result = f.store.task(event)["result"]
                self.assertNotIn("action", result)
                self.assertIn("Nothing was sent", result["reply"])
                self.assertEqual(f.http.send_count, 0)
                self.assertEqual(f.sms_attempts, [])


if __name__ == "__main__":
    unittest.main()
