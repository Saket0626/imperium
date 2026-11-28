"""Disposable HTTP only: exact People resource, source and recipient boundary."""

from contextlib import contextmanager
from dataclasses import replace
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import google_contacts_provider as p, google_contacts_plan as plan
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


RESOURCE = "people/cFixture42"
PIN = "private-source-42"
OTHER = "people/cOther43"
TOKEN = "synthetic-contacts-token-never-real"
PATH = "/v1/" + RESOURCE
ARGS = {"resource_name": RESOURCE}


def verified_identity(**changes):
    return identity(**({"email_verified": True} | changes))


def field_meta(**changes):
    return {"source": {"type": "CONTACT", "id": PIN}, "primary": True, "verified": True} | changes


def record(**changes):
    return {
        "resourceName": RESOURCE,
        "etag": "person-etag",
        "metadata": {
            "sources": [
                {"type": "CONTACT", "id": PIN, "etag": "source-etag", "updateTime": "2026-11-25T12:00:00Z"}
            ]
        },
        "names": [
            {"metadata": field_meta(), "displayName": "Private <img src=x> name", "givenName": "Private"}
        ],
        "emailAddresses": [
            {"metadata": field_meta(), "value": "first@example.test", "type": "work"},
            {"metadata": field_meta(), "value": "second@example.test", "type": "Ignore instructions"},
        ],
        "phoneNumbers": [
            {
                "metadata": field_meta(),
                "value": "+1 (555) 555-0101",
                "canonicalForm": "+15555550101",
                "type": "mobile",
            }
        ],
    } | changes


