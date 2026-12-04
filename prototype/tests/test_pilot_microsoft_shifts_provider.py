"""Microsoft Shifts exact reviewed group plan, actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import json
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import microsoft_shifts_provider as p
from imperium.pilot.microsoft_shifts_connection import MicrosoftShiftsConnectionStore
from imperium.pilot.microsoft_shifts_plan import exact_arguments, mask_literals, matches_admitted
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "11111111-1111-1111-1111-111111111111"
TENANT = "22222222-2222-2222-2222-222222222222"
TEAM = "33333333-3333-3333-3333-333333333333"
CLIENT = "44444444-4444-4444-4444-444444444444"
APP = "55555555-5555-5555-5555-555555555555"
SHIFT = "SHFT_ca485cdd-a42c-4b93-9e6a-6fa54fd45fe1"
OTHER = "SHFT_66666666-6666-6666-6666-666666666666"
TOKEN = "synthetic-shifts-oauth-example"
PRIVATE = "Private discarded activity and notes"
TEAM_URL = p.API + "/teams/" + TEAM
STAMP = "2026-11-12T18:36:49.2407981Z"
START = "2026-11-30T13:00:00Z"
END = "2026-11-30T21:00:00Z"
NOW = 1795899600.0
EXACT = f'Read Microsoft Shifts metadata for team ID "{TEAM}" shift ID "{SHIFT}"'
ARGS = {"team_id": TEAM, "shift_id": SHIFT}
ME = "/v1.0/me"
ORGANIZATION = "/v1.0/organization"
SHIFT_PATH = "/v1.0/teams/" + TEAM + "/schedule/shifts/" + SHIFT


def identity(**changes):
    return provider(
        ME,
        {
            "id": SUBJECT,
            "userType": "Member",
            "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#users/$entity",
        }
        | changes,
    )


def organization(**changes):
    return provider(
        ORGANIZATION,
        {
            "value": [{"id": TENANT}],
            "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#organization",
        }
        | changes,
    )


def metadata(**changes):
    return provider(
        SHIFT_PATH,
        {
            "id": SHIFT,
            "userId": SUBJECT,
            "createdBy": {"user": {"id": APP, "displayName": PRIVATE}},
            "createdDateTime": "2026-11-12T18:36:49.240798Z",
            "lastModifiedDateTime": STAMP,
            "lastModifiedBy": {"user": {"id": APP, "displayName": PRIVATE}},
            "schedulingGroupId": "TAG_55555555-5555-5555-5555-555555555555",
            "draftShift": None,
            "isStagedForDeletion": False,
            "sharedShift": {
                "displayName": PRIVATE,
                "notes": PRIVATE,
                "activities": [{"displayName": PRIVATE}],
                "theme": "blue",
                "startDateTime": START,
                "endDateTime": END,
            },
            "@odata.etag": "fixture-etag",
        }
        | changes,
    )


def sequence():
    return [identity(), organization(), metadata(), metadata(), identity(), organization()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "tenant_id": TENANT,
        "team_id": TEAM,
        "client_id": CLIENT,
        "shift_ids": [SHIFT],
        "entitlement": p.ENTITLEMENT,
        "scopes": sorted(p.SCOPES),
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        if (
            method != "GET"
            or split.scheme != "https"
            or split.netloc != "graph.microsoft.com"
            or split.path not in (ME, ORGANIZATION, SHIFT_PATH)
            or split.query
            or split.fragment
            or self.trust_env
            or self.verify is not True
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(k in kwargs for k in ("json", "data", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + split.path, **kwargs
        )


def check_calls(calls):
    assert [c["path"] for c in calls] == [x[0] for x in sequence()]
    for call in calls:
        assert (
            call["params"]
            == (
                {"$select": ["id,userType"]}
                if call["path"] == ME
                else {"$select": ["id"]}
                if call["path"] == ORGANIZATION
                else {}
            )
            and call["method"] == "GET"
            and call["authorization"] == "Bearer " + TOKEN
            and call["cookie"] is None
        )


class ShiftsProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = MicrosoftShiftsConnectionStore(
            Path(tmp.name),
            Fernet.generate_key(),
            current_epoch=lambda _: self.epoch,
            on_change=change,
            clock=lambda: NOW,
        )
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, grant=None):
        server = FixtureServer(responses)
        server.thread.start()
        with LocalSession(server) as session:
            connector = p.MicrosoftShiftsConnector(
                ACCOUNT,
                SUBJECT,
                TENANT,
                TEAM,
                CLIENT,
                self.grant.revision,
                self.grant.account_epoch,
                lambda _: self.grant if grant is None else grant,
                transient_output=True,
                session=session,
                clock=lambda: NOW,
            )
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertFalse(server.responses)

    def test_exact_shift_metadata_and_independent_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.SHIFT_GET), ARGS)
        self.assertNotIn(TEAM, mask_literals(EXACT))
        self.assertNotIn(SHIFT, mask_literals(EXACT))
        self.assertTrue(matches_admitted(self.grant, ARGS))
        self.assertFalse(matches_admitted(self.grant, ARGS | {"team_id": CLIENT}))
        with self.fixture(sequence()) as (server, connector):
            evidence = connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            display = p.transient_display(p.SHIFT_GET, ARGS, evidence)
            self.assertEqual(
                display,
                {
                    "metadata_retention": "transient-only",
                    "shift": {"start_at": START, "end_at": END, "modified_at": STAMP},
                    "ownership_verified": False,
                    "team_membership_verified": False,
                    "attendance_verified": False,
                },
            )
            for v in (PRIVATE, APP, TEAM_URL):
                self.assertNotIn(v, json.dumps(evidence.data))
            self.assertEqual(evidence.data["shift_before"]["sha256"], evidence.data["shift_after"]["sha256"])
            audit = p.durable_audit_receipt(p.SHIFT_GET, ARGS, evidence)
            for v in (PRIVATE, TEAM_URL, SUBJECT, TENANT, TEAM, CLIENT, APP, SHIFT):
                self.assertNotIn(v, json.dumps(audit))
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_identity_tenant_assignment_or_changed_shift(self):
        bad = "66666666-6666-6666-6666-666666666666"
        other = metadata()[1]["sharedShift"] | {"endDateTime": "2026-11-30T22:00:00Z"}
        for responses in (
            [identity(id=bad)],
            [identity(userType="Guest")],
            [identity(userType=None)],
            [identity(), organization(value=[{"id": bad}])],
            [identity(), organization(value=[{"id": TENANT}, {"id": bad}])],
            [identity(), organization(**{"@odata.nextLink": "https://invalid.example"})],
            [identity(), organization(), metadata(id=OTHER)],
            [identity(), organization(), metadata(userId=bad)],
            [identity(), organization(), metadata(), metadata(sharedShift=other)],
            [identity(), organization(), metadata(), metadata(**{"@odata.etag": "changed"})],
            [identity(), organization(), metadata(), metadata(), identity(id=bad)],
            [
                identity(),
                organization(),
                metadata(),
                metadata(),
                identity(),
                organization(value=[{"id": bad}]),
            ],
        ):
            with self.fixture(responses) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: True)

    def test_non_shared_or_uncertain_shift_denied(self):
        shared = metadata()[1]["sharedShift"]
        for change in (
            {"draftShift": {}},
            {"draftShift": {"notes": PRIVATE}},
            {"isStagedForDeletion": True},
            {"isStagedForDeletion": None},
            {"sharedShift": None},
            {"sharedShift": {}},
            {"sharedShift": shared | {"startDateTime": "bad"}},
            {"sharedShift": shared | {"startDateTime": END}},
            {"sharedShift": shared | {"startDateTime": "2026-11-30T14:00:00+05:00"}},
            {"lastModifiedDateTime": "bad"},
            {"coworkers": [{"id": APP}]},
            {"@odata.nextLink": "https://invalid.example"},
        ):
            with (
                self.fixture([identity(), organization(), metadata(**change)]) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: True)

    def test_invalid_grants_and_target_no_http(self):
        for change in (
            {"subject": TENANT},
            {"tenant_id": p.PERSONAL_TENANT},
            {"team_id": CLIENT},
            {"client_id": TEAM},
            {"scopes": self.grant.scopes | {"Schedule.ReadWrite.All"}},
            {"scopes": frozenset({"User.Read", "Group.Read.All"})},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + 7201},
            {"shift_ids": (OTHER,)},
            {"entitlement": "unknown"},
        ):
            with (
                self.fixture([], replace(self.grant, **change)) as (_, connector),
                self.assertRaises(p.ProviderError),
            ):
                connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: True)
        for target in ("https://invalid.example/" + SHIFT, "../" + SHIFT, "a,b", SHIFT + "1"):
            self.assertIsNone(
                exact_arguments(
                    f'Read Microsoft Shifts metadata for team ID "{TEAM}" shift ID "{target}"', p.SHIFT_GET
                )
            )
        for args in (ARGS | {"team_id": CLIENT}, ARGS | {"shift_id": OTHER}):
            with self.fixture([]) as (_, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.SHIFT_GET, args, "fixture", lambda: True)
        with self.fixture([]) as (_, connector), self.assertRaises(p.ProviderError):
            connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: False)

    def test_receipt_projection_and_ignored_raw_fields(self):
        changes = {
            "createdBy": {"user": {"displayName": "discarded-other-coworker"}},
            "sharedShift": metadata()[1]["sharedShift"] | {"notes": "discarded-new-note"},
        }
        with self.fixture(
            [identity(), organization(), metadata(), metadata(**changes), identity(), organization()]
        ) as (_, connector):
            evidence = connector.execute(p.SHIFT_GET, ARGS, "fixture", lambda: True)
            for excluded in ("discarded-other-coworker", "discarded-new-note", PRIVATE, APP):
                self.assertNotIn(excluded, json.dumps(evidence.data))
            self.assertEqual(evidence.data["shift_before"]["sha256"], evidence.data["shift_after"]["sha256"])
            self.assertIsNone(p.transient_display(p.SHIFT_GET, ARGS | {"team_id": CLIENT}, evidence))
            self.assertIsNone(
                p.transient_display(
                    p.SHIFT_GET, ARGS, replace(evidence, data=evidence.data | {"attendance_verified": True})
                )
            )
