"""Actual disposable Google Chat identity and strictly field-masked metadata HTTP."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import google_chat_provider as p, google_chat_plan as plan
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

TOKEN = "synthetic-chat-fixture-never-real"
SPACE = "1Fixture_Form-ID_A"
OTHER = "1Fixture_Other-ID_B"
SPACE_PATH = "/v1/spaces/" + SPACE
META_ARGS = {"space_id": SPACE}
PRIVATE_TITLE = "Private group <img src=x> नमस्ते"
CREATED = "2026-11-28T08:00:00.123Z"
PRIVATE_DOMAIN = "example-school.test"


def verified(**changes):
    return identity(**({"email_verified": True, "hd": PRIVATE_DOMAIN} | changes))


def space(**changes):
    return {
        "name": "spaces/" + SPACE,
        "spaceType": "SPACE",
        "displayName": PRIVATE_TITLE,
        "createTime": CREATED,
    } | changes


def metadata(value=None, **kwargs):
    return provider(SPACE_PATH, space() if value is None else value, **kwargs)


def reads(value=None, after=None, user_after=None):
    return [
        verified(),
        metadata(value),
        metadata(value if after is None else after),
        verified() if user_after is None else user_after,
    ]


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or (parsed.netloc, parsed.path)
            not in {
                ("openidconnect.googleapis.com", IDENTITY_PATH),
                ("chat.googleapis.com", SPACE_PATH),
            }
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Google Chat request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class GoogleChatProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.GoogleChatGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, 7, 3, p.SCOPES, (SPACE,), TOKEN, NOW + 600
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                connector = p.GoogleChatConnector(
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
                self.assertEqual(
                    call["params"], {} if call["path"] == IDENTITY_PATH else {"fields": [p.SPACE_FIELDS]}
                )
        finally:
            server.close()

    def execute(self, connector, args=META_ARGS, operation=p.SPACE_GET):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector)

    def test_four_exact_reads_and_named_space_metadata(self):
        with self.fixture(reads()) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [IDENTITY_PATH, SPACE_PATH, SPACE_PATH, IDENTITY_PATH],
            )
        data = evidence.data
        self.assertEqual(
            data["space"],
            {"space_id": SPACE, "display_name": PRIVATE_TITLE, "space_type": "SPACE", "created_at": CREATED},
        )
        self.assertFalse(data["ownership_verified"])
        self.assertFalse(data["user_membership_verified"])
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, data))
        for secret in (PRIVATE_DOMAIN, "ignored@example.test", TOKEN):
            self.assertNotIn(secret, json.dumps(data))

    def test_missing_creation_is_unknown(self):
        value = space()
        value.pop("createTime")
        with self.fixture(reads(value)) as (connector, _):
            display = p.transient_display(p.SPACE_GET, META_ARGS, self.execute(connector))
            self.assertEqual(display["space"]["display_name"], PRIVATE_TITLE)
            self.assertIsNone(display["space"]["created_at"])

    def test_fail_closed_extra_content_wrong_id_and_non_named_space(self):
        for value, code in (
            (space(name="spaces/" + OTHER), "space-mismatch"),
            (space(name=SPACE), "space-mismatch"),
            (space(spaceType="DIRECT_MESSAGE"), "space-mismatch"),
            (space(spaceType="GROUP_CHAT"), "space-mismatch"),
            (space(spaceDetails={"description": "private"}), "space-mismatch"),
            (space(spaceUri="private link"), "space-mismatch"),
            (space(membershipCount={}), "space-mismatch"),
            (space(displayName=None), "response-invalid"),
            (space(displayName=""), "response-invalid"),
            (space(displayName="x" * 129), "response-invalid"),
            (space(createTime="not a date"), "response-invalid"),
            (space(createTime="2026-11-28T08:00:00+02:00"), "response-invalid"),
        ):
            with self.subTest(code=code):
                self.refused([verified(), metadata(value)], code)

    def test_changed_space_title_or_timestamp(self):
        for before, after in (
            (space(), space(displayName="Changed")),
            (space(), space(createTime="2026-11-28T08:00:01Z")),
        ):
            self.refused([verified(), metadata(before), metadata(after)], "space-changed")

    def test_pre_and_post_identity_checks_and_provider_refusal(self):
        self.refused([verified(sub="different-owner")], "identity-mismatch")
        self.refused(
            [verified(), metadata(), metadata(), verified(email_verified=False)], "identity-mismatch"
        )
        self.refused([verified(), metadata({}, status=403)], "access-denied")
        self.refused([verified(), metadata({}, status=404)], "space-not-found")
        self.refused([verified(), metadata({}, status=429)], "rate-limited")
        self.refused(
            [verified(), metadata({}, status=302, headers={"Location": "https://invalid.test"})], "http-error"
        )

    def test_managed_account_positive_domain_and_stable_identity(self):
        personal = identity(email_verified=True)
        self.refused([personal], "identity-mismatch")
        self.refused([verified(hd="bad/domain")], "identity-mismatch")
        self.refused([verified(hd="")], "response-invalid")
        self.refused(
            [verified(), metadata(), metadata(), verified(hd="other-school.test")], "identity-mismatch"
        )
        self.refused([verified(), metadata(), metadata(), personal], "identity-mismatch")

    def test_transient_gate_unadmitted_and_expiry_no_requests(self):
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.GoogleChatConnector(ACCOUNT, SUBJECT, 7, 3, lambda _: self.grant)
        with self.fixture([]) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "space-not-admitted"):
                self.execute(connector, {"space_id": OTHER})
            with self.assertRaises(ProviderError):
                self.execute(connector, {"space_id": SPACE}, "chat.messages.list")
            for invalid in (
                "https://mail.google.com/chat/space/" + SPACE,
                SPACE + "/messages",
                "../" + SPACE,
                SPACE + "?a=b",
            ):
                with self.assertRaises(ProviderError):
                    self.execute(connector, {"space_id": invalid})
            self.grant = replace(
                self.grant, scopes=p.SCOPES | {"https://www.googleapis.com/auth/chat.messages.readonly"}
            )
            with self.assertRaisesRegex(ProviderError, "scope-missing-or-unapproved"):
                self.execute(connector)
            self.grant = replace(self.grant, scopes=p.SCOPES, expires_at=NOW)
            with self.assertRaisesRegex(ProviderError, "reconnect-required"):
                self.execute(connector)

    def test_mid_response_permission_revoke_and_grant_change(self):
        def revoke():
            self.allowed = False

        self.refused([verified(), metadata(hook=revoke)], "permission-revoked")
        self.allowed = True

        def change():
            self.grant = replace(self.grant, account_epoch=4)

        self.refused([verified(), metadata(hook=change)], "connection-changed")

    def test_strict_receipt_detached_display_audit_and_serialized_shape(self):
        with self.fixture(reads()) as (connector, _):
            evidence = self.execute(connector)
        serialized = asdict(evidence)
        serialized["data"]["task_epoch"] = 0
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, serialized["data"]))
        audit = p.durable_audit_receipt(p.SPACE_GET, META_ARGS, serialized)
        display = p.transient_display(p.SPACE_GET, META_ARGS, serialized)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertIs(audit["provider_metadata_persisted"], False)
        self.assertEqual(display["space"]["display_name"], PRIVATE_TITLE)
        for forbidden in (SPACE, SUBJECT, PRIVATE_TITLE, CREATED, "sha256"):
            self.assertNotIn(forbidden, json.dumps(audit))
        for forbidden in (SPACE, SUBJECT, "sha256", "connection_revision", "grant_namespace"):
            self.assertNotIn(forbidden, json.dumps(display))
        self.assertNotIn(PRIVATE_TITLE, p.render_chat_receipt(p.SPACE_GET, META_ARGS, serialized))
        display["space"]["display_name"] = "changed"
        self.assertNotEqual(display["space"], serialized["data"]["space"])
        for changes in (
            {"ownership_verified": True},
            {"messages_retrieved": True},
            {"task_epoch": True},
            {"unexpected": "raw"},
        ):
            forged = serialized | {"data": serialized["data"] | changes}
            self.assertIsNone(p.durable_audit_receipt(p.SPACE_GET, META_ARGS, forged))
            self.assertFalse(plan.receipt_matches(self.grant, META_ARGS, forged["data"]))

    def test_literal_plan_not_guessed_or_broadened(self):
        phrase = "Read Google Chat metadata for space ID " + SPACE
        self.assertEqual(plan.exact_arguments(phrase, p.SPACE_GET), META_ARGS)
        self.assertEqual(
            plan.exact_arguments(
                'Check my Google Chat space metadata for space ID "' + SPACE + '".', p.SPACE_GET
            ),
            META_ARGS,
        )
        self.assertNotIn(SPACE, plan.mask_literals(phrase))
        self.assertTrue(plan.matches_admitted(self.grant, META_ARGS))
        self.assertFalse(plan.matches_admitted(self.grant, {"space_id": OTHER}))
        for text in (
            "Read my named space",
            phrase + " and send",
            phrase + "/messages",
            phrase.lower().replace("form-id", "form-id/"),
        ):
            self.assertIsNone(plan.exact_arguments(text, p.SPACE_GET))
