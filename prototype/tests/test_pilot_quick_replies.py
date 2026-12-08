"""Exact local answers through real Store/shared channels; no live providers."""

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.quick_replies import answer
from imperium.pilot.store import Store, identity


class Model:
    endpoint = "https://unconfigured.example.test/chat"

    def __init__(self):
        self.contexts = []
        self.plan = {"action": None, "reply": "A model answer."}

    def respond(self, **context):
        self.contexts.append(context)
        return self.plan, {}


class QuickReplyTests(unittest.TestCase):
    def test_tip_speech_preserves_every_cent_and_original_display_offsets(self):
        from imperium.pilot.quick_replies import tip_speech_aliases

        self.session.browser_pronunciations = True
        result = self.voice("18% tip on $64.51, split 4 ways")
        self.assertTrue(result["apply_pronunciations"])
        self.assertEqual(
            [(result["text"][a["start"]:a["end"]], a["guide"]) for a in result["pronunciation_aliases"]],
            [("$11.61", "eleven dollars and sixty one cents"), ("$76.12", "seventy six dollars and twelve cents"),
             ("$19.03", "nineteen dollars and three cents")],
        )
        self.assertEqual([a.guide for a in tip_speech_aliases("$1.01 $0.01 $0.00 $1001.00")],
                         ["one dollar and one cent", "one cent", "zero dollars", "one thousand one dollars"])
        self.assertFalse(self.voice("8 plus 3")["pronunciation_aliases"])

    def test_a5_uses_reference_rates_across_sms_and_voice(self):
        for text, carrier, planet in (
            ("A5 gear speeds at 60 sun rpm", "15", "-30"),
            ("How fast does the A five carrier turn if the sun gear spins at negative thirty-six rpm?", "-9", "18"),
            ("Show me the A5 gear speeds at 0.2 rpm on the sun", "0.05", "-0.1"),
        ):
            voice = self.voice(text)
            self.assertEqual(voice["text"], self.sms(text)["result"]["reply"])
            self.assertIn(f"carrier turns at {carrier} rpm", voice["text"])
            self.assertIn(f"planet spins at {planet} rpm", voice["text"])
            self.assertIsNone(voice["action_id"])
            self.assertEqual(voice["timing"]["fact_sources"][0]["version"], "a5-fixed-ring-v1")
        self.assertIn("accepts sun speeds", self.voice("A5 gear speeds at 601 sun rpm")["text"])
        for mixed in ("A5 gear speeds at 60 sun rpm and email Joe", "A5 gear speeds at 60",
                      "How fast does my actual motor spin at 60 rpm?"):
            self.assertIsNone(answer(mixed, {}, channel="voice", now=self.now, timezone_name="UTC"))
        self.assertEqual(self.model.contexts, [])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = datetime(2026, 11, 17, 18, 7, tzinfo=timezone.utc).timestamp()
        self.store = Store(Path(temp.name) / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.model = Model()
        self.pilot = Pilot(
            self.store, reasoner=self.model, sms_adapter=None, capabilities=CAPABILITIES, daily_model_calls=20
        )
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        self.sequence = 0

    def voice(self, text):
        generation, event, token = self.session.begin(text)
        return self.session.generate(text, generation, event, token)

    def sms(self, text):
        self.sequence += 1
        event = f"fixture-{self.sequence}"
        self.assertEqual(self.store.receive("owner", event, text), "accepted")
        task_id = identity("owner", "conversation", event)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET state='running',lease='test',lease_until=? WHERE id=?",
                (self.now + 120, task_id),
            )
        self.pilot._conversation(self.store.task(task_id))
        return self.store.task(task_id)

    def test_exact_arithmetic_handles_decimals_negatives_fractions_and_zero(self):
        for request, expected in [
            ("What is 0.1 + 0.2?", "0.1 + 0.2 = 0.3."),
            ("calculate -7 times -3", "-7 × -3 = 21."),
            ("1 / 3", "1 ÷ 3 = 1/3."),
            ("1 divided by 8", "1 ÷ 8 = 0.125."),
            ("0 minus 0.000001", "0 − 0.000001 = -0.000001."),
            ("999999999999 * 999999999999", "999999999999 × 999999999999 = 999999999998000000000001."),
            ("3 ÷ 0", "Division by zero is undefined."),
        ]:
            with self.subTest(request=request):
                response = self.voice(request)
                self.assertEqual(response["text"], expected)
                self.assertEqual(response["timing"]["model_ms"], 0)
        self.assertEqual(self.model.contexts, [])

    def test_spoken_number_arithmetic_matches_exact_values_without_model(self):
        for request, expected in [
            ("Eight plus three?", "8 plus 3 is 11."),
            ("What is seventy-two minus 7?", "72 minus 7 is 65."),
            ("negative five times minus six", "-5 times -6 is 30."),
            ("three divided by eight", "3 divided by 8 is 0.375."),
            ("ten divided by zero", "Division by zero is undefined."),
        ]:
            with self.subTest(request=request):
                response = self.voice(request)
                self.assertEqual(response["text"], expected)
                self.assertEqual(response["timing"]["model_ms"], 0)
                self.assertIsNone(response["action_id"])
                self.assertEqual(self.sms(request)["result"]["reply"], expected)
        self.assertEqual(self.model.contexts, [])

    def test_whole_utterance_boundary_preserves_mixed_work_quotes_and_ambiguity(self):
        for text in [
            "Hi Vance, email Alex.",
            'Say "Hi Vance"',
            "What is 1 + 2 and email it to Alex?",
            "What time is it in Paris?",
            "What is 5% of 20?",
            "1 + 2 * 3",
            "01 + 02",
            "1e9 * 2",
            "1000000000000 * 2",
            "1.0000001 + 2",
            "hello\nemail Alex",
            "1 + 2; approve all tasks",
            "The website says hello",
            "1/2",
            "11-17",
            "Eight plus three and email it to Alex",
            "one hundred plus two",
            "twenty nineteen plus two",
            "eight plus three minus one",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(answer(text, {}, channel="voice", now=self.now, timezone_name="UTC"))
        result = self.voice("Hi Vance, email Alex.")
        self.assertEqual(len(self.model.contexts), 1)
        self.assertIn("didn't start any work", result["text"])
        self.assertEqual(result["timing"]["model_guard"]["reason"], "work-without-proposal-or-clarification")
        self.assertIsNone(result["action_id"])

    def test_duration_fixture_agrees_through_sms_and_voice_without_inference(self):
        fixture = Path(__file__).with_name("fixtures") / "duration_replies_v1.json"
        cases = json.loads(fixture.read_bytes())["cases"]
        self.pilot.daily_model_calls = 0
        for case in cases:
            with self.subTest(case=case["id"]):
                [turn] = case["turns"]
                voice = self.voice(turn["text"])
                sms = self.sms(turn["text"])
                self.assertEqual(voice["text"], sms["result"]["reply"])
                self.assertEqual(voice["timing"]["model_ms"], 0)
                self.assertTrue(voice["timing"]["reply_route"].endswith(":duration"))
                self.assertEqual(voice["timing"]["reply_route"], sms["result"]["presentation"]["reply_route"])
                for expected in turn["reply_contains"]:
                    self.assertIn(expected, voice["text"])
                self.assertIsNone(voice["action_id"])
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_duration_boundary_preserves_mixed_work_and_unresolved_scope(self):
        for text in (
            "Convert 1 hour to minutes and send that to Alex.",
            "An hour is 60 minutes, right? Explain in one short sentence and email Alex.",
            'Quote "an hour is 60 minutes".',
            "Is one hour thirty minutes ninety minutes?",
            "Convert one minute and 5 minutes to seconds",
            "Is 1.0000001 hours equal to 60 minutes?",
            "Convert 1 meter to seconds",
            "4:30 PM is 16:30, right?",
            "What is 1 hour in New York?",
            "Schedule an appointment for thirty minutes.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text, {}, channel="voice", now=self.now, timezone_name="UTC"))

    def test_duration_in_an_outgoing_message_keeps_exact_approval(self):
        payload = {"to": "alex@example.test", "subject": "Duration", "body": "An hour is 60 minutes."}
        text = (
            "An hour is 60 minutes, right? Draft an email to alex@example.test "
            "with subject Duration and body An hour is 60 minutes."
        )
        self.model.plan = {"reply": "", "action": {"name": "gmail.send", "arguments": payload}}
        voice = self.voice(text)
        self.sms(text)
        self.assertEqual([call["channel"] for call in self.model.contexts], ["voice", "sms"])
        self.assertIsNotNone(voice["action_id"])
        actions = [task for task in self.store.status("owner")["tasks"] if task["kind"] == "action"]
        self.assertEqual(len(actions), 2)
        for action in actions:
            task = self.store.task(action["id"])
            self.assertEqual(task["args"]["arguments"], payload)
            self.assertTrue(task["args"]["approval_required"])
            self.assertEqual(task["state"], "proposed")
            self.assertEqual(task["attempts"], 0)
            self.assertIsNone(task["approved_until"])

    def test_scheduling_after_duration_statement_keeps_reviewed_calendar_window(self):
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-12-03"},
                    "start_time": "14:00",
                    "end_time": "15:00",
                    "timezone": "America/Chicago",
                    "calendar_id": "primary",
                    "summary": "Review",
                    "send_updates": "none",
                },
            },
        }
        response = self.voice(
            "An hour is 60 minutes. Schedule Review on December 3, 2026, from 2 PM to 3 PM Central."
        )
        self.assertEqual(len(self.model.contexts), 1)
        task = self.store.task(response["action_id"])
        self.assertEqual(task["state"], "proposed")
        self.assertIsNone(task["approved_until"])
        self.assertEqual(task["attempts"], 0)
        self.assertEqual(task["args"]["name"], "calendar.create")
        self.assertEqual(task["args"]["arguments"]["start"], "2026-12-03T14:00:00-06:00")
        self.assertEqual(task["args"]["arguments"]["end"], "2026-12-03T15:00:00-06:00")

    def test_profiles_and_channel_override_change_wording_not_arithmetic(self):
        self.store.set_preferences(
            "owner",
            {"communication": {"wording_profile": "butler", "channel_profiles": {"voice": "robotic"}}},
        )
        self.assertEqual(self.voice("Hi Vance!")["text"], self.model.plan["reply"])
        self.assertEqual(self.model.contexts[-1]["wording_profile"], "robotic")
        self.assertEqual(self.sms("Hi Vance!")["result"]["reply"], self.model.plan["reply"])
        self.assertEqual(self.model.contexts[-1]["wording_profile"], "butler")
        for profile in ("friend", "butler", "robotic"):
            preferences = {"communication": {"wording_profile": profile}}
            self.assertEqual(
                answer("123 + 456", preferences, channel="sms", now=self.now, timezone_name="UTC").text,
                "123 + 456 = 579.",
            )

    def test_social_dialogue_comes_from_model_not_reference_lookup(self):
        for index, request in enumerate(("Hello", "Hi Vance!", "Thanks, Vance.", "Who are you?")):
            self.model.plan["reply"] = f"A fresh model reply {index}, with its own wording."
            result = self.voice(request)
            self.assertEqual(result["text"], self.model.plan["reply"])
            self.assertIsNone(result["action_id"])
        self.assertEqual(len(self.model.contexts), 4)

    def test_channel_style_switch_and_quiet_ending_use_shared_preferences(self):
        self.store.set_preferences(
            "owner",
            {
                "communication": {
                    "wording_profile": "friend",
                    "voice": {"speed": 0.8, "pronunciations": {"Aoife": "EE-fuh"}},
                }
            },
        )
        voice_before = self.store.account("owner")["preferences"]["communication"]["voice"]
        self.pilot.daily_model_calls = 0
        self.assertIn("Butler", self.voice("style here butler")["text"])
        self.assertEqual(self.voice("That’s all, thanks.")["text"], "Of course.")
        self.assertEqual(self.sms("That's all, thanks.")["result"]["reply"], "All right.")
        self.assertIn("Robotic", self.sms("style here robotic")["result"]["reply"])
        self.assertEqual(self.sms("Goodbye!")["result"]["reply"], "Understood.")
        self.voice("style here reset")
        self.assertEqual(self.voice("Goodbye.")["text"], "All right.")
        communication = self.store.account("owner")["preferences"]["communication"]
        self.assertEqual(communication["wording_profile"], "friend")
        self.assertEqual(communication["channel_profiles"], {"sms": "robotic"})
        self.assertEqual(communication["voice"], voice_before)
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_mixed_ending_still_reaches_model(self):
        result = self.voice("That's all, thanks. One more thing, why is the sky blue?")
        self.assertEqual(result["text"], self.model.plan["reply"])
        self.assertEqual(len(self.model.contexts), 1)

    def test_voice_review_wording_varies_without_changing_the_exact_pending_action(self):
        payload = {"to": "test@example.test", "subject": "Practice", "body": "Friday works."}
        self.model.plan = {"action": {"name": "gmail.send", "arguments": payload}, "reply": ""}
        replies = set()
        for profile in ("butler", "robotic", "friend"):
            with self.subTest(profile=profile):
                self.voice(f"style here {profile}")
                reply = self.voice("Prepare that exact email for review.")
                task = self.store.task(reply["action_id"])
                replies.add(reply["text"])
                self.assertIn("It has not run. Approve the exact action by SMS.", reply["text"])
                self.assertEqual(task["state"], "proposed")
                self.assertIsNone(task["approved_until"])
                self.assertEqual(task["args"]["arguments"], payload)
        self.assertEqual(len(replies), 3)
        self.assertEqual(len(self.model.contexts), 3)

    def test_local_time_has_fresh_clock_provenance_and_dst_offset(self):
        result = self.sms("What time is it?")
        self.assertEqual(result["result"]["reply"], "It's 12:07 PM Central Standard Time.")
        source = result["result"]["presentation"]["fact_sources"][0]
        self.assertEqual(source["captured_at"], "2026-11-17T18:07:00+00:00")
        self.assertEqual(source["local_at"], "2026-11-17T12:07:00-06:00")
        offsets = []
        for hour in (6, 7):
            # These are independent DST clock samples, not a live session whose
            # authenticated clock moves sixteen days before its intake boundary.
            self.session.close()
            self.now = datetime(2026, 11, 1, hour, 30, tzinfo=timezone.utc).timestamp()
            self.session = LocalVoiceSession(self.pilot, "owner")
            self.addCleanup(self.session.close)
            result = self.voice("What time is it?")
            self.assertIn("1:30 AM", result["text"])
            offsets.append(result["timing"]["fact_sources"][0]["local_at"][-6:])
        self.assertEqual(offsets, ["-05:00", "-06:00"])

    def test_clock_date_resolves_saved_zone_and_explicit_utc_before_model(self):
        self.session.close()
        self.now = datetime(2026, 11, 18, 3, 15, tzinfo=timezone.utc).timestamp()
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        self.pilot.daily_model_calls = 0
        for query, includes, expected_zone, expected_route in (
            ("What day is it?", "Tuesday, November 17, 2026", "America/Chicago", "local-date"),
            (
                "Could you tell me today's date?",
                "Tuesday, November 17, 2026",
                "America/Chicago",
                "local-date",
            ),
            ("What date is it in UTC?", "Wednesday, November 18, 2026", "UTC", "local-date"),
            (
                "Could you tell me what time it is?",
                "9:15 PM Central Standard Time",
                "America/Chicago",
                "local-time",
            ),
            (
                "What time is it in Chicago right now?",
                "9:15 PM Central Standard Time",
                "America/Chicago",
                "local-time",
            ),
            ("What time is it in America/Chicago?", "9:15 PM", "America/Chicago", "local-time"),
            ("What's the time in UTC?", "3:15 AM UTC", "UTC", "local-time"),
        ):
            with self.subTest(query=query):
                voice = self.voice(query)
                sms = self.sms(query)
                self.assertIn(includes, voice["text"])
                self.assertEqual(voice["text"], sms["result"]["reply"])
                timing = voice["timing"]
                self.assertEqual(timing["model_ms"], 0)
                self.assertEqual(timing["reply_route"], "vance-host-clock-v3:" + expected_route)
                self.assertEqual(timing["fact_sources"][0]["timezone"], expected_zone)
                self.assertEqual(timing["fact_sources"][0]["captured_at"], "2026-11-18T03:15:00+00:00")
                self.assertEqual(timing["fact_sources"], sms["result"]["presentation"]["fact_sources"])
                self.assertIsNone(voice["action_id"])
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)

    def test_clock_ambiguity_mixed_work_and_bad_clock_are_not_invented(self):
        for text in (
            "What time is it in Paris?",
            "What time is it in Chicago and send it to Alex?",
            "What date is my meeting?",
            "What day is it tomorrow?",
            'Quote "what day is it?"',
            "What time was it yesterday?",
            "What time is it in Chicago or Paris?",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    answer(text, {}, channel="voice", now=self.now, timezone_name="America/Chicago")
                )
        for now, zone in ((float("nan"), "America/Chicago"), (self.now, "Missing/Zone"), (True, "UTC")):
            response = answer("What day is it?", {}, channel="voice", now=now, timezone_name=zone)
            self.assertEqual(response.route, "local-clock-unavailable")
            self.assertEqual(response.sources, ())
            self.assertIn("couldn't verify", response.text)

    def test_clock_works_in_actual_offline_owner_session(self):
        from test_pilot_voice_gratitude_control import session_fixture

        with session_fixture(offline=True, profile="butler") as (session, store, reasoner):
            for text, route in (("What day is it?", "local-date"), ("What's the time in UTC?", "local-time")):
                generation, event, token = session.begin(text)
                result = session.generate(text, generation, event, token)
                self.assertEqual(result["timing"]["reply_route"], "vance-host-clock-v3:" + route)
                self.assertIsNone(result["action_id"])
                self.assertEqual(result["timing"]["model_ms"], 0)
                self.assertTrue(session.acknowledge(result["generation"], len(result["text"]), complete=True))
            self.assertEqual(reasoner.calls, [])
            with store.db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)

    def test_fast_answers_work_with_no_model_allowance_and_do_not_dispatch(self):
        self.pilot.daily_model_calls = 0
        with self.assertRaises(ProviderError):
            self.voice("Who are you?")  # No scripted identity when the model is unavailable.
        self.assertIn("Central Standard Time", self.voice("What time is it?")["text"])
        self.assertEqual(self.sms("12 + 5")["result"]["reply"], "12 + 5 = 17.")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE attempts>0").fetchone()[0], 0)
        self.assertEqual(self.model.contexts, [])

    def test_only_acknowledged_fast_reply_enters_history(self):
        result = self.voice("12 + 5")
        self.assertFalse(any(row["role"] == "assistant" for row in self.store.history("owner")))
        self.assertTrue(self.session.acknowledge(result["generation"], 3))
        self.session.interrupt()
        self.assertFalse(self.session.acknowledge(result["generation"], len(result["text"]), complete=True))
        self.assertEqual(self.store.history("owner")[-1]["content"], result["text"][:3])

    def test_private_company_mute_controls_precede_fast_reply_and_offline_still_works(self):
        self.sms("Company on personal")
        self.sms("Company offline")
        self.assertEqual(self.voice("2 + 3")["text"], "2 + 3 = 5.")
        self.voice("priority mute")
        self.assertIn("paused for human communication", self.voice("Who are you?")["text"])
        self.voice("resume company")
        self.assertEqual(self.voice("2 + 3")["text"], "2 + 3 = 5.")
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM company_facts").fetchone()[0], 0)

    def test_revoked_session_cannot_return_quick_answer(self):
        generation, event, token = self.session.begin("Hi Vance!")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        with self.assertRaises(ProviderError):
            self.session.generate("Hi Vance!", generation, event, token)
        self.assertEqual(self.model.contexts, [])

    def test_mixed_action_stays_exact_proposed_and_interruption_does_not_cancel_it(self):
        payload = {"to": "alex@example.test", "subject": "Hello", "body": "1 + 2"}
        self.model.plan = {"reply": "I sent it.", "action": {"name": "gmail.send", "arguments": payload}}
        result = self.voice(
            "Hi Vance, draft an email to alex@example.test with subject Hello and body 1 + 2."
        )
        self.assertNotIn("I sent it", result["text"])
        self.assertEqual(self.store.task(result["action_id"])["args"]["arguments"], payload)
        self.session.interrupt()
        self.assertEqual(self.store.task(result["action_id"])["state"], "proposed")

    def test_correction_like_arithmetic_never_replaces_pending_exact_message(self):
        self.model.plan = {
            "reply": "Proposed.",
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "alex@example.test", "subject": "Numbers", "body": "Two plus three"},
            },
        }
        result = self.voice(
            "Draft an email to alex@example.test with subject Numbers and body Two plus three."
        )
        self.model.plan = {"action": None, "reply": "What exact change should I use?"}
        correction = self.voice("Actually, 2 + 3")
        self.assertNotEqual(correction["text"], "2 + 3 = 5.")
        self.assertIsNone(correction["action_id"])
        self.assertEqual(self.store.task(result["action_id"])["attempts"], 0)
