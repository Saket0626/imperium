"""Actual disposable Google Classroom identity/student membership and exact metadata HTTP."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import unittest
from urllib.parse import urlsplit

import requests
from imperium.pilot import google_classroom_provider as p, google_classroom_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_google_workspace_provider import (
    FixtureServer,
    identity,
    provider,
    ACCOUNT,
    SUBJECT,
    NOW,
    IDENTITY_PATH,
)

TOKEN = "synthetic-classroom-fixture-never-real"
COURSE = "1111111111111111"
OTHER = "2222222222222222"
WORK = "3333333333333333"
SECOND = "4444444444444444"
MEMBERSHIP_PATH = "/v1/courses"
COURSE_PATH = MEMBERSHIP_PATH + "/" + COURSE
WORK_PATH = COURSE_PATH + "/courseWork"
META_ARGS = {"course_id": COURSE}
PAGE_ARGS = META_ARGS | {"max_results": 2}
UPDATED = "2026-11-28T12:00:00.123456789Z"
PRIVATE_COURSE = "Private study <img src=x>"
PRIVATE_TITLE = "Private task <script>literal</script>"
PRIVATE_DOMAIN = "example-school.test"
CONTINUATION = "synthetic-private-continuation"
MEMBERSHIP_CONTINUATION = "synthetic-private-membership-continuation"


def verified(**changes):
    return identity(**({"email_verified": True, "hd": PRIVATE_DOMAIN} | changes))


def memberships(*ids, continuation=None, **changes):
    value = {"courses": [{"id": identifier} for identifier in ids]} | changes
    if continuation is not None:
        value["nextPageToken"] = continuation
    return provider(MEMBERSHIP_PATH, value)


def course(**changes):
    return {"id": COURSE, "name": PRIVATE_COURSE, "courseState": "ACTIVE", "updateTime": UPDATED} | changes


def work(identifier=WORK, **changes):
    return {
        "id": identifier,
        "courseId": COURSE,
        "title": PRIVATE_TITLE,
        "state": "PUBLISHED",
        "workType": "ASSIGNMENT",
        "updateTime": UPDATED,
    } | changes


def metadata(value=None, **kwargs):
    return provider(COURSE_PATH, course() if value is None else value, **kwargs)


def page(rows, *, continuation=None, **kwargs):
    data = {"courseWork": rows}
    if continuation is not None:
        data["nextPageToken"] = continuation
    return provider(WORK_PATH, data, **kwargs)


def prefix():
    return [verified(), memberships(OTHER, COURSE, continuation=MEMBERSHIP_CONTINUATION), metadata()]


def meta_reads():
    return prefix() + [memberships(COURSE, OTHER), verified()]


def page_reads(rows, *, continuation=None, after=None, headers=None):
    return prefix() + [
        page(rows, continuation=continuation, headers=headers),
        metadata(after),
        memberships(COURSE),
        verified(),
    ]


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        allowed = {
            ("openidconnect.googleapis.com", IDENTITY_PATH),
            ("classroom.googleapis.com", MEMBERSHIP_PATH),
            ("classroom.googleapis.com", COURSE_PATH),
            ("classroom.googleapis.com", WORK_PATH),
        }
        if (
            method != "GET"
            or parsed.scheme != "https"
            or (parsed.netloc, parsed.path) not in allowed
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Google Classroom request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class GoogleClassroomProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.GoogleClassroomGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, 7, 3, p.SCOPES, (COURSE,), TOKEN, NOW + 600
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                connector = p.GoogleClassroomConnector(
                    ACCOUNT,
                    SUBJECT,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
                expected = {
                    IDENTITY_PATH: {},
                    MEMBERSHIP_PATH: {
                        "studentId": ["me"],
                        "courseStates": ["ACTIVE"],
                        "pageSize": [str(p.MEMBERSHIP_LIMIT)],
                        "fields": [p.MEMBERSHIP_FIELDS],
                    },
                    COURSE_PATH: {"fields": [p.COURSE_FIELDS]},
                    WORK_PATH: {
                        "courseWorkStates": ["PUBLISHED"],
                        "orderBy": ["updateTime desc"],
                        "pageSize": ["2"],
                        "fields": [p.WORK_FIELDS],
                    },
                }[call["path"]]
                self.assertEqual(call["params"], expected)
        finally:
            server.close()

    def execute(self, connector, operation=p.COURSEWORK_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code, operation=p.COURSEWORK_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector, operation, args)

    def test_exact_student_membership_course_metadata_and_no_other_ids(self):
        with self.fixture(meta_reads()) as (connector, server):
            evidence = self.execute(connector, p.COURSE_GET, META_ARGS)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [IDENTITY_PATH, MEMBERSHIP_PATH, COURSE_PATH, MEMBERSHIP_PATH, IDENTITY_PATH],
            )
        self.assertEqual(evidence.data["course"]["name"]["text"], PRIVATE_COURSE)
        self.assertTrue(evidence.data["enrollment_before"]["student_membership_verified"])
        self.assertTrue(evidence.data["enrollment_before"]["continuation_reported"])
        self.assertFalse(evidence.data["coursework_retrieved"])
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, evidence.data))
        for secret in (OTHER, MEMBERSHIP_CONTINUATION, PRIVATE_DOMAIN, "ignored@example.test", TOKEN):
            self.assertNotIn(secret, json.dumps(evidence.data))

    def test_one_published_student_page_utc_dates_times_and_no_complete_claim(self):
        rows = [
            work(
                title=PRIVATE_TITLE + "X" * 700,
                dueDate={"year": 2026, "month": 12, "day": 2},
                dueTime={"hours": 23, "minutes": 59, "nanos": 123456789},
            ),
            work(
                SECOND,
                workType="SHORT_ANSWER_QUESTION",
                dueDate={"year": 2026, "month": 12, "day": 3},
                dueTime={},
            ),
        ]
        with self.fixture(page_reads(rows, continuation=CONTINUATION)) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [
                    IDENTITY_PATH,
                    MEMBERSHIP_PATH,
                    COURSE_PATH,
                    WORK_PATH,
                    COURSE_PATH,
                    MEMBERSHIP_PATH,
                    IDENTITY_PATH,
                ],
            )
        data = evidence.data
        self.assertEqual(data["metadata_retention"], "transient-only")
        self.assertEqual(data["coursework_count"], 2)
        self.assertTrue(data["coursework"][0]["title"]["truncated"])
        self.assertEqual(data["coursework"][0]["due_date_utc"], "2026-12-02")
        self.assertEqual(data["coursework"][0]["due_time_utc"], "23:59:00.123456789Z")
        self.assertEqual(data["coursework"][1]["due_time_utc"], "00:00:00Z")
        self.assertTrue(data["coverage"]["continuation_reported"])
        self.assertFalse(data["complete"])
        self.assertFalse(data["coverage"]["completion_status_verified"])
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        reply = p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, evidence)
        self.assertIn("2 published Classroom coursework items", reply)
        self.assertIn("partial", reply)
        for secret in (PRIVATE_TITLE, PRIVATE_COURSE, COURSE, WORK, SECOND, CONTINUATION, TOKEN):
            self.assertNotIn(secret, reply)
        self.assertNotIn(CONTINUATION, json.dumps(data))
        self.assertNotIn(MEMBERSHIP_CONTINUATION, json.dumps(data))

    def test_date_without_time_observed_and_empty_no_next_still_incomplete(self):
        row = work(dueDate={"year": 2026, "month": 12, "day": 2})
        with self.fixture(page_reads([row])) as (connector, _):
            evidence = self.execute(connector)
        data = evidence.data["coursework"][0]
        self.assertEqual(data["due_date_utc"], "2026-12-02")
        self.assertIsNone(data["due_time_utc"])
        with self.fixture(
            prefix() + [provider(WORK_PATH, {}), metadata(), memberships(COURSE), verified()]
        ) as (connector, _):
            evidence = self.execute(connector)
        self.assertEqual(evidence.data["coursework_count"], 0)
        self.assertFalse(evidence.data["complete"])
        self.assertIn(
            "no additional page", p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, evidence)
        )

    def test_identity_enrollment_absent_partial_wrong_role_or_extras_refuse(self):
        for row in (
            verified(subject="different"),
            verified(email_verified=False),
            verified(name="unrequested"),
        ):
            self.refused([row], "classroom-identity-mismatch")
        for row in (memberships(OTHER), memberships(OTHER, continuation=MEMBERSHIP_CONTINUATION)):
            self.refused([verified(), row], "classroom-student-membership-unverified")
        self.refused([verified(), memberships(COURSE, COURSE)], "classroom-membership-invalid")
        self.refused(
            [verified(), memberships(COURSE, courses=[{"id": COURSE, "name": "unrequested"}])],
            "classroom-membership-invalid",
        )
        self.refused(
            [verified(), memberships(*tuple(str(i + 1000) for i in range(p.MEMBERSHIP_LIMIT + 1)))],
            "classroom-membership-invalid",
        )
        self.refused(
            prefix() + [page([]), metadata(), memberships(OTHER, continuation=MEMBERSHIP_CONTINUATION)],
            "classroom-student-membership-unverified",
        )

    def test_course_state_wrong_id_private_fields_and_full_name_drift(self):
        for row in (
            course(id=OTHER),
            course(courseState="ARCHIVED"),
            course(enrollmentCode="private"),
            course(ownerId="another-user"),
            course(gradebookSettings={}),
        ):
            self.refused([verified(), memberships(COURSE), metadata(row)], "classroom-course-mismatch")
        self.refused(prefix() + [page([]), metadata(course(name="Changed"))], "classroom-course-changed")
        self.refused(
            [
                verified(),
                memberships(COURSE),
                metadata(course(name="X" * 512 + "old")),
                page([]),
                metadata(course(name="X" * 512 + "new")),
            ],
            "classroom-course-changed",
        )

    def test_coursework_membership_published_and_closed_metadata_shape(self):
        for row in (
            work(courseId=OTHER),
            work(state="DRAFT"),
            work(state="DELETED"),
            work(description="body"),
            work(materials=[]),
            work(maxPoints=100),
            work(studentSubmissions=[]),
            work(assigneeMode="INDIVIDUAL_STUDENTS"),
            work(multipleChoiceQuestion={"choices": ["private answer"]}),
            work(creatorUserId="another-user"),
            work(workType="UNKNOWN"),
            work(dueTime={"hours": 14}),
        ):
            self.refused(prefix() + [page([row])], "classroom-coursework-mismatch")
        self.refused(prefix() + [page([work(), work()])], "classroom-page-mismatch")
        self.refused(prefix() + [page([work(), work(SECOND), work(OTHER)])], "classroom-response-limit")
        self.refused(
            prefix() + [provider(WORK_PATH, {"courseWork": [], "nextPageToken": " "})],
            "classroom-response-invalid",
        )

    def test_due_partial_invalid_calendar_and_clock_values(self):
        for row in (
            work(dueDate={"year": 2026, "month": 2, "day": 29}),
            work(dueDate={"year": 2026, "month": 12}),
            work(dueDate={"year": True, "month": 12, "day": 2}),
        ):
            self.refused(prefix() + [page([row])], "classroom-due-date-invalid")
        for clock in (
            {"hours": 24},
            {"minutes": 60},
            {"seconds": 60},
            {"nanos": 1000000000},
            {"hours": True},
            {"timeZone": "America/Chicago"},
        ):
            self.refused(
                prefix() + [page([work(dueDate={"year": 2026, "month": 12, "day": 2}, dueTime=clock)])],
                "classroom-due-time-invalid",
            )

    def test_errors_bounds_no_retry_or_redirect_and_grant_revocation(self):
        for step, code in (
            (metadata(status=429), "classroom-rate-limited"),
            (
                metadata(status=302, headers={"Location": "https://example.test/other"}),
                "classroom-http-error",
            ),
            (metadata(b'{"id":"x","id":"y"}'), "classroom-response-invalid"),
            (metadata(b" " * (p.MAX_RESPONSE + 1)), "classroom-response-limit"),
        ):
            self.refused([verified(), memberships(COURSE), step], code)
        self.refused(
            prefix() + [page([], hook=lambda: setattr(self, "allowed", False))], "permission-revoked"
        )
        self.allowed = True
        self.refused(
            prefix()
            + [page([], hook=lambda: setattr(self, "grant", replace(self.grant, course_ids=(OTHER,))))],
            "classroom-connection-changed",
        )

    def test_pre_dispatch_exact_course_scope_and_literal_plan(self):
        exact = f'Read Google Classroom coursework from course ID "{COURSE}" limit 2'
        self.assertEqual(plan.exact_arguments(exact, p.COURSEWORK_LIST), PAGE_ARGS)
        self.assertNotIn(COURSE, plan.mask_literals(exact))
        self.assertEqual(
            plan.exact_arguments(f"Show Google Classroom metadata for course ID {COURSE}.", p.COURSE_GET),
            META_ARGS,
        )
        for text in (
            exact + " and submit it",
            exact.replace(COURSE, "d:alias"),
            exact.replace(COURSE, "https://example.test"),
            exact.replace("limit 2", "limit 26"),
        ):
            self.assertIsNone(plan.exact_arguments(text, p.COURSEWORK_LIST))
        self.refused([], "classroom-course-not-admitted", p.COURSE_GET, {"course_id": OTHER})
        self.refused([], "invalid-arguments", p.COURSE_GET, {"course_id": "d:alias"})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"max_results": True})
        self.grant = replace(
            self.grant, scopes=p.SCOPES | {"https://www.googleapis.com/auth/classroom.rosters.readonly"}
        )
        self.refused([], "classroom-scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES, expires_at=NOW)
        self.refused([], "classroom-reconnect-required")

    def test_generic_durable_connector_construction_refused_without_transient_host(self):
        with self.assertRaisesRegex(ProviderError, "classroom-transient-host-required"):
            p.GoogleClassroomConnector(ACCOUNT, SUBJECT, 7, 3, lambda _: self.fail("grant lookup"))

    def test_transient_only_even_positive_cache_header_and_durable_audit_no_data(self):
        for headers in ({"Cache-Control": "no-store"}, {"Cache-Control": "public,max-age=3600"}, None):
            with self.fixture(page_reads([work()], headers=headers)) as (connector, _):
                evidence = self.execute(connector)
            self.assertEqual(evidence.data["metadata_retention"], p.RETENTION)
            audit = p.durable_audit_receipt(p.COURSEWORK_LIST, PAGE_ARGS, evidence)
            self.assertEqual(
                audit,
                {
                    "provider": p.PROVIDER,
                    "operation": p.COURSEWORK_LIST,
                    "verified": True,
                    "retrieved_at": evidence.retrieved_at,
                    "provider_metadata_persisted": False,
                },
            )
            for private in (
                COURSE,
                WORK,
                SUBJECT,
                PRIVATE_COURSE,
                PRIVATE_TITLE,
                TOKEN,
                "coursework_count",
                "sha256",
            ):
                self.assertNotIn(private, json.dumps(audit))
            self.assertIsNone(p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, audit))

    def test_transient_display_closed_detached_projection_no_provider_identifiers(self):
        with self.fixture(
            page_reads([work(dueDate={"year": 2026, "month": 12, "day": 2}, dueTime={"hours": 13})])
        ) as (connector, _):
            evidence = self.execute(connector)
        display = p.transient_display(p.COURSEWORK_LIST, PAGE_ARGS, evidence)
        self.assertEqual(
            set(display),
            {
                "metadata_retention",
                "course",
                "coursework_retrieved",
                "coursework",
                "coursework_count",
                "max_results",
                "coverage",
                "complete",
                "partial_reason",
            },
        )
        self.assertEqual(set(display["course"]), {"name", "state", "updated_at"})
        self.assertEqual(
            set(display["coursework"][0]),
            {"title", "state", "work_type", "updated_at", "due_date_utc", "due_time_utc"},
        )
        for private in (
            COURSE,
            WORK,
            SUBJECT,
            TOKEN,
            "sha256",
            "grant_namespace",
            "connection_revision",
            "identity_before",
            "enrollment_before",
        ):
            self.assertNotIn(private, json.dumps(display))
        display["coursework"][0]["title"]["text"] = "tampered"
        self.assertEqual(evidence.data["coursework"][0]["title"]["text"], PRIVATE_TITLE)
        serialized = asdict(evidence)
        serialized["data"]["metadata_retention"] = "persistent"
        self.assertIsNone(p.transient_display(p.COURSEWORK_LIST, PAGE_ARGS, serialized))
        with self.fixture(meta_reads()) as (connector, _):
            evidence = self.execute(connector, p.COURSE_GET, META_ARGS)
        self.assertEqual(
            set(p.transient_display(p.COURSE_GET, META_ARGS, evidence)),
            {"metadata_retention", "course", "coursework_retrieved"},
        )

    def test_forged_receipt_and_serialized_host_epoch_refusal(self):
        with self.fixture(page_reads([work()])) as (connector, _):
            evidence = self.execute(connector)
        serialized = asdict(evidence)
        serialized["data"]["task_epoch"] = 0
        self.assertIsNotNone(p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, serialized))
        self.assertIsNotNone(p.durable_audit_receipt(p.COURSEWORK_LIST, PAGE_ARGS, serialized))
        for field, value in (
            ("metadata_retention", "persistent"),
            ("grades_retrieved", True),
            ("enrollment_after", {}),
            ("coursework_count", 7),
        ):
            forged = json.loads(json.dumps(serialized))
            forged["data"][field] = value
            self.assertIsNone(p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, forged))
            self.assertIsNone(p.durable_audit_receipt(p.COURSEWORK_LIST, PAGE_ARGS, forged))
        serialized["data"]["coursework"][0]["course_id"] = OTHER
        self.assertIsNone(p.render_classroom_receipt(p.COURSEWORK_LIST, PAGE_ARGS, serialized))


if __name__ == "__main__":
    unittest.main()
