"""Actual disposable Google Forms identity and strictly field-masked metadata HTTP."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import google_forms_provider as p, google_forms_plan as plan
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

TOKEN = "synthetic-forms-fixture-never-real"
FORM = "1Fixture_Form-ID_A"
OTHER = "1Fixture_Other-ID_B"
FORM_PATH = "/v1/forms/" + FORM
META_ARGS = {"form_id": FORM}
PRIVATE_TITLE = "Private event <img src=x>"
PRIVATE_DOCUMENT = "Private Drive document <script>literal</script>"
PRIVATE_DOMAIN = "example-school.test"


def verified(**changes):
    return identity(**({"email_verified": True, "hd": PRIVATE_DOMAIN} | changes))


def form(**changes):
    return {
        "formId": FORM,
        "info": {"title": PRIVATE_TITLE, "documentTitle": PRIVATE_DOCUMENT},
        "publishSettings": {"publishState": {"isPublished": True, "isAcceptingResponses": False}},
    } | changes


def metadata(value=None, **kwargs):
    return provider(FORM_PATH, form() if value is None else value, **kwargs)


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
                ("forms.googleapis.com", FORM_PATH),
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
            raise AssertionError("unexpected Google Forms request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class GoogleFormsProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.GoogleFormsGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, 7, 3, p.SCOPES, (FORM,), TOKEN, NOW + 600
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                connector = p.GoogleFormsConnector(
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
                    call["params"], {} if call["path"] == IDENTITY_PATH else {"fields": [p.FORM_FIELDS]}
                )
        finally:
            server.close()

    def execute(self, connector, args=META_ARGS, operation=p.FORM_GET):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector)

    def test_four_exact_reads_and_distinct_title_publication_metadata(self):
        with self.fixture(reads()) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls], [IDENTITY_PATH, FORM_PATH, FORM_PATH, IDENTITY_PATH]
            )
        data = evidence.data
        self.assertEqual(data["form"]["title"]["text"], PRIVATE_TITLE)
        self.assertEqual(data["form"]["document_title"]["text"], PRIVATE_DOCUMENT)
        self.assertIs(data["form"]["published"], True)
        self.assertIs(data["form"]["accepting_responses"], False)
        self.assertFalse(data["ownership_verified"])
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, data))
        for secret in (PRIVATE_DOMAIN, "ignored@example.test", TOKEN):
            self.assertNotIn(secret, json.dumps(data))

    def test_legacy_omitted_publication_and_partial_boolean_unknown(self):
        for value, expected in (
            ({"formId": FORM, "info": {"title": ""}}, (None, None)),
            (form(publishSettings={}), (None, None)),
            (form(publishSettings={"publishState": {"isPublished": True}}), (True, None)),
            (form(publishSettings={"publishState": {"isAcceptingResponses": True}}), (None, True)),
            (
                form(publishSettings={"publishState": {"isPublished": False, "isAcceptingResponses": False}}),
                (False, False),
            ),
        ):
            with self.subTest(expected=expected), self.fixture(reads(value)) as (connector, _):
                evidence = self.execute(connector)
                display = p.transient_display(p.FORM_GET, META_ARGS, evidence)
                self.assertEqual(
                    (display["form"]["published"], display["form"]["accepting_responses"]), expected
                )
        with self.fixture(
            reads({"formId": FORM, "info": {"title": "", "documentTitle": PRIVATE_DOCUMENT}})
        ) as (connector, _):
            display = p.transient_display(p.FORM_GET, META_ARGS, self.execute(connector))
            self.assertEqual(display["form"]["title"], {"text": "", "characters": 0, "truncated": False})

    def test_fail_closed_extra_content_wrong_id_invalid_metadata_and_publication_contradiction(self):
        for value, code in (
            (form(formId=OTHER), "form-mismatch"),
            (form(items=[]), "form-mismatch"),
            (form(responderUri="private link"), "form-mismatch"),
            (form(linkedSheetId="private sheet"), "form-mismatch"),
            (form(info={"title": "title", "description": "private description"}), "response-invalid"),
            (form(info={"title": None}), "response-invalid"),
            (form(info={}), "response-invalid"),
            (form(info={"title": "x" * 4097}), "response-invalid"),
            (
                form(publishSettings={"publishState": {"isPublished": False, "isAcceptingResponses": True}}),
                "publication-contradiction",
            ),
            (form(publishSettings={"publishState": {"isPublished": 1}}), "response-invalid"),
            (form(publishSettings={"other": True}), "response-invalid"),
        ):
            with self.subTest(code=code):
                self.refused([verified(), metadata(value)], code)

    def test_metadata_changed_full_clipped_tail_and_publication_state(self):
        for before, after in (
            (form(info={"title": "X" * 600 + "A"}), form(info={"title": "X" * 600 + "B"})),
            (
                form(),
                form(publishSettings={"publishState": {"isPublished": True, "isAcceptingResponses": True}}),
            ),
        ):
            self.refused([verified(), metadata(before), metadata(after)], "form-changed")

    def test_pre_and_post_identity_checks_and_provider_refusal(self):
        self.refused([verified(sub="different-owner")], "identity-mismatch")
        self.refused(
            [verified(), metadata(), metadata(), verified(email_verified=False)], "identity-mismatch"
        )
        self.refused([verified(), metadata({}, status=403)], "access-denied")
        self.refused([verified(), metadata({}, status=404)], "form-not-found")
        self.refused([verified(), metadata({}, status=429)], "rate-limited")
        self.refused(
            [verified(), metadata({}, status=302, headers={"Location": "https://invalid.test"})], "http-error"
        )

    def test_transient_gate_unadmitted_and_expiry_no_requests(self):
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.GoogleFormsConnector(ACCOUNT, SUBJECT, 7, 3, lambda _: self.grant)
        with self.fixture([]) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "form-not-admitted"):
                self.execute(connector, {"form_id": OTHER})
            with self.assertRaises(ProviderError):
                self.execute(connector, {"form_id": FORM}, "forms.responses.list")
            for invalid in (
                "https://docs.google.com/forms/d/" + FORM,
                FORM + "/responses",
                "../" + FORM,
                FORM + "?a=b",
            ):
                with self.assertRaises(ProviderError):
                    self.execute(connector, {"form_id": invalid})
            self.grant = replace(
                self.grant, scopes=p.SCOPES | {"https://www.googleapis.com/auth/forms.responses.readonly"}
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
        with self.fixture(
            reads(form(info={"title": PRIVATE_TITLE + "X" * 600, "documentTitle": PRIVATE_DOCUMENT}))
        ) as (connector, _):
            evidence = self.execute(connector)
        serialized = asdict(evidence)
        serialized["data"]["task_epoch"] = 0
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, serialized["data"]))
        audit = p.durable_audit_receipt(p.FORM_GET, META_ARGS, serialized)
        display = p.transient_display(p.FORM_GET, META_ARGS, serialized)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertIs(audit["provider_metadata_persisted"], False)
        self.assertEqual(display["form"]["title"]["text"], (PRIVATE_TITLE + "X" * 600)[:512])
        self.assertIs(display["form"]["title"]["truncated"], True)
        for forbidden in (FORM, SUBJECT, PRIVATE_TITLE, PRIVATE_DOCUMENT, "sha256"):
            self.assertNotIn(forbidden, json.dumps(audit))
        for forbidden in (FORM, SUBJECT, "sha256", "connection_revision", "grant_namespace"):
            self.assertNotIn(forbidden, json.dumps(display))
        self.assertNotIn(PRIVATE_TITLE, p.render_forms_receipt(p.FORM_GET, META_ARGS, serialized))
        display["form"]["title"]["text"] = "changed"
        self.assertNotEqual(display["form"], serialized["data"]["form"])
        for changes in (
            {"ownership_verified": True},
            {"responses_retrieved": True},
            {"task_epoch": True},
            {"unexpected": "raw"},
        ):
            forged = serialized | {"data": serialized["data"] | changes}
            self.assertIsNone(p.durable_audit_receipt(p.FORM_GET, META_ARGS, forged))
            self.assertFalse(plan.receipt_matches(self.grant, META_ARGS, forged["data"]))

    def test_literal_plan_not_guessed_or_broadened(self):
        phrase = "Read Google Forms metadata for form ID " + FORM
        self.assertEqual(plan.exact_arguments(phrase, p.FORM_GET), META_ARGS)
        self.assertEqual(
            plan.exact_arguments(
                'Check my Google Forms form metadata for form ID "' + FORM + '".', p.FORM_GET
            ),
            META_ARGS,
        )
        self.assertNotIn(FORM, plan.mask_literals(phrase))
        self.assertTrue(plan.matches_admitted(self.grant, META_ARGS))
        self.assertFalse(plan.matches_admitted(self.grant, {"form_id": OTHER}))
        for text in (
            "Read my event form",
            phrase + " and send",
            phrase + "/responses",
            phrase.lower().replace("form-id", "form-id/"),
        ):
            self.assertIsNone(plan.exact_arguments(text, p.FORM_GET))
