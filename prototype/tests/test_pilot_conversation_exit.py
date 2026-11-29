"""Whole-turn conversational exits across the shared assistant, without work effects."""

import unittest
from copy import deepcopy

from imperium.pilot import revisions
from imperium.pilot.company_controls import configure, settings
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import is_ending, render_event
import test_pilot_profile_threads as sms_fixture
import test_pilot_presence as company_fixture
import test_pilot_revisions as revision_fixture
import test_pilot_offline_owner as offline_fixture


CLOSINGS = (
    "That's enough for now.",
    "Okay. That’s enough for now!",
    "Let’s talk later.",
    "I need some quiet time.",
    "No more questions, please.",
    "Can we stop talking now?",
    "I'd prefer some time alone.",
    "I don't want to continue this conversation right now.",
    "Thanks, I'll be back later.",
    "I’m going to rest for a while.",
    "See you later.",
    "Please give me some space for now.",
)

NON_CLOSINGS = (
    "That's enough for now, but send the email.",
    "Can we talk later about Friday?",
    "Could we talk later and change my reminder?",
    "I need some quiet time tomorrow, schedule it.",
    "I need some space",  # Could refer to storage, furniture, etc.
    "No more questions about the proposal; approve it.",
    "No more questions about the proposal",
    "What does 'let's talk later' mean?",
    '"No more questions, please."',
    "She told me she needs some quiet time.",
    "That's all?",  # A question about completeness, not an ending.
    "Can we stop talking about this and discuss the draft?",
    "I don't want to continue this conversation until you email Sam.",
    "I need some quiet time\nCancel the booking",
    "CANCEL 0123456789abcdef0123456789abcdef",
)


