"""Positive local listening-only presentation state and real host boundaries."""

import unittest
from pathlib import Path

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot import studio_listen_state
from imperium.pilot.studio_owner import build_owner_pilot
import test_pilot_local_voice as fixtures


class StudioListenStateTests(unittest.TestCase):
    def fixture(self, *, origin="normal"):
        f = fixtures.LocalVoiceTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.session.close()
        if origin == "normal":
            f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        elif origin == "offline":
            f.pilot.close()
            f.pilot = build_owner_pilot(
                {"state_directory": Path(f.store.path).parent},
                f.store,
                f.model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=20,
            )
            self.addCleanup(f.pilot.close)
            f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        elif origin == "unmarked":
            f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True)
        else:
            f.session = LocalVoiceSession(f.pilot, "owner", carrier_live=lambda: True)
        self.addCleanup(f.session.close)
        return f

    def test_exact_current_listen_state_stop_resume_scope_and_pending_work(self):
        f = self.fixture()
        f.model.plan = {
            "reply": "I'll prepare that.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
        }
        action = f.turn("Propose Thursday")["action_id"]
        self.assertTrue(f.store.approve("owner", action))
        before = f.store.task(action)
        started = f.turn("Could you just listen?")
        gen = started["generation"]
        scope = f.session.context_generation()
        self.assertEqual(
            studio_listen_state.current(f.session, gen), studio_listen_state.frame(True, scope, gen)
        )
        # Presentation does not enter or resume a conversation by itself.
        ignored = f.turn("Send this private thought to Joe.")
        self.assertEqual(ignored["type"], "listening-only")
        self.assertIsNone(studio_listen_state.current(f.session, gen))
        self.assertEqual(
            studio_listen_state.current(f.session, ignored["generation"]),
            studio_listen_state.frame(True, scope, ignored["generation"]),
        )
        stopped = f.session.interrupt()
        self.assertEqual(
            studio_listen_state.current(f.session, stopped), studio_listen_state.frame(True, scope, stopped)
        )
        # Stop speaking is not the resume command or an external cancellation.
        self.assertEqual(f.store.task(action), before)
        self.assertEqual(len(f.model.contexts), 1)
        resumed = f.turn("You can answer now.")
        self.assertEqual(
            studio_listen_state.current(f.session, resumed["generation"]),
            studio_listen_state.frame(False, scope, resumed["generation"]),
        )
        self.assertEqual(f.store.task(action), before)
        self.assertEqual(len(f.model.contexts), 1)
        started = f.turn("Just listen.")
        self.assertEqual(f.store.receive("owner", "new-ctx", "Company on habitat"), "accepted")
        changed = studio_listen_state.current(f.session, started["generation"])
        self.assertTrue(changed is None or not changed["active"])
        f.session.close()
        self.assertIsNone(studio_listen_state.current(f.session, f.session.generation))
        self.assertNotIn(
            "Send this private thought to Joe.", [row["content"] for row in f.store.history("owner")]
        )

    def test_state_not_projected_into_legacy_or_carrier_sessions(self):
        for origin in ("unmarked", "carrier"):
            with self.subTest(origin=origin):
                f = self.fixture(origin=origin)
                started = f.turn("Just listen.")
                self.assertTrue(f.session.listening_only(f.session.context_generation()))
                self.assertIsNone(studio_listen_state.current(f.session, started["generation"]))

    def test_actual_offline_owner_marker_and_no_model_or_provider_work(self):
        f = self.fixture(origin="offline")
        started = f.turn("Could you just listen?")
        scope = f.session.context_generation()
        self.assertEqual(
            studio_listen_state.current(f.session, started["generation"]),
            studio_listen_state.frame(True, scope, started["generation"]),
        )
        ignored_text = "Send the private thought to Joe."
        ignored = f.turn(ignored_text)
        self.assertEqual(ignored["type"], "listening-only")
        self.assertEqual(
            studio_listen_state.current(f.session, ignored["generation"]),
            studio_listen_state.frame(True, scope, ignored["generation"]),
        )
        resumed = f.turn("You can answer now.")
        self.assertEqual(
            studio_listen_state.current(f.session, resumed["generation"]),
            studio_listen_state.frame(False, scope, resumed["generation"]),
        )
        self.assertFalse(f.model.contexts)
        with f.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (ignored_text,)).fetchone()[0], 0
            )

    def test_closed_wire_shape_and_serials(self):
        self.assertEqual(
            studio_listen_state.frame(True, 0, 1),
            {"protocol": "vance-studio-listening-v1", "active": True, "scope": 0, "generation": 1},
        )
        for args in ((1, 0, 1), (True, -1, 1), (False, 0, True), (True, 0, 2**53)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                studio_listen_state.frame(*args)


if __name__ == "__main__":
    unittest.main()
