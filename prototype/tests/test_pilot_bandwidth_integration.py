"""Synthetic provider transport through the real durable pilot and WSGI router."""

from io import BytesIO, StringIO
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
from email.utils import formatdate
import json
import os
from pathlib import Path
from queue import Queue
import re
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import contacts
from imperium.pilot.bandwidth import BUILD_URL, TOKEN_URL, BandwidthAdapter, BandwidthClient, TRIAL_PREFIX
from imperium.pilot.cli import main
from imperium.pilot.engine import Pilot
from imperium.pilot.config import Adapters, build
from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.google import CAPABILITIES, GMAIL_URL, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.privacy import erase_company
from imperium.pilot.revisions import link_action
from imperium.pilot.service import Application
from imperium.pilot.store import Store, encode, identity, review_text, utc
from imperium.pilot.policy import contact_decision
from test_pilot_bandwidth import Response, Session, token
from test_pilot_google import CALENDAR_URL, FOLDED_SUBJECT, GoogleHTTP, Response as GoogleResponse


class BandwidthIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1794854000.0
        self.path = Path(temp.name) / "pilot.sqlite3"
        self.store = Store(self.path, clock=lambda: self.now)
        self.store.register(
            "owner", "+13125550101", "+13125550102", "1234567", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        self.payloads = []

        def send(payload):
            self.payloads.append(payload)
            return dict(
                payload,
                id="message" + str(len(self.payloads)),
                owner=payload["from"],
                direction="out",
                segmentCount=1,
                text="Bandwidth Free Trial Message - " + payload["text"],
            )

        self.adapter = BandwidthAdapter(
            account="1234567",
            application="12345678-1234-1234-1234-123456789abc",
            owner="+13125550101",
            number="+13125550102",
            callback_username="test-user",
            callback_password="synthetic-callback-secret-0123456789",
            client=SimpleNamespace(send=send),
        )
        self.pilot = Pilot(self.store, reasoner=None, sms_adapter=lambda _: self.adapter)
        self.app = Application(self.pilot)

    def event(self, body, receipt="inbound1", *, created=None):
        return {
            "type": "message-received",
            "to": "+13125550102",
            "time": utc(self.now),
            "message": {
                "id": receipt,
                "owner": "+13125550102",
                "applicationId": self.adapter.application,
                "from": "+13125550101",
                "to": ["+13125550102"],
                "direction": "in",
                "time": utc(self.now if created is None else created),
                "text": body,
            },
        }

    def post(self, events, auth=True):
        raw = json.dumps(events).encode()
        status = []
        env = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/sms/owner/bandwidth",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": BytesIO(raw),
        }
        if auth:
            env["HTTP_AUTHORIZATION"] = (
                "Basic " + base64.b64encode(b"test-user:synthetic-callback-secret-0123456789").decode()
            )
        list(self.app(env, lambda code, headers: status.append(code)))
        return status[0]

    def terminal(self, operation, receipt="native-id", kind="message-delivered"):
        return {
            "type": kind,
            "to": "+13125550101",
            "message": {
                "id": receipt,
                "owner": "+13125550102",
                "applicationId": self.adapter.application,
                "from": "+13125550102",
                "to": ["+13125550101"],
                "direction": "out",
                "segmentCount": 1,
                "tag": operation,
            },
        }

    def transport(self, status, *, interrupt=False, headers=None):
        def observe(operation, record):
            self.store.record_sms_boundary("owner", operation, record)
            if interrupt:
                raise SystemExit(7)

        response = Response(status, {"message": "synthetic response"})
        response.headers = {"X-Request-Id": "fixture-request-1", **(headers or {})}
        session = Session([token(), response])
        self.adapter.client = BandwidthClient(
            "1234567", "fixture-id", "fixture-secret", session=session, submission_observer=observe
        )
        return session

    def accepted_response(self, response, payload, *, receipt="native-id", text=None):
        accepted = Response(
            response.status_code,
            payload
            | {
                "id": receipt,
                "owner": payload["from"],
                "direction": "out",
                "segmentCount": 1,
                "text": TRIAL_PREFIX + (payload["text"] if text is None else text),
            },
        )
        accepted.headers = response.headers
        response.close()
        return accepted

    def test_authenticated_link_persists_parts_and_duplicate_does_not_resend(self):
        challenge = self.store.begin_link("owner")
        self.assertTrue(self.post([self.event(challenge)]).startswith("200"))
        while self.pilot.run_once():
            self.now += 11
        self.assertTrue(self.store.account("owner")["enabled"])
        self.assertGreaterEqual(len(self.payloads), 1)
        self.assertTrue(all(len(p["text"]) <= 129 and p["text"].isascii() for p in self.payloads))
        self.assertEqual(len({p["tag"] for p in self.payloads}), len(self.payloads))
        count = len(self.payloads)
        self.assertTrue(self.post([self.event(challenge)]).startswith("200"))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(self.payloads), count)
        with self.store.db() as db:
            providers = {r[0] for r in db.execute("SELECT DISTINCT provider FROM usage")}
        self.assertEqual(providers, {"bandwidth-attempt", "bandwidth"})

    def pair_signup_desktop(self):
        from unittest.mock import patch
        from imperium.pilot.signup_workspace import Workspace

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        with patch("imperium.pilot.signup_workspace.time.time", return_value=self.now):
            pending, command = Workspace.request_pairing(self.path, "owner")
            self.assertIsNone(Workspace.claim_pairing(pending))
            self.assertTrue(self.post([self.event(command, "pair-denied")], auth=False).startswith("403"))
            self.assertIsNone(Workspace.claim_pairing(pending))
            self.assertTrue(self.post([self.event(command, "pair-approved")]).startswith("200"))
            while self.pilot.run_once():
                self.now += 12
            return Workspace.claim_pairing(pending)

    def test_signup_project_survives_sms_desktop_correction_and_duplicate_callback(self):
        desktop = self.pair_signup_desktop()

        def send(text, event_id, *, sent=None):
            self.now += 12
            self.assertTrue(self.post([self.event(text, event_id, created=sent)]).startswith("200"))
            while self.pilot.run_once():
                self.now += 12

        create = self.event("Build a signup page for Night Shift", "signup1")
        self.assertTrue(self.post([create], auth=False).startswith("403"))
        self.assertEqual(desktop.projects(), [])
        self.assertTrue(self.post([create]).startswith("200"))
        while self.pilot.run_once():
            self.now += 12
        self.assertEqual(len(desktop.projects()), 1)
        pid = desktop.projects()[0]["id"]
        self.assertTrue(self.post([create]).startswith("200"))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(desktop.projects()), 1)
        send("For Night Shift, move it to 2027-05-14, set the venue to East Hall and cap it at 2", "signup2")
        row = desktop.get(pid)
        self.assertEqual((row["event_date"], row["venue"], row["capacity"], row["revision"]),
                         ("2027-05-14", "East Hall", 2, 2))
        desktop.register(pid, "a"*32, "Test guest")
        desktop.command(pid, "Move it to 2027-05-15 and make it darker", expected_revision=2)
        send("For Night Shift, cap it at 1", "signup3")
        self.assertEqual(desktop.get(pid)["capacity"], 2)
        self.assertIn("page has changed", self.payloads[-1]["text"])
        send("For Night Shift, show details", "signup4")
        self.assertIn("2027-05-15", self.payloads[-1]["text"])
        send("For Night Shift, cap it at 3", "signup5")
        self.assertEqual(desktop.get(pid)["capacity"], 3)
        send("For Night Shift, cap it at 4", "signup6", sent=self.now-35)
        self.assertEqual(desktop.get(pid)["capacity"], 3)
        send("For Night Shift, undo last edit", "signup7")
        self.assertEqual(desktop.get(pid)["capacity"], 2)
        send("For Night Shift, how many signed up?", "signup8")
        self.assertIn("1 person has signed up", self.payloads[-1]["text"])
        self.assertEqual(desktop.guest_list(pid), ["Test guest"])

    def test_signup_disconnect_blocks_queued_reply_and_epoch_revokes_desktop(self):
        from imperium.pilot.signup_workspace import WorkspaceUnavailable
        desktop = self.pair_signup_desktop()
        sent = len(self.payloads)
        self.assertTrue(self.post([self.event("Make a signup page for Private Book Club")]).startswith("200"))
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(desktop.projects()), 1)
        desktop.pause_text_access()
        while self.pilot.run_once():
            self.now += 12
        self.assertEqual(len(self.payloads), sent)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        with self.assertRaises(WorkspaceUnavailable):
            desktop.projects()

    def test_signup_pairing_expiry_supersession_and_account_isolation(self):
        from unittest.mock import patch
        from imperium.pilot.signup_workspace import Workspace, WorkspaceUnavailable

        desktop = self.pair_signup_desktop()
        project, _ = desktop.command(None, "Make a signup page for Owner Only")
        self.store.register("second", "+13125550103", "+13125550104", "1234567", "America/Chicago",
                            sms_provider="bandwidth")
        self.store.set_provisioned("second", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='second'")
        with patch("imperium.pilot.signup_workspace.time.time", return_value=self.now):
            old, _ = Workspace.request_pairing(self.path, "second")
            pending, command = Workspace.request_pairing(self.path, "second")
            with self.assertRaises(WorkspaceUnavailable):
                Workspace.claim_pairing(old)
            self.assertTrue(self.post([self.event(command, "wrong-owner")]).startswith("200"))
            while self.pilot.run_once():
                self.now += 12
            self.assertIsNone(Workspace.claim_pairing(pending))
            with self.assertRaises(WorkspaceUnavailable):
                Workspace(self.path, account="second", scope=desktop.scope).guest_list(project)
        with patch("imperium.pilot.signup_workspace.time.time", return_value=self.now+601):
            with self.assertRaises(WorkspaceUnavailable):
                Workspace.claim_pairing(pending)

    def test_authenticated_text_saves_voice_patience_and_shared_voice_can_reset_it(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        setting = self.event("voice patience 1200")
        self.assertTrue(self.post([setting], auth=False).startswith("403"))
        self.assertTrue(self.post([setting]).startswith("200"))
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(
            self.store.account("owner")["preferences"]["communication"]["voice"]["patience_ms"], 1200
        )

        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        command = "voice patience default"
        reply = session.generate(command, *session.begin(command))
        self.assertIsNone(reply["voice"]["patience_ms"])
        self.assertIsNone(reply["action_id"])
        self.assertIsNone(self.store.account("owner")["preferences"]["communication"]["voice"]["patience_ms"])

    def test_signed_handset_thread_matches_exact_work_and_honest_uncertainty(self):
        self.now = datetime.fromisoformat("2026-11-19T17:00:00+00:00").timestamp()
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        provider = GoogleHTTP()
        plan = {"action": None, "reply": "Of course."}
        model_turns = []

        def respond(**request):
            model_turns.append(request)
            return plan.copy(), {}

        fixture = self
        native_ids = {}

        class HandsetTransport(Session):
            def post(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if url == TOKEN_URL:
                    return token()
                fixture.assertEqual(url, BUILD_URL.format(account="1234567"))
                fixture.assertEqual(kwargs["headers"]["Authorization"], "Bearer synthetic.token")
                payload = kwargs["json"]
                fixture.assertEqual(payload["to"], ["+13125550101"])
                fixture.assertEqual(payload["from"], "+13125550102")
                fixture.assertNotIn(payload["tag"], native_ids)
                fixture.payloads.append(payload)
                native_id = f"fixture-handset-{len(native_ids) + 1}"
                native_ids[payload["tag"]] = native_id
                response = Response(
                    202,
                    dict(
                        payload,
                        id=native_id,
                        owner=payload["from"],
                        direction="out",
                        segmentCount=1,
                        text=TRIAL_PREFIX + payload["text"],
                    ),
                )
                response.headers = {"X-Request-Id": "fixture-request-" + native_id}
                return response

        session = HandsetTransport([])
        self.adapter.client = BandwidthClient(
            "1234567",
            "fixture-id",
            "fixture-secret",
            session=session,
            clock=lambda: self.now,
            submission_observer=lambda operation, record: self.store.record_sms_boundary(
                "owner", operation, record
            ),
        )
        self.addCleanup(self.adapter.client.close)
        self.pilot.reasoner = SimpleNamespace(respond=respond)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.daily_model_calls = 20
        self.pilot.local_token_store = tokens
        self.pilot.connector = lambda _: GoogleConnector(
            "owner", tokens, session=provider, clock=lambda: self.now
        )

        def drain(*, deliver=True):
            for _ in range(48):
                before = len(self.payloads)
                if not self.pilot.run_once():
                    return
                for payload in self.payloads[before:]:
                    if deliver:
                        callback = self.terminal(payload["tag"], native_ids[payload["tag"]])
                        self.assertEqual(self.post([callback, callback]), "200 OK")
                        self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
                self.now += 11
            self.fail("The handset fixture did not drain")

        def intake(key, text, *, deliver=True):
            self.now += 1
            callback = self.event(text, key)
            self.assertEqual(self.post([callback, callback]), "200 OK")
            drain(deliver=deliver)
            return self.store.task(identity("owner", "conversation", key))

        def handset_text(parent, *, since=0, escaped=True):
            chunks = [
                re.sub(r"^\(\d+/\d+\) ", "", payload["text"])
                for payload in self.payloads[since:]
                if self.store.task(payload["tag"])["parent"] == parent
            ]
            self.assertTrue(chunks, f"No text submitted for {parent}")
            text = "".join(chunks)
            return json.loads('"' + text + '"') if escaped else text

        audit_config = self.bandwidth_check_config()

        def audit_turn(event, expected_status=0):
            command = [
                "--config",
                str(audit_config),
                "bandwidth-sms-check",
                "owner",
                "--inbound-event",
                event,
            ]
            before = self.path.read_bytes()
            with (
                patch("imperium.pilot.bandwidth.BandwidthClient") as client,
                patch("imperium.pilot.cli.Store") as store,
                redirect_stdout(StringIO()) as stdout,
                redirect_stderr(StringIO()),
            ):
                self.assertEqual(main(command), expected_status)
                client.assert_not_called()
                store.assert_not_called()
            self.assertEqual(self.path.read_bytes(), before)
            return stdout.getvalue()

        self.store.set_provisioned("owner", verified=False)
        link = self.event(self.store.begin_number_verification("owner"), "handset-link")
        self.assertEqual(self.post([link], auth=False), "403 Forbidden")
        self.assertFalse(self.store.account("owner")["provisioned"])
        self.assertEqual(self.post([link, link]), "200 OK")
        drain()
        self.assertTrue(self.store.account("owner")["provisioned"])
        self.assertTrue(self.store.account("owner")["enabled"])
        intake("handset-style", "style butler")
        plan["reply"] = "I will remember that the workshop is called Lantern."
        intake("handset-chat", "I am planning a workshop named Lantern.")
        plan["reply"] = "You called the workshop Lantern."
        chat = intake("handset-context", "What did I call it?")
        self.assertIn("workshop named Lantern", json.dumps(model_turns[-1]["history"]))
        self.assertEqual(model_turns[-1]["wording_profile"], "butler")
        self.assertEqual(handset_text(chat["id"]), plan["reply"])

        plan["action"] = {
            "name": "calendar.plan",
            "arguments": {
                "operation": "calendar.availability",
                "day": {"kind": "date", "value": "2026-11-20"},
                "start_time": "09:00",
                "end_time": "10:00",
            },
        }
        before_lookup = len(model_turns)
        lookup = intake("handset-lookup", "Check my calendar November 20, 2026 from 9 AM to 10 AM.")
        self.assertEqual(len(model_turns), before_lookup)
        lookup_id = lookup["result"]["action"]
        self.assertEqual(provider.calls, [])
        lookup_review = handset_text(lookup_id).splitlines()
        self.assertIn('From: "2026-11-20T09:00:00-06:00"', lookup_review)
        self.assertIn('Until: "2026-11-20T10:00:00-06:00"', lookup_review)
        first_lookup_result = len(self.payloads)
        intake("handset-lookup-approve", f"APPROVE {lookup_id}")
        self.assertEqual(self.store.task(lookup_id)["state"], "verified")
        self.assertIn(
            "No busy time was returned for that window", handset_text(lookup_id, since=first_lookup_result)
        )
        self.assertEqual(
            [(method, url, fields["json"]) for method, url, fields in provider.calls],
            [
                (
                    "POST",
                    CALENDAR_URL + "/freeBusy",
                    {
                        "timeMin": "2026-11-20T09:00:00-06:00",
                        "timeMax": "2026-11-20T10:00:00-06:00",
                        "items": [{"id": "primary"}],
                        "calendarExpansionMax": 10,
                    },
                )
            ],
        )

        partial = intake("handset-partial-lookup", "Check my calendar November 20, 2026 from 10 AM to 11 AM.")
        partial_id = partial["result"]["action"]
        self.assertEqual(len(provider.calls), 1)
        provider.override = lambda *_args, **_kwargs: GoogleResponse(
            {
                "timeMin": "2026-11-20T16:00:00Z",
                "timeMax": "2026-11-20T16:30:00Z",
                "calendars": {"primary": {"busy": []}},
            }
        )
        first_partial_result = len(self.payloads)
        intake("handset-partial-approve", f"APPROVE {partial_id}")
        rejected = self.store.task(partial_id)
        self.assertEqual(rejected["state"], "failed")
        self.assertEqual(rejected["error"], "calendar-coverage-incomplete")
        self.assertIsNone(rejected["result"])
        failure_text = handset_text(partial_id, since=first_partial_result)
        self.assertIn("verify availability for the full time window", failure_text)
        self.assertNotIn("No busy time", failure_text)

        from imperium.pilot.local_voice import LocalVoiceSession

        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        query = f"status {partial_id}"
        spoken = voice.generate(query, *voice.begin(query))
        self.assertIn("full time window", spoken["text"])
        self.assertIsNone(spoken["action_id"])
        self.assertEqual(spoken["timing"]["work_status"]["state"], "failed")
        intake("handset-partial-repeat-approve", f"APPROVE {partial_id}")
        self.assertEqual(len(provider.calls), 2)

        payload = {"to": "sam@example.test", "subject": FOLDED_SUBJECT, "body": "Can you come Thursday?"}
        plan["action"] = {"name": "gmail.send", "arguments": payload}
        reviewed = intake("handset-draft", "Draft the workshop email to sam@example.test.")
        original = reviewed["result"]["action"]
        original_review = handset_text(original).splitlines()
        self.assertIn('To: "sam@example.test"', original_review)
        self.assertIn(f'Subject: "{FOLDED_SUBJECT}"', original_review)
        self.assertIn(f'Message: "{payload["body"]}"', original_review)
        literal = "Can you come Friday at 2 PM Central instead?"
        plan["action"] = {"name": "gmail.send", "arguments": {"body": "Friday"}}
        corrected = intake(
            "handset-correct",
            f'Actually change body to the exact JSON string "{literal}". Keep the recipient and subject.',
            deliver=False,
        )
        corrected_id = corrected["result"]["action"]
        self.assertNotEqual(original, corrected_id)
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        corrected_review = handset_text(corrected_id).splitlines()
        self.assertIn('To: "sam@example.test"', corrected_review)
        self.assertIn(f'Subject: "{FOLDED_SUBJECT}"', corrected_review)
        self.assertIn(f'Message: "{literal}"', corrected_review)
        self.assertEqual(provider.send_count, 0)
        intake("handset-old-approve", f"APPROVE {original}")
        intake("handset-early-approve", f"APPROVE {corrected_id}")
        self.assertEqual(self.store.task(corrected_id)["state"], "proposed")
        self.assertEqual(provider.send_count, 0)
        for outgoing in self.payloads:
            tag = outgoing["tag"]
            if self.store.task(tag)["parent"] == corrected_id:
                self.assertEqual(self.post([self.terminal(tag, native_ids[tag])]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        first_mail_result = len(self.payloads)
        intake("handset-current-approve", f"APPROVE {corrected_id}")
        self.assertEqual(self.store.task(corrected_id)["state"], "verified")
        receipt = handset_text(corrected_id, since=first_mail_result, escaped=False)
        self.assertIn("Confirmed in Gmail's Sent folder", receipt)
        self.assertIn("recipient delivery is unconfirmed", receipt)
        self.assertIn(f'Subject: "{FOLDED_SUBJECT}".', receipt)
        with self.store.read_db() as db:
            saved = db.execute(
                "SELECT content FROM messages WHERE account_id='owner' AND role='assistant' AND event_id=?",
                (corrected_id,),
            ).fetchone()
        self.assertEqual(receipt, saved["content"])
        self.assertEqual(str(provider.parsed("sent1")["To"]), payload["to"])
        self.assertIn(("Subject", "\r\n " + payload["subject"]), tuple(provider.parsed("sent1").raw_items()))
        self.assertEqual(provider.parsed("sent1").get_body().get_content().rstrip(), literal)
        self.assertEqual(provider.send_count, 1)

        followup = payload | {"subject": "Lantern follow-up", "body": "Thank you for considering it."}
        plan["action"] = {"name": "gmail.send", "arguments": followup}
        uncertain = intake("handset-followup", "Draft a separate follow-up for Sam.")
        uncertain_id = uncertain["result"]["action"]
        self.assertEqual(provider.send_count, 1)
        provider.fail_verify = True
        first_followup_result = len(self.payloads)
        intake("handset-followup-approve", f"APPROVE {uncertain_id}")
        self.assertEqual(self.store.task(uncertain_id)["state"], "uncertain")
        outcome = handset_text(uncertain_id, since=first_followup_result)
        self.assertIn("I could not verify the outcome.", outcome)
        self.assertNotIn("was sent", outcome)
        self.assertEqual(str(provider.parsed("sent2")["To"]), followup["to"])
        self.assertEqual(str(provider.parsed("sent2")["Subject"]), followup["subject"])
        self.assertEqual(provider.parsed("sent2").get_body().get_content().rstrip(), followup["body"])
        unverified_trace = json.loads(audit_turn("handset-followup"))
        self.assertEqual(unverified_trace["action"]["state"], "uncertain")
        self.assertIsNone(unverified_trace["google_receipt"])
        intake("handset-repeat-approval", f"APPROVE {uncertain_id}")
        self.assertEqual(provider.send_count, 2)
        before_recheck = len(provider.calls)
        bad = self.event(f"RECHECK {uncertain_id}", "handset-unsigned-recheck")
        self.assertEqual(self.post([bad], auth=False), "403 Forbidden")
        earlier = self.now + 1
        self.now += 2
        focus = f"STATUS {uncertain_id}"
        voice.generate(focus, *voice.begin(focus))
        stale = self.event("Check Google again.", "handset-delayed-recheck", created=earlier)
        self.assertEqual(self.post([stale, stale]), "200 OK")
        drain()
        delayed = self.store.task(identity("owner", "conversation", "handset-delayed-recheck"))
        self.assertEqual(delayed["result"]["presentation"]["work_status"]["resolution"], "selection-changed")
        self.assertEqual(len(provider.calls), before_recheck)
        intake("handset-recheck-focus", focus)
        checked = intake("handset-recheck", "Could you check Google again?")
        self.assertEqual(checked["args"]["recheck_target"], uncertain_id)
        self.assertEqual(self.store.task(uncertain_id)["state"], "verified")
        self.assertEqual([method for method, _, _ in provider.calls[before_recheck:]], ["GET"])
        self.assertEqual(checked["result"]["presentation"]["work_status"]["task_id"], uncertain_id)
        recovered = handset_text(checked["id"], escaped=False)
        self.assertIn("Confirmed in Gmail's Sent folder", recovered)
        self.assertIn(followup["subject"], recovered)
        self.assertIn("recipient delivery is unconfirmed", recovered)
        self.assertNotIn("No new provider check was made", recovered)
        again = intake("handset-check-again", f"Check again {uncertain_id}.")
        self.assertIn("Confirmed in Gmail's Sent folder", handset_text(again["id"], escaped=False))
        self.assertEqual([method for method, _, _ in provider.calls[before_recheck:]], ["GET"])
        self.assertEqual(provider.send_count, 2)
        with self.store.db() as db:
            boundaries = db.execute(
                "SELECT task_id,detail FROM activity WHERE event='provider-boundary' "
                "AND json_extract(detail,'$.phase')='http-response'"
            ).fetchall()
        self.assertEqual(len(boundaries), len(native_ids))
        self.assertEqual({boundary["task_id"] for boundary in boundaries}, native_ids.keys())
        for boundary in boundaries:
            operation = boundary["task_id"]
            task = self.store.task(operation)
            self.assertEqual(task["state"], "delivered")
            self.assertEqual(task["result"]["external_id"], native_ids[operation])
            self.assertEqual(
                json.loads(boundary["detail"])["correlations"],
                {"x-request-id": "fixture-request-" + native_ids[operation]},
            )
        snapshot = audit_turn("handset-correct")
        trace = json.loads(snapshot)
        self.assertEqual(trace["inbound"]["receipt_id"], "handset-correct")
        self.assertEqual(
            trace["action"], {"task_id": corrected_id, "operation": "gmail.send", "state": "verified"}
        )
        self.assertTrue(trace["google_receipt"]["verified"])
        self.assertFalse(trace["handset_verified"])
        self.assertNotIn(payload["to"], snapshot)
        self.assertNotIn(literal, snapshot)
        expected = [
            outgoing["tag"]
            for outgoing in self.payloads
            if self.store.task(outgoing["tag"])["parent"] in {corrected["id"], corrected_id}
        ]
        self.assertGreater(len(expected), 2)
        self.assertEqual([item["task_id"] for item in trace["outbound"]], expected)
        for item in trace["outbound"]:
            self.assertEqual(item["submission"]["http_status"], 202)
            self.assertEqual(item["callback"]["stage"], "applied")
            self.assertEqual(item["provider_message_id"], native_ids[item["task_id"]])
        self.assertEqual(audit_turn("handset-unsigned-recheck", expected_status=2), "")
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs VALUES('fixture-erase','owner','fixture','running',?,'{}')",
                (self.now,),
            )
            db.execute(
                "INSERT INTO privacy_items VALUES('fixture-erase','owner',?,'action')",
                (corrected_id,),
            )
        self.assertEqual(audit_turn("handset-correct", expected_status=2), "")
        self.store.revoke("owner", "google")
        self.assertEqual(audit_turn("handset-lookup", expected_status=2), "")

    def test_bad_auth_or_late_bad_event_has_no_partial_effect(self):
        challenge = self.store.begin_link("owner")
        self.assertTrue(self.post([self.event(challenge)], auth=False).startswith("403"))
        invalid = self.event("untrusted", "other")
        invalid["message"]["from"] = "+13125550999"
        self.assertTrue(self.post([self.event(challenge), invalid]).startswith("400"))
        self.assertFalse(self.store.account("owner")["enabled"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)

    def test_stale_and_out_of_order_text_do_not_change_pending_work(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        target = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": {}}, "test-review", state="proposed"
        )
        newest = self.event("Company status", "latest", created=self.now - 1)
        self.assertEqual(self.post([newest]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        for receipt, created in (
            ("delayed", self.now - 301),
            ("superseded", self.now - 2),
            ("future", self.now + 31),
        ):
            callback = self.event("CANCEL " + target, receipt, created=created)
            self.assertEqual(self.post([callback]), "200 OK")
            self.assertEqual(self.store.task(target)["state"], "proposed", receipt)
            self.assertEqual(self.post([callback]), "200 OK")
            self.assertEqual(self.post([self.event("CANCEL " + target, receipt)]), "200 OK")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages WHERE role='user'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 5)
            self.assertEqual(
                db.execute("SELECT bandwidth_created_at FROM receipts WHERE event_id='latest'").fetchone()[0],
                self.now - 1,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM activity WHERE event='bandwidth-stale-input'").fetchone()[0],
                3,
            )
        self.assertEqual(self.post([self.event("CANCEL " + target, "new-cancel")]), "200 OK")
        self.assertEqual(self.store.task(target)["state"], "cancelled")

    def test_delayed_calendar_text_asks_for_date_when_two_clocks_cross_midnight(self):
        self.now = datetime.fromisoformat("2026-11-19T06:00:10+00:00").timestamp()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities = CAPABILITIES
        self.pilot.reasoner = SimpleNamespace(
            ready=lambda: False,
            respond=lambda **_: self.fail("A proven date conflict should bypass model inference"),
        )
        self.pilot.daily_model_calls = 4
        text = "Check my primary calendar tomorrow from 9 AM to 10 AM."
        callback = self.event(text, "midnight", created=self.now - 20)
        self.assertEqual(self.post([callback]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertEqual(self.post([callback]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        with self.store.db() as db:
            plans = db.execute("SELECT args FROM tasks WHERE kind='action'").fetchall()
            self.assertEqual(plans, [], [(json.loads(row[0])["arguments"]) for row in plans])
            saved = db.execute("SELECT state,result FROM tasks WHERE kind='conversation'").fetchone()
        self.assertEqual(saved["state"], "verified")
        self.assertIn("Which exact calendar date should I use?", json.loads(saved["result"])["reply"])
        self.assertEqual(self.payloads, [])

    def test_missing_or_bad_message_time_is_ignored_but_stop_still_applies(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        missing = self.event("Company on habitat", "missing-time")
        del missing["message"]["time"]
        bad = self.event("Remember fixture: private", "bad-time")
        bad["message"]["time"] = "2026-11-16T00:10:10"
        self.assertEqual(self.post([missing, bad]), "200 OK")
        self.assertTrue(self.store.account("owner")["enabled"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM company_state").fetchone()[0], 0)
        stop = self.event("STOP", "stop", created=self.now - 3600)
        del stop["message"]["time"]
        self.assertEqual(self.post([stop]), "200 OK")
        self.assertFalse(self.store.account("owner")["enabled"])

    def test_stale_text_does_not_mask_a_late_terminal_receipt_in_the_same_batch(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        self.assertTrue(self.store.finish(task, "submitted", result={"external_id": "native-id"}))
        self.now += 3600
        stale = self.event("Company on habitat", "stale", created=self.now - 3600)
        terminal = self.terminal(task["id"])
        terminal["message"]["time"] = utc(self.now - 3600)
        self.assertEqual(self.post([stale, terminal]), "200 OK")
        self.assertEqual(self.store.task(task["id"])["state"], "delivered")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
        self.assertEqual(self.post([stale, terminal]), "200 OK")

    def status_batch(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        args = {
            "summary": "Private fixture title " + "late-segment-detail " * 6,
            "start": "2026-12-04T14:00:00-06:00",
            "end": "2026-12-04T14:30:00-06:00",
            "timezone": "America/Chicago",
        }
        target = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": args},
            "status-target",
            state="proposed",
        )
        receipt = {
            "provider": "google",
            "operation": "calendar.create",
            "external_id": "fixture-calendar",
            "verified": True,
            "retrieved_at": utc(self.now),
            "data": {
                "calendar_id": "primary",
                "event_id": "fixture-calendar",
                "etag": "fixture-version",
                "summary": args["summary"],
                "start": {"dateTime": args["start"], "timeZone": args["timezone"]},
                "end": {"dateTime": args["end"], "timeZone": args["timezone"]},
                "attendees": [],
                "status": "verified-current-event",
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='verified',result=? WHERE id=?", (encode(receipt), target))
        self.assertEqual(self.post([self.event("STATUS " + target, "status")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        conversation = identity("owner", "conversation", "status")
        with self.store.db() as db:
            batch = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM tasks WHERE parent=? AND kind='sms' ORDER BY rowid", (conversation,)
                )
            ]
        self.assertGreaterEqual(len(batch), 2)
        return target, batch

    def test_replaces_unsent_multipart_status_without_reserving_old_attempts(self):
        target, original = self.status_batch()
        with self.store.db() as db:
            db.execute("DELETE FROM tasks WHERE id=?", (target,))
            count = db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0]
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.payloads, [])
        for operation in original:
            self.assertEqual(self.store.task(operation)["error"], "status-replaced")
        self.assertTrue(self.pilot.run_once())
        (message,) = self.payloads
        self.assertIn("isn't available in this context", message["text"])
        self.assertNotIn(message["tag"], original)
        self.assertEqual(self.post([self.terminal(original[0], receipt="message1")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(message["tag"], receipt="message1")]), "200 OK")
        self.assertEqual(self.store.task(message["tag"])["state"], "delivered")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0],
                count + 1,
            )

    def test_legacy_text_overview_is_replaced_before_the_first_carrier_submission(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        args = {"name": "calendar.availability", "arguments": {}}
        work = self.store.enqueue("owner", "action", args, "visible", state="proposed")
        private = self.store.enqueue("owner", "action", args, "private", state="proposed")
        with self.store.db() as db:
            db.execute("INSERT INTO company_turns VALUES('owner',?,'habitat',0,NULL)", (private,))
        self.assertEqual(self.post([self.event("STATUS", "legacy-overview")]), "200 OK")
        conversation = self.store.claim()
        self.assertEqual(conversation["args"]["text"], "STATUS")
        legacy = f"I'm Vance. {private}: action proposed"
        self.assertTrue(self.store.finish(conversation, "verified", result={"reply": legacy}, reply=legacy))
        original = identity("owner", "sms", conversation["id"] + ":reply:0")
        self.assertIn(legacy, str(self.store.history("owner")))
        with self.subTest("legacy model context"):
            self.assertNotIn(private, str(self.store.history("owner", for_reasoning=True)))

        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.payloads, [])
        self.assertEqual(self.store.task(original)["error"], "status-replaced")
        self.assertTrue(self.pilot.run_once())
        self.assertFalse(self.pilot.run_once())
        sent = " ".join(part["text"] for part in self.payloads)
        self.assertIn(work, sent)
        self.assertNotIn(private, sent)
        self.assertEqual(self.store.task(private)["state"], "proposed")

        sent_count = len(self.payloads)
        self.now += 61
        self.assertEqual(self.post([self.event("STATUS", "fresh-overview")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertTrue(self.store.cancel("owner", work))
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(self.payloads), sent_count)
        self.assertTrue(self.pilot.run_once())
        (updated,) = self.payloads[sent_count:]
        self.assertIn(f"{work} is cancelled.", updated["text"])
        self.assertEqual(self.post([self.terminal(updated["tag"], receipt="message2")]), "200 OK")
        self.assertEqual(self.store.task(updated["tag"])["state"], "delivered")

    def test_pending_review_query_is_refreshed_after_cancellation_before_delivery(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        args = {"name": "calendar.create", "arguments": {"summary": "Private project"}}
        task = self.store.enqueue("owner", "action", args, "pending-review", state="proposed")
        self.assertEqual(self.post([self.event("What needs my approval?", "review-ask")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertTrue(self.store.cancel("owner", task))
        while self.pilot.run_once():
            pass
        (result,) = self.payloads
        self.assertIn("no pending", result["text"])
        self.assertNotIn(task, result["text"])
        self.assertNotIn("Private project", result["text"])

    def test_two_text_contact_pauses_preserve_their_independent_scopes(self):
        self.now = datetime.fromisoformat("2026-11-19T21:00:00+00:00").timestamp()
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.now += 61
        self.assertEqual(self.post([self.event("Company on habitat", "company")]), "200 OK")
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        self.store.set_preferences("owner", {"urgent_categories": ["family"]})
        routine = self.store.enqueue("owner", "sms", {"body": "Scheduled routine update"}, "routine")
        pause_texts = self.event("Don't text me today unless something important happens", "pause-texts")
        pause_calls = self.event("Don't call me today", "pause-calls")
        self.assertEqual(self.post([pause_texts, pause_calls]), "200 OK")
        self.assertEqual(self.post([pause_texts]), "200 OK")
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot.store = self.store
        prefs = self.store.account("owner")["preferences"]
        with self.subTest("standing urgent categories"):
            self.assertEqual(prefs["urgent_categories"], ["family"])
        with self.subTest("text pause after call pause"):
            self.assertFalse(contact_decision(prefs, self.now)["allowed"])
        self.assertFalse(
            contact_decision(prefs, self.now, channel="voice", urgency="urgent", category="important")[
                "allowed"
            ]
        )
        while self.pilot.run_once():
            pass
        self.assertEqual(self.payloads, [])
        self.assertEqual(self.store.task(routine)["error"], "temporary-restriction")
        consent_turn = identity("owner", "conversation", "pause-texts")
        saved = self.store.task(consent_turn)["result"]["reply"]
        self.assertIn("pause on texts until 12:00 AM CST on November 20", saved)
        self.assertIn("Quiet hours still apply", saved)
        with self.store.db() as db:
            updates = db.execute(
                "SELECT COUNT(*) FROM activity WHERE event='preferences-updated' AND "
                "json_extract(detail,'$.source') IN ('pause-texts','pause-calls')"
            ).fetchone()[0]
            self.assertEqual(updates, 2)

        self.store.enqueue(
            "owner",
            "sms",
            {"body": "Trusted important update"},
            "important",
            urgency="urgent",
            category="important",
        )
        self.assertTrue(self.pilot.run_once())
        (message,) = self.payloads
        self.assertEqual(message["text"], "Trusted important update")
        self.assertEqual(self.post([self.terminal(message["tag"], receipt="message1")]), "200 OK")
        expiry = datetime.fromisoformat("2026-11-20T06:00:00+00:00").timestamp()
        self.assertFalse(contact_decision(prefs, expiry - 1)["allowed"])
        self.assertTrue(contact_decision(prefs, expiry)["allowed"])
        self.assertTrue(contact_decision(prefs, expiry, channel="voice")["allowed"])

    def test_contact_pause_arriving_during_configured_bandwidth_oauth_prevents_submission(self):
        config = {
            "public_base_url": "https://test.invalid",
            "limits": {"sms_per_24h": 3},
            "bandwidth": {
                "owner": {
                    "account_id": "1234567",
                    "application_id": self.adapter.application,
                    "client_id_env": "VANCE_TEST_ID",
                    "client_secret_env": "VANCE_TEST_SECRET",
                    "callback_username_env": "VANCE_TEST_USER",
                    "callback_password_env": "VANCE_TEST_PASSWORD",
                }
            },
        }
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        operation = self.store.enqueue("owner", "sms", {"body": "Routine update"}, "pending-oauth")
        fixture = self

        class PauseDuringOAuth(Session):
            def mount(self, *_):
                pass

            def post(self, url, **kwargs):
                response = super().post(url, **kwargs)
                if url == TOKEN_URL:
                    fixture.assertEqual(
                        fixture.post([fixture.event("Don't text me today", "pause-during-oauth")]), "200 OK"
                    )
                return response

        session = PauseDuringOAuth([token(), Response(403, {})])
        environment = {
            "VANCE_TEST_ID": "test-id",
            "VANCE_TEST_SECRET": "test-secret",
            "VANCE_TEST_USER": "test-user",
            "VANCE_TEST_PASSWORD": "synthetic-callback-secret-0123456789",
        }
        adapters = Adapters(self.store, config)
        self.addCleanup(adapters.close)
        pilot = Pilot(self.store, reasoner=None, sms_adapter=adapters)
        with (
            patch.dict(os.environ, environment),
            patch("imperium.pilot.bandwidth.requests.Session", return_value=session),
        ):
            self.assertTrue(pilot.run_once())
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        task = self.store.task(operation)
        self.assertEqual((task["state"], task["error"]), ("failed", "contact-policy-changed"))
        while pilot.run_once():
            pass
        expiry = self.store.task(identity("owner", "conversation", "pause-during-oauth"))["args"][
            "preference_update"
        ]["temporary_restriction"]["until"]
        self.now = expiry
        self.assertFalse(pilot.run_once())
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])

    def test_late_pause_for_today_does_not_mute_the_next_local_day(self):
        self.now = datetime.fromisoformat("2026-11-20T06:00:10+00:00").timestamp()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        late = self.event("Don't text me today", "yesterday-pause", created=self.now - 20)
        self.assertEqual(self.post([late]), "200 OK")
        self.assertEqual(self.post([late]), "200 OK")
        prefs = self.store.account("owner")["preferences"]
        self.assertTrue(contact_decision(prefs, self.now)["allowed"])
        self.assertTrue(self.pilot.run_once())
        turn = self.store.task(identity("owner", "conversation", "yesterday-pause"))
        self.assertIn("arrived after that pause would have ended", turn["result"]["reply"])
        self.assertFalse(turn["args"].get("preference_update"))
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT bandwidth_created_at FROM receipts WHERE event_id='yesterday-pause'"
                ).fetchone()[0],
                self.now - 20,
            )
        fresh = self.event("Don't text me today", "today-pause")
        self.assertEqual(self.post([fresh]), "200 OK")
        prefs = self.store.account("owner")["preferences"]
        expiry = datetime.fromisoformat("2026-11-21T06:00:00+00:00").timestamp()
        self.assertEqual(contact_decision(prefs, self.now)["next_at"], expiry)

    def test_stale_multipart_suffix_is_retired_after_first_part_issued(self):
        target, original = self.status_batch()
        self.assertTrue(self.pilot.run_once())
        (first,) = self.payloads
        self.assertEqual(first["tag"], original[0])
        self.assertTrue(first["text"].startswith("(1/"))
        sent = self.store.task(first["tag"])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=NULL,state='uncertain' WHERE id=?", (target,))
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot.store = self.store
        self.assertTrue(self.pilot.run_once())
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.payloads, [first])
        self.assertEqual(self.store.task(first["tag"]), sent)
        self.assertTrue(
            all(self.store.task(item)["error"] == "status-no-longer-current" for item in original[1:])
        )
        self.assertEqual(self.post([self.terminal(first["tag"], receipt="message1")]), "200 OK")
        self.assertEqual(self.store.task(first["tag"])["state"], "delivered")

    def test_terminal_callback_before_submit_return_survives_restart(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        event = {"kind": "delivery", "operation": task["id"], "receipt": "accepted-id", "state": "delivered"}
        self.assertEqual(self.pilot.ingest_bandwidth_events("owner", [event]), ["held"])
        self.assertEqual(self.store.task(task["id"])["state"], "running")
        fresh = Store(self.path, clock=lambda: self.now)
        self.assertTrue(fresh.finish(task, "submitted", result={"external_id": "accepted-id"}))
        self.assertEqual(fresh.task(task["id"])["state"], "delivered")
        self.assertEqual(self.pilot.ingest_bandwidth_events("owner", [event]), ["duplicate"])

    def test_saved_oversize_part_does_not_reach_provider_or_consume_quota(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        original = {"body": "a" * 128 + "]"}
        operation = self.store.enqueue("owner", "sms", {"body": "old queued part"}, "oversized")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(original), operation))
        self.store = Store(self.path, clock=lambda: self.now)
        self.pilot.store = self.store
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.payloads, [])
        saved = self.store.task(operation)
        self.assertEqual(
            (saved["state"], saved["stage"], saved["error"]),
            ("failed", "ready", "bandwidth-invalid-submission"),
        )
        self.assertEqual(saved["args"], original)
        with self.store.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM usage WHERE task_id=?", (operation,)).fetchone())
        self.assertFalse(self.pilot.run_once())

    def test_wrong_segment_count_cannot_unlock_exact_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "[Box] " * 12}
        action = self.store.propose_from_channel(
            "owner", "gsm-review", "gmail.send", arguments, current=lambda: True
        )
        while self.pilot.run_once():
            self.now += 11
        self.assertGreater(len(self.payloads), 1)
        for index, payload in enumerate(self.payloads, start=1):
            self.assertEqual(self.store.task(payload["tag"])["state"], "submitted")
            callback = self.terminal(payload["tag"], receipt=f"message{index}")
            message = callback["message"]
            for bad_count in (None, True, "1", 2):
                message["segmentCount"] = bad_count
                self.assertEqual(self.post([callback]), "400 Bad Request")
                self.assertEqual(self.store.task(payload["tag"])["state"], "submitted")
                self.assertFalse(self.store.approve("owner", action))
            message["segmentCount"] = 1
            self.assertEqual(self.post([callback]), "200 OK")
        self.assertTrue(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["args"]["arguments"], arguments)

    def test_exact_approval_must_follow_full_review_even_if_worker_waits(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "delayed-approval-review",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body " * 10},
            current=lambda: True,
        )
        while self.pilot.run_once():
            self.now += 11
        self.assertGreater(len(self.payloads), 1)
        early = self.now
        self.assertEqual(self.post([self.event("APPROVE " + action, "queued-before-review")]), "200 OK")
        self.now += 2
        for index, payload in enumerate(self.payloads, start=1):
            self.assertEqual(self.post([self.terminal(payload["tag"], receipt=f"message{index}")]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "proposed")
        first = self.store.task(identity("owner", "conversation", "queued-before-review"))
        self.assertIn("send APPROVE again", first["result"]["reply"])
        self.now += 1
        buffered = self.event("APPROVE " + action, "carrier-delayed", created=early + 1)
        self.assertEqual(self.post([buffered]), "200 OK")
        delayed_id = identity("owner", "conversation", "carrier-delayed")
        for _ in range(5):
            if self.store.task(delayed_id)["state"] == "verified":
                break
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "proposed")
        delayed = self.store.task(delayed_id)
        self.assertEqual(delayed["state"], "verified")
        self.assertIn("send APPROVE again", delayed["result"]["reply"])
        self.now += 1
        self.assertEqual(self.post([self.event("APPROVE " + action, "worker-stall")]), "200 OK")
        self.now += 301
        stalled = identity("owner", "conversation", "worker-stall")
        for _ in range(5):
            if self.store.task(stalled)["state"] == "verified":
                break
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(stalled)["state"], "verified")
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.now += 11
        self.assertEqual(self.post([self.event("APPROVE " + action, "sent-after-review")]), "200 OK")
        for _ in range(5):
            if self.store.task(action)["state"] != "proposed":
                break
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "waiting")

    def test_old_proposal_needs_every_part_of_the_exact_bandwidth_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "Résumé [✓]\n" * 20}
        action = self.store.propose_from_channel(
            "owner", "old-voice-review", "gmail.send", arguments, current=lambda: True
        )
        while self.pilot.run_once():
            self.now += 11
        self.assertGreaterEqual(len(self.payloads), 3)
        for index, payload in enumerate(self.payloads, start=1):
            self.assertEqual(self.post([self.terminal(payload["tag"], f"message{index}")]), "200 OK")
        first, second = (payload["tag"] for payload in self.payloads[:2])
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=NULL WHERE id=?", (action,))
            db.execute("UPDATE tasks SET sms_previous=NULL WHERE id=?", (second,))
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)

        self.assertEqual(self.store.approve_with_result("owner", action), "approval_payload_unverified")
        self.assertEqual(self.store.task(action)["state"], "proposed")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET sms_previous=? WHERE id=?", (first, second))
            db.execute("UPDATE tasks SET rowid=(SELECT MAX(rowid)+1 FROM tasks) WHERE id=?", (first,))
        self.assertTrue(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["args"]["arguments"], arguments)
        self.assertIsNotNone(self.store.task(action)["action_digest"])

    def test_fresh_approval_notice_precedes_its_slow_action(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "foreground-review",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"},
            current=lambda: True,
        )
        while self.pilot.run_once():
            self.now += 11
        for index, payload in enumerate(self.payloads, start=1):
            self.assertEqual(self.post([self.terminal(payload["tag"], f"message{index}")]), "200 OK")
        self.now += 1
        approval = self.event(f"APPROVE {action}", "owner-approved")
        self.assertEqual(self.post([approval, approval]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        with patch.object(self.pilot, "_action") as execute:
            self.assertTrue(self.pilot.run_once())
            execute.assert_not_called()
        self.assertEqual(self.store.task(action)["state"], "waiting")
        self.assertEqual(sum("recorded your approval" in part["text"] for part in self.payloads), 1)

    def test_queued_read_notice_is_short_and_precedes_its_action(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        self.assertEqual(self.post([self.event("Search my inbox", "search")]), "200 OK")
        self.store.grant("owner", "gmail.search", {}, self.now + 60)
        turn = self.store.claim()
        self.assertTrue(self.store.propose(turn, "gmail.search", {"query": "sensitive account query"}, True))
        action = self.store.task(turn["id"])["result"]["action"]
        with patch.object(self.pilot, "_action") as execute:
            self.assertTrue(self.pilot.run_once())
            execute.assert_not_called()
        [message] = self.payloads
        self.assertIn("Search email", message["text"])
        self.assertNotIn("sensitive", message["text"])
        self.assertEqual(self.store.task(action)["state"], "waiting")

    def test_notice_delayed_beyond_the_result_does_not_send(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        self.assertEqual(self.post([self.event("Search my inbox", "search")]), "200 OK")
        self.store.grant("owner", "gmail.search", {}, self.now + 60)
        turn = self.store.claim()
        self.assertTrue(self.store.propose(turn, "gmail.search", {"query": "query"}, True))
        action = self.store.task(turn["id"])["result"]["action"]
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET due=? WHERE account_id='owner' AND kind='sms' AND state='waiting'",
                (self.now + 30,),
            )
        claimed = self.store.claim()
        self.assertEqual(claimed["id"], action)
        self.assertTrue(self.store.finish(claimed, "verified"))
        self.now += 31
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.payloads, [])
        self.assertEqual(self.store.task(action)["state"], "verified")

    def test_queued_notice_stays_in_its_original_context(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        self.assertEqual(self.post([self.event("Search my inbox", "search")]), "200 OK")
        self.store.grant("owner", "gmail.search", {}, self.now + 60)
        turn = self.store.claim()
        self.assertTrue(self.store.propose(turn, "gmail.search", {"query": "private"}, True))
        action = self.store.task(turn["id"])["result"]["action"]
        notice = identity("owner", "sms", turn["id"] + ":reply")
        self.assertEqual(self.post([self.event("Company on habitat", "switch")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(notice)["state"], "failed")
        self.assertEqual(self.store.task(action)["state"], "waiting")
        self.assertEqual(self.payloads, [])

    def test_worker_answers_same_action_status_while_the_connector_waits(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        self.assertEqual(self.post([self.event("Send the reviewed email.", "linked-work")]), "200 OK")
        self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"}
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": arguments, "approval_required": True},
            "active-connector",
            approved_until=self.now + 300,
        )
        with self.store.db() as db:
            link_action(db, "owner", "linked-work", action)
        active, release, reply, stop = Event(), Event(), Event(), Event()
        effects = []

        def execute(name, args, operation, authorized):
            self.assertTrue(authorized())
            active.set()
            self.assertTrue(release.wait(12))
            effects.append((name, args, operation))
            return Evidence(
                "google",
                name,
                "fixture-sent",
                utc(self.now),
                {
                    "status": "verified-in-sent-mailbox",
                    "to": args["to"],
                    "subject": args["subject"],
                },
            )

        original_send = self.adapter.client.send

        def send(payload):
            accepted = original_send(payload)
            if "don't have a verified result" in payload["text"]:
                reply.set()
            return accepted

        self.adapter.client.send = send
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda _: SimpleNamespace(execute=execute)
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_worker, stop)
            try:
                self.assertTrue(active.wait(4))
                signed = self.event(f"What's the status of {action}?", "same-action-status")
                self.assertEqual(self.post([signed], auth=False), "403 Forbidden")
                self.assertEqual(self.post([signed, signed]), "200 OK")
                self.assertTrue(reply.wait(5))
                self.assertEqual(effects, [])
                self.assertEqual(self.store.task(action)["state"], "running")
                self.assertEqual(len(self.payloads), 1)
                self.assertNotIn("recipient@", self.payloads[0]["text"])
                reply.clear()
                followup = self.event("Any update on that?", "natural-status")
                self.assertEqual(self.post([followup, followup]), "200 OK")
                self.assertTrue(reply.wait(5))
                self.assertEqual(len(self.payloads), 2)
                captured = self.store.task(identity("owner", "conversation", "natural-status"))
                self.assertEqual(captured["args"]["status_target"], action)
                self.assertEqual(captured["result"]["presentation"]["work_status"]["task_id"], action)
            finally:
                stop.set()
                release.set()
            worker.result(timeout=5)
        self.assertEqual(effects, [("gmail.send", arguments, action)])
        self.assertEqual(self.store.task(action)["state"], "verified")
        saved = self.store.task(identity("owner", "conversation", "same-action-status"))
        self.assertEqual(saved["result"]["presentation"]["work_status"]["progress"], "active-lease")

    def test_owner_can_keep_chatting_while_an_approved_action_waits(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        args = {"to": "first@example.test", "subject": "Approved", "body": "First body"}
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": args, "approval_required": True},
            "paused-action",
            approved_until=self.now + 300,
        )
        active, release, answered, stop = Event(), Event(), Event(), Event()
        model_turns, effects = [], []

        def execute(name, values, operation, authorized):
            self.assertTrue(authorized())
            if operation == action:
                active.set()
                self.assertTrue(release.wait(12))
            effects.append((operation, values))
            return Evidence(
                "google",
                name,
                "fixture-" + operation,
                utc(self.now),
                {
                    "status": "verified-in-sent-mailbox",
                    "to": values["to"],
                    "subject": values["subject"],
                },
            )

        def reason(**context):
            model_turns.append(context["history"][-1]["content"])
            return {
                "action": None,
                "reply": "Rainbows form when water droplets bend and reflect sunlight.",
            }, {}

        submit = self.adapter.client.send

        def send(payload):
            result = submit(payload)
            if "Rainbows form" in payload["text"]:
                answered.set()
            return result

        self.adapter.client.send = send
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda _: SimpleNamespace(execute=execute)
        self.pilot.reasoner = SimpleNamespace(respond=reason)
        self.pilot.daily_model_calls = 10
        question = "How are rainbows formed?"
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_worker, stop)
            try:
                self.assertTrue(active.wait(4))
                later_args = args | {"to": "second@example.test", "body": "Second body"}
                second = self.store.enqueue(
                    "owner",
                    "action",
                    {"name": "gmail.send", "arguments": later_args, "approval_required": True},
                    "second-approved-action",
                    approved_until=self.now + 300,
                )
                self.assertEqual(self.post([self.event(question, "parallel-chat")]), "200 OK")
                self.assertTrue(answered.wait(4))
                self.assertEqual(model_turns, [question])
                self.assertEqual(effects, [])
                self.assertEqual(self.store.task(second)["state"], "waiting")
                self.assertEqual(self.payloads[0]["to"], ["+13125550101"])
            finally:
                stop.set()
                release.set()
            worker.result(timeout=5)
        self.assertEqual(effects, [(action, args)])
        self.assertEqual(self.store.task(action)["state"], "verified")

    def test_two_accounts_can_work_while_a_third_can_still_receive_replies(self):
        for account, tail in (("other", "03"), ("third", "04")):
            self.store.register(
                account,
                "+131255501" + tail,
                "+131255502" + tail,
                "1234567",
                "America/Chicago",
                sms_provider="bandwidth",
            )
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        active = {account: Event() for account in ("owner", "other", "third")}
        release, answered, stop = Event(), Event(), Event()
        sent, effects = [], []
        jobs = {}
        for account in active:
            args = {"to": account + "@example.test", "subject": "Approved", "body": account}
            jobs[account] = self.store.enqueue(
                account,
                "action",
                {"name": "gmail.send", "arguments": args, "approval_required": True},
                "bounded-action",
                approved_until=self.now + 300,
            )

        def connector(account):
            def execute(name, args, operation, authorized):
                self.assertTrue(authorized())
                active[account].set()
                self.assertTrue(release.wait(12))
                effects.append((account, args["to"], operation))
                return Evidence(
                    "google",
                    name,
                    "fixture-" + operation,
                    utc(self.now),
                    {
                        "status": "verified-in-sent-mailbox",
                        "to": args["to"],
                        "subject": args["subject"],
                    },
                )

            return SimpleNamespace(execute=execute)

        def submit(route_id, **args):
            sent.append((route_id, args["recipient"], args["body"]))
            answered.set()
            return "fixture-text"

        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = connector
        self.pilot.sms_adapter = lambda account: SimpleNamespace(
            submit=lambda **args: submit(account, **args)
        )
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_worker, stop)
            try:
                self.assertTrue(active["owner"].wait(4))
                self.assertTrue(active["other"].wait(4))
                self.assertEqual(self.store.receive("third", "third-turn", "What time is it?"), "accepted")
                self.assertTrue(answered.wait(4))
                self.assertEqual(sent[0][:2], ("third", "+13125550104"))
                self.assertFalse(active["third"].is_set())
                self.assertEqual(self.store.task(jobs["third"])["state"], "waiting")
                self.assertEqual(effects, [])
            finally:
                stop.set()
                release.set()
            worker.result(timeout=5)
        self.assertCountEqual(
            effects,
            [
                ("owner", "owner@example.test", jobs["owner"]),
                ("other", "other@example.test", jobs["other"]),
            ],
        )
        self.assertEqual(self.store.task(jobs["owner"])["state"], "verified")
        self.assertEqual(self.store.task(jobs["other"])["state"], "verified")

    def test_expired_issuing_lease_does_not_free_live_accounts_action_slot(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        args = {"name": "gmail.send", "arguments": {"to": "owner@example.test"}}
        first = self.store.enqueue("owner", "action", args, "expiring-action")
        second = self.store.enqueue("owner", "action", args, "waiting-action")
        claimed = self.store.claim(lease_seconds=3)
        self.assertEqual(claimed["id"], first)
        self.assertTrue(self.store.mark_issuing(claimed))
        self.now += 4
        self.assertIsNone(self.store.claim(action_slots=1, active_action_accounts=("owner",)))
        self.assertEqual(self.store.task(first)["state"], "uncertain")
        self.assertEqual(self.store.task(second)["state"], "waiting")
        self.assertEqual(self.store.claim(action_slots=2)["id"], second)

    def test_ambiguous_followup_asks_while_work_waits_without_exposing_other_actions(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        for receipt in ("email-source", "calendar-source"):
            self.assertEqual(self.post([self.event("Review this work.", receipt)]), "200 OK")
            self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        active = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": {}},
            "running-email",
        )
        other = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {}},
            "other-calendar",
            state="proposed",
        )
        with self.store.db() as db:
            link_action(db, "owner", "email-source", active)
            link_action(db, "owner", "calendar-source", other)
        work = self.store.claim()
        self.assertTrue(self.store.mark_issuing(work))
        self.assertEqual(self.post([self.event("Is that done?", "ambiguous-status")]), "200 OK")
        query = self.store.claim_status_for(work)
        self.assertEqual(query["args"]["status_followup"], "ambiguous")
        self.assertIsNone(query["args"].get("revision_id"))
        self.pilot._run_task(query, status_only=True)
        reply = self.store.claim_status_for(work)
        self.assertEqual(reply["parent"], query["id"])
        self.pilot._run_task(reply, status_only=True)
        self.assertEqual(len(self.payloads), 1)
        self.assertIn("Which task", self.payloads[0]["text"])
        self.assertNotIn(active, self.payloads[0]["text"])
        self.assertNotIn(other, self.payloads[0]["text"])
        self.assertEqual(self.store.task(active)["state"], "running")
        self.assertEqual(self.store.task(other)["state"], "proposed")
        self.assertTrue(self.store.finish(work, "uncertain"))
        self.now += 11
        self.assertEqual(self.post([self.event("Any update?", "ambiguous-no-lease")]), "200 OK")
        later = identity("owner", "conversation", "ambiguous-no-lease")
        while self.pilot.run_once():
            self.now += 11
        self.assertNotIn("status_target", self.store.task(later)["args"])
        self.assertEqual(
            self.store.task(later)["result"]["presentation"]["work_status"]["resolution"], "ambiguous"
        )
        self.assertEqual(len(self.payloads), 2)
        self.assertIn("Which task", self.payloads[-1]["text"])

    def test_followup_recovers_verified_send_after_a_failed_text_result_without_model(self):
        self.check_followup_after_failed_text_result("verified")

    def test_followup_preserves_uncertainty_after_a_failed_text_result_without_model(self):
        self.check_followup_after_failed_text_result("uncertain")

    def check_followup_after_failed_text_result(self, expected_state):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities.update(CAPABILITIES)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        mailbox.fail_verify = expected_state == "uncertain"
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        payload = {"to": "recap@example.test", "subject": "Exact follow-up", "body": "The reviewed text."}
        source = self.event("Draft this recap for recap@example.test.", "recap-request")
        self.assertEqual(self.post([source]), "200 OK")
        self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        action = self.store.propose_from_channel(
            "owner", "recap-request", "gmail.send", payload, current=lambda: True
        )
        with self.store.db() as db:
            link_action(db, "owner", "recap-request", action)

        while self.pilot.run_once():
            self.now += 11
        for outbound in self.payloads:
            queued = self.store.task(outbound["tag"])
            self.assertEqual(queued["sms_review_action"], action)
            delivered = self.terminal(queued["id"], queued["result"]["external_id"])
            self.assertEqual(self.post([delivered]), "200 OK")
        self.now += 1
        approval = self.event("APPROVE " + action, "recap-approval")
        self.assertEqual(self.post([approval, approval]), "200 OK")
        for _ in range(15):
            if self.store.task(action)["state"] == expected_state:
                break
            self.assertTrue(self.pilot.run_once())
            self.now += 11
        self.assertEqual(self.store.task(action)["state"], expected_state)
        self.assertEqual(mailbox.send_count, 1)
        sent = mailbox.parsed("sent1")
        self.assertEqual(str(sent["To"]), payload["to"])
        self.assertEqual(str(sent["Subject"]), payload["subject"])
        self.assertEqual(sent.get_content().rstrip("\r\n"), payload["body"])
        calls = list(mailbox.calls)
        normal_client = self.adapter.client
        denied_transport = self.transport(403)
        notice = self.store.claim()
        self.assertEqual(notice["parent"], action)
        self.pilot._run_task(notice)
        self.assertEqual(self.store.task(notice["id"])["state"], "failed")
        self.assertEqual(len(denied_transport.calls), 2)
        self.adapter.client = normal_client
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)

        question = self.event("Did it go through?", "recap-status")
        self.assertEqual(self.post([question, question]), "200 OK")
        query_id = identity("owner", "conversation", "recap-status")
        self.assertIsNone(self.pilot.reasoner)
        self.assertEqual(self.store.task(query_id)["args"]["status_target"], action)
        later = self.event("Review an unrelated Calendar event.", "later-work")
        self.assertEqual(self.post([later]), "200 OK")
        later_action = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": {}}, "later-work", state="proposed"
        )
        with self.store.db() as db:
            link_action(db, "owner", "later-work", later_action)
            db.execute(
                "UPDATE tasks SET due=? WHERE id=?",
                (self.now + 600, identity("owner", "conversation", "later-work")),
            )
        payload_offset = len(self.payloads)
        while self.pilot.run_once():
            self.now += 11
        result = self.store.task(query_id)["result"]
        evidence = result["presentation"]["work_status"]
        self.assertEqual((evidence["task_id"], evidence["state"]), (action, expected_state))
        if expected_state == "verified":
            expected_text = "Confirmed in Gmail's Sent folder"
            self.assertIn("recipient delivery is unconfirmed", result["reply"])
        else:
            expected_text = "reconcile before retrying"
            self.assertNotIn("I sent your email", result["reply"])
        self.assertIn(expected_text, result["reply"])
        delivered_status = []
        for outbound in self.payloads[payload_offset:]:
            queued = self.store.task(outbound["tag"])
            self.assertEqual(queued["parent"], query_id)
            delivered = self.terminal(queued["id"], queued["result"]["external_id"])
            self.assertEqual(self.post([delivered]), "200 OK")
            self.assertEqual(self.store.task(queued["id"])["state"], "delivered")
            delivered_status.append(re.sub(r"^\(\d+/\d+\)\s+", "", outbound["text"]).strip())
        self.assertIn(expected_text, " ".join(delivered_status))
        self.assertEqual(mailbox.calls, calls)
        self.assertEqual(self.store.task(later_action)["state"], "proposed")

    def test_followup_does_not_bind_old_normal_context_or_compound_text(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.now += 61
        self.assertEqual(self.post([self.event("Send the reviewed email.", "linked-work")]), "200 OK")
        self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": {}},
            "running-email",
        )
        with self.store.db() as db:
            link_action(db, "owner", "linked-work", action)
        work = self.store.claim()
        self.assertTrue(self.store.mark_issuing(work))
        compound = self.event("Any update? Also cancel the email.", "compound")
        self.assertEqual(self.post([compound]), "200 OK")
        self.assertIsNone(self.store.claim_status_for(work))
        self.assertEqual(self.post([self.event("Company on habitat", "company")]), "200 OK")
        self.assertEqual(self.post([self.event("Any update?", "private-status")]), "200 OK")
        self.assertEqual(self.post([self.event("Company off", "exit")]), "200 OK")
        self.assertEqual(self.post([self.event("Did it go through?", "old-context")]), "200 OK")
        for receipt in ("compound", "private-status", "old-context"):
            saved = self.store.task(identity("owner", "conversation", receipt))
            self.assertNotIn("status_target", saved["args"])
        self.assertIsNone(self.store.claim_status_for(work))

    def test_inflight_status_is_refreshed_when_work_finishes_before_sms_dispatch(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"}
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": arguments},
            "completes-during-status",
        )
        work = self.store.claim()
        self.assertEqual(work["id"], action)
        self.assertTrue(self.store.mark_issuing(work))
        self.assertEqual(self.post([self.event("STATUS " + action, "bound-status")]), "200 OK")
        task_id = identity("owner", "conversation", "bound-status")
        with self.store.db() as writer:
            writer.execute("BEGIN IMMEDIATE")
            self.assertIsNone(self.store.claim_status_for(work))
            self.assertEqual(self.store.task(task_id)["state"], "waiting")
        self.assertIsNone(self.store.claim_status_for(work | {"lease": "different-lease"}))
        query = self.store.claim_status_for(work)
        self.assertEqual(query["id"], task_id)
        self.pilot._run_task(query, status_only=True)
        outbox = self.store.claim_status_for(work)
        self.assertEqual(outbox["parent"], task_id)
        self.assertIn("don't have a verified result", outbox["args"]["body"])
        result = Evidence(
            "google",
            "gmail.send",
            "fixture-sent",
            utc(self.now),
            {
                "status": "verified-in-sent-mailbox",
                "to": arguments["to"],
                "subject": arguments["subject"],
            },
        ).as_dict()
        self.assertTrue(self.store.finish(work, "verified", result=result))
        self.pilot._run_task(outbox, status_only=True)
        self.assertEqual(self.store.task(outbox["id"])["error"], "status-replaced")
        self.assertEqual(self.payloads, [])
        while self.pilot.run_once():
            self.now += 11
        self.assertIn("Last saved result", self.payloads[0]["text"])
        self.assertTrue(all("still working" not in payload["text"] for payload in self.payloads))

    def configured_status_transport(self, on_oauth):
        config = {
            "public_base_url": "https://test.invalid",
            "limits": {"sms_per_24h": 30},
            "bandwidth": {
                "owner": {
                    "account_id": "1234567",
                    "application_id": self.adapter.application,
                    "client_id_env": "VANCE_TEST_ID",
                    "client_secret_env": "VANCE_TEST_SECRET",
                    "callback_username_env": "VANCE_TEST_USER",
                    "callback_password_env": "VANCE_TEST_PASSWORD",
                }
            },
        }

        class StatusSession(Session):
            def mount(self, *_):
                pass

            def post(self, url, **kwargs):
                if url == TOKEN_URL:
                    on_oauth()
                    response = token()
                else:
                    payload = kwargs["json"]
                    response = Response(
                        202,
                        dict(
                            payload,
                            id="configured-" + str(len(self.calls)),
                            owner=payload["from"],
                            direction="out",
                            segmentCount=1,
                            text=TRIAL_PREFIX + payload["text"],
                        ),
                    )
                self.responses.append(response)
                return super().post(url, **kwargs)

        environment = {
            "VANCE_TEST_ID": "test-id",
            "VANCE_TEST_SECRET": "test-secret",
            "VANCE_TEST_USER": "test-user",
            "VANCE_TEST_PASSWORD": "synthetic-callback-secret-0123456789",
        }
        session = StatusSession([])
        adapters = Adapters(self.store, config)
        self.addCleanup(adapters.close)
        with (
            patch.dict(os.environ, environment),
            patch("imperium.pilot.bandwidth.requests.Session", return_value=session),
        ):
            adapters("owner")
        return Pilot(self.store, reasoner=None, sms_adapter=adapters), session

    def test_reserved_company_reply_cannot_leave_old_context_after_bandwidth_oauth(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.assertEqual(self.post([self.event("Company on personal", "private-context")]), "200 OK")
        self.assertTrue(self.store.finish(self.store.claim(), "verified"))
        self.assertEqual(self.post([self.event("Tell me about my keepsake", "private-request")]), "200 OK")
        private_reply = "Your keepsake is the blue lantern."
        self.assertTrue(self.store.finish(self.store.claim(), "verified", reply=private_reply))
        message = self.store.claim()
        self.assertEqual(message["args"]["body"], private_reply)

        def switch_to_crew():
            self.assertEqual(self.store.task(message["id"])["stage"], "issuing")
            self.now += 1
            self.assertEqual(self.post([self.event("Company on drycrew", "crew-context")]), "200 OK")

        pilot, session = self.configured_status_transport(switch_to_crew)
        pilot._run_task(message)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        saved = Store(self.path, clock=lambda: self.now).task(message["id"])
        self.assertEqual((saved["state"], saved["error"]), ("failed", "contact-revoked"))
        self.assertIsNone(saved["result"])

    def test_configured_briefing_rechecks_categories_after_bandwidth_oauth(self):
        self.configured_briefing_scope_change(prefix_submitted=False)

    def test_configured_briefing_rechecks_categories_after_an_accepted_part(self):
        self.configured_briefing_scope_change(prefix_submitted=True)

    def configured_briefing_scope_change(self, *, prefix_submitted):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        marker = "Private appointment"
        self.store.grant("owner", "calendar.list", {}, self.now + 3600)
        self.pilot.capabilities["calendar.list"] = CAPABILITIES["calendar.list"]
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        calendar = GoogleHTTP()
        calendar.events["primary", "fixture-event"] = {
            "id": "fixture-event",
            "summary": marker,
            "start": {"dateTime": utc(self.now + 3600)},
        }
        self.pilot.connector = lambda owner: GoogleConnector(
            owner, tokens, session=calendar, clock=lambda: self.now
        )

        self.store.set_preferences("owner", {"briefing_categories": ["meetings"]})
        briefing = self.store.enqueue("owner", "briefing", {}, "before-oauth-briefing")
        self.assertTrue(self.pilot.run_once())
        message = self.store.claim()
        self.assertIn(marker, message["args"]["body"])
        prefix = None
        if prefix_submitted:
            prefix = message["id"]
            self.pilot._run_task(message)
            self.assertEqual(self.store.task(prefix)["state"], "submitted")
            message = self.store.claim()
            self.assertNotEqual(message["id"], prefix)

        def remove_meetings():
            self.assertEqual(self.store.task(message["id"])["stage"], "issuing")
            self.store.set_preferences("owner", {"briefing_categories": ["completed"]})

        pilot, session = self.configured_status_transport(remove_meetings)
        pilot._run_task(message)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        reopened = Store(self.path, clock=lambda: self.now)
        with reopened.db() as db:
            states = db.execute(
                "SELECT state,stage,error FROM tasks WHERE parent=? AND id IS NOT ?",
                (briefing, prefix),
            ).fetchall()
            self.assertGreaterEqual(len(states), 2 if prefix is None else 1)
            self.assertEqual(
                {tuple(row) for row in states}, {("cancelled", "ready", "briefing-no-longer-current")}
            )
            used = db.execute("SELECT COUNT(*) FROM usage WHERE task_id=?", (message["id"],)).fetchone()[0]
            self.assertEqual(used, 0)
        if prefix is not None:
            receipt = reopened.task(prefix)["result"]["external_id"]
            self.assertEqual(self.post([self.terminal(prefix, receipt)] * 2), "200 OK")
            self.assertEqual(reopened.task(prefix)["state"], "delivered")
        self.assertIsNone(reopened.claim())

        self.assertEqual(len(self.payloads), int(prefix_submitted))
        self.assertEqual(
            [(method, url) for method, url, _ in calendar.calls],
            [("GET", CALENDAR_URL + "/calendars/primary/events")],
        )

    def test_configured_queued_notice_rechecks_the_grant_after_oauth(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        arguments = {"query": "fixture"}
        self.store.grant("owner", "gmail.search", {"query": ["fixture"]}, self.now + 1)
        self.assertEqual(self.post([self.event("Search my inbox", "notice-grant")]), "200 OK")
        turn = self.store.claim()
        self.assertTrue(self.store.propose(turn, "gmail.search", arguments, True))
        notice = self.store.claim()
        action = notice["args"]["queued_action"]

        def expire_grant():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            self.now += 2
            self.assertFalse(self.store.permitted("owner", "gmail.search", arguments))

        pilot, session = self.configured_status_transport(expire_grant)
        pilot._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        saved = self.store.task(notice["id"])
        self.assertEqual((saved["state"], saved["error"]), ("failed", "work-notice-stale"))
        self.assertEqual(self.store.task(action)["state"], "waiting")

    def test_short_mail_recipient_answer_waits_for_all_bandwidth_question_parts(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        first_name = "Alex Chen " + "A" * 46
        second_name = "Alex Rivera " + "B" * 46
        contacts.save(self.store, "owner", first_name, "first@example.test")
        contacts.save(self.store, "owner", second_name, "second@example.test")
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: self.fail("unexpected model request"))
        prompt = 'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'

        def drain(*, hold_last=False):
            for _ in range(28):
                before = len(self.payloads)
                if not self.pilot.run_once():
                    return
                self.now += 11
                for part in self.payloads[before:]:
                    record = self.store.task(part["tag"])
                    if hold_last and record["sms_previous"]:
                        continue
                    callback = self.terminal(part["tag"], record["result"]["external_id"])
                    self.assertEqual(self.post([callback, callback]), "200 OK")
            self.fail("worker did not drain")

        for delivered in (False, True):
            with self.subTest(delivered=delivered):
                self.now += 11
                self.assertEqual(self.post([self.event(prompt, f"ask-{delivered}")]), "200 OK")
                start = len(self.payloads)
                drain(hold_last=not delivered)
                self.assertGreaterEqual(len(self.payloads) - start, 2)
                self.now += 11
                self.assertEqual(self.post([self.event(second_name, f"choose-{delivered}")]), "200 OK")
                drain()
                with self.store.db() as db:
                    saved = db.execute("SELECT args,state FROM tasks WHERE kind='action'").fetchall()
                self.assertEqual(len(saved), int(delivered))
                if delivered:
                    self.assertEqual(saved[0]["state"], "proposed")
                    self.assertEqual(json.loads(saved[0]["args"])["arguments"]["to"], "second@example.test")

    def saved_contact_review(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        contacts.save(self.store, "owner", "Sam", "sam@example.test")
        text = "Email Sam saying the materials are ready."
        self.assertEqual(self.post([self.event(text, "saved-contact-review")]), "200 OK")
        turn = self.store.claim()
        payload = {"to": "sam@example.test", "subject": "Review", "body": "Materials ready. " * 18}
        binding = contacts.for_turn(self.store, "owner", text)
        self.assertTrue(self.store.propose(turn, "gmail.send", payload, False, mail_contact=binding))
        return self.store.task(turn["id"])["result"]["action"]

    def test_guest_followup_rejects_an_answer_sent_before_question_delivery(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        calls = []

        def plan(**context):
            calls.append(context["history"][-1]["content"])
            return {
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.create",
                        "summary": "Reef review",
                        "day": {"kind": "tomorrow"},
                        "start_time": "09:00",
                        "end_time": "10:00",
                        "attendees": ["guess@example.test"],
                    },
                },
                "reply": "Fixture response",
            }, {}

        self.pilot.reasoner = SimpleNamespace(respond=plan)
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.daily_model_calls = 1
        initial = "Schedule Reef review tomorrow from 9 AM to 10 AM and invite Joe."
        self.assertEqual(self.post([self.event(initial, "guest-question")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        self.assertTrue(self.pilot.run_once())
        [outgoing] = self.payloads
        question = self.store.task(outgoing["tag"])
        self.assertIn("each exact email address", question["args"]["body"])
        self.assertEqual(question["state"], "submitted")
        self.pilot.reasoner = None

        self.now += 1
        answer = self.event("joe@example.test", "guest-too-early")
        self.assertEqual(self.post([answer, answer]), "200 OK")
        self.now += 1
        receipt = self.terminal(question["id"], question["result"]["external_id"])
        self.assertEqual(self.post([receipt, receipt]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        early = self.store.task(identity("owner", "conversation", "guest-too-early"))["result"] or {}
        self.assertIn("before I could confirm", early.get("reply", ""))
        self.assertNotIn("action", early)
        self.assertTrue(self.pilot.run_once())
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)

        self.now += 1
        retry = self.event("Invite only joe@example.test.", "guest-after-delivery")
        self.assertEqual(self.post([retry, retry]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        result = self.store.task(identity("owner", "conversation", "guest-after-delivery"))["result"]
        self.assertIn("action", result)
        review = self.store.task(result["action"])
        self.assertEqual(review["state"], "proposed")
        self.assertEqual(review["args"]["arguments"]["attendees"], ["joe@example.test"])
        self.assertEqual(review["args"]["arguments"]["summary"], "Reef review")
        self.assertEqual(calls, [initial])
        self.assertFalse(self.store.approve("owner", review["id"]))

    def test_contact_review_stops_before_bandwidth_post_after_oauth_change(self):
        action = self.saved_contact_review()
        review = self.store.claim()
        self.assertEqual(review["sms_review_action"], action)

        def change_contact():
            self.assertEqual(self.store.task(review["id"])["stage"], "issuing")
            contacts.save(self.store, "owner", "Sam", "new-sam@example.test")

        worker, session = self.configured_status_transport(change_contact)
        worker._run_task(review)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(review["id"])["error"], "review-contact-stale")
        self.assertFalse(self.store.approve("owner", action))

    def test_contact_review_retires_only_unsent_parts_and_explains_status(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        action = self.saved_contact_review()
        first = self.store.claim()
        self.pilot._run_task(first)
        submitted = self.store.task(first["id"])
        self.assertEqual(submitted["state"], "submitted")
        contacts.remove(self.store, "owner", "Sam")
        self.now += 1
        reopened = Store(self.path, clock=lambda: self.now)
        worker = Pilot(reopened, reasoner=None, sms_adapter=lambda _: self.adapter)
        self.assertTrue(worker.run_once())
        self.assertEqual(len(self.payloads), 1)
        event = self.terminal(first["id"], submitted["result"]["external_id"])
        self.assertEqual(self.post([event, event]), "200 OK")
        self.assertEqual(reopened.task(first["id"])["state"], "delivered")
        with reopened.read_db() as db:
            parts = db.execute(
                "SELECT state,attempts FROM tasks WHERE sms_review_action=? AND id!=? ORDER BY rowid",
                (action, first["id"]),
            ).fetchall()
        self.assertGreater(len(parts), 1)
        self.assertEqual(
            [tuple(part) for part in parts], [("failed", 1)] + [("cancelled", 0)] * (len(parts) - 1)
        )
        self.assertFalse(reopened.approve("owner", action))
        self.assertIsNone(reopened.claim())
        self.assertEqual(self.post([self.event("STATUS " + action, "saved-contact-status")]), "200 OK")
        turn = reopened.claim()
        worker._run_task(turn)
        saved = reopened.task(turn["id"])["result"]
        self.assertIn("contact changed or expired", saved["reply"])
        self.assertEqual(saved["presentation"]["work_status"]["review_delivery"], "failed")

        voice = LocalVoiceSession(worker, "owner")
        self.addCleanup(voice.close)
        text = "STATUS " + action
        spoken = voice.generate(text, *voice.begin(text))
        self.assertIn("contact changed or expired", spoken["text"])
        self.assertEqual(spoken["timing"]["work_status"]["resolution"], "review-contact-stale")
        self.assertEqual(len(self.payloads), 1)

    def test_contact_review_refreshes_a_delivered_status_after_oauth_change(self):
        action = self.saved_contact_review()
        while (review := self.store.claim()) is not None:
            self.assertEqual(review["sms_review_action"], action)
            self.pilot._run_task(review)
            receipt = self.store.task(review["id"])["result"]["external_id"]
            self.assertEqual(self.post([self.terminal(review["id"], receipt)]), "200 OK")
            self.now += 11
        self.assertEqual(self.post([self.event("STATUS " + action, "contact-status-before-oauth")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        stale = self.store.claim()
        self.assertIn("waiting for exact approval", stale["args"]["body"])

        worker, session = self.configured_status_transport(
            lambda: contacts.save(self.store, "owner", "Sam", "updated-sam@example.test")
        )
        worker._run_task(stale)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(stale["id"])["error"], "status-replaced")
        self.assertEqual(self.store.approve_with_result("owner", action), "review-contact-stale")
        with self.store.read_db() as db:
            self.assertEqual(
                {
                    row[0]
                    for row in db.execute("SELECT state FROM tasks WHERE sms_review_action=?", (action,))
                },
                {"delivered"},
            )
        while worker.run_once():
            self.now += 11
        posts = [kwargs["json"]["text"] for url, kwargs in session.calls if url != TOKEN_URL]
        self.assertTrue(posts)
        self.assertIn("contact changed or expired", " ".join(posts))
        self.assertNotIn("waiting for exact approval", " ".join(posts))

    def test_recipient_recovery_requires_fresh_bandwidth_delivery_before_gmail_dispatch(self):
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        original = self.saved_contact_review()

        def drain(*, deliver):
            for _ in range(40):
                before = len(self.payloads)
                if not self.pilot.run_once():
                    return
                self.now += 11
                for payload in self.payloads[before:]:
                    part = self.store.task(payload["tag"])
                    if deliver or part["sms_review_action"] is None:
                        receipt = self.terminal(part["id"], part["result"]["external_id"])
                        self.assertEqual(self.post([receipt, receipt]), "200 OK")
            self.fail("fixture worker did not quiesce")

        def text(event_id, body):
            self.now += 1
            callback = self.event(body, event_id)
            self.assertEqual(self.post([callback, callback]), "200 OK")

        drain(deliver=True)
        old_payload = self.store.task(original)["args"]["arguments"]
        new_address = "sam-new@example.test"
        contacts.save(self.store, "owner", "Sam", new_address)
        text("recovery-after-contact-change", f"REVISE {original}: change the recipient to {new_address}.")
        drain(deliver=False)
        turn = self.store.task(identity("owner", "conversation", "recovery-after-contact-change"))
        self.assertIn("action", turn["result"] or {})
        action_id = turn["result"]["action"]
        action = self.store.task(action_id)
        self.assertEqual(action["args"]["arguments"], old_payload | {"to": new_address})
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.assertEqual(mailbox.calls, [])

        text("recovery-early-approval", f"APPROVE {action_id}")
        drain(deliver=True)
        self.assertEqual(self.store.task(action_id)["state"], "proposed")
        self.assertEqual(mailbox.calls, [])
        with self.store.read_db() as db:
            parts = [
                row[0] for row in db.execute("SELECT id FROM tasks WHERE sms_review_action=?", (action_id,))
            ]
        self.assertGreater(len(parts), 1)
        for part_id in parts:
            part = self.store.task(part_id)
            receipt = self.terminal(part_id, part["result"]["external_id"])
            self.assertEqual(self.post([receipt, receipt]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        text("recovery-exact-approval", f"APPROVE {action_id}")
        drain(deliver=True)
        self.assertEqual(self.store.task(action_id)["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        message = mailbox.parsed("sent1")
        self.assertEqual(str(message["To"]), new_address)
        self.assertEqual(str(message["Subject"]), old_payload["subject"])
        self.assertEqual(message.get_content().rstrip("\r\n"), old_payload["body"])

    def test_lead_briefing_rechecks_gmail_scope_after_bandwidth_oauth(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        workflow = LeadWorkflow(self.store, "owner", {"allowed_sources": ["gmail"]}, None)
        self.store.set_preferences("owner", {"briefing_categories": ["business"]})
        self.store.grant("owner", "gmail.read", {"message_id": "fixture-mail"}, self.now + 60)
        workflow.intake(
            "gmail",
            "fixture-mail",
            {"email": "source@example.test", "need": "fixture inquiry"},
            Evidence("google", "gmail.read", "fixture-mail", utc(self.now), {"coverage": "complete"}),
        )
        briefing = self.store.enqueue("owner", "briefing", {}, "lead-briefing-before-oauth")
        self.assertTrue(self.pilot.run_once())
        message = self.store.claim()
        self.assertIn("1 new lead record", message["args"]["body"])

        def narrow_scope():
            self.assertEqual(self.store.task(message["id"])["stage"], "issuing")
            self.store.grant("owner", "gmail.read", {"message_id": "different-mail"}, self.now + 60)

        pilot, session = self.configured_status_transport(narrow_scope)
        pilot._run_task(message)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        reopened = Store(self.path, clock=lambda: self.now)
        self.assertEqual(reopened.task(message["id"])["error"], "briefing-no-longer-current")
        with reopened.read_db() as db:
            self.assertEqual(
                {row[0] for row in db.execute("SELECT state FROM tasks WHERE parent=?", (briefing,))},
                {"cancelled"},
            )
        self.assertIsNone(reopened.claim())

    def configured_review_during_oauth(self, correction):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.assertEqual(
            self.post([self.event("Draft an email to sam@example.test", "review-before-oauth")]), "200 OK"
        )
        turn = self.store.claim()
        args = {"to": "sam@example.test", "subject": "Before correction", "body": "Meet on Thursday?"}
        self.assertTrue(self.store.propose(turn, "gmail.send", args, False))
        notice = self.store.claim()
        action = notice["sms_review_action"]
        self.assertIn(args["subject"], notice["args"]["body"])

        def receive_correction():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            self.now += 1
            self.assertEqual(self.post([self.event(correction(action), "review-correction")]), "200 OK")

        pilot, session = self.configured_status_transport(receive_correction)
        pilot._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertFalse(self.store.approve("owner", action))
        return self.store.task(action), self.store.task(notice["id"])

    def test_configured_corrected_review_is_withheld_after_oauth(self):
        action, notice = self.configured_review_during_oauth(
            lambda task: f'REVISE {task}: subject exactly: "After correction"'
        )
        self.assertEqual(action["state"], "cancelled")
        self.assertEqual((notice["state"], notice["error"]), ("failed", "work-notice-stale"))

    def test_configured_review_held_during_oauth_waits_without_submission(self):
        action, notice = self.configured_review_during_oauth(lambda _: "Actually, could we change that?")
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(
            (notice["state"], notice["stage"], notice["error"]),
            ("waiting", "ready", "review-held-for-correction"),
        )
        self.assertIsNone(notice["result"])

    def test_configured_review_crossing_deadline_during_oauth_cannot_issue(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.assertEqual(
            self.post([self.event("Draft an email to sam@example.test", "review-before-expiry")]), "200 OK"
        )
        turn = self.store.claim()
        args = {"to": "sam@example.test", "subject": "Expiry fixture", "body": "Meet on Thursday?"}
        self.assertTrue(self.store.propose(turn, "gmail.send", args, False))
        action = self.store.task(self.store.task(turn["id"])["result"]["action"])
        self.now = action["expires"] - 1
        notice = self.store.claim()
        self.assertEqual(notice["sms_review_action"], action["id"])

        def expire_review():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            self.now = action["expires"]
            self.assertGreater(notice["lease_until"], self.now)

        pilot, session = self.configured_status_transport(expire_review)
        pilot._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(notice["id"])["state"], "failed")
        self.assertIsNone(self.store.task(notice["id"])["result"])
        self.assertFalse(self.store.approve("owner", action["id"]))
        self.assertFalse(pilot.run_once())
        with self.store.db() as db:
            phases = db.execute(
                "SELECT json_extract(detail,'$.phase') FROM activity "
                "WHERE task_id=? AND event='provider-boundary'",
                (notice["id"],),
            ).fetchall()
            self.assertEqual([row[0] for row in phases], ["request-reserved"])

    def test_correction_status_after_bandwidth_oauth_withholds_a_delivered_review_prompt(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        targets = []
        for subject in ("Practice", "Planning"):
            self.assertEqual(
                self.post([self.event(f"Draft an email about {subject}", "held-status-" + subject)]), "200 OK"
            )
            turn = self.store.claim()
            args = {"to": "sam@example.test", "subject": subject, "body": "Meet Thursday?"}
            self.assertTrue(self.store.propose(turn, "gmail.send", args, False))
            targets.append(self.store.task(turn["id"])["result"]["action"])
            while self.pilot.run_once():
                self.now += 11
        action = targets[0]
        reviews = [self.store.task(payload["tag"]) for payload in self.payloads]
        self.assertTrue(reviews)
        for review in reviews:
            callback = self.terminal(review["id"], receipt=review["result"]["external_id"])
            self.assertEqual(self.post([callback]), "200 OK")
        self.assertEqual(self.post([self.event("STATUS " + action, "held-status-query")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        stale = self.store.claim()
        self.assertIn("waiting for exact approval", stale["args"]["body"])

        def capture_correction():
            self.now += 1
            self.assertEqual(self.store.task(stale["id"])["stage"], "issuing")
            self.assertEqual(self.post([self.event("Actually, Friday", "held-status-correction")]), "200 OK")

        configured, session = self.configured_status_transport(capture_correction)
        configured._run_task(stale)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(stale["id"])["error"], "status-replaced")
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        while self.pilot.run_once():
            self.now += 11
        messages = [payload["text"] for payload in self.payloads[len(reviews) :]]
        self.assertTrue(any("while the correction is unresolved" in text for text in messages), messages)
        self.assertFalse(any("waiting for exact approval" in text for text in messages))
        self.assertEqual({self.store.task(review["id"])["state"] for review in reviews}, {"delivered"})

    def test_home_draft_intake_survives_link_changes_and_expired_acknowledgment(self):
        from imperium.pilot import presence

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities.update(CAPABILITIES)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 4 * 86400,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        payload = {
            "to": "home@example.test",
            "subject": "Rehearsal",
            "body": "Quiet evening.\nSave this verbatim.",
        }

        def text(body, event_id, *, created=None, auth=True):
            self.now += 1
            return self.post([self.event(body, event_id, created=created)], auth=auth)

        self.assertEqual(text("Company on habitat", "habitat"), "200 OK")
        self.assertEqual(text("Company online", "online"), "200 OK")
        command = "  home QUEUE " + json.dumps(payload) + "  "
        self.assertEqual(text(command, "unsigned", auth=False), "403 Forbidden")
        self.assertEqual(
            text('HOME QUEUE {"to":"home@example.test","to":"other@example.test"}', "bad"), "200 OK"
        )
        self.assertEqual(presence.inspect(self.store, "owner", "habitat")["drafts"], [])
        with self.store.db() as db:
            db.execute(
                "CREATE TRIGGER fixture_draft_write BEFORE INSERT ON home_drafts "
                "BEGIN SELECT raise(ABORT,'fixture journal failure'); END"
            )
        self.assertEqual(text(command, "during-link"), "503 Service Unavailable")
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM receipts WHERE event_id='during-link'").fetchone())
            db.execute("DROP TRIGGER fixture_draft_write")
        self.assertEqual(text(command, "during-link"), "200 OK")
        draft_id = identity("owner", "home-draft", "during-link")
        task_id = identity("owner", "conversation", "during-link")
        self.assertEqual(self.store.task(task_id)["state"], "waiting")

        self.assertEqual(text("Company offline", "loss"), "200 OK")
        self.assertEqual(text(command, "during-link"), "200 OK")
        self.now += 3 * 86400
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        presence.recover_home_link(self.store)
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual(self.store.task(task_id)["state"], "failed")
        self.assertEqual(self.store.task(task_id)["error"], "expired")
        [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        self.assertEqual((saved["id"], saved["payload"], saved["review_id"]), (draft_id, payload, None))
        self.assertEqual(text("Company online", "recovery"), "200 OK")
        self.assertEqual(text("Company on drycrew", "new-context"), "200 OK")
        self.assertEqual(text(command, "stale-context", created=self.now - 1), "200 OK")
        self.assertEqual(presence.inspect(self.store, "owner", "drycrew")["drafts"], [])
        while self.pilot.run_once():
            self.now += 11
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        self.assertEqual(text("Company on habitat", "original-context"), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual(text("HOME REVIEW " + draft_id, "fresh-review"), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        action = self.store.task(saved["review_id"])
        self.assertEqual(action["state"], "proposed")
        self.assertEqual(action["args"]["arguments"], payload)
        self.assertFalse(self.store.approve("owner", action["id"]))
        self.assertEqual(mailbox.calls, [])
        with self.store.read_db() as db:
            review_ids = db.execute(
                "SELECT id FROM tasks WHERE sms_review_action=?", (action["id"],)
            ).fetchall()
        self.assertTrue(review_ids)
        for row in review_ids:
            review = self.store.task(row["id"])
            delivered = self.terminal(review["id"], review["result"]["external_id"])
            self.assertEqual(self.post([delivered]), "200 OK")
        self.assertEqual(text("APPROVE " + action["id"], "approved"), "200 OK")
        self.assertEqual(text("APPROVE " + action["id"], "approved"), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        received = mailbox.parsed("sent1")
        self.assertEqual(str(received["To"]), payload["to"])
        self.assertEqual(str(received["Subject"]), payload["subject"])
        self.assertEqual(received.get_content().replace("\r\n", "\n").rstrip("\n"), payload["body"])

    def home_recheck_fixture(self):
        from imperium.pilot import presence

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities.update(CAPABILITIES)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "expires_at": self.now + 5 * 86400,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.connector = lambda account: GoogleConnector(
            account, self.pilot.local_token_store, session=mailbox, clock=lambda: self.now
        )
        self.pilot.local_token_store = tokens
        payload = {"to": "home@example.test", "subject": "Morning outside", "body": "The frost is gone."}

        def text(event_id, body, *, created=None):
            self.now += 1
            callback = self.event(body, event_id, created=created)
            self.assertEqual(self.post([callback, callback]), "200 OK")
            for _ in range(40):
                first = len(self.payloads)
                if not self.pilot.run_once():
                    if created is not None:
                        return None  # A stale signed event may be rejected before queuing.
                    return self.store.task(identity("owner", "conversation", event_id))
                self.now += 11
                for item in self.payloads[first:]:
                    notice = self.store.task(item["tag"])
                    if notice["result"] and notice["result"].get("external_id"):
                        receipt = self.terminal(notice["id"], notice["result"]["external_id"])
                        self.assertEqual(self.post([receipt, receipt]), "200 OK")
            self.fail("fixture worker did not quiesce")

        text("recheck-habitat", "Company on habitat")
        text("recheck-online", "Company online")
        text("recheck-draft", "HOME QUEUE " + json.dumps(payload))
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        draft_id = draft["id"]
        action = text("recheck-review", "HOME REVIEW " + draft_id)["result"]["action"]
        mailbox.fail_send = "after"
        text("recheck-approve", "APPROVE " + action)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(mailbox.send_count, 1)
        text("recheck-loss", "Company offline")
        self.now += 3 * 86400
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        presence.recover_home_link(self.store, token_store=tokens)
        return mailbox, text, draft_id, action, payload

    def test_private_home_recheck_verifies_exact_send_after_reconnect_without_replay(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        mailbox, text, draft, action, payload = self.home_recheck_fixture()
        start = len(mailbox.calls)
        command = "HOME RECHECK " + draft
        text("home-while-offline", command)
        before_confirmation = self.now
        text("home-confirm-link", "Company online")
        text("home-delayed-recheck", command, created=before_confirmation)
        text("home-switch-crew", "Company on drycrew")
        wrong_context = text("home-wrong-context", command)["result"]
        self.assertIn("isn't available", wrong_context["reply"])
        self.assertNotIn(action, json.dumps(wrong_context))
        text("home-return-crew", "Company on habitat")
        self.assertEqual(len(mailbox.calls), start)
        first = len(self.payloads)
        verified = text("home-recheck-current", command)["result"]
        self.assertEqual([method for method, _, _ in mailbox.calls[start:]], ["GET", "GET"])
        self.assertIn("Gmail's Sent folder", verified["reply"])
        self.assertIn("delivery is unconfirmed", verified["reply"])
        self.assertEqual(verified["presentation"]["work_status"]["task_id"], action)
        handset_text = " ".join(
            re.sub(r"^\(\d+/\d+\)\s*", "", item["text"]) for item in self.payloads[first:]
        )
        self.assertIn("Gmail's Sent folder", handset_text)
        self.assertNotIn("No new provider check", handset_text)
        self.assertNotIn(payload["body"], handset_text)
        self.assertEqual(self.store.task(action)["state"], "verified")
        repeated = text("home-recheck-repeat", command)["result"]
        self.assertEqual(repeated["presentation"]["work_status"]["state"], "verified")
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        spoken = "HOME STATUS " + draft
        status = voice.generate(spoken, *voice.begin(spoken))
        self.assertIn("Gmail's Sent folder", status["text"])
        self.assertEqual(status["timing"]["work_status"]["task_id"], action)
        text("home-exit-company", "Company off")
        normal = text("home-recheck-outside", command)["result"]
        self.assertIn("isn't available", normal["reply"])
        self.assertNotIn(action, json.dumps(normal))
        self.assertEqual(len(mailbox.calls), start + 2)
        self.assertEqual(mailbox.send_count, 1)
        sent = mailbox.parsed("sent1")
        self.assertEqual(str(sent["To"]), payload["to"])
        self.assertEqual(str(sent["Subject"]), payload["subject"])
        self.assertEqual(sent.get_content().rstrip("\r\n"), payload["body"])

    def test_private_home_recheck_stops_after_context_changes_during_gmail_read(self):
        mailbox, text, draft, action, _ = self.home_recheck_fixture()
        text("home-confirm-link", "Company online")
        start = len(mailbox.calls)

        def leave_habitat():
            self.now += 1
            self.assertEqual(self.post([self.event("Company on drycrew", "during-home-read")]), "200 OK")

        mailbox.before = leave_habitat
        result = text("home-read-start", "HOME RECHECK " + draft)
        self.assertEqual([method for method, _, _ in mailbox.calls[start:]], ["GET"])
        self.assertIsNone(result["result"])
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(mailbox.send_count, 1)

    def test_private_home_voice_recheck_requires_a_fully_played_status_and_uses_exact_send(self):
        from imperium.pilot.local_voice import LocalVoiceSession, _WorkProgress

        mailbox, text, draft, action, _ = self.home_recheck_fixture()
        text("home-confirm-voice-link", "Company online")
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        status = "HOME STATUS " + draft
        check = "Check Gmail again."
        start = len(mailbox.calls)

        partial = voice.generate(status, *voice.begin(status))
        self.assertTrue(voice.acknowledge(partial["generation"], 4))
        unbound = voice.generate(check, *voice.begin(check), background_recheck=True)
        self.assertNotIn("work_recheck", unbound["timing"])
        self.assertEqual(len(mailbox.calls), start)

        pending = voice.generate(status, *voice.begin(status))
        before_playback = self.now
        self.now += 1
        self.assertTrue(voice.acknowledge(pending["generation"], len(pending["text"]), complete=True))
        earlier = voice.begin(check, received_at=before_playback)
        self.assertNotIn("work_recheck", voice.generate(check, *earlier, background_recheck=True)["timing"])

        watched = voice.generate(status, *voice.begin(status))
        self.assertTrue(voice.acknowledge(watched["generation"], len(watched["text"]), complete=True))
        turn = voice.begin(check)
        queued = voice.generate(check, *turn, background_recheck=True)
        proof = queued["timing"]["work_recheck"]
        self.assertEqual(proof["target"], action)
        self.assertIsNone(queued["action_id"])
        self.assertEqual(len(mailbox.calls), start)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual([method for method, *_ in mailbox.calls[start:]], ["GET", "GET"])
        self.assertEqual(mailbox.send_count, 1)
        watching, confirmed = voice.work_progress(
            _WorkProgress(turn[0], None, turn[1], action, recheck_id=proof["job"]), include_result=True
        )
        self.assertTrue(watching)
        self.assertIn("Gmail's Sent folder", confirmed.message)
        self.assertEqual(self.store.task(action)["state"], "verified")

    def test_private_home_voice_recheck_keeps_browser_responsive_during_gmail_read(self):
        from threading import Thread
        from websockets.sync.client import connect
        from websockets.sync.server import serve
        from imperium.pilot.local_voice import (
            BrowserVoiceLab,
            PLAYBACK_PROTOCOL,
            WORK_PROGRESS_PROTOCOL,
            WORK_RESULT_PROTOCOL,
        )

        mailbox, text, draft, action, _ = self.home_recheck_fixture()
        text("home-confirm-browser-link", "Company online")
        text(
            "home-second-browser-draft",
            'HOME QUEUE {"to":"crew@example.test","subject":"Another note","body":"Hi."}',
        )
        start = len(mailbox.calls)
        reading, release, stop_worker = Event(), Event(), Event()

        def hold_read():
            reading.set()
            if not release.wait(10):
                raise TimeoutError("Fixture Gmail read was not released")

        mailbox.before = hold_read
        lab = BrowserVoiceLab(self.pilot, "owner", port=0)
        with (
            patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
            ThreadPoolExecutor(1) as pool,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            serving = Thread(target=server.serve_forever)
            serving.start()
            worker = None
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**frame):
                        wire.send(json.dumps(frame))

                    def receive(kind):
                        frame = json.loads(wire.recv(timeout=4))
                        self.assertEqual(frame["type"], kind, frame)
                        return frame

                    def turn(utterance, request, *, deferred=False):
                        send(type="text", text=utterance, request=request)
                        receive("turn")
                        if deferred:
                            offer = receive("playback-pending")
                            send(type="prepare-playback", generation=offer["generation"], request=request)
                        return receive("reply")

                    send(
                        token=lab.token,
                        playback_protocol=PLAYBACK_PROTOCOL,
                        work_progress_protocol=WORK_PROGRESS_PROTOCOL,
                        work_result_protocol=WORK_RESULT_PROTOCOL,
                    )
                    receive("ready")
                    status = turn("HOME STATUS " + draft, "1" * 24, deferred=True)
                    send(
                        type="played",
                        generation=status["generation"],
                        heard=len(status["text"]),
                        complete=True,
                    )
                    first = turn("Please check Gmail again.", "2" * 24)
                    self.assertEqual(first["work_action_id"], action)
                    self.assertIsNone(first["action_id"])
                    worker = pool.submit(self.pilot.run_worker, stop_worker)
                    self.assertTrue(reading.wait(3))
                    self.assertEqual(receive("work-progress")["action_id"], action)
                    side = turn("Short game", "3" * 24)
                    self.assertIn("word chain", side["text"])
                    self.assertEqual(side["work_action_id"], action)
                    self.assertEqual(self.store.task(action)["state"], "uncertain")

                    release.set()
                    result = receive("work-result")
                    self.assertEqual((result["request"], result["action_id"]), (side["request"], action))
                    self.assertIn("Gmail's Sent folder", result["message"])
                    binding = {key: result[key] for key in ("generation", "request", "action_id")}
                    send(type="prepare-work-result", **(binding | {"generation": first["generation"]}))
                    send(type="prepare-work-result", **binding)
                    self.assertEqual(receive("work-result-playback")["message"], result["message"])
            finally:
                release.set()
                stop_worker.set()
                if worker is not None:
                    worker.result(timeout=4)
                server.shutdown()
                serving.join(3)
                self.assertTrue(lab.idle.wait(3))
        self.assertEqual([method for method, *_ in mailbox.calls[start:]], ["GET", "GET"])
        self.assertEqual(mailbox.send_count, 1)

    def test_private_home_voice_recheck_with_explicit_draft_stops_on_priority_mute(self):
        from imperium.pilot.local_voice import LocalVoiceSession, _WorkProgress

        mailbox, text, draft, action, _ = self.home_recheck_fixture()
        text("home-confirm-mute-link", "Company online")
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)
        check = "HOME RECHECK " + draft
        turn = voice.begin(check)
        queued = voice.generate(check, *turn, background_recheck=True)
        job = queued["timing"]["work_recheck"]["job"]
        start = len(mailbox.calls)

        def mute():
            self.now += 1
            self.assertEqual(self.post([self.event("Priority mute", "home-mute-during-recheck")]), "200 OK")

        mailbox.before = mute
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(job)["state"], "cancelled")
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(
            voice.work_progress(
                _WorkProgress(turn[0], None, turn[1], action, recheck_id=job), include_result=True
            ),
            (False, None),
        )
        self.assertEqual([method for method, *_ in mailbox.calls[start:]], ["GET"])
        self.assertEqual(mailbox.send_count, 1)

    def test_home_review_requires_fresh_delivery_after_leaving_its_private_context(self):
        from imperium.pilot import presence

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities.update(CAPABILITIES)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        payload = {"to": "home@example.test", "subject": "From habitat", "body": "I miss the garden."}

        def text(event_id, body, *, deliver_review=True):
            self.now += 1
            callback = self.event(body, event_id)
            self.assertEqual(self.post([callback, callback]), "200 OK")
            for _ in range(40):
                before = len(self.payloads)
                if not self.pilot.run_once():
                    return
                self.now += 11
                for item in self.payloads[before:]:
                    task = self.store.task(item["tag"])
                    if deliver_review or task["sms_review_action"] is None:
                        receipt = self.terminal(task["id"], task["result"]["external_id"])
                        self.assertEqual(self.post([receipt, receipt]), "200 OK")
            self.fail("fixture worker did not quiesce")

        def draft():
            [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
            return saved

        text("habitat", "Company on habitat")
        text("online", "Company online")
        text("home-draft", "HOME QUEUE " + json.dumps(payload))
        draft_id = draft()["id"]
        text("original-review", "HOME REVIEW " + draft_id)
        original = draft()["review_id"]
        text("drycrew", "Company on drycrew")
        text("wrong-context-approval", "APPROVE " + original)
        self.assertEqual(mailbox.calls, [])
        self.assertIsNone(self.store.task(original)["approved_until"])

        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        presence.recover_home_link(self.store)
        text("returned-habitat", "Company on habitat")
        text("reconnect", "Company online")
        text("old-approval", "APPROVE " + original)
        self.assertEqual(mailbox.calls, [])
        text("replacement-review", "HOME REVIEW " + draft_id, deliver_review=False)
        replacement = draft()["review_id"]
        self.assertNotEqual(replacement, original)
        self.assertEqual(self.store.task(replacement)["args"]["arguments"], payload)
        text("premature-approval", "APPROVE " + replacement)
        self.assertEqual(mailbox.calls, [])
        self.assertEqual(self.store.task(replacement)["state"], "proposed")
        for item in self.payloads:
            task = self.store.task(item["tag"])
            if task["sms_review_action"] == replacement:
                receipt = self.terminal(task["id"], task["result"]["external_id"])
                self.assertEqual(self.post([receipt, receipt]), "200 OK")
        text("fresh-approval", "APPROVE " + replacement)
        self.assertEqual(self.store.task(replacement)["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        message = mailbox.parsed("sent1")
        self.assertEqual(str(message["To"]), payload["to"])
        self.assertEqual(str(message["Subject"]), payload["subject"])
        self.assertEqual(message.get_content().rstrip("\r\n"), payload["body"])

    def test_link_loss_after_company_off_retires_timed_home_approval_without_replay(self):
        from imperium.pilot import presence

        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.pilot.capabilities["gmail.send"] = CAPABILITIES["gmail.send"]
        payload = {"to": "home@example.test", "subject": "Fixture", "body": "Quiet evening."}

        def drain():
            for _ in range(20):
                if not self.pilot.run_once():
                    return
                self.now += 11
            self.fail("Fixture worker did not drain")

        for key, text in (
            ("start", "Company on habitat"),
            ("up", "Company online"),
            ("draft", "HOME QUEUE " + json.dumps(payload)),
        ):
            self.assertEqual(self.post([self.event(text, key)]), "200 OK")
            drain()
        [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        review = "HOME REVIEW " + saved["id"]
        self.assertEqual(self.post([self.event(review, "review-original")]), "200 OK")
        drain()
        [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        original = saved["review_id"]
        with self.store.read_db() as db:
            parts = db.execute("SELECT id FROM tasks WHERE sms_review_action=?", (original,)).fetchall()
        reviews = [self.store.task(part["id"]) for part in parts]
        self.assertTrue(reviews)
        for part in reviews:
            event = self.terminal(part["id"], receipt=part["result"]["external_id"])
            self.assertEqual(self.post([event]), "200 OK")
        self.now += 1
        self.assertTrue(self.store.approve("owner", original))
        self.assertEqual(self.store.task(original)["state"], "waiting")

        sent_before_selection = self.now
        self.now += 10
        self.assertEqual(self.post([self.event("Company off", "company-off")]), "200 OK")
        self.assertEqual(self.post([self.event("What time is it?", "ordinary")]), "200 OK")
        before = presence._state(self.store, "owner")
        self.assertEqual((before["enabled"], before["link"]), (0, "online"))
        self.assertEqual(self.store.task(original)["state"], "waiting")

        self.now += 10
        delayed = self.event("Company offline", "late-offline", created=sent_before_selection)
        self.assertEqual(self.post([delayed], auth=False), "403 Forbidden")
        self.assertEqual(presence._state(self.store, "owner")["link"], "online")
        self.assertEqual(self.post([delayed]), "200 OK")
        after = presence._state(self.store, "owner")
        self.assertEqual(
            (after["enabled"], after["link"], after["generation"]), (0, "offline", before["generation"])
        )
        self.assertTrue(presence.current(self.store, "owner", "ordinary"))
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.assertIsNone(self.store.task(original)["approved_until"])

        self.now += 1
        stale = self.event("Company online", "old-confirmation", created=self.now - 5)
        self.assertEqual(self.post([stale]), "200 OK")
        self.assertEqual(presence._state(self.store, "owner")["link"], "offline")
        self.now += 1
        self.assertEqual(self.post([self.event("Company online", "new-confirmation")]), "200 OK")
        self.assertEqual(presence._state(self.store, "owner")["enabled"], 0)
        self.assertEqual(presence._state(self.store, "owner")["link"], "online")
        self.assertEqual(self.post([delayed]), "200 OK")
        outside_window = self.event("Company offline", "invalid-old-offline", created=self.now - 301)
        self.assertEqual(self.post([outside_window]), "200 OK")
        self.assertEqual(presence._state(self.store, "owner")["link"], "online")
        self.assertFalse(self.store.approve("owner", original))
        drain()
        self.now += 1
        self.assertEqual(self.post([self.event("Company on habitat", "return")]), "200 OK")
        self.now += 1
        self.assertEqual(self.post([self.event(review, "review-fresh")]), "200 OK")
        drain()
        [saved] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        replacement = self.store.task(saved["review_id"])
        self.assertNotEqual(replacement["id"], original)
        self.assertEqual(replacement["args"]["arguments"], payload)
        self.assertEqual(replacement["state"], "proposed")
        self.assertIsNone(replacement["approved_until"])
        self.assertEqual({self.store.task(part["id"])["state"] for part in reviews}, {"delivered"})

    def test_configured_status_rechecks_work_that_finishes_during_oauth(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        args = {"to": "crew@example.test", "subject": "Practice", "body": "The slides are ready."}
        action = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": args}, "status-oauth"
        )
        work = self.store.claim()
        self.assertTrue(self.store.mark_issuing(work))
        self.assertEqual(self.post([self.event("STATUS " + action, "during-oauth-status")]), "200 OK")
        query = self.store.claim_status_for(work)
        self.pilot._run_task(query, status_only=True)
        stale = self.store.claim_status_for(work)
        self.assertIn("still working", stale["args"]["body"])
        receipt = Evidence(
            "google",
            "gmail.send",
            "fixture-sent",
            utc(self.now),
            {
                "status": "verified-in-sent-mailbox",
                "to": args["to"],
                "subject": args["subject"],
                "message_id": "fixture-rfc-id",
                "thread_id": "fixture-thread",
            },
        ).as_dict()

        def finish_work():
            self.assertEqual(self.store.task(stale["id"])["stage"], "issuing")
            self.assertTrue(self.store.finish(work, "verified", result=receipt))

        pilot, session = self.configured_status_transport(finish_work)
        pilot._run_task(stale, status_only=True)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(stale["id"])["error"], "status-replaced")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0], 0
            )
        while pilot.run_once():
            self.now += 11
        payloads = [kw["json"] for url, kw in session.calls if url == BUILD_URL.format(account="1234567")]
        self.assertEqual(len({part["tag"] for part in payloads}), len(payloads))
        self.assertTrue(payloads)
        contents = "".join(re.sub(r"^\(\d+/\d+\) ", "", part["text"]) for part in payloads)
        self.assertIn("Confirmed in Gmail's Sent folder", contents)
        self.assertIn('Subject: "Practice".', contents)
        self.assertIn(args["to"], contents)
        self.assertNotIn("still working", contents)
        for payload in payloads:
            part = self.store.task(payload["tag"])
            event = self.terminal(part["id"], receipt=part["result"]["external_id"])
            self.assertEqual(self.post([event, event]), "200 OK")
            self.assertEqual(self.store.task(part["id"])["state"], "delivered")
        sends = len(session.calls)
        self.assertFalse(pilot.run_once())
        self.assertEqual(len(session.calls), sends)

    def action_notice_fixture(
        self, *, multipart=False, with_review=False, verified=False, owner_recheck=False
    ):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        args = {"to": "crew@example.test", "subject": "Fixture notice", "body": "The slides are ready."}
        if multipart and verified:
            args["subject"] = "Trip notes and a summary of the reviewed changes"
        self.store.grant("owner", "gmail.send", args, self.now + 3600)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        if not verified:
            mailbox.fail_send = "after"
        connector = GoogleConnector("owner", tokens, session=mailbox, clock=lambda: self.now)
        google = Pilot(
            self.store,
            reasoner=None,
            sms_adapter=None,
            capabilities=CAPABILITIES,
            connector=lambda _: connector,
            local_token_store=tokens,
        )
        if owner_recheck:
            self.pilot.connector = google.connector
            self.pilot.local_token_store = tokens
        action = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": args},
            "failed-notice",
            state="proposed" if with_review else "waiting",
        )
        if with_review:
            exact = review_text("gmail.send", args, action, False, self.store.account("owner")["preferences"])
            self.store.enqueue("owner", "sms", {"body": exact}, action + ":review", parent=action)
            while self.pilot.run_once():
                sent = self.store.task(self.payloads[-1]["tag"])
                callback = self.terminal(sent["id"], receipt=sent["result"]["external_id"])
                self.assertEqual(self.post([callback]), "200 OK")
                self.assertEqual(self.store.task(sent["id"])["state"], "delivered")
                self.now += 11
            self.assertTrue(self.store.approve("owner", action))
        if multipart and not verified:
            finish = self.store.finish

            def long_notice(task, state, **options):
                if task["id"] == action:
                    options["reply"] += (
                        " I will keep the original request available for read-only reconciliation."
                    )
                return finish(task, state, **options)

            with patch.object(self.store, "finish", side_effect=long_notice):
                google._run_task(self.store.claim())
        else:
            google._run_task(self.store.claim())
        self.assertEqual(self.store.task(action)["state"], "verified" if verified else "uncertain")
        self.assertEqual(mailbox.send_count, 1)
        notice = self.store.claim()
        self.assertEqual((notice["kind"], notice["parent"]), ("sms", action))
        self.assertIn("I sent your email" if verified else "couldn't verify", notice["args"]["body"])
        if multipart:
            with self.store.db() as db:
                self.assertIsNotNone(
                    db.execute("SELECT id FROM tasks WHERE sms_previous=?", (notice["id"],)).fetchone()
                )

        def reconcile():
            calls = len(mailbox.calls)
            output, errors = StringIO(), StringIO()
            with (
                redirect_stdout(output),
                redirect_stderr(errors),
                patch("imperium.pilot.cli.read_config", return_value={"state_directory": self.path.parent}),
                patch("imperium.pilot.cli.Store", return_value=self.store),
                patch("imperium.pilot.cli.build", return_value=google),
            ):
                self.assertEqual(main(["--config", "fixture.json", "reconcile", "owner", action]), 0)
            self.assertEqual(errors.getvalue(), "")
            self.assertEqual(json.loads(output.getvalue())["data"]["to"], args["to"])
            self.assertTrue(mailbox.calls[calls:])
            self.assertTrue(all(method == "GET" for method, _, _ in mailbox.calls[calls:]))
            self.assertEqual(mailbox.send_count, 1)

        return action, notice, mailbox, reconcile

    def test_owner_recheck_stays_unconfirmed_if_google_is_revoked_during_read(self):
        action, notice, mailbox, _ = self.action_notice_fixture(with_review=True, owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        mailbox.before = lambda: self.pilot.local_token_store.revoke("owner")
        before = len(mailbox.calls)
        replies_before = len(self.payloads)
        request = self.event(f"RECHECK {action}", "recheck-during-google-revocation")
        self.assertEqual(self.post([request, request]), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual([method for method, _, _ in mailbox.calls[before:]], ["GET"])
        self.assertEqual(mailbox.send_count, 1)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertFalse(
            any("Confirmed in Gmail" in message["text"] for message in self.payloads[replies_before:])
        )

    def test_owner_recheck_keeps_signed_sms_responsive_during_a_held_read(self):
        action, notice, mailbox, _ = self.action_notice_fixture(with_review=True, owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        reading, release, pending, answered, confirmed, stop = (Event() for _ in range(6))
        before, replies_before = len(mailbox.calls), len(self.payloads)
        self.now += 61

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read did not return")

        mailbox.before = hold_read
        original_send = self.adapter.client.send

        def send(payload):
            result = original_send(payload)
            if "checking what Google recorded" in payload["text"]:
                pending.set()
            if "Central" in payload["text"]:
                answered.set()
            if "Confirmed in Gmail" in payload["text"]:
                confirmed.set()
            return result

        self.adapter.client.send = send
        first = self.event(f"RECHECK {action}", "held-sms-recheck")
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_worker, stop)
            try:
                self.assertEqual(self.post([first, first]), "200 OK")
                self.assertTrue(reading.wait(4))
                self.now += 3
                side = self.event("What time is it?", "question-during-recheck")
                self.assertEqual(self.post([side]), "200 OK")
                self.assertTrue(answered.wait(5), "The side question waited on Google")
                self.assertTrue(pending.wait(3), "The held Google check was never acknowledged")
                self.assertFalse(confirmed.is_set())
                self.assertEqual(self.store.task(action)["state"], "uncertain")
                self.assertEqual(self.post([first]), "200 OK")
                release.set()
                self.assertTrue(confirmed.wait(4))
            finally:
                release.set()
                stop.set()
            worker.result(timeout=5)
        replies = self.payloads[replies_before:]
        self.assertEqual(sum("checking what Google recorded" in item["text"] for item in replies), 1)
        self.assertEqual(sum("Confirmed in Gmail" in item["text"] for item in replies), 1)
        self.assertTrue(all(item["to"] == [self.store.account("owner")["owner"]] for item in replies))
        for item in replies:
            operation = item["tag"]
            sent = self.store.task(operation)
            self.assertEqual(sent["state"], "submitted")
            callback = self.terminal(operation, receipt=sent["result"]["external_id"])
            self.assertEqual(self.post([callback, callback]), "200 OK")
            self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(
            [(method, url) for method, url, _ in mailbox.calls[before:]],
            [("GET", GMAIL_URL + "/messages"), ("GET", GMAIL_URL + "/messages/sent1")],
        )
        self.assertEqual(mailbox.send_count, 1)

    def test_owner_recheck_withholds_reserved_wait_notice_if_google_finishes_during_oauth(self):
        action, notice, mailbox, _ = self.action_notice_fixture(with_review=True, owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        reading, release = Event(), Event()
        before, replies_before = len(mailbox.calls), len(self.payloads)
        self.now += 61
        self.assertEqual(
            self.post([self.event(f"RECHECK {action}", "recheck-finishes-during-oauth")]), "200 OK"
        )
        recheck = self.store.claim(action_slots=1)

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read did not return")

        mailbox.before = hold_read
        with ThreadPoolExecutor(1) as pool:
            checking = pool.submit(self.pilot._run_task, recheck)
            try:
                self.assertTrue(reading.wait(4))
                self.now += 3
                wait_notice = self.store.claim(action_slots=0, active_action_accounts=("owner",))
                self.assertEqual(wait_notice["args"]["google_recheck_wait"], recheck["lease"])

                def finish_during_oauth():
                    self.assertEqual(self.store.task(wait_notice["id"])["stage"], "issuing")
                    release.set()
                    checking.result(timeout=4)
                    self.assertEqual(self.store.task(action)["state"], "verified")

                pilot, session = self.configured_status_transport(finish_during_oauth)
                pilot._run_task(wait_notice)
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                self.assertEqual(self.store.task(wait_notice["id"])["error"], "work-notice-stale")
            finally:
                release.set()
        while self.pilot.run_once():
            self.now += 11
        replies = self.payloads[replies_before:]
        self.assertEqual(sum("Confirmed in Gmail" in item["text"] for item in replies), 1)
        self.assertFalse(any("checking what Google recorded" in item["text"] for item in replies))
        self.assertEqual([method for method, *_ in mailbox.calls[before:]], ["GET", "GET"])
        self.assertEqual(mailbox.send_count, 1)

    def test_owner_recheck_refreshes_the_result_after_its_wait_notice_was_submitted(self):
        action, notice, mailbox, _ = self.action_notice_fixture(with_review=True, owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        reading, release = Event(), Event()
        self.now += 61
        self.assertEqual(self.post([self.event(f"RECHECK {action}", "recheck-followup-refresh")]), "200 OK")
        recheck = self.store.claim(action_slots=1)

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read did not return")

        mailbox.before = hold_read
        before = len(self.payloads)
        with ThreadPoolExecutor(1) as pool:
            checking = pool.submit(self.pilot._run_task, recheck)
            try:
                self.assertTrue(reading.wait(4))
                self.now += 3
                wait_notice = self.store.claim(action_slots=0, active_action_accounts=("owner",))
                self.pilot._run_task(wait_notice)
                self.assertEqual(self.store.task(wait_notice["id"])["state"], "submitted")
            finally:
                release.set()
            checking.result(timeout=4)
        self.assertEqual(self.store.task(action)["state"], "verified")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='uncertain',result=NULL WHERE id=?", (action,))
        while self.pilot.run_once():
            self.now += 11
        replies = [item["text"] for item in self.payloads[before:]]
        self.assertEqual(sum("checking what Google recorded" in reply for reply in replies), 1)
        self.assertIn("may have reached Google", " ".join(replies))
        self.assertNotIn("Confirmed in Gmail", " ".join(replies))
        self.assertEqual(self.store.task(wait_notice["id"])["state"], "submitted")
        self.assertEqual(mailbox.send_count, 1)

    def test_owner_recheck_does_not_cross_into_company_context(self):
        action, notice, mailbox, _ = self.action_notice_fixture(owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        before = list(mailbox.calls)
        self.now += 1
        self.assertEqual(self.post([self.event("Company on habitat", "private-recheck-context")]), "200 OK")
        self.now += 1
        request = self.event(f"RECHECK {action}", "private-recheck")
        self.assertEqual(self.post([request, request]), "200 OK")
        for _ in range(12):
            if not self.pilot.run_once():
                break
            self.now += 11
        resolved = self.store.task(identity("owner", "conversation", "private-recheck"))["result"]
        self.assertEqual(resolved["presentation"]["work_status"]["resolution"], "unavailable")
        self.assertNotIn(action, resolved["reply"])
        self.assertNotIn("crew@example.test", resolved["reply"])
        self.assertEqual(mailbox.calls, before)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

    def record_recheck_context(self, key, action):
        self.now += 1
        self.assertEqual(self.post([self.event("Prepare that email.", key)]), "200 OK")
        request = self.store.claim()
        self.assertEqual(request["id"], identity("owner", "conversation", key))
        self.assertTrue(self.store.finish(request, "verified"))
        with self.store.db() as db:
            link_action(db, "owner", key, action)

    def test_short_owner_recheck_keeps_linked_action_when_a_new_focus_arrives(self):
        action, notice, mailbox, _ = self.action_notice_fixture(owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        self.record_recheck_context("linked-check-context", action)
        self.now += 1
        request = self.event("Check Google again.", "linked-provider-check")
        self.assertEqual(self.post([request, request]), "200 OK")
        check = identity("owner", "conversation", "linked-provider-check")
        self.assertEqual(self.store.task(check)["args"]["recheck_target"], action)
        other = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "gmail.send",
                "arguments": {"to": "other@example.test", "subject": "Other", "body": "Draft."},
            },
            "new-focus-for-recheck",
            state="proposed",
        )
        self.now += 1
        self.assertEqual(self.post([self.event(f"STATUS {other}", "new-focus-after-intake")]), "200 OK")
        before = len(mailbox.calls)
        self.assertTrue(self.pilot.run_once())
        result = self.store.task(check)["result"]
        self.assertEqual(result["presentation"]["work_status"]["task_id"], action)
        self.assertIn("crew@example.test", result["reply"])
        self.assertNotIn("other@example.test", result["reply"])
        self.assertEqual(
            [(method, url) for method, url, _ in mailbox.calls[before:]],
            [("GET", GMAIL_URL + "/messages"), ("GET", GMAIL_URL + "/messages/sent1")],
        )
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.store.task(other)["state"], "proposed")
        self.assertEqual(mailbox.send_count, 1)

    def test_short_owner_recheck_preserves_ambiguity_at_intake(self):
        action, notice, mailbox, _ = self.action_notice_fixture(owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        other = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "gmail.send",
                "arguments": {"to": "other@example.test", "subject": "Other", "body": "Draft."},
            },
            "other-recheck-target",
            state="proposed",
        )
        for key, target in (("first-check-context", action), ("second-check-context", other)):
            self.record_recheck_context(key, target)
        self.now += 1
        request = self.event("Check Google again, please.", "ambiguous-provider-check")
        self.assertEqual(self.post([request, request]), "200 OK")
        check = identity("owner", "conversation", "ambiguous-provider-check")
        self.assertEqual(self.store.task(check)["args"]["recheck_followup"], "ambiguous")
        self.assertTrue(self.store.cancel("owner", other))
        before = list(mailbox.calls)
        self.assertTrue(self.pilot.run_once())
        result = self.store.task(check)["result"]
        self.assertIn("Which Google action", result["reply"])
        self.assertEqual(result["presentation"]["work_status"]["resolution"], "ambiguous")
        self.assertEqual(mailbox.calls, before)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

    def test_short_owner_recheck_waits_when_a_correction_holds_the_action(self):
        action, notice, mailbox, _ = self.action_notice_fixture(owner_recheck=True)
        self.assertTrue(self.store.finish(notice, "waiting", retry_at=self.now + 1000))
        self.record_recheck_context("pre-correction-check-context", action)
        self.now += 1
        request = self.event("Recheck Google.", "pre-correction-provider-check")
        self.assertEqual(self.post([request]), "200 OK")
        check = identity("owner", "conversation", "pre-correction-provider-check")
        self.assertEqual(self.store.task(check)["args"]["recheck_target"], action)
        self.now += 1
        correction = self.event(f'REVISE {action}: subject exactly: "Later".', "hold-after-check-intake")
        self.assertEqual(self.post([correction]), "200 OK")
        before = list(mailbox.calls)
        self.assertTrue(self.pilot.run_once())
        result = self.store.task(check)["result"]
        self.assertEqual(result["presentation"]["work_status"]["task_id"], action)
        self.assertTrue(result["presentation"]["work_status"]["correction_pending"])
        self.assertEqual(mailbox.calls, before)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

    def assert_reconciled_notice(self, pilot, session, mailbox):
        for _ in range(8):
            self.now += 11
            if not pilot.run_once():
                break
        payloads = [kw["json"] for url, kw in session.calls if url == BUILD_URL.format(account="1234567")]
        contents = "".join(re.sub(r"^\(\d+/\d+\) ", "", part["text"]) for part in payloads)
        self.assertIn("crew@example.test", contents)
        self.assertIn('Subject: "Fixture notice".', contents)
        self.assertIn("recipient delivery is unconfirmed", contents)
        self.assertNotIn("couldn't verify", contents)
        self.assertEqual(len({part["tag"] for part in payloads}), len(payloads))
        self.assertEqual(mailbox.send_count, 1)
        self.assertFalse(pilot.run_once())

    def test_reconciled_action_notice_is_refreshed_before_sms_pickup(self):
        action, notice, mailbox, reconcile = self.action_notice_fixture(multipart=True, with_review=True)
        reviews = [part["tag"] for part in self.payloads]
        self.assertTrue(reviews)
        reconcile()
        pilot, session = self.configured_status_transport(lambda: None)
        pilot._run_task(notice)
        self.assertEqual(session.calls, [])
        self.assertEqual(self.store.task(notice["id"])["error"], "status-replaced")
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assert_reconciled_notice(pilot, session, mailbox)
        self.assertTrue(all(self.store.task(part)["state"] == "delivered" for part in reviews))

    def test_reconciled_action_notice_is_refreshed_without_an_sms_post_after_oauth(self):
        _, notice, mailbox, reconcile = self.action_notice_fixture()

        def during_oauth():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            reconcile()

        pilot, session = self.configured_status_transport(during_oauth)
        pilot._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(notice["id"])["error"], "status-replaced")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0], 0
            )
        self.assert_reconciled_notice(pilot, session, mailbox)

    def test_reconciled_action_notice_retires_only_unsent_suffix_after_first_part(self):
        action, notice, mailbox, reconcile = self.action_notice_fixture(multipart=True)
        self.pilot._run_task(notice)
        submitted = self.store.task(notice["id"])
        self.assertEqual(submitted["state"], "submitted")
        self.assertEqual(len(self.payloads), 1)
        reconcile()
        self.now += 11
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(self.payloads), 1)
        self.assertFalse(self.pilot.run_once())
        callback = self.terminal(notice["id"], receipt=submitted["result"]["external_id"])
        self.assertEqual(self.post([callback, callback]), "200 OK")
        self.assertEqual(self.store.task(notice["id"])["state"], "delivered")
        with self.store.db() as db:
            self.assertEqual(
                {
                    row[0]
                    for row in db.execute(
                        "SELECT error FROM tasks WHERE parent=? AND state='cancelled'", (action,)
                    )
                },
                {"status-no-longer-current"},
            )
        self.assertEqual(mailbox.send_count, 1)

    def test_reconciled_action_notice_is_withheld_if_receipt_disappears_during_oauth(self):
        action, notice, mailbox, reconcile = self.action_notice_fixture()
        reconcile()
        self.pilot._run_task(notice)
        replacement = self.store.claim()
        self.assertIsNotNone(replacement)
        self.assertIn("crew@example.test", replacement["args"]["body"])

        def remove_receipt():
            self.assertEqual(self.store.task(replacement["id"])["stage"], "issuing")
            with self.store.db() as db:
                db.execute("UPDATE tasks SET result=NULL WHERE id=?", (action,))

        pilot, session = self.configured_status_transport(remove_receipt)
        pilot._run_task(replacement)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(replacement["id"])["error"], "status-no-longer-current")
        self.assertFalse(pilot.run_once())
        self.assertEqual(mailbox.send_count, 1)

    def test_verified_action_notice_stops_when_receipt_disappears_during_oauth(self):
        action, notice, mailbox, _ = self.action_notice_fixture(verified=True, with_review=True)
        before = list(mailbox.calls)

        def remove_receipt():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            with self.store.db() as db:
                db.execute("UPDATE tasks SET result=NULL WHERE id=?", (action,))

        pilot, session = self.configured_status_transport(remove_receipt)
        pilot._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        saved = self.store.task(notice["id"])
        self.assertEqual((saved["state"], saved["error"]), ("cancelled", "status-no-longer-current"))
        self.assertFalse(pilot.run_once())
        self.assertEqual(mailbox.calls, before)
        self.assertEqual(mailbox.send_count, 1)
        self.assertEqual(mailbox.parsed("sent1")["To"], "crew@example.test")

    def test_unchanged_verified_action_notice_uses_its_original_outbox_id(self):
        _, notice, mailbox, _ = self.action_notice_fixture(verified=True)
        before = list(mailbox.calls)
        pilot, session = self.configured_status_transport(lambda: None)
        pilot._run_task(notice)
        payloads = [kw["json"] for url, kw in session.calls if url == BUILD_URL.format(account="1234567")]
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["tag"], notice["id"])
        self.assertEqual(payloads[0]["text"], notice["args"]["body"])
        self.assertEqual(self.store.task(notice["id"])["state"], "submitted")
        self.assertEqual(mailbox.calls, before)

    def test_verified_action_notice_retires_only_unsent_suffix_when_receipt_disappears(self):
        action, notice, mailbox, _ = self.action_notice_fixture(verified=True, multipart=True)
        before = list(mailbox.calls)
        self.pilot._run_task(notice)
        first = self.store.task(notice["id"])
        self.assertEqual(first["state"], "submitted")
        self.assertEqual(len(self.payloads), 1)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=NULL WHERE id=?", (action,))
        self.now += 11
        self.assertTrue(self.pilot.run_once())
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(self.payloads), 1)
        delivered = self.terminal(first["id"], receipt=first["result"]["external_id"])
        self.assertEqual(self.post([delivered, delivered]), "200 OK")
        self.assertEqual(self.store.task(first["id"])["state"], "delivered")
        with self.store.db() as db:
            suffix = db.execute(
                "SELECT state,error FROM tasks WHERE sms_previous=?", (first["id"],)
            ).fetchone()
        self.assertEqual(tuple(suffix), ("cancelled", "status-no-longer-current"))
        self.assertEqual(mailbox.calls, before)

    def calendar_read_notice(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.store.grant("owner", "calendar.availability", {"calendar_ids": ["primary"]}, self.now + 600)
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        calendar = GoogleHTTP()
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.local_token_store = tokens
        self.pilot.connector = lambda owner: GoogleConnector(
            owner, tokens, session=calendar, clock=lambda: self.now
        )
        request = self.event("Check my calendar November 17, 2026 from 9 AM to 11 AM.", "read-notice")
        self.assertEqual(self.post([request, request]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        turn = self.store.task(identity("owner", "conversation", "read-notice"))
        action = turn["result"]["action"]
        for _ in range(5):
            if self.store.task(action)["state"] == "verified":
                break
            self.assertTrue(self.pilot.run_once())
            self.now += 11
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(
            [(method, url) for method, url, _ in calendar.calls], [("POST", CALENDAR_URL + "/freeBusy")]
        )
        notice = self.store.claim()
        self.assertEqual(notice["parent"], action)
        self.assertIn("Nov 17, 2026", notice["args"]["body"])
        return action, notice, calendar

    def test_calendar_read_notice_stops_if_receipt_disappears_during_oauth(self):
        action, notice, calendar = self.calendar_read_notice()

        def remove_receipt():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            with self.store.db() as db:
                db.execute("UPDATE tasks SET result=NULL WHERE id=?", (action,))

        worker, session = self.configured_status_transport(remove_receipt)
        worker._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(self.store.task(notice["id"])["error"], "status-no-longer-current")
        self.assertFalse(worker.run_once())
        self.assertEqual(len(calendar.calls), 1)

    def test_calendar_read_notice_retires_only_unsent_parts_after_receipt_changes(self):
        action, notice, calendar = self.calendar_read_notice()
        self.pilot._run_task(notice)
        issued = self.store.task(notice["id"])
        self.assertEqual(issued["state"], "submitted")
        receipt = self.store.task(action)["result"]
        receipt["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(receipt), action))
            suffix = db.execute("SELECT id FROM tasks WHERE sms_previous=?", (issued["id"],)).fetchone()[0]
        callback = self.terminal(issued["id"], issued["result"]["external_id"])
        self.assertEqual(self.post([callback, callback]), "200 OK")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 11
        before = list(self.payloads)
        self.assertTrue(self.pilot.run_once())
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.payloads, before)
        self.assertEqual(self.store.task(issued["id"])["state"], "delivered")
        self.assertEqual(self.store.task(suffix)["error"], "status-no-longer-current")
        self.assertEqual(len(calendar.calls), 1)

    def test_calendar_read_notice_keeps_legacy_wire_text_if_receipt_is_unchanged(self):
        action, notice, calendar = self.calendar_read_notice()
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_remove(args,'$.read_receipt_digest') WHERE parent=? AND kind='sms'",
                (action,),
            )
        self.store = Store(self.path, clock=lambda: self.now)
        worker, session = self.configured_status_transport(lambda: None)
        worker._run_task(self.store.task(notice["id"]))
        payloads = [kw["json"] for url, kw in session.calls if url == BUILD_URL.format(account="1234567")]
        [payload] = payloads
        self.assertEqual((payload["tag"], payload["text"]), (notice["id"], notice["args"]["body"]))
        self.assertEqual(self.store.task(notice["id"])["state"], "submitted")
        self.assertEqual(len(calendar.calls), 1)

    def test_calendar_read_notice_keeps_receipt_binding_after_a_style_change(self):
        action, notice, calendar = self.calendar_read_notice()
        self.store.set_preferences("owner", {"communication": {"wording_profile": "butler"}})
        self.pilot._run_task(notice)
        self.assertEqual(self.store.task(notice["id"])["error"], "status-replaced")
        refreshed = self.store.claim()
        self.assertIn("I checked your selected calendars for", refreshed["args"]["body"])
        self.assertEqual(refreshed["args"]["read_receipt_digest"], notice["args"]["read_receipt_digest"])

        receipt = self.store.task(action)["result"]
        receipt["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(receipt), action))
        before = list(self.payloads)
        self.pilot._run_task(refreshed)
        self.assertEqual(self.store.task(refreshed["id"])["error"], "status-no-longer-current")
        self.assertEqual(self.payloads, before)
        self.assertEqual(len(calendar.calls), 1)

    def test_calendar_read_notice_clears_binding_and_body_on_google_disconnect(self):
        action, notice, calendar = self.calendar_read_notice()
        self.assertIn("read_receipt_digest", notice["args"])

        def disconnect():
            self.assertEqual(self.store.task(notice["id"])["stage"], "issuing")
            self.assertTrue(self.store.revoke("owner", "google"))

        worker, session = self.configured_status_transport(disconnect)
        worker._run_task(notice)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertIsNone(self.store.task(action)["result"])
        with self.store.read_db() as db:
            queued = db.execute("SELECT args FROM tasks WHERE parent=? AND kind='sms'", (action,)).fetchall()
        self.assertGreater(len(queued), 1)
        for row in queued:
            args = json.loads(row["args"])
            self.assertNotIn("body", args)
            self.assertNotIn("read_receipt_digest", args)
        self.assertEqual(len(calendar.calls), 1)

    def calendar_notice_correction_fixture(self, *, independent=False, other_event=False):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        calendar = GoogleHTTP()
        plan = {
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "summary": "Rehearsal",
                    "day": {"kind": "date", "value": "2026-12-04"},
                    "start_time": "15:00",
                    "end_time": "16:00",
                },
            },
            "reply": "Proposed.",
        }
        self.pilot.reasoner = SimpleNamespace(respond=lambda **_: (plan, {}))
        self.pilot.daily_model_calls = 1
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.local_token_store = tokens
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=calendar, clock=lambda: self.now
        )

        def drain(stop=lambda: False):
            for _ in range(40):
                before = len(self.payloads)
                if stop() or not self.pilot.run_once():
                    return
                self.now += 11
                for payload in self.payloads[before:]:
                    part = self.store.task(payload["tag"])
                    callback = self.terminal(part["id"], part["result"]["external_id"])
                    self.assertEqual(self.post([callback, callback]), "200 OK")
                    self.assertEqual(self.store.task(part["id"])["state"], "delivered")
            self.fail("Calendar fixture did not drain")

        def text(key, body, *, stop=lambda: False):
            self.now += 1
            request = self.event(body, key)
            self.assertEqual(self.post([request, request]), "200 OK")
            drain(stop)
            return self.store.task(identity("owner", "conversation", key))

        request = text(
            "calendar-notice-request",
            "Schedule Rehearsal on December 4, 2026 from 3 PM to 4 PM.",
        )
        self.pilot.reasoner = None
        original = request["result"]["action"]
        text(
            "calendar-notice-approve-original",
            f"APPROVE {original}",
            stop=lambda: self.store.task(original)["state"] == "verified",
        )
        [event] = calendar.events.values()
        self.assertEqual(event["start"]["dateTime"], "2026-12-04T15:00:00-06:00")
        outgoing = self.store.task(identity("owner", "sms", original + ":reply:0"))
        self.assertEqual(outgoing["state"], "waiting")
        self.assertIn("Fri, Dec 4, 2026", outgoing["args"]["body"])
        # Model a carrier delay for this result while leaving later reviews deliverable.
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now + 1200, outgoing["id"]))
        if independent:
            if other_event:
                event = event | {"id": "separate-rehearsal"}
                calendar.events["primary", event["id"]] = event
            args = self.store.task(original)["args"]["arguments"] | {
                "event_id": event["id"],
                "etag": event["etag"],
                "start": "2026-12-05T15:00:00-06:00",
                "end": "2026-12-05T16:00:00-06:00",
            }
            replacement = self.store.propose_from_channel(
                "owner", "separate-calendar-review", "calendar.update", args, current=lambda: True
            )
            drain()
            with self.store.read_db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], 0)
        else:
            correction = text(
                "calendar-notice-correct",
                f"REVISE {original}: Saturday December 5, 2026, same time.",
            )
            replacement = correction["result"]["action"]
        proposed = self.store.task(replacement)
        self.assertEqual(proposed["state"], "proposed")
        self.assertIsNone(proposed["approved_until"])
        self.assertEqual(proposed["args"]["arguments"]["event_id"], event["id"])
        self.assertEqual(proposed["args"]["arguments"]["etag"], event["etag"])
        self.assertEqual(calendar.patch_count, 0)
        return calendar, original, outgoing["id"], replacement, text, drain

    def test_calendar_notice_retires_old_date_when_correction_verifies_during_oauth(self):
        self.assert_calendar_notice_retires_during_oauth(independent=False)

    def test_calendar_notice_retires_old_date_when_separate_update_verifies_during_oauth(self):
        self.assert_calendar_notice_retires_during_oauth(independent=True)

    def test_calendar_notice_follows_reviewed_etag_when_receipt_times_tie(self):
        self.assert_calendar_notice_retires_during_oauth(independent=True, receipt_clock_tie=True)

    def assert_calendar_notice_retires_during_oauth(self, *, independent, receipt_clock_tie=False):
        calendar, original, notice, replacement, text, drain = self.calendar_notice_correction_fixture(
            independent=independent
        )
        text(
            "calendar-notice-approve-correction",
            f"APPROVE {replacement}",
            stop=lambda: self.store.task(replacement)["state"] == "waiting",
        )
        self.assertTrue(self.pilot.run_once())  # Deliver the approval acknowledgment before the action.
        update = self.store.claim(action_slots=1)
        self.assertEqual(update["id"], replacement)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, notice))
        waiting = self.store.claim(action_slots=0, active_action_accounts=("owner",))
        self.assertEqual(waiting["id"], notice)
        original_receipt_time = self.store.task(original)["result"]["retrieved_at"]

        def verify_correction():
            self.assertEqual(self.store.task(notice)["stage"], "issuing")
            connector = self.pilot.connector("owner")
            if receipt_clock_tie:
                observed = datetime.fromisoformat(original_receipt_time).timestamp()
                connector.clock = lambda: observed
            with patch.object(self.pilot, "connector", return_value=connector):
                self.pilot._run_task(update)
            self.assertEqual(self.store.task(replacement)["state"], "verified")
            if receipt_clock_tie:
                self.assertEqual(
                    self.store.task(replacement)["result"]["retrieved_at"], original_receipt_time
                )

        worker, session = self.configured_status_transport(verify_correction)
        worker._run_task(waiting)
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        retired = self.store.task(notice)
        self.assertEqual((retired["state"], retired["error"]), ("cancelled", "status-no-longer-current"))
        before = len(self.payloads)
        drain()
        replies = self.payloads[before:]
        self.assertTrue(replies)
        self.assertIn("Sat, Dec 5, 2026", "".join(part["text"] for part in replies))
        for part in replies:
            saved = self.store.task(part["tag"])
            self.assertEqual((saved["parent"], saved["state"]), (replacement, "delivered"))
        self.assertEqual(self.store.task(original)["state"], "verified")
        self.assertEqual((calendar.create_count, calendar.patch_count, len(calendar.events)), (1, 1, 1))
        [event] = calendar.events.values()
        self.assertEqual(event["start"]["dateTime"], "2026-12-05T15:00:00-06:00")

    def test_calendar_notice_keeps_its_date_when_a_same_named_event_changes(self):
        calendar, original, notice, replacement, text, drain = self.calendar_notice_correction_fixture(
            independent=True, other_event=True
        )
        text(
            "calendar-notice-approve-other-event",
            f"APPROVE {replacement}",
            stop=lambda: self.store.task(replacement)["state"] == "verified",
        )
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, notice))
        before = len(self.payloads)
        drain()
        replies = self.payloads[before:]
        grouped = {action: [] for action in (original, replacement)}
        for payload in replies:
            part = self.store.task(payload["tag"])
            self.assertEqual(part["state"], "delivered")
            grouped[part["parent"]].append(payload["text"])
        self.assertIn("Fri, Dec 4, 2026", "".join(grouped[original]))
        self.assertIn("Sat, Dec 5, 2026", "".join(grouped[replacement]))
        self.assertEqual((calendar.create_count, calendar.patch_count, len(calendar.events)), (1, 1, 2))

    def test_calendar_notice_uses_last_verified_date_while_later_correction_is_pending(self):
        calendar, _, notice, replacement, text, drain = self.calendar_notice_correction_fixture()
        text(
            "calendar-notice-approve-correction",
            f"APPROVE {replacement}",
            stop=lambda: self.store.task(replacement)["state"] == "verified",
        )
        current_notice = identity("owner", "sms", replacement + ":reply:0")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now + 900, current_notice))
        further = text(
            "calendar-notice-further-draft",
            f"REVISE {replacement}: Monday December 7, 2026, same time.",
        )["result"]["action"]
        self.assertEqual(self.store.task(further)["state"], "proposed")
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id IN (?,?)", (self.now, notice, current_notice))
        before = len(self.payloads)
        calls = list(calendar.calls)
        drain()
        replies = self.payloads[before:]
        self.assertEqual(replies[0]["tag"], current_notice)
        self.assertIn("Sat, Dec 5, 2026", "".join(part["text"] for part in replies))
        self.assertEqual({self.store.task(part["tag"])["parent"] for part in replies}, {replacement})
        self.assertEqual(self.store.task(notice)["state"], "cancelled")
        self.assertEqual(self.store.task(further)["state"], "proposed")
        self.assertEqual(calendar.calls, calls)
        self.assertEqual((calendar.create_count, calendar.patch_count, len(calendar.events)), (1, 1, 1))

    def test_calendar_notice_keeps_issued_prefix_and_retires_old_suffix_after_correction(self):
        calendar, original, notice, replacement, text, drain = self.calendar_notice_correction_fixture()
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, notice))
            suffix = db.execute("SELECT id FROM tasks WHERE sms_previous=?", (notice,)).fetchone()[0]
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now + 1200, suffix))
        self.assertTrue(self.pilot.run_once())
        prefix = self.store.task(notice)
        self.assertEqual(prefix["state"], "submitted")
        self.assertEqual(self.payloads[-1]["tag"], notice)
        text(
            "calendar-notice-approve-correction",
            f"APPROVE {replacement}",
            stop=lambda: self.store.task(replacement)["state"] == "verified",
        )
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, suffix))
        before = len(self.payloads)
        drain()
        replies = self.payloads[before:]
        self.assertIn("Sat, Dec 5, 2026", "".join(part["text"] for part in replies))
        self.assertEqual({self.store.task(part["tag"])["parent"] for part in replies}, {replacement})
        remaining = self.store.task(suffix)
        self.assertEqual((remaining["state"], remaining["error"]), ("cancelled", "status-no-longer-current"))
        callback = self.terminal(notice, prefix["result"]["external_id"])
        self.assertEqual(self.post([callback, callback]), "200 OK")
        self.assertEqual(self.store.task(notice)["state"], "delivered")
        self.assertEqual(self.store.task(original)["state"], "verified")
        self.assertEqual((calendar.create_count, calendar.patch_count, len(calendar.events)), (1, 1, 1))

    def test_configured_status_retires_only_unsent_suffix_if_receipt_changes_during_oauth(self):
        target, original = self.status_batch()
        self.assertTrue(self.pilot.run_once())
        (first,) = self.payloads
        self.assertEqual(first["tag"], original[0])
        with self.store.db() as db:
            count = db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0]

        def remove_receipt():
            with self.store.db() as db:
                db.execute("UPDATE tasks SET result=NULL,state='uncertain' WHERE id=?", (target,))

        pilot, session = self.configured_status_transport(remove_receipt)
        self.assertTrue(pilot.run_once())
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertFalse(pilot.run_once())
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM usage WHERE provider='bandwidth-attempt'").fetchone()[0],
                count,
            )
        self.assertTrue(
            all(self.store.task(item)["error"] == "status-no-longer-current" for item in original[1:])
        )
        self.assertEqual(self.post([self.terminal(original[1], receipt="configured-1")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(original[0], receipt="message1")]), "200 OK")
        self.assertEqual(self.store.task(original[0])["state"], "delivered")

    def test_status_tracks_protected_multipart_review_delivery_without_starting_work(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        self.payloads.clear()
        self.store.set_preferences(
            "owner",
            {"communication": {"wording_profile": "robotic", "channel_profiles": {"voice": "butler"}}},
        )
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "Private " * 32}
        action = self.store.propose_from_channel(
            "owner", "voice-multipart-status", "gmail.send", arguments, current=lambda: True
        )
        while self.pilot.run_once():
            self.now += 11
        parts = [message["tag"] for message in self.payloads]
        self.assertGreaterEqual(len(parts), 2)
        self.assertTrue(all(self.store.task(part)["sms_review_action"] == action for part in parts))
        initial = self.store.task(action)
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)

        def speak(text):
            return session.generate(text, *session.begin(text))

        def deliver(part):
            external_id = self.store.task(part)["result"]["external_id"]
            self.assertEqual(self.post([self.terminal(part, receipt=external_id)]), "200 OK")

        target = "STATUS " + action
        self.assertIn("I have not been able to confirm", speak(target)["text"])
        deliver(parts[0])
        self.assertEqual(self.post([self.event(target, "partial-review-status")]), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        saved = self.store.task(identity("owner", "conversation", "partial-review-status"))["result"]
        self.assertIn("Review delivery unconfirmed", saved["reply"])
        self.assertEqual(saved["presentation"]["work_status"]["review_delivery"], "unconfirmed")
        self.assertNotIn(arguments["to"], saved["reply"])
        self.assertIn("review delivery unconfirmed", speak("STATUS")["text"])
        self.assertFalse(self.store.approve("owner", action))

        self.assertEqual(self.post([self.event(target, "queued-review-status")]), "200 OK")
        self.assertTrue(self.pilot.run_once())
        pending_status = identity("owner", "conversation", "queued-review-status")
        old = self.store.task(identity("owner", "sms", pending_status + ":reply:0"))
        self.assertIn("Review delivery unconfirmed", old["args"]["body"])
        send_count = len(self.payloads)
        for part in parts[1:]:
            deliver(part)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(old["id"])["error"], "status-replaced")
        self.assertEqual(len(self.payloads), send_count)
        while self.pilot.run_once():
            self.now += 11
        replacement = " ".join(message["text"] for message in self.payloads[send_count:])
        self.assertIn("waiting for exact approval", replacement)
        self.assertNotIn("Review delivery unconfirmed", replacement)
        confirmed = speak(target)
        self.assertIn("waiting for exact approval", confirmed["text"])
        self.assertEqual(confirmed["timing"]["work_status"]["review_delivery"], "delivered")
        self.assertEqual(self.store.task(action), initial)
        self.assertEqual([message["tag"] for message in self.payloads[: len(parts)]], parts)
        self.assertTrue(all(message["tag"] not in parts for message in self.payloads[len(parts) :]))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)

    def test_expired_review_retires_unsent_parts_while_preserving_first_receipt(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        self.payloads.clear()
        self.store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:00"})
        action = self.store.propose_from_channel(
            "owner",
            "short-lived-review",
            "gmail.send",
            {"to": "exact@example.test", "subject": "Fixture", "body": "Private " * 32},
            current=lambda: True,
        )
        self.store.set_preferences("owner", {"quiet_start": None, "quiet_end": None})
        deadline = self.store.task(action)["expires"]
        with self.store.db() as db:
            parts = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM tasks WHERE sms_review_action=? ORDER BY rowid", (action,)
                )
            ]
        self.assertGreaterEqual(len(parts), 2)
        self.assertTrue(all(self.store.task(part)["expires"] == deadline for part in parts))
        self.now = deadline - 1
        self.assertTrue(self.pilot.run_once())
        first = self.store.task(parts[0])
        self.assertEqual(first["state"], "submitted")
        self.now = deadline
        self.assertFalse(self.pilot.run_once())
        self.assertEqual([message["tag"] for message in self.payloads], parts[:1])
        for part in parts[1:]:
            saved = self.store.task(part)
            self.assertEqual((saved["state"], saved["error"], saved["attempts"]), ("failed", "expired", 0))
        event = self.terminal(parts[0], receipt=first["result"]["external_id"])
        self.assertEqual(self.post([event]), "200 OK")
        self.assertEqual(self.store.task(parts[0])["state"], "delivered")
        self.assertFalse(self.store.approve("owner", action))
        self.assertFalse(self.pilot.run_once())

    def test_403_during_an_exact_review_cannot_reconcile_as_delivered(self):
        from imperium.pilot.local_voice import LocalVoiceSession

        config = self.bandwidth_check_config()
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        arguments = {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"}
        action = self.store.propose_from_channel(
            "owner", "voice-review", "gmail.send", arguments, current=lambda: True
        )
        session = self.transport(403)
        response = session.responses[-1]
        response.headers["Content-Type"] = "application/json"
        response.raw = b'{"type":"forbidden","description":"Private rejection description"}'
        self.assertTrue(self.pilot.run_once())
        operation = session.calls[1][1]["json"]["tag"]
        rejected = self.store.task(operation)
        self.assertEqual(rejected["sms_review_action"], action)
        self.assertEqual((rejected["state"], rejected["error"]), ("failed", "bandwidth-rejected"))

        self.assertEqual(self.post([self.terminal(operation)]), "403 Forbidden")
        self.assertEqual(self.store.task(operation), rejected)
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)  # One token request and one send attempt.
        with self.store.db() as db:
            details = db.execute(
                "SELECT detail FROM activity WHERE task_id=? AND event='provider-boundary' ORDER BY id",
                (operation,),
            ).fetchall()
        self.assertEqual(
            [json.loads(row[0]) for row in details],
            [
                {
                    "provider": "bandwidth",
                    "phase": "http-response",
                    "attempt": 1,
                    "status": 403,
                    "correlations": {"x-request-id": "fixture-request-1"},
                },
                {
                    "provider": "bandwidth",
                    "phase": "submission-error-type",
                    "attempt": 1,
                    "status": 403,
                    "error_type": "forbidden",
                },
            ],
        )
        command = [
            "--config",
            str(config),
            "bandwidth-sms-check",
            "owner",
            "--outbound-task",
            operation,
            "--journal-only",
        ]

        def journal():
            before = self.path.read_bytes()
            with (
                patch("imperium.pilot.bandwidth.BandwidthClient") as client,
                redirect_stdout(StringIO()) as out,
            ):
                self.assertEqual(main(command), 0)
                client.assert_not_called()
            self.assertNotIn("Private rejection description", out.getvalue())
            self.assertEqual(self.path.read_bytes(), before)
            return json.loads(out.getvalue())

        report = journal()
        self.assertEqual(report["submission"]["provider_error_type"], "forbidden")
        self.assertEqual(report["submission"]["correlations"], {"x-request-id": "fixture-request-1"})
        self.assertIsNone(report["provider_message_id"])
        self.assertIsNone(report["callback"])
        self.assertFalse(report["handset_verified"])

        recorded_type = json.loads(details[1][0])
        with self.store.db() as db:
            db.executemany(
                "INSERT INTO activity(account_id,task_id,event,detail,created) "
                "VALUES('owner',?,'provider-boundary',?,?)",
                [
                    (operation, encode(recorded_type | {"attempt": 2}), self.now),
                    (
                        operation,
                        encode(recorded_type | {"status": 401, "error_type": "unauthorized"}),
                        self.now,
                    ),
                ],
            )
        self.assertEqual(journal(), report)
        self.store.record_sms_boundary("owner", operation, recorded_type | {"error_type": "unknown"})
        self.assertEqual(
            journal()["submission"],
            {key: value for key, value in report["submission"].items() if key != "provider_error_type"},
        )
        session_voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session_voice.close)
        question = "STATUS " + action
        status = session_voice.generate(question, *session_voice.begin(question))
        self.assertIn("The full review didn't get through", status["text"])
        self.assertEqual(status["timing"]["work_status"]["review_delivery"], "failed")
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(len(session.calls), 2)

    def test_early_terminal_callback_cannot_override_403_or_unlock_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        action = self.store.propose_from_channel(
            "owner",
            "held-review",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"},
            current=lambda: True,
        )
        session = self.transport(403)
        post = session.post
        operations = []

        def post_with_callback(url, **kwargs):
            if "json" in kwargs:
                operation = kwargs["json"]["tag"]
                operations.append(operation)
                self.assertEqual(self.post([self.terminal(operation)]), "200 OK")
            return post(url, **kwargs)

        session.post = post_with_callback
        self.assertTrue(self.pilot.run_once())
        [operation] = operations
        self.assertEqual(self.store.task(operation)["state"], "failed")
        self.assertEqual(self.post([self.terminal(operation)]), "403 Forbidden")
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_early_terminal_with_different_id_cannot_override_accepted_response(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, "early-id")
        session = self.transport(202)
        post = session.post

        def post_with_callback(url, **kwargs):
            if "json" not in kwargs:
                return post(url, **kwargs)
            self.assertEqual(self.post([self.terminal(operation, "unrelated-id")]), "200 OK")
            payload = kwargs["json"]
            response = post(url, **kwargs)
            return self.accepted_response(response, payload, receipt="accepted-id")

        session.post = post_with_callback
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["result"]["external_id"]), ("submitted", "accepted-id"))
        self.assertIsNone(self.read_sms_trace(operation)["callback"])
        self.assertEqual(self.post([self.terminal(operation, "unrelated-id")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(operation, "accepted-id")]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")

    def test_early_terminal_does_not_authorize_delivery_or_retry_on_conflicting_429(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, "early-429")
        session = self.transport(429)
        post = session.post

        def post_with_callback(url, **kwargs):
            if "json" in kwargs:
                self.assertEqual(self.post([self.terminal(operation)]), "200 OK")
            return post(url, **kwargs)

        session.post = post_with_callback
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["error"]), ("uncertain", "bandwidth-conflicting-delivery"))
        self.now += 121
        self.assertEqual(self.post([self.terminal(operation)]), "403 Forbidden")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_recorded_response_controls_callback_reconciliation_after_worker_loss(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        for status, recovered_state, recovered_error, callback_http, final_state in (
            (402, "failed", "bandwidth-credit-exhausted", "403 Forbidden", "failed"),
            (403, "failed", "bandwidth-rejected", "403 Forbidden", "failed"),
            (500, "uncertain", "worker-interrupted", "200 OK", "delivered"),
        ):
            with self.subTest(status=status):
                operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, str(status))
                session = self.transport(status, interrupt=True)
                with self.assertRaises(SystemExit):
                    self.pilot.run_once()
                self.assertEqual(self.store.task(operation)["state"], "running")
                self.now += 121
                self.store = Store(self.path, clock=lambda: self.now)
                self.pilot.store = self.store
                self.assertIsNone(self.store.claim())
                recovered = self.store.task(operation)
                self.assertEqual((recovered["state"], recovered["error"]), (recovered_state, recovered_error))
                self.assertEqual(
                    self.post([self.terminal(operation, receipt=f"native-{status}")]), callback_http
                )
                self.assertEqual(self.store.task(operation)["state"], final_state)
                self.assertFalse(self.pilot.run_once())
                self.assertEqual(len(session.calls), 2)

    def test_held_terminal_recovery_requires_compatible_http_evidence(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        for case, records, expected in (
            ("lost-head", (), "uncertain"),
            ("rejected", ({"phase": "http-response", "status": 403},), "failed"),
            (
                "conflicting-responses",
                ({"phase": "http-response", "status": 403}, {"phase": "http-response", "status": 500}),
                "uncertain",
            ),
            ("accepted-head-only", ({"phase": "http-response", "status": 202},), "uncertain"),
            (
                "accepted-other-id",
                (
                    {"phase": "http-response", "status": 202},
                    {"phase": "response-object", "status": 202, "external_id": "other-id"},
                ),
                "uncertain",
            ),
            (
                "unvalidated-matching-id",
                (
                    {"phase": "http-response", "status": 202},
                    {"phase": "response-object", "status": 202, "external_id": "native-id"},
                ),
                "uncertain",
            ),
        ):
            with self.subTest(case=case):
                operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, case)
                task = self.store.claim()
                self.assertTrue(self.store.prepare_sms(task)["allowed"])
                callback = self.terminal(operation)
                self.assertEqual(self.post([callback]), "200 OK")
                for record in records:
                    self.store.record_sms_boundary("owner", operation, record)
                self.now += 121
                self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(self.store.claim())
                self.assertEqual(self.store.task(operation)["state"], expected)
                if case == "conflicting-responses":
                    self.assertEqual(self.post([callback]), "403 Forbidden")
                    self.assertEqual(self.store.task(operation)["state"], "uncertain")
                self.assertFalse(self.pilot.run_once())

    def test_definitive_bandwidth_response_after_erasure_fences_lease_clears_pending_job(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        for identifier, text, reply in (
            ("company-start", "Company on habitat", None),
            ("company-chat", "Can we talk?", "Private fixture note."),
        ):
            self.assertEqual(self.post([self.event(text, identifier)]), "200 OK")
            turn = self.store.claim()
            self.assertEqual(turn["args"]["text"], text)
            self.assertTrue(self.store.finish(turn, "verified", reply=reply))
        message = self.store.claim()
        session = self.transport(403)
        original = session.post
        receipts = {}

        def erase_before_response(url, **kwargs):
            if "json" in kwargs:
                receipts.update(erase_company(self.store, "owner", "habitat"))
            return original(url, **kwargs)

        session.post = erase_before_response
        self.pilot._run_task(message)
        self.assertEqual(receipts["unresolved_tasks"], [message["id"]])
        task = self.store.task(message["id"])
        self.assertEqual((task["state"], task["error"]), ("failed", "bandwidth-rejected"))
        self.assertEqual(self.post([self.terminal(message["id"])]), "403 Forbidden")
        complete = erase_company(self.store, "owner", None, resume_job=receipts["job_id"])
        self.assertTrue(complete["local_content_erased"])
        self.assertEqual(self.store.task(message["id"])["args"], {"content_erased": True})
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_invalid_202_body_keeps_matching_callbacks_from_unlocking_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        action = self.store.propose_from_channel(
            "owner",
            "unvalidated-review-response",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"},
            current=lambda: True,
        )
        session = self.transport(202)
        post = session.post

        def wrong_text_response(url, **kwargs):
            response = post(url, **kwargs)
            if "json" not in kwargs:
                return response
            payload = kwargs["json"]
            self.assertEqual(self.post([self.terminal(payload["tag"])]), "200 OK")
            return self.accepted_response(response, payload, text="The response contains different text.")

        session.post = wrong_text_response
        self.assertTrue(self.pilot.run_once())
        operation = session.calls[-1][1]["json"]["tag"]
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.assertIsNone(self.store.task(operation)["result"])
        self.assertEqual(self.post([self.terminal(operation)]), "403 Forbidden")
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

        config = self.bandwidth_check_config()
        command = ["--config", str(config), "bandwidth-sms-check", "owner", "--outbound-task", operation]
        original = self.path.read_bytes()
        with patch("imperium.pilot.bandwidth.BandwidthClient") as factory, redirect_stdout(StringIO()) as out:
            self.assertEqual(main(command + ["--journal-only"]), 0)
            factory.assert_not_called()
        journal = json.loads(out.getvalue())
        self.assertIsNone(journal["provider_message_id"])
        self.assertEqual(journal["unvalidated_response_message_id"], "native-id")
        self.assertEqual(journal["callback"]["stage"], "held")
        provider_row = {
            "messageId": "native-id",
            "accountId": "1234567",
            "sourceTn": self.adapter.number,
            "destinationTn": self.adapter.owner,
            "messageDirection": "OUTBOUND",
            "messageType": "sms",
            "messageStatus": "DELIVERED",
            "segmentCount": 1,
            "receiveTime": utc(self.now - 2),
            "text": "Untrusted private fixture text",
        }
        for changed, expected in (
            ({}, "matched-candidate-log"),
            ({"receiveTime": utc(self.now - 301)}, "candidate-log-time-unmatched"),
            ({"receiveTime": None}, "candidate-log-time-unmatched"),
            ({"destinationTn": self.adapter.number}, "log-unmatched"),
        ):
            with self.subTest(evidence=expected, changed=changed):
                log_session = Session(
                    [
                        token(),
                        Response(
                            200,
                            {
                                "messages": [provider_row | changed],
                                "totalCount": 1,
                                "pageInfo": {},
                            },
                        ),
                    ]
                )
                reader = BandwidthClient("1234567", "fixture-id", "fixture-secret", session=log_session)
                with (
                    patch.dict(os.environ, {"VANCE_TEST_ID": "test", "VANCE_TEST_SECRET": "fixture"}),
                    patch("imperium.pilot.bandwidth.BandwidthClient", return_value=reader),
                    redirect_stdout(StringIO()) as out,
                ):
                    self.assertEqual(main(command), 0)
                report = json.loads(out.getvalue())
                self.assertEqual(report["lookup_source"], "unvalidated-202-response")
                self.assertEqual(report["evidence"], expected)
                self.assertFalse(report["acceptance_verified"])
                self.assertFalse(report["handset_verified"])
                self.assertEqual(report["local_state"], "uncertain")
                self.assertEqual(report.get("provider_status"), "DELIVERED" if not changed else None)
                self.assertNotIn(provider_row["text"], out.getvalue())
                self.assertNotIn(self.adapter.owner, out.getvalue())
                [(_, query)] = log_session.reads
                self.assertEqual(query["params"], {"messageId": "native-id"})
                self.assertEqual(len(log_session.calls), 1)
                self.assertTrue(log_session.closed)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertIsNone(self.store.task(operation)["result"])
        self.assertFalse(self.store.approve("owner", action))

    def test_validated_acceptance_survives_an_exit_before_usage_accounting(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, "validated-before-accounting")
        session = self.transport(202)
        post = session.post

        def validated_response(url, **kwargs):
            response = post(url, **kwargs)
            if "json" not in kwargs:
                return response
            return self.accepted_response(response, kwargs["json"])

        session.post = validated_response
        with (
            patch.object(self.store, "record_usage", side_effect=SystemExit(23)),
            self.assertRaises(SystemExit),
        ):
            self.pilot.run_once()
        self.now += 121
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertFalse(self.pilot.run_once())
        task = self.store.task(operation)
        self.assertEqual(task["state"], "submitted")
        self.assertEqual(task["result"], {"external_id": "native-id", "delivery": "unknown"})
        expired = self.terminal(operation, "native-id", "message-failed") | {"errorCode": 9902}
        self.assertEqual(self.post([expired]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.assertEqual(self.post([self.terminal(operation, "other-id")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(operation)]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_validated_acceptance_recovers_after_exit_before_task_finish(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        for case, early_id, after_recovery in (
            ("no-callback", None, "submitted"),
            ("same-callback", "configured-1", "delivered"),
            ("matching-among-callbacks", "configured-1", "delivered"),
            ("expired-receipt", "configured-1", "uncertain"),
            ("other-callback", "wrong-id", "submitted"),
        ):
            with self.subTest(case=case):
                op = self.store.enqueue("owner", "sms", {"body": "Short test"}, case)
                pilot, session = self.configured_status_transport(lambda: None)
                original = session.post

                def post_with_callback(url, **kwargs):
                    if "json" in kwargs and early_id is not None:
                        event = (
                            self.terminal(op, early_id, "message-failed") | {"errorCode": 9902}
                            if case == "expired-receipt"
                            else self.terminal(op, early_id)
                        )
                        events = [event]
                        if case == "matching-among-callbacks":
                            events += [self.terminal(op, "wrong-id")]
                        self.assertEqual(self.post(events), "200 OK")
                    return original(url, **kwargs)

                session.post = post_with_callback
                with (
                    patch.object(self.store, "finish", side_effect=SystemExit(23)),
                    self.assertRaises(SystemExit),
                ):
                    pilot.run_once()
                self.assertEqual(self.store.task(op)["state"], "running")
                self.now += 121
                reopened = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(reopened.claim())
                recovered = reopened.task(op)
                self.assertEqual(recovered["state"], after_recovery)
                self.assertEqual(recovered["result"]["external_id"], "configured-1")
                if case == "expired-receipt":
                    trace = self.read_callback_trace(op)
                    self.assertEqual(
                        (trace["stage"], trace["delivery"], trace.get("provider_error_code")),
                        ("applied", "uncertain", 9902),
                    )
                self.assertEqual(self.post([self.terminal(op, "wrong-id")]), "403 Forbidden")
                self.assertEqual(self.post([self.terminal(op, "configured-1")]), "200 OK")
                self.assertEqual(reopened.task(op)["state"], "delivered")
                self.assertFalse(pilot.run_once())
                self.assertEqual(len(session.calls), 2)

    def test_validated_acceptance_after_lease_recovery_settles_held_callback(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        op = self.store.enqueue("owner", "sms", {"body": "Short test"}, "accepted-after-lease")
        pilot, session = self.configured_status_transport(lambda: None)
        original = session.post

        def recover_before_response(url, **kwargs):
            if "json" in kwargs:
                self.assertEqual(self.post([self.terminal(op, "configured-1")]), "200 OK")
                self.now += 121
                reopened = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(reopened.claim())
                self.assertEqual(reopened.task(op)["state"], "uncertain")
            return original(url, **kwargs)

        session.post = recover_before_response
        self.assertTrue(pilot.run_once())
        task = self.store.task(op)
        self.assertEqual(task["state"], "delivered")
        self.assertEqual(task["result"]["external_id"], "configured-1")
        self.assertEqual(self.post([self.terminal(op, "configured-1")]), "200 OK")
        self.assertEqual(self.store.task(op), task)
        self.assertFalse(pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_configured_invalid_acceptance_never_becomes_recovery_evidence(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        op = self.store.enqueue("owner", "sms", {"body": "Short test"}, "invalid-configured-acceptance")
        pilot, session = self.configured_status_transport(lambda: None)
        original = session.post

        def invalid_response(url, **kwargs):
            response = original(url, **kwargs)
            if "json" in kwargs:
                self.assertEqual(self.post([self.terminal(op, "configured-1")]), "200 OK")
                return self.accepted_response(
                    response, kwargs["json"], receipt="configured-1", text="Other text"
                )
            return response

        session.post = invalid_response
        with patch.object(self.store, "finish", side_effect=SystemExit(23)), self.assertRaises(SystemExit):
            pilot.run_once()
        self.now += 121
        reopened = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(reopened.claim())
        task = reopened.task(op)
        self.assertEqual(task["state"], "uncertain")
        self.assertIsNone(task["result"])
        self.assertEqual(self.post([self.terminal(op, "configured-1")]), "403 Forbidden")
        self.assertFalse(pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_previous_rate_limit_does_not_block_a_later_distinct_attempt(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        operation = self.store.enqueue("owner", "sms", {"body": "Short test"}, "retry-then-timeout")
        first = self.transport(429)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        self.now += 11
        worker, second = self.configured_status_transport(lambda: None)
        post = second.post

        def post_with_callback(url, **kwargs):
            response = post(url, **kwargs)
            if url == TOKEN_URL:
                return response
            self.assertEqual(self.post([self.terminal(operation)]), "200 OK")
            response.close()
            return Response(500, {})

        second.post = post_with_callback
        self.assertTrue(worker.run_once())
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertEqual((len(first.calls), len(second.calls)), (2, 2))

    def test_expired_delivery_receipt_blocks_review_until_late_matching_delivery(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "expiring-receipt-review",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"},
            current=lambda: True,
        )
        self.assertTrue(self.pilot.run_once())
        [first] = self.payloads
        operation = first["tag"]
        expired = self.terminal(operation, "message1", "message-failed") | {
            "errorCode": 9902,
            "description": "Private phone, address and reason",
        }
        self.assertEqual(self.post([expired]), "200 OK")
        saved = self.store.task(operation)
        self.assertEqual(saved["state"], "uncertain")
        self.assertEqual(saved["result"]["delivery"], "unknown")
        self.assertEqual(saved["result"]["external_id"], "message1")
        self.assertEqual(saved["result"]["bandwidth_error_code"], 9902)
        self.assertNotIn("Private phone", json.dumps(saved))
        trace = self.read_callback_trace(operation)
        self.assertEqual(
            (trace["stage"], trace["delivery"], trace.get("provider_error_code")),
            ("applied", "uncertain", 9902),
        )
        with self.store.db() as db:
            details = db.execute(
                "SELECT detail FROM activity WHERE task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.phase')='terminal-applied'",
                (operation,),
            ).fetchone()
            self.assertEqual(json.loads(details[0]).get("bandwidth_error_code"), 9902)
            # Simulate an older journal whose applied row did not carry the reason.
            db.execute(
                "UPDATE activity SET detail=json_remove(detail,'$.bandwidth_error_code') WHERE task_id=? "
                "AND event='provider-boundary' AND json_extract(detail,'$.phase')='terminal-applied'",
                (operation,),
            )
        self.assertEqual(self.read_callback_trace(operation), trace)
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.now += 121
        self.assertEqual(self.post([expired]), "200 OK")
        self.assertEqual(self.store.task(operation), saved)
        self.assertFalse(self.store.approve("owner", action))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.payloads, [first])
        self.assertEqual(self.post([self.terminal(operation, "wrong-id")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(operation, "message1")]), "200 OK")
        self.assertEqual(self.post([expired]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertEqual(self.store.task(operation)["result"]["bandwidth_error_code"], 9902)
        delivered = self.read_callback_trace(operation)
        self.assertEqual(delivered["delivery"], "delivered")
        self.assertNotIn("provider_error_code", delivered)
        while self.pilot.run_once():
            self.now += 11
        for index, payload in enumerate(self.payloads[1:], start=2):
            self.assertEqual(self.post([self.terminal(payload["tag"], f"message{index}")]), "200 OK")
        self.assertTrue(self.store.approve("owner", action))
        self.assertEqual(sum(payload["tag"] == operation for payload in self.payloads), 1)

    def test_held_receipt_expiry_yields_to_stronger_evidence_for_same_id(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        expired = self.terminal(task["id"], "native-id", "message-failed") | {"errorCode": 9902}
        self.assertEqual(self.post([expired]), "200 OK")
        self.assertEqual(self.post([self.terminal(task["id"], "different-id")]), "403 Forbidden")
        self.assertEqual(self.post([self.terminal(task["id"], "native-id")]), "200 OK")
        self.assertEqual(self.post([expired]), "200 OK")
        self.assertEqual(self.store.task(task["id"])["state"], "running")
        self.assertTrue(self.store.finish(task, "submitted", result={"external_id": "native-id"}))
        self.assertEqual(self.store.task(task["id"])["state"], "delivered")

    def test_delivery_days_later_does_not_reopen_expired_action_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            pass
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "days-late-review",
            "gmail.send",
            {"to": "recipient@example.test", "subject": "Exact review", "body": "Reviewed body"},
            current=lambda: True,
        )
        while self.pilot.run_once():
            self.now += 11
        first, *rest = self.payloads
        operation = first["tag"]
        for index, payload in enumerate(rest, start=2):
            self.assertEqual(self.post([self.terminal(payload["tag"], f"message{index}")]), "200 OK")
        expired = self.terminal(operation, "message1", "message-failed") | {"errorCode": 9902}
        self.assertEqual(self.post([expired]), "200 OK")
        self.now += 73 * 3600
        self.assertEqual(self.post([self.terminal(operation, "message1")]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertFalse(self.store.approve("owner", action))
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.task(action)["error"], "expired")

    def test_definite_failure_retains_only_a_sanitized_provider_code(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        callback = self.terminal(task["id"], "native-id", "message-failed") | {
            "errorCode": 4404,
            "description": "Private phone, address and reason",
        }
        self.assertEqual(self.post([callback]), "200 OK")
        held = self.read_callback_trace(task["id"])
        self.assertEqual(
            (held["stage"], held["delivery"], held.get("provider_error_code")),
            ("held", "undelivered", 4404),
        )
        self.assertTrue(self.store.finish(task, "submitted", result={"external_id": "native-id"}))
        failed = self.store.task(task["id"])
        self.assertEqual((failed["state"], failed["result"]["bandwidth_error_code"]), ("undelivered", 4404))
        self.assertNotIn("Private phone", json.dumps(failed))
        with self.store.db() as db:
            records = db.execute("SELECT detail FROM activity WHERE task_id=?", (task["id"],)).fetchall()
        self.assertNotIn("Private phone", json.dumps([row[0] for row in records]))
        applied = self.read_callback_trace(task["id"])
        self.assertEqual(applied, held | {"stage": "applied"})
        self.assertEqual(self.post([self.terminal(task["id"], "native-id")]), "403 Forbidden")

    def test_concurrent_conflicting_callbacks_keep_one_terminal_receipt(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        events = (
            self.terminal(task["id"], "native-delivered"),
            self.terminal(task["id"], "native-failed", "message-failed"),
        )
        writer_waits = Queue()
        connect = self.store.db

        @contextmanager
        def traced_db():
            with connect() as db:

                def trace(sql):
                    if sql.startswith(("BEGIN IMMEDIATE", "UPDATE tasks SET state=")):
                        writer_waits.put(None)

                db.set_trace_callback(trace)
                yield db

        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(self.store, "db", traced_db):
            with connect() as writer:
                writer.execute("BEGIN IMMEDIATE")
                requests = [pool.submit(self.post, [event]) for event in events]
                for _ in requests:
                    writer_waits.get(timeout=5)
            replies = [request.result(timeout=5) for request in requests]

        self.assertCountEqual(replies, ["200 OK", "403 Forbidden"])
        accepted = events[replies.index("200 OK")]
        state = "delivered" if accepted["type"] == "message-delivered" else "undelivered"
        native_id = accepted["message"]["id"]
        self.assertEqual(self.store.task(task["id"])["state"], "running")
        self.assertTrue(self.store.finish(task, "submitted", result={"external_id": native_id}))
        result = self.store.task(task["id"])
        self.assertEqual((result["state"], result["result"]["external_id"]), (state, native_id))
        self.now += 1
        self.assertEqual(self.post([accepted]), "200 OK")
        self.assertEqual(self.store.task(task["id"]), result)

    def test_configured_zero_allowance_never_calls_provider(self):
        config = {
            "public_base_url": "https://test.invalid",
            "limits": {"sms_per_24h": 0},
            "bandwidth": {
                "owner": {
                    "account_id": "1234567",
                    "application_id": self.adapter.application,
                    "client_id_env": "VANCE_TEST_ID",
                    "client_secret_env": "VANCE_TEST_SECRET",
                    "callback_username_env": "VANCE_TEST_USER",
                    "callback_password_env": "VANCE_TEST_PASSWORD",
                }
            },
        }
        calls = []
        fake = SimpleNamespace(send=lambda payload: calls.append(payload), close=lambda: None)
        environment = {
            "VANCE_TEST_ID": "test-id",
            "VANCE_TEST_SECRET": "test-secret",
            "VANCE_TEST_USER": "test-user",
            "VANCE_TEST_PASSWORD": "x" * 40,
        }
        adapters = Adapters(self.store, config)
        with (
            patch.dict(os.environ, environment),
            patch("imperium.pilot.bandwidth.BandwidthClient", return_value=fake),
        ):
            adapter = adapters("owner")
            with self.assertRaisesRegex(ProviderError, "sms-usage-limit"):
                adapter.submit(
                    account="1234567",
                    sender="+13125550102",
                    recipient="+13125550101",
                    body="test",
                    operation="a" * 32,
                )
        adapters.close()
        self.assertEqual(calls, [])

    def test_configured_dispatch_rechecks_google_after_bandwidth_oauth(self):
        config = {
            "state_directory": str(self.path.parent),
            "google": {"encryption_key_env": "VANCE_TEST_GOOGLE_KEY"},
            "public_base_url": "https://test.invalid",
            "limits": {"sms_per_24h": 3},
            "bandwidth": {
                "owner": {
                    "account_id": "1234567",
                    "application_id": self.adapter.application,
                    "client_id_env": "VANCE_TEST_ID",
                    "client_secret_env": "VANCE_TEST_SECRET",
                    "callback_username_env": "VANCE_TEST_USER",
                    "callback_password_env": "VANCE_TEST_PASSWORD",
                }
            },
        }
        key = Fernet.generate_key()
        tokens = EncryptedTokenStore(self.path.parent / "google", key)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        body = "Private fixture calendar result"
        operation = self.store.enqueue("owner", "sms", {"body": body}, "during-oauth")
        epoch = self.store.account("owner")["epoch"]
        fixture = self

        class RevokeAfterOAuth(Session):
            def mount(self, *_):
                pass

            def post(self, url, **kwargs):
                response = super().post(url, **kwargs)
                if len(self.calls) == 1:
                    fixture.assertTrue(tokens.revoke("owner"))
                    fixture.assertEqual(fixture.store.account("owner")["epoch"], epoch)
                return response

        session = RevokeAfterOAuth([token(), Response(403, {})])
        environment = {
            "VANCE_TEST_ID": "test-id",
            "VANCE_TEST_SECRET": "test-secret",
            "VANCE_TEST_USER": "test-user",
            "VANCE_TEST_PASSWORD": "x" * 40,
            "VANCE_TEST_GOOGLE_KEY": key.decode("ascii"),
        }
        with (
            patch.dict(os.environ, environment),
            patch("imperium.pilot.bandwidth.requests.Session", return_value=session),
        ):
            pilot = build(config, with_reasoning=False)
            pilot.store.clock = self.store.clock
            self.addCleanup(pilot.sms_adapter.close)
            self.assertTrue(pilot.run_once())
        self.assertEqual(len(session.calls), 1)
        self.assertNotIn("json", session.calls[0][1])
        reply = self.store.task(operation)
        self.assertEqual(reply["state"], "cancelled")
        self.assertEqual(reply["error"], "google-disconnected")
        self.assertFalse(pilot.run_once())

        # Keep the disconnected account usable for genuinely new local work.
        fresh_body = "The local workshop starts soon."
        fresh = self.store.enqueue("owner", "sms", {"body": fresh_body}, "after-cleanup")
        session.responses[:] = [
            Response(
                202,
                {
                    "id": "fresh-native-id",
                    "owner": "+13125550102",
                    "from": "+13125550102",
                    "to": ["+13125550101"],
                    "tag": fresh,
                    "direction": "out",
                    "applicationId": self.adapter.application,
                    "segmentCount": 1,
                    "text": TRIAL_PREFIX + fresh_body,
                },
            )
        ]
        self.assertTrue(pilot.run_once())
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(session.calls[1][1]["json"]["text"], fresh_body)
        self.assertEqual(self.store.task(fresh)["state"], "submitted")
        self.assertEqual(self.store.task(fresh)["result"]["external_id"], "fresh-native-id")
        self.assertFalse(pilot.run_once())

    def bandwidth_check_config(self):
        directory = self.path.parent
        config = directory / "bandwidth-check.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "state_directory": str(directory),
                    "bandwidth": {
                        "owner": {
                            "account_id": "1234567",
                            "application_id": self.adapter.application,
                            "client_id_env": "VANCE_TEST_ID",
                            "client_secret_env": "VANCE_TEST_SECRET",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return config

    def read_callback_trace(self, operation):
        return self.read_sms_trace(operation)["callback"]

    def read_sms_trace(self, operation):
        config = self.bandwidth_check_config()
        original = self.path.read_bytes()
        command = [
            "--config",
            str(config),
            "bandwidth-sms-check",
            "owner",
            "--outbound-task",
            operation,
            "--journal-only",
        ]
        with (
            patch("imperium.pilot.bandwidth.BandwidthClient") as client,
            patch("imperium.pilot.cli.Store") as store,
            redirect_stdout(StringIO()) as stdout,
        ):
            self.assertEqual(main(command), 0)
            client.assert_not_called()
            store.assert_not_called()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertNotIn("Private phone", stdout.getvalue())
        return json.loads(stdout.getvalue())

    def test_sms_metadata_check_uses_bound_ids_and_cannot_unlock_review(self):
        config = self.bandwidth_check_config()
        self.store.set_provisioned("owner", verified=False)
        challenge = self.store.begin_number_verification("owner")
        self.assertEqual(self.post([self.event(challenge, "inbound-proof")]), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "read-log-review",
            "gmail.send",
            {"to": "fixture@example.test", "subject": "Exact", "body": "Private exact message"},
            current=lambda: True,
        )
        while self.pilot.run_once():
            self.now += 11
        task = self.payloads[0]["tag"]
        before = self.store.task(task)
        call_id = before["result"]["external_id"]
        original = self.path.read_bytes()
        inbound_response = Response(200, {"messages": [], "totalCount": 0, "pageInfo": {}})
        outbound_response = Response(
            200,
            {
                "messages": [
                    {
                        "messageId": call_id,
                        "accountId": "1234567",
                        "sourceTn": self.adapter.number,
                        "destinationTn": self.adapter.owner,
                        "messageDirection": "OUTBOUND",
                        "messageType": "sms",
                        "messageStatus": "DELIVERED",
                        "segmentCount": 1,
                    }
                ],
                "totalCount": 1,
                "pageInfo": {},
            },
        )
        inbound_session, outbound_session = (
            Session([token(), inbound_response]),
            Session([token(), outbound_response]),
        )
        clients = [
            BandwidthClient("1234567", "test", "secret", session=session)
            for session in (inbound_session, outbound_session)
        ]
        with (
            patch.dict(os.environ, {"VANCE_TEST_ID": "test-id", "VANCE_TEST_SECRET": "test-secret"}),
            patch("imperium.pilot.cli.Store") as store,
            patch("imperium.pilot.bandwidth.BandwidthClient", side_effect=clients) as client,
            redirect_stderr(StringIO()),
        ):
            args = ["--config", str(config), "bandwidth-sms-check", "owner"]
            for options, expected in (
                (["--verified-inbound"], "log-empty"),
                (["--outbound-task", task], "matched-provider-log"),
            ):
                with redirect_stdout(StringIO()) as stdout:
                    self.assertEqual(main(args + options), 0)
                report = json.loads(stdout.getvalue())
                self.assertEqual(report["evidence"], expected)
                self.assertFalse(report["handset_verified"])
            self.assertEqual(main(args + ["--outbound-task", action]), 2)
            self.assertEqual(client.call_count, 2)
            store.assert_not_called()
        self.assertEqual(inbound_session.reads[0][1]["params"], {"messageId": "inbound-proof"})
        self.assertEqual(outbound_session.reads[0][1]["params"], {"messageId": call_id})
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.store.task(task), before)
        self.assertFalse(self.store.approve("owner", action))
        for payload in self.payloads:
            current = self.store.task(payload["tag"])
            self.assertEqual(
                self.post([self.terminal(current["id"], receipt=current["result"]["external_id"])]), "200 OK"
            )
        self.assertTrue(self.store.approve("owner", action))

    def test_sms_check_reads_legacy_probe_without_loading_or_writing_pilot_state(self):
        config = self.bandwidth_check_config()
        journal = config.with_name("private-probe.json")
        saved = {
            "stage": "uncertain",
            "delivery": "unknown",
            "at": "2025-10-12T10:00:00.123987-05:00",
            "operation": "a" * 32,
            "body": "private original text",
        }
        journal.write_text(json.dumps(saved), encoding="utf-8")
        wrong_journal = journal.with_name("wrong-probe.json")
        wrong_journal.write_text(json.dumps(saved | {"delivery": "delivered"}), encoding="utf-8")
        original = (self.path.read_bytes(), config.read_bytes(), journal.read_bytes())
        session = Session([token(), Response(200, {"messages": [], "totalCount": 0, "pageInfo": {}})])
        reader = BandwidthClient("1234567", "test", "secret", session=session)
        args = ["--config", str(config), "bandwidth-sms-check", "owner"]
        with (
            patch.dict(os.environ, {"VANCE_TEST_ID": "test-id", "VANCE_TEST_SECRET": "test-secret"}),
            patch("imperium.pilot.cli.Store") as store,
            patch("imperium.pilot.bandwidth.BandwidthClient", return_value=reader) as client,
            redirect_stderr(StringIO()),
        ):
            self.assertEqual(main(args + ["--probe-journal", str(wrong_journal)]), 2)
            self.assertEqual(main(args + ["--probe-journal", str(journal), "--journal-only"]), 2)
            client.assert_not_called()
            with redirect_stdout(StringIO()) as stdout:
                self.assertEqual(main(args + ["--probe-journal", str(journal)]), 0)
            client.assert_called_once()
            store.assert_not_called()
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["evidence"], "log-empty")
        self.assertEqual(report["local_state"], "uncertain")
        self.assertFalse(report["acceptance_verified"])
        self.assertFalse(report["handset_verified"])
        self.assertNotIn(saved["operation"], stdout.getvalue())
        self.assertNotIn(saved["body"], stdout.getvalue())
        self.assertEqual((self.path.read_bytes(), config.read_bytes(), journal.read_bytes()), original)

    def test_sms_check_keeps_local_403_without_querying_an_unidentified_message(self):
        config = self.bandwidth_check_config()
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        self.transport(403)
        task = self.store.claim()
        self.pilot._run_task(task)
        # Older disabled pilots have the HTTP boundary journal without this optional table.
        with self.store.db() as db:
            db.execute("DROP TABLE privacy_items")
            db.execute(
                "UPDATE activity SET detail=json_remove(detail,'$.attempt') WHERE task_id=? AND event='provider-boundary'",
                (task["id"],),
            )
        original = self.path.read_bytes()
        with (
            patch("imperium.pilot.bandwidth.BandwidthClient") as client,
            redirect_stdout(StringIO()) as stdout,
        ):
            self.assertEqual(
                main(
                    ["--config", str(config), "bandwidth-sms-check", "owner", "--outbound-task", task["id"]]
                ),
                0,
            )
        client.assert_not_called()
        self.assertEqual(
            json.loads(stdout.getvalue()),
            {
                "evidence": "no-saved-message-id",
                "local_state": "failed",
                "submission_http_status": 403,
                "handset_verified": False,
            },
        )
        self.assertEqual(self.path.read_bytes(), original)
        with (
            patch("imperium.pilot.bandwidth.BandwidthClient") as client,
            redirect_stdout(StringIO()) as stdout,
        ):
            self.assertEqual(
                main(
                    [
                        "--config",
                        str(config),
                        "bandwidth-sms-check",
                        "owner",
                        "--outbound-task",
                        task["id"],
                        "--journal-only",
                    ]
                ),
                0,
            )
            client.assert_not_called()
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["submission"]["http_status"], 403)
        self.assertNotIn("provider_error_type", report["submission"])
        self.assertEqual(report["submission"]["correlations"], {"x-request-id": "fixture-request-1"})
        self.assertIsNone(report["provider_message_id"])
        self.assertIsNone(report["callback"])
        self.assertFalse(report["handset_verified"])
        self.assertEqual(self.path.read_bytes(), original)

    def test_sms_metadata_skips_an_ambiguous_or_conflicting_response_candidate(self):
        config = self.bandwidth_check_config()
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        candidate = {"phase": "response-object", "status": 202, "segments": 1, "external_id": "candidate"}
        for scenario, responses, held in (
            ("multiple-ids", (candidate, candidate | {"external_id": "second"}), None),
            ("conflicting-callback", (candidate,), "different-id"),
            ("wrong-segments", (candidate | {"segments": 2},), None),
        ):
            with self.subTest(scenario=scenario):
                operation = self.store.enqueue("owner", "sms", {"body": "Private fixture"}, scenario)
                task = self.store.claim()
                self.assertTrue(self.store.prepare_sms(task)["allowed"])
                if held is not None:
                    self.assertEqual(self.post([self.terminal(operation, held)]), "200 OK")
                self.store.record_sms_boundary("owner", operation, {"phase": "http-response", "status": 202})
                for response in responses:
                    self.store.record_sms_boundary("owner", operation, response)
                self.store.finish(task, "uncertain")
                self.now += 11
                command = [
                    "--config",
                    str(config),
                    "bandwidth-sms-check",
                    "owner",
                    "--outbound-task",
                    operation,
                ]
                with patch("imperium.pilot.bandwidth.BandwidthClient") as client:
                    with redirect_stdout(StringIO()) as out:
                        self.assertEqual(main(command + ["--journal-only"]), 0)
                    self.assertNotIn("unvalidated_response_message_id", json.loads(out.getvalue()))
                    with redirect_stdout(StringIO()) as out:
                        self.assertEqual(main(command), 0)
                    self.assertEqual(json.loads(out.getvalue())["evidence"], "no-saved-message-id")
                    client.assert_not_called()

    def test_local_sms_journal_distinguishes_early_callback_from_submission_and_handset(self):
        config = self.bandwidth_check_config()
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        operation = self.store.enqueue("owner", "sms", {"body": "Private draft fixture"}, "journal-reply")
        self.payloads.clear()
        session = self.transport(202)
        post = session.post
        command = [
            "--config",
            str(config),
            "bandwidth-sms-check",
            "owner",
            "--outbound-task",
            operation,
            "--journal-only",
        ]

        def journal():
            with (
                patch("imperium.pilot.bandwidth.BandwidthClient") as client,
                patch("imperium.pilot.cli.Store") as store,
                redirect_stdout(StringIO()) as stdout,
            ):
                self.assertEqual(main(command), 0)
                client.assert_not_called()
                store.assert_not_called()
            result = json.loads(stdout.getvalue())
            self.assertFalse(result["handset_verified"])
            self.assertNotIn("Private draft fixture", stdout.getvalue())
            return result

        def post_with_callback(url, **kwargs):
            if "json" in kwargs:
                handoff = self.terminal(operation, "message1", "message-sent") | {"time": utc(self.now - 1)}
                self.assertEqual(
                    self.post([self.terminal(operation, "different-id", "message-sent")]), "200 OK"
                )
                self.assertEqual(self.post([handoff, handoff]), "200 OK")
                self.assertEqual(self.post([self.terminal(operation, "message1")]), "200 OK")
                held = journal()
                self.assertEqual(held["local_state"], "running")
                self.assertEqual(held["callback"]["stage"], "held")
                self.assertIsNone(held["submission"])
                self.assertIsNone(held["provider_message_id"])
                self.assertNotIn("transport_handoff", held)
                return self.accepted_response(post(url, **kwargs), kwargs["json"], receipt="message1")
            return post(url, **kwargs)

        session.post = post_with_callback
        self.assertTrue(self.pilot.run_once())
        before = self.store.task(operation)
        self.assertEqual((before["state"], before["result"]["external_id"]), ("delivered", "message1"))
        # A retired HTTP response and a disallowed stored field cannot masquerade
        # as the current attempt's correlation.
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) "
                "VALUES('owner',?,'provider-boundary',?,?)",
                (
                    operation,
                    encode({"provider": "bandwidth", "phase": "http-response", "attempt": 0, "status": 429}),
                    self.now,
                ),
            )
            db.execute(
                "UPDATE activity SET detail=json_set(detail,'$.correlations.authorization','secret-fixture') "
                "WHERE account_id='owner' AND task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.phase')='http-response'",
                (operation,),
            )
        original = self.path.read_bytes()
        summary = journal()
        self.assertEqual(summary["evidence"], "local-sms-journal")
        self.assertEqual(summary["attempt"], 1)
        self.assertEqual(summary["submission"]["http_status"], 202)
        self.assertEqual(summary["submission"]["correlations"], {"x-request-id": "fixture-request-1"})
        self.assertEqual(summary["provider_message_id"], "message1")
        self.assertEqual(summary["callback"]["stage"], "applied")
        self.assertEqual(
            summary.get("transport_handoff"),
            {"recorded_at": utc(self.now), "provider_occurred_at": utc(self.now - 1)},
        )
        self.assertEqual(summary["callback"]["delivery"], "delivered")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.store.task(operation), before)
        self.assertEqual(self.post([self.terminal(operation, "message1")]), "200 OK")
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='provider-boundary' "
                    "AND json_extract(detail,'$.phase')='terminal-applied'",
                    (operation,),
                ).fetchone()[0],
                1,
            )
        self.assertEqual(journal(), summary)

    def test_bandwidth_transport_handoff_keeps_exact_review_proposed(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        self.payloads.clear()
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "handoff-review",
            "gmail.send",
            {
                "to": "fixture@example.test",
                "subject": "Exact review",
                "body": "Reviewed text for this exact proposal. " * 7,
            },
            current=lambda: True,
        )
        while self.pilot.run_once():
            self.now += 11
        first, *others = self.payloads
        self.assertTrue(others)
        operation = first["tag"]
        expected = self.store.task(operation)
        sent = self.terminal(operation, "message1", "message-sent") | {"time": utc(self.now - 1)}
        self.assertEqual(self.post([sent], auth=False), "403 Forbidden")
        self.assertEqual(self.post([sent | {"type": "message-sending"}]), "200 OK")
        self.assertEqual(self.post([self.terminal(operation, "wrong-id", "message-sent")]), "200 OK")
        self.assertEqual(self.post([sent | {"message": sent["message"] | {"segmentCount": 2}}]), "200 OK")
        self.assertEqual(self.post([sent | {"message": sent["message"] | {"channel": "RBM"}}]), "200 OK")
        self.assertNotIn("transport_handoff", self.read_sms_trace(operation))
        self.assertEqual(self.post([sent, sent]), "200 OK")
        self.assertEqual(self.store.task(operation), expected)
        trace = self.read_sms_trace(operation)
        self.assertIsNone(trace["callback"])
        self.assertFalse(trace["handset_verified"])
        self.assertEqual(
            trace.get("transport_handoff"),
            {"recorded_at": utc(self.now), "provider_occurred_at": utc(self.now - 1)},
        )
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertFalse(self.pilot.run_once())
        with self.store.db() as db:
            count = db.execute(
                "SELECT count(*) FROM activity WHERE task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.phase')='handoff-observed'",
                (operation,),
            ).fetchone()[0]
        self.assertEqual(count, 1)

        for index, payload in enumerate((first, *others), start=1):
            self.assertEqual(self.post([self.terminal(payload["tag"], f"message{index}")]), "200 OK")
        late_operation, late_id = others[-1]["tag"], f"message{len(self.payloads)}"
        self.assertEqual(self.post([self.terminal(late_operation, late_id, "message-sent")]), "200 OK")
        late = self.read_sms_trace(late_operation)
        self.assertEqual(late["callback"]["delivery"], "delivered")
        self.assertIn("transport_handoff", late)
        self.assertTrue(self.store.approve("owner", action))

    def test_early_bandwidth_handoff_cannot_settle_a_refused_post(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        operation = task["id"]
        sent = self.terminal(operation, "candidate-id", "message-sent")
        self.assertEqual(self.post([sent]), "200 OK")
        self.assertNotIn("transport_handoff", self.read_sms_trace(operation))
        self.store.record_sms_boundary("owner", operation, {"phase": "http-response", "status": 403})
        self.assertTrue(self.store.finish(task, "failed", error="bandwidth-rejected"))
        self.assertEqual(self.post([sent]), "200 OK")
        trace = self.read_sms_trace(operation)
        self.assertEqual((trace["local_state"], trace["submission"]["http_status"]), ("failed", 403))
        self.assertIsNone(trace["provider_message_id"])
        self.assertIsNone(trace["callback"])
        self.assertNotIn("transport_handoff", trace)
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.payloads, [])

    def test_bandwidth_retry_after_delays_retries_and_other_outbox_work_across_restart(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        first = self.store.enqueue("owner", "sms", {"body": "First test"}, "limited")
        later = self.store.enqueue("owner", "sms", {"body": "Later test"}, "later")
        session = self.transport(429, headers={"Retry-After": "45"})
        self.assertTrue(self.pilot.run_once())
        expected = self.now + 45
        saved = self.store.task(first)
        self.assertEqual((saved["state"], saved["due"]), ("waiting", expected))
        self.assertEqual(self.read_sms_trace(first)["submission"]["retry_not_before"], utc(expected))

        self.now += 3
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertTrue(self.pilot.run_once())
        pending = self.store.task(later)
        self.assertEqual((pending["state"], pending["due"], pending["attempts"]), ("waiting", expected, 0))
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

        self.now = expected
        worker, resumed = self.configured_status_transport(lambda: None)
        self.assertTrue(worker.run_once())
        self.assertTrue(worker.run_once())
        self.assertEqual(len(resumed.calls), 3)
        tags = {kwargs["json"]["tag"] for _, kwargs in resumed.calls if "json" in kwargs}
        self.assertEqual(tags, {first, later})
        for operation in (first, later):
            saved = self.store.task(operation)
            self.assertEqual(saved["state"], "submitted")
            callback = self.terminal(operation, saved["result"]["external_id"])
            self.assertEqual(self.post([callback]), "200 OK")
            self.assertEqual(self.post([callback]), "200 OK")
            self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertFalse(worker.run_once())
        self.assertEqual(len(resumed.calls), 3)

    def test_bandwidth_retry_after_rechecks_a_reserved_message_after_oauth(self):
        self.store.register(
            "peer", "+13125550107", "+13125550108", "1234567", "America/Chicago", sms_provider="bandwidth"
        )
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        limited = self.store.enqueue("peer", "sms", {"body": "Already claimed"}, "limited")
        lease = self.store.claim()
        self.assertEqual(lease["id"], limited)
        self.assertTrue(self.store.prepare_sms(lease)["allowed"])
        reserved = self.store.enqueue("owner", "sms", {"body": "Preparing"}, "preparing")

        def record_rate_limit():
            self.assertEqual(self.store.task(reserved)["stage"], "issuing")
            self.store.record_sms_boundary(
                "peer", limited, {"phase": "http-response", "status": 429, "retry_delay_seconds": 45}
            )

        worker, session = self.configured_status_transport(record_rate_limit)
        self.assertTrue(worker.run_once())
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        saved = self.store.task(reserved)
        self.assertEqual((saved["state"], saved["stage"], saved["attempts"]), ("waiting", "ready", 0))
        self.assertEqual(saved["due"], self.now + 45)
        with self.store.read_db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM usage WHERE task_id=?", (reserved,)).fetchone())

    def test_bandwidth_retry_after_date_survives_worker_loss_and_respects_expiry(self):
        self.store.register(
            "independent",
            "+13125550107",
            "+13125550108",
            "9876543",
            "America/Chicago",
            sms_provider="bandwidth",
        )
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        limited = self.store.enqueue("owner", "sms", {"body": "First test"}, "limited")
        expiring = self.store.enqueue(
            "owner", "sms", {"body": "Expires before resume"}, "short-lived", expires=self.now + 150
        )
        independent = self.store.enqueue("independent", "sms", {"body": "Other account"}, "independent")
        deadline = self.now + 180
        session = self.transport(
            429, headers={"retry-after": formatdate(deadline, usegmt=True)}, interrupt=True
        )
        with self.assertRaises(SystemExit):
            self.pilot.run_once()
        self.now += 121
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(limited)["state"], "uncertain")
        self.assertEqual(self.read_sms_trace(limited)["submission"]["retry_not_before"], utc(deadline))
        self.assertEqual(self.store.task(expiring)["due"], deadline)
        other = self.store.claim()
        self.assertEqual(other["id"], independent)
        self.assertTrue(self.store.prepare_sms(other)["allowed"])
        self.store.finish(other, "failed", error="fixture-ended-before-send")
        self.now = deadline
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(self.store.task(expiring)["error"], "expired")
        self.assertEqual(len(session.calls), 2)

    def test_bandwidth_retry_after_ignores_a_malformed_header(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        limited = self.store.enqueue("owner", "sms", {"body": "First test"}, "limited")
        session = self.transport(429, headers={"Retry-After": "45, 60"})
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(limited)["due"], self.now + 2)
        self.assertNotIn("retry_not_before", self.read_sms_trace(limited)["submission"])
        self.assertEqual(len(session.calls), 2)

    def test_bandwidth_handoff_conflicting_with_rate_limit_stops_replay(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        for early in (True, False):
            with self.subTest(early=early):
                operation = self.store.enqueue("owner", "sms", {"body": "Test"}, f"rate-limit-{early}")
                sent = self.terminal(operation, "unbound-id", "message-sent")
                session = self.transport(429)
                post = session.post

                def post_with_callback(url, **kwargs):
                    if early and "json" in kwargs:
                        self.assertEqual(self.post([sent]), "200 OK")
                    return post(url, **kwargs)

                session.post = post_with_callback
                self.assertTrue(self.pilot.run_once())
                if not early:
                    self.assertEqual(self.store.task(operation)["state"], "waiting")
                    self.assertEqual(self.post([sent]), "200 OK")
                self.assertEqual(self.post([sent]), "200 OK")
                saved = self.store.task(operation)
                self.assertEqual(
                    (saved["state"], saved["error"]), ("uncertain", "bandwidth-conflicting-handoff")
                )
                trace = self.read_sms_trace(operation)
                self.assertEqual(trace["submission"]["http_status"], 429)
                self.assertTrue(trace.get("unconfirmed_transport_handoff"))
                self.assertNotIn("transport_handoff", trace)
                self.now += 121
                self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
                self.assertFalse(self.pilot.run_once())
                self.assertEqual(
                    [url for url, _ in session.calls], [TOKEN_URL, BUILD_URL.format(account="1234567")]
                )

    def test_late_bandwidth_handoff_respects_retry_request_boundary(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        message_url = BUILD_URL.format(account="1234567")
        for timing, retry_calls in (
            ("claimed", []),
            ("during-oauth", [TOKEN_URL]),
            ("after-request-authorized", [TOKEN_URL, message_url]),
        ):
            with self.subTest(timing=timing):
                self.now += 61
                operation = self.store.enqueue("owner", "sms", {"body": "Test"}, timing)
                pilot, first = self.configured_status_transport(lambda: None)
                first_post = first.post

                def throttle(url, **kwargs):
                    response = first_post(url, **kwargs)
                    if url == TOKEN_URL:
                        return response
                    response.close()
                    refused = Response(429, {})
                    refused.headers = {"X-Request-Id": "first-attempt-correlation"}
                    return refused

                first.post = throttle
                self.assertTrue(pilot.run_once())
                self.assertEqual(self.store.task(operation)["state"], "waiting")
                self.assertEqual([url for url, _ in first.calls], [TOKEN_URL, message_url])
                self.now += 11
                retry = self.store.claim()
                self.assertEqual((retry["id"], retry["attempts"], retry["stage"]), (operation, 2, "ready"))
                sent = self.terminal(operation, "prior-handoff", "message-sent") | {
                    "time": utc(self.now - 11)
                }

                def callback():
                    self.assertEqual(self.post([sent, sent]), "200 OK")

                def during_oauth():
                    if timing == "during-oauth":
                        self.assertEqual(self.store.task(operation)["stage"], "issuing")
                        callback()

                pilot, second = self.configured_status_transport(during_oauth)
                second_post = second.post

                def inside_transport(url, **kwargs):
                    if timing == "after-request-authorized" and url == message_url:
                        callback()
                    return second_post(url, **kwargs)

                second.post = inside_transport
                if timing == "claimed":
                    callback()
                pilot._run_task(retry)
                self.assertEqual([url for url, _ in second.calls], retry_calls)
                trace = self.read_sms_trace(operation)
                self.assertEqual(trace["attempt"], 2)
                self.assertIsNone(trace["callback"])
                self.assertFalse(trace["handset_verified"])
                self.assertNotIn("transport_handoff", trace)
                with self.store.db() as db:
                    requests = db.execute(
                        "SELECT json_extract(detail,'$.attempt') FROM activity WHERE task_id=? "
                        "AND event='provider-boundary' AND json_extract(detail,'$.phase')='request-authorized' "
                        "ORDER BY id",
                        (operation,),
                    ).fetchall()
                self.assertEqual(
                    [row[0] for row in requests], [1, 2] if timing == "after-request-authorized" else [1]
                )
                if timing == "after-request-authorized":
                    self.assertEqual(trace["provider_message_id"], "configured-1")
                    self.assertEqual(trace["submission"]["http_status"], 202)
                    self.assertEqual(trace["local_state"], "submitted")
                else:
                    self.assertEqual(trace["local_state"], "uncertain")
                    self.assertTrue(trace.get("unconfirmed_transport_handoff"))
                    self.assertEqual(trace.get("submission_attempt"), 1)
                    self.assertEqual(trace["submission"]["http_status"], 429)
                    self.assertEqual(
                        trace["submission"]["correlations"], {"x-request-id": "first-attempt-correlation"}
                    )
                    self.assertIsNone(trace["provider_message_id"])
                    self.assertEqual(self.post([self.terminal(operation, "prior-handoff")]), "403 Forbidden")
                    with self.store.db() as db:
                        count = db.execute(
                            "SELECT count(*) FROM usage WHERE task_id=? AND provider='bandwidth-attempt'",
                            (operation,),
                        ).fetchone()[0]
                    self.assertEqual(count, 1)
                self.assertEqual(self.post([sent]), "200 OK")
                self.assertEqual(self.read_sms_trace(operation), trace)
                if timing == "after-request-authorized":
                    self.assertEqual(self.post([self.terminal(operation, "prior-handoff")]), "403 Forbidden")
                    self.assertEqual(self.post([self.terminal(operation, "configured-1")]), "200 OK")
                    self.assertEqual(self.store.task(operation)["state"], "delivered")
                self.now += 121
                reopened = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(reopened.claim())

    def check_late_bandwidth_terminal_receipt(self, timing, later_requests):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        message_url = BUILD_URL.format(account="1234567")
        self.now += 61
        operation = self.store.enqueue("owner", "sms", {"body": "Test"}, "terminal-" + timing)
        first = self.transport(429)
        self.assertTrue(self.pilot.run_once())
        self.assertEqual([url for url, _ in first.calls], [TOKEN_URL, message_url])
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        late = self.terminal(operation, "old-native-result")
        self.assertEqual(self.post([late], auth=False), "403 Forbidden")
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        wrong_channel = late | {"message": late["message"] | {"channel": "RBM"}}
        self.assertEqual(self.post([wrong_channel]), "400 Bad Request")
        self.assertEqual(self.store.task(operation)["state"], "waiting")

        def callback():
            self.assertEqual(self.post([late, late]), "200 OK")

        if timing == "waiting":
            callback()
        self.now += 11
        retry = self.store.claim()
        if timing == "waiting":
            self.assertIsNone(retry)
        else:
            self.assertEqual((retry["id"], retry["attempts"], retry["stage"]), (operation, 2, "ready"))

        def during_oauth():
            if timing == "during-oauth":
                self.assertEqual(self.store.task(operation)["stage"], "issuing")
                callback()

        worker, second = self.configured_status_transport(during_oauth)
        second_post = second.post

        def at_transport(url, **kwargs):
            if timing == "after-authorization" and url == message_url:
                callback()
            return second_post(url, **kwargs)

        second.post = at_transport
        if timing == "claimed":
            callback()
        if retry:
            worker._run_task(retry)
        self.assertEqual([url for url, _ in second.calls], later_requests)
        trace = self.read_sms_trace(operation)
        self.assertFalse(trace["handset_verified"])
        if timing == "after-authorization":
            self.assertEqual(
                (trace["local_state"], trace["provider_message_id"]), ("submitted", "configured-1")
            )
            self.assertEqual(self.post([late]), "403 Forbidden")
            self.assertEqual(self.post([self.terminal(operation, "configured-1")]), "200 OK")
            self.assertEqual(self.store.task(operation)["state"], "delivered")
        else:
            self.assertEqual(trace["local_state"], "uncertain")
            self.assertIsNone(trace["provider_message_id"])
            self.assertEqual(trace["submission"]["http_status"], 429)
            self.assertEqual(trace["submission"]["correlations"], {"x-request-id": "fixture-request-1"})
            self.assertEqual(trace.get("submission_attempt"), None if timing == "waiting" else 1)
            self.assertEqual(trace["callback"]["stage"], "conflict")
            self.assertEqual(trace["callback"]["delivery"], "delivered")
            self.assertEqual(self.post([late]), "200 OK")
            self.assertEqual(self.post([self.terminal(operation, "unbound-id")]), "403 Forbidden")
            self.assertEqual(self.read_sms_trace(operation), trace)
            with self.store.db() as db:
                count = db.execute(
                    "SELECT count(*) FROM usage WHERE task_id=? AND provider='bandwidth-attempt'",
                    (operation,),
                ).fetchone()[0]
            self.assertEqual(count, 1)
        self.now += 121
        reopened = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(reopened.claim())

    def test_late_bandwidth_terminal_receipt_while_waiting(self):
        self.check_late_bandwidth_terminal_receipt("waiting", [])

    def test_late_bandwidth_terminal_receipt_after_retry_claim(self):
        self.check_late_bandwidth_terminal_receipt("claimed", [])

    def test_late_bandwidth_terminal_receipt_during_oauth(self):
        self.check_late_bandwidth_terminal_receipt("during-oauth", [TOKEN_URL])

    def test_late_bandwidth_terminal_receipt_after_new_authorization(self):
        self.check_late_bandwidth_terminal_receipt(
            "after-authorization", [TOKEN_URL, BUILD_URL.format(account="1234567")]
        )

    def test_bandwidth_expiry_after_rate_limit_cannot_unlock_google_review(self):
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        while self.pilot.run_once():
            self.now += 11
        self.now += 61
        action = self.store.propose_from_channel(
            "owner",
            "terminal-conflict-review",
            "gmail.send",
            {"to": "fixture@example.test", "subject": "Exact review", "body": "Review this exact draft."},
            current=lambda: True,
        )
        transport = self.transport(429)
        self.assertTrue(self.pilot.run_once())
        operation = transport.calls[1][1]["json"]["tag"]
        expired = self.terminal(operation, "unknown-id", "message-failed") | {
            "errorCode": 9902,
            "description": "Private raw failure description",
        }
        self.assertEqual(self.post([expired, expired]), "200 OK")
        self.assertEqual(self.post([self.terminal(operation, "unknown-id")]), "403 Forbidden")
        saved = self.read_sms_trace(operation)
        self.assertEqual(saved["local_state"], "uncertain")
        self.assertIsNone(saved["provider_message_id"])
        self.assertFalse(saved["handset_verified"])
        self.assertEqual(
            saved["callback"],
            {
                "stage": "conflict",
                "delivery": "uncertain",
                "recorded_at": utc(self.now),
                "provider_error_code": 9902,
            },
        )
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.now += 121
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(self.read_sms_trace(operation), saved)

    def prepare_bandwidth_review_for_first_attempt(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        action = self.store.propose_from_channel(
            "owner",
            "first-send-review",
            "gmail.send",
            {"to": "a@example.test", "subject": "Draft", "body": "Approved note."},
            current=lambda: True,
        )
        with self.store.read_db() as db:
            parts = db.execute(
                "SELECT id FROM tasks WHERE sms_review_action=? ORDER BY rowid", (action,)
            ).fetchall()
        self.assertGreater(len(parts), 1)
        for part in parts[:-1]:
            self.assertTrue(self.pilot.run_once())
            submitted = self.store.task(part["id"])
            self.assertEqual(submitted["state"], "submitted")
            event = self.terminal(part["id"], submitted["result"]["external_id"])
            self.assertEqual(self.post([event]), "200 OK")
        return action, parts[-1]["id"]

    def interrupt_after_bandwidth_rate_limit(self, operation, *, callback=None, delay=180):
        worker, session = self.configured_status_transport(lambda: None)
        actual_post = session.post
        actual_record = self.store.record_sms_boundary

        def post(url, **kwargs):
            result = actual_post(url, **kwargs)
            if "json" not in kwargs:
                return result
            self.assertEqual(kwargs["json"]["tag"], operation)
            if callback is not None:
                self.assertEqual(self.post([callback]), "200 OK")
            response = Response(429, {})
            if delay is not None:
                response.headers = {"Retry-After": str(delay)}
            return response

        def record_then_exit(account, task, evidence):
            actual_record(account, task, evidence)
            if evidence.get("status") == 429:
                raise SystemExit(7)

        session.post = post
        with patch.object(self.store, "record_sms_boundary", side_effect=record_then_exit):
            with self.assertRaises(SystemExit):
                worker.run_once()
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL, BUILD_URL.format(account="1234567")])
        self.assertEqual(self.store.task(operation)["state"], "running")
        return self.now

    def test_recover_bandwidth_rate_limit_preserves_exact_review_and_fresh_approval(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        observed = self.interrupt_after_bandwidth_rate_limit(operation)
        self.now = observed + 121
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["stage"], saved["attempts"]), ("waiting", "ready", 1))
        self.assertEqual(saved["due"], observed + 180)
        self.assertFalse(self.store.approve("owner", action))

        self.now = observed + 179
        worker, session = self.configured_status_transport(lambda: None)
        self.assertFalse(worker.run_once())
        self.assertEqual(session.calls, [])
        self.now = observed + 180
        self.assertTrue(worker.run_once())
        retry = self.store.task(operation)
        self.assertEqual((retry["state"], retry["attempts"]), ("submitted", 2))
        self.assertEqual(session.calls[-1][1]["json"]["text"], saved["args"]["body"])
        self.assertFalse(self.store.approve("owner", action))
        callback = self.terminal(operation, retry["result"]["external_id"])
        self.assertEqual(self.post([callback, callback]), "200 OK")

        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        self.now += 1
        approval = self.event("APPROVE " + action, "approval-after-recovered-review")
        self.assertEqual(self.post([approval, approval]), "200 OK")
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        message = mailbox.parsed("sent1")
        self.assertEqual(str(message["To"]), "a@example.test")
        self.assertEqual(str(message["Subject"]), "Draft")
        self.assertEqual(message.get_content().rstrip("\r\n"), "Approved note.")
        self.assertEqual(len(session.calls), 2)

    def test_recover_bandwidth_rate_limit_keeps_conflicting_callbacks_uncertain(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        for kind, error in (
            ("message-delivered", "bandwidth-conflicting-delivery"),
            ("message-sent", "bandwidth-conflicting-handoff"),
        ):
            with self.subTest(kind=kind):
                operation = self.store.enqueue("owner", "sms", {"body": "Test"}, kind)
                callback = self.terminal(operation, "conflict-id", kind)
                observed = self.interrupt_after_bandwidth_rate_limit(operation, callback=callback)
                self.now = observed + 181
                self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(self.store.claim())
                actual = self.store.task(operation)
                self.assertEqual((actual["state"], actual["error"]), ("uncertain", error))
                self.assertIsNone(actual["result"])

    def test_recover_bandwidth_rate_limit_late_callback_cancels_waiting_retry(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        observed = self.interrupt_after_bandwidth_rate_limit(operation)
        self.now = observed + 121
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.task(operation)["state"], "waiting")
        self.assertEqual(self.post([self.terminal(operation)]), "200 OK")
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["error"]), ("uncertain", "bandwidth-conflicting-delivery"))
        self.now = observed + 181
        self.assertIsNone(self.store.claim())
        self.assertFalse(self.store.approve("owner", action))

    def test_recover_bandwidth_rate_limit_drops_a_cancelled_review(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        observed = self.interrupt_after_bandwidth_rate_limit(operation)
        self.assertTrue(self.store.cancel("owner", action))
        self.now = observed + 181
        self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["error"]), ("failed", "work-notice-stale"))
        self.assertEqual(self.store.task(action)["state"], "cancelled")
        self.assertFalse(self.store.approve("owner", action))

    def test_recover_bandwidth_rate_limit_respects_expiry_and_owner_stop(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        for stop, error in ((False, "expired"), (True, "contact-revoked")):
            with self.subTest(stop=stop):
                operation = self.store.enqueue(
                    "owner", "sms", {"body": "Test"}, error, expires=self.now + (900 if stop else 90)
                )
                observed = self.interrupt_after_bandwidth_rate_limit(operation, delay=None)
                if stop:
                    self.assertEqual(self.post([self.event("STOP", "stop-after-refusal")]), "200 OK")
                self.now = observed + 121
                self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
                self.assertIsNone(self.store.claim())
                saved = self.store.task(operation)
                self.assertEqual((saved["state"], saved["error"], saved["attempts"]), ("failed", error, 1))

    def test_recover_bandwidth_rate_limit_honors_attempt_cap_without_header(self):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        operation = self.store.enqueue("owner", "sms", {"body": "Test"}, "attempt-cap")
        for attempt in range(1, 4):
            observed = self.interrupt_after_bandwidth_rate_limit(operation, delay=None)
            self.assertEqual(self.store.task(operation)["attempts"], attempt)
            self.now = observed + 121
            self.pilot.store = self.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["error"]), ("failed", "bandwidth-rate-limited"))
        self.assertEqual(saved["attempts"], 3)

    def test_bandwidth_exact_review_keeps_the_matching_early_delivery(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        worker, session = self.configured_status_transport(lambda: None)
        post = session.post
        matching = self.terminal(operation, "configured-1")
        unrelated = self.terminal(operation, "other-id", "message-failed")
        acknowledgments = []

        def early_callbacks(url, **kwargs):
            if "json" in kwargs:
                acknowledgments.append(self.post([unrelated, matching, matching]))
                self.assertEqual(self.store.task(operation)["state"], "running")
                self.assertFalse(self.store.approve("owner", action))
            return post(url, **kwargs)

        session.post = early_callbacks
        self.assertTrue(worker.run_once())
        review = self.store.task(operation)
        self.assertEqual((review["state"], review["result"]["external_id"]), ("delivered", "configured-1"))
        self.assertEqual(acknowledgments, ["200 OK"])
        self.assertEqual(self.read_sms_trace(operation)["callback"]["stage"], "applied")
        self.assertEqual(self.post([unrelated]), "403 Forbidden")

        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        self.now += 1
        approval = self.event("APPROVE " + action, "approval-after-early-delivery")
        self.assertEqual(self.post([approval, approval]), "200 OK")
        first_notice = len(self.payloads)
        while self.pilot.run_once():
            self.now += 11
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        sent = mailbox.parsed("sent1")
        self.assertEqual(str(sent["To"]), "a@example.test")
        self.assertEqual(str(sent["Subject"]), "Draft")
        self.assertEqual(sent.get_content().rstrip("\r\n"), "Approved note.")
        notices = []
        for payload in self.payloads[first_notice:]:
            task = self.store.task(payload["tag"])
            if task["parent"] == action:
                terminal = self.terminal(task["id"], task["result"]["external_id"])
                self.assertEqual(self.post([terminal]), "200 OK")
                self.assertEqual(self.store.task(task["id"])["state"], "delivered")
                notices.append(payload["text"])
        receipt_text = " ".join(notices)
        self.assertIn("Confirmed in Gmail's Sent folder", receipt_text)
        self.assertIn("recipient delivery is unconfirmed", receipt_text)
        self.assertEqual(len(session.calls), 2)

    def test_bandwidth_conflicting_early_ids_without_acceptance_cannot_unlock_review(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        worker, session = self.configured_status_transport(lambda: None)
        post = session.post
        callbacks = [self.terminal(operation, f"candidate-{index}") for index in range(5)]
        acknowledgments = []

        def ambiguous_response(url, **kwargs):
            response = post(url, **kwargs)
            if "json" not in kwargs:
                return response
            acknowledgments.extend(self.post([event]) for event in callbacks)
            response.close()
            return Response(500, {})

        session.post = ambiguous_response
        self.assertTrue(worker.run_once())
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.assertEqual(acknowledgments, ["200 OK"] * 4 + ["403 Forbidden"])
        self.store = self.pilot.store = Store(self.path, clock=lambda: self.now)
        self.assertEqual(self.post(callbacks), "403 Forbidden")
        self.assertIsNone(self.store.task(operation)["result"])
        trace = self.read_sms_trace(operation)
        self.assertTrue(trace["conflicting_callback_ids"])
        self.assertIsNone(trace["provider_message_id"])
        self.assertIsNone(trace["callback"])
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertFalse(self.pilot.run_once())
        self.assertEqual(len(session.calls), 2)

    def test_bandwidth_first_attempt_callback_during_oauth_cannot_settle_a_later_ambiguous_send(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()
        premature = self.terminal(operation, "pre-request")
        handoff = self.terminal(operation, "pre-request", "message-sent")
        callback_results = []

        def during_oauth():
            self.assertEqual(self.store.task(operation)["stage"], "issuing")
            callback_results.extend((self.post([premature]), self.post([handoff])))

        worker, session = self.configured_status_transport(during_oauth)
        post = session.post

        def ambiguous_response(url, **kwargs):
            response = post(url, **kwargs)
            if url == TOKEN_URL:
                return response
            response.close()
            return Response(500, {})

        session.post = ambiguous_response
        self.assertTrue(worker.run_once())
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL, BUILD_URL.format(account="1234567")])
        self.assertEqual(self.store.task(operation)["state"], "uncertain")
        self.assertEqual(callback_results, ["403 Forbidden", "200 OK"])
        trace = self.read_sms_trace(operation)
        self.assertIsNone(trace["callback"])
        self.assertNotIn("unconfirmed_transport_handoff", trace)

        tokens = EncryptedTokenStore(self.path.parent / "google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        mailbox = GoogleHTTP()
        self.pilot.capabilities.update(CAPABILITIES)
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=mailbox, clock=lambda: self.now
        )
        self.now += 1
        approval = "APPROVE " + action
        early = self.event(approval, "approved-before-final-part")
        self.assertEqual(self.post([early]), "200 OK")
        actual = self.terminal(operation, "submitted-after-authorization")
        self.now += 1
        self.assertEqual(self.post([actual, actual]), "200 OK")
        self.assertEqual(self.store.task(operation)["state"], "delivered")
        self.assertEqual(self.store.task(operation)["result"]["external_id"], "submitted-after-authorization")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(mailbox.calls, [])

        self.now += 1
        fresh = self.event(approval, "approved-after-final-part")
        self.assertEqual(self.post([fresh, fresh]), "200 OK")
        for _ in range(15):
            if self.store.task(action)["state"] == "verified":
                break
            self.assertTrue(self.pilot.run_once())
            self.now += 11
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(mailbox.send_count, 1)
        message = mailbox.parsed("sent1")
        self.assertEqual(str(message["To"]), "a@example.test")
        self.assertEqual(str(message["Subject"]), "Draft")
        self.assertEqual(message.get_content().rstrip("\r\n"), "Approved note.")
        self.assertEqual(len(session.calls), 2)

    def test_bandwidth_first_attempt_worker_loss_before_post_cannot_unlock_a_review(self):
        action, operation = self.prepare_bandwidth_review_for_first_attempt()

        def interrupted_oauth():
            self.assertEqual(self.store.task(operation)["stage"], "issuing")
            raise SystemExit(7)

        worker, session = self.configured_status_transport(interrupted_oauth)
        with self.assertRaises(SystemExit):
            worker.run_once()
        self.now += 121
        self.store = self.pilot.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.post([self.terminal(operation, "no-request")]), "403 Forbidden")
        saved = self.store.task(operation)
        self.assertEqual((saved["state"], saved["error"]), ("failed", "bandwidth-request-not-started"))
        self.assertFalse(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertTrue(all(url == TOKEN_URL for url, _ in session.calls))
        self.assertIsNone(self.read_sms_trace(operation)["callback"])
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM usage WHERE task_id=? AND provider='bandwidth-attempt'", (operation,)
                ).fetchone()
            )

    def test_voice_check_reads_the_configured_number_without_opening_a_mutable_store(self):
        config = self.bandwidth_check_config()
        original = self.path.read_bytes()
        report = {"number_match": True}
        stdout, stderr = StringIO(), StringIO()
        with (
            patch.dict(os.environ, {"VANCE_TEST_ID": "test-id", "VANCE_TEST_SECRET": "test-secret"}),
            patch("imperium.pilot.cli.Store") as store,
            patch("imperium.pilot.bandwidth.BandwidthClient") as client,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            client.return_value.inspect_voice.return_value = report
            self.assertEqual(main(["--config", str(config), "bandwidth-voice-check", "owner"]), 0)
            client.return_value.inspect_voice.assert_called_once_with("+13125550102")
            client.return_value.close.assert_called_once()
            self.assertEqual(
                json.loads(stdout.getvalue()),
                report
                | {
                    "local_route": {
                        "bandwidth_voice_configured": False,
                        "voice_enabled": False,
                        "public_origin": "unconfigured",
                    }
                },
            )
            self.assertEqual(main(["--config", str(config), "bandwidth-voice-check", "other"]), 2)
            client.assert_called_once()
            store.assert_not_called()
        self.assertEqual(self.path.read_bytes(), original)

    def test_sms_access_check_reports_saved_inbound_without_mutating_account(self):
        config = self.bandwidth_check_config()
        settings = json.loads(config.read_text(encoding="utf-8"))
        base = "https://private-callback.example.test"
        settings.update(public_base_url=base, limits={"sms_per_24h": 1})
        config.write_text(json.dumps(settings), encoding="utf-8")
        self.store.set_provisioned("owner", verified=False)
        challenge = self.store.begin_number_verification("owner")
        self.assertEqual(self.post([self.event(challenge, "inbound-proof")]), "200 OK")
        original = self.path.read_bytes()
        app = Response(
            200,
            {
                "applicationId": self.adapter.application,
                "serviceType": "Messaging-V2",
                "inboundCallbackUrl": base + "/sms/owner/bandwidth",
                "outboundCallbackUrl": base + "/sms/other/bandwidth",
            },
        )
        session = Session(
            [
                token(),
                app,
                Response(403, b"private denial"),
                Response(403, {}),
                Response(403, {}),
                Response(200, {"products": {"product": [{"name": "MESSAGING", "features": ["SMS"]}]}}),
                Response(403, b"private HTTP feature denial"),
            ]
        )
        client = BandwidthClient("1234567", "test", "secret", session=session)
        stdout, stderr = StringIO(), StringIO()
        with (
            patch.dict(os.environ, {"VANCE_TEST_ID": "test-id", "VANCE_TEST_SECRET": "test-secret"}),
            patch("imperium.pilot.cli.Store") as store,
            patch("imperium.pilot.bandwidth.BandwidthClient", return_value=client) as factory,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            args = ["--config", str(config), "bandwidth-sms-access-check"]
            self.assertEqual(main(args + ["owner", "--read-products", "--read-http-feature"]), 0)
            self.assertEqual(main(args + ["other"]), 2)
            factory.assert_called_once()
            store.assert_not_called()
        report = json.loads(stdout.getvalue())
        self.assertTrue(report["saved_verified_inbound"])
        self.assertTrue(report["application"]["inbound_callback_matches_route"])
        self.assertFalse(report["application"]["outbound_callback_matches_route"])
        self.assertEqual(report["local_route"], {"public_origin": "configured", "sms_limit_positive": True})
        self.assertNotIn(base, stdout.getvalue())
        self.assertEqual(report["messaging_settings"], {"http_status": 403})
        self.assertEqual(report["number_details"], {"http_status": 403})
        self.assertEqual(report["application_locations"], {"http_status": 403})
        self.assertEqual(report["account_http_feature"], {"http_status": 403})
        self.assertEqual(
            report["account_products"],
            {
                "http_status": 200,
                "messaging_listed": True,
                "sms_feature_listed": True,
                "http_v2_feature_listed": False,
            },
        )
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(len(session.reads), 6)
        self.assertTrue(session.closed)
        self.assertEqual(self.path.read_bytes(), original)

    def test_voice_check_compares_routes_under_the_configured_voice_origin(self):
        config = self.bandwidth_check_config()
        settings = json.loads(config.read_text(encoding="utf-8"))
        base = "https://private-voice.example.test"
        settings["public_base_url"] = "https://unused-sms.example.test"
        settings["voice"] = {
            "accounts": {
                "owner": {
                    "provider": "bandwidth",
                    "enabled": False,
                    "application_id": self.adapter.application,
                    "public_base_url": base + "/",
                }
            }
        }
        config.write_text(json.dumps(settings), encoding="utf-8")
        original = self.path.read_bytes()
        with (
            patch.dict(os.environ, {"VANCE_TEST_ID": "test-id", "VANCE_TEST_SECRET": "test-secret"}),
            patch("imperium.pilot.bandwidth.BandwidthClient") as client,
            redirect_stdout(StringIO()) as stdout,
        ):
            client.return_value.inspect_voice.return_value = {"configured_voice_application_matches": True}
            self.assertEqual(main(["--config", str(config), "bandwidth-voice-check", "owner"]), 0)
            client.return_value.inspect_voice.assert_called_once_with(
                "+13125550102",
                expected_application=self.adapter.application,
                expected_callbacks=(base + "/voice/bandwidth/initiate", base + "/voice/bandwidth/disconnect"),
            )
        self.assertEqual(
            json.loads(stdout.getvalue())["local_route"],
            {"bandwidth_voice_configured": True, "voice_enabled": False, "public_origin": "configured"},
        )
        self.assertNotIn("example.test", stdout.getvalue())
        self.assertEqual(self.path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
