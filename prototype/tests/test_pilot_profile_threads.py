"""Persisted presentation across a real queue; synthetic model/provider only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.profiles import effective_profile, preview_profile
from imperium.pilot.store import STYLE_PREVIEW_REFERENCE, Store, identity, review_text, utc


class ReviewPresentationTests(unittest.TestCase):
    def test_calendar_review_labels_every_effect_field_and_escapes_display_controls(self):
        arguments = {
            "summary": "Crew\u202e review\u2028Friday",
            "start": "2026-11-01T01:30:00-05:00",
            "end": "2026-11-01T01:30:00-06:00",
            "timezone": "America/Chicago",
            "description": "First line\nCalendar: unrelated",
            "attendees": ["crew@example.test", "host@example.test"],
            "send_updates": "all",
            "calendar_id": "primary",
            "event_id": "fixture-event",
            "etag": '"r1"',
        }
        action = "a" * 32
        text = review_text("calendar.update", arguments, action, False, {}, "voice")
        lines = text.splitlines()
        displayed = dict(line.split(": ", 1) for line in lines if ": " in line and not line.startswith("> "))
        for key, label in (
            ("summary", "Title"),
            ("start", "Starts"),
            ("end", "Ends"),
            ("timezone", "Time zone"),
            ("calendar_id", "Calendar"),
            ("send_updates", "Send updates"),
            ("event_id", "Event ID"),
            ("etag", "Event version"),
        ):
            self.assertEqual(json.loads(displayed[label]), arguments[key])
        self.assertEqual(json.loads("[" + displayed["Invitees"] + "]"), arguments["attendees"])
        self.assertEqual(
            "\n".join(json.loads(line[2:]) for line in lines if line.startswith("> ")),
            arguments["description"],
        )
        self.assertNotIn("\u202e", text)
        self.assertNotIn("\u2028", text)
        self.assertIn("Requested by voice.", lines)
        self.assertTrue(lines[-1].startswith(f"Reply APPROVE {action}"))


class ProfileThreadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "pilot.sqlite3"
        self.store = Store(self.path)
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "a" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        self.calls, self.sent, self.effects = [], [], []
        self.plan = {"reply": "Which Joe do you mean? Please confirm the email address.", "action": None}
        self.error = None

        def respond(**context):
            self.calls.append(context)
            if self.error:
                raise self.error
            return self.plan, {"total_tokens": 10}

        def submit(**payload):
            self.sent.append(payload["body"])
            return "SM" + f"{len(self.sent):032x}"

        def execute(name, arguments, operation, authorized):
            self.assertTrue(authorized())
            self.effects.append((name, arguments, operation))
            return Evidence(
                "google",
                name,
                "synthetic-api-id",
                utc(self.store.clock()),
                {
                    "status": "verified-in-sent-mailbox",
                    "to": arguments["to"],
                    "subject": arguments["subject"],
                    "message_id": "synthetic-rfc-id",
                    "thread_id": "synthetic-thread",
                },
            )

        self.pilot = Pilot(
            self.store,
            reasoner=SimpleNamespace(respond=respond),
            sms_adapter=lambda _: SimpleNamespace(submit=submit),
            capabilities=CAPABILITIES,
            connector=lambda _: SimpleNamespace(execute=execute),
            daily_model_calls=50,
        )
        self.index = 0
        self.store.receive("owner", "link", self.store.begin_link("owner"))
        self.drain()
        self.sent.clear()

    def drain(self):
        for _ in range(100):
            if not self.pilot.run_once():
                return
        self.fail("queue did not drain")

    def say(self, text):
        self.index += 1
        self.store.receive("owner", "thread-" + str(self.index), text)
        self.drain()

    def test_whole_threads_preserve_exact_payload_and_authority_for_every_profile(self):
        for profile in ("butler", "robotic", "friend"):
            with self.subTest(profile=profile):
                prior = len(self.calls)
                self.say("style " + profile)
                self.say("preview style " + profile)
                self.assertEqual(len(self.calls), prior)
                self.assertEqual(self.sent[-1], preview_profile(profile))
                self.assertEqual(effective_profile(Store(self.path).account("owner")["preferences"]), profile)
                self.plan = {
                    "reply": "Which Joe do you mean? Please confirm the email address.",
                    "action": None,
                }
                self.say("Offer Joe a meeting")
                self.assertEqual(self.calls[-1]["wording_profile"], profile)
                self.assertEqual(self.calls[-1]["channel"], "sms")
                projected = [
                    row["content"] for row in self.calls[-1]["history"] if row["role"] == "assistant"
                ]
                self.assertNotIn(preview_profile(profile), projected)
                self.assertIn(STYLE_PREVIEW_REFERENCE, projected)
                self.assertFalse(self.effects)
                args = {
                    "to": "joe@example.test",
                    "subject": "Review",
                    "body": "Friday at 2:30 PM America/Chicago?",
                }
                self.plan = {"reply": "Draft prepared", "action": {"name": "gmail.send", "arguments": args}}
                self.say("Draft the exact email to joe@example.test")
                tasks = self.store.status("owner")["tasks"]
                action = next(t for t in tasks if t["kind"] == "action" and t["state"] == "proposed")
                saved = self.store.task(action["id"])
                self.assertEqual(saved["args"]["arguments"], args)
                self.assertIn("joe@example.test", self.sent[-1])
                self.assertIn("Friday at 2:30 PM America/Chicago?", self.sent[-1])
                self.assertIn('To: "joe@example.test"', self.sent[-1].splitlines())
                self.assertIn('Message: "Friday at 2:30 PM America/Chicago?"', self.sent[-1].splitlines())
                model_calls = len(self.calls)
                self.say("APPROVE " + action["id"])
                self.assertEqual(len(self.calls), model_calls)
                self.assertEqual(self.effects[-1][1], args)
                self.assertTrue(any("Confirmed in Gmail's Sent folder" in text for text in self.sent))
                self.assertEqual(self.store.task(action["id"])["result"]["external_id"], "synthetic-api-id")
                self.effects.clear()
                self.error = ProviderError("temporary-unknown", uncertain=True)
                self.say("Did that other operation finish?")
                self.assertIn("won't resend", self.sent[-1])
                self.error = None
                before = len(self.calls)
                self.say("Thanks")
                self.assertEqual(len(self.calls), before)
                self.assertNotIn("?", self.sent[-1])

    def test_text_pause_and_listen_leave_the_owner_space_and_preserve_review(self):
        args = {"to": "crew@example.test", "subject": "Rehearsal", "body": "Can you join on Friday?"}
        self.plan = {"reply": "", "action": {"name": "gmail.send", "arguments": args}}
        self.say("Draft a rehearsal email for the crew")
        action = next(task for task in self.store.status("owner")["tasks"] if task["kind"] == "action")
        model_calls = len(self.calls)
        for profile, pause, wait in (
            ("butler", "I'll give you a moment.", "Of course. What would you like me to change?"),
            ("robotic", "I'll wait.", "Paused. What should I change?"),
            ("friend", "Take your time.", "Okay, I'll pause. What should I change?"),
        ):
            self.say("style " + profile)
            for phrase, reply in (
                ("Hold on.", pause),
                ("Give me a second!", pause),
                ("Just listen.", pause),
                ("Wait.", wait),
                (
                    "Actually, let’s drop it.",
                    "I'll leave that topic here. To cancel pending work, use CANCEL followed by its task ID.",
                ),
            ):
                with self.subTest(profile=profile, phrase=phrase):
                    self.say(phrase)
                    self.assertEqual(self.sent[-1], reply)
                    self.assertEqual(len(self.calls), model_calls)
                    pending = self.store.task(action["id"])
                    self.assertEqual(pending["state"], "proposed")
                    self.assertEqual(pending["args"]["arguments"], args)
                    self.assertEqual(self.effects, [])
                    self.assertEqual(self.store.status("owner")["revisions"], [])
        self.say("APPROVE " + action["id"])
        self.assertEqual(self.effects, [("gmail.send", args, action["id"])])
        self.assertEqual(len(self.calls), model_calls)

    def test_sms_preview_keeps_its_exact_text_after_reopen_without_seeding_an_offer(self):
        sample = preview_profile("butler")
        self.say("Preview style Butler")
        self.assertEqual(self.sent[-1], sample)
        before = self.store.history("owner")
        self.pilot.store = self.store = Store(self.path)
        self.assertEqual(self.store.history("owner"), before)
        respond = self.pilot.reasoner.respond

        def plan_from_context(**context):
            if any(message["content"] == sample for message in context["history"]):
                self.plan = {
                    "reply": "I prepared the offer.",
                    "action": {
                        "name": "gmail.send",
                        "arguments": {
                            "to": "joe@example.test",
                            "subject": "Availability",
                            "body": "Can you meet Thursday at 12 or 2:30?",
                        },
                    },
                }
            return respond(**context)

        self.pilot.reasoner.respond = plan_from_context
        self.say("Offer Joe both times.")
        self.assertIn("confirm the email address", self.sent[-1])
        self.assertFalse(self.effects)
        with self.store.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM tasks WHERE kind='action'").fetchone())
        self.pilot.reasoner.respond = respond

        # Match provenance, so identical words in an ordinary answer retain their context.
        self.plan = {"reply": sample, "action": None}
        self.say("Show me the line from the rehearsal.")
        self.plan = {"reply": "That was the rehearsal line.", "action": None}
        self.say("What line did you just quote?")
        later = [row["content"] for row in self.calls[-1]["history"] if row["role"] == "assistant"]
        self.assertEqual(later.count(sample), 1)
        self.assertIn(STYLE_PREVIEW_REFERENCE, later)

    def test_sms_model_timeout_uses_profile_after_the_last_retry(self):
        now = self.store.clock()
        self.store.clock = lambda: now
        self.say("style butler")
        self.sent.clear()
        self.error = ProviderError("reasoning-deadline-exceeded", retryable=True)
        self.say("Tell me about the workshop.")
        task_id = identity("owner", "conversation", f"thread-{self.index}")
        notice = "The reply took longer than expected. Your request is queued for another attempt."
        self.assertEqual(self.sent, [notice])
        task = self.store.task(task_id)
        self.assertEqual((task["state"], task["attempts"]), ("waiting", 1))
        now += 2
        self.drain()
        self.assertEqual(self.sent, [notice])
        task = self.store.task(task_id)
        self.assertEqual((task["state"], task["attempts"]), ("waiting", 2))
        now += 4
        self.drain()
        self.assertEqual(self.sent, [notice, "I could not prepare a reply in time."])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.effects, [])
        tasks = self.store.status("owner")["tasks"]
        self.assertFalse(any(task["kind"] == "action" for task in tasks))
        task = self.store.task(task_id)
        self.assertEqual(
            (task["state"], task["error"], task["attempts"]), ("failed", "reasoning-deadline-exceeded", 3)
        )

    def test_sms_context_limit_asks_for_key_details_without_retrying(self):
        self.say("style butler")
        self.sent.clear()
        self.error = ProviderError("reasoning-context-limit")
        self.say("Tell me about the workshop.")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("repeat only the essential details", self.sent[0])
        self.assertEqual(self.effects, [])
        self.assertFalse(any(task["kind"] == "action" for task in self.store.status("owner")["tasks"]))

    def test_missing_reference_in_reduced_context_clarifies_over_text_and_voice(self):
        from imperium.pilot.local_voice import LocalVoiceSession
        from imperium.pilot.work_status import UNAVAILABLE

        self.plan = {
            "action": {"name": "task.status", "arguments": {}},
            "reply": "",
            "host_context_reduced": True,
        }
        self.say("What exact introduction did we settle on for the observatory briefing?")
        self.assertIn("which detail or task you mean?", self.sent[-1])
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Could you recall the wording we used?"
        generation, event_id, token = session.begin(text)
        reply = session.generate(text, generation, event_id, token)
        self.assertEqual(reply["text"], self.sent[-1])
        self.assertIsNone(reply["action_id"])
        self.plan.pop("host_context_reduced")
        self.say("Did you send the email we discussed?")
        self.assertEqual(self.sent[-1], UNAVAILABLE)
        self.assertEqual(self.effects, [])

    def test_reset_clears_channel_override_preserves_voice_and_rejects_stale_preferences(self):
        self.store.set_preferences(
            "owner",
            {
                "communication": {
                    "wording_profile": "friend",
                    "channel_profiles": {"sms": "butler", "voice": "robotic"},
                    "voice": {"speed": 0.8, "accent": "en-GB"},
                }
            },
        )
        self.say("style reset")
        settings = Store(self.path).account("owner")["preferences"]["communication"]
        self.assertEqual(settings["channel_profiles"], {})
        self.assertEqual(settings["voice"]["speed"], 0.8)
        self.assertEqual(settings["voice"]["accent"], "en-GB")
        epoch = self.store.account("owner")["epoch"]
        self.store.revoke("owner", "google")
        with self.assertRaisesRegex(ValueError, "preference-request-expired"):
            self.store.set_preferences(
                "owner", {"communication": {"wording_profile": "butler"}}, expected_epoch=epoch
            )


if __name__ == "__main__":
    unittest.main()
