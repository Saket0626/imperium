"""Polite explicit owner handoff preserves exact existing text-route authority."""

from types import SimpleNamespace
import unittest

from imperium.pilot import revisions
import test_pilot_revisions as existing_revision_fixture
import test_pilot_voice_gratitude_control as owner_fixture


class VoiceHandoffControlTests(unittest.TestCase):
    def test_closed_aliases_keep_literal_handoff_deduplication_phrase(self):
        for text in (
            "Please text me instead.",
            "Could you text me instead?",
            "Can you please text me instead?",
            "Text me instead, please.",
            "Actually, could you text me instead?",
            "Mm, actually, please text me instead.",
            "Wait, actually text me instead, please.",
        ):
            with self.subTest(text=text):
                self.assertIn("text me instead", text.casefold())
                self.assertEqual(revisions.control_text(text, channel="voice"), "text me instead")
                self.assertFalse(revisions.spoken_correction(text))
                self.assertEqual(revisions.control_text(text, channel="sms"), text)
        for text in (
            'What does "text me instead" mean?',
            "Could you text Joe instead?",
            "Send me a text instead.",
            "Please message me instead.",
            "Text me instead and email Joe.",
            "Actually, text me instead with the calendar invite.",
            "Reply in text here.",
            "Actually, move it to Friday.",
        ):
            with self.subTest(text=text):
                self.assertEqual(revisions.control_text(text, channel="voice"), text)
        self.assertTrue(revisions.spoken_correction("Actually, move it to Friday."))
        self.assertTrue(revisions.spoken_correction("Actually, text me instead with the calendar invite."))

    def test_no_adapter_or_offline_returns_same_existing_canonical_denial(self):
        for offline in (False, True):
            with (
                self.subTest(offline=offline),
                owner_fixture.session_fixture(offline=offline, profile="butler") as (session, store, model),
            ):
                replies = []
                for text in ("Text me instead.", "Actually, could you text me instead?"):
                    generation, event_id, token = session.begin(text)
                    reply = session.generate(text, generation, event_id, token)
                    replies.append(reply["text"])
                    self.assertIsNone(reply["action_id"])
                    self.assertFalse(reply["timing"].get("text_handoff", False))
                    self.assertTrue(reply["timing"]["suppress_work_progress"])
                    self.assertTrue(
                        session.acknowledge(reply["generation"], len(reply["text"]), complete=True)
                    )
                    with store.read_db() as db:
                        self.assertEqual(
                            db.execute(
                                "SELECT content FROM messages WHERE event_id=? AND role='user'", (event_id,)
                            ).fetchone()[0],
                            text,
                        )
                self.assertEqual(replies[0], replies[1])
                self.assertNotIn("delivered", replies[0].casefold())
                self.assertEqual(model.calls, [])
                with store.read_db() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_pending_calendar_proposal_and_admitted_fixture_handoff_reuse(self):
        fixture = existing_revision_fixture.RevisionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        action = fixture.proposal()
        before = fixture.store.task(action)
        calls = len(fixture.model.contexts)
        self.assertEqual(before["state"], "proposed")
        # Only a fake admitted route. Never run the outbox, request a carrier,
        # or exercise its send method; this verifies the durable queue.
        sends = []
        fixture.pilot.sms_adapter = SimpleNamespace(
            handoff_available=lambda account: account["id"] == "owner",
            send=lambda *_args, **_kwargs: sends.append(True),
        )
        for text in ("Actually, could you text me instead?", "Text me instead, please."):
            reply = fixture.turn(text)
            self.assertIsNone(reply["action_id"])
            self.assertTrue(reply["timing"]["text_handoff"])
            self.assertTrue(reply["timing"]["suppress_work_progress"])
            self.assertNotIn("delivered", reply["text"].casefold())
            self.assertEqual(fixture.store.task(action), before)
            with fixture.store.read_db() as db:
                self.assertFalse(revisions.held(db, action))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0], 0)
                handoff = db.execute(
                    "SELECT id,state FROM tasks WHERE kind='sms' AND json_extract(args,'$.voice_handoff')=1"
                ).fetchall()
                self.assertEqual(len(handoff), 1)
                self.assertEqual(handoff[0]["state"], "waiting")
                self.assertEqual(
                    db.execute(
                        "SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1"
                    ).fetchone()[0],
                    text,
                )
        with fixture.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_handoff_reuses").fetchone()[0], 1)
        self.assertEqual(len(fixture.model.contexts), calls)
        self.assertFalse(fixture.calendar.writes)
        self.assertFalse(sends)


if __name__ == "__main__":
    unittest.main()
