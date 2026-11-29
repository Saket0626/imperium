"""Actual disposable Graph HTTP for exact standard Teams channel metadata."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from urllib.parse import quote, urlsplit
import requests
from imperium.pilot import microsoft_teams_provider as p, microsoft_teams_plan as plan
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

TOKEN = "synthetic-teams-fixture-not-a-real-token"
TEAM = "abcdefab-1111-2222-3333-abcdefabcdef"
OTHER_TEAM = "deadbeef-1111-2222-3333-abcdefabcdef"
CHANNEL = "19:Fixture_Channel-AbC@thread.tacv2"
OTHER = "19:OtherFixture@thread.tacv2"
ARGS = {"team_id": TEAM, "channel_id": CHANNEL}
PATH = "/v1.0/teams/" + TEAM + "/channels/" + quote(CHANNEL, safe="")
NAME = 'Private <script>alert("fixture")</script> नमस्ते'
CREATED = "2026-11-28T08:00:00.123Z"
REQUEST_ID = "45678901-4567-4567-4567-4567890123de"


def channel(**changes):
    return {
        "id": CHANNEL,
        "displayName": NAME,
        "membershipType": "standard",
        "isArchived": False,
        "createdDateTime": CREATED,
        "tenantId": TENANT,
    } | changes


def result(value=None, **kw):
    return response(PATH, channel() if value is None else value, params={"$select": [p.CHANNEL_FIELDS]}, **kw)


def reads():
    return identity() + [result(headers={"request-id": REQUEST_ID})] + identity()


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kw):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.path not in {ME_PATH, ORG_PATH, PATH}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or kw.get("allow_redirects") is not False
            or kw.get("stream") is not True
            or any(k in kw for k in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Teams destination")
        assert 0 < kw["timeout"][0] <= 5 and 0 < kw["timeout"][1] <= 10
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kw
        )


class TeamsProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.MicrosoftTeamsGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            TENANT,
            7,
            3,
            p.SCOPES,
            (p.ChannelBinding(TEAM, CHANNEL),),
            TOKEN,
            NOW + 3600,
        )
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                c = p.MicrosoftTeamsConnector(
                    ACCOUNT,
                    SUBJECT,
                    TENANT,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                )
                yield c, server
                c.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["auth"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
        finally:
            server.close()

    def execute(self, c, args=ARGS):
        return c.execute(p.CHANNEL_GET, args, "fixture", lambda: self.allowed)

    def refused(self, responses, code=None, args=ARGS):
        with self.fixture(responses) as (c, s):
            with self.assertRaises(ProviderError) as error:
                self.execute(c, args)
            if code:
                self.assertEqual(error.exception.code, code)
            return len(s.calls)

    def test_exact_work_channel_get_and_literal_transient_projection_audit(self):
        with self.fixture(reads()) as (c, s):
            e = self.execute(c)
            self.assertEqual([x["path"] for x in s.calls], [ME_PATH, ORG_PATH, PATH, ME_PATH, ORG_PATH])
            self.assertEqual(e.external_id, CHANNEL)
            self.assertTrue(plan.receipt_matches(self.grant, ARGS, e.data))
            self.assertEqual(e.data["channel_response"]["request_id"], REQUEST_ID)
            display = p.transient_display(p.CHANNEL_GET, ARGS, e)
            self.assertEqual(
                display,
                {
                    "metadata_retention": "transient-only",
                    "channel": {
                        "display_name": NAME,
                        "membership_type": "standard",
                        "is_archived": False,
                        "created_at": CREATED,
                    },
                    "user_membership_verified": False,
                    "recipient_authorized": False,
                    "auto_import": False,
                },
            )
            audit = p.durable_audit_receipt(p.CHANNEL_GET, ARGS, e)
            self.assertEqual(
                set(audit),
                {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"},
            )
            self.assertFalse(audit["provider_metadata_persisted"])
            text = p.render_microsoft_teams_receipt(p.CHANNEL_GET, ARGS, e)
            self.assertIn("not your membership", text)
            for secret in (NAME, TEAM, CHANNEL, TOKEN, SUBJECT, TENANT, REQUEST_ID):
                self.assertNotIn(secret, text + json.dumps(audit))
            for secret in (TEAM, CHANNEL, TOKEN, SUBJECT, TENANT, REQUEST_ID):
                self.assertNotIn(secret, json.dumps(display))
            serialized = e.as_dict()
            serialized["data"]["task_epoch"] = 0
            self.assertEqual(p.transient_display(p.CHANNEL_GET, ARGS, serialized), display)

    def test_missing_optional_fields_unknown_not_false(self):
        minimal = channel()
        minimal.pop("isArchived")
        minimal.pop("createdDateTime")
        with self.fixture(identity() + [result(minimal)] + identity()) as (c, _):
            display = p.transient_display(p.CHANNEL_GET, ARGS, self.execute(c))["channel"]
            self.assertIsNone(display["is_archived"])
            self.assertIsNone(display["created_at"])

    def test_requires_transient_work_school_and_exact_independent_grant(self):
        for flag in (None, False, 1, "true"):
            with self.assertRaisesRegex(ProviderError, "transient-host-required"):
                p.MicrosoftTeamsConnector(
                    ACCOUNT, SUBJECT, TENANT, 7, 3, lambda _: self.grant, transient_output=flag
                )
        with self.assertRaises(ProviderError):
            p.MicrosoftTeamsConnector(
                ACCOUNT, SUBJECT, p.PERSONAL_TENANT, 7, 3, lambda _: self.grant, transient_output=True
            )
        for args in (
            ARGS | {"channel_id": OTHER},
            ARGS | {"team_id": OTHER_TEAM},
            ARGS | {"channel_id": CHANNEL.lower()},
            ARGS | {"channel_id": "https://evil.test/path"},
            ARGS | {"channel_id": "../channel"},
            ARGS | {"fields": ["webUrl"]},
            {},
        ):
            self.assertEqual(self.refused([], args=args), 0)
        for changes in (
            {"scopes": p.SCOPES | {"Channel.ReadBasic.All:admin"}},
            {"scopes": p.SCOPES - {"User.Read"}},
            {"expires_at": NOW},
            {"revision": 8},
            {"account_epoch": 4},
            {"subject": WRONG},
            {"tenant_id": WRONG},
        ):
            prior = self.grant
            self.grant = replace(prior, **changes)
            self.assertEqual(self.refused([]), 0)
            self.grant = prior

    def test_reject_private_shared_wrong_tenant_wrong_id_and_extra_fields(self):
        missing = channel()
        missing.pop("tenantId")
        for row in (
            missing,
            channel(tenantId=WRONG),
            channel(id=OTHER),
            channel(membershipType="private"),
            channel(membershipType="shared"),
            channel(membershipType="unknownFutureValue"),
            channel(email="private@example.test"),
            channel(webUrl="https://evil.test"),
            channel(description="private"),
            channel(members=[]),
            channel(messages=[]),
            channel(displayName="x" * 513),
            channel(isArchived=1),
            channel(createdDateTime="unknown"),
            channel(createdDateTime="2026-11-28T08:00:00+02:00"),
        ):
            self.assertEqual(self.refused(identity() + [result(row)]), 3)

    def test_identity_late_scope_revoke_and_changed_grant(self):
        self.assertEqual(self.refused(identity(subject=WRONG)[:1], "microsoft-teams-identity-mismatch"), 1)
        self.assertEqual(self.refused(identity(WRONG), "microsoft-teams-tenant-mismatch"), 2)
        self.assertEqual(
            self.refused(
                identity() + [result()] + identity(subject=WRONG)[:1], "microsoft-teams-identity-mismatch"
            ),
            4,
        )

        def revoke():
            self.allowed = False

        self.assertEqual(self.refused(identity() + [result(hook=revoke)], "permission-revoked"), 3)
        self.allowed = True

        def changed():
            self.grant = replace(self.grant, revision=8)

        self.assertEqual(
            self.refused(identity() + [result(hook=changed)], "microsoft-teams-connection-changed"), 3
        )

    def test_rate_limit_malformed_oversize_redirect_no_retry_or_follow(self):
        for status, code in (
            (401, "microsoft-teams-reconnect-required"),
            (403, "microsoft-teams-access-denied"),
            (404, "microsoft-teams-resource-unavailable"),
            (429, "microsoft-teams-rate-limited"),
            (302, "microsoft-teams-http-error"),
        ):
            self.assertEqual(
                self.refused(
                    identity()
                    + [result(status=status, headers={"Location": "https://evil.test", "Retry-After": "1"})],
                    code,
                ),
                3,
            )
        for raw in (b'{"id":"x","id":"y"}', b'{"id":NaN}', b"x" * (p.MAX_RESPONSE + 1), b"not json"):
            self.assertEqual(self.refused(identity() + [result(raw)]), 3)
        self.assertEqual(self.refused(identity() + [result(headers={"Content-Type": "text/html"})]), 3)
        self.assertEqual(self.refused(identity() + [result(headers={"Content-Encoding": "gzip"})]), 3)

    def test_literal_plan_pair_pins_and_no_forged_membership_or_metadata(self):
        exact = f'Read Microsoft Teams channel metadata for team ID "{TEAM}" channel ID "{CHANNEL}".'
        self.assertEqual(plan.exact_arguments(exact, p.CHANNEL_GET), ARGS)
        self.assertNotIn(TEAM, plan.mask_literals(exact))
        self.assertNotIn(CHANNEL, plan.mask_literals(exact))
        for text in (
            exact + " and send a message",
            f"Read Microsoft Teams channel ID {CHANNEL}",
            f"Read Microsoft Teams channel metadata for team ID {TEAM} channel ID https://evil.test",
        ):
            self.assertIsNone(plan.exact_arguments(text, p.CHANNEL_GET))
        with self.fixture(reads()) as (c, _):
            e = self.execute(c)
        for change in (
            {"user_membership_verified": True},
            {"recipient_authorized": True},
            {"metadata_retention": "durable"},
            {"channel_id": OTHER},
            {"team_id": OTHER_TEAM},
            {"task_epoch": True},
            {"channel": e.data["channel"] | {"web_url": "https://evil.test"}},
        ):
            forged = deepcopy(e.as_dict())
            forged["data"].update(change)
            self.assertFalse(plan.receipt_matches(self.grant, ARGS, forged["data"]))
            self.assertIsNone(p.transient_display(p.CHANNEL_GET, ARGS, forged))
            self.assertIsNone(p.durable_audit_receipt(p.CHANNEL_GET, ARGS, forged))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), ARGS, e.data))


if __name__ == "__main__":
    unittest.main()
