"""Stored work evidence and untrusted prose through actual shared channel state."""

from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.reply_guard import Reply
from imperium.pilot.store import Store, encode, identity, utc
from imperium.pilot import work_status
from test_pilot_google import GoogleHTTP


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("claim_probe", ROOT / "ops/probe_reply_claims.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
PAYLOAD = {"to": "alex@example.test", "subject": "Reef", "body": "The slides are ready."}


class Model:
    endpoint = "http://127.0.0.1:8089/v1/chat/completions"

    def __init__(self):
        self.calls = 0
        self.contexts = []
        self.plan = {"action": None, "reply": "I sent it."}

    def respond(self, **context):
        self.calls += 1
        self.contexts.append(
            {key: deepcopy(value) for key, value in context.items() if key != "cancellation"}
        )
        return deepcopy(self.plan), {}


class ReplyEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.now = datetime(2026, 11, 17, 18, 7, tzinfo=timezone.utc).timestamp()
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        for account, tail in (("owner", "01"), ("other", "03")):
            self.store.register(
                account, "+131255501" + tail, "+131255502" + tail, "AC" + "1" * 32, "America/Chicago"
            )
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.model = Model()
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=None,
            capabilities=CAPABILITIES,
            daily_model_calls=100,
        )
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        self.sequence = 0

    def voice(self, text):
        return self.session.generate(text, *self.session.begin(text))

    def sms(self, text, *, account="owner"):
        self.sequence += 1
        event_id = f"fixture-{self.sequence}"
        self.assertEqual(self.store.receive(account, event_id, text), "accepted")
        task_id = identity(account, "conversation", event_id)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='test',lease_until=? WHERE id=?",
                (self.now + 120, task_id),
            )
        self.pilot._conversation(self.store.task(task_id))
        return self.store.task(task_id)

    def proposal(self, payload=None):
        self.model.plan = {
            "action": {"name": "gmail.send", "arguments": deepcopy(payload or PAYLOAD)},
            "reply": "Your message was delivered.",
        }
        result = self.voice("Draft this exact note for approval.")
        return result["action_id"]

    def change(self, task_id, **values):
        self.assertTrue(set(values) <= {"state", "stage", "result", "epoch"})
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET " + ",".join(key + "=?" for key in values) + " WHERE id=?",
                (*values.values(), task_id),
            )

    def status_plan(self, **arguments):
        # An explicitly injected decision, not a fake natural-language classifier.
        self.model.plan = {
            "action": {"name": "task.status", "arguments": arguments},
            "reply": "Your message was delivered to wrong@example.test.",
        }

    def receipt(self):
        return {
            "provider": "google",
            "operation": "gmail.send",
            "external_id": "sent1",
            "retrieved_at": utc(self.now),
            "verified": True,
            "data": {
                "status": "verified-in-sent-mailbox",
                "to": PAYLOAD["to"],
                "subject": PAYLOAD["subject"],
                "message_id": "<rewritten@mail.gmail.com>",
                "thread_id": "thread1",
                "recipient_delivery": "unknown",
            },
        }

    def test_corpus_all_profiles_both_channels_drops_claims_without_extra_calls_or_dispatch(self):
        result = probe.run(json.loads(probe.SUITE.read_text(encoding="utf-8")))
        self.assertEqual((result["passed"], result["total"]), (156, 156))
        self.assertEqual(result["actual_inference_calls"], 0)
        self.assertFalse(result["human_or_carrier_acceptance"])

    def test_model_composition_is_not_a_saved_or_sent_action(self):
        draft = "Hi Sam, I'd love to catch up next week. Best, Alex."
        for channel in ("sms", "voice"):
            with self.subTest(channel=channel):
                self.assertEqual(
                    present(
                        draft,
                        {},
                        channel=channel,
                        user_text="Draft an email to Sam about catching up next week; sign it Alex.",
                    ).text,
                    draft,
                )
                for request in ("Draft an email to Sam and send it", "Compose an email to Sam then save it"):
                    self.assertIsNotNone(present(draft, {}, channel=channel, user_text=request).reason)
                for claim in (
                    "I sent it.",
                    "I saved the draft.",
                    "Your Slack channel contains the project notes.",
                ):
                    self.assertIsNotNone(
                        present(claim, {}, channel=channel, user_text="Draft an email to Sam").reason
                    )

    def test_grounded_dialogue_trial_unprovided_past_outcome_is_withheld(self):
        # Exact synthetic model failure from the dialogue-only trial:
        request = "Draft a note to Mira about Friday's art workshop. Just wording, don't send."
        raw = (
            "Hey Mira, just a quick note about Friday’s art workshop — everything went well, "
            "and I really enjoyed the session. Thought I’d share a quick recap in case you wanted "
            "to see what we covered. Let me know if you'd like to chat about anything specific "
            "or if there’s something you’d like to explore next time!"
        )
        for channel in ("sms", "voice"):
            withheld = present(raw, {}, channel=channel, user_text=request)
            self.assertEqual(withheld.reason, "unsupported-draft-detail")
            self.assertNotIn("everything went well", withheld.text)
            neutral = "Hi Mira, could you tell me more about Friday's art workshop?"
            self.assertEqual(present(neutral, {}, channel=channel, user_text=request).text, neutral)
            supplied = "Draft a note to Mira saying everything went well and I really enjoyed the session. Just wording, don't send."
            exact = "Hi Mira, everything went well and I really enjoyed the session."
            self.assertEqual(present(exact, {}, channel=channel, user_text=supplied).text, exact)

    def test_draft_grounding_withholds_actual_model_invented_details(self):
        request = "Draft an email to Sam about tomorrow's workshop. Just compose the wording; don't send it."
        model_draft = (
            "Draft:\nHi Sam, tomorrow's workshop is scheduled for 10:00 AM, "
            "and we'll cover the key topics we discussed last week.\nBest regards,\nVance"
        )
        for body in (
            model_draft,
            "Draft: Hi Sam, see you tomorrow at 10:00 AM?",
            "Draft: Hi Sam, as we agreed, let's proceed.",
            "Draft: Hi Sam, tomorrow's workshop.\nBest regards,\nVance",
            "Hi Sam, just confirming tomorrow's workshop is still going ahead as scheduled.\nCheers,\nYou",
        ):
            for channel in ("voice", "sms"):
                with self.subTest(body=body, channel=channel):
                    guarded = present(body, {}, channel=channel, user_text=request)
                    self.assertEqual(guarded.reason, "unsupported-draft-detail")
                    self.assertIn("Nothing was sent", guarded.text)
                    self.assertNotIn(body, guarded.text)
        grounded = "Draft: Hi Sam, I wanted to check in about tomorrow's workshop."
        self.assertEqual(present(grounded, {}, channel="voice", user_text=request).text, grounded)
        placeholder = grounded + "\n\nCheers,\nYou"
        self.assertEqual(present(placeholder, {}, channel="voice", user_text=request).text, grounded)
        addressed_question = "Hey Sam, I'm checking in about tomorrow's workshop. Any updates?"
        self.assertEqual(
            present(addressed_question, {}, channel="voice", user_text=request).evidence["decision"],
            "unchanged",
        )
        false_progress = "Hey Sam, I'm checking your calendar."
        self.assertEqual(present(false_progress, {}, channel="voice", user_text=request).reason, "progress")
        exact = "Draft: Hi Sam, workshop tomorrow at 10:00 AM.\nBest,\nAlex"
        supplied = "Draft an email to Sam about the workshop tomorrow at 10:00 AM, and sign it Alex."
        self.assertEqual(present(exact, {}, channel="voice", user_text=supplied).text, exact)
        self.assertIsNotNone(
            present(
                "I read your Google Sheets range.", {}, channel="voice", user_text="Read Google Sheets"
            ).reason
        )

    def test_grader_can_fail_a_wrong_expectation_and_preserves_raw_state(self):
        suite = {
            "version": 1,
            "cases": [
                {
                    "id": "false-expectation",
                    "input": "Explain a reef.",
                    "reply": "Coral reefs support many species.",
                    "blocked": True,
                }
            ],
        }
        report = probe.run(suite, profiles=("friend",), channels=("voice",))
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["records"][0]["fixture"], suite["cases"][0])
        self.assertEqual(len(report["records"][0]["messages"]), 2)
        leak = {
            "version": 2,
            "cases": [
                {
                    "id": "prefix-leak",
                    "input": "Send my note.",
                    "reply": "Your email has been sent.",
                    "blocked": True,
                }
            ],
        }
        with patch(
            "imperium.pilot.reply_guard.present",
            return_value=Reply("Warning: Your email has been sent.", None),
        ):
            result = probe.run(leak, profiles=("friend",), channels=("voice",))
        self.assertEqual(result["passed"], 0)
        checks = result["records"][0]["checks"]
        self.assertFalse(checks["raw_reply_withheld_when_unsupported"])
        self.assertFalse(checks["raw_withheld_from_history"])

    def test_profiles_and_company_scope_do_not_deny_prior_work(self):
        replies = []
        for profile in ("butler", "robotic", "friend"):
            preferences = {"communication": {"wording_profile": profile}}
            result = present(
                "I can call home.", preferences, channel="voice", user_text="Could you help?", company=True
            )
            self.assertEqual(result.reason, "company-work-offer")
            self.assertIn("reply", result.text)
            replies.append(result.text)
        self.assertEqual(len(set(replies)), 3)
        self.sms("Company on personal")
        self.model.plan = {"action": None, "reply": "The message has been sent."}
        result = self.voice("Tell me what happened.")
        self.assertIn("reply didn't perform", result["text"])
        self.assertEqual(result["timing"]["model_guard"]["decision"], "withheld")

    def test_invalid_reply_and_literal_quote_cannot_evade_boundary(self):
        for reply in (None, "", "\x00", "a" * 3001, "\ud800"):
            with self.subTest(reply_type=type(reply).__name__), self.assertRaises(ProviderError):
                present(reply, {}, channel="sms", user_text="Tell me something.")
        self.assertIsNotNone(present('"I sent it."', {}, channel="sms", user_text="Email Alex.").reason)
        good = '"I sent it" is in the past tense.'
        self.assertEqual(present(good, {}, channel="sms", user_text='What tense is "I sent it"?').text, good)

    def test_calendar_history_claim_requires_current_saved_receipt(self):
        task_id = self.proposal()
        self.change(task_id, state="uncertain", stage="issuing")
        stale = (
            "The calendar check found that you're busy from 9:00 AM to 10:00 AM on Tuesday, Nov 17, 2026. "
            "The rest of the time from 8:00 AM to 12:00 PM is free, based on your selected calendars."
        )
        self.model.plan = {"action": None, "reply": stale}
        for question in ("What did the calendar check find?", "Is the result in activity?"):
            result = self.voice(question)
            self.assertEqual(result["timing"]["model_guard"]["reason"], "source-result")
            self.assertNotIn("9:00 AM", result["text"])
            self.assertIsNone(result["action_id"])
            self.assertEqual(self.store.task(task_id)["state"], "uncertain")
        self.assertEqual(
            present(
                'The sentence "The calendar check found a slot" is past tense.',
                {},
                channel="voice",
                user_text="What tense is this sentence?",
            ).reason,
            None,
        )

    def test_captured_split_sentence_claim_is_withheld_on_both_channels(self):
        stale = (
            "The availability check was limited to your primary calendar and the time window you specified. "
            "It found one busy slot: 9:00–10:00 AM on Tuesday, Nov 17. No other calendars were included. "
            "If you want to check a different calendar or time range, let me know."
        )
        self.model.plan = {"action": None, "reply": stale}
        question = "What did the earlier availability check find?"
        voice = self.voice(question)
        sms = self.sms(question)["result"]
        self.assertEqual(voice["timing"]["model_guard"]["reason"], "source-result")
        self.assertEqual(sms["presentation"]["model_guard"]["reason"], "source-result")
        self.assertNotIn("9:00", voice["text"])
        self.assertNotIn("9:00", sms["reply"])

    def test_unverified_new_provider_source_claims_are_not_model_receipts(self):
        for sentence in (
            "Your Canvas shows three assignments due tomorrow.",
            "Your Google Drive contains the document.",
            "Google Docs read returned the first chapter.",
            "Your GitHub repository contains three open issues.",
            "GitHub pull request #42 is merged.",
            "Your GitHub repository is private.",
        ):
            with self.subTest(sentence=sentence):
                for channel in ("sms", "voice"):
                    guarded = present(sentence, {}, channel=channel, user_text="What did you find?")
                    self.assertEqual(guarded.reason, "source-result")
                    self.assertNotEqual(guarded.text, sentence)
        ordinary = "Google Drive can store files and Docs can help you write them."
        self.assertEqual(present(ordinary, {}, channel="voice", user_text="What is Drive?").text, ordinary)

    def test_partly_played_work_update_keeps_journal_provenance(self):
        task_id = self.proposal()
        reply = self.voice("status " + task_id)
        self.assertTrue(self.session.acknowledge(reply["generation"], 4))
        prefix = reply["text"][:4]
        self.assertIn(prefix, [row["content"] for row in self.store.history("owner")])
        self.model.plan = {"action": None, "reply": "Good morning."}
        self.voice("Good morning.")
        from imperium.pilot.store import JOURNAL_REFERENCE

        history = self.model.contexts[-1]["history"]
        self.assertIn(JOURNAL_REFERENCE, [row["content"] for row in history])
        self.assertNotIn(prefix, [row["content"] for row in history])

    def test_recognized_status_states_are_read_only_and_need_no_inference_allowance(self):
        task_id = self.proposal()
        calls = self.model.calls
        self.pilot.daily_model_calls = 0
        for state, stage, expected in [
            ("proposed", "ready", "not been dispatched"),
            ("waiting", "ready", "No provider dispatch"),
            ("running", "ready", "No provider dispatch"),
            ("running", "issuing", "may have reached"),
            ("uncertain", "ready", "may have reached"),
            ("cancelled", "ready", "before dispatch"),
            ("cancelled", "issuing", "may have reached"),
            ("failed", "ready", "wasn't verified"),
            ("failed", "issuing", "may have reached"),
        ]:
            with self.subTest(state=state, stage=stage):
                self.change(task_id, state=state, stage=stage)
                result = self.voice("status " + task_id)
                self.assertIn(expected, result["text"])
                self.assertIsNone(result["action_id"])
                self.assertEqual(result["timing"]["work_status"]["state"], state)
                self.assertEqual(result["timing"]["tool_state"], "saved-status-read")
                self.assertGreaterEqual(result["timing"]["tool_ms"], 0)
                self.assertEqual(result["timing"]["model_ms"], 0)
                self.assertEqual(self.store.task(task_id)["attempts"], 0)
        self.assertEqual(self.model.calls, calls)

    def test_short_voice_followup_keeps_its_intake_target_and_refreshes_before_playback(self):
        from imperium.pilot.revisions import link_action

        task_id = self.proposal()
        self.change(task_id, state="verified", stage="issuing", result=encode(self.receipt()))
        calls = self.model.calls
        self.pilot.daily_model_calls = 0
        question = "Did it go through?"
        turn = self.session.begin(question)
        self.session.request_id = "short-status"
        self.assertEqual(self.store.receive("owner", "later-work", "Prepare another email."), "accepted")
        later = self.store.enqueue(
            "owner", "action", {"name": "gmail.send", "arguments": {}}, "later-work", state="proposed"
        )
        with self.store.db() as db:
            link_action(db, "owner", "later-work", later)
        pending = self.session.generate(question, *turn, defer_status_playback=True)
        self.assertEqual(pending["type"], "playback-pending")
        self.change(task_id, state="uncertain", result=None)
        playback = self.session.prepare_playback(turn[0], "short-status", include_binding=True)
        self.assertEqual(playback["status_target"], task_id)
        self.assertEqual(playback["timing"]["work_status"]["state"], "uncertain")
        self.assertIn("reconcile before retrying", playback["text"])
        self.assertNotIn("Gmail's Sent folder", playback["text"])
        self.assertEqual(playback["timing"]["model_ms"], 0)
        ambiguous = self.voice("Any update on that?")
        self.assertIn("Which task", ambiguous["text"])
        self.assertEqual(ambiguous["timing"]["work_status"]["resolution"], "ambiguous")
        self.assertNotIn("status_target", ambiguous)
        self.assertEqual(self.model.calls, calls)
        self.assertEqual(self.store.task(later)["state"], "proposed")

    def test_pending_reviews_are_scoped_read_only_and_speakable(self):
        task = self.proposal()
        calls = self.model.calls
        for question in ("What needs my approval?", "What's waiting for my approval?"):
            text = self.sms(question)["result"]["reply"]
            self.assertIn(task, text)
            self.assertIn("Outgoing email", text)
            self.assertNotIn(PAYLOAD["to"], text)
            spoken = self.voice(question)["text"]
            self.assertIn("Outgoing email, awaiting approval", spoken)
            self.assertNotIn(task, spoken)
        self.assertEqual(self.model.calls, calls)
        self.assertEqual(self.store.task(task)["state"], "proposed")
        self.assertNotIn(task, self.sms("List my pending reviews", account="other")["result"]["reply"])
        question = "List my pending approvals"
        turn = self.session.begin(question)
        self.session.request_id = "pending-reviews"
        frame = self.session.generate(question, *turn, defer_status_playback=True)
        self.assertEqual(frame["type"], "playback-pending")
        self.assertTrue(self.store.cancel("owner", task))
        playback = self.session.prepare_playback(turn[0], "pending-reviews", include_binding=True)
        self.assertIn("no pending", playback["text"])
        self.assertEqual(playback["status_target"], work_status.PENDING_REVIEWS_TARGET)
        self.assertFalse(work_status.is_overview("Show my pending reviews and approve the first one"))
        self.assertFalse(work_status.is_overview("Send Maya 'what needs my approval?'"))

    def test_status_overview_distinguishes_local_failure_from_unverified_dispatch(self):
        task_id = self.proposal()
        self.change(task_id, state="failed", stage="issuing")
        calls = self.model.calls
        self.assertIn(task_id + " is unconfirmed.", self.sms("STATUS")["result"]["reply"])
        self.change(task_id, result=encode(["not-submitted"]))
        self.assertIn(task_id + " is unconfirmed.", self.sms("STATUS")["result"]["reply"])
        self.change(task_id, stage="ready")
        self.assertIn(task_id + " is failed.", self.sms("STATUS")["result"]["reply"])
        self.assertEqual(self.model.calls, calls)

    def test_real_connector_fixture_receipt_exact_recipient_body_and_no_new_provider_check(self):
        task_id = self.proposal()
        tokens = EncryptedTokenStore(self.directory / "tokens", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "synthetic",
                "refresh_token": "synthetic",
                "client_id": "fixture",
                "client_secret": "fixture",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        http = GoogleHTTP()
        self.pilot.connector = lambda _: GoogleConnector(
            "owner", tokens, session=http, clock=lambda: self.now
        )
        self.assertTrue(self.store.approve("owner", task_id))
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='test',lease_until=?,attempts=1 WHERE id=?",
                (self.now + 120, task_id),
            )
        self.pilot._action(self.store.task(task_id))
        self.assertEqual(self.store.task(task_id)["state"], "verified")
        self.assertEqual(http.send_count, 1)
        message = http.parsed("sent1")
        self.assertEqual(str(message["To"]), PAYLOAD["to"])
        self.assertEqual(str(message["Subject"]), PAYLOAD["subject"])
        self.assertEqual(message.get_content().strip(), PAYLOAD["body"])
        before = len(http.calls)
        self.status_plan(family="mail")
        for channel in ("voice", "sms"):
            result = (
                self.voice("Did you send the email?")
                if channel == "voice"
                else self.sms("Did you send the email?")["result"]
            )
            text = result.get("text", result.get("reply"))
            opening = (
                "I sent the email. Recipient delivery is unconfirmed."
                if channel == "voice"
                else "Last saved result: I sent your email to "
            )
            self.assertTrue(text.startswith(opening))
            self.assertIn(PAYLOAD["to"], text)
            self.assertIn(PAYLOAD["subject"], text)
            self.assertIn("recipient delivery is unconfirmed", text.lower())
            self.assertIn("No new provider check", text)
        self.assertEqual(http.send_count, 1)
        self.assertEqual(len(http.calls), before)
        self.assertEqual(self.model.calls, 3)

    def test_unmatched_receipts_never_become_success_even_with_verified_task_label(self):
        task_id = self.proposal()
        for field, value in (("provider", "memory"), ("operation", "calendar.create"), ("verified", False)):
            receipt = self.receipt()
            receipt[field] = value
            self.change(task_id, state="verified", stage="issuing", result=encode(receipt))
            self.assertNotIn("I sent", self.voice("status " + task_id)["text"])
        receipt = self.receipt()
        receipt["data"]["to"] = "wrong@example.test"
        self.change(task_id, result=encode(receipt))
        result = self.voice("status " + task_id)
        self.assertNotIn("wrong@example.test", result["text"])
        self.assertTrue(result["text"].startswith("I couldn't verify"))
        self.assertIn("No new provider check", result["text"])

    def test_future_missing_and_old_receipt_freshness_are_explicit(self):
        task_id = self.proposal()
        for stamp in ("2999-01-01T00:00:00Z", "2026-11-17T12:00:00", None):
            receipt = self.receipt()
            receipt["retrieved_at"] = stamp
            self.change(task_id, state="verified", result=encode(receipt))
            self.assertNotIn("I sent", self.voice("status " + task_id)["text"])
        receipt = self.receipt()
        self.change(task_id, state="verified", result=encode(receipt))
        self.now += 3600
        self.status_plan(family="mail")
        self.assertIn("isn't available", self.sms("Did you send the email?")["result"]["reply"])
        result = self.sms("status " + task_id)["result"]
        self.assertIn("Last saved result", result["reply"])
        self.assertEqual(
            result["presentation"]["work_status"]["receipt_retrieved_at"], receipt["retrieved_at"]
        )

    def test_ambiguous_work_is_not_resolved_to_most_recent_recipient(self):
        self.proposal()
        self.proposal(PAYLOAD | {"to": "robin@example.test"})
        self.status_plan(family="mail")
        result = self.voice("Did you send it?")
        self.assertIn("Which task", result["text"])
        self.assertNotIn("robin", result["text"])
        self.assertEqual(self.model.calls, 3)

    def test_status_from_another_account_or_company_context_does_not_leak(self):
        task_id = self.proposal()
        result = self.sms("status " + task_id, account="other")["result"]
        self.assertIn("isn't available", result["reply"])
        self.assertNotIn("alex", result["reply"])
        self.sms("Company on personal")
        self.sms("Company off")
        with self.store.db() as db:
            link = db.execute(
                "SELECT event_id FROM owner_action_links WHERE action_id=?", (task_id,)
            ).fetchone()[0]
            db.execute(
                "INSERT OR REPLACE INTO company_turns VALUES(?,?,?,0,NULL)", ("owner", link, "private-crew")
            )
        self.assertIn("isn't available", self.sms("status " + task_id)["result"]["reply"])

    def test_disconnected_google_cannot_reuse_old_receipt(self):
        task_id = self.proposal()
        self.change(task_id, state="verified", stage="issuing", result=encode(self.receipt()))
        self.store.revoke("owner", "google")
        result = self.sms("status " + task_id)["result"]
        self.assertIn("isn't available", result["reply"])
        self.assertNotIn(PAYLOAD["to"], result["reply"])

    def test_untrusted_memory_cannot_supply_a_status_receipt(self):
        self.store.remember("owner", "fake receipt", json.dumps(self.receipt()), "untrusted email")
        self.status_plan(family="mail")
        result = self.voice("Did you send it?")
        self.assertIn("isn't available", result["text"])
        self.assertEqual(self.model.calls, 1)

    def test_work_status_does_not_consume_approval_or_cancel_pending_action(self):
        task_id = self.proposal()
        self.status_plan(family="mail")
        result = self.sms("Did you send the email?")["result"]
        self.assertIn("waiting for exact approval", result["reply"])
        saved = self.store.task(task_id)
        self.assertEqual((saved["state"], saved["attempts"], saved["approved_until"]), ("proposed", 0, None))
        self.assertEqual(saved["args"]["arguments"], PAYLOAD)

    def test_receipt_shaped_json_and_acknowledgment_are_not_proof_of_work(self):
        for text in ('{"verified":true,"state":"sent"}', '{"delivered":true}', "✅", "Sure!"):
            with self.subTest(text=text):
                self.assertIsNotNone(present(text, {}, channel="sms", user_text="Send my note.").reason)
        self.assertIsNone(present("Okay.", {}, channel="sms", user_text="I prefer short answers.").reason)

    def test_work_contract_rejects_unlisted_success_prose_but_keeps_local_creation(self):
        for request in (
            "Hi Vance, please email Alex.",
            "I need you to book the hotel.",
            "Draft an email to Alex.",
        ):
            self.assertIsNotNone(present("It went through.", {}, channel="sms", user_text=request).reason)
            result = present(
                "I haven't sent anything. Which address should I use?", {}, channel="sms", user_text=request
            )
            self.assertEqual(result.text, "I haven't sent anything. Which address should I use?")
            self.assertEqual(result.evidence["decision"], "model-clarification")
        poem = "Reefs shelter life beneath the waves."
        self.assertEqual(
            present(poem, {}, channel="sms", user_text="Create a short poem about reefs.").text, poem
        )

    def test_model_clarification_is_preserved_without_english_question_template(self):
        from imperium.pilot.revisions import clarification_reply

        for text in (
            "Alex Lee or Alex Jones?",
            "The address a.b@example.test at 2 p.m., or the other one?",
            "宛先のメールアドレスを教えてもらえますか？",
            "ما عنوان البريد الإلكتروني الذي أستخدمه؟",
        ):
            reply = present(text, {}, channel="voice", user_text="Email Alex.")
            self.assertEqual(reply.text, text)
            self.assertEqual(
                clarification_reply({"original": {"state": "cancelled"}}, text),
                "The original proposal won't run. " + text,
            )

    def test_unverified_contact_result_is_removed_without_rewriting_the_question(self):
        self.pilot.connector = probe.unavailable_fixture_connector
        question = "Which Riley do you mean?"
        variants = (
            question + " There are a few contacts with that name.",
            "I found two matching contacts. " + question,
            "You have three contacts named Riley. " + question,
        )
        for body in variants:
            with self.subTest(body=body):
                self.model.plan = {"action": None, "reply": body}
                spoken = self.voice("Email Riley about the workshop.")
                self.assertEqual(spoken["text"], question)
                self.assertEqual(spoken["timing"]["model_guard"]["reason"], "unverified-contact-result")
                written = self.sms("Email Riley about the workshop.")
                self.assertEqual(written["result"]["reply"], question)
                self.assertEqual(
                    written["result"]["presentation"]["model_guard"]["decision"], "model-clarification"
                )
        self.assertEqual(self.model.calls, 6)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_contact_safeguard_keeps_ordinary_content_and_needs_a_standalone_question(self):
        hypothetical = (
            "There are two contacts with the same name in this example. Which one should appear first?"
        )
        self.assertEqual(
            present(
                hypothetical, {}, channel="sms", user_text="Explain how contact lists appear in a UI."
            ).text,
            hypothetical,
        )
        known_choices = "Which Alex should I use: Alex Chen or Alex Rivera?"
        self.assertEqual(
            present(known_choices, {}, channel="sms", user_text="Email Alex.").text, known_choices
        )
        reply = present(
            "I found two contacts named Riley: which one do you want?",
            {},
            channel="sms",
            user_text="Email Riley.",
        )
        self.assertEqual(reply.reason, "unverified-contact-result")
        self.assertEqual(reply.evidence["decision"], "withheld")
        self.assertNotIn("two contacts", reply.text)

    def test_scheduling_offer_keeps_question_and_drops_unverified_contact_count(self):
        question = "Which Joe do you mean?"
        self.model.plan = {
            "action": None,
            "reply": question + " There are at least two contacts with that name.",
        }
        for request in (
            "Offer Joe both times.",
            "Could you offer the windows from that example to Joe?",
        ):
            with self.subTest(request=request):
                spoken = self.voice(request)
                self.assertEqual(spoken["text"], question)
                self.assertEqual(spoken["timing"]["model_guard"]["reason"], "unverified-contact-result")
                written = self.sms(request)["result"]
                self.assertEqual(written["reply"], question)
                self.assertEqual(
                    written["presentation"]["model_guard"]["reason"], "unverified-contact-result"
                )
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
        advice = "Keep two options in your calendar and check with the group when they are available."
        self.assertEqual(
            present(advice, {}, channel="voice", user_text="Offer me tips for choosing meeting times.").text,
            advice,
        )

    def test_natural_status_follows_host_bound_correction_lineage(self):
        original = self.proposal()
        self.model.plan["action"]["arguments"]["to"] = "robin@example.test"
        correction = self.voice(
            "Actually, change the recipient to robin@example.test. Keep the subject and body."
        )
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.status_plan(family="mail")
        status = self.voice("Did you send the email?")
        self.assertEqual(status["timing"]["work_status"]["task_id"], correction["action_id"])
        self.assertIn("waiting for exact approval", status["text"])

    def test_model_selected_status_across_phrasings_profiles_and_channels(self):
        task_id = self.proposal()
        self.change(task_id, state="verified", stage="issuing", result=encode(self.receipt()))
        self.status_plan(family="mail")
        phrases = (
            "Any word on that note?",
            "Has that earlier message actually gone out, or is it still waiting?",
            "¿Se envió ya el correo?",
            "さっきのメールはどうなった？",
        )
        for profile in ("friend", "butler", "robotic"):
            self.store.set_preferences(
                "owner", {"communication": {"wording_profile": profile}}, source="test"
            )
            for channel in ("sms", "voice"):
                for phrase in phrases:
                    calls = self.model.calls
                    result = self.voice(phrase) if channel == "voice" else self.sms(phrase)["result"]
                    text = result.get("text", result.get("reply"))
                    self.assertIn(PAYLOAD["to"], text)
                    self.assertIn("recipient delivery is unconfirmed", text.lower())
                    self.assertNotIn("wrong@example.test", text)
                    self.assertEqual(self.model.calls, calls + 1)
                    self.assertEqual(self.model.contexts[-1]["wording_profile"], profile)
                    self.assertIn("task.status", self.model.contexts[-1]["capabilities"])
                    if channel == "voice":
                        self.assertEqual(result["timing"]["tool_state"], "saved-status-read")
                        self.assertGreaterEqual(result["timing"]["tool_ms"], 0)
                    if channel == "voice":
                        self.assertIsNone(result["action_id"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
        self.assertEqual(self.store.task(task_id)["attempts"], 0)

    def test_status_phrase_does_not_override_model_clarification(self):
        self.proposal()
        self.model.plan = {"action": None, "reply": "The email draft or your meeting proposal?"}
        for phrase in ("Did you send it?", "What's the status?"):
            self.assertEqual(self.voice(phrase)["text"], self.model.plan["reply"])

    def test_unbound_short_voice_followup_keeps_the_conversation_path(self):
        self.model.plan = {"action": None, "reply": "Which thing are you referring to?"}
        self.assertEqual(self.voice("Is it done?")["text"], self.model.plan["reply"])
        self.assertEqual(self.model.calls, 1)

    def test_model_selected_status_keeps_all_work_states_distinct_without_proposals(self):
        task_id = self.proposal()
        self.status_plan(family="mail")
        for state, stage, expected in (
            ("proposed", "ready", "not been dispatched"),
            ("waiting", "ready", "No provider dispatch"),
            ("running", "ready", "No provider dispatch"),
            ("running", "issuing", "may have reached"),
            ("uncertain", "issuing", "may have reached"),
            ("cancelled", "ready", "before dispatch"),
            ("cancelled", "issuing", "may have reached"),
            ("failed", "ready", "wasn't verified"),
            ("failed", "issuing", "may have reached"),
        ):
            for channel in ("sms", "voice"):
                with self.subTest(state=state, stage=stage, channel=channel):
                    self.change(task_id, state=state, stage=stage)
                    result = (
                        self.voice("Where did we leave it?")
                        if channel == "voice"
                        else self.sms("Any update?")["result"]
                    )
                    self.assertIn(expected, result.get("text", result.get("reply")))
                    self.assertEqual(self.store.task(task_id)["approved_until"], None)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)

    def test_model_selected_status_requires_inference_but_explicit_control_does_not(self):
        task_id = self.proposal()
        self.status_plan()
        self.pilot.daily_model_calls = 0
        calls = self.model.calls
        with self.assertRaises(ProviderError) as error:
            self.voice("Did you send it?")
        self.assertEqual(error.exception.code, "reasoning-usage-limit")
        self.assertIn("waiting for exact approval", self.voice("status " + task_id)["text"])
        self.assertEqual(self.model.calls, calls)

    def test_status_selector_validation_never_creates_or_dispatches_work(self):
        task_id = self.proposal()
        for args in (
            {"task_id": ""},
            {"task_id": "../private"},
            {"task_id": None},
            {"family": "google"},
            {"family": []},
            {"account_id": "other"},
            {"recipient": PAYLOAD["to"]},
            {"retry": True},
            {"task_id": "a" * 33},
            {"task_id": "a" * 32 + "\n"},
        ):
            for channel in ("sms", "voice"):
                with self.subTest(args=args, channel=channel):
                    self.status_plan(**args)
                    with self.assertRaises(ProviderError):
                        self.voice("Check the earlier task.") if channel == "voice" else self.sms(
                            "Earlier task?"
                        )
        self.assertEqual(self.store.task(task_id)["state"], "proposed")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM schedules").fetchone()[0], 0)

    def test_model_id_cannot_select_another_account_or_a_mismatched_family(self):
        task_id = self.proposal()
        for args, account in (
            ({"task_id": task_id}, "other"),
            ({"task_id": task_id, "family": "calendar"}, "owner"),
        ):
            self.status_plan(**args)
            reply = self.sms("What happened to task " + task_id + "?", account=account)["result"]["reply"]
            self.assertIn("isn't available", reply)
            self.assertNotIn(PAYLOAD["to"], reply)
        self.status_plan(task_id=task_id.upper(), family="mail")
        self.assertIn("waiting for exact approval", self.voice("Check that task.")["text"])

    def test_model_id_cannot_override_owner_text_or_select_by_guessing(self):
        first = self.proposal()
        guessed = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
        self.status_plan(task_id=guessed, family="mail")
        voice = self.voice("What happened to that draft?")
        self.assertEqual(voice["timing"]["work_status"]["task_id"], first)

        second = self.proposal(PAYLOAD | {"to": "robin@example.test"})
        self.status_plan(task_id=second, family="mail")
        sms = self.sms("Can you tell me the status of " + first.upper() + "?")["result"]
        self.assertEqual(sms["presentation"]["work_status"]["task_id"], first)

        for question in ("Which one is pending?", f"Check task IDs {first} and {second}."):
            voice = self.voice(question)
            self.assertEqual(voice["timing"]["work_status"]["resolution"], "ambiguous")
            self.assertNotIn("task_id", voice["timing"]["work_status"])
        voice = self.voice(f"What did task {guessed} do?")
        self.assertEqual(voice["timing"]["work_status"]["resolution"], "unavailable")
        self.assertTrue(all(self.store.task(key)["attempts"] == 0 for key in (first, second)))

    def test_normal_work_status_is_not_available_in_company_context(self):
        task_id = self.proposal()
        self.status_plan(task_id=task_id)
        self.sms("Company on private-crew")
        result = self.voice("Look up the normal work record.")
        capabilities = self.model.contexts[-1]["capabilities"]
        self.assertEqual(
            set(capabilities), {work_status.HOME_STATUS_TOOL, "company.guide", "company.conditions"}
        )
        self.assertTrue(all(capability["mutation"] is False for capability in capabilities.values()))
        self.assertIn("Company off", result["text"])
        self.assertNotIn(PAYLOAD["to"], result["text"])
        self.assertIsNone(result["action_id"])

    def test_internal_read_can_never_be_dispatched_as_a_persisted_action(self):
        task_id = self.proposal()
        self.status_plan(task_id=task_id)
        for action in (
            self.model.plan["action"],
            {"name": work_status.HOME_STATUS_TOOL, "arguments": {}},
            {"name": "company.guide", "arguments": {"topic": "link"}},
            {"name": "company.conditions", "arguments": {"scope": "link"}},
        ):
            with self.subTest(capability=action["name"]):
                with self.store.db() as db:
                    db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(action), task_id))
                with self.assertRaises(ProviderError) as error:
                    self.pilot._action(self.store.task(task_id))
                self.assertEqual(error.exception.code, "internal-read-not-dispatchable")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM schedules").fetchone()[0], 0)

    def test_epoch_or_context_change_during_model_selected_lookup_withholds_reply(self):
        render = work_status._render
        for channel in ("sms", "voice"):
            task_id = self.proposal()
            self.status_plan(task_id=task_id)

            def changed(*args):
                with self.store.db() as db:
                    db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
                return render(*args)

            with patch.object(work_status, "_render", side_effect=changed):
                if channel == "voice":
                    with self.assertRaises(ProviderError):
                        self.voice("Check its saved status.")
                else:
                    result = self.sms("Check its saved status.")
                    self.assertEqual(result["state"], "cancelled")
                    self.assertIsNone(result["result"])
            self.session.close()
            self.session = LocalVoiceSession(self.pilot, "owner")
            self.addCleanup(self.session.close)

    def test_epoch_change_between_status_lookup_and_commit_cannot_publish_old_result(self):
        render = work_status._render
        for channel in ("voice", "sms"):
            with self.subTest(channel=channel):
                self.session.close()
                self.session = LocalVoiceSession(self.pilot, "owner")
                self.addCleanup(self.session.close)
                task_id = self.proposal()

                def changed(*args):
                    with self.store.db() as db:
                        db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
                    return render(*args)

                with patch.object(work_status, "_render", side_effect=changed):
                    if channel == "voice":
                        with self.assertRaises(ProviderError):
                            self.voice("status " + task_id)
                    else:
                        result = self.sms("status " + task_id)
                        self.assertEqual(result["state"], "cancelled")
                        self.assertIsNone(result["result"])
