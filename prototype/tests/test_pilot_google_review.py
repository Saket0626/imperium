"""Independent regressions for provider evidence and disconnect response contracts."""

import base64
from email import policy
import tempfile
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import EncryptedTokenStore, GoogleConnector, SCOPES, revoke_google

import test_pilot_google as fixtures


class GoogleEvidenceReviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tokens = EncryptedTokenStore(self.directory.name, Fernet.generate_key())
        self.tokens.save(
            "owner",
            {
                "access_token": "test-token",
                "refresh_token": "test-refresh",
                "client_id": "test-client",
                "client_secret": "test-secret",
                "expires_at": 5000,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "test-google-subject",
            },
        )
        self.http = fixtures.GoogleHTTP()
        self.connector = GoogleConnector("owner", self.tokens, session=self.http, clock=lambda: 1000)

    def test_reconciliation_rejects_unapproved_recipients_headers_or_mime_parts(self):
        args = {"to": "approved@example.test", "subject": "Exact approved message", "body": "Approved body"}
        cases = (
            "extra-to",
            "cc",
            "bcc",
            "attachment",
            "duplicate-to",
            "duplicate-from",
            "duplicate-message-id",
            "duplicate-operation",
            "duplicate-operation-id",
        )
        for index, (change, accepted) in enumerate(
            (change, accepted) for change in cases for accepted in (False, True)
        ):
            with self.subTest(change=change, accepted_id=accepted):
                operation_id = "review-task-" + str(index)
                if accepted:
                    self.http.fail_verify = True
                else:
                    self.http.fail_send = "after"
                with self.assertRaises(ProviderError) as submitted:
                    self.connector.execute("gmail.send", args, operation_id, lambda: True)
                self.assertTrue(submitted.exception.uncertain)
                sent_id = "sent" + str(self.http.send_count)
                message = self.http.parsed(sent_id)
                if change == "extra-to":
                    message.replace_header("To", args["to"] + ", unapproved@example.test")
                elif change in {"cc", "bcc"}:
                    message[change] = "unapproved@example.test"
                elif change == "attachment":
                    message.add_attachment(
                        b"Unapproved attachment",
                        maintype="application",
                        subtype="octet-stream",
                        filename="extra.txt",
                    )
                raw = message.as_bytes(policy=policy.SMTP)
                duplicates = {
                    "duplicate-to": b"To: unapproved@example.test",
                    "duplicate-from": b"From: other@example.test",
                    "duplicate-message-id": b"Message-ID: <different@example.test>",
                    "duplicate-operation": b"X-Vance-Operation: another-operation",
                    "duplicate-operation-id": b"X-Vance-Id: another-operation-id",
                }
                if change in duplicates:
                    raw = raw.replace(b"\r\n\r\n", b"\r\n" + duplicates[change] + b"\r\n\r\n", 1)
                self.http.messages[sent_id]["raw"] = base64.urlsafe_b64encode(raw).decode()
                count_before = self.http.send_count
                with self.assertRaises(ProviderError) as unverified:
                    self.connector.reconcile("gmail.send", args, operation_id, lambda: True)
                self.assertTrue(unverified.exception.uncertain)
                self.assertEqual(self.http.send_count, count_before)

    def test_successful_empty_revocation_response_confirms_provider_processing(self):
        # Google documents HTTP 200 as successful processing; no JSON entity is required.
        response = fixtures.Response(status=200)
        response.headers = {}
        response.body = b""
        self.http.override = lambda *args: response
        result = revoke_google("owner", self.tokens, session=self.http)
        self.assertEqual(result, {"locally_revoked": True, "provider_revocation": "confirmed"})
        self.assertFalse(self.tokens.status("owner")["connected"])
        self.assertTrue(response.closed)

    def test_malformed_calendar_evidence_after_write_stays_uncertain(self):
        args = {
            "summary": "Exact test meeting",
            "start": "2026-11-17T09:00:00-06:00",
            "end": "2026-11-17T09:30:00-06:00",
            "timezone": "America/Chicago",
        }
        for field in ("start", "extendedProperties"):
            with self.subTest(field=field):
                http = fixtures.GoogleHTTP()
                request = http.request

                def corrupt_after_write(method, url, **kwargs):
                    response = request(method, url, **kwargs)
                    if method == "POST" and url.endswith("/events"):
                        for event in http.events.values():
                            event[field] = "malformed-provider-field"
                    return response

                http.request = corrupt_after_write
                connector = GoogleConnector("owner", self.tokens, session=http, clock=lambda: 1000)
                with self.assertRaises(ProviderError) as uncertain:
                    connector.execute("calendar.create", args, "malformed-" + field, lambda: True)
                self.assertTrue(uncertain.exception.uncertain)
                self.assertEqual(http.create_count, 1)
                with self.assertRaises(ProviderError) as reconciled:
                    connector.reconcile("calendar.create", args, "malformed-" + field, lambda: True)
                self.assertTrue(reconciled.exception.uncertain)
                self.assertEqual(http.create_count, 1)


if __name__ == "__main__":
    unittest.main()
