"""Real owner journal, pending work and local presentation control."""

import unittest
from unittest.mock import patch

from imperium.pilot import studio_calendar_entry, studio_presentation, revisions
from imperium.pilot.contracts import ProviderError
import test_pilot_local_review as local_fixture
from test_pilot_studio_calendar_entry import FORM
import test_pilot_offline_owner as offline_fixture


class StudioPresentationWorkflow(unittest.TestCase):
    def turn(self, session, text, req):
        g, event, token = session.begin(text, browser_request=f"{req:024x}")
        return session.generate(text, g, event, token), event

    def test_exact_controls_leave_pending_calendar_work_and_owner_preferences_unchanged(self):
        f = local_fixture.LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.session.studio_presentation_enabled = True
        initial, _ = self.turn(f.session, studio_calendar_entry.command(FORM), 1)
        task = initial["action_id"]
        self.assertIsNotNone(task)
        original = f.store.task(task)
        preferences = f.store.account("owner")["preferences"]
        with patch.object(f.model, "respond", side_effect=AssertionError("control used model")):
            for req, text, mode in (
                (2, "Actually, could you reply in text here?", "text"),
                (3, "Could you speak aloud again?", "speech"),
            ):
                answer, event = self.turn(f.session, text, req)
                self.assertEqual(
                    answer["studio_presentation"], studio_presentation.presentation_frame(mode, 0)
                )
                self.assertEqual(answer["text"], studio_presentation.acknowledgment(mode))
                self.assertEqual(answer["timing"]["model_ms"], 0)
                self.assertTrue(answer["timing"]["suppress_work_progress"])
                self.assertIsNone(answer["action_id"])
                self.assertEqual(f.store.task(task), original)
                self.assertEqual(f.store.account("owner")["preferences"], preferences)
                with f.store.read_db() as db:
                    self.assertFalse(revisions.held(db, task))
                    self.assertEqual(db.execute("SELECT count(*) FROM action_revisions").fetchone()[0], 0)
                    self.assertEqual(
                        db.execute(
                            "SELECT content FROM messages WHERE event_id=? AND role='user'", (event,)
                        ).fetchone()[0],
                        text,
                    )
        self.assertEqual(f.http.calls, [])
        f.assert_no_carrier()

    def test_offline_same_ephemeral_control_without_provider_access(self):
        f = offline_fixture.OfflineOwnerTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.build_offline()
        f.session.studio_presentation_enabled = True
        before = f.store.account(f.owner)["preferences"]
        for index, (text, mode) in enumerate(
            (("Reply in text here.", "text"), ("Speak aloud again.", "speech")), 1
        ):
            value, event = self.turn(f.session, text, index)
            self.assertEqual(value["studio_presentation"], studio_presentation.presentation_frame(mode, 0))
            self.assertIsNone(value["action_id"])
            with f.store.read_db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT content FROM messages WHERE event_id=? AND role='user'", (event,)
                    ).fetchone()[0],
                    text,
                )
        self.assertEqual(f.model.calls, [])
        self.assertEqual(f.store.account(f.owner)["preferences"], before)

    def test_nonstudio_listen_only_and_interrupted_command_have_no_presentation_marker(self):
        f = local_fixture.LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        value, _ = self.turn(f.session, "Reply in text here.", 1)
        self.assertNotIn("studio_presentation", value)
        f.session.studio_presentation_enabled = True
        self.turn(f.session, "Just listen.", 2)
        value, event = self.turn(f.session, "Speak aloud again.", 3)
        self.assertIsNone(event)
        self.assertEqual(value["type"], "listening-only")
        self.assertNotIn("studio_presentation", value)
        self.turn(f.session, "You can respond now.", 4)
        text = "Reply in text here."
        g, e, token = f.session.begin(text, browser_request="f" * 24)
        f.session.interrupt()
        with patch.object(f.model, "respond", side_effect=AssertionError("retired control used model")):
            with self.assertRaises(ProviderError):
                f.session.generate(text, g, e, token)
        self.assertIsNone(f.session._studio_presentation_turn)


if __name__ == "__main__":
    unittest.main()
