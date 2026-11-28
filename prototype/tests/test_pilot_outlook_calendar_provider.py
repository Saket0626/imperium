"""Actual disposable Graph HTTP for exact basic Outlook Calendar metadata."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import unittest
from urllib.parse import quote, urlsplit

import requests

from imperium.pilot import outlook_calendar_provider as p, outlook_calendar_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_todo_provider import (
    FixtureServer,
    response,
    identity,
    ACCOUNT,
    SUBJECT,
    TENANT,
    WRONG,
    NOW,
    ME_PATH,
    ORG_PATH,
)

TOKEN = "synthetic-outlook-basic-calendar-fixture-token"
CALENDAR = "AAMkCalendarFixture+/=="
OTHER = "AAMkOtherCalendar="
CALENDAR_PATH = "/v1.0/me/calendars/" + quote(CALENDAR, safe="")
PAGE_PATH = CALENDAR_PATH + "/calendarView"
CALENDAR_ARGS = {"calendar_id": CALENDAR}
START = "2026-11-28T00:00:00-06:00"
END = "2026-11-29T00:00:00-06:00"
PAGE_ARGS = CALENDAR_ARGS | {"start_at": START, "end_at": END, "max_results": 2}
PRIVATE_CALENDAR = "Private <img src=x> calendar"
NORMAL = "Study meeting <script>fixture</script>"
PRIVATE_SUBJECT = "Private health appointment <img>"
CONTINUATION = "https://example.invalid/never-fetch?skiptoken=PRIVATE_CONTINUATION"
REQUEST_ID = "45678901-4567-4567-4567-4567890123de"


def calendar(**changes):
    return {
        "id": CALENDAR,
        "name": PRIVATE_CALENDAR,
        "isDefaultCalendar": False,
        "isSharedWithMe": False,
        "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#calendars/$entity",
    } | changes


def utc(value):
    return {"dateTime": value, "timeZone": "UTC"}


def event(index=1, **changes):
    return {
        "id": f"EventFixture_{index}==",
        "subject": NORMAL,
        "start": utc("2026-11-28T08:00:00.1234567"),
        "end": utc("2026-11-28T09:00:00.1234567"),
        "isAllDay": False,
        "isCancelled": False,
        "showAs": "busy",
        "type": "singleInstance",
        "sensitivity": "normal",
        "@odata.etag": "fixture-etag",
    } | changes


def calendar_response(value=None, **kwargs):
    return response(
        CALENDAR_PATH,
        calendar() if value is None else value,
        params={"$select": [p.CALENDAR_FIELDS]},
        **kwargs,
    )


def page_response(rows, *, args=PAGE_ARGS, continuation=None, **kwargs):
    value = {"value": rows, "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#events"}
    if continuation is not None:
        value["@odata.nextLink"] = continuation
    return response(
        PAGE_PATH,
        value,
        params={
            "$select": [p.EVENT_FIELDS],
            "$top": [str(args["max_results"])],
            "startDateTime": [args["start_at"]],
            "endDateTime": [args["end_at"]],
        },
        **kwargs,
    )


def metadata_reads(tenant=TENANT):
    return identity(tenant) + [calendar_response()] + identity(tenant)


def page_reads(rows, *, tenant=TENANT, args=PAGE_ARGS, continuation=None, after=None):
    return (
        identity(tenant)
        + [
            calendar_response(),
            page_response(rows, args=args, continuation=continuation, headers={"request-id": REQUEST_ID}),
            calendar_response(after),
        ]
        + identity(tenant)
    )


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture
        self.prefer = []

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.path not in {ME_PATH, ORG_PATH, CALENDAR_PATH, PAGE_PATH}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Outlook destination")
        self.prefer.append((parsed.path, kwargs["headers"].get("Prefer")))
        assert kwargs["headers"].get("Prefer") == (p.UTC_PREFERENCE if parsed.path == PAGE_PATH else None)
        assert 0 < kwargs["timeout"][0] <= 5 and 0 < kwargs["timeout"][1] <= 12
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class OutlookProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.OutlookCalendarGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, TENANT, 7, 3, p.SCOPES, (CALENDAR,), TOKEN, NOW + 3600
        )
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.OutlookCalendarConnector(
                    ACCOUNT,
                    SUBJECT,
                    self.grant.tenant_id,
                    7,
                    3,
                    lambda _: self.grant,
                    session=session,
                    clock=lambda: self.now,
                )
                yield connector, server, session
                connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["auth"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
        finally:
            server.close()

    def execute(self, connector, operation=p.EVENTS_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code, *, operation=p.EVENTS_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, server, _):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.execute(connector, operation, args)
            return list(server.calls)

    def test_work_calendar_metadata_identity_nonshared_and_inert(self):
        with self.fixture(metadata_reads()) as (connector, server, _):
            evidence = self.execute(connector, p.CALENDAR_GET, CALENDAR_ARGS)
            self.assertEqual(
                [call["path"] for call in server.calls], [ME_PATH, ORG_PATH, CALENDAR_PATH, ME_PATH, ORG_PATH]
            )
        self.assertEqual(evidence.data["calendar"]["name"], PRIVATE_CALENDAR)
        self.assertFalse(evidence.data["calendar"]["is_shared_with_me"])
        self.assertFalse(evidence.data["event_metadata_retrieved"])
        self.assertNotIn("events", evidence.data)
        self.assertTrue(plan.receipt_matches(self.grant, CALENDAR_ARGS, evidence.data))
        reply = p.render_outlook_calendar_receipt(p.CALENDAR_GET, CALENDAR_ARGS, evidence)
        self.assertIn("metadata", reply)
        for private in (PRIVATE_CALENDAR, CALENDAR, TOKEN, SUBJECT, TENANT):
            self.assertNotIn(private, reply)

    def test_partial_page_utc_offset_and_provider_recurrence_without_joins(self):
        rows = [
            event(1, subject=NORMAL + "X" * 700, type="occurrence"),
            event(
                2,
                subject=PRIVATE_SUBJECT,
                start=utc("2026-11-28T06:00:00.0000000"),
                end=utc("2026-11-29T06:00:00.0000000"),
                type="exception",
                isAllDay=True,
                sensitivity="private",
                isCancelled=True,
                showAs="free",
            ),
        ]
        with self.fixture(page_reads(rows, continuation=CONTINUATION)) as (connector, server, session):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [ME_PATH, ORG_PATH, CALENDAR_PATH, PAGE_PATH, CALENDAR_PATH, ME_PATH, ORG_PATH],
            )
            self.assertEqual([value for _, value in session.prefer if value], [p.UTC_PREFERENCE])
        data = evidence.data
        self.assertEqual(data["coverage"], p._coverage(True))
        self.assertFalse(data["complete"])
        self.assertEqual(data["partial_reason"], "additional-page-reported")
        self.assertEqual(data["event_count"], 2)
        first, second = data["events"]
        self.assertEqual(first["start"], {"date_time": "2026-11-28T08:00:00.1234567", "time_zone": "UTC"})
        self.assertEqual(first["event_type"], "occurrence")
        self.assertTrue(first["subject"]["truncated"])
        self.assertEqual(second["event_type"], "exception")
        self.assertTrue(second["is_all_day"] and second["is_cancelled"] and second["subject_redacted"])
        self.assertIsNone(second["subject"])
        self.assertEqual(second["start"]["date_time"], "2026-11-28T06:00:00.0000000")
        self.assertEqual(data["page_response"]["request_id"], REQUEST_ID)
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        for private in (PRIVATE_SUBJECT, TOKEN, CONTINUATION, "PRIVATE_CONTINUATION", "$metadata"):
            self.assertNotIn(private, repr(data))
        reply = p.render_outlook_calendar_receipt(p.EVENTS_LIST, PAGE_ARGS, evidence)
        self.assertIn("2 Outlook Calendar events", reply)
        self.assertIn("partial result", reply)
        self.assertIn("does not establish availability", reply)
        for private in (NORMAL, CALENDAR, PRIVATE_CALENDAR, PRIVATE_SUBJECT):
            self.assertNotIn(private, reply)

    def test_personal_empty_result_no_availability_or_complete_claim(self):
        self.grant = replace(self.grant, tenant_id=p.PERSONAL_TENANT)
        with self.fixture(page_reads([], tenant=p.PERSONAL_TENANT)) as (connector, server, _):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [ME_PATH, CALENDAR_PATH, PAGE_PATH, CALENDAR_PATH, ME_PATH],
            )
        self.assertEqual(evidence.data["tenant_verification"], "personal-tenant-attestation-and-me")
        self.assertFalse(evidence.data["complete"])
        self.assertEqual(evidence.data["partial_reason"], "bounded-metadata-only")
        self.assertEqual(evidence.data["events"], [])
        self.assertIn(
            "does not establish availability",
            p.render_outlook_calendar_receipt(p.EVENTS_LIST, PAGE_ARGS, evidence),
        )

    def test_exact_offset_window_validation_and_closed_plan(self):
        text = f"Read Outlook Calendar events from calendar ID {CALENDAR} from {START} to {END} limit 2"
        self.assertEqual(plan.exact_arguments(text, p.EVENTS_LIST), PAGE_ARGS)
        self.assertEqual(
            plan.exact_arguments(
                f'Show Outlook Calendar metadata for calendar ID "{CALENDAR}".', p.CALENDAR_GET
            ),
            CALENDAR_ARGS,
        )
        self.assertNotIn(CALENDAR, plan.mask_literals(text))
        for invalid in (
            text + " and email me",
            text.replace("Outlook Calendar", "Outlook Mail"),
            text.replace(CALENDAR, "default"),
            text.replace(START, "2026-11-28T00:00:00"),
            text.replace(START, "2026-11-28T00:00:00-00:00"),
            text.replace(END, "2027-01-01T00:00:00Z"),
            text.replace("limit 2", "limit 51"),
            text.replace(START, "tomorrow"),
            text.replace(CALENDAR, "https://graph.microsoft.com/test"),
        ):
            self.assertIsNone(plan.exact_arguments(invalid, p.EVENTS_LIST), invalid)
        for args in (
            PAGE_ARGS | {"start_at": "2026-11-28T00:00:00+14:01"},
            PAGE_ARGS | {"start_at": "2026-11-28T00:00:00+01:60"},
            PAGE_ARGS | {"end_at": START},
            PAGE_ARGS | {"max_results": True},
            PAGE_ARGS | {"query": "unexpected"},
        ):
            self.refused([], "invalid-arguments", args=args)

    def test_scope_and_exact_admission_before_http(self):
        self.refused([], "outlook-calendar-not-admitted", args=PAGE_ARGS | {"calendar_id": OTHER})
        self.grant = replace(self.grant, scopes=p.SCOPES | {"Calendars.Read"})
        self.refused([], "outlook-calendar-scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES, expires_at=NOW)
        self.refused([], "outlook-calendar-reconnect-required")

    def test_shared_or_wrong_calendar_and_fresh_parent(self):
        prefix = identity(TENANT)
        for value in (
            calendar(isSharedWithMe=True),
            calendar(id=OTHER),
            calendar(isSharedWithMe=None),
            calendar(owner={"address": "outside@example.test"}),
        ):
            self.refused(prefix + [calendar_response(value)], "outlook-calendar-resource-mismatch")
        self.refused(
            prefix
            + [calendar_response(), page_response([event()]), calendar_response(calendar(name="Changed"))],
            "outlook-calendar-resource-changed",
        )

    def test_invalid_time_nonmember_window_and_all_day_utc_semantics(self):
        prefix = identity(TENANT) + [calendar_response()]
        for value, code in (
            (
                event(start={"dateTime": "2026-11-28T08:00:00", "timeZone": "Pacific Standard Time"}),
                "outlook-calendar-event-time-invalid",
            ),
            (event(start=utc("2026-11-28T08:00:00+01:00")), "outlook-calendar-event-time-invalid"),
            (event(start=utc("2026-11-28T08:00:00.12345678")), "outlook-calendar-event-time-invalid"),
            (event(start=utc("2026-11-28T25:00:00")), "outlook-calendar-event-time-invalid"),
            (event(start=utc("2026-11-28T09:00:00.1234568")), "outlook-calendar-event-outside-window"),
            (event(end=utc("2026-11-28T06:00:00")), "outlook-calendar-event-outside-window"),
            (
                event(start=utc("2026-11-29T06:00:00"), end=utc("2026-11-29T07:00:00")),
                "outlook-calendar-event-outside-window",
            ),
            (event(type="seriesMaster"), "outlook-calendar-event-mismatch"),
        ):
            self.refused(prefix + [page_response([value])], code)
        # Half-open overlap can start outside the requested interval; 100ns precision and point event retained.
        rows = [
            event(1, start=utc("2026-11-27T18:00:00"), end=utc("2026-11-28T06:00:00.0000001")),
            event(2, start=utc("2026-11-28T06:00:00"), end=utc("2026-11-28T06:00:00")),
        ]
        with self.fixture(page_reads(rows)) as (connector, _, _):
            result = self.execute(connector)
        self.assertEqual(result.data["event_count"], 2)

    def test_forbidden_fields_duplicates_bounds_and_redaction(self):
        prefix = identity(TENANT) + [calendar_response()]
        for forbidden in (
            "body",
            "attendees",
            "organizer",
            "onlineMeeting",
            "onlineMeetingUrl",
            "location",
            "webLink",
            "recurrence",
        ):
            self.refused(
                prefix + [page_response([event(**{forbidden: "never persist"})])],
                "outlook-calendar-event-mismatch",
            )
        self.refused(prefix + [page_response([event(1), event(1)])], "outlook-calendar-page-mismatch")
        self.refused(
            prefix + [page_response([event(1), event(2), event(3)])], "outlook-calendar-response-limit"
        )
        for sensitivity in ("personal", "private", "confidential"):
            with self.fixture(page_reads([event(subject=PRIVATE_SUBJECT, sensitivity=sensitivity)])) as (
                connector,
                _,
                _,
            ):
                result = self.execute(connector)
            self.assertNotIn(PRIVATE_SUBJECT, repr(result.data))
            self.assertIsNone(result.data["events"][0]["subject"])
            self.assertTrue(result.data["events"][0]["subject_redacted"])

    def test_late_revoke_organization_mismatch_rate_limit_and_wire_bound(self):
        # Fixture identity [me,organization] pin checked before any calendar read.
        self.refused(
            identity(TENANT)[:1]
            + [response(ORG_PATH, {"value": [{"id": WRONG}]}, params={"$select": ["id"]})],
            "outlook-calendar-tenant-mismatch",
        )
        prefix = identity(TENANT) + [calendar_response()]
        for status, code in (
            (302, "outlook-calendar-http-error"),
            (403, "outlook-calendar-access-denied"),
            (429, "outlook-calendar-rate-limited"),
        ):
            self.refused(prefix + [page_response([], status=status)], code)
        self.refused(
            prefix
            + [
                response(
                    PAGE_PATH,
                    b" " * (p.MAX_RESPONSE + 1),
                    params={
                        "$select": [p.EVENT_FIELDS],
                        "$top": ["2"],
                        "startDateTime": [START],
                        "endDateTime": [END],
                    },
                )
            ],
            "outlook-calendar-response-limit",
        )
        self.refused(
            prefix + [page_response([event()], hook=lambda: setattr(self, "allowed", False))],
            "permission-revoked",
        )

    def test_receipt_serialized_host_epoch_and_forgery(self):
        with self.fixture(page_reads([event(subject=PRIVATE_SUBJECT, sensitivity="private")])) as (
            connector,
            _,
            _,
        ):
            evidence = self.execute(connector)
        data = evidence.as_dict()
        data["data"]["task_epoch"] = 5
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data["data"]))
        self.assertIsNotNone(p.render_outlook_calendar_receipt(p.EVENTS_LIST, PAGE_ARGS, data))
        for alter in (
            lambda d: d.pop("verified"),
            lambda d: d["data"].update(complete=True),
            lambda d: d["data"]["coverage"].update(availability_verified=True),
            lambda d: d["data"]["events"][0].update(
                subject={"text": "x", "characters": 1, "truncated": False}
            ),
            lambda d: d["data"].update(end_at=START),
            lambda d: d["data"].update(extra="unexpected"),
            lambda d: d["data"]["events"][0]["start"].update(time_zone="other"),
        ):
            forged = deepcopy(data)
            alter(forged)
            self.assertIsNone(p.render_outlook_calendar_receipt(p.EVENTS_LIST, PAGE_ARGS, forged))
        self.assertFalse(plan.receipt_matches(replace(self.grant, account_epoch=99), PAGE_ARGS, data["data"]))
        self.assertFalse(plan.receipt_matches(self.grant, PAGE_ARGS | {"calendar_id": OTHER}, data["data"]))


if __name__ == "__main__":
    unittest.main()
