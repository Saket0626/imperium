"""Explicit Company external work limitation, without model or recipient lookup."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from imperium.pilot import capability_truth, company_work_boundary
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
import test_pilot_presence as presence_fixture
import test_pilot_offline_owner as offline_fixture


JORDAN = "Could you send something to Jordan for me?"
FABRICATED = "Which Jordan do you mean? There's Jordan Lee and Jordan Shah."


def usage(store):
    with store.read_db() as db:
        return db.execute(
            "SELECT COUNT(*) FROM usage WHERE provider IN ('reasoning','reasoning-tokens')"
        ).fetchone()[0]


class CompanyWorkBoundaryTests(unittest.TestCase):
    def test_closed_category_and_ordinary_holdouts(self):
        for text, kind in (
            (JORDAN, capability_truth.MESSAGE_SEND),
            ("Please send something to my brother.", capability_truth.MESSAGE_SEND),
            ("Hey Vance, could you send something to Sam?", capability_truth.MESSAGE_SEND),
            ("Send an email to Lee.", capability_truth.MAIL_SEND),
            ("Check my inbox.", capability_truth.MAIL_READ),
            ("Am I free Thursday at noon?", capability_truth.CALENDAR_READ),
            ("Schedule a meeting with Sam.", capability_truth.CALENDAR_CHANGE),
            ("Read Dropbox metadata for item ID id:FixtureABC.", capability_truth.APP_READ),
            ("Read Google Slides metadata for presentation ID fixture123.", capability_truth.APP_READ),
        ):
            for profile in ("friend", "butler", "robotic"):
                value = company_work_boundary.boundary(
                    text, {"communication": {"wording_profile": profile}}, channel="voice"
                )
                self.assertIsNotNone(value, text)
                self.assertEqual(value.kind, kind)
                self.assertIn("Company", value.text)
                self.assertIn("review policy", value.text)
                self.assertNotIn("Jordan Lee", value.text)
                self.assertNotIn("?", value.text)
        for text in (
            "Hi Vance.",
            "I miss my sister.",
            "What is Dropbox?",
            "What is the capital of France?",
            "Write a short fictional scene about an explorer.",
            "Write a note to Jordan; don't send it.",
            "Draft an email to Jordan.",
            "Send me an email draft.",
            "Can you explain how to send something to Jordan?",
            'Can you say "send something to Jordan"?',
            '"Send something to Jordan."',
            "Translate “send something to Jordan” into French.",
            "Send something to me.",
            "Send something to me for me.",
            "Send something to here.",
            "Send something to this chat.",
            "Send something to sleep.",
            "Send something to the moon.",
            "Send something to Jordan in this chat.",
            "Send something to Jordan and ask me a question.",
            "Actually, send something to Jordan.",
            "Did you send something to Jordan?",
            "What did the last draft say?",
            "Text me instead.",
            "HOME QUEUE {}",
            "HOME REVIEW " + "a" * 32,
            "HOME STATUS " + "b" * 32,
        ):
            self.assertIsNone(company_work_boundary.boundary(text, {}, channel="sms"), text)
        exact = company_work_boundary.boundary("Send my saved home draft.", {}, channel="sms")
        self.assertEqual(exact.kind, "home-reviewed-write")
        self.assertIn("HOME REVIEW", exact.text)
        self.assertIn("then approve the exact message", exact.text)
        self.assertIn(
            "Check the saved action",
            company_work_boundary.boundary("Approve my home draft.", {}, channel="voice").text,
        )
        offline = company_work_boundary.boundary(JORDAN, {}, channel="voice", offline=True)
        self.assertIn("not connected work", offline.text)
        crew = company_work_boundary.boundary(JORDAN, {}, channel="voice", local_profile=True)
        self.assertIn("remains unavailable in this profile", crew.text)
        self.assertNotIn("existing review policy", crew.text)

    def test_actual_company_sms_and_voice_no_model_proposal_or_quota(self):
        f = presence_fixture.PresenceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.sms("Company on habitat")
        f.model.plan = {"action": None, "reply": FABRICATED}
        calls = len(f.model.contexts)
        before = usage(f.store)
        for text in (JORDAN, "Check my inbox.", "Read Dropbox metadata for item ID id:FixtureABC."):
            result = f.sms(text)["result"]
            self.assertIn("Company", result["reply"])
            self.assertNotIn("Jordan Lee", result["reply"])
            self.assertNotIn("?", result["reply"])
        session = LocalVoiceSession(f.pilot, "owner")
        self.addCleanup(session.close)
        reply = session.generate(JORDAN, *session.begin(JORDAN))
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["timing"]["planning_path"], "company-direct-work-boundary")
        self.assertNotIn("Jordan", reply["text"])
        self.assertTrue(session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertEqual(len(f.model.contexts), calls)
        self.assertEqual(usage(f.store), before)
        f.pilot.reasoner = None
        try:
            self.assertIn("Company", f.sms(JORDAN)["result"]["reply"])
        finally:
            f.pilot.reasoner = f.model
        self.assertEqual(usage(f.store), before)
        self.assertFalse(f.actions())
        self.assertFalse(f.mailbox.send_attempts)
        # Ordinary and creative turns remain model-driven rather than routed
        # through this deterministic procedural boundary.
        for text in (
            "What is the capital of France?",
            "Write a short fictional scene about home.",
            "Draft a note to Jordan; don't send it.",
        ):
            f.model.plan = {"action": None, "reply": "A natural fixture reply."}
            f.sms(text)
        self.assertEqual(len(f.model.contexts), calls + 3)
        # Exact Home Queue -> status -> reviewed action remains unchanged.
        draft = f.queued()
        status = f.sms("HOME STATUS " + draft["id"])["result"]["reply"]
        self.assertTrue(status)
        natural = f.sms("Send my saved home draft.")["result"]["reply"]
        self.assertIn("HOME REVIEW", natural)
        self.assertFalse(f.actions())
        f.sms("Company online")
        review = f.sms("HOME REVIEW " + draft["id"])["result"]
        self.assertIn("approval", review["reply"])
        self.assertEqual(len(f.actions()), 1)
        self.assertFalse(f.mailbox.send_attempts)

    def test_actual_crew_profile_stays_local_and_priority_mute_wins(self):
        with TemporaryDirectory() as directory:
            store = Store(Path(directory) / "pilot.sqlite3")
            store.register_local("crew-fixture", "America/Chicago")
            model = presence_fixture.Model()
            model.plan = {"action": None, "reply": FABRICATED}
            pilot = Pilot(store, reasoner=model, sms_adapter=None, daily_model_calls=20)
            session = LocalVoiceSession(pilot, "crew-fixture")
            try:

                def turn(text):
                    answer = session.generate(text, *session.begin(text))
                    self.assertTrue(
                        session.acknowledge(answer["generation"], len(answer["text"]), complete=True)
                    )
                    return answer

                turn("Company on habitat")
                before = usage(store)
                answer = turn(JORDAN)
                self.assertIn("remains unavailable in this profile", answer["text"])
                self.assertIsNone(answer["action_id"])
                self.assertEqual(usage(store), before)
                self.assertFalse(model.contexts)
                turn("priority mute")
                self.assertIn("paused", turn(JORDAN)["text"].casefold())
                self.assertFalse(model.contexts)
            finally:
                session.close()
                pilot.close()

    def test_actual_offline_owner_scope_and_model_no_reservation(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.turn("Company on habitat")
        f.model.plan = {"action": None, "reply": FABRICATED}
        before = usage(f.store)
        calls = len(f.model.calls)
        reply = f.turn(JORDAN)
        self.assertIn("normal offline chat, not connected work", reply["text"])
        self.assertNotIn("Jordan", reply["text"])
        self.assertIsNone(reply["action_id"])
        self.assertEqual(reply["timing"]["planning_path"], "company-direct-work-boundary")
        self.assertEqual(len(f.model.calls), calls)
        self.assertEqual(usage(f.store), before)
        f.pilot.reasoner = None
        try:
            self.assertIn("not connected work", f.turn(JORDAN)["text"])
        finally:
            f.pilot.reasoner = f.model
        self.assertEqual(usage(f.store), before)
        # Literal home writes remain unavailable in the offline owner session.
        home = f.turn("Send my home draft.")
        self.assertIn("aren't available in this offline owner session", home["text"])
        self.assertEqual(len(f.model.calls), calls)
        f.model.plan = {"action": None, "reply": "Saturn has prominent rings."}
        self.assertEqual(
            f.turn("What planet is best known for its prominent rings?")["text"],
            "Saturn has prominent rings.",
        )
        self.assertEqual(len(f.model.calls), calls + 1)


if __name__ == "__main__":
    unittest.main()
