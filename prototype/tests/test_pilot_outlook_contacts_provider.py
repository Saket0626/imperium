"""Disposable Graph HTTP and independent exact transient contact metadata."""

from contextlib import contextmanager
from dataclasses import replace
from copy import deepcopy
import json
import unittest
from urllib.parse import quote, urlsplit
import requests
from imperium.pilot import outlook_contacts_provider as p, outlook_contacts_plan as plan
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

TOKEN = "synthetic-outlook-contacts-fixture-not-a-secret"
CONTACT = "AAMkContactFixture+/=="
OTHER = "AAMkOtherContact="
ARGS = {"contact_id": CONTACT}
PATH = "/v1.0/me/contacts/" + quote(CONTACT, safe="")
NAME = 'Private <script>alert("fixture")</script> नमस्ते'
COMPANY = "Private workplace"
REQUEST_ID = "45678901-4567-4567-4567-4567890123de"


def contact(**changes):
    return {
        "id": CONTACT,
        "displayName": NAME,
        "givenName": "Mia",
        "surname": None,
        "companyName": COMPANY,
        "jobTitle": "",
    } | changes


def result(value=None, **kw):
    return response(PATH, contact() if value is None else value, params={"$select": [p.CONTACT_FIELDS]}, **kw)


def reads(tenant=TENANT):
    return identity(tenant) + [result(headers={"request-id": REQUEST_ID})] + identity(tenant)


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
            raise AssertionError("unexpected Graph destination")
        assert kw["headers"].get("Prefer") == (p.IMMUTABLE_PREFERENCE if parsed.path == PATH else None)
        assert 0 < kw["timeout"][0] <= 5 and 0 < kw["timeout"][1] <= 10
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kw
        )


class OutlookContactsProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.OutlookContactsGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, TENANT, 7, 3, p.SCOPES, (CONTACT,), TOKEN, NOW + 3600
        )
        self.tenant_id = TENANT
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.OutlookContactsConnector(
                    ACCOUNT,
                    SUBJECT,
                    self.tenant_id,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                )
                yield connector, server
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

    def execute(self, connector, args=ARGS):
        return connector.execute(p.CONTACT_GET, args, "fixture", lambda: self.allowed)

    def refused(self, responses, code=None, args=ARGS):
        with self.fixture(responses) as (connector, server):
            with self.assertRaises(ProviderError) as error:
                self.execute(connector, args)
            if code:
                self.assertEqual(error.exception.code, code)
            return len(server.calls)

    def test_constructor_requires_explicit_transient_host(self):
        for value in (None, False, 1, "true"):
            with self.assertRaisesRegex(ProviderError, "outlook-contacts-transient-host-required"):
                p.OutlookContactsConnector(
                    ACCOUNT, SUBJECT, TENANT, 7, 3, lambda _: self.grant, transient_output=value
                )

    def test_work_exact_read_bracket_projection_and_generic_audit(self):
        with self.fixture(reads()) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls], [ME_PATH, ORG_PATH, PATH, ME_PATH, ORG_PATH]
            )
            self.assertTrue(plan.receipt_matches(self.grant, ARGS, evidence.data))
            self.assertEqual(evidence.data["contact_response"]["request_id"], REQUEST_ID)
            self.assertEqual(evidence.data["tenant_verification"], "organization-id-bracketed")
            display = p.transient_display(p.CONTACT_GET, ARGS, evidence)
            self.assertEqual(
                display,
                {
                    "metadata_retention": "transient-only",
                    "contact": {
                        "display_name": NAME,
                        "given_name": "Mia",
                        "surname": None,
                        "company_name": COMPANY,
                        "job_title": "",
                    },
                    "recipient_authorized": False,
                    "auto_import": False,
                },
            )
            audit = p.durable_audit_receipt(p.CONTACT_GET, ARGS, evidence)
            self.assertEqual(
                set(audit),
                {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"},
            )
            self.assertFalse(audit["provider_metadata_persisted"])
            reply = p.render_outlook_contacts_receipt(p.CONTACT_GET, ARGS, evidence)
            for private in (NAME, COMPANY, CONTACT, TOKEN, SUBJECT, TENANT, REQUEST_ID):
                self.assertNotIn(private, reply + json.dumps(audit))
            self.assertNotIn(CONTACT, json.dumps(display))
            self.assertNotIn(REQUEST_ID, json.dumps(display))
            serialized = evidence.as_dict()
            serialized["data"]["task_epoch"] = 0
            self.assertEqual(p.transient_display(p.CONTACT_GET, ARGS, serialized), display)
            self.assertEqual(p.durable_audit_receipt(p.CONTACT_GET, ARGS, serialized), audit)

    def test_personal_three_gets_and_missing_metadata_explicit(self):
        self.tenant_id = p.PERSONAL_TENANT
        self.grant = replace(self.grant, tenant_id=self.tenant_id)
        with self.fixture(
            identity(p.PERSONAL_TENANT) + [result({"id": CONTACT})] + identity(p.PERSONAL_TENANT)
        ) as (c, s):
            e = self.execute(c)
            self.assertEqual([x["path"] for x in s.calls], [ME_PATH, PATH, ME_PATH])
            self.assertEqual(e.data["tenant_verification"], "personal-tenant-attestation-and-me")
            self.assertTrue(
                all(x is None for x in p.transient_display(p.CONTACT_GET, ARGS, e)["contact"].values())
            )

    def test_unadmitted_invalid_case_and_expired_grants_no_requests(self):
        self.assertEqual(self.refused([], args={"contact_id": OTHER}), 0)
        self.assertEqual(self.refused([], args={"contact_id": CONTACT.lower()}), 0)
        for args in (
            {"contact_id": CONTACT, "fields": ["emailAddresses"]},
            {"contact_id": "https://evil.test/id"},
            {"contact_id": "../contact"},
            {},
        ):
            self.assertEqual(self.refused([], args=args), 0)
        for change in (
            {"scopes": p.SCOPES | {"Contacts.ReadWrite"}},
            {"expires_at": NOW},
            {"revision": 8},
            {"account_epoch": 4},
            {"tenant_id": WRONG},
            {"subject": WRONG},
        ):
            prior = self.grant
            self.grant = replace(prior, **change)
            self.assertEqual(self.refused([]), 0)
            self.grant = prior

    def test_exact_id_and_strict_fields_reject_response_with_extras(self):
        for value in (
            contact(id=OTHER),
            contact(id=CONTACT.lower()),
            contact(emailAddresses=[{"address": "private@example.test"}]),
            contact(businessPhones=["private-number"]),
            contact(personalNotes="private"),
            contact(photo="private"),
            contact(webUrl="https://evil.test"),
            contact(displayName="x" * 513),
            contact(jobTitle={"text": "bad"}),
            contact(givenName="x\x00y"),
        ):
            with self.subTest(value=str(type(value))):
                self.assertEqual(self.refused(identity() + [result(value)]), 3)

    def test_identity_and_late_revoke_discard_result(self):
        self.assertEqual(self.refused(identity(subject=WRONG)[:1], "outlook-contacts-identity-mismatch"), 1)
        self.assertEqual(self.refused(identity(WRONG), "outlook-contacts-tenant-mismatch"), 2)
        self.assertEqual(
            self.refused(
                identity() + [result()] + identity(subject=WRONG)[:1], "outlook-contacts-identity-mismatch"
            ),
            4,
        )

        def revoke():
            self.allowed = False

        self.assertEqual(self.refused(identity() + [result(hook=revoke)], "permission-revoked"), 3)
        self.allowed = True

        def replace_grant():
            self.grant = replace(self.grant, revision=8)

        self.assertEqual(
            self.refused(identity() + [result(hook=replace_grant)], "outlook-contacts-connection-changed"), 3
        )

    def test_status_redirect_malformed_and_size_no_retry(self):
        for status, code in (
            (401, "outlook-contacts-reconnect-required"),
            (403, "outlook-contacts-access-denied"),
            (404, "outlook-contacts-resource-unavailable"),
            (429, "outlook-contacts-rate-limited"),
            (302, "outlook-contacts-http-error"),
        ):
            self.assertEqual(
                self.refused(
                    identity()
                    + [result(status=status, headers={"Location": "https://evil.test", "Retry-After": "1"})],
                    code,
                ),
                3,
            )
        for raw in (b'{"id":"x","id":"y"}', b'{"id":NaN}', b"not json", b"x" * (p.MAX_RESPONSE + 1)):
            self.assertEqual(self.refused(identity() + [result(raw)]), 3)
        self.assertEqual(self.refused(identity() + [result(headers={"Content-Type": "text/html"})]), 3)
        self.assertEqual(self.refused(identity() + [result(headers={"Content-Encoding": "gzip"})]), 3)

    def test_exact_owner_literal_and_receipt_forgery(self):
        text = f'Read my Outlook Contacts metadata for contact ID "{CONTACT}".'
        self.assertEqual(plan.exact_arguments(text, p.CONTACT_GET), ARGS)
        self.assertNotIn(CONTACT, plan.mask_literals(text))
        for literal in (
            "Read contact named Mia",
            text + " and send email",
            "Read Outlook Contacts metadata for contact ID ../x",
            "Read Outlook Contacts metadata for contact ID https://evil.test",
        ):
            self.assertIsNone(plan.exact_arguments(literal, p.CONTACT_GET))
        with self.fixture(reads()) as (connector, _):
            evidence = self.execute(connector)
        for mutation in (
            {"recipient_authorized": True},
            {"auto_import": True},
            {"email_addresses_retrieved": True},
            {"task_epoch": True},
            {"contact_id": OTHER},
            {"metadata_retention": "durable"},
            {"contact": evidence.data["contact"] | {"email_address": "private@example.test"}},
        ):
            forged = deepcopy(evidence.as_dict())
            forged["data"].update(mutation)
            self.assertFalse(plan.receipt_matches(self.grant, ARGS, forged["data"]))
            self.assertIsNone(p.durable_audit_receipt(p.CONTACT_GET, ARGS, forged))
            self.assertIsNone(p.transient_display(p.CONTACT_GET, ARGS, forged))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), ARGS, evidence.data))


if __name__ == "__main__":
    unittest.main()
