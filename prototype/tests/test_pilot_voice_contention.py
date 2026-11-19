"""Local control contention and cleanup; no model, microphone or provider IO."""

from contextlib import contextmanager
import json
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.contracts import ProviderError
from imperium.pilot.reasoning import ChatReasoner
import test_pilot_voice_analysis as fixtures


class VoiceContentionTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    until = fixtures.VoiceAnalysisTests.until

    @contextmanager
    def writer(self):
        locked, release = threading.Event(), threading.Event()

        def hold():
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                locked.set()
                release.wait(5)

        worker = threading.Thread(target=hold)
        worker.start()
        try:
            self.assertTrue(locked.wait(2))
            yield release
        finally:
            release.set()
            worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_busy_voice_preference_keeps_stop_available_and_does_not_retry(self):
        before = self.store.account("owner")["preferences"]
        with (
            patch.object(ChatReasoner, "respond", side_effect=AssertionError("unexpected inference")),
            self.lab(None) as (lab, ws),
        ):
            with self.writer() as release:
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.send(ws, {"type": "interrupt", "generation": 0, "heard": 0})
                failed = json.loads(ws.recv(timeout=1))
                stopped = json.loads(ws.recv(timeout=1))
                self.assertEqual(failed["type"], "voice-selection-error")
                self.assertEqual(failed["code"], "voice-preferences-busy")
                self.assertEqual(stopped["type"], "interrupted")
                self.assertFalse(stopped["external_work_cancelled"])
                self.assertFalse(release.is_set())
            self.assertEqual(self.store.account("owner")["preferences"], before)
            self.assertTrue(lab.session.current(stopped["generation"]))
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            saved = self.until(ws, "voice-selected")
            self.assertEqual(saved["voice"]["voice_id"], "fixture")
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM activity WHERE event='preferences-updated'").fetchone()[
                        0
                    ],
                    1,
                )
                self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(self.fixture_model.calls, [])

    def test_close_fences_memory_and_releases_handler_while_writer_is_held(self):
        with self.lab(None) as (lab, ws):
            session = lab.session
            session.begin("Fixture turn")
            generation, token = session.generation, session.token
            session.reply = "Unplayed fixture text"
            with self.writer() as release:
                self.assertFalse(session.close())
                self.assertTrue(session.closed)
                self.assertTrue(token.event.is_set())
                self.assertIsNone(session.reply)
                self.assertFalse(session.current(generation))
                self.assertFalse(session.acknowledge(generation, 1))
                ws.close()
                self.assertTrue(lab.idle.wait(1))
                self.assertFalse(release.is_set())
                self.assertFalse(lab.cleanup_stats["session_persisted"])
                self.assertEqual(lab.cleanup_stats["analysis"], "closed")
            self.assertTrue(session.close())  # Explicit local cleanup can persist once unlocked.
            with self.store.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT expires FROM local_voice_sessions WHERE id=?", (session.id,)
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    db.execute("SELECT state FROM local_voice_turns").fetchone()[0], "interrupted"
                )

    def test_active_reply_stop_fences_generation_even_when_both_journal_writes_are_busy(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Fixture question"})
            reply = self.until(ws, "reply")
            old, token = reply["generation"], lab.session.token
            with self.writer():
                self.send(ws, {"type": "interrupt", "generation": old, "heard": 5})
                stopped = json.loads(ws.recv(timeout=1))
                self.assertEqual(stopped["type"], "interrupted")
                self.assertFalse(stopped["context_saved"])
                self.assertFalse(stopped["journal_saved"])
                self.assertFalse(stopped["external_work_cancelled"])
                self.assertTrue(token.event.is_set())
                self.assertIsNone(lab.session.reply)
                self.assertFalse(lab.session.current(old))
                self.assertFalse(lab.session.acknowledge(old, len(reply["text"])))
            self.assertFalse(any(m["role"] == "assistant" for m in self.store.history("owner")))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT state FROM local_voice_turns").fetchone()[0], "interrupted")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_request_cancel_reports_busy_journal(self):
        request = "a" * 24
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Fixture question", "request": request})
            reply = self.until(ws, "reply")
            generation = reply["generation"]
            with self.writer():
                self.send(ws, {"type": "played", "generation": generation, "heard": 5, "complete": False})
                self.until(ws, "history-unavailable")
                self.send(ws, {"type": "cancel-reply", "request": request})
                stopped = self.until(ws, "interrupted")
                self.assertFalse(stopped["context_saved"])
                self.assertFalse(stopped["journal_saved"])
                self.assertFalse(stopped["external_work_cancelled"])
                self.assertFalse(lab.session.current(generation))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT state FROM local_voice_turns").fetchone()[0], "interrupted")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_busy_playback_ack_is_reported_and_same_cumulative_ack_can_save_once(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Fixture question"})
            reply = self.until(ws, "reply")
            played = {
                "type": "played",
                "generation": reply["generation"],
                "heard": len(reply["text"]),
                "complete": True,
            }
            with self.writer():
                self.send(ws, played)
                failed = json.loads(ws.recv(timeout=1))
                self.assertEqual(failed["type"], "history-unavailable")
                self.assertFalse(lab.session.history_persisted)
                self.assertEqual(lab.session.reply, reply["text"])
            self.assertFalse(any(m["role"] == "assistant" for m in self.store.history("owner")))
            self.send(ws, played)
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.assertTrue(lab.session.history_persisted)
            self.assertIsNone(lab.session.reply)
            self.assertEqual(
                [m["content"] for m in self.store.history("owner") if m["role"] == "assistant"],
                [reply["text"]],
            )
            with self.writer():
                self.assertFalse(
                    lab.session.acknowledge(played["generation"], played["heard"], complete=True)
                )
                self.assertTrue(lab.session.history_persisted)

    def test_session_cleanup_error_cannot_skip_analysis_or_slot_release(self):
        with self.lab(None) as (lab, ws):
            with (
                patch.object(LocalVoiceSession, "close", side_effect=OSError("fixture persistence failure")),
                patch.object(lab.analysis, "close", wraps=lab.analysis.close) as analysis,
            ):
                ws.close()
                self.assertTrue(lab.idle.wait(1))
                analysis.assert_called_once()
                self.assertEqual(lab.cleanup_stats["session"], "failed")
                self.assertTrue(lab.slot.acquire(blocking=False))
                lab.slot.release()

    def test_analysis_cleanup_error_cannot_keep_handler_occupied(self):
        with self.lab(None) as (lab, ws):
            with patch.object(lab.analysis, "close", side_effect=OSError("fixture transport failure")):
                ws.close()
                self.assertTrue(lab.idle.wait(1))
                self.assertEqual(lab.cleanup_stats["analysis"], "failed")
                self.assertTrue(lab.slot.acquire(blocking=False))
                lab.slot.release()

    def test_connection_setup_failure_still_closes_the_sqlite_handle(self):
        connection = Mock()
        connection.execute.side_effect = sqlite3.OperationalError("fixture pragma failure")
        with (
            patch("imperium.pilot.store.sqlite3.connect", return_value=connection),
            self.assertRaises(sqlite3.OperationalError),
        ):
            with self.store.db(timeout=0.1):
                self.fail("connection setup should fail before yielding")
        connection.close.assert_called_once()

    def test_revoked_session_cannot_save_voice_preferences_in_the_new_transaction(self):
        before = self.store.account("owner")["preferences"]
        with self.lab(None) as (lab, _):
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
            with self.assertRaises(ProviderError) as error:
                lab.session.select_voice("fixture", "en-US")
            self.assertEqual(error.exception.code, "voice-session-expired")
            self.assertEqual(self.store.account("owner")["preferences"], before)