class ConversationExitTests(unittest.TestCase):
    def fixture(self, cls):
        f = cls()
        f.setUp()
        self.addCleanup(f.doCleanups)
        return f

    def test_exact_standalone_versions_not_mixed_quoted_or_consequential(self):
        for text in CLOSINGS + (
            "Goodbye",
            "Good night, thanks",
            "That's all.",
            "I don't want to talk anymore",
        ):
            with self.subTest(text=text):
                self.assertTrue(is_ending(text))
        for text in NON_CLOSINGS:
            with self.subTest(text=text):
                self.assertFalse(is_ending(text))

    def test_sms_profiled_exits_preserve_proposal_and_ordinary_model(self):
        f = self.fixture(sms_fixture.ProfileThreadTests)
        args = {"to": "crew@example.test", "subject": "Rehearsal", "body": "Can you join Friday?"}
        f.plan = {"reply": "", "action": {"name": "gmail.send", "arguments": args}}
        # Actual shared Store + authenticated owner intake + dispatch fixture.
        f.say("Draft the rehearsal email for crew@example.test")
        action = next(t for t in f.store.status("owner")["tasks"] if t["kind"] == "action")
        self.assertEqual(f.store.task(action["id"])["state"], "proposed")
        count = len(f.calls)
        for profile in ("butler", "robotic", "friend"):
            f.say("style " + profile)
            saved = f.store.task(action["id"])
            prefs = deepcopy(f.store.account("owner")["preferences"])
            for text in CLOSINGS:
                with self.subTest(profile=profile, text=text):
                    f.say(text)
                    self.assertEqual(f.sent[-1], render_event("ending", preferences=prefs))
                    self.assertNotIn("?", f.sent[-1])
                    self.assertEqual(len(f.calls), count)
                    self.assertEqual(f.store.task(action["id"]), saved)
                    self.assertEqual(f.store.account("owner")["preferences"], prefs)
                    self.assertEqual(f.effects, [])
        f.plan = {"reply": "That's a phrase for ending a conversation.", "action": None}
        f.say("What does 'let's talk later' mean?")
        self.assertEqual(f.sent[-1], f.plan["reply"])
        self.assertEqual(len(f.calls), count + 1)
        f.say("APPROVE " + action["id"])
        self.assertEqual(f.effects, [("gmail.send", args, action["id"])])

    def test_voice_exit_leaves_approved_work_and_declines_followup_generation(self):
        f = self.fixture(revision_fixture.RevisionTests)
        action = f.proposal()
        self.assertTrue(f.store.approve("owner", action))
        saved = f.store.task(action)
        count = len(f.model.contexts)
        for text in CLOSINGS:
            with self.subTest(text=text):
                ticket = f.session.begin(text)
                result = f.session.generate(text, *ticket)
                self.assertEqual(result["text"], "All right.")
                self.assertIsNone(result["action_id"])
                self.assertEqual(result["timing"]["model_ms"], 0.0)
                self.assertTrue(result["timing"]["suppress_work_progress"])
                self.assertIsNone(revisions.for_turn(f.store, "owner", ticket[1]))
                self.assertEqual(len(f.model.contexts), count)
                self.assertEqual(f.store.task(action), saved)
                self.assertEqual(f.calendar.writes, [])
                self.assertTrue(
                    f.session.acknowledge(result["generation"], len(result["text"]), complete=True)
                )
        f.run_next()
        self.assertEqual(len(f.calendar.writes), 1)
        self.assertEqual(f.store.task(action)["state"], "verified")

    def test_held_edit_focus_survives_while_closings_do_not_become_clarification(self):
        f = self.fixture(revision_fixture.RevisionTests)
        action = f.crash_original()
        f.calendar.unknown = True
        f.run_next()  # Fixture lookup cannot verify the prior accepted effect.
        original_writes = deepcopy(f.calendar.writes)
        self.assertEqual(len(original_writes), 1)
        with f.store.read_db() as db:
            original = dict(db.execute("SELECT * FROM revision_focus WHERE account_id='owner'").fetchone())
            original_revision = dict(
                db.execute("SELECT * FROM action_revisions WHERE id=?", (original["revision_id"],)).fetchone()
            )
            self.assertTrue(revisions.held(db, action))
        count = len(f.model.contexts)
        for text in (
            "No more questions, please.",
            "Let's talk later.",
            "I need some quiet time.",
            "Thank you",
        ):
            ticket = f.session.begin(text)
            self.assertIsNone(revisions.for_turn(f.store, "owner", ticket[1]))
            result = f.session.generate(text, *ticket)
            self.assertIsNone(result["action_id"])
            self.assertNotIn("?", result["text"])
        with f.store.read_db() as db:
            self.assertEqual(
                dict(db.execute("SELECT * FROM revision_focus WHERE account_id='owner'").fetchone()), original
            )
            self.assertEqual(
                dict(
                    db.execute(
                        "SELECT * FROM action_revisions WHERE id=?", (original["revision_id"],)
                    ).fetchone()
                ),
                original_revision,
            )
            self.assertTrue(revisions.held(db, action))
        self.assertEqual(len(f.model.contexts), count)
        self.assertEqual(f.calendar.writes, original_writes)
        # The next actual clarification still belongs to the held revision.
        ticket = f.session.begin("Friday December 4 at 2 PM")
        bound = revisions.for_turn(f.store, "owner", ticket[1])
        self.assertEqual(bound["id"], original["revision_id"])

    def test_company_closing_keeps_draft_and_opt_in_separate(self):
        f = self.fixture(company_fixture.PresenceTests)
        f.sms("Company on habitat")
        draft = f.queued()
        configure(f.store, "owner", "habitat", "Company check-ins daily at 18:00 America/Chicago")
        prefs = settings(f.store, "owner", "habitat")
        session = LocalVoiceSession(f.pilot, "owner")
        self.addCleanup(session.close)
        model_count = len(f.model.contexts)
        f.model.plan = {"reply": "Won't you stay and keep talking to me?", "action": None}
        for text in CLOSINGS:
            sms = f.sms(text)["result"]["reply"]
            self.assertEqual(sms, "Okay. I'll leave you some space.")
            voice = session.generate(text, *session.begin(text))
            self.assertEqual(voice["text"], sms)
            self.assertIsNone(voice["action_id"])
            self.assertTrue(session.acknowledge(voice["generation"], len(sms), complete=True))
            self.assertNotIn("?", sms)
        self.assertEqual(len(f.model.contexts), model_count)
        self.assertEqual(settings(f.store, "owner", "habitat"), prefs)
        with f.store.read_db() as db:
            self.assertEqual(
                dict(db.execute("SELECT * FROM home_drafts WHERE id=?", (draft["id"],)).fetchone()), draft
            )
        self.assertEqual(f.mailbox.send_attempts, [])
        self.assertEqual(f.actions(), [])
        # A deliberate re-engagement is still available without toggling Company.
        f.model.plan = {"reply": "We can talk about the garden.", "action": None}
        result = session.generate(
            "I would like to talk about the garden.", *session.begin("I would like to talk about the garden.")
        )
        self.assertEqual(result["text"], f.model.plan["reply"])
        self.assertEqual(len(f.model.contexts), model_count + 1)

    def test_offline_exit_does_not_invoke_a_model_or_change_preferences(self):
        f = self.fixture(offline_fixture.OfflineOwnerTests)
        f.build_offline()
        prefs = deepcopy(f.store.account(f.owner)["preferences"])
        count = len(f.model.calls)
        for text in CLOSINGS:
            result = f.turn(text)
            self.assertEqual(result["text"], render_event("ending", preferences=prefs, channel="voice"))
            self.assertIsNone(result["action_id"])
            self.assertEqual(f.store.account(f.owner)["preferences"], prefs)
        self.assertEqual(len(f.model.calls), count)


if __name__ == "__main__":
    unittest.main()
