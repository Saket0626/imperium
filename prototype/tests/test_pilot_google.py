"""Behavioral Google API boundary tests. No provider credentials or live calls."""

import base64
import copy
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from cryptography.fernet import Fernet
import requests

from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import (
    CALENDAR_URL,
    GMAIL_URL,
    SCOPES,
    TOKEN_URL,
    EncryptedTokenStore,
    GoogleConnector,
    authorize_google,
    revoke_google,
)

FOLDED_SUBJECT = "Trip notes from the practice session and a summary of the reviewed changes"


class Response:
    def __init__(self, value=None, status=200):
        self.status_code = status
        self.headers = {"Content-Type": "application/json; charset=UTF-8"}
        self.body = json.dumps(value or {}).encode()
        self.closed = False

    def iter_content(self, size):
        for offset in range(0, len(self.body), size):
            yield self.body[offset : offset + size]

    def close(self):
        self.closed = True


class GoogleHTTP:
    """In-memory remote state with failures on either side of the commit boundary."""

    def __init__(self):
        self.calls = []
        self.messages = {}
        self.events = {}
        self.send_count = 0
        self.create_count = 0
        self.patch_count = 0
        self.fail_send = None
        self.fail_create = None
        self.fail_verify = False
        self.rewrite_message_id = False
        self.before = None
        self.override = None
        self.busy_error = False
        self.refresh_callback = None

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        assert kwargs["timeout"] == (5, 15)
        assert kwargs["allow_redirects"] is False
        assert kwargs["stream"] is True
        if self.before:
            callback, self.before = self.before, None
            callback()
        if self.override:
            callback, self.override = self.override, None
            return callback(method, url, kwargs)
        if url == TOKEN_URL:
            if self.refresh_callback:
                self.refresh_callback()
            return Response({"access_token": "fresh-test-token", "expires_in": 3600})
        if url == GMAIL_URL + "/messages/send":
            if self.fail_send == "before":
                raise requests.Timeout("private provider detail")
            if self.fail_send == "429":
                self.fail_send = None
                return Response(status=429)
            payload = kwargs["json"]
            self.send_count += 1
            message_id = f"sent{self.send_count}"
            item = {
                "id": message_id,
                "threadId": payload.get("threadId", "thread1"),
                "labelIds": ["SENT"],
                "raw": payload["raw"],
            }
            self.messages[message_id] = item
            if self.rewrite_message_id:
                normalized = self.parsed(message_id)
                normalized.replace_header("Message-ID", f"<provider-{self.send_count}@mail.gmail.com>")
                item["raw"] = base64.urlsafe_b64encode(normalized.as_bytes(policy=policy.SMTP)).decode()
            if self.fail_send == "after":
                self.fail_send = None
                raise requests.Timeout("secret response")
            return Response({"id": message_id, "threadId": item["threadId"]})
        if url == GMAIL_URL + "/messages":
            query = kwargs.get("params", {}).get("q", "")
            ids = list(self.messages)
            if query.startswith(("rfc822msgid:", "header:X-Vance-Id:")):
                terms = query.split(" OR ")

                def matches(message):
                    fields = {
                        "rfc822msgid": str(message["Message-ID"]).strip("<>"),
                        "header:X-Vance-Id": str(message["X-Vance-Id"]).strip(),
                    }
                    return any(
                        fields.get(key) == value for key, value in (term.rsplit(":", 1) for term in terms)
                    )

                ids = [key for key in ids if "raw" in self.messages[key] and matches(self.parsed(key))]
            return Response({"messages": [{"id": item} for item in ids]})
        if url.startswith(GMAIL_URL + "/messages/"):
            if self.fail_verify:
                self.fail_verify = False
                return Response(status=503)
            message_id = url.rsplit("/", 1)[1]
            if message_id not in self.messages:
                return Response(status=404)
            return Response(self.messages[message_id])
        if url == CALENDAR_URL + "/freeBusy":
            items = kwargs["json"]["items"]
            return Response(
                {
                    "timeMin": kwargs["json"]["timeMin"],
                    "timeMax": kwargs["json"]["timeMax"],
                    "calendars": {
                        item["id"]: {"errors": [{"reason": "notFound"}]}
                        if self.busy_error
                        else {"busy": [{"start": "2026-11-17T15:00:00Z", "end": "2026-11-17T16:00:00Z"}]}
                        for item in items
                    },
                }
            )
        if "/calendars/" in url and "/events" in url:
            calendar, tail = url.split("/calendars/", 1)[1].split("/events", 1)
            calendar = unquote(calendar)
            event_id = tail.lstrip("/")
            if method == "GET" and not event_id:
                return Response(
                    {
                        "items": [item for (key, _), item in self.events.items() if key == calendar],
                        "timeZone": "America/Chicago",
                    }
                )
            if method == "GET":
                if (calendar, event_id) not in self.events:
                    return Response(status=404)
                return Response(self.events[(calendar, event_id)])
            if method == "POST":
                event = copy.deepcopy(kwargs["json"])
                event_id = event["id"]
                if (calendar, event_id) in self.events:
                    return Response(status=409)
                self.create_count += 1
                event.update(etag='"v1"', status="confirmed")
                self.events[(calendar, event_id)] = event
                if self.fail_create == "after":
                    self.fail_create = None
                    raise requests.Timeout("lost after creation")
                return Response(event)
            if method == "PATCH":
                event = self.events[(calendar, event_id)]
                if kwargs["headers"]["If-Match"] != event["etag"]:
                    return Response(status=412)
                self.patch_count += 1
                event.update(copy.deepcopy(kwargs["json"]))
                event["etag"] = '"v2"'
                return Response(event)
        raise AssertionError((method, url))

    def parsed(self, message_id):
        raw = self.messages[message_id]["raw"]
        return BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))


class GoogleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = Fernet.generate_key()
        self.tokens = EncryptedTokenStore(self.temp.name, self.key)
        self.record = {
            "access_token": "test-access-secret",
            "refresh_token": "test-refresh-secret",
            "client_id": "test-client",
            "client_secret": "test-client-secret",
            "expires_at": 5000,
            "scopes": list(SCOPES),
            "email": "owner@example.test",
            "subject": "google-subject",
        }
        self.tokens.save("owner", self.record)
        self.http = GoogleHTTP()
        self.connector = GoogleConnector("owner", self.tokens, session=self.http, clock=lambda: 1000)
        self.allowed = True

    def execute(self, operation, args, operation_id="task1"):
        return self.connector.execute(operation, args, operation_id, lambda: self.allowed)

    @staticmethod
    def email_args():
        return {
            "to": "test-recipient@example.test",
            "subject": "Pilot check",
            "body": "Hello from the pilot.",
        }

    @staticmethod
    def event_args():
        return {
            "summary": "Pilot meeting",
            "start": "2026-11-17T09:00:00-06:00",
            "end": "2026-11-17T09:30:00-06:00",
            "timezone": "America/Chicago",
        }

    def test_encryption_isolation_and_revocation_survive_restart(self):
        raw = Path(self.tokens.path).read_bytes()
        self.assertNotIn(b"test-access-secret", raw)
        self.assertNotIn(b"owner@example.test", raw)
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        self.assertEqual(reopened.load("owner")["subject"], "google-subject")
        with self.assertRaisesRegex(ProviderError, "not-connected"):
            reopened.load("other")
        stale = reopened.load("owner")
        reopened.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            self.tokens.save("owner", stale, expected_revision=stale["_revision"])
        self.assertFalse(self.tokens.status("owner")["connected"])
        wrong = EncryptedTokenStore(self.temp.name, Fernet.generate_key())
        self.tokens.save("second", self.record)
        with self.assertRaisesRegex(ProviderError, "token-store-locked"):
            wrong.load("second")

    def test_refresh_cannot_revive_revoked_connection(self):
        self.record["expires_at"] = 900
        self.tokens.save("owner", self.record)
        self.http.refresh_callback = lambda: self.tokens.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            self.execute("gmail.search", {"query": "in:inbox"})
        self.assertEqual(len(self.http.calls), 1)
        self.assertFalse(self.tokens.status("owner")["connected"])

    def test_refresh_rejections_without_invalid_grant_preserve_the_connection(self):
        self.record["expires_at"] = 900
        revision = self.tokens.save("owner", self.record)
        duplicate = Response(status=400)
        duplicate.body = b'{"error":"invalid_client","error":"invalid_grant"}'
        non_json = Response({"error": "invalid_grant"}, status=400)
        non_json.headers["Content-Type"] = "text/html"
        oversized = Response({"error": "invalid_grant", "error_description": "x" * 9000}, status=400)
        for response, error, retryable in (
            (Response({"error": "invalid_request"}, status=400), "google-http-error", False),
            (Response({"error": "invalid_client"}, status=401), "google-oauth-client-rejected", False),
            (Response({"error": "policy_error"}, status=403), "google-forbidden", False),
            (Response({"error": "invalid_grant"}, status=429), "google-rate-limited", True),
            (Response(status=503), "google-http-error", True),
            (duplicate, "google-http-error", False),
            (non_json, "google-http-error", False),
            (oversized, "google-http-error", False),
        ):
            with self.subTest(status=response.status_code, error=error):
                self.http.override = lambda *args: response
                with self.assertRaisesRegex(ProviderError, error) as caught:
                    self.execute("gmail.send", self.email_args())
                self.assertEqual(caught.exception.retryable, retryable)
                self.assertFalse(caught.exception.uncertain)
                self.assertEqual(self.tokens.load("owner"), self.record | {"_revision": revision})
                self.assertTrue(response.closed)
        self.assertTrue(all(url == TOKEN_URL for _, url, _ in self.http.calls))
        self.assertEqual(self.http.messages, {})
        query = self.execute("gmail.search", {"query": "in:inbox"})
        self.assertTrue(query.verified)
        self.assertEqual(self.tokens.revision("owner"), revision + 1)

    def test_stale_invalid_grant_cannot_disconnect_a_newer_connection(self):
        self.record["expires_at"] = 900
        revision = self.tokens.save("owner", self.record)
        reconnected = self.record | {"access_token": "newer-token", "expires_at": 4000}

        def replace_connection(method, url, kwargs):
            self.assertEqual((method, url), ("POST", TOKEN_URL))
            self.tokens.save("owner", reconnected, expected_revision=revision)
            return Response({"error": "invalid_grant", "error_description": "private marker"}, status=400)

        self.http.override = replace_connection
        with self.assertRaisesRegex(ProviderError, "^connection-changed$"):
            self.execute("gmail.send", self.email_args())
        self.assertEqual(self.tokens.load("owner"), reconnected | {"_revision": revision + 1})
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(self.http.messages, {})

    def test_refresh_with_a_missing_local_client_id_keeps_the_grant(self):
        self.record["expires_at"] = 900
        self.record.pop("client_id")
        revision = self.tokens.save("owner", self.record)
        with self.assertRaisesRegex(ProviderError, "^google-oauth-client-not-configured$"):
            self.execute("gmail.send", self.email_args())
        self.assertEqual(self.tokens.load("owner"), self.record | {"_revision": revision})
        self.assertEqual(self.http.calls, [])

    def test_missing_permission_scope_revocation_and_wrong_account_send_nothing(self):
        self.allowed = False
        with self.assertRaisesRegex(ProviderError, "permission-revoked"):
            self.execute("gmail.send", self.email_args())
        self.allowed = True
        self.record["scopes"] = [SCOPES[0]]
        self.tokens.save("owner", self.record)
        with self.assertRaisesRegex(ProviderError, "google-scope-missing"):
            self.execute("gmail.send", self.email_args())
        self.tokens.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "google-revoked"):
            self.execute("gmail.search", {"query": "in:inbox"})
        self.assertEqual(self.http.calls, [])

    def test_late_authority_loss_blocks_reserved_gmail_and_calendar_writes(self):
        event = self.execute("calendar.create", self.event_args(), "existing-event")
        update = self.event_args() | {
            "event_id": event.external_id,
            "etag": event.data["etag"],
            "attendees": [],
            "summary": "Changed time",
        }
        operation = self.tokens.operation
        revision = self.tokens.revision

        for name, args in (
            ("gmail.send", self.email_args()),
            ("calendar.create", self.event_args()),
            ("calendar.update", update),
        ):
            with self.subTest(name=name):
                self.allowed = True
                digest = None
                before = len(self.http.calls)

                def reserve(account_id, operation_id, value, *, reserve=False):
                    nonlocal digest
                    result = operation(account_id, operation_id, value, reserve=reserve)
                    if reserve and result["state"] == "new":
                        digest = value
                    return result

                def revoke_after_revision(account_id):
                    value = revision(account_id)
                    if digest is not None:
                        self.allowed = False
                    return value

                with (
                    patch.object(self.tokens, "operation", side_effect=reserve),
                    patch.object(self.tokens, "revision", side_effect=revoke_after_revision),
                    self.assertRaises(ProviderError) as refused,
                ):
                    self.execute(name, args, name)
                self.assertIsNotNone(digest)
                self.assertTrue(all(call[0] == "GET" for call in self.http.calls[before:]))
                self.assertEqual(refused.exception.code, "permission-revoked")
                self.assertEqual(operation("owner", name, digest), {"state": "uncertain", "payload": None})

        self.assertEqual((self.http.send_count, self.http.create_count, self.http.patch_count), (0, 1, 0))
        self.assertEqual(self.http.events[("primary", event.external_id)]["summary"], event.data["summary"])

    def test_invalid_mail_destination_fails_before_credentials(self):
        for destination in ("Chen", "Chen <chen@example.test>", "chen@example.test, maya@example.test"):
            with self.subTest(destination=destination):
                with patch.object(
                    self.connector, "_credentials", wraps=self.connector._credentials
                ) as credentials:
                    with self.assertRaisesRegex(ProviderError, "invalid-email-address"):
                        self.execute("gmail.send", dict(self.email_args(), to=destination))
                credentials.assert_not_called()
        self.assertEqual(self.http.calls, [])

    def test_send_verifies_exact_mail_and_replay_never_resends(self):
        result = self.execute("gmail.send", self.email_args())
        self.assertTrue(result.verified)
        self.assertEqual(result.data["status"], "verified-in-sent-mailbox")
        self.assertEqual(result.data["recipient_delivery"], "unknown")
        self.assertEqual(result.retrieved_at, "1970-01-01T00:16:40+00:00")
        second = GoogleConnector(
            "owner", EncryptedTokenStore(self.temp.name, self.key), session=self.http, clock=lambda: 2000
        )
        replay = second.execute("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertEqual(replay.as_dict(), result.as_dict())
        self.assertEqual(self.http.send_count, 1)
        changed = self.email_args() | {"to": "different@example.test"}
        with self.assertRaisesRegex(ProviderError, "operation-id-reused"):
            self.execute("gmail.send", changed)

    def test_timeout_after_send_reconciles_without_resending(self):
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError) as caught:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(caught.exception.uncertain)
        result = self.execute("gmail.send", self.email_args())
        self.assertTrue(result.verified)
        self.assertEqual(self.http.send_count, 1)

    def test_subject_on_first_continuation_verifies_with_exact_spacing(self):
        for index, subject in enumerate((FOLDED_SUBJECT, " " + FOLDED_SUBJECT)):
            with self.subTest(subject=subject):
                args = self.email_args() | {"subject": subject}
                operation_id = f"folded-subject-{index}"
                receipt = self.execute("gmail.send", args, operation_id)
                raw = self.http.parsed(receipt.external_id)
                self.assertIn(("Subject", "\r\n " + subject), tuple(raw.raw_items()))
                self.assertEqual(receipt.data["subject"], subject)
                before = list(self.http.calls)
                self.assertEqual(self.execute("gmail.send", args, operation_id), receipt)
                self.assertEqual(self.http.calls, before)
        self.assertEqual(self.http.send_count, 2)

    def test_folded_subject_reconciles_after_acceptance_without_resending(self):
        args = self.email_args() | {"subject": FOLDED_SUBJECT}
        self.http.fail_verify = True
        with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as pending:
            self.execute("gmail.send", args)
        self.assertTrue(pending.exception.uncertain)
        raw = self.http.parsed("sent1")
        self.assertEqual(str(raw["To"]), args["to"])
        self.assertEqual(raw.get_content().strip(), args["body"])
        digest = str(raw["X-Vance-Operation"]).strip()
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        saved = reopened.operation("owner", "task1", digest)
        self.assertEqual(saved["state"], "uncertain")
        self.assertEqual(saved["payload"]["message_id"], "sent1")
        restarted = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 2000)
        before = len(self.http.calls)
        receipt = restarted.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertEqual(receipt.external_id, "sent1")
        self.assertEqual(receipt.data["subject"], args["subject"])
        self.assertEqual(receipt.data["recipient_delivery"], "unknown")
        self.assertEqual([method for method, _, _ in self.http.calls[before:]], ["GET"])
        self.assertEqual(self.http.send_count, 1)

    def test_folded_subject_reconciliation_rejects_changed_words_or_spacing(self):
        args = self.email_args() | {"subject": FOLDED_SUBJECT}
        for index, (original, different) in enumerate(
            (
                (b"summary", b"overview"),
                (b"\r\n Trip notes", b"\r\n  Trip notes"),
                (b"a summary", b"a  summary"),
            )
        ):
            with self.subTest(change=different):
                operation_id, sent_id = f"changed-subject-{index}", f"sent{index + 1}"
                self.http.fail_verify = True
                with self.assertRaisesRegex(ProviderError, "gmail-send-unverified"):
                    self.execute("gmail.send", args, operation_id)
                message = self.http.messages[sent_id]
                raw = base64.urlsafe_b64decode(message["raw"])
                self.assertIn(original, raw)
                message["raw"] = base64.urlsafe_b64encode(raw.replace(original, different, 1)).decode()
                before = len(self.http.calls)
                with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as pending:
                    self.connector.reconcile("gmail.send", args, operation_id, lambda: True)
                self.assertTrue(pending.exception.uncertain)
                self.assertEqual([method for method, _, _ in self.http.calls[before:]], ["GET"])
        self.assertEqual(self.http.send_count, 3)

    def test_unrepresentable_subject_stops_before_submission(self):
        args = self.email_args() | {"subject": " An intentional leading space"}
        with self.assertRaisesRegex(ProviderError, "invalid-mail-subject") as stopped:
            self.execute("gmail.send", args)
        self.assertFalse(stopped.exception.uncertain)
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.http.messages, {})

    def test_rewritten_send_timeout_recovers_on_reopened_execution_without_another_write(self):
        self.http.rewrite_message_id = True
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError) as timeout:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(timeout.exception.uncertain)
        message = self.http.parsed("sent1")
        digest = str(message["X-Vance-Operation"]).strip()
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        self.assertEqual(
            reopened.operation("owner", "task1", digest), {"state": "uncertain", "payload": None}
        )
        restarted = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 2000)
        before = len(self.http.calls)
        result = restarted.execute("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertTrue(result.verified)
        self.assertEqual(result.external_id, "sent1")
        self.assertEqual(result.data["message_id"], "<provider-1@mail.gmail.com>")
        self.assertEqual(result.data["recipient_delivery"], "unknown")
        self.assertEqual([row[0] for row in self.http.calls[before:]], ["GET", "GET"])
        self.assertEqual(self.http.send_count, 1)

    def test_reconciliation_holds_when_legacy_rfc_and_operation_marker_point_to_separate_messages(self):
        self.http.fail_send = "after"
        args = self.email_args()
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", args)
        marked = self.http.parsed("sent1")
        marked.replace_header("Message-ID", "<provider-2@mail.gmail.com>")
        self.http.messages["rewritten"] = self.http.messages["sent1"] | {
            "id": "rewritten",
            "raw": base64.urlsafe_b64encode(marked.as_bytes(policy=policy.SMTP)).decode(),
        }
        legacy = self.http.parsed("sent1")
        del legacy["X-Vance-Id"]
        self.http.messages["sent1"]["raw"] = base64.urlsafe_b64encode(
            legacy.as_bytes(policy=policy.SMTP)
        ).decode()
        digest = str(marked["X-Vance-Operation"]).strip()

        for read_back in (self.connector.reconcile, self.connector.execute):
            with self.subTest(read_back=read_back.__name__):
                before = len(self.http.calls)
                with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown") as conflict:
                    read_back("gmail.send", args, "task1", lambda: True)
                self.assertTrue(conflict.exception.uncertain)
                self.assertFalse(conflict.exception.retryable)
                self.assertEqual(
                    [call[:2] for call in self.http.calls[before:]], [("GET", GMAIL_URL + "/messages")]
                )
                self.assertEqual(self.tokens.operation("owner", "task1", digest)["state"], "uncertain")
        self.assertEqual(self.http.send_count, 1)  # The second item is an injected provider record.

    def test_provider_rewritten_message_id_verifies_by_accepted_api_id(self):
        self.http.rewrite_message_id = True
        result = self.execute("gmail.send", self.email_args())
        self.assertTrue(result.verified)
        self.assertEqual(result.external_id, "sent1")
        self.assertEqual(result.data["message_id"], "<provider-1@mail.gmail.com>")
        self.assertNotEqual(result.data["message_id"], result.data["submitted_message_id"])
        self.assertEqual(result.data["recipient_delivery"], "unknown")
        self.assertTrue(self.http.parsed("sent1")["X-Vance-Id"])
        self.assertEqual(self.execute("gmail.send", self.email_args()).as_dict(), result.as_dict())
        self.assertEqual(self.http.send_count, 1)

    def test_accepted_id_survives_failed_verification_and_read_only_restart(self):
        self.http.rewrite_message_id = True
        self.http.fail_verify = True
        with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as uncertain:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(uncertain.exception.uncertain)
        digest = str(self.http.parsed("sent1")["X-Vance-Operation"]).strip()
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        saved = reopened.operation("owner", "task1", digest)
        self.assertEqual(saved["state"], "uncertain")
        self.assertEqual(saved["payload"]["message_id"], "sent1")
        self.assertEqual(saved["payload"]["kind"], "gmail-submission")
        count = len(self.http.calls)
        restarted = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 2000)
        self.http.fail_verify = True
        with self.assertRaises(ProviderError) as still_unknown:
            restarted.reconcile("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertTrue(still_unknown.exception.uncertain)
        self.assertFalse(still_unknown.exception.retryable)
        self.assertEqual(reopened.operation("owner", "task1", digest)["payload"]["message_id"], "sent1")
        recovered = restarted.reconcile("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertEqual(recovered.external_id, "sent1")
        self.assertTrue(recovered.verified)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertFalse(any(row[1] == GMAIL_URL + "/messages" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 1)

    def test_read_only_recovery_rejects_ambiguous_or_wrong_operation_marker_match(self):
        self.http.rewrite_message_id = True
        self.http.fail_send = "after"
        args = self.email_args()
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", args)
        original = copy.deepcopy(self.http.messages["sent1"])
        self.http.messages["duplicate"] = original | {"id": "duplicate"}
        before = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown") as ambiguous:
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertTrue(ambiguous.exception.uncertain)
        queries = [call[2]["params"]["q"] for call in self.http.calls[before:]]
        marker = str(self.http.parsed("sent1")["X-Vance-Id"]).strip()
        query = f"rfc822msgid:{marker}@vance.invalid OR header:X-Vance-Id:{marker}"
        self.assertEqual(queries, [query])
        del self.http.messages["duplicate"]

        search_extras = {"nextPageToken": "fixture-continuation"}

        def search_returns_one_candidate(method, url, options):
            self.assertEqual((method, url), ("GET", GMAIL_URL + "/messages"))
            self.assertEqual(options["params"], {"q": query, "labelIds": "SENT", "maxResults": 2})
            return Response({"messages": [{"id": "sent1"}]} | search_extras)

        self.http.override = search_returns_one_candidate
        before_page = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown"):
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertEqual(len(self.http.calls) - before_page, 1)
        search_extras.clear()

        message = self.http.parsed("sent1")
        message.replace_header("X-Vance-Id", "0" * 64)
        self.http.messages["sent1"]["raw"] = base64.urlsafe_b64encode(
            message.as_bytes(policy=policy.SMTP)
        ).decode()
        self.http.override = search_returns_one_candidate
        with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as wrong:
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertTrue(wrong.exception.uncertain)
        self.assertTrue(all(method == "GET" for method, _, _ in self.http.calls[before:]))
        self.assertEqual(self.http.send_count, 1)
        digest = str(message["X-Vance-Operation"]).strip()
        self.assertEqual(self.tokens.operation("owner", "task1", digest)["state"], "uncertain")

    def test_journal_failure_after_acceptance_recovers_read_only_after_restart(self):
        self.http.rewrite_message_id = True
        with (
            patch.object(
                self.tokens, "finish", side_effect=sqlite3.OperationalError("synthetic disk failure")
            ),
            patch.object(self.connector, "_verify_mail") as verify,
        ):
            with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as uncertain:
                self.execute("gmail.send", self.email_args())
            self.assertTrue(uncertain.exception.uncertain)
            verify.assert_not_called()
        digest = str(self.http.parsed("sent1")["X-Vance-Operation"]).strip()
        self.assertEqual(self.tokens.operation("owner", "task1", digest)["state"], "reserved")
        count = len(self.http.calls)
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        restarted = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 2000)
        recovered = restarted.execute("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertEqual(recovered.external_id, "sent1")
        self.assertTrue(recovered.verified)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 1)

    def test_accepted_id_is_durable_before_verification_begins(self):
        self.http.rewrite_message_id = True
        with patch.object(self.connector, "_verify_mail", side_effect=SystemExit("synthetic process loss")):
            with self.assertRaises(SystemExit):
                self.execute("gmail.send", self.email_args())
        digest = str(self.http.parsed("sent1")["X-Vance-Operation"]).strip()
        reopened = EncryptedTokenStore(self.temp.name, self.key)
        saved = reopened.operation("owner", "task1", digest)
        self.assertEqual(saved["state"], "submitted")
        self.assertEqual(saved["payload"]["message_id"], "sent1")
        count = len(self.http.calls)
        restarted = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 2000)
        self.assertTrue(restarted.reconcile("gmail.send", self.email_args(), "task1", lambda: True).verified)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 1)

    def test_verified_receipt_write_failure_preserves_read_only_recovery(self):
        self.http.rewrite_message_id = True
        finish = self.tokens.finish
        for failure in (sqlite3.OperationalError, OSError):
            with self.subTest(failure=failure.__name__):
                operation_id = "verified-write-" + failure.__name__

                def fail_verified(account, task, digest, state, payload=None, **options):
                    if state == "verified":
                        raise failure("synthetic verified receipt write failure")
                    return finish(account, task, digest, state, payload, **options)

                with patch.object(self.tokens, "finish", side_effect=fail_verified):
                    with self.assertRaises(ProviderError) as send:
                        self.execute("gmail.send", self.email_args(), operation_id)
                    self.assertTrue(send.exception.uncertain)
                    self.assertFalse(send.exception.retryable)
                    sent_id = "sent" + str(self.http.send_count)
                    digest = str(self.http.parsed(sent_id)["X-Vance-Operation"]).strip()
                    saved = self.tokens.operation("owner", operation_id, digest)
                    self.assertEqual(saved["state"], "uncertain")
                    self.assertEqual(saved["payload"]["message_id"], sent_id)
                    count, sends = len(self.http.calls), self.http.send_count
                    with self.assertRaises(ProviderError) as reconcile:
                        self.connector.reconcile("gmail.send", self.email_args(), operation_id, lambda: True)
                    self.assertTrue(reconcile.exception.uncertain)
                    self.assertFalse(reconcile.exception.retryable)
                    self.assertEqual(
                        self.tokens.operation("owner", operation_id, digest)["payload"], saved["payload"]
                    )
                restarted = GoogleConnector(
                    "owner",
                    EncryptedTokenStore(self.temp.name, self.key),
                    session=self.http,
                    clock=lambda: 2000,
                )
                recovered = restarted.reconcile("gmail.send", self.email_args(), operation_id, lambda: True)
                self.assertTrue(recovered.verified)
                self.assertEqual(recovered.external_id, sent_id)
                self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
                self.assertEqual(self.http.send_count, sends)

    def test_identical_messages_cannot_share_operation_identity(self):
        self.http.rewrite_message_id = True
        first = self.execute("gmail.send", self.email_args(), "first-operation")
        self.http.fail_verify = True
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args(), "second-operation")
        original = self.http.parsed("sent1")
        other = self.http.parsed("sent2")
        marker = str(other["X-Vance-Id"])
        self.assertEqual(str(original["X-Vance-Operation"]), str(other["X-Vance-Operation"]))
        self.assertNotEqual(str(original["X-Vance-Id"]), marker)
        other.replace_header("X-Vance-Id", str(original["X-Vance-Id"]))
        self.http.messages["sent2"]["raw"] = base64.urlsafe_b64encode(other.as_bytes()).decode()
        count = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as wrong:
            self.connector.reconcile("gmail.send", self.email_args(), "second-operation", lambda: True)
        self.assertTrue(wrong.exception.uncertain)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 2)
        other.replace_header("X-Vance-Id", marker)
        self.http.messages["sent2"]["raw"] = base64.urlsafe_b64encode(other.as_bytes()).decode()
        recovered = self.connector.reconcile(
            "gmail.send", self.email_args(), "second-operation", lambda: True
        )
        self.assertEqual(recovered.external_id, "sent2")
        self.assertNotEqual(recovered.external_id, first.external_id)

    def test_accepted_id_without_unique_operation_marker_remains_uncertain(self):
        self.http.rewrite_message_id = True
        self.http.fail_verify = True
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args())
        message = self.http.parsed("sent1")
        del message["X-Vance-Id"]
        self.http.messages["sent1"]["raw"] = base64.urlsafe_b64encode(message.as_bytes()).decode()
        count = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as uncertain:
            self.connector.reconcile("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertTrue(uncertain.exception.uncertain)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 1)

    def test_legacy_missing_operation_marker_still_requires_exact_rfc_id(self):
        for rewritten in (False, True):
            with self.subTest(rewritten=rewritten):
                operation_id = "legacy-" + str(rewritten)
                self.http.rewrite_message_id = rewritten
                self.http.fail_send = "after"
                with self.assertRaises(ProviderError):
                    self.execute("gmail.send", self.email_args(), operation_id)
                sent_id = "sent" + str(self.http.send_count)
                message = self.http.parsed(sent_id)
                marker = str(message["X-Vance-Id"]).strip()
                del message["X-Vance-Id"]  # Existing journal/message format before this repair.
                self.http.messages[sent_id]["raw"] = base64.urlsafe_b64encode(message.as_bytes()).decode()
                count, sends = len(self.http.calls), self.http.send_count
                if rewritten:
                    with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown") as unknown:
                        self.connector.reconcile("gmail.send", self.email_args(), operation_id, lambda: True)
                    self.assertTrue(unknown.exception.uncertain)
                    with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown"):
                        self.execute("gmail.send", self.email_args(), operation_id)
                else:
                    recovered = self.connector.reconcile(
                        "gmail.send", self.email_args(), operation_id, lambda: True
                    )
                    self.assertTrue(recovered.verified)
                calls = self.http.calls[count:]
                self.assertTrue(all(row[0] == "GET" for row in calls))
                query = f"rfc822msgid:{marker}@vance.invalid OR header:X-Vance-Id:{marker}"
                self.assertEqual(
                    [row[2]["params"]["q"] for row in calls if row[1] == GMAIL_URL + "/messages"],
                    [query, query] if rewritten else [query],
                )
                self.assertEqual(self.http.send_count, sends)

    def test_unknown_send_without_mailbox_evidence_is_never_retried(self):
        self.http.fail_send = "before"
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args())
        with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown"):
            self.execute("gmail.send", self.email_args())
        send_requests = [row for row in self.http.calls if row[1].endswith("/messages/send")]
        self.assertEqual(len(send_requests), 1)

    def test_explicit_rate_limit_can_retry_but_verification_failure_is_uncertain(self):
        self.http.fail_send = "429"
        with self.assertRaises(ProviderError) as caught:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(caught.exception.retryable)
        self.assertFalse(caught.exception.uncertain)
        self.assertEqual(self.tokens.rate_limited_operation_ids("owner", ["task1"]), {"task1"})
        self.assertEqual(self.tokens.rate_limited_operation_ids("other", ["task1"]), set())

        def check_retry_reservation():
            self.assertEqual(self.tokens.rate_limited_operation_ids("owner", ["task1"]), set())

        self.http.before = check_retry_reservation
        self.http.fail_verify = True
        with self.assertRaises(ProviderError) as caught:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(self.tokens.rate_limited_operation_ids("owner", ["task1"]), set())
        recovered = self.connector.reconcile("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertTrue(recovered.verified)
        self.execute("gmail.send", self.email_args())
        self.assertEqual(self.http.send_count, 1)

    def test_reconcile_exact_rate_limit_without_refresh_or_provider_reads(self):
        args = self.email_args()
        self.http.fail_send = "429"
        with self.assertRaisesRegex(ProviderError, "google-rate-limited"):
            self.execute("gmail.send", args)
        before = list(self.http.calls)
        self.tokens.save("owner", self.record | {"expires_at": 900})
        with self.assertRaisesRegex(ProviderError, "operation-rate-limited") as rejected:
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertFalse(rejected.exception.uncertain)
        self.assertFalse(rejected.exception.retryable)
        with self.assertRaisesRegex(ProviderError, "operation-id-reused"):
            self.connector.reconcile("gmail.send", args | {"subject": "Changed"}, "task1", lambda: True)
        with self.assertRaisesRegex(ProviderError, "permission-revoked"):
            self.connector.reconcile("gmail.send", args, "task1", lambda: False)
        self.tokens.save("owner", self.record | {"scopes": []})
        with self.assertRaisesRegex(ProviderError, "google-scope-missing"):
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.tokens.revoke("owner")
        with self.assertRaisesRegex(ProviderError, "google-revoked"):
            self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertEqual(self.http.calls, before)
        self.assertEqual(self.http.messages, {})

    def test_wrong_verification_content_does_not_invent_success(self):
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args())
        parsed = self.http.parsed("sent1")
        parsed.replace_header("To", "other@example.test")
        self.http.messages["sent1"]["raw"] = base64.urlsafe_b64encode(parsed.as_bytes()).decode()
        with self.assertRaises(ProviderError) as caught:
            self.execute("gmail.send", self.email_args())
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(self.http.send_count, 1)

    def test_reply_preserves_thread_and_approved_recipient(self):
        self.http.messages["source1"] = {
            "id": "source1",
            "threadId": "thread-source",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Source <sender@example.test>"},
                    {"name": "Reply-To", "value": "reply@example.test"},
                    {"name": "Subject", "value": FOLDED_SUBJECT},
                    {"name": "Message-ID", "value": "<source@example.test>"},
                    {"name": "References", "value": "<ancestor@example.test>"},
                ]
            },
        }
        args = {
            "message_id": "source1",
            "to": "reply@example.test",
            "subject": FOLDED_SUBJECT,
            "body": "Approved reply",
        }
        result = self.execute("gmail.reply", args)
        parsed = self.http.parsed(result.external_id)
        self.assertEqual(parsed["In-Reply-To"], "<source@example.test>")
        self.assertEqual(parsed["References"], "<ancestor@example.test> <source@example.test>")
        self.assertEqual(result.data["subject"], args["subject"])
        self.assertEqual(result.data["thread_id"], "thread-source")
        with self.assertRaisesRegex(ProviderError, "reply-source-changed"):
            self.execute("gmail.reply", args | {"to": "different@example.test"}, "task2")
        self.assertEqual(self.http.send_count, 1)

        self.http.rewrite_message_id = True
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError) as timed_out:
            self.execute("gmail.reply", args, "reply-timeout")
        self.assertTrue(timed_out.exception.uncertain)
        before = len(self.http.calls)
        recovered = self.execute("gmail.reply", args, "reply-timeout")
        self.assertEqual(recovered.external_id, "sent2")
        self.assertEqual(recovered.data["thread_id"], "thread-source")
        self.assertEqual(recovered.data["to"], args["to"])
        self.assertTrue(all(method == "GET" for method, _, _ in self.http.calls[before:]))
        self.assertEqual(self.http.send_count, 2)

    def test_revocation_between_reply_source_read_and_send_prevents_write(self):
        self.http.messages["source1"] = {
            "id": "source1",
            "threadId": "thread-source",
            "payload": {
                "headers": [
                    {"name": "From", "value": "reply@example.test"},
                    {"name": "Subject", "value": "Subject"},
                    {"name": "Message-ID", "value": "<source@example.test>"},
                ]
            },
        }
        self.http.before = lambda: setattr(self, "allowed", False)
        with self.assertRaisesRegex(ProviderError, "permission-revoked"):
            self.execute(
                "gmail.reply",
                {
                    "message_id": "source1",
                    "to": "reply@example.test",
                    "subject": "Subject",
                    "body": "Do not send",
                },
            )
        self.assertEqual(self.http.send_count, 0)

    def test_gmail_read_uses_existing_decoder_and_marks_untrusted_coverage(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures" / "gmail-message.json"
        message = json.loads(fixture.read_text())
        self.http.messages[message["id"]] = message
        result = self.execute("gmail.read", {"message_id": message["id"]})
        self.assertTrue(result.data["untrusted_content"])
        self.assertTrue(result.data["message"]["texts"])
        self.assertEqual(result.data["coverage"], "partial")
        self.assertFalse(result.data["attachments_retrieved"])

    def test_calendar_creation_recovers_committed_timeout_without_duplicate(self):
        self.http.fail_create = "after"
        with self.assertRaises(ProviderError) as caught:
            self.execute("calendar.create", self.event_args())
        self.assertTrue(caught.exception.uncertain)
        result = self.execute("calendar.create", self.event_args())
        self.assertTrue(result.verified)
        self.assertEqual(self.http.create_count, 1)
        self.assertEqual(result.data["invitation_delivery"], "unknown")
        other = self.execute("calendar.create", self.event_args(), "task2")
        self.assertNotEqual(result.external_id, other.external_id)

    def test_missing_calendar_event_after_committed_timeout_does_not_recreate_it(self):
        args = self.event_args()
        self.http.fail_create = "after"
        with self.assertRaises(ProviderError) as lost:
            self.execute("calendar.create", args)
        self.assertTrue(lost.exception.uncertain)
        [prior] = self.http.events
        del self.http.events[prior]  # A later authenticated GET cannot prove the first write never ran.
        self.tokens = EncryptedTokenStore(self.temp.name, self.key)
        self.connector = GoogleConnector("owner", self.tokens, session=self.http, clock=lambda: 1000)

        before = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "calendar-outcome-unknown") as retry:
            self.execute("calendar.create", args)
        self.assertTrue(retry.exception.uncertain)
        self.assertEqual([call[0] for call in self.http.calls[before:]], ["GET"])
        self.assertEqual(self.http.events, {})
        self.assertEqual(self.http.create_count, 1)

        fresh = self.execute("calendar.create", args, "new-owner-operation")
        self.assertNotEqual(fresh.external_id, prior[1])
        self.assertEqual(self.http.create_count, 2)
        self.assertEqual(list(self.http.events), [("primary", fresh.external_id)])

    def test_stale_event_read_after_committed_update_does_not_send_another_patch(self):
        event = self.event_args()
        created = self.execute("calendar.create", event)
        key = ("primary", created.external_id)
        stale = copy.deepcopy(self.http.events[key])
        args = event | {
            "event_id": created.external_id,
            "etag": stale["etag"],
            "attendees": [],
            "summary": "Updated meeting",
        }
        request = self.http.request

        def lose_patch_response(method, url, **kwargs):
            result = request(method, url, **kwargs)
            if method == "PATCH":
                result.close()
                raise requests.Timeout("fixture lost the committed update response")
            return result

        with patch.object(self.http, "request", side_effect=lose_patch_response):
            with self.assertRaises(ProviderError) as lost:
                self.execute("calendar.update", args, "update1")
        self.assertTrue(lost.exception.uncertain)
        self.assertEqual(self.http.patch_count, 1)
        before = len(self.http.calls)
        self.http.override = lambda *_: Response(stale)
        with self.assertRaisesRegex(ProviderError, "calendar-outcome-unknown") as retry:
            self.execute("calendar.update", args, "update1")
        self.assertTrue(retry.exception.uncertain)
        self.assertEqual([call[0] for call in self.http.calls[before:]], ["GET"])

        before = len(self.http.calls)
        verified = self.execute("calendar.update", args, "update1")
        self.assertTrue(verified.verified)
        self.assertEqual(verified.data["summary"], args["summary"])
        self.assertEqual([call[0] for call in self.http.calls[before:]], ["GET"])
        self.assertEqual(self.http.patch_count, 1)

    def test_calendar_worker_that_loses_reservation_can_only_reconcile(self):
        reserve = self.tokens.operation
        reserved_elsewhere = False

        def reserve_from_another_worker(*args, **kwargs):
            nonlocal reserved_elsewhere
            if kwargs.get("reserve") and not reserved_elsewhere:
                reserved_elsewhere = True
                self.assertEqual(reserve(*args, **kwargs)["state"], "new")
            return reserve(*args, **kwargs)

        with patch.object(self.tokens, "operation", side_effect=reserve_from_another_worker):
            with self.assertRaisesRegex(ProviderError, "calendar-outcome-unknown") as lost:
                self.execute("calendar.create", self.event_args())
        self.assertTrue(lost.exception.uncertain)
        self.assertEqual([call[0] for call in self.http.calls], ["GET", "GET"])
        self.assertEqual(self.http.create_count, 0)

    def test_calendar_rate_limit_definite_rejection_preserves_retry(self):
        def deny_write(method, *_):
            self.assertEqual(method, "POST")
            return Response(status=429)

        def missing_event(method, *_):
            self.assertEqual(method, "GET")
            self.http.override = deny_write
            return Response(status=404)

        self.http.override = missing_event
        with self.assertRaisesRegex(ProviderError, "google-rate-limited") as denied:
            self.execute("calendar.create", self.event_args())
        self.assertTrue(denied.exception.retryable)
        self.assertFalse(denied.exception.uncertain)
        self.assertEqual(self.http.create_count, 0)
        self.assertTrue(self.execute("calendar.create", self.event_args()).verified)
        self.assertEqual(self.http.create_count, 1)

    def test_calendar_updates_are_conditional_and_preserve_other_metadata(self):
        event = self.event_args()
        created = self.execute("calendar.create", event)
        key = ("primary", created.external_id)
        self.http.events[key]["extendedProperties"]["private"]["someoneElse"] = "preserve"
        update = event | {
            "event_id": created.external_id,
            "etag": '"v1"',
            "attendees": [],
            "summary": "Updated meeting",
        }
        result = self.execute("calendar.update", update, "update1")
        self.assertEqual(result.data["summary"], "Updated meeting")
        self.assertEqual(self.http.events[key]["extendedProperties"]["private"]["someoneElse"], "preserve")
        with self.assertRaisesRegex(ProviderError, "calendar-version-changed"):
            self.execute("calendar.update", update | {"summary": "Stale overwrite"}, "update2")
        self.assertEqual(self.http.patch_count, 1)

    def test_calendar_date_review_rejects_the_rejected_event_version(self):
        args = self.event_args()
        original = self.execute("calendar.create", args)
        previous = args | {"event_id": original.external_id, "etag": original.data["etag"], "attendees": []}
        begin = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "^calendar-fresh-event-needs-manual-review$"):
            self.connector.current_event_for_date_review(previous, lambda: True)
        self.assertEqual([method for method, _, _ in self.http.calls[begin:]], ["GET"])
        self.assertEqual(self.http.patch_count, 0)

    def test_calendar_update_preserves_guest_details_after_lost_response(self):
        args = self.event_args() | {"attendees": ["guest@example.test"], "send_updates": "all"}
        original = self.execute("calendar.create", args)
        key = ("primary", original.external_id)
        guest = {"email": "guest@example.test", "responseStatus": "accepted", "optional": True}
        self.http.events[key]["attendees"] = [copy.deepcopy(guest)]
        update = args | {
            "event_id": original.external_id,
            "etag": original.data["etag"],
            "start": "2026-11-18T09:00:00-06:00",
            "end": "2026-11-18T09:30:00-06:00",
        }
        request = self.http.request

        def lose_patch_response(method, url, **kwargs):
            result = request(method, url, **kwargs)
            if method == "PATCH":
                result.close()
                raise requests.Timeout("fixture lost committed update")
            return result

        with patch.object(self.http, "request", side_effect=lose_patch_response):
            with self.assertRaises(ProviderError) as lost:
                self.execute("calendar.update", update, "reschedule")
        self.assertTrue(lost.exception.uncertain)
        self.assertEqual(self.http.patch_count, 1)
        [patch_args] = [details for method, _, details in self.http.calls if method == "PATCH"]
        self.assertNotIn("attendees", patch_args["json"])
        self.assertEqual(patch_args["headers"]["If-Match"], update["etag"])
        self.assertEqual(patch_args["params"], {"sendUpdates": "all"})
        self.assertEqual(self.http.events[key]["attendees"], [guest])

        reopened = EncryptedTokenStore(self.temp.name, self.key)
        connector = GoogleConnector("owner", reopened, session=self.http, clock=lambda: 1000)
        begin = len(self.http.calls)
        receipt = connector.reconcile("calendar.update", update, "reschedule", lambda: True)
        self.assertTrue(receipt.verified)
        self.assertEqual(receipt.data["attendees"], [guest])
        self.assertEqual(receipt.data["start"]["dateTime"], update["start"])
        self.assertEqual([method for method, _, _ in self.http.calls[begin:]], ["GET"])
        self.assertEqual(self.http.patch_count, 1)

    def test_calendar_update_withholds_patch_for_incomplete_guest_snapshot(self):
        args = self.event_args() | {"attendees": ["guest@example.test"], "send_updates": "all"}
        original = self.execute("calendar.create", args)
        event = self.http.events[("primary", original.external_id)]
        event["attendeesOmitted"] = True
        update = args | {"event_id": original.external_id, "etag": original.data["etag"], "attendees": []}
        with self.assertRaisesRegex(ProviderError, "^calendar-attendees-unverified$") as refusal:
            self.execute("calendar.update", update, "incomplete")
        self.assertFalse(refusal.exception.uncertain)
        self.assertEqual(event["attendees"], [{"email": "guest@example.test"}])
        self.assertEqual(self.http.patch_count, 0)

    def test_calendar_update_reconciles_only_a_complete_guest_snapshot(self):
        args = self.event_args() | {"attendees": ["guest@example.test"], "send_updates": "all"}
        original = self.execute("calendar.create", args)
        event = self.http.events[("primary", original.external_id)]
        update = args | {
            "event_id": original.external_id,
            "etag": original.data["etag"],
            "summary": "New title",
        }
        request = self.http.request

        def omit_attendees_after_patch(method, url, **kwargs):
            result = request(method, url, **kwargs)
            if method == "PATCH":
                event["attendeesOmitted"] = True
            return result

        with patch.object(self.http, "request", side_effect=omit_attendees_after_patch):
            with self.assertRaisesRegex(ProviderError, "^calendar-write-unverified$") as refusal:
                self.execute("calendar.update", update, "readback")
        self.assertTrue(refusal.exception.uncertain)
        self.assertEqual(self.http.patch_count, 1)
        with self.assertRaisesRegex(ProviderError, "^calendar-outcome-unknown$"):
            self.execute("calendar.update", update, "readback")
        del event["attendeesOmitted"]
        verified = self.execute("calendar.update", update, "readback")
        self.assertTrue(verified.verified)
        self.assertEqual(verified.data["attendees"], [{"email": "guest@example.test"}])
        self.assertEqual(self.http.patch_count, 1)

    def test_calendar_update_applies_an_exact_guest_list_change(self):
        args = self.event_args() | {"attendees": ["guest@example.test"], "send_updates": "all"}
        original = self.execute("calendar.create", args)
        update = args | {
            "event_id": original.external_id,
            "etag": original.data["etag"],
            "attendees": ["different@example.test"],
        }
        verified = self.execute("calendar.update", update, "new-guest")
        [patch_args] = [details for method, _, details in self.http.calls if method == "PATCH"]
        self.assertEqual(patch_args["json"]["attendees"], [{"email": "different@example.test"}])
        self.assertEqual(verified.data["attendees"], [{"email": "different@example.test"}])
        self.assertEqual(self.http.patch_count, 1)

    def test_calendar_invites_and_timezones_need_exact_approval(self):
        with self.assertRaisesRegex(ProviderError, "attendee-notification-approval-required"):
            self.execute("calendar.create", self.event_args() | {"attendees": ["guest@example.test"]})
        with self.assertRaisesRegex(ProviderError, "calendar-timezone-mismatch"):
            self.execute("calendar.create", self.event_args() | {"timezone": "Europe/London"})
        self.assertEqual(self.http.create_count, 0)
        result = self.execute(
            "calendar.create",
            self.event_args() | {"attendees": ["guest@example.test"], "send_updates": "all"},
        )
        self.assertTrue(result.verified)

    def test_freebusy_with_missing_calendar_does_not_claim_available(self):
        args = {"time_min": "2026-11-17T00:00:00Z", "time_max": "2026-11-18T00:00:00Z"}
        result = self.execute("calendar.availability", args)
        self.assertEqual(len(result.data["calendars"]["primary"]["busy"]), 1)
        self.http.busy_error = True
        with self.assertRaisesRegex(ProviderError, "calendar-coverage-incomplete"):
            self.execute("calendar.availability", args)

    def test_freebusy_response_must_cover_the_exact_reviewed_window(self):
        args = {"time_min": "2026-11-20T09:00:00-06:00", "time_max": "2026-11-20T10:00:00-06:00"}
        valid = {
            "timeMin": "2026-11-20T15:00:00.000Z",
            "timeMax": "2026-11-20T16:00:00.000Z",
            "calendars": {"primary": {"busy": []}},
        }
        self.http.override = lambda *_args, **_kwargs: Response(valid)
        receipt = self.execute("calendar.availability", args)
        self.assertTrue(receipt.verified)
        self.assertEqual(receipt.data["time_min"], args["time_min"])
        self.assertEqual(receipt.data["time_max"], args["time_max"])
        self.assertEqual(
            receipt.data["provider_window"], {"time_min": valid["timeMin"], "time_max": valid["timeMax"]}
        )
        for change in (
            {"timeMax": "2026-11-20T15:30:00Z"},
            {"timeMin": "2026-11-20T15:30:00Z"},
            {"timeMin": "2026-11-20T14:00:00Z", "timeMax": "2026-11-20T15:00:00Z"},
            {"timeMin": "2026-11-20T14:59:00Z", "timeMax": "2026-11-20T16:01:00Z"},
            {"timeMin": "2026-11-20T15:00:00"},
            {"timeMax": "unknown"},
            {"timeMin": None},
            {"timeMax": None},
        ):
            with self.subTest(change=change):
                response = {key: value for key, value in (valid | change).items() if value is not None}
                self.http.override = lambda *_args, **_kwargs: Response(response)
                with self.assertRaisesRegex(ProviderError, "^calendar-coverage-incomplete$") as error:
                    self.execute("calendar.availability", args)
                self.assertFalse(error.exception.uncertain)
                self.assertFalse(error.exception.retryable)

    def test_invalid_inputs_do_not_reach_provider(self):
        cases = [
            ("gmail.send", self.email_args() | {"to": "first@example.test,second@example.test"}),
            ("gmail.send", self.email_args() | {"subject": "Injected\nBcc: secret@example.test"}),
            ("gmail.send", self.email_args() | {"unapproved": True}),
            ("gmail.read", {"message_id": "../../secrets"}),
            ("calendar.create", self.event_args() | {"start": "2026-11-17T09:00:00"}),
        ]
        for operation, args in cases:
            with self.subTest(operation=operation, args=args):
                with self.assertRaises(ProviderError):
                    self.execute(operation, args)
        self.assertEqual(self.http.calls, [])

    def test_provider_unauthorized_revokes_connection_without_logging_body(self):
        self.http.override = lambda *args: Response({"error": "private-secret"}, status=401)
        with self.assertRaises(ProviderError) as caught:
            self.execute("gmail.search", {"query": "in:inbox"})
        self.assertNotIn("private-secret", str(caught.exception))
        self.assertEqual(self.tokens.status("owner")["reason"], "google-revoked")

    def test_same_task_in_two_workers_sends_at_most_once(self):
        entered, release = threading.Event(), threading.Event()
        original = self.http.request
        outcome = []

        def block_send(method, url, **kwargs):
            if url.endswith("/messages/send"):
                entered.set()
                if not release.wait(5):
                    raise AssertionError("send gate timed out")
            return original(method, url, **kwargs)

        self.http.request = block_send

        def first_worker():
            try:
                outcome.append(self.execute("gmail.send", self.email_args()))
            except Exception as error:
                outcome.append(error)

        thread = threading.Thread(target=first_worker)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown"):
                self.execute("gmail.send", self.email_args())
        finally:
            release.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(outcome[0].verified)
        self.assertEqual(self.http.send_count, 1)

    def oauth_fixture(self, identity, *, scope=None, during_login=None, publish=None):
        client = Path(self.temp.name) / "test-oauth-client.json"
        client.write_text(
            json.dumps(
                {
                    "installed": {
                        "client_id": "test-client",
                        "client_secret": "test-secret",
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": TOKEN_URL,
                    }
                }
            )
        )
        credentials = SimpleNamespace(
            token="login-token",
            refresh_token="login-refresh",
            expiry=__import__("datetime").datetime(2030, 1, 1),
        )

        def login(**kwargs):
            self.assertEqual(kwargs["host"], "127.0.0.1")
            self.assertEqual(kwargs["port"], 0)
            self.assertEqual(kwargs["timeout_seconds"], 180)
            self.assertIsNone(kwargs["authorization_prompt_message"])
            if during_login:
                during_login()
            return credentials

        fake = SimpleNamespace(
            oauth2session=SimpleNamespace(token={"scope": scope or " ".join(SCOPES)}), run_local_server=login
        )
        with patch(
            "google_auth_oauthlib.flow.InstalledAppFlow.from_client_config", return_value=fake
        ) as factory:
            with patch("imperium.pilot.google._request", return_value=identity):
                result = authorize_google(
                    "owner", client, self.tokens, expected_email="owner@example.test", publish=publish
                )
            self.assertTrue(factory.call_args.kwargs["autogenerate_code_verifier"])
        return result

    def test_oauth_denial_and_timeout_are_sanitized_without_publication(self):
        from google_auth_oauthlib.flow import WSGITimeoutError
        from oauthlib.oauth2 import AccessDeniedError

        before = self.tokens.status("owner")
        identity = {"sub": "verified-subject", "email": "owner@example.test", "email_verified": True}
        for failure, code in (
            (AccessDeniedError(description="fixture-sensitive-provider-description"), "google-authorization-denied"),
            (WSGITimeoutError("fixture-sensitive-callback"), "google-authorization-timeout"),
        ):
            def fail():
                raise failure

            with self.subTest(code=code), self.assertRaises(ProviderError) as outcome:
                self.oauth_fixture(identity, during_login=fail)
            self.assertEqual(outcome.exception.code, code)
            self.assertNotIn("fixture-sensitive", str(outcome.exception))
            self.assertEqual(self.tokens.status("owner"), before)

    def test_oauth_identity_and_actual_scopes_are_checked(self):
        identity = {"sub": "verified-subject", "email": "owner@example.test", "email_verified": True}
        result = self.oauth_fixture(identity, scope="openid https://www.googleapis.com/auth/userinfo.email")
        self.assertEqual(result["subject"], "verified-subject")
        with self.assertRaisesRegex(ProviderError, "google-scope-missing"):
            self.execute("gmail.send", self.email_args())
        with self.assertRaisesRegex(ProviderError, "google-account-mismatch"):
            self.oauth_fixture(identity | {"email": "someone-else@example.test"})
        with self.assertRaisesRegex(ProviderError, "google-identity-unverified"):
            self.oauth_fixture(identity | {"email_verified": False})

    def test_oauth_cannot_override_a_disconnect_during_consent(self):
        with self.assertRaisesRegex(ProviderError, "connection-changed"):
            self.oauth_fixture(
                {"sub": "verified-subject", "email": "owner@example.test", "email_verified": True},
                during_login=lambda: self.tokens.revoke("owner"),
            )
        self.assertFalse(self.tokens.status("owner")["connected"])

    def test_oauth_publication_uses_verified_identity_and_the_original_revision(self):
        starting = self.tokens.revision("owner")
        published = []

        def lifecycle(record, revision):
            self.assertEqual(self.tokens.status("owner")["subject"], "google-subject")
            self.assertEqual(record["subject"], "consented-subject")
            self.assertEqual(record["email"], "owner@example.test")
            published.append(revision)
            self.tokens.save("owner", record, expected_revision=revision)

        identity = {"sub": "consented-subject", "email": "owner@example.test", "email_verified": True}
        with self.assertRaisesRegex(ProviderError, "google-identity-unverified"):
            self.oauth_fixture(identity | {"email_verified": False}, publish=lifecycle)
        self.assertEqual(published, [])
        self.assertEqual(self.oauth_fixture(identity, publish=lifecycle)["subject"], "consented-subject")
        self.assertEqual(published, [starting])

    def test_disconnect_stays_local_even_when_provider_revocation_fails(self):
        self.http.override = lambda *args: Response(status=503)
        result = revoke_google("owner", self.tokens, session=self.http)
        self.assertEqual(result, {"locally_revoked": True, "provider_revocation": "unconfirmed"})
        self.assertFalse(self.tokens.status("owner")["connected"])

    def test_reconnecting_a_different_google_account_does_not_reuse_old_send(self):
        self.execute("gmail.send", self.email_args())
        self.tokens.save("owner", self.record | {"subject": "different-google-subject"})
        with self.assertRaisesRegex(ProviderError, "operation-id-reused"):
            self.execute("gmail.send", self.email_args())
        self.assertEqual(self.http.send_count, 1)

    def test_connection_replacement_before_dispatch_cannot_send_or_book(self):
        for operation, args in (("gmail.send", self.email_args()), ("calendar.create", self.event_args())):
            with self.subTest(operation=operation):
                self.tokens.save("owner", self.record)
                reserve = self.tokens.operation

                def swap(*parameters, **options):
                    result = reserve(*parameters, **options)
                    if options.get("reserve"):
                        self.tokens.save(
                            "owner",
                            self.record
                            | {
                                "subject": "replacement-subject",
                                "email": "other@example.test",
                                "access_token": "replacement-access",
                            },
                        )
                    return result

                with patch.object(self.tokens, "operation", side_effect=swap):
                    with self.assertRaisesRegex(ProviderError, "connection-changed"):
                        self.execute(operation, args, operation_id=operation)
                self.assertEqual((self.http.send_count, self.http.create_count), (0, 0))
                self.assertFalse(any(call[0] == "POST" for call in self.http.calls))

    def test_connection_replacement_before_verification_commit_preserves_only_acceptance(self):
        verify = self.connector._verify_mail

        def replace_after_read(*parameters, **options):
            evidence = verify(*parameters, **options)
            self.tokens.save("owner", self.record | {"access_token": "replacement-access"})
            return evidence

        args = self.email_args()
        with patch.object(self.connector, "_verify_mail", side_effect=replace_after_read):
            with self.assertRaisesRegex(ProviderError, "gmail-send-unverified") as error:
                self.execute("gmail.send", args)
        self.assertTrue(error.exception.uncertain)
        self.assertEqual(self.http.send_count, 1)
        checked_at = len(self.http.calls)
        recovered = self.connector.reconcile("gmail.send", args, "task1", lambda: True)
        self.assertTrue(recovered.verified)
        self.assertEqual(recovered.external_id, "sent1")
        self.assertEqual([call[0] for call in self.http.calls[checked_at:]], ["GET"])
        self.assertEqual(self.http.send_count, 1)

    def test_refresh_within_the_same_attempt_can_send_once(self):
        self.tokens.save("owner", self.record | {"expires_at": 900})
        evidence = self.execute("gmail.send", self.email_args())
        self.assertTrue(evidence.verified)
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(sum(url == TOKEN_URL for _, url, _ in self.http.calls), 1)
        send = next(options for _, url, options in self.http.calls if url.endswith("/messages/send"))
        self.assertEqual(send["headers"]["Authorization"], "Bearer fresh-test-token")

    def test_calendar_connection_loss_before_journaling_leaves_outcome_uncertain(self):
        verify = self.connector._verify_event

        def revoke_after_read(*parameters):
            verify(*parameters)
            self.tokens.revoke("owner")

        args = self.event_args()
        with patch.object(self.connector, "_verify_event", side_effect=revoke_after_read):
            with self.assertRaisesRegex(ProviderError, "connection-changed") as error:
                self.execute("calendar.create", args)
        self.assertTrue(error.exception.uncertain)
        self.assertEqual(self.http.create_count, 1)
        self.tokens.save("owner", self.record)
        checked_at = len(self.http.calls)
        receipt = self.connector.reconcile("calendar.create", args, "task1", lambda: True)
        self.assertTrue(receipt.verified)
        self.assertEqual([call[0] for call in self.http.calls[checked_at:]], ["GET"])
        self.assertEqual(self.http.create_count, 1)

    def test_cached_receipt_stays_with_the_connection_opened_for_the_attempt(self):
        self.execute("gmail.send", self.email_args())
        lookup = self.tokens.operation

        def replace_after_lookup(*parameters, **options):
            result = lookup(*parameters, **options)
            self.tokens.save("owner", self.record | {"subject": "replacement-subject"})
            return result

        before = len(self.http.calls)
        with patch.object(self.tokens, "operation", side_effect=replace_after_lookup):
            with self.assertRaisesRegex(ProviderError, "connection-changed"):
                self.execute("gmail.send", self.email_args())
        self.assertEqual(len(self.http.calls), before)
        self.assertEqual(self.http.send_count, 1)

    def test_reconcile_missing_journal_never_submits(self):
        for operation, args in (("gmail.send", self.email_args()), ("calendar.create", self.event_args())):
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(ProviderError, "operation-not-recorded"):
                    self.connector.reconcile(operation, args, "missing-task", lambda: True)
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.http.create_count, 0)

    def test_reconcile_accepted_send_and_event_are_read_only(self):
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args(), "sent-task")
        count = len(self.http.calls)
        result = self.connector.reconcile("gmail.send", self.email_args(), "sent-task", lambda: True)
        self.assertTrue(result.verified)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.send_count, 1)
        self.http.fail_create = "after"
        with self.assertRaises(ProviderError):
            self.execute("calendar.create", self.event_args(), "event-task")
        count = len(self.http.calls)
        result = self.connector.reconcile("calendar.create", self.event_args(), "event-task", lambda: True)
        self.assertTrue(result.verified)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))
        self.assertEqual(self.http.create_count, 1)

    def test_reconcile_absent_remote_outcome_never_resubmits_recorded_intent(self):
        self.http.fail_send = "before"
        with self.assertRaises(ProviderError):
            self.execute("gmail.send", self.email_args())
        count = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "gmail-outcome-unknown"):
            self.connector.reconcile("gmail.send", self.email_args(), "task1", lambda: True)
        self.assertTrue(all(row[0] == "GET" for row in self.http.calls[count:]))

    def test_unicode_mail_and_intentional_trailing_newlines_verify_exactly(self):
        args = self.email_args() | {"subject": "Réunion 🌎", "body": "Bonjour 🌎\n\n"}
        result = self.execute("gmail.send", args)
        self.assertTrue(result.verified)
        self.assertEqual(self.http.send_count, 1)

    def test_calendar_update_preserves_unspecified_description(self):
        args = self.event_args() | {"description": "Keep this existing context"}
        created = self.execute("calendar.create", args)
        update = self.event_args() | {
            "event_id": created.external_id,
            "etag": created.data["etag"],
            "attendees": [],
            "summary": "New title",
        }
        changed = self.execute("calendar.update", update, "update1")
        self.assertEqual(
            self.http.events[("primary", created.external_id)]["description"], "Keep this existing context"
        )
        self.execute("calendar.update", update | {"etag": changed.data["etag"], "description": ""}, "update2")
        self.assertEqual(self.http.events[("primary", created.external_id)]["description"], "")


if __name__ == "__main__":
    unittest.main()
