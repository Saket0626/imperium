"""Exact text-only context, independent of playback and action review."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import test_pilot_voice_analysis as fixtures
from imperium.pilot import contacts
from imperium.pilot.local_voice import DISPLAY_PROTOCOL, LocalVoiceSession
from imperium.pilot.studio_owner import build_owner_pilot


class TextDisplayTests(TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    until = fixtures.VoiceAnalysisTests.until

    def turn(self, session, text="What do you think about stars?"):
        reply = session.generate(text, *session.begin(text))
        session.request_id = "a" * 24
        return reply

    def row(self, event_id):
        with self.store.read_db() as db:
            return dict(
                db.execute("SELECT * FROM local_voice_turns WHERE event_id=?", (event_id,)).fetchone()
            )

    def messages(self):
        return [row["content"] for row in self.store.history("owner") if row["role"] == "assistant"]

    def test_exact_server_text_only_and_no_heard_or_contact_ack(self):
        with patch.object(
            self.fixture_model,
            "respond",
            return_value=({"reply": "Zoë 🚀 and the Moon.", "action": None}, {}),
        ):
            session = LocalVoiceSession(self.pilot, "owner")
            self.addCleanup(session.close)
            reply = self.turn(session)
        event_id = session.event_id
        with self.store.db() as db:
            contacts.record_voice_question(
                db, self.store.account("owner"), event_id, [], reply["text"], self.store.clock()
            )
        generation, request, count = reply["generation"], session.request_id, len(reply["text"])
        self.assertFalse(session.acknowledge_displayed(generation, "b" * 24, count))
        self.assertFalse(session.acknowledge_displayed(generation, request, count + 1))
        self.assertFalse(session.acknowledge_displayed(generation, request, True))
        self.assertEqual(self.messages(), [])
        self.assertTrue(session.acknowledge_displayed(generation, request, count))
        self.assertFalse(session.acknowledge_displayed(generation, request, count))
        self.assertFalse(session.acknowledge(generation, count, complete=True))
        self.assertEqual(self.messages(), [reply["text"]])
        self.assertEqual((self.row(event_id)["state"], self.row(event_id)["heard"]), ("displayed", 0))
        self.assertIsNone(self.row(event_id)["reply"])
        with self.store.read_db() as db:
            self.assertNotIn("played_at", contacts._voice_question(db, "owner", event_id))
        session.close()
        self.assertEqual(self.row(event_id)["state"], "displayed")
        self.assertEqual(self.messages(), [reply["text"]])

    def test_action_and_partial_playback_never_become_displayed(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        reply = self.turn(session)
        event_id = session.event_id
        args = (reply["generation"], session.request_id, len(reply["text"]))
        with self.store.db() as db:
            db.execute("UPDATE local_voice_turns SET action_id=? WHERE event_id=?", ("a" * 32, event_id))
        self.assertFalse(session.acknowledge_displayed(*args))
        self.assertEqual(self.row(event_id)["state"], "ready")
        self.assertEqual(self.messages(), [])
        with self.store.db() as db:
            db.execute("UPDATE local_voice_turns SET action_id=NULL WHERE event_id=?", (event_id,))
        self.assertTrue(session.acknowledge(reply["generation"], 5))
        self.assertFalse(session.acknowledge_displayed(*args))
        self.assertEqual(self.messages(), [reply["text"][:5]])

    def test_serialization_busy_does_not_buffer_full_text_for_later_recovery(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        reply = self.turn(session)
        event_id = session.event_id
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertFalse(
                session.acknowledge_displayed(reply["generation"], session.request_id, len(reply["text"]))
            )
            self.assertFalse(session.history_persisted)
            self.assertIsNone(session._pending_prefix)
        session.interrupt()
        self.assertFalse(session.acknowledge_displayed(reply["generation"], "a" * 24, len(reply["text"])))
        self.assertEqual(self.row(event_id)["state"], "interrupted")
        self.assertEqual(self.messages(), [])

    def test_transport_and_private_context_are_checked_again_at_display(self):
        live = [True]
        session = LocalVoiceSession(self.pilot, "owner", browser_live=lambda: live[0])
        self.addCleanup(session.close)
        reply = self.turn(session)
        args = (reply["generation"], session.request_id, len(reply["text"]))
        live[0] = False
        self.assertFalse(session.acknowledge_displayed(*args))
        live[0] = True
        self.assertEqual(self.store.receive("owner", "open-company", "Company on habitat"), "accepted")
        self.assertFalse(session.acknowledge_displayed(*args))
        self.assertEqual(self.messages(), [])

    def test_journal_reply_remains_journal_derived(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        reply = self.turn(session)
        session.reply_uses_journal = True
        self.assertTrue(
            session.acknowledge_displayed(reply["generation"], session.request_id, len(reply["text"]))
        )
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT journal_reply FROM messages WHERE role='assistant'").fetchone()[0], 1
            )

    def test_rejoin_normal_context_excludes_private_displayed_reply(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        normal = self.turn(session, "Ordinary daytime topic")
        self.assertTrue(
            session.acknowledge_displayed(normal["generation"], session.request_id, len(normal["text"]))
        )
        session.close()
        reopened = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(reopened.close)
        with patch.object(self.fixture_model, "respond", wraps=self.fixture_model.respond) as observed:
            self.turn(reopened, "Ask about yesterday's discussion")
            self.assertTrue(
                any(
                    r["role"] == "assistant" and r["content"] == normal["text"]
                    for r in observed.call_args.kwargs["history"]
                )
            )
        self.turn(reopened, "Company on habitat")
        self.turn(reopened, "Company recall on")
        private = self.turn(reopened, "Private reef discussion")
        self.assertTrue(
            reopened.acknowledge_displayed(private["generation"], reopened.request_id, len(private["text"]))
        )
        self.turn(reopened, "Company off")
        with patch.object(self.fixture_model, "respond", wraps=self.fixture_model.respond) as observed:
            self.turn(reopened, "Resume ordinary daytime topic")
            self.assertFalse(
                any(r["content"] == private["text"] for r in observed.call_args.kwargs["history"])
            )

    def test_offline_display_context_does_not_cross_sessions(self):
        pilot = build_owner_pilot(
            {"state_directory": str(Path(self.store.path).parent)},
            self.store,
            self.fixture_model,
            "owner",
            daily_model_calls=20,
            allow_local_only=True,
            offline=True,
        )
        self.addCleanup(pilot.close)
        session = LocalVoiceSession(pilot, "owner")
        self.addCleanup(session.close)
        first = self.turn(session, "Describe the local observatory.")
        self.assertTrue(
            session.acknowledge_displayed(first["generation"], session.request_id, len(first["text"]))
        )
        with patch.object(self.fixture_model, "respond", wraps=self.fixture_model.respond) as observed:
            self.turn(session, "What did you say about astronomy?")
            self.assertTrue(
                any(
                    r["role"] == "assistant" and r["content"] == first["text"]
                    for r in observed.call_args.kwargs["history"]
                )
            )
        session.close()
        reopened = LocalVoiceSession(pilot, "owner")
        self.addCleanup(reopened.close)
        with patch.object(self.fixture_model, "respond", wraps=self.fixture_model.respond) as observed:
            self.turn(reopened, "What was the previous session topic?")
            self.assertFalse(any(r["content"] == first["text"] for r in observed.call_args.kwargs["history"]))

    def test_wire_requires_current_text_presentation_before_exact_ack(self):
        with self.lab(None) as (_, ws):
            self.assertEqual(
                next(e for e in self.events if e["type"] == "ready")["display_protocol"], DISPLAY_PROTOCOL
            )
            request = "a" * 24
            self.send(ws, {"type": "text", "text": "What is a galaxy?", "request": request})
            reply = self.until(ws, "reply")
            generation = reply["generation"]
            present = {
                "type": "reply-presentation",
                "generation": generation,
                "request": request,
                "mode": "text",
            }
            ack = {
                "type": "reply-displayed",
                "generation": generation,
                "request": request,
                "characters": len(reply["text"]),
            }

            def fence():
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")

            self.send(ws, ack)
            self.send(ws, present | {"request": "b" * 24})
            self.send(ws, ack)
            fence()
            self.assertEqual(self.messages(), [])
            self.send(ws, present)
            self.send(ws, ack | {"characters": 1})
            self.send(ws, ack | {"generation": generation + 1})
            fence()
            self.assertEqual(self.messages(), [])
            self.send(ws, ack)
            self.send(ws, ack)
            self.send(
                ws,
                {"type": "played", "generation": generation, "heard": len(reply["text"]), "complete": True},
            )
            fence()
            self.assertEqual(self.messages(), [reply["text"]])
            self.send(ws, {"type": "text", "text": "Another question?", "request": "b" * 24})
            second = self.until(ws, "reply")
            self.send(
                ws, present | {"generation": second["generation"], "request": "b" * 24, "mode": "speech"}
            )
            self.send(ws, present | {"generation": second["generation"], "request": "b" * 24})
            self.send(
                ws,
                ack
                | {
                    "generation": second["generation"],
                    "request": "b" * 24,
                    "characters": len(second["text"]),
                },
            )
            fence()
            self.assertEqual(self.messages(), [reply["text"]])

        with self.store.read_db() as db:
            rows = [
                tuple(row)
                for row in db.execute("SELECT state,heard FROM local_voice_turns ORDER BY generation")
            ]
        self.assertEqual(rows, [("displayed", 0), ("interrupted", 0)])
