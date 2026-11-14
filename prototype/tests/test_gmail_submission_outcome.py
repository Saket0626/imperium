"""Keep definite Gmail refusals distinct from uncertain submissions."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from imperium.simulated_email import EmailSend, GmailProvider


class SyntheticGmailReply:
    def __init__(self, status, body, mime="application/json"):
        self.status = status
        self.body = body
        self.mime = mime
        self.requests = 0

    def connect(self, host, *, timeout):
        assert host == "gmail.googleapis.com"
        return self

    def request(self, method, path, body, headers):
        assert method == "POST" and path == "/gmail/v1/users/me/messages/send"
        self.requests += 1

    def getresponse(self):
        if self.body is None:
            raise TimeoutError
        return self

    def getheader(self, name, default=None):
        return self.mime if name == "Content-Type" else default

    def read(self, size):
        return self.body[:size]

    def close(self):
        pass


def google_error(status, reason):
    return json.dumps({"error": {"code": status, "errors": [{"reason": reason}],
                                 "message": "Synthetic provider detail"}}).encode()


class GmailSubmissionOutcomeTests(unittest.TestCase):
    def submit(self, path, response, fingerprint="a"*64):
        provider = GmailProvider("sender@example.test", "synthetic-token", connect=response.connect)
        return EmailSend(path, provider)._submit_message(fingerprint,
            ("recipient@example.test", "Synthetic subject", "Synthetic wording"))

    def test_retired_approval_at_request_boundary_does_not_reserve_the_draft(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "send.sqlite"
            response = SyntheticGmailReply(200, b'{"id":"accepted-after-new-review"}')
            message = ("recipient@example.test", "Synthetic subject", "Synthetic wording")
            fingerprint, scope = "a" * 64, "b" * 64
            provider = GmailProvider("sender@example.test", "synthetic-token",
                                    connect=response.connect, current=lambda: False)
            journal = EmailSend(path, provider)
            self.assertEqual(journal._submit_message(fingerprint, message, sender_scope=scope).status,
                             "gmail-not-submitted")
            self.assertEqual(response.requests, 0)
            self.assertEqual(journal.recorded_outcome(fingerprint).status, "gmail-journal-missing")
            self.assertEqual(journal.sender_activity(scope), {"accepted": 0, "refused": 0, "unconfirmed": 0})
            self.assertEqual(self.submit(path, response, fingerprint).status, "gmail-accepted")
            self.assertEqual(response.requests, 1)

    def test_retired_approval_keeps_uncertain_receipt_if_journal_cannot_release_it(self):
        for action in ("RAISE(ABORT, 'synthetic journal failure')", "RAISE(IGNORE)"):
            with self.subTest(sql=action), TemporaryDirectory() as directory:
                path = Path(directory) / "send.sqlite"
                response = SyntheticGmailReply(200, b'{"id":"must-not-send"}')
                message = ("recipient@example.test", "Synthetic subject", "Synthetic wording")
                fingerprint, scope = "a" * 64, "b" * 64

                def block_delete(host, *, timeout):
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute("CREATE TRIGGER refuse_release BEFORE DELETE ON simulated_sends "
                                   f"BEGIN SELECT {action}; END")
                    return response.connect(host, timeout=timeout)

                provider = GmailProvider("sender@example.test", "synthetic-token",
                                        connect=block_delete, current=lambda: False)
                journal = EmailSend(path, provider)
                self.assertEqual(journal._submit_message(fingerprint, message, sender_scope=scope).status,
                                 "outcome-unknown")
                self.assertEqual(journal.recorded_outcome(fingerprint).status, "outcome-unknown")
                self.assertEqual(journal.sender_activity(scope)["unconfirmed"], 1)
                self.assertEqual(self.submit(path, response, fingerprint).status, "outcome-unknown")
                self.assertEqual(response.requests, 0)

    def test_activity_counts_scope_and_exclude_legacy_rows(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "send.sqlite"
            scope, other = "a" * 64, "b" * 64
            message = ("recipient@example.test", "Synthetic subject", "Synthetic wording")
            cases = [
                (scope, 200, b'{"id":"scoped-accepted"}'),
                (scope, 400, google_error(400, "badRequest")),
                (scope, 503, b""),
                (other, 200, b'{"id":"foreign-accepted"}'),
                (None, 200, b'{"id":"legacy-accepted"}'),
            ]
            for index, (sender_scope, status, payload) in enumerate(cases):
                response = SyntheticGmailReply(status, payload)
                provider = GmailProvider("sender@example.test", "synthetic-token", connect=response.connect)
                EmailSend(path, provider)._submit_message(
                    format(index, "064x"), message, sender_scope=sender_scope)
                self.assertEqual(response.requests, 1)
            before = path.read_bytes()
            journal = EmailSend(path, None)
            self.assertEqual(journal.sender_activity(scope), {"accepted": 1, "refused": 1, "unconfirmed": 1})
            self.assertEqual(journal.sender_activity(other), {"accepted": 1, "refused": 0, "unconfirmed": 0})
            self.assertEqual(path.read_bytes(), before)

    def test_existing_uninitialized_or_duplicate_journal_is_uncertain(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "send.sqlite"
            fingerprint = "a" * 64
            history = EmailSend(path, None)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE unrelated (id TEXT)")
            self.assertEqual(history.recorded_outcome(fingerprint).status, "outcome-unknown")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE simulated_sends (fingerprint TEXT, message_id TEXT)")
                db.executemany("INSERT INTO simulated_sends VALUES (?, ?)",
                               [(fingerprint, "valid-receipt"), (fingerprint, None)])
            before = path.read_bytes()
            self.assertEqual(history.recorded_outcome(fingerprint).status, "outcome-unknown")
            self.assertEqual(path.read_bytes(), before)

    def test_definitive_refusal_survives_legacy_journal_and_suppresses_exact_replay(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "send.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE simulated_sends (fingerprint TEXT PRIMARY KEY, message_id TEXT)")
                db.executemany("INSERT INTO simulated_sends VALUES (?, ?)",
                               [("0"*64, None), ("1"*64, "earlier-receipt")])
            for status, reason in ((400, "badRequest"), (401, "authError"), (403, "domainPolicy")):
                with self.subTest(status=status):
                    fingerprint = str(status).zfill(64)
                    refusal = SyntheticGmailReply(status, google_error(status, reason))
                    first = self.submit(path, refusal, fingerprint)
                    self.assertEqual(first.status, "gmail-refused")
                    self.assertIsNone(first.receipt)
                    self.assertEqual(refusal.requests, 1)
                    self.assertEqual(EmailSend(path, None).recorded_outcome(fingerprint), first)
                    restarted = SyntheticGmailReply(200, b'{"id":"new-receipt"}')
                    self.assertEqual(self.submit(path, restarted, fingerprint), first)
                    self.assertEqual(restarted.requests, 0)
            legacy = SyntheticGmailReply(200, b'{"id":"new-receipt"}')
            self.assertEqual(self.submit(path, legacy, "0"*64).status, "outcome-unknown")
            self.assertEqual(self.submit(path, legacy, "1"*64).receipt.message_id, "earlier-receipt")
            self.assertEqual(legacy.requests, 0)
            self.assertEqual(self.submit(path, legacy).receipt.message_id, "new-receipt")
            self.assertEqual(legacy.requests, 1)
            self.assertNotIn(b"Synthetic provider detail", path.read_bytes())

    def test_unrecognized_or_ambiguous_reply_stays_uncertain(self):
        responses = [
            SyntheticGmailReply(403, google_error(403, "rateLimitExceeded")),
            SyntheticGmailReply(403, google_error(400, "domainPolicy")),
            SyntheticGmailReply(401, google_error(401, "authError"), "text/html"),
            SyntheticGmailReply(401, b'{"error":{"code":400,"code":401,"errors":[{"reason":"authError"}]}}'),
            SyntheticGmailReply(400, google_error(400, "badRequest") + b" "*8193),
            SyntheticGmailReply(429, google_error(429, "rateLimitExceeded")),
            SyntheticGmailReply(500, google_error(500, "backendError")),
            SyntheticGmailReply(200, b'{"id":"invalid receipt"}'),
            SyntheticGmailReply(200, None),
        ]
        with TemporaryDirectory() as directory:
            for index, response in enumerate(responses):
                with self.subTest(status=response.status, index=index):
                    path = Path(directory) / f"{index}.sqlite"
                    first = self.submit(path, response)
                    self.assertEqual(first.status, "outcome-unknown")
                    self.assertIsNone(first.receipt)
                    self.assertEqual(EmailSend(path, None).recorded_outcome("a"*64), first)
                    self.assertEqual(self.submit(path, response), first)
                    self.assertEqual(response.requests, 1)
