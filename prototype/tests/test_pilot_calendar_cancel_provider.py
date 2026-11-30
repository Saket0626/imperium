"""Conditional cancellation tests against the existing disposable GoogleHTTP fixture."""

from copy import deepcopy
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import requests
from imperium.pilot import calendar_cancel_provider as p
from imperium.pilot.calendar_personal_event import snapshot, digest
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CALENDAR_URL
from test_pilot_google import GoogleTests, Response

CREATE_ID = "a" * 32
CANCEL_ID = "b" * 32


class CancelHTTP:
    """Independent simulated remote state; only exact conditional DELETE has an effect."""

    def __init__(self, http):
        self.http = http
        self.original = http.request
        self.effects = 0
        self.mode = "normal"
        self.after_delete = None
        self.before_delete = None
        self.readback_mode = None
        self.delete_calls = []

    def request(self, method, url, **kwargs):
        if method == "DELETE":
            self.http.calls.append((method, url, kwargs))
            self.delete_calls.append((url, kwargs))
            assert url.startswith(CALENDAR_URL + "/calendars/primary/events/")
            assert (
                kwargs["timeout"] == (5, 15)
                and kwargs["allow_redirects"] is False
                and kwargs["stream"] is True
            )
            assert "json" not in kwargs and "data" not in kwargs
            assert kwargs["params"] == {"sendUpdates": "none"}
            event_id = unquote(url.rsplit("/", 1)[1])
            item = self.http.events.get(("primary", event_id))
            if self.before_delete:
                self.before_delete()
            if not item:
                return Response(status=404)
            if self.mode == "conflict":
                item["etag"] = '"external"'
            if kwargs["headers"]["If-Match"] != item["etag"]:
                return Response(status=412)
            if self.mode == "lost-before":
                raise requests.Timeout("fixture unknown no commit")
            self.effects += 1
            self.http.events[("primary", event_id)] = {"id": event_id, "status": "cancelled"}
            if self.after_delete:
                self.after_delete()
            if self.mode == "lost-after":
                raise requests.Timeout("fixture unknown after commit")
            result = Response(status=204)
            result.body = b""
            return result
        if method == "GET" and self.effects and self.readback_mode:
            self.http.calls.append((method, url, kwargs))
            if self.readback_mode == "missing":
                return Response(status=404)
            if self.readback_mode == "deleted":
                return Response(
                    {"error": {"code": 410, "errors": [{"domain": "global", "reason": "deleted"}]}},
                    status=410,
                )
            if self.readback_mode == "wrong":
                return Response({"id": "wrong-id", "status": "cancelled"})
            if self.readback_mode == "unavailable":
                return Response(status=503)
        return self.original(method, url, **kwargs)


class CalendarCancelProviderTests(unittest.TestCase):
    def setUp(self):
        f = GoogleTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.create_args = f.event_args() | {
            "calendar_id": "primary",
            "attendees": [],
            "send_updates": "none",
        }
        evidence = f.execute("calendar.create", self.create_args, CREATE_ID)
        self.event_id = evidence.external_id
        self.item = f.http.events[("primary", self.event_id)]
        self.item.update(creator={"self": True}, organizer={"self": True}, eventType="default")
        self.cancel = CancelHTTP(f.http)
        self.patch = patch.object(f.http, "request", side_effect=self.cancel.request)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        selected = snapshot(self.item)
        self.args = self.create_args | {"event_id": self.event_id, "etag": self.item["etag"]}
        self.args.pop("attendees")
        self.meta = {"source_identity_digest": digest(selected), "creation_action_id": CREATE_ID}
        self.before_write = 0
        self.before_submit = 0
        self.neighbor = deepcopy(self.item) | {"id": "neighbor"}
        f.http.events[("primary", "neighbor")] = self.neighbor

    def run_cancel(self):
        def reserve():
            self.before_write += 1

        def submit():
            self.before_submit += 1

        return p.execute(
            self.f.connector,
            self.args,
            self.meta,
            self.create_args,
            CANCEL_ID,
            lambda: True,
            before_write=reserve,
            before_submit=submit,
        )

    def reconcile(self):
        return p.reconcile(self.f.connector, self.args, self.meta, CANCEL_ID, lambda: True)

    def journal(self):
        subject = self.f.tokens.load("owner")["subject"]
        return self.f.tokens.operation("owner", CANCEL_ID, p.operation_digest("owner", self.args, subject))

    def test_exact_conditional_delete_and_independent_tombstone(self):
        evidence = self.run_cancel()
        self.assertTrue(p.receipt_matches(evidence, self.args, self.meta))
        self.assertTrue(evidence.data["provider_accepted"])
        self.assertEqual(evidence.data["verification"], "cancelled-resource")
        self.assertEqual(self.cancel.effects, 1)
        self.assertEqual(
            self.f.http.events[("primary", self.event_id)], {"id": self.event_id, "status": "cancelled"}
        )
        self.assertEqual(self.f.http.events[("primary", "neighbor")], self.neighbor)
        self.assertEqual(self.cancel.delete_calls[0][1]["headers"]["If-Match"], '"v1"')
        self.assertEqual((self.before_write, self.before_submit), (1, 1))
        self.assertEqual(self.journal()["state"], "verified")
        self.assertEqual(self.run_cancel(), evidence)
        self.assertEqual(self.cancel.effects, 1)

    def test_lost_response_observed_not_causation(self):
        self.cancel.mode = "lost-after"
        evidence = self.run_cancel()
        self.assertFalse(evidence.data["provider_accepted"])
        self.assertEqual(self.cancel.effects, 1)
        self.assertEqual(self.reconcile(), evidence)
        self.assertEqual(self.cancel.effects, 1)

    def test_accepted_missing_readback_uncertain_then_exact_get_only(self):
        self.cancel.readback_mode = "missing"
        with self.assertRaises(ProviderError) as error:
            self.run_cancel()
        self.assertTrue(error.exception.uncertain)
        self.assertEqual(self.journal()["state"], "accepted")
        with self.assertRaises(ProviderError):
            self.run_cancel()
        self.assertEqual(len(self.cancel.delete_calls), 1)
        self.cancel.readback_mode = "deleted"
        evidence = self.reconcile()
        self.assertTrue(evidence.data["provider_accepted"])
        self.assertEqual(evidence.data["verification"], "deleted-resource-410")
        self.assertEqual(self.cancel.effects, 1)

    def test_conditional_conflict_no_effect_or_retry(self):
        self.cancel.mode = "conflict"
        with self.assertRaises(ProviderError) as error:
            self.run_cancel()
        self.assertEqual(error.exception.code, "calendar-version-changed")
        self.assertFalse(error.exception.uncertain)
        self.assertEqual(self.cancel.effects, 0)
        with self.assertRaises(ProviderError):
            self.run_cancel()
        self.assertEqual(len(self.cancel.delete_calls), 1)

    def test_current_version_guest_creator_and_marker_change_refused(self):
        for field, value in (
            ("etag", '"changed"'),
            ("attendees", [{"email": "guest@example.test"}]),
            ("creator", {"self": False}),
            ("extendedProperties", {}),
        ):
            previous = deepcopy(self.item)
            self.item[field] = value
            with self.assertRaises(ProviderError):
                self.run_cancel()
            self.item.clear()
            self.item.update(previous)
        self.assertEqual(self.cancel.effects, 0)
        self.assertEqual(self.cancel.delete_calls, [])
        self.assertIsNone(self.journal())
