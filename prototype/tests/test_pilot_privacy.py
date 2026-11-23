"""Local privacy outcomes, real connector against synthetic HTTP state only."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import sqlite3
import unittest

from cryptography.fernet import Fernet

from imperium.pilot.cli import main
from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import (
    CAPABILITIES,
    GMAIL_SEND,
    GMAIL_URL,
    SCOPES,
    TOKEN_URL,
    EncryptedTokenStore,
    GoogleConnector,
    publish_google_connection,
)
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot import presence, privacy
from imperium.pilot.store import Store, encode, identity, utc
from test_pilot_google import GoogleHTTP, Response


SECRET = "synthetic-garden-private-7a9f"
MAIL = {"to": "home@example.test", "subject": SECRET, "body": SECRET + " instructions are message data"}


class Model:
    endpoint = "http://127.0.0.1:8089/v1/chat/completions"

    def __init__(self):
        self.contexts = []
        self.after = None
        self.reply = SECRET

    def respond(self, **context):
        self.contexts.append(context)
        if self.after:
            self.after()
        return {"action": None, "reply": self.reply}, {}


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 1000.0
        self.store = Store(self.root / "main.sqlite3", clock=lambda: self.now)
        for account, tail in (("owner", "01"), ("other", "03")):
            self.store.register(
                account, "+131255501" + tail, "+131255502" + tail, "AC" + "1" * 32, "America/Chicago"
            )
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.key = Fernet.generate_key()
        self.tokens = EncryptedTokenStore(
            self.root / "google",
            self.key,
            on_revoke=lambda account, rev: self.store.revoke(account, "google", provider_revision=rev),
        )
        self.tokens.save(
            "owner",
            {
                "access_token": "synthetic-token",
                "refresh_token": "synthetic-refresh",
                "subject": "synthetic-subject",
                "email": "owner@example.test",
                "scopes": list(SCOPES),
                "expires_at": 5000,
            },
        )
        self.http = GoogleHTTP()
        self.connector = GoogleConnector("owner", self.tokens, session=self.http, clock=lambda: self.now)
        self.model = Model()
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=None,
            connector=lambda _: self.connector,
            capabilities=CAPABILITIES,
            daily_model_calls=100,
            local_token_store=self.tokens,
        )
        self.seq = 0

    def sms(self, text, account="owner"):
        self.seq += 1
        event = f"private-{self.seq}"
        self.assertEqual(self.store.receive(account, event, text), "accepted")
        task_id = identity(account, "conversation", event)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='test',lease_until=? WHERE id=?",
                (self.now + 60, task_id),
            )
        self.pilot._conversation(self.store.task(task_id))
        return self.store.task(task_id)

    def draft(self):
        self.sms("HOME QUEUE " + json.dumps(MAIL))
        with self.store.db() as db:
            return db.execute("SELECT id FROM home_drafts WHERE account_id='owner'").fetchone()[0]

    def review(self):
        draft = self.draft()
        self.sms("HOME REVIEW " + draft)
        with self.store.db() as db:
            return db.execute("SELECT review_id FROM home_drafts WHERE id=?", (draft,)).fetchone()[0]

    def test_home_review_stays_local_when_gmail_has_been_revoked(self):
        record = self.tokens.load("owner")
        self.sms("Company on habitat")
        self.sms("Company online")
        self.tokens.revoke("owner")
        draft = self.draft()
        reply = self.sms("HOME REVIEW " + draft)["result"]
        self.assertIn("Connect Gmail", reply["reply"])
        self.assertIsNone(reply["action"])
        before = presence.inspect(self.store, "owner", "habitat")["drafts"]
        self.assertEqual([(d["id"], d["payload"], d["review_id"]) for d in before], [(draft, MAIL, None)])
        self.assertEqual(self.http.calls, [])
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        still_saved = self.sms("HOME REVIEW " + draft)["result"]
        self.assertIn("permission changed", still_saved["reply"])
        self.assertIsNone(still_saved["action"])
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"][0]["payload"], MAIL)
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.assertEqual(self.http.calls, [])

    def test_home_review_waits_for_connection_publication_then_requires_exact_approval(self):
        record = self.tokens.load("owner")
        self.sms("Company on habitat")
        self.sms("Company online")
        self.store.begin_google_connection_change("owner", "fixture-publication-in-progress")
        draft = self.draft()
        reply = self.sms("HOME REVIEW " + draft)["result"]
        self.assertIn("reconnecting", reply["reply"])
        self.assertIsNone(reply["action"])
        self.assertEqual(self.http.calls, [])
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))
        self.store.grant("owner", "gmail.send", {}, self.now + 300)
        action = self.sms("HOME REVIEW " + draft)["result"]["action"]
        self.assertIsNotNone(action)
        reviewed = self.store.task(action)
        self.assertEqual(reviewed["state"], "proposed")
        self.assertEqual(reviewed["args"]["arguments"], MAIL)
        self.assertEqual(self.http.calls, [])
        self.assertIsNone(self.sms("HOME REVIEW " + draft)["result"]["action"])
        self.sms("APPROVE " + action)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.pilot._action(self.store.task(action))
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(sent["From"], record["email"])
        self.assertEqual(sent["To"], MAIL["to"])
        self.assertEqual(sent["Subject"], MAIL["subject"])
        self.assertEqual(sent.get_body().get_content().rstrip(), MAIL["body"])
        self.assertIsNone(self.sms("HOME REVIEW " + draft)["result"]["action"])
        self.assertEqual(self.http.send_count, 1)

    def test_home_review_holds_when_gmail_connection_lacks_send_scope(self):
        record = self.tokens.load("owner")
        self.tokens.save("owner", record | {"scopes": sorted(set(record["scopes"]) - {GMAIL_SEND})})
        self.sms("Company on habitat")
        self.sms("Company online")
        draft = self.draft()
        reply = self.sms("HOME REVIEW " + draft)["result"]
        self.assertIn("permission to send", reply["reply"])
        self.assertIsNone(reply["action"])
        self.assertEqual(self.http.calls, [])

    def test_dispatch_boundary_link_loss_during_gmail_refresh_allows_fresh_home_review(self):
        record = self.tokens.load("owner")
        self.tokens.save("owner", record | {"client_id": "synthetic-client", "expires_at": self.now})
        self.sms("Company on habitat")
        self.sms("Company online")
        original = self.review()
        self.assertTrue(self.store.approve("owner", original))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='refresh',lease_until=? WHERE id=?",
                (self.now + 60, original),
            )

        def lose_link():
            self.assertEqual(self.store.receive("owner", "link-loss", "Company offline"), "accepted")

        self.http.refresh_callback = lose_link
        self.pilot._run_task(self.store.task(original))
        self.http.refresh_callback = None
        self.assertEqual([(method, url) for method, url, _ in self.http.calls], [("POST", TOKEN_URL)])
        saved = self.store.task(original)
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]), ("cancelled", "ready", "home-link-interrupted")
        )
        self.assertIsNone(saved["approved_until"])
        self.assertEqual(self.http.send_count, 0)

        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.sms("Company online")
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        self.assertEqual((draft["review_id"], draft["payload"]), (original, MAIL))
        self.assertFalse(self.store.approve("owner", original))
        replacement = self.sms("HOME REVIEW " + draft["id"])["result"]["action"]
        self.assertIsNotNone(replacement)
        self.assertNotEqual(replacement, original)
        self.assertEqual(self.store.task(replacement)["state"], "proposed")
        self.assertEqual(self.http.send_count, 0)
        self.assertTrue(self.store.approve("owner", replacement))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='new-send',lease_until=? WHERE id=?",
                (self.now + 60, replacement),
            )

        request = self.http.request

        def observe_request(method, url, **kwargs):
            if url == GMAIL_URL + "/messages/send":
                self.assertEqual(self.store.task(replacement)["stage"], "issuing")
            return request(method, url, **kwargs)

        with patch.object(self.http, "request", side_effect=observe_request):
            self.pilot._action(self.store.task(replacement))
        self.assertEqual(self.store.task(replacement)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual(str(sent["To"]), MAIL["to"])
        self.assertEqual(str(sent["Subject"]), MAIL["subject"])
        self.assertEqual(sent.get_body().get_content().rstrip(), MAIL["body"])

    def test_dispatch_boundary_calendar_preflight_can_be_cancelled_before_write(self):
        args = {
            "start": utc(self.now + 3600),
            "end": utc(self.now + 5400),
            "summary": "Fixture Calendar entry",
        }
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": args},
            "preflight-cancel",
            approved_until=self.now + 600,
        )
        self.http.before = lambda: self.store.cancel("owner", action)
        self.pilot.run_once()
        saved = self.store.task(action)
        self.assertEqual((saved["state"], saved["stage"]), ("cancelled", "ready"))
        self.assertEqual([method for method, _, _ in self.http.calls], ["GET"])
        self.assertEqual(self.http.create_count, 0)

    def test_home_review_recovers_provably_unsent_google_reservation(self):
        self.exercise_home_reservation_recovery(link_loss=True)

    def test_home_review_keeps_the_original_after_transport_timeout(self):
        self.exercise_home_reservation_recovery(link_loss=False)

    def claim_action_near_deadline(self, name, arguments, key):
        deadline = self.now + 2
        action = self.store.enqueue(
            "owner", "action", {"name": name, "arguments": arguments}, key, state="proposed", expires=deadline
        )
        self.assertTrue(self.store.approve("owner", action))
        task = self.store.claim()
        self.assertEqual(task["id"], action)
        self.assertGreater(task["approved_until"], deadline)
        self.assertGreater(task["lease_until"], deadline)
        return task

    def test_google_deadline_during_gmail_oauth_blocks_submission(self):
        token = self.tokens.load("owner")
        self.tokens.save("owner", token | {"client_id": "fixture", "expires_at": self.now + 1})
        task = self.claim_action_near_deadline("gmail.send", MAIL, "deadline-oauth")
        self.http.refresh_callback = lambda: setattr(self, "now", task["expires"])
        self.pilot._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual((saved["state"], saved["stage"], saved["error"]), ("failed", "ready", "expired"))
        self.assertEqual([(method, url) for method, url, _ in self.http.calls], [("POST", TOKEN_URL)])
        self.assertEqual(self.http.messages, {})
        with self.assertRaisesRegex(ProviderError, "operation-not-recorded"):
            self.connector.reconcile("gmail.send", MAIL, task["id"], lambda: True)
        self.assertEqual(len(self.http.calls), 1)

    def test_google_deadline_during_calendar_preflight_blocks_submission(self):
        args = {"start": utc(self.now + 3600), "end": utc(self.now + 5400), "summary": "Fixture Calendar"}
        task = self.claim_action_near_deadline("calendar.create", args, "deadline-calendar")
        self.http.before = lambda: setattr(self, "now", task["expires"])
        self.pilot._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual((saved["state"], saved["stage"], saved["error"]), ("failed", "ready", "expired"))
        self.assertEqual([method for method, _, _ in self.http.calls], ["GET"])
        self.assertEqual(self.http.events, {})

    def test_google_deadline_after_reservation_records_no_gmail_submission(self):
        task = self.claim_action_near_deadline("gmail.send", MAIL, "deadline-reserved")
        operation = self.tokens.operation

        def reserve(account_id, operation_id, digest, **options):
            record = operation(account_id, operation_id, digest, **options)
            if operation_id == task["id"] and options.get("reserve"):
                self.assertEqual(record["state"], "new")
                self.assertEqual(self.store.task(task["id"])["stage"], "issuing")
                self.now = task["expires"]
            return record

        with patch.object(self.tokens, "operation", side_effect=reserve):
            self.pilot._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]),
            ("failed", "issuing", "action-expired-before-dispatch"),
        )
        self.assertEqual(self.http.calls, [])
        self.assertEqual(self.http.messages, {})
        self.tokens = self.pilot.local_token_store = EncryptedTokenStore(self.root / "google", self.key)
        self.connector.tokens = self.tokens
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.assertTrue(
            self.tokens.write_not_submitted("owner", task["id"], "gmail.send", MAIL, "synthetic-subject")
        )
        for decide in (self.connector.execute, self.connector.reconcile):
            with self.assertRaisesRegex(ProviderError, "operation-not-submitted"):
                decide("gmail.send", MAIL, task["id"], lambda: True)
        status = self.sms("STATUS " + task["id"])["result"]
        self.assertIn("expired before it was dispatched", status["reply"])
        self.assertEqual(status["presentation"]["work_status"]["resolution"], "expired-before-dispatch")
        self.assertEqual(self.http.calls, [])

    def test_google_deadline_does_not_invalidate_an_admitted_gmail_write(self):
        task = self.claim_action_near_deadline("gmail.send", MAIL, "deadline-after-submit")
        self.http.before = lambda: setattr(self, "now", task["expires"])
        self.pilot._run_task(task)
        saved = self.store.task(task["id"])
        self.assertEqual(saved["state"], "verified")
        self.assertEqual([method for method, _, _ in self.http.calls], ["POST", "GET"])
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual((str(sent["To"]), str(sent["Subject"])), (MAIL["to"], MAIL["subject"]))
        self.assertEqual(sent.get_body().get_content().rstrip(), MAIL["body"])
        receipt = self.connector.reconcile("gmail.send", MAIL, task["id"], lambda: True)
        self.assertEqual(receipt.as_dict(), saved["result"])
        self.assertEqual(len(self.http.calls), 2)

    def open_short_home_review(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        draft = self.draft()
        original = self.sms("HOME REVIEW " + draft)["result"]["action"]
        self.assertTrue(self.store.approve("owner", original))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET expires=?,state='running',lease='short-home',lease_until=? WHERE id=?",
                (self.now + 2, self.now + 60, original),
            )
        return draft, self.store.task(original)

    def test_home_review_replaces_unissued_expiry_while_the_link_stays_online(self):
        draft, original = self.open_short_home_review()
        record = self.tokens.load("owner")
        self.tokens.save("owner", record | {"client_id": "fixture", "expires_at": self.now + 1})
        self.http.refresh_callback = lambda: setattr(self, "now", original["expires"])
        self.pilot._run_task(original)
        self.assertEqual([(method, url) for method, url, _ in self.http.calls], [("POST", TOKEN_URL)])
        self.assertEqual(self.http.messages, {})
        prior = self.store.task(original["id"])
        self.assertEqual((prior["state"], prior["stage"], prior["error"]), ("failed", "ready", "expired"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.tokens = self.pilot.local_token_store = EncryptedTokenStore(self.root / "google", self.key)
        self.connector.tokens = self.tokens
        self.assertEqual(presence._state(self.store, "owner")["link"], "online")
        self.assertIn("expired before it was dispatched", self.sms("HOME STATUS " + draft)["result"]["reply"])

        changed_args = original["args"] | {"arguments": MAIL | {"to": "wrong@example.test"}}
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(changed_args), original["id"]))
        self.assertIsNone(self.sms("HOME REVIEW " + draft)["result"]["action"])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(original["args"]), original["id"]))

        replacement = self.sms("HOME REVIEW " + draft)["result"]["action"]
        self.assertIsNotNone(replacement)
        self.assertNotEqual(replacement, original["id"])
        saved = self.store.task(replacement)
        self.assertEqual(
            (saved["state"], saved["approved_until"], saved["args"]["arguments"]), ("proposed", None, MAIL)
        )
        retired = self.store.task(original["id"])
        self.assertEqual(
            (retired["state"], retired["error"], retired["expires"]),
            ("failed", "expired", original["expires"]),
        )
        self.assertIsNone(retired["approved_until"])
        self.assertFalse(self.store.approve("owner", original["id"]))
        repeated = self.sms("HOME REVIEW " + draft)["result"]
        self.assertIsNone(repeated["action"])
        self.assertIn(replacement, repeated["reply"])
        with self.store.db() as db:
            self.assertEqual(
                {
                    row[0]
                    for row in db.execute(
                        "SELECT state FROM tasks WHERE sms_review_action=?", (original["id"],)
                    )
                },
                {"cancelled"},
            )
        self.assertEqual(len(self.http.calls), 1)
        self.assertTrue(self.store.approve("owner", replacement))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='replacement',lease_until=? WHERE id=?",
                (self.now + 60, replacement),
            )
        self.pilot._run_task(self.store.task(replacement))
        self.assertEqual(self.store.task(replacement)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual((str(sent["To"]), str(sent["Subject"])), (MAIL["to"], MAIL["subject"]))
        self.assertEqual(sent.get_body().get_content().rstrip(), MAIL["body"])

    def test_home_review_retires_an_expired_ready_lease_during_oauth(self):
        draft, original = self.open_short_home_review()
        record = self.tokens.load("owner")
        self.tokens.save("owner", record | {"client_id": "fixture", "expires_at": self.now + 1})
        replacements = []

        def review_at_deadline():
            self.now = original["expires"]
            self.assertEqual(self.store.task(original["id"])["stage"], "ready")
            self.assertGreater(original["lease_until"], self.now)
            replacements.append(self.sms("HOME REVIEW " + draft)["result"]["action"])

        self.http.refresh_callback = review_at_deadline
        self.pilot._run_task(original)
        [replacement] = replacements
        self.assertIsNotNone(replacement)
        retired = self.store.task(original["id"])
        self.assertEqual(
            (retired["state"], retired["stage"], retired["error"]), ("failed", "ready", "expired")
        )
        self.assertIsNone(retired["lease"])
        self.assertFalse(self.store.mark_issuing(original))
        self.assertIsNone(self.store.task(replacement)["approved_until"])
        self.assertEqual([(method, url) for method, url, _ in self.http.calls], [("POST", TOKEN_URL)])
        self.assertEqual(self.http.messages, {})

    def exercise_home_reservation_recovery(self, *, link_loss):
        self.sms("Company on habitat")
        self.sms("Company online")
        original = self.review()
        self.assertTrue(self.store.approve("owner", original))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='reserved-send',lease_until=? WHERE id=?",
                (self.now + 60, original),
            )
        reservation = self.tokens.operation

        def reserve(account_id, operation_id, digest, **options):
            record = reservation(account_id, operation_id, digest, **options)
            if link_loss and options.get("reserve") and operation_id == original and record["state"] == "new":
                self.assertEqual(
                    self.store.receive("owner", "link-after-reserve", "Company offline"), "accepted"
                )
            return record

        if not link_loss:
            self.http.fail_send = "before"  # The fixture transport was called, but observed no acceptance.
        with patch.object(self.tokens, "operation", side_effect=reserve):
            self.pilot._run_task(self.store.task(original))
        self.assertEqual(self.http.send_count, 0)
        before = len(self.http.calls)
        self.assertEqual(before, 0 if link_loss else 1)

        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.tokens = self.pilot.local_token_store = EncryptedTokenStore(self.root / "google", self.key)
        self.connector.tokens = self.tokens
        self.sms("Company online")
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        self.assertEqual(draft["review_id"], original)
        self.assertFalse(self.store.approve("owner", original))
        if link_loss:
            record = self.tokens.load("owner")
            self.tokens.save("owner", record | {"subject": "different-subject"})
            self.assertIsNone(self.sms("HOME REVIEW " + draft["id"])["result"]["action"])
            self.tokens.save("owner", record)
        review = self.sms("HOME REVIEW " + draft["id"])["result"]
        self.assertEqual(len(self.http.calls), before)
        if not link_loss:
            self.assertIsNone(review["action"])
            self.assertIn(original, review["reply"])
            self.assertEqual(self.store.task(original)["state"], "uncertain")
            return
        replacement = review["action"]
        self.assertIsNotNone(replacement)
        self.assertNotEqual(replacement, original)
        self.assertTrue(
            self.tokens.write_not_submitted("owner", original, "gmail.send", MAIL, record["subject"])
        )
        other_payload = MAIL | {"to": "different@example.test"}
        self.assertFalse(
            self.tokens.write_not_submitted("owner", original, "gmail.send", other_payload, record["subject"])
        )
        for operation in (self.connector.reconcile, self.connector.execute):
            with self.assertRaisesRegex(ProviderError, "operation-not-submitted"):
                operation("gmail.send", MAIL, original, lambda: True)
        self.assertEqual(len(self.http.calls), before)
        saved = self.store.task(original)
        self.assertEqual((saved["state"], saved["error"]), ("cancelled", "google-write-not-submitted"))
        self.assertEqual(self.store.task(replacement)["state"], "proposed")
        self.assertTrue(self.store.approve("owner", replacement))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='fresh-send',lease_until=? WHERE id=?",
                (self.now + 60, replacement),
            )
        self.pilot._action(self.store.task(replacement))
        self.assertEqual(self.store.task(replacement)["state"], "verified")
        self.assertEqual(self.http.send_count, 1)
        sent = self.http.parsed("sent1")
        self.assertEqual((str(sent["To"]), str(sent["Subject"])), (MAIL["to"], MAIL["subject"]))
        self.assertEqual(sent.get_body().get_content().rstrip(), MAIL["body"])

    def test_copy_waits_for_unconfirmed_send_across_google_reconnect(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.assertTrue(self.store.approve("owner", action))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.http.fail_send = "after"
        self.pilot._run_task(self.store.task(action))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.send_count, 1)

        record = self.tokens.load("owner")
        self.tokens.revoke("owner")
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        account = self.store.account("owner")
        self.assertGreater(account["epoch"], self.store.task(action)["epoch"])
        original = presence.inspect(self.store, "owner", "habitat")["drafts"][0]
        self.sms("Company offline")
        scope = presence._state(self.store, "owner")["generation"]

        def browser(operation, request, **fields):
            command = {"type": "home-drafts", "operation": operation, "scope": scope, "request": request}
            return presence.browser_home_drafts(self.store, "owner", command | fields, lambda _: True)[
                "draft"
            ]

        frozen = browser("read", "a" * 24, id=original["id"])
        self.assertFalse(frozen["editable"])
        copied = browser("copy", "b" * 24, id=frozen["id"], version=frozen["version"], payload=MAIL)
        self.assertEqual(copied["state"], "queued-local")
        self.assertEqual(copied["payload"], MAIL)
        before = len(self.http.calls)
        offline = self.sms("HOME REVIEW " + copied["id"])["result"]
        self.assertIn("link is offline", offline["reply"])
        self.assertIsNone(offline["action"])
        self.sms("Company online")
        reply = self.sms("HOME REVIEW " + copied["id"])["result"]
        self.assertIn("send is unconfirmed", reply["reply"])
        self.assertIsNone(reply["action"])
        self.assertEqual(len(self.http.calls), before)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)

        self.assertEqual(self.reconcile(action)["data"]["to"], MAIL["to"])
        self.assertTrue(self.http.calls[before:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[before:]))
        fresh = self.sms("HOME REVIEW " + copied["id"])["result"]["action"]
        self.assertIsNotNone(fresh)
        self.assertEqual(self.store.task(fresh)["state"], "proposed")
        self.assertEqual(self.store.task(fresh)["args"]["arguments"], MAIL)
        self.assertEqual(self.http.send_count, 1)

    def copy_home_draft(self, draft_id, request, *, payload=MAIL):
        common = {"type": "home-drafts", "scope": presence._state(self.store, "owner")["generation"]}
        frozen = presence.browser_home_drafts(
            self.store,
            "owner",
            common | {"operation": "read", "request": "a" * 24, "id": draft_id},
            lambda _: True,
        )["draft"]
        copy = common | {
            "operation": "copy",
            "request": request,
            "id": draft_id,
            "version": frozen["version"],
            "payload": payload,
        }
        return presence.browser_home_drafts(self.store, "owner", copy, lambda _: True)["draft"]["id"]

    def test_reentered_home_draft_waits_for_uncertain_send_after_reconnect(self):
        draft, original = self.open_short_home_review()
        self.http.fail_send = "after"
        self.pilot._run_task(original)
        action = original["id"]
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.send_count, 1)

        record = self.tokens.load("owner")
        self.tokens.revoke("owner")
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.sms("Company offline")
        saved = presence.browser_home_drafts(
            self.store,
            "owner",
            {
                "type": "home-drafts",
                "operation": "save",
                "scope": presence._state(self.store, "owner")["generation"],
                "request": "d" * 24,
                "payload": MAIL,
            },
            lambda _: True,
        )["draft"]
        self.assertNotEqual(saved["id"], draft)
        self.assertEqual(saved["payload"], MAIL)
        before = len(self.http.calls)
        self.sms("Company online")
        answer = self.sms("HOME REVIEW " + saved["id"])["result"]
        self.assertIsNone(answer["action"])
        self.assertIn("send is unconfirmed", answer["reply"])
        self.assertEqual(len(self.http.calls), before)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
            row = db.execute("SELECT review_id,copy_origin FROM home_drafts WHERE id=?", (saved["id"],))
            self.assertEqual(tuple(row.fetchone()), (None, None))

        self.sms("Company on drycrew")
        self.sms("HOME QUEUE " + json.dumps(MAIL))
        [separate] = presence.inspect(self.store, "owner", "drycrew")["drafts"]
        self.sms("Company online")
        other_review = self.sms("HOME REVIEW " + separate["id"])["result"]["action"]
        self.assertIsNotNone(other_review)
        self.assertEqual(self.store.task(other_review)["state"], "proposed")
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(len(self.http.calls), before)

        self.sms("Company on habitat")
        self.sms("Company online")
        evidence = self.reconcile(action)
        self.assertEqual(evidence["data"]["to"], MAIL["to"])
        reads = self.http.calls[before:]
        self.assertTrue(reads)
        self.assertTrue(all(method == "GET" for method, _, _ in reads))
        fresh = self.sms("HOME REVIEW " + saved["id"])["result"]["action"]
        self.assertIsNotNone(fresh)
        fresh_task = self.store.task(fresh)
        self.assertEqual((fresh_task["state"], fresh_task["approved_until"]), ("proposed", None))
        self.assertEqual(fresh_task["args"]["arguments"], MAIL)
        self.assertEqual(self.http.send_count, 1)

    def failed_home_send_after_fixture_acceptance(self):
        draft, original = self.open_short_home_review()
        request = self.http.request

        def contradict_mailbox_acceptance(method, url, **kwargs):
            response = request(method, url, **kwargs)
            if method == "POST" and url == GMAIL_URL + "/messages/send":
                response.close()
                return Response(status=400)
            return response

        with patch.object(self.http, "request", side_effect=contradict_mailbox_acceptance):
            self.pilot._run_task(original)
        saved = self.store.task(original["id"])
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]), ("failed", "issuing", "google-http-error")
        )
        self.assertEqual(self.http.send_count, 1)
        return draft, original

    def test_copy_waits_for_failed_issued_send_until_read_only_reconciliation(self):
        draft, original = self.failed_home_send_after_fixture_acceptance()
        record = self.tokens.load("owner")
        self.tokens.revoke("owner")
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        copied = self.copy_home_draft(draft, "b" * 24)
        descendant = self.copy_home_draft(copied, "c" * 24)
        before = len(self.http.calls)
        for candidate in (copied, descendant):
            answer = self.sms("HOME REVIEW " + candidate)["result"]
            self.assertIn("send is unconfirmed", answer["reply"])
            self.assertIsNone(answer["action"])
        self.reconcile(original["id"], account="other", expected=2)
        self.assertEqual(len(self.http.calls), before)
        self.assertEqual(self.store.task(original["id"])["state"], "failed")

        evidence = self.reconcile(original["id"])
        self.assertEqual(evidence["data"]["to"], MAIL["to"])
        self.assertEqual(self.store.task(original["id"])["state"], "verified")
        self.assertTrue(self.http.calls[before:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[before:]))
        new_review = self.sms("HOME REVIEW " + descendant)["result"]["action"]
        saved = self.store.task(new_review)
        self.assertEqual(
            (saved["state"], saved["approved_until"], saved["args"]["arguments"]), ("proposed", None, MAIL)
        )
        self.assertEqual(self.http.send_count, 1)

    def test_home_status_and_notice_report_unverified_failed_issuing_send(self):
        draft, original = self.failed_home_send_after_fixture_acceptance()
        task_id = original["id"]
        with self.store.db() as db:
            notice = db.execute(
                "SELECT content FROM messages WHERE account_id='owner' AND event_id=? AND role='assistant'",
                (task_id,),
            ).fetchone()[0]
        self.assertIn("may have reached", notice)
        self.assertIn("before retrying", notice)
        self.assertNotIn("couldn't complete", notice)

        calls = len(self.http.calls)
        self.pilot.daily_model_calls = 0
        text = "HOME STATUS " + draft
        self.assertIn("may have reached", self.sms(text)["result"]["reply"])
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        voice = session.generate(text, *session.begin(text))
        self.assertIn("may have reached", voice["text"])
        self.assertEqual(voice["timing"]["work_status"]["state"], "failed")
        self.assertEqual(len(self.http.calls), calls)

        self.assertEqual(self.reconcile(task_id)["data"]["to"], MAIL["to"])
        self.assertTrue(all(method == "GET" for method, _, _ in self.http.calls[calls:]))
        calls = len(self.http.calls)
        reply = self.sms(text)["result"]["reply"]
        self.assertIn(MAIL["to"], reply)
        self.assertIn("recipient delivery is unconfirmed", reply)
        self.assertEqual(len(self.http.calls), calls)
        self.assertEqual(self.http.send_count, 1)

    def test_home_status_reports_no_dispatch_when_final_send_authority_was_withdrawn(self):
        draft, original = self.open_short_home_review()
        task_id = original["id"]
        reserve = self.tokens.operation

        def cancel_reserved(account_id, operation_id, digest, **options):
            saved = reserve(account_id, operation_id, digest, **options)
            if operation_id == task_id and options.get("reserve"):
                self.store.cancel(account_id, task_id)
            return saved

        with patch.object(self.tokens, "operation", side_effect=cancel_reserved):
            self.pilot._run_task(original)
        saved = self.store.task(task_id)
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]), ("failed", "issuing", "permission-revoked")
        )
        self.assertTrue(
            self.tokens.write_not_submitted("owner", task_id, "gmail.send", MAIL, "synthetic-subject")
        )
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        with patch.object(
            self.tokens, "unsent_operation_ids", side_effect=AssertionError("unexpected journal read")
        ):
            status = self.sms("HOME STATUS " + draft)["result"]
        self.assertIn("stopped before dispatch", status["reply"])
        self.assertEqual(status["presentation"]["work_status"]["resolution"], "not-dispatched")
        self.assertEqual(self.http.calls, [])

    def failed_home_send_before_transport(self):
        draft, original = self.open_short_home_review()
        operation = self.tokens.operation

        def expire_reserved(account_id, operation_id, digest, **options):
            saved = operation(account_id, operation_id, digest, **options)
            if operation_id == original["id"] and options.get("reserve"):
                self.now = original["expires"]
            return saved

        with patch.object(self.tokens, "operation", side_effect=expire_reserved):
            self.pilot._run_task(original)
        retired = self.store.task(original["id"])
        self.assertEqual(
            (retired["state"], retired["stage"], retired["error"]),
            ("failed", "issuing", "action-expired-before-dispatch"),
        )
        self.assertEqual(self.http.calls, [])
        return draft, original

    def test_copy_retires_failed_reservation_only_with_exact_unsent_proof(self):
        draft, original = self.failed_home_send_before_transport()
        record = self.tokens.load("owner")
        self.tokens.revoke("owner")
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.assertGreater(self.store.account("owner")["epoch"], original["epoch"])
        copied = self.copy_home_draft(draft, "b" * 24)
        self.tokens.save("owner", record | {"subject": "other-google-subject"})
        refused = self.sms("HOME REVIEW " + copied)["result"]
        self.assertIn("send is unconfirmed", refused["reply"])
        self.assertIsNone(refused["action"])
        self.assertIn("operation-id-reused", self.reconcile(original["id"], expected=2))
        self.tokens.save("owner", record)
        self.assertIn("operation-not-submitted", self.reconcile(original["id"], expected=2))

        new_review = self.sms("HOME REVIEW " + copied)["result"]["action"]
        self.assertIsNotNone(new_review)
        self.assertNotEqual(new_review, original["id"])
        retired = self.store.task(original["id"])
        self.assertEqual((retired["state"], retired["error"]), ("cancelled", "google-write-not-submitted"))
        self.assertFalse(self.store.approve("owner", original["id"]))
        saved = self.store.task(new_review)
        self.assertEqual(
            (saved["state"], saved["approved_until"], saved["args"]["arguments"]), ("proposed", None, MAIL)
        )
        self.assertEqual(self.http.calls, [])

    def erase(self, context="habitat", tokens=True):
        return privacy.erase_company(
            self.store, "owner", context, token_store=self.tokens if tokens else None
        )

    def reconcile(self, action, *, account="owner", expected=0):
        output, errors = StringIO(), StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(errors),
            patch("imperium.pilot.cli.read_config", return_value={"state_directory": self.root}),
            patch("imperium.pilot.cli.Store", return_value=self.store),
            patch("imperium.pilot.cli.build", return_value=self.pilot),
        ):
            result = main(["--config", str(self.root / "fixture.json"), "reconcile", account, action])
        self.assertEqual(result, expected, errors.getvalue())
        return json.loads(output.getvalue()) if result == 0 else errors.getvalue()

    def active_dump(self):
        with self.store.db() as db:
            return "\n".join(
                str(tuple(r))
                for table in ("messages", "company_facts", "home_drafts", "tasks", "activity")
                for r in db.execute(f"SELECT * FROM {table} WHERE account_id='owner'")
            )

    def test_erasure_removes_all_scoped_main_content_but_preserves_other_contexts(self):
        self.model.reply = "Unrelated normal reply"
        self.sms("Work note survives")
        self.model.reply = SECRET
        self.sms("Company on personal")
        self.sms("Remember safe: separate-personal-fact")
        self.sms("Company on habitat")
        self.sms("Remember garden: " + SECRET)
        self.sms("Talk to me")
        self.draft()
        self.assertIn(SECRET, self.active_dump())
        result = self.erase()
        self.assertTrue(result["local_content_erased"])
        self.assertNotIn(SECRET, self.active_dump())
        self.assertIn("separate-personal-fact", self.active_dump())
        self.assertIn("Work note survives", self.active_dump())
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.erase()["state"], "complete")
        for path in self.root.glob("main.sqlite3*"):
            self.assertNotIn(SECRET.encode(), path.read_bytes())

    def test_pending_exact_review_is_cancelled_and_never_approvable_after_erasure(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        result = self.erase()
        self.assertEqual(result["state"], "complete")
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "cancelled")
        self.assertNotIn(SECRET, self.active_dump())
        with self.assertRaisesRegex(ValueError, "content-erased"):
            self.store.enqueue("owner", "sms", {"body": SECRET}, "late", parent=action)
        self.assertEqual(self.http.send_count, 0)

    def saved_home_revision(self, original, *, key, state):
        source = self.sms(f"Revise {original}: keep the body {SECRET}")
        revision = source["args"]["revision_id"]
        replacement = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": MAIL}, key, state=state
        )
        notice = self.store.enqueue("owner", "sms", {"body": SECRET}, key + ":notice", parent=source["id"])
        with self.store.db() as db:
            db.execute(
                "UPDATE action_revisions SET target_id=?,replacement_id=?,state='replacement-proposed' WHERE id=?",
                (original, replacement, revision),
            )
            db.execute(
                "UPDATE messages SET content=? WHERE event_id=? AND role='assistant'", (SECRET, source["id"])
            )
        return replacement, notice, source["args"]["event_id"], revision

    def test_legacy_home_revision_erasure_fences_and_reconciles_only_scoped_copies(self):
        self.sms("Company on private-other")
        self.sms("Remember separate: keep this other crew fact")
        self.sms("Company on habitat")
        self.sms("Company online")
        original = self.review()
        self.sms("Company off")
        old, _, _, _ = self.saved_home_revision(original, key="legacy-one", state="cancelled")
        last, notice, source, revision = self.saved_home_revision(old, key="legacy-two", state="waiting")
        other_payload = {"to": "home@example.test", "subject": "Keep", "body": "Separate account message"}
        other = self.store.enqueue(
            "other", "action", {"name": "gmail.send", "arguments": other_payload}, "keep-other"
        )
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        speech = "Remember the body " + SECRET
        generation, voice_event, token = voice.begin(speech)
        reply = voice.generate(speech, generation, voice_event, token)
        self.assertEqual(reply["text"], SECRET)
        self.assertTrue(voice.acknowledge(generation, len(SECRET), complete=True))
        # Reproduce a legacy connector acceptance with no main-journal receipt.
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError):
            self.connector.execute("gmail.send", MAIL, last, lambda: True)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET stage='issuing',state='running' WHERE id=?", (last,))
            db.execute("INSERT INTO revision_turns VALUES('owner',?,?)", (voice_event, revision))
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES('owner',?,'legacy',?,?)",
                (last, encode({"old_copy": SECRET}), self.now),
            )
        self.sms("Company on habitat")
        self.assertEqual(self.store.receive("owner", "erase-legacy", "Company erase"), "accepted")
        with self.store.db() as db:
            self.assertTrue(privacy.blocked(db, "owner", last))
            self.assertTrue(privacy.blocked(db, "owner", notice))
            self.assertTrue(privacy.blocked(db, "owner", source))
        job = self.store.status("owner")["privacy"][0]["id"]
        self.store = Store(self.root / "main.sqlite3", clock=lambda: self.now)
        result = privacy.erase_company(self.store, "owner", None, token_store=self.tokens, resume_job=job)
        self.assertEqual(result["state"], "awaiting-reconciliation")
        self.assertEqual(result["unresolved_tasks"], [last])
        self.assertEqual(self.store.task(last)["args"]["arguments"], MAIL)
        self.assertEqual(self.store.task(notice)["args"], {"content_erased": True})
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE event_id=?", (source,)).fetchone())
            details = db.execute("SELECT detail FROM activity WHERE task_id=?", (last,)).fetchall()
            self.assertEqual({row["detail"] for row in details}, {"{}"})
            self.assertIsNone(
                db.execute("SELECT 1 FROM messages WHERE event_id=?", (voice_event,)).fetchone()
            )
            self.assertEqual(
                tuple(
                    db.execute(
                        "SELECT state,reply FROM local_voice_turns WHERE event_id=?", (voice_event,)
                    ).fetchone()
                ),
                ("interrupted", None),
            )
            self.assertEqual(
                db.execute("SELECT state FROM action_revisions WHERE id=?", (revision,)).fetchone()[0],
                "context-cleared",
            )
        calls = len(self.http.calls)
        receipt = self.connector.reconcile("gmail.send", MAIL, last, lambda: True)
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[calls:]))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt.as_dict()), last)
            )
        result = privacy.erase_company(self.store, "owner", None, token_store=self.tokens, resume_job=job)
        self.assertEqual(result["state"], "complete")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertIn("keep this other crew fact", self.active_dump())
        self.assertEqual(self.store.task(other)["args"]["arguments"], other_payload)
        with self.tokens._db() as db:
            self.assertEqual(
                tuple(
                    db.execute(
                        "SELECT state,payload FROM operations WHERE operation_id=?", (last,)
                    ).fetchone()
                ),
                ("erased", None),
            )
        self.assertEqual(self.http.send_count, 1)
        for path in self.root.glob("main.sqlite3*"):
            self.assertNotIn(SECRET.encode(), path.read_bytes())

    def test_resume_completed_legacy_job_erases_omitted_copies_without_erasing_new_draft(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        original = self.review()
        self.sms("Company off")
        replacement, _, _, revision = self.saved_home_revision(original, key="old-omitted", state="proposed")
        # Save a completed job with the graph edge the old collector missed.
        with self.store.db() as db:
            db.execute("UPDATE action_revisions SET target_id=NULL WHERE id=?", (revision,))
        result = self.erase()
        self.assertEqual(result["state"], "complete")
        with self.store.db() as db:
            db.execute("UPDATE action_revisions SET target_id=? WHERE id=?", (original, revision))
        self.sms("Company on habitat")
        self.sms("Remember new: new content in the same named context")
        new = self.sms('HOME QUEUE {"to":"other@example.test","subject":"New draft","body":"Keep this"}')
        self.assertIn("New draft", self.active_dump())
        resumed = privacy.erase_company(
            self.store, "owner", None, token_store=self.tokens, resume_job=result["job_id"]
        )
        self.assertEqual(resumed["state"], "complete")
        self.assertEqual(self.store.task(replacement)["args"], {"content_erased": True})
        self.assertNotIn(SECRET, self.active_dump())
        self.assertIn("new content in the same named context", self.active_dump())
        self.assertIn("New draft", self.active_dump())
        self.assertEqual(self.store.task(new["id"])["stage"], "ready")
        self.assertEqual(self.http.send_count, 0)

    def test_completed_google_receipt_is_purged_without_replaying_actual_send(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.assertTrue(self.store.approve("owner", action))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.pilot._action(self.store.task(action))
        self.assertEqual(self.http.send_count, 1)
        self.assertEqual(self.erase()["state"], "complete")
        self.assertNotIn(SECRET, self.active_dump())
        with self.tokens._db() as db:
            state, payload = db.execute(
                "SELECT state,payload FROM operations WHERE account='owner' AND operation_id=?", (action,)
            ).fetchone()
        self.assertEqual((state, payload), ("erased", None))
        self.assertEqual(self.http.send_count, 1)
        calls = len(self.http.calls)
        with self.assertRaisesRegex(ProviderError, "operation-content-erased"):
            self.connector.execute("gmail.send", MAIL, action, lambda: True)
        self.assertEqual(len(self.http.calls), calls)
        self.assertEqual(self.http.send_count, 1)

    def test_unknown_effect_blocks_full_erasure_until_read_only_reconciliation(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.store.approve("owner", action)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.http.fail_send = "after"
        with self.assertRaises(ProviderError):
            self.pilot._action(self.store.task(action))
        self.assertEqual(self.http.send_count, 1)
        result = self.erase()
        self.assertEqual(result["state"], "awaiting-reconciliation")
        self.assertFalse(result["local_content_erased"])
        self.assertEqual(result["unresolved_tasks"], [action])
        self.assertEqual(self.store.task(action)["args"]["arguments"], MAIL)
        self.assertFalse(self.store.current(self.store.task(action)))
        approved_identity = self.tokens.load("owner")
        self.tokens.revoke("owner")
        self.assertGreater(self.store.account("owner")["epoch"], self.store.task(action)["epoch"])
        before = len(self.http.calls)
        self.reconcile(action, expected=2)
        self.assertEqual(len(self.http.calls), before)
        self.store.revoke("owner", "google")  # The explicit reconnect command clears old working context.
        self.tokens.save("owner", approved_identity | {"subject": "a-different-google-identity"})
        self.assertIn("operation-id-reused", self.reconcile(action, expected=2))
        self.reconcile(action, account="other", expected=2)
        self.assertEqual(len(self.http.calls), before)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.tokens.save("owner", approved_identity)
        proof = self.reconcile(action)
        self.assertEqual(proof["data"]["to"], MAIL["to"])
        self.assertTrue(self.http.calls[before:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[before:]))
        self.assertEqual(self.store.task(action)["state"], "verified")
        with self.store.db() as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM tasks WHERE kind='sms' AND state='waiting'").fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT event FROM activity WHERE task_id=? ORDER BY id DESC LIMIT 1", (action,)
                ).fetchone()[0],
                "reconciled",
            )
        self.assertEqual(self.erase()["state"], "complete")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(self.http.send_count, 1)

    def test_company_clear_keeps_failed_issued_home_review_until_reconciliation(self):
        draft, action = self.failed_home_send_after_fixture_acceptance()
        task_id = action["id"]
        self.tokens.operation("other", task_id, "unrelated-digest", reserve=True)
        self.tokens.finish("other", task_id, "unrelated-digest", "not-submitted")
        calls = len(self.http.calls)
        result = self.sms("Company clear")["result"]
        self.assertIn("pending or uncertain work", result["reply"])
        saved = presence.inspect(self.store, "owner", "habitat")
        self.assertEqual([entry["id"] for entry in saved["drafts"]], [draft])
        self.assertFalse(self.tokens.erased("owner", task_id))
        self.assertEqual(len(self.http.calls), calls)

        self.assertEqual(self.reconcile(task_id)["data"]["to"], MAIL["to"])
        self.assertTrue(self.http.calls[calls:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[calls:]))
        self.assertIn("local drafts were cleared", self.sms("Company clear")["result"]["reply"])
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"], [])
        self.assertEqual(self.http.send_count, 1)

    def test_company_clear_and_erase_accept_issued_failure_with_unsent_proof(self):
        _, action = self.failed_home_send_before_transport()
        self.tokens.revoke("owner")
        self.assertFalse(self.tokens.status("owner")["connected"])
        self.assertIn("local drafts were cleared", self.sms("Company clear")["result"]["reply"])

        result = self.erase()
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["unresolved_tasks"], [])
        self.assertTrue(self.tokens.erased("owner", action["id"]))
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(self.http.calls, [])

    def test_company_erases_a_rate_limit_rejection_after_google_disconnect(self):
        draft, original = self.open_short_home_review()
        action = original["id"]
        with self.store.db() as db:
            db.execute("UPDATE tasks SET attempts=3 WHERE id=?", (action,))
        self.http.fail_send = "429"
        self.pilot._run_task(self.store.task(action))
        self.assertEqual(self.store.task(action)["result"], {"dispatch": "rate-limited"})
        self.assertEqual(self.http.messages, {})

        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        status = "HOME STATUS " + draft
        reply = session.generate(status, *session.begin(status))
        self.assertEqual(reply["timing"]["work_status"]["resolution"], "rate-limited")
        self.assertIn("Google hit a rate limit", reply["text"])

        self.tokens.revoke("owner")
        self.assertFalse(self.tokens.status("owner")["connected"])
        self.assertIn("local drafts were cleared", self.sms("Company clear")["result"]["reply"])
        result = self.erase()
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["unresolved_tasks"], [])
        self.assertTrue(self.tokens.erased("owner", action))
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(
            [(method, url) for method, url, _ in self.http.calls], [("POST", GMAIL_URL + "/messages/send")]
        )

    def test_erasure_keeps_failed_issued_home_recovery_across_reconnect(self):
        self.sms("Company on personal")
        self.sms("Remember safe: separate-private-fact")
        _, action = self.failed_home_send_after_fixture_acceptance()
        task_id = action["id"]
        calls = len(self.http.calls)
        result = self.erase()
        self.assertEqual(result["state"], "awaiting-reconciliation")
        self.assertFalse(result["local_content_erased"])
        self.assertEqual(result["unresolved_tasks"], [task_id])
        self.assertFalse(self.tokens.erased("owner", task_id))
        saved = self.store.task(task_id)
        self.assertEqual(
            (saved["state"], saved["stage"], saved["approved_until"]), ("uncertain", "issuing", None)
        )
        self.assertEqual(saved["args"]["arguments"], MAIL)
        self.assertFalse(self.store.approve("owner", task_id))
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"], [])
        self.assertEqual(len(self.http.calls), calls)

        record = self.tokens.load("owner")
        self.tokens.revoke("owner")
        publish_google_connection(self.store, self.tokens, "owner", record, self.tokens.revision("owner"))
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.tokens = self.pilot.local_token_store = self.connector.tokens = EncryptedTokenStore(
            self.root / "google", self.key
        )
        self.assertGreater(self.store.account("owner")["epoch"], action["epoch"])
        resume = {"token_store": self.tokens, "resume_job": result["job_id"]}
        self.assertEqual(privacy.erase_company(self.store, "owner", None, **resume)["state"], result["state"])
        self.assertEqual(len(self.http.calls), calls)
        self.assertEqual(self.reconcile(task_id)["data"]["to"], MAIL["to"])
        self.assertTrue(self.http.calls[calls:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[calls:]))
        calls = len(self.http.calls)

        final = privacy.erase_company(self.store, "owner", None, **resume)
        self.assertEqual(final["state"], "complete")
        self.assertTrue(final["local_content_erased"])
        self.assertEqual(final["unresolved_tasks"], [])
        self.assertTrue(self.tokens.erased("owner", task_id))
        self.assertIn("separate-private-fact", self.active_dump())
        self.assertNotIn(SECRET, self.active_dump())
        with self.assertRaisesRegex(ProviderError, "operation-content-erased"):
            self.connector.execute("gmail.send", MAIL, task_id, lambda: True)
        self.assertEqual(privacy.erase_company(self.store, "owner", None, **resume), final)
        self.assertEqual(len(self.http.calls), calls)
        self.assertEqual(self.http.send_count, 1)

    def test_google_unsent_erasure_resumes_after_final_refusal_and_disconnect(self):
        self.sms("Company on personal")
        self.sms("Remember safe: separate-private-fact")
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.assertTrue(self.store.approve("owner", action))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='reserved-send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        reserve = self.tokens.operation
        pending = []

        def erase_after_reservation(account_id, operation_id, digest, **options):
            result = reserve(account_id, operation_id, digest, **options)
            if operation_id == action and options.get("reserve") and result["state"] == "new":
                pending.append(self.erase())
            return result

        with patch.object(self.tokens, "operation", side_effect=erase_after_reservation):
            self.pilot._run_task(self.store.task(action))
        [request] = pending
        self.assertEqual(request["state"], "awaiting-reconciliation")
        self.assertEqual(request["unresolved_tasks"], [action])
        self.assertEqual(self.http.calls, [])
        identity = self.tokens.load("owner")
        self.assertTrue(
            self.tokens.write_not_submitted("owner", action, "gmail.send", MAIL, identity["subject"])
        )

        self.tokens.revoke("owner")
        self.store = Store(self.store.path, clock=lambda: self.now)
        self.tokens = EncryptedTokenStore(self.root / "google", self.key)
        self.connector.tokens = self.tokens
        self.assertFalse(self.tokens.status("owner")["connected"])
        with patch.object(
            self.tokens, "erase_operations", side_effect=OSError("fixture journal unavailable")
        ):
            deferred = privacy.erase_company(
                self.store, "owner", None, token_store=self.tokens, resume_job=request["job_id"]
            )
        self.assertEqual(deferred["state"], "provider-purge-pending")
        self.assertEqual(deferred["unresolved_tasks"], [])
        self.assertNotIn(SECRET, self.active_dump())
        self.assertFalse(self.tokens.erased("owner", action))
        self.store = Store(self.store.path, clock=lambda: self.now)
        completed = privacy.erase_company(
            self.store, "owner", None, token_store=self.tokens, resume_job=request["job_id"]
        )
        self.assertEqual(completed["state"], "complete")
        self.assertTrue(completed["local_content_erased"])
        self.assertEqual(completed["unresolved_tasks"], [])
        self.assertEqual(self.store.task(action)["state"], "cancelled")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertIn("separate-private-fact", self.active_dump())
        for path in self.root.glob("main.sqlite3*"):
            self.assertNotIn(SECRET.encode(), path.read_bytes())
        self.assertTrue(self.tokens.erased("owner", action))
        self.assertEqual(
            privacy.erase_company(
                self.store, "owner", None, token_store=self.tokens, resume_job=request["job_id"]
            ),
            completed,
        )
        self.tokens.save("owner", identity)
        with self.assertRaisesRegex(ProviderError, "operation-content-erased"):
            self.connector.execute("gmail.send", MAIL, action, lambda: True)
        self.assertEqual(self.http.calls, [])

    def test_google_unsent_erasure_does_not_accept_a_timeout_or_another_accounts_proof(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.assertTrue(self.store.approve("owner", action))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.http.fail_send = "before"  # The transport was called and returned no acceptance evidence.
        self.pilot._run_task(self.store.task(action))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(len(self.http.calls), 1)
        self.tokens.operation("other", action, "different-digest", reserve=True)
        self.tokens.finish("other", action, "different-digest", "not-submitted")

        result = self.erase()
        self.assertEqual(result["state"], "awaiting-reconciliation")
        self.assertEqual(result["unresolved_tasks"], [action])
        self.assertEqual(self.store.task(action)["args"]["arguments"], MAIL)
        self.assertFalse(self.tokens.erased("owner", action))
        self.assertFalse(self.tokens.erased("other", action))
        self.assertEqual(len(self.http.calls), 1)

    def test_reconnected_calendar_reconciliation_checks_exact_original_event(self):
        args = {
            "calendar_id": "primary",
            "start": utc(self.now + 3600),
            "end": utc(self.now + 5400),
            "summary": "Approved event",
        }
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": args},
            "calendar-reconnect",
            approved_until=self.now + 600,
        )
        self.http.fail_create = "after"
        self.pilot._run_task(self.store.claim())
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.http.create_count, 1)
        approved_identity = self.tokens.load("owner")
        self.tokens.revoke("owner")
        self.tokens.save("owner", approved_identity)
        (event,) = self.http.events.values()
        before = len(self.http.calls)
        event["summary"] = "Changed elsewhere"
        self.assertIn("calendar-outcome-unknown", self.reconcile(action, expected=2))
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        event["summary"] = args["summary"]
        proof = self.reconcile(action)
        self.assertEqual(proof["external_id"], event["id"])
        self.assertEqual(proof["data"]["summary"], args["summary"])
        self.assertEqual(proof["data"]["start"]["dateTime"], args["start"])
        self.assertEqual(proof["data"]["end"]["dateTime"], args["end"])
        self.assertEqual([call[0] for call in self.http.calls[before:]], ["GET", "GET"])
        self.assertEqual(self.http.create_count, 1)
        self.assertLess(self.store.task(action)["epoch"], self.store.account("owner")["epoch"])

    def test_reconciliation_loses_authority_when_google_subject_switches_during_read(self):
        args = {"to": "fixture@example.test", "subject": "Earlier work", "body": "Exact earlier content"}
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": args},
            "subject-switch",
            approved_until=self.now + 600,
        )
        self.http.fail_send = "after"
        self.pilot._run_task(self.store.claim())
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        current_identity = self.tokens.load("owner")
        before = len(self.http.calls)
        self.http.before = lambda: self.tokens.save(
            "owner", current_identity | {"subject": "replacement-subject"}
        )
        self.reconcile(action, expected=2)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertTrue(self.http.calls[before:])
        self.assertTrue(all(call[0] == "GET" for call in self.http.calls[before:]))
        self.assertEqual(self.http.send_count, 1)

    def test_provider_cleanup_failure_resumes_after_reopening_without_reintroducing_content(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.store.approve("owner", action)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        self.pilot._action(self.store.task(action))
        with patch.object(self.tokens, "erase_operations", side_effect=OSError("synthetic locked journal")):
            self.assertEqual(self.erase()["state"], "provider-purge-pending")
        self.assertNotIn(SECRET, self.active_dump())
        self.store = Store(self.root / "main.sqlite3", clock=lambda: self.now)
        self.assertEqual(self.erase()["state"], "complete")
        self.assertEqual(self.http.send_count, 1)

    def test_late_model_and_playback_cannot_restore_erased_content(self):
        self.sms("Company on habitat")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        generation, event, token = session.begin("A private story")
        self.model.after = self.erase
        with self.assertRaises(ProviderError):
            session.generate("A private story", generation, event, token)
        self.assertFalse(session.acknowledge(generation, 1))
        self.assertNotIn(SECRET, self.active_dump())

    def test_old_token_finish_and_reservation_cannot_restore_provider_content(self):
        self.tokens.operation("owner", "operation", "digest", reserve=True)
        self.tokens.erase_operations("owner", ["operation"])
        self.tokens.finish("owner", "operation", "digest", "verified", {"private": SECRET})
        with self.assertRaisesRegex(ProviderError, "operation-content-erased"):
            self.tokens.operation("owner", "operation", "digest", reserve=True)
        with self.tokens._db() as db:
            self.assertIsNone(
                db.execute("SELECT payload FROM operations WHERE operation_id='operation'").fetchone()[0]
            )
        self.tokens.operation("other", "operation", "digest", reserve=True)

    def test_authenticated_erase_command_reports_actual_local_scope(self):
        self.sms("Company on habitat")
        self.sms("Remember garden: " + SECRET)
        result = self.sms("Company erase")
        self.assertIn("local content was erased", result["result"]["reply"])
        self.assertNotIn(SECRET, self.active_dump())
        self.assertIn("backups aren't erased", result["result"]["reply"])
        count = len(self.model.contexts)
        reply = self.sms("Company erase")
        self.assertIn("Nothing was erased", reply["result"]["reply"])
        self.assertEqual(len(self.model.contexts), count)

    def test_disconnect_purges_working_context_and_imported_facts_but_keeps_explicit_owner_company(self):
        self.sms("Imported source says " + SECRET)
        self.store.remember("owner", "imported", SECRET, "gmail:synthetic-message")
        self.store.remember("owner", "chosen", "owner-explicit-keepsake", "owner-input")
        self.sms("Company on personal")
        self.sms("Remember personal: own-company-fact")
        self.tokens.revoke("owner")
        self.assertNotIn(SECRET, json.dumps(self.store.history("owner")))
        self.assertNotIn(SECRET, json.dumps(self.store.memories("owner")))
        self.assertIn("owner-explicit-keepsake", json.dumps(self.store.memories("owner")))
        self.assertIn("own-company-fact", json.dumps(presence.inspect(self.store, "owner", "personal")))
        epoch = self.store.account("owner")["epoch"]
        self.pilot.sync_google_disconnect("owner")
        self.pilot.sync_google_disconnect("owner")
        self.assertEqual(epoch, self.store.account("owner")["epoch"])
        self.assertEqual(self.http.calls, [])

    def _cached_calendar_read(self, key="cache-read"):
        start, end = utc(self.now + 60), utc(self.now + 3600)
        self.http.events[("primary", "cached-event")] = {
            "id": "cached-event",
            "summary": SECRET,
            "start": {"dateTime": start},
            "end": {"dateTime": end},
            "status": "confirmed",
        }
        self.store.grant("owner", "calendar.list", {}, self.now + 120)
        action = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "calendar.list",
                "arguments": {"calendar_id": "primary", "time_min": utc(self.now), "time_max": end},
            },
            key,
        )
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "verified")
        return action

    def test_disconnect_removes_read_briefing_and_status_renderings_and_retains_delivery_identity(self):
        self.store.set_preferences(
            "owner",
            {
                "temporary_restriction": {
                    "until": self.now + 60,
                    "channels": ["sms"],
                    "allow_urgent": False,
                }
            },
        )
        action = self._cached_calendar_read()
        status = self.sms("Status " + action)
        self.assertIn(SECRET, status["result"]["reply"])
        briefing = self.store.enqueue("owner", "briefing", {}, "cache-briefing")
        self.assertTrue(self.pilot.run_once())
        self.assertIn(SECRET, json.dumps(self.store.task(briefing)["result"]))
        self.http.messages["cached-mail"] = {
            "id": "cached-mail",
            "threadId": "cached-thread",
            "payload": {
                "headers": [
                    {"name": "From", "value": "source@example.test"},
                    {"name": "Subject", "value": SECRET},
                ]
            },
        }
        self.store.grant("owner", "gmail.search", {}, self.now + 120)
        mail = self.store.enqueue(
            "owner", "action", {"name": "gmail.search", "arguments": {"query": "in:inbox"}}, "cache-mail"
        )
        self.assertTrue(self.pilot.run_once())
        self.assertIn(SECRET, json.dumps(self.store.task(mail)["result"]))
        ordinary = self.store.enqueue("owner", "sms", {"body": "Owner-authored reminder"}, "owner-reminder")
        foreign = self.store.enqueue("other", "sms", {"body": SECRET}, "other-reminder")
        parents = action, status["id"], briefing, mail
        with self.store.db() as db:
            reply_ids = {
                parent: row[0]
                for parent in parents
                for row in db.execute("SELECT id FROM tasks WHERE parent=? AND kind='sms'", (parent,))
            }
            self.assertEqual(len(reply_ids), len(parents))
            for reply in reply_ids.values():
                self.assertIn(SECRET, self.store.task(reply)["args"]["body"])
            issued = reply_ids[action]
            db.execute(
                "UPDATE tasks SET stage='issuing',state='submitted',result=? WHERE id=?",
                (encode({"external_id": "existing-native-id", "delivery": "unknown"}), issued),
            )
        before = len(self.http.calls)
        self.tokens.revoke("owner")
        self.assertNotIn(SECRET, self.active_dump())
        for parent in parents:
            self.assertIsNone(self.store.task(parent)["result"])
            self.assertNotIn("body", self.store.task(reply_ids[parent])["args"])
        self.assertEqual(self.store.task(ordinary)["args"]["body"], "Owner-authored reminder")
        self.assertEqual(self.store.task(foreign)["args"]["body"], SECRET)
        self.assertEqual(self.store.delivery("owner", issued, "other-native-id", "delivered"), "refused")
        self.assertEqual(
            self.store.delivery("owner", issued, "existing-native-id", "delivered"), "reconciled"
        )
        self.assertEqual(self.store.delivery("owner", issued, "existing-native-id", "delivered"), "duplicate")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(len(self.http.calls), before)
        self.assertEqual(self.http.send_count, 0)

    def test_lead_briefing_disconnect_clears_gmail_aggregate_and_keeps_owner_record(self):
        workflow = LeadWorkflow(self.store, "owner", {"allowed_sources": ["owner", "gmail"]}, None)
        self.store.grant("owner", "gmail.read", {}, self.now + 500)
        for source, provider, operation in (
            ("owner", "owner", "lead.intake"),
            ("gmail", "google", "gmail.read"),
        ):
            workflow.intake(
                source,
                source + "-fixture",
                {"email": f"{source}@example.test", "need": "fixture request"},
                Evidence(provider, operation, source + "-fixture", utc(self.now), {"coverage": "complete"}),
            )
        self.store.set_preferences("owner", {"briefing_categories": ["business"]})
        briefing = self.store.enqueue("owner", "briefing", {}, "google-lead-briefing")
        self.assertTrue(self.pilot.run_once())
        [source] = self.store.task(briefing)["result"]["sources"]
        self.assertTrue(source["uses_google"])
        self.assertEqual(source["records"][0]["total"], 2)
        with self.store.read_db() as db:
            reply = db.execute("SELECT id FROM tasks WHERE parent=? AND kind='sms'", (briefing,)).fetchone()[
                0
            ]
        self.assertIn("2 new lead records", self.store.task(reply)["args"]["body"])

        self.tokens.revoke("owner")
        reopened = Store(self.store.path, clock=lambda: self.now)
        self.assertIsNone(reopened.task(briefing)["result"])
        self.assertEqual(reopened.task(reply)["state"], "cancelled")
        self.assertNotIn("body", reopened.task(reply)["args"])
        self.assertNotIn("2 new lead records", self.active_dump())
        self.assertEqual([record["source"] for record in workflow.records()], ["owner"])

        next_briefing = reopened.enqueue("owner", "briefing", {}, "owner-lead-briefing")
        with patch.object(self.pilot, "store", reopened):
            self.assertTrue(self.pilot.run_once())
        [owner_source] = reopened.task(next_briefing)["result"]["sources"]
        self.assertFalse(owner_source["uses_google"])
        self.assertEqual(owner_source["records"][0]["total"], 1)
        self.assertEqual(self.http.calls, [])

    def test_dispatch_repairs_missed_disconnect_before_sending_saved_read(self):
        action = self._cached_calendar_read()
        with self.store.db() as db:
            reply_id = db.execute("SELECT id FROM tasks WHERE parent=? AND kind='sms'", (action,)).fetchone()[
                0
            ]
        self.assertIn(SECRET, self.store.task(reply_id)["args"]["body"])
        self.tokens.on_revoke = None
        self.tokens.revoke("owner")
        attempted = []

        class SMS:
            def submit(self, **payload):
                attempted.append(payload)
                return "fixture-accepted"

        self.pilot.sms_adapter = lambda _: SMS()
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(attempted, [])
        self.assertEqual(self.store.task(reply_id)["state"], "cancelled")
        self.assertNotIn(SECRET, self.active_dump())

    def test_disconnect_clears_ordinary_reply_copies_and_preserves_delivery_and_company(self):
        action = self._cached_calendar_read()
        read = self.store.task(action)["result"]
        self.assertIn(SECRET, json.dumps(read))
        self.store.remember("owner", "calendar label", SECRET, "calendar:cached-event")
        sent = []

        def submit(**payload):
            sent.append(payload)
            return f"fixture-native-{len(sent)}"

        self.pilot.sms_adapter = lambda _: SimpleNamespace(submit=submit)
        self.assertTrue(self.pilot.run_once())
        self.model.reply = "The saved planning label was " + SECRET
        first = self.sms("Tell me the saved planning label")
        self.assertIn(SECRET, json.dumps(self.model.contexts[-1]["memories"]))
        self.assertTrue(self.pilot.run_once())
        second = self.sms("Repeat the label from your previous message")
        self.assertIn(SECRET, json.dumps(self.model.contexts[-1]["history"]))
        other = self.sms("Tell me about my own label", account="other")
        self.sms("Company on personal")
        company = self.sms("Short game")
        self.assertTrue(company["result"]["reply"])
        with self.store.db() as db:
            copied = {
                parent: db.execute(
                    "SELECT id FROM tasks WHERE parent=? AND kind='sms'", (parent,)
                ).fetchone()[0]
                for parent in (first["id"], second["id"], company["id"], other["id"])
            }
        signed_id = copied[first["id"]]
        accepted = self.store.task(signed_id)
        self.assertEqual(accepted["state"], "submitted")
        self.assertIn(SECRET, self.store.task(copied[second["id"]])["args"]["body"])

        self.tokens.revoke("owner")
        self.assertNotIn(SECRET, self.active_dump())
        for turn in (first, second):
            saved = self.store.task(turn["id"])
            self.assertEqual(saved["args"]["text"], turn["args"]["text"])
            self.assertEqual(saved["result"]["presentation"], turn["result"]["presentation"])
            self.assertNotIn("reply", saved["result"])
            self.assertNotIn("body", self.store.task(copied[turn["id"]])["args"])
        self.assertEqual(self.store.task(copied[second["id"]])["state"], "cancelled")
        self.assertEqual(self.store.task(company["id"])["result"], company["result"])
        self.assertEqual(self.store.task(copied[company["id"]])["args"]["body"], company["result"]["reply"])
        self.assertEqual(self.store.task(other["id"])["result"], other["result"])
        self.assertIn(SECRET, self.store.task(copied[other["id"]])["args"]["body"])
        receipt = accepted["result"]["external_id"]
        self.assertEqual(self.store.delivery("owner", signed_id, "wrong-id", "delivered"), "refused")
        self.assertEqual(self.store.delivery("owner", signed_id, receipt, "delivered"), "reconciled")
        self.assertEqual(self.store.delivery("owner", signed_id, receipt, "delivered"), "duplicate")
        self.assertEqual(len(sent), 2)

    def retire_fixture_reply_with_older_journal(self, old, *, revocation=None, publication=None):
        with self.store.db() as db:
            if revocation is not None:
                db.execute(
                    "INSERT INTO google_disconnects(account_id,revision,cached_reads_cleared) VALUES('owner',?,1)",
                    (revocation,),
                )
            if publication is not None:
                db.execute(
                    "INSERT INTO google_connection_changes(account_id,publication_id) VALUES('owner',?)",
                    (publication,),
                )
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            db.execute("DELETE FROM messages WHERE account_id='owner'")
            db.execute(
                "UPDATE tasks SET state='cancelled',error='google-disconnected' WHERE parent=?", (old["id"],)
            )

    def test_previously_applied_disconnect_repairs_old_replies_and_keeps_current_epoch(self):
        self.model.reply = "The earlier planning label was " + SECRET
        old = self.sms("Tell me the earlier label")
        self.tokens.on_revoke = None
        self.tokens.revoke("owner")
        self.retire_fixture_reply_with_older_journal(old, revocation=self.tokens.revision("owner"))
        epoch = self.store.account("owner")["epoch"]
        # Let the fixture create a valid new reply as the previous worker did after cleanup.
        with patch.object(self.pilot, "sync_google_disconnect"):
            self.model.reply = "The local workshop starts soon."
            fresh = self.sms("Tell me about the workshop")
        self.assertIn(SECRET, self.active_dump())
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.pilot.sync_google_disconnect("owner")
        self.pilot.sync_google_disconnect("owner")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertEqual(self.store.task(fresh["id"])["result"], fresh["result"])
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT json_extract(args,'$.body') FROM tasks WHERE parent=?", (fresh["id"],)
                ).fetchone()[0],
                fresh["result"]["reply"],
            )

    def test_reopen_repairs_retired_replies_when_google_already_reconnected(self):
        self.model.reply = "The earlier appointment label was " + SECRET
        old = self.sms("Tell me the earlier label")
        connected = self.tokens.load("owner")
        self.tokens.on_revoke = None
        self.tokens.revoke("owner")
        revoke_revision = self.tokens.revoked_revision("owner")
        self.retire_fixture_reply_with_older_journal(old, revocation=revoke_revision)
        new_revision = self.tokens.save("owner", connected, expected_revision=revoke_revision)
        self.assertIsNone(self.tokens.revoked_revision("owner"))
        epoch = self.store.account("owner")["epoch"]
        self.model.reply = "The local workshop starts soon."
        fresh = self.sms("Tell me about the workshop")
        self.assertIn(SECRET, self.active_dump())

        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.assertTrue(SECRET not in self.active_dump(), "Reopen retained a retired reply")
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertEqual(self.store.task(fresh["id"])["result"], fresh["result"])
        self.assertEqual(self.tokens.revision("owner"), new_revision)
        self.assertEqual(self.http.calls, [])
        with self.store.db() as db:
            self.assertEqual(
                tuple(db.execute("SELECT revision,cached_reads_cleared FROM google_disconnects").fetchone()),
                (revoke_revision, privacy.GOOGLE_REPLY_CACHE_VERSION),
            )
        sent = []

        def submit(**payload):
            sent.append(payload["body"])
            return "fixture-fresh-reply"

        self.pilot.sms_adapter = lambda _: SimpleNamespace(submit=submit)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(sent, [fresh["result"]["reply"]])
        self.assertFalse(self.pilot.run_once())

    def test_reopen_repairs_pending_legacy_publication_without_releasing_it(self):
        self.model.reply = "The older planning label was " + SECRET
        old = self.sms("Tell me the earlier label")
        publication = "1" * 32
        self.retire_fixture_reply_with_older_journal(old, publication=publication)
        previous = self.tokens.load("owner")
        self.tokens.save(
            "owner",
            previous | {"_publication_id": publication, "subject": "new-fixture-subject"},
            expected_revision=previous["_revision"],
        )
        epoch = self.store.account("owner")["epoch"]
        with patch.object(self.pilot, "sync_google_disconnect"):
            self.model.reply = "The workshop is still happening."
            fresh = self.sms("Tell me about the workshop")
        self.assertIn(SECRET, self.active_dump())

        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.assertEqual(self.store.google_connection_change("owner"), publication)
        self.assertTrue(
            SECRET not in self.active_dump(), "Reopen retained a pending publication's retired reply"
        )
        self.assertNotIn("calendar.list", self.pilot.model_capabilities("owner"))
        self.pilot.sync_google_disconnect("owner")
        self.assertIsNone(self.store.google_connection_change("owner"))
        self.assertIn("calendar.list", self.pilot.model_capabilities("owner"))
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertEqual(self.store.task(fresh["id"])["result"], fresh["result"])
        self.assertEqual(self.tokens.load("owner")["subject"], "new-fixture-subject")
        self.assertEqual(self.http.calls, [])

    def test_failed_startup_repair_keeps_the_disconnect_pending_for_retry(self):
        self.model.reply = "The older appointment label was " + SECRET
        old = self.sms("Tell me the earlier label")
        self.retire_fixture_reply_with_older_journal(old, revocation=2)
        with self.store.db() as db:
            db.execute(
                """CREATE TRIGGER refuse_fixture_cleanup BEFORE UPDATE OF result ON tasks
                WHEN json_type(OLD.result,'$.reply')='text' AND json_type(NEW.result,'$.reply') IS NULL
                BEGIN SELECT RAISE(ABORT,'fixture cleanup interrupted'); END"""
            )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture cleanup interrupted"):
            Store(self.store.path, clock=lambda: self.now)
        self.assertIn(SECRET, self.store.task(old["id"])["result"]["reply"])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT cached_reads_cleared FROM google_disconnects").fetchone()[0], 1
            )
            db.execute("DROP TRIGGER refuse_fixture_cleanup")
        self.store = Store(self.store.path, clock=lambda: self.now)
        self.assertTrue(SECRET not in self.active_dump(), "Retry retained a retired reply")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT cached_reads_cleared FROM google_disconnects").fetchone()[0],
                privacy.GOOGLE_REPLY_CACHE_VERSION,
            )

    def test_disconnect_during_sms_adapter_setup_retires_saved_read(self):
        action = self._cached_calendar_read()
        with self.store.db() as db:
            reply_id = db.execute("SELECT id FROM tasks WHERE parent=? AND kind='sms'", (action,)).fetchone()[
                0
            ]
        self.assertIn(SECRET, self.store.task(reply_id)["args"]["body"])
        epoch = self.store.account("owner")["epoch"]
        self.tokens.on_revoke = None
        attempted = []

        class SMS:
            def submit(self, **payload):
                attempted.append(payload)
                return "fixture-accepted"

        def adapter(_):
            self.assertTrue(self.tokens.revoke("owner"))
            self.assertEqual(self.store.account("owner")["epoch"], epoch)
            return SMS()

        self.pilot.sms_adapter = adapter
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(attempted), 0)
        self.assertEqual(self.store.task(reply_id)["state"], "cancelled")
        self.assertNotIn(SECRET, self.active_dump())

    def test_busy_revocation_read_holds_sms_until_the_marker_can_be_checked(self):
        action = self._cached_calendar_read()
        with self.store.db() as db:
            reply_id = db.execute("SELECT id FROM tasks WHERE parent=? AND kind='sms'", (action,)).fetchone()[
                0
            ]
        submitted_bodies = []

        def submit(**payload):
            submitted_bodies.append(payload["body"])
            return "fixture-accepted"

        self.pilot.sms_adapter = lambda _: SimpleNamespace(submit=submit)
        read_revision = self.tokens.revoked_revision

        def temporarily_busy(account_id, *, timeout=10):
            if timeout == 0:
                raise sqlite3.OperationalError("fixture busy")
            return read_revision(account_id, timeout=timeout)

        with patch.object(self.tokens, "revoked_revision", side_effect=temporarily_busy):
            self.assertTrue(self.pilot.run_once())
        reply = self.store.task(reply_id)
        self.assertEqual(
            (reply["state"], reply["stage"], reply["error"]), ("waiting", "ready", "google-reply-pending")
        )
        self.assertEqual(submitted_bodies, [])
        self.now = reply["due"]
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(submitted_bodies, [reply["args"]["body"]])
        self.assertEqual(self.store.task(reply_id)["state"], "submitted")

    def test_old_disconnected_store_retires_cached_copy_without_advancing_epoch_again(self):
        action = self._cached_calendar_read()
        connection = self.tokens.load("owner")
        self.tokens.on_revoke = None
        self.tokens.revoke("owner")
        revision = self.tokens.revision("owner")
        with self.store.db() as db:
            fields = {row[1] for row in db.execute("PRAGMA table_info(google_disconnects)")}
            if "cached_reads_cleared" in fields:
                db.execute("ALTER TABLE google_disconnects DROP COLUMN cached_reads_cleared")
            db.execute("INSERT INTO google_disconnects VALUES('owner',?)", (revision,))
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            db.execute("DELETE FROM messages WHERE account_id='owner'")
            db.execute("UPDATE tasks SET result=NULL WHERE id=?", (action,))
            db.execute(
                "UPDATE tasks SET state='cancelled',error='google-disconnected' WHERE parent=?", (action,)
            )
        self.assertIn(SECRET, self.active_dump())
        old_epoch = self.store.account("owner")["epoch"]
        self.store = self.pilot.store = Store(self.store.path, clock=lambda: self.now)
        self.pilot.sync_google_disconnect("owner")
        self.assertNotIn(SECRET, self.active_dump())
        self.pilot.sync_google_disconnect("owner")
        self.assertEqual(self.store.account("owner")["epoch"], old_epoch)
        self.tokens.save("owner", connection)
        new_action = self._cached_calendar_read("reconnected-read")
        self.assertFalse(self.store.revoke("owner", "google", provider_revision=revision))
        self.assertIsNone(self.store.task(action)["result"])
        self.assertIn(SECRET, json.dumps(self.store.task(new_action)["result"]))
        self.assertEqual(self.store.account("owner")["epoch"], old_epoch)

    def test_disconnect_during_model_generation_cannot_cache_or_send_stale_reply(self):
        self.model.after = lambda: self.tokens.revoke("owner")
        result = self.sms("Summarize earlier work")
        self.assertEqual(result["state"], "cancelled")
        self.assertIsNone(result["result"])
        self.assertNotIn(SECRET, json.dumps(self.store.history("owner")))
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms' AND state='waiting'").fetchone()[0], 0
            )

    def test_late_task_commit_and_channel_proposal_are_fenced_even_with_true_callback(self):
        self.sms("Company on habitat")
        self.store.receive("owner", "old-event", "Tell a private story")
        task_id = identity("owner", "conversation", "old-event")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='old',lease_until=? WHERE id=?",
                (self.now + 60, task_id),
            )
        old = self.store.task(task_id)
        self.erase()
        self.assertFalse(self.store.finish(old, "verified", result={"reply": SECRET}, reply=SECRET))
        self.assertIsNone(
            self.store.propose_from_channel("owner", "old-event", "gmail.send", MAIL, current=lambda: True)
        )
        with self.assertRaisesRegex(ValueError, "content-erased"):
            self.store.remember("owner", "late", SECRET, "old-event")
        self.assertNotIn(SECRET, self.active_dump())

    def test_unknown_sms_resolves_by_callback_without_creating_audit_or_reply(self):
        self.sms("Company on habitat")
        task = self.sms("Tell a private story")
        with self.store.db() as db:
            sms_id = db.execute(
                "SELECT id FROM tasks WHERE kind='sms' AND parent=?", (task["id"],)
            ).fetchone()[0]
            db.execute(
                "UPDATE tasks SET state='submitted',stage='issuing',result=? WHERE id=?",
                (encode({"external_id": "synthetic-sms-id"}), sms_id),
            )
        self.assertEqual(self.erase()["state"], "awaiting-reconciliation")

        class Adapter:
            def verify_delivery(self, request):
                return {"operation": sms_id, "receipt": "synthetic-sms-id", "status": "delivered"}

        self.pilot.sms_adapter = lambda _: Adapter()
        self.assertEqual(self.pilot.delivery("owner", object()), "reconciled")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms_audit'").fetchone()[0], 0)
        self.assertEqual(self.erase()["state"], "complete")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(self.store.delivery("owner", sms_id, "synthetic-sms-id", "delivered"), "refused")

    def test_oauth_refresh_only_cleans_up_for_a_confirmed_invalid_grant(self):
        self.sms("A source said " + SECRET)
        record = self.tokens.load("owner")
        revision = self.tokens.save(
            "owner", record | {"expires_at": self.now - 1, "client_id": "fixture-client"}
        )
        epoch = self.store.account("owner")["epoch"]
        for code, error in (
            ("invalid_request", "google-http-error"),
            ("invalid_grant", "google-reconnect-required"),
        ):
            with self.subTest(code=code):
                self.http.override = lambda *args: Response(
                    {"error": code, "error_description": "private diagnostic"}, status=400
                )
                with self.assertRaisesRegex(ProviderError, "^" + error + "$"):
                    self.connector.execute("gmail.send", MAIL, "refresh-rejection", lambda: True)
                if code == "invalid_request":
                    self.assertEqual(self.tokens.revision("owner"), revision)
                    self.assertEqual(self.store.account("owner")["epoch"], epoch)
                    self.assertIn(SECRET, json.dumps(self.store.history("owner")))
        self.assertEqual(self.tokens.status("owner")["reason"], "google-revoked")
        self.assertEqual(self.store.account("owner")["epoch"], epoch + 1)
        self.assertEqual(self.store.history("owner"), [])
        self.assertEqual([url for _, url, _ in self.http.calls], [TOKEN_URL, TOKEN_URL])
        self.assertEqual(self.http.messages, {})

    def test_real_connector_401_revokes_and_purges_before_next_model_turn(self):
        self.sms("A source said " + SECRET)
        self.http.override = lambda method, url, kwargs: Response(status=401)
        with self.assertRaisesRegex(ProviderError, "google-unauthorized"):
            self.connector.execute("gmail.search", {"query": "in:inbox"}, "read-401", lambda: True)
        self.assertEqual(self.store.history("owner"), [])
        self.assertEqual(self.tokens.status("owner")["reason"], "google-revoked")
        self.model.reply = "I don't have a connected source for that."
        self.sms("What can you access?")
        self.assertNotIn(SECRET, json.dumps(self.model.contexts[-1]))
        self.assertFalse(
            any(key.startswith(("gmail.", "calendar.")) for key in self.model.contexts[-1]["capabilities"])
        )

    def test_erasure_remains_after_token_store_reopen_and_reconnection(self):
        self.tokens.operation("owner", "operation", "digest", reserve=True)
        self.tokens.erase_operations("owner", ["operation"])
        reopened = EncryptedTokenStore(self.root / "google", self.key)
        record = reopened.load("owner")
        reopened.revoke("owner")
        reopened.save("owner", record, expected_revision=reopened.revision("owner"))
        connector = GoogleConnector("owner", reopened, session=self.http, clock=lambda: self.now)
        with self.assertRaisesRegex(ProviderError, "operation-content-erased"):
            connector.execute("gmail.send", MAIL, "operation", lambda: True)
        self.assertEqual(self.http.calls, [])
        reopened.operation("other", "operation", "digest", reserve=True)

    def test_google_imported_leads_and_read_receipts_are_removed_but_owner_records_remain(self):
        from imperium.pilot.leads import LeadWorkflow

        config = {
            "workflow_id": "privacy-leads",
            "allowed_sources": ["owner", "gmail"],
            "allowed_recipients": ["home@example.test"],
            "allowed_calendars": ["primary"],
            "required_fields": ["email", "need"],
        }
        workflow = LeadWorkflow(self.store, "owner", config, None)
        fields = {"email": "home@example.test", "need": SECRET}
        self.store.grant("owner", "gmail.read", {}, self.now + 500)
        workflow.intake(
            "gmail",
            "imported-mail",
            fields,
            Evidence("google", "gmail.read", "imported-mail", utc(self.now), {"coverage": "complete"}),
        )
        workflow.intake(
            "owner",
            "owner-record",
            {"email": "home@example.test", "need": "owner-selected-need"},
            Evidence("owner", "lead.intake", "owner-record", utc(self.now), {}),
        )
        read = self.store.enqueue(
            "owner", "action", {"name": "gmail.read", "arguments": {"message_id": "imported-mail"}}, "read"
        )
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='verified',result=? WHERE id=?", (encode({"body": SECRET}), read)
            )
        self.tokens.revoke("owner")
        self.assertIsNone(self.store.task(read)["result"])
        with self.store.db() as db:
            remaining = [
                dict(r) for r in db.execute("SELECT source,fields FROM lead_records WHERE account_id='owner'")
            ]
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["source"], "owner")
        self.assertNotIn(SECRET, json.dumps(remaining))

    def test_external_or_assistant_text_cannot_authorize_erasure(self):
        self.sms("Company on habitat")
        self.sms("Remember garden: " + SECRET)
        with self.store.db() as db:
            db.execute(
                "INSERT INTO company_turns SELECT account_id,'untrusted',context,generation,NULL FROM company_state WHERE account_id='owner'"
            )
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('owner','untrusted','assistant','Company erase',?)",
                (self.now,),
            )
        with self.assertRaisesRegex(ProviderError, "erasure-owner-turn-expired"):
            privacy.erase_company(
                self.store,
                "owner",
                "habitat",
                token_store=self.tokens,
                event_id="untrusted",
                current=lambda: True,
            )
        self.assertIn(SECRET, self.active_dump())

    def test_erased_action_cannot_be_selected_by_explicit_revision(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.assertIsNotNone(self.store.task(action)["action_digest"])
        self.erase()
        self.sms("REVISE " + action + ": change the subject to new")
        with self.store.db() as db:
            target = db.execute(
                "SELECT target_id FROM action_revisions WHERE account_id='owner' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        self.assertTrue(target is None or target[0] is None)
        self.assertEqual(self.store.task(action)["stage"], "erased")
        self.assertIsNone(self.store.task(action)["action_digest"])

    def test_busy_storage_cleanup_is_reported_and_resumes_without_forcing_readers(self):
        self.sms("Company on habitat")
        self.sms("Remember garden: " + SECRET)
        with patch("imperium.pilot.privacy.compact", return_value=False):
            result = self.erase()
        self.assertEqual(result["state"], "storage-cleanup-pending")
        self.assertFalse(result["local_content_erased"])
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(self.store.status("owner")["privacy"][0]["state"], "storage-cleanup-pending")
        self.assertEqual(self.erase()["state"], "complete")

    def test_context_label_is_replaced_by_opaque_tombstone_after_erasure(self):
        label = "crew_private_name_831"
        self.sms("Company on " + label)
        self.sms("Remember plant: " + SECRET)
        self.assertEqual(self.erase(context=label)["state"], "complete")
        with self.store.db() as db:
            for table in ("company_state", "company_turns", "privacy_jobs"):
                self.assertNotIn(label, str([tuple(row) for row in db.execute(f"SELECT * FROM {table}")]))
        for path in self.root.glob("main.sqlite3*"):
            self.assertNotIn(label.encode(), path.read_bytes())

    def test_resume_by_opaque_job_after_restart_preserves_new_context_and_rejects_other_account(self):
        self.sms("Company on habitat")
        self.sms("Remember plant: " + SECRET)
        with patch("imperium.pilot.privacy.compact", return_value=False):
            job = self.erase()["job_id"]
        self.sms("Company on personal")
        self.sms("Remember chosen: new-context-fact")
        self.store = Store(self.root / "main.sqlite3", clock=lambda: self.now)
        with self.assertRaisesRegex(ValueError, "erasure-job-not-found"):
            privacy.erase_company(self.store, "other", None, token_store=self.tokens, resume_job=job)
        result = privacy.erase_company(self.store, "owner", None, token_store=self.tokens, resume_job=job)
        self.assertEqual(result["state"], "complete")
        self.assertIn("new-context-fact", json.dumps(presence.inspect(self.store, "owner", "personal")))
        self.assertEqual(self.store.account("owner")["enabled"], 1)
        self.pilot.store = self.store
        self.sms("Company on habitat")
        self.sms("Remember fresh: after-completed-erasure")
        privacy.erase_company(self.store, "owner", None, token_store=self.tokens, resume_job=job)
        self.assertIn("after-completed-erasure", json.dumps(presence.inspect(self.store, "owner", "habitat")))

    def test_owner_text_intake_fences_approved_dispatch_before_worker_handles_erasure(self):
        self.sms("Company on habitat")
        self.sms("Company online")
        action = self.review()
        self.store.approve("owner", action)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='send',lease_until=? WHERE id=?",
                (self.now + 60, action),
            )
        old = self.store.task(action)
        self.assertEqual(self.store.receive("owner", "erase-now", "Company erase"), "accepted")
        self.assertFalse(self.store.current(old))
        self.assertFalse(self.store.mark_issuing(old))
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.http.send_count, 0)
        self.assertEqual(self.store.receive("owner", "blocked-reopen", "Company on habitat"), "accepted")
        with self.store.db() as db:
            command = db.execute(
                "SELECT command FROM company_turns WHERE event_id='blocked-reopen'"
            ).fetchone()[0]
        self.assertEqual(command, "erasure-pending")
        eraser = identity("owner", "conversation", "erase-now")
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='erase',lease_until=? WHERE id=?",
                (self.now + 60, eraser),
            )
        self.pilot._conversation(self.store.task(eraser))
        self.assertIn("local content was erased", self.store.task(eraser)["result"]["reply"])
        self.assertNotIn(SECRET, self.active_dump())

    def test_voice_erasure_requires_existing_owner_text_or_local_control(self):
        self.sms("Company on habitat")
        self.sms("Remember plant: " + SECRET)
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        generation, event, token = session.begin("Company erase")
        reply = session.generate("Company erase", generation, event, token)
        self.assertIn("Nothing was erased by voice", reply["text"])
        self.assertIn(SECRET, self.active_dump())
        self.assertEqual(self.store.status("owner")["privacy"], [])

    def test_crash_before_erasure_worker_resumes_requested_scope_by_job_id(self):
        self.sms("Company on habitat")
        self.sms("Remember plant: " + SECRET)
        event = "draft-intake-before-erase"
        self.assertEqual(self.store.receive("owner", event, "HOME QUEUE " + json.dumps(MAIL)), "accepted")
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        self.assertEqual(draft["payload"], MAIL)
        self.store.receive("owner", "erase-before-crash", "Company erase")
        job = self.store.status("owner")["privacy"][0]
        self.assertEqual(job["state"], "requested")
        self.store = Store(self.root / "main.sqlite3", clock=lambda: self.now)
        result = privacy.erase_company(
            self.store, "owner", None, token_store=self.tokens, resume_job=job["id"]
        )
        self.assertEqual(result["state"], "complete")
        self.assertNotIn(SECRET, self.active_dump())
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["facts"], [])
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"], [])
        self.assertEqual(self.store.receive("owner", event, "HOME QUEUE " + json.dumps(MAIL)), "duplicate")
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"], [])


if __name__ == "__main__":
    unittest.main()
