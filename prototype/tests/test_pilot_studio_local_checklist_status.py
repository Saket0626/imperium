"""Exact current owner checklist status, ephemeral presentation, no model work."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import studio_local_checklist as checklist
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
import test_pilot_studio_local_checklist as fixture


class ChecklistStatusTests(unittest.TestCase):
    def setup_owner(self, *, offline=False):
        f = fixture.StudioLocalChecklistTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.fixture(offline=offline)
        f.session.local_review_enabled = True
        f.session.local_reminders_enabled = True
        return f

    def turn(self, session, text, *, displayed=True, played=None):
        request = f"{session.generation + 1:024x}"
        generation, event, token = session.begin(text, browser_request=request)
        reply = session.generate(text, generation, event, token)
        if displayed:
            self.assertTrue(session.acknowledge_displayed(generation, request, len(reply["text"])))
        elif played is not None:
            heard = len(reply["text"]) if played == "full" else played
            self.assertTrue(session.acknowledge(generation, heard, complete=(played == "full")))
            if played != "full":
                session.interrupt()
        return reply, event

    def rows(self, f, table):
        with f.store.read_db() as db:
            return [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]

    def model_calls(self, f):
        return f.base.model.calls if f.session.owner_offline else f.base.model.contexts

    def assert_redacted(self, f, event, *, expected_state, heard):
        with f.store.read_db() as db:
            row = db.execute(
                "SELECT content,journal_reply FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
                (
                    f.owner,
                    event,
                ),
            ).fetchone()
            turn = db.execute(
                "SELECT state,heard,reply,action_id FROM local_voice_turns WHERE event_id=?", (event,)
            ).fetchone()
        self.assertEqual(tuple(row), (checklist.CHECKLIST_HISTORY_REFERENCE, 1))
        self.assertEqual(tuple(turn), (expected_state, heard, None, None))

    def test_whole_turn_explicit_local_read_only(self):
        for text, expected in (
            ("Show my local checklist", "all"),
            ("What local checklist items are open?", "open"),
            ("Show my completed local checklist items", "completed"),
            ("Vance, could you show my open local checklist items, please?", "open"),
            ("What’s next on my local checklist?", "next"),
        ):
            self.assertEqual(checklist.status_request(text), expected)
        for text in (
            "What tasks are open?",
            "Show my checklist",
            "Show my local reminders",
            "What is next today?",
            "Complete my local checklist item",
            "Show my local checklist and email Sam",
            '"Show my local checklist"',
            'Show my local checklist "and complete it"',
            "Show my local checklist for tomorrow",
            "What local checklist items are open and overdue?",
            "Show my Google Tasks and local checklist",
            "Delete my local checklist",
        ):
            self.assertIsNone(checklist.status_request(text), text)

    def test_normal_actual_status_first_three_owner_completion_and_later_history(self):
        f = self.setup_owner()
        s = f.session
        f.create("SYNTHETIC OPEN LATE", "2026-12-10")
        f.create("SYNTHETIC OPEN FIRST <img src=x>", "2026-12-01")
        f.create("SYNTHETIC OPEN THIRD", "2026-12-03")
        f.create("SYNTHETIC OPEN UNDated")
        done = f.create("SYNTHETIC OWNER COMPLETED", "2026-12-02")
        pending, _ = f.preview("complete", f.target(done))
        self.assertEqual(f.confirm(pending)["status"], "completed")
        f.store.remember(f.owner, "Separate", "Independent local fact", "fixture", owner_explicit=True)
        task = f.store.enqueue(
            f.owner,
            "action",
            {"name": "calendar.create", "arguments": {}},
            "independent-future",
            due=f.base.now + 600,
        )
        tables = ("studio_local_checklist", "tasks", "memories", "usage")
        before = {table: self.rows(f, table) for table in tables}
        calls = len(self.model_calls(f))
        opened, event = self.turn(s, "What local checklist items are open?")
        self.assertIn("4 open local checklist items", opened["text"])
        self.assertIn('"SYNTHETIC OPEN FIRST <img src=x>"', opened["text"])
        self.assertIn("Due date: 2026-12-01 (date only)", opened["text"])
        self.assertLess(
            opened["text"].index("SYNTHETIC OPEN FIRST"), opened["text"].index("SYNTHETIC OPEN THIRD")
        )
        self.assertNotIn("SYNTHETIC OPEN UNDated", opened["text"])
        self.assertNotIn("SYNTHETIC OWNER COMPLETED", opened["text"])
        self.assertIn("Showing the first 3 of 4", opened["text"])
        self.assertIn("Open Activity, then Local checklist", opened["text"])
        self.assertIsNone(opened["action_id"])
        self.assertEqual(opened["timing"]["tool_state"], "saved-local-checklist-status")
        self.assertEqual(opened["timing"]["model_ms"], 0)
        self.assert_redacted(f, event, expected_state="displayed", heard=0)
        self.assertIsNone(s._repeat_source)
        completed, event = self.turn(
            s, "Show my completed local checklist items", displayed=False, played="full"
        )
        self.assertIn("You've marked 1 local checklist item complete", completed["text"])
        self.assertIn("SYNTHETIC OWNER COMPLETED", completed["text"])
        self.assertNotIn("SYNTHETIC OPEN FIRST", completed["text"])
        self.assertIn("not proof VANCE performed work", completed["text"])
        self.assert_redacted(f, event, expected_state="played", heard=len(completed["text"]))
        all_items, event = self.turn(s, "Show my local checklist", displayed=False, played=50)
        self.assertIn("4 open and 1 marked complete by you", all_items["text"])
        self.assert_redacted(f, event, expected_state="interrupted", heard=50)
        next_item, _ = self.turn(s, "What is next on my local checklist?")
        self.assertIn("First open item in your saved order", next_item["text"])
        self.assertIn("SYNTHETIC OPEN FIRST", next_item["text"])
        self.assertNotIn("SYNTHETIC OPEN THIRD", next_item["text"])
        self.assertEqual(before, {table: self.rows(f, table) for table in tables})
        self.assertEqual(len(self.model_calls(f)), calls)
        self.assertEqual(f.store.task(task)["state"], "waiting")
        f.base.model.plan = {"reply": "A synthetic ordinary answer.", "action": None}
        self.turn(s, "Tell me about a telescope")
        context = json.dumps(self.model_calls(f)[-1], default=str)
        self.assertNotIn("SYNTHETIC OPEN", context)
        self.assertNotIn("SYNTHETIC OWNER COMPLETED", context)
        self.assertIn("Independent local fact", context)
        self.assertNotIn("SYNTHETIC OPEN", json.dumps(self.rows(f, "messages")))

    def test_offline_actual_status_private_and_later_model_no_literal_copy(self):
        f = self.setup_owner(offline=True)
        s = f.session
        f.create("SYNTHETIC OFFLINE PRIVATE TITLE", "2026-12-01")
        f.store.remember(f.owner, "Independent", "Separate local fact", "fixture", owner_explicit=True)
        calls = len(self.model_calls(f))
        result, event = self.turn(s, "Show my local checklist")
        self.assertIn("SYNTHETIC OFFLINE PRIVATE TITLE", result["text"])
        self.assertEqual(result["timing"]["tool_state"], "saved-local-checklist-status")
        self.assertEqual(len(self.model_calls(f)), calls)
        self.assert_redacted(f, event, expected_state="displayed", heard=0)
        f.base.model.plan = {"reply": "A local reply.", "action": None}
        self.turn(s, "Tell me about the night sky")
        ctx = json.dumps(self.model_calls(f)[-1], default=str)
        self.assertNotIn("SYNTHETIC OFFLINE PRIVATE TITLE", ctx)
        self.assertIn(checklist.CHECKLIST_HISTORY_REFERENCE, ctx)
        self.assertIn("Separate local fact", ctx)
        self.turn(s, "Company on private")
        calls = len(self.model_calls(f))
        private, _ = self.turn(s, "What local checklist items are open?")
        self.assertIn("can't access the local checklist", private["text"])
        self.assertNotIn("SYNTHETIC OFFLINE", private["text"])
        self.assertEqual(len(self.model_calls(f)), calls)

    def test_exact_generating_turn_scope_peer_unmarked_and_carrier_denial(self):
        f = self.setup_owner()
        s = f.session
        f.create("SYNTHETIC OWNER TITLE")
        text = "Show my local checklist"
        scope = s.context_generation()
        self.assertIn("can't access", checklist.status_reply(s, scope, s.generation, s.event_id, text))
        generation, event, token = s.begin(text, browser_request="a" * 24)
        self.assertIn("SYNTHETIC OWNER TITLE", checklist.status_reply(s, scope, generation, event, text))
        for args in (
            (scope + 1, generation, event, text),
            (scope, generation + 1, event, text),
            (scope, generation, "wrong", text),
            (scope, generation, event, "Show my open local checklist items"),
        ):
            self.assertIn("can't access", checklist.status_reply(s, *args))
        peer = f.f.session(f.base.pilot)
        self.assertIn("can't access", checklist.status_reply(s, scope, generation, event, text))
        peer.close()
        reply = s.generate(text, generation, event, token)
        self.assertTrue(s.acknowledge_displayed(generation, "a" * 24, len(reply["text"])))
        s.close()
        unmarked = LocalVoiceSession(f.base.pilot, f.owner, browser_live=lambda: True)
        self.addCleanup(unmarked.close)
        unmarked.local_review_enabled = True
        reply, _ = self.turn(unmarked, text)
        self.assertIn("can't access", reply["text"])
        unmarked.close()
        carrier = LocalVoiceSession(f.base.pilot, f.owner, carrier_live=lambda: True)
        self.addCleanup(carrier.close)
        generation, event, token = carrier.begin(text)
        reply = carrier.generate(text, generation, event, token)
        self.assertIn("can't access", reply["text"])
        self.assertNotIn("SYNTHETIC OWNER TITLE", reply["text"])
        carrier.close()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        crew_store = Store(Path(directory.name) / "pilot.sqlite3")
        crew_store.register_local("crew-fixture", "UTC")
        crew_pilot = Pilot(crew_store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        self.addCleanup(crew_pilot.close)
        gear = LocalVoiceSession(crew_pilot, "crew-fixture", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(gear.close)
        gear.local_review_enabled = True  # Even a mistaken UI/local flag is not admission.
        reply, _ = self.turn(gear, text)
        self.assertIn("can't access", reply["text"])
        self.assertNotIn("SYNTHETIC OWNER TITLE", reply["text"])


if __name__ == "__main__":
    unittest.main()