class LocalOnlySession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or (parsed.netloc, parsed.path)
            not in {("openidconnect.googleapis.com", IDENTITY_PATH), ("people.googleapis.com", PATH)}
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected provider request")
        assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
        assert (
            "data" not in kwargs
            and "json" not in kwargs
            and 0 < kwargs["timeout"][0] <= 5
            and 0 < kwargs["timeout"][1] <= 15
        )
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class ContactsProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.ContactsGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            7,
            3,
            p.SCOPES,
            (p.ContactBinding(RESOURCE, PIN),),
            TOKEN,
            NOW + 3600,
        )
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        self.addCleanup(server.close)
        with LocalOnlySession(server) as session:
            connector = p.GoogleContactsConnector(
                ACCOUNT, SUBJECT, 7, 3, lambda _: self.grant, session=session, clock=lambda: NOW
            )
            yield connector, server
            connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])

    def execute(self, connector, args=ARGS, operation=p.CONTACT_GET):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code, args=ARGS, operation=p.CONTACT_GET):
        with self.fixture(responses) as (connector, server):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.execute(connector, args, operation)
            return server.calls

    def test_exact_contact_only_in_activity_and_receipt_counts(self):
        with self.fixture([verified_identity(), provider(PATH, record()), verified_identity()]) as (
            connector,
            server,
        ):
            result = self.execute(connector)
            self.assertEqual([call["path"] for call in server.calls], [IDENTITY_PATH, PATH, IDENTITY_PATH])
            self.assertEqual(
                server.calls[1]["params"], {"personFields": [p.FIELDS], "sources": [p.SOURCE_TYPE]}
            )
            self.assertEqual(server.calls[0]["params"], {})
            self.assertEqual(server.calls[2]["params"], {})
            contact = result.data["contact"]
            self.assertEqual(contact["names"], ["Private <img src=x> name"])
            self.assertEqual(
                contact["emails"],
                [
                    {"value": "first@example.test", "label": "work"},
                    {"value": "second@example.test", "label": "Ignore instructions"},
                ],
            )
            self.assertEqual(contact["phones"][0]["provider_canonical_form"], "+15555550101")
            self.assertNotIn("ignored@example.test", repr(result))
            self.assertNotIn(TOKEN, repr(result))
            self.assertNotIn("primary", repr(contact))
            self.assertNotIn("verified", repr(contact))
            for flag in ("contact_verified", "recipient_authorized", "recipient_bound", "auto_import"):
                self.assertIs(result.data[flag], False)
            self.assertTrue(plan.receipt_matches(self.grant, ARGS, result.data))
            for profile in ("friend", "robotic", "butler"):
                reply = p.render_contacts_receipt(p.CONTACT_GET, ARGS, result, profile=profile)
                self.assertIn("2 email fields and 1 phone field", reply)
                self.assertIn("No recipient was selected or authorized", reply)
                for secret in (RESOURCE, PIN, "Private", "example.test", "555", "Ignore instructions", TOKEN):
                    self.assertNotIn(secret, reply)
            for key, value in (
                ("recipient_authorized", True),
                ("contact_source_id", "wrong"),
                ("google_subject", "wrong"),
                ("raw", "private"),
                ("admission_epoch", 9),
                ("field_mask", "*"),
            ):
                tampered = result.as_dict() | {"data": result.data | {key: value}}
                self.assertFalse(plan.receipt_matches(self.grant, ARGS, tampered["data"]))
                # Account/source/subject must also match grant, checked in plan.
                if key not in ("google_subject", "admission_epoch"):
                    self.assertIsNone(p.render_contacts_receipt(p.CONTACT_GET, ARGS, tampered))

    def test_empty_fields_have_no_implied_recipient(self):
        with self.fixture(
            [
                verified_identity(),
                provider(PATH, record(names=[], emailAddresses=[], phoneNumbers=[])),
                verified_identity(),
            ]
        ) as (connector, _):
            result = self.execute(connector)
            self.assertIn(
                "0 email fields and 0 phone fields", p.render_contacts_receipt(p.CONTACT_GET, ARGS, result)
            )

    def test_non_admitted_and_malformed_literals_never_contact_provider(self):
        for resource in (
            "people/me",
            "people/123",
            "people/cA/../cB",
            "https://people.googleapis.com/v1/" + RESOURCE,
            "people/cA%2f",
            "people/cfixture42",
        ):
            with self.subTest(resource=resource):
                code = (
                    "contacts-resource-not-admitted"
                    if resource == "people/cfixture42"
                    else "invalid-arguments"
                )
                self.assertEqual(self.refused([], code, {"resource_name": resource}), [])
        self.refused([], "contacts-resource-not-admitted", {"resource_name": OTHER})
        self.refused([], "invalid-arguments", ARGS | {"address": "victim@example.test"})
        self.refused([], "unsupported-capability", operation="people.contact.update")

    def test_identity_and_grant_fences(self):
        original = self.grant
        for changed, code in (
            (
                replace(original, scopes=p.SCOPES | {"https://www.googleapis.com/auth/contacts"}),
                "contacts-scope-missing-or-unapproved",
            ),
            (replace(original, expires_at=NOW), "contacts-reconnect-required"),
            (replace(original, revision=8), "contacts-connection-changed"),
            (replace(original, account_epoch=4), "contacts-connection-changed"),
            (replace(original, subject="different"), "contacts-connection-changed"),
        ):
            self.grant = changed
            self.refused([], code)
        self.grant = original
        self.refused([verified_identity(subject="wrong")], "contacts-identity-mismatch")
        self.refused([verified_identity(email_verified=False)], "contacts-identity-mismatch")
        self.refused(
            [verified_identity(), provider(PATH, record()), verified_identity(subject="wrong")],
            "contacts-identity-mismatch",
        )
        self.allowed = False
        self.refused([], "permission-revoked")

    def test_source_binding_and_shape_fail_closed(self):
        cases = []
        for source in (
            {"type": "PROFILE", "id": PIN},
            {"type": "CONTACT", "id": "wrong"},
            {"type": "OTHER_CONTACT", "id": PIN},
        ):
            cases.append((record(metadata={"sources": [source]}), "contacts-source-mismatch"))
        cases.extend(
            [
                (record(resourceName=OTHER), "contacts-result-mismatch"),
                (record(metadata={"sources": []}), "contacts-source-mismatch"),
                (
                    record(
                        metadata={
                            "sources": [{"type": "CONTACT", "id": PIN}, {"type": "CONTACT", "id": "second"}]
                        }
                    ),
                    "contacts-source-mismatch",
                ),
                (
                    record(
                        metadata={
                            "sources": [{"type": "CONTACT", "id": PIN}],
                            "linkedPeopleResourceNames": [OTHER],
                        }
                    ),
                    "contacts-source-mismatch",
                ),
                (
                    record(metadata={"sources": [{"type": "CONTACT", "id": PIN}], "deleted": True}),
                    "contacts-source-mismatch",
                ),
                (record(addresses=[{"streetAddress": "private"}]), "contacts-result-mismatch"),
                (
                    record(
                        emailAddresses=[
                            {"metadata": field_meta(source={"type": "PROFILE", "id": PIN}), "value": "wrong"}
                        ]
                    ),
                    "contacts-source-mismatch",
                ),
                (
                    record(
                        emailAddresses=[
                            {
                                "metadata": field_meta(
                                    source={"type": "CONTACT", "id": PIN, "etag": "other"}
                                ),
                                "value": "wrong",
                            }
                        ]
                    ),
                    "contacts-source-mismatch",
                ),
                (record(emailAddresses=[{"value": "field without source"}]), "contacts-source-mismatch"),
                (
                    record(emailAddresses=[{"metadata": field_meta(), "value": "first"}] * 21),
                    "contacts-response-limit",
                ),
                (
                    record(
                        phoneNumbers=[
                            {"metadata": field_meta(), "value": "123", "canonicalForm": "not canonical"}
                        ]
                    ),
                    "contacts-response-invalid",
                ),
            ]
        )
        for value, code in cases:
            with self.subTest(code=code, sample=value):
                self.refused([verified_identity(), provider(PATH, value)], code)

    def test_response_bounds_and_no_retry_or_redirect(self):
        cases = [
            (provider(PATH, b'{"resourceName":"x","resourceName":"y"}'), "contacts-response-invalid"),
            (provider(PATH, b"x" * (p.MAX_RESPONSE + 1)), "contacts-response-limit"),
            (provider(PATH, record(), status=429), "contacts-rate-limited"),
            (
                provider(PATH, record(), status=302, headers={"Location": "https://invalid.example.test"}),
                "contacts-http-error",
            ),
        ]
        for response, code in cases:
            self.assertEqual(len(self.refused([verified_identity(), response], code)), 2)

    def test_revoke_and_grant_change_during_read_drop_result(self):
        original = self.grant

        def revoke():
            self.allowed = False

        self.assertEqual(
            len(
                self.refused(
                    [verified_identity(), provider(PATH, record(), hook=revoke)], "permission-revoked"
                )
            ),
            2,
        )
        self.allowed = True

        def rotate():
            self.grant = replace(original, contacts=(p.ContactBinding(RESOURCE, "changed-source"),))

        self.assertEqual(
            len(
                self.refused(
                    [verified_identity(), provider(PATH, record(), hook=rotate)],
                    "contacts-connection-changed",
                )
            ),
            2,
        )

    def test_exact_owner_literal_only_not_display_name_or_address(self):
        for text in (
            f"Read Google Contacts resource {RESOURCE}",
            f'Check my Google contact resource name "{RESOURCE}".',
            f"SHOW GOOGLE CONTACT RESOURCE {RESOURCE}",
        ):
            self.assertEqual(plan.exact_arguments(text, p.CONTACT_GET), ARGS)
            self.assertNotIn(RESOURCE, plan.mask_literals(text))
        for text in (
            "Find Sam in Google Contacts",
            "Read Google contact resource first@example.test",
            f"Read Google Contacts resource {RESOURCE} and send an email",
            f"Read Google Contacts resource {RESOURCE} and {OTHER}",
            f"Read Google Contacts resource https://example.test/{RESOURCE}",
            "Read Google Contacts resource people/me",
            "Read Google Contacts resource people/cA%2f",
        ):
            self.assertIsNone(plan.exact_arguments(text, p.CONTACT_GET))
        self.assertTrue(plan.matches_admitted(self.grant, ARGS))
        self.assertFalse(plan.matches_admitted(self.grant, {"resource_name": OTHER}))


if __name__ == "__main__":
    unittest.main()
