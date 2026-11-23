"""Local control contention and cleanup; no model, microphone or provider IO."""

from contextlib import contextmanager
import json
import socket
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

from websockets.sync.server import ServerConnection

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

    def test_socket_loss_during_reply_retires_worker_and_keeps_independent_work(self):
        for abrupt in (False, True):
            with self.subTest(abrupt=abrupt):
                sending, release_send, closing, release_close = (threading.Event() for _ in range(4))
                request = "b" * 24
                send, close = ServerConnection.send, LocalVoiceSession.close
                publications = []

                def held_send(connection, message, *args, **kwargs):
                    value = json.loads(message)
                    if value.get("request") == request and value["type"] in {"reply", "error"}:
                        publications.append(value["type"])
                        if value["type"] == "reply":
                            sending.set()
                            self.assertTrue(release_send.wait(4))
                    return send(connection, message, *args, **kwargs)

                def held_close(session):
                    closing.set()
                    self.assertTrue(release_close.wait(4))
                    return close(session)

                approved = self.store.enqueue(
                    "owner",
                    "action",
                    {
                        "name": "calendar.create",
                        "arguments": {
                            "summary": "Independent fixture",
                            "start": "2026-12-04T14:00:00-06:00",
                            "end": "2026-12-04T14:30:00-06:00",
                        },
                    },
                    f"approved-before-close-{abrupt}",
                    state="proposed",
                )
                self.assertTrue(self.store.approve("owner", approved))
                original_task = self.store.task(approved)
                with (
                    patch.object(ServerConnection, "send", held_send),
                    patch.object(LocalVoiceSession, "close", held_close),
                    patch.object(threading, "excepthook") as thread_error,
                    self.lab(None) as (lab, ws),
                ):
                    try:
                        self.send(ws, {"type": "text", "text": "Read a fixture"})
                        first_turn = self.until(ws, "turn")
                        first_reply = self.until(ws, "reply")
                        self.send(
                            ws,
                            {
                                "type": "played",
                                "generation": first_turn["generation"],
                                "heard": 7,
                                "complete": False,
                            },
                        )
                        self.send(ws, {"type": "text", "text": "A second fixture", "request": request})
                        second_turn = self.until(ws, "turn")
                        self.assertTrue(sending.wait(2))
                        token = lab.session.token
                        if abrupt:
                            ws.socket.shutdown(socket.SHUT_RDWR)
                        else:
                            ws.close()
                        self.assertTrue(closing.wait(2))
                        release_send.set()
                        lab.worker.join(2)
                        self.assertFalse(lab.worker.is_alive())
                        self.assertEqual(publications, ["reply"])
                        thread_error.assert_not_called()
                    finally:
                        release_send.set()
                        release_close.set()
                    self.assertTrue(lab.idle.wait(2))
                    self.assertTrue(token.event.is_set())
                    self.assertTrue(lab.cleanup_stats["session_persisted"])
                    self.assertIsNone(lab.session.reply)
                    self.assertIsNone(lab.session.playback_offer)
                    self.assertEqual(self.store.task(approved), original_task)
                    with self.store.db() as db:
                        turns = db.execute(
                            "SELECT generation,state,reply,heard,event_id FROM local_voice_turns "
                            "WHERE session_id=? ORDER BY generation",
                            (lab.session.id,),
                        ).fetchall()
                        self.assertEqual(
                            [tuple(row)[:4] for row in turns],
                            [
                                (first_turn["generation"], "interrupted", None, 7),
                                (second_turn["generation"], "interrupted", None, 0),
                            ],
                        )
                        heard = db.execute(
                            "SELECT content FROM messages WHERE role='assistant' AND event_id IN (?,?)",
                            (turns[0]["event_id"], turns[1]["event_id"]),
                        ).fetchall()
                        self.assertEqual([row[0] for row in heard], [first_reply["text"][:7]])

    def test_close_fences_control_already_read_from_the_socket(self):
        self.assertEqual(self.store.receive("owner", "enter", "Company on habitat"), "accepted")
        self.assertEqual(self.store.receive("owner", "online", "Company online"), "accepted")
        request = "a" * 24
        received, release = threading.Event(), threading.Event()
        recv = ServerConnection.recv

        def held_recv(connection, *args, **kwargs):
            if received.is_set() and lab.worker is not None:
                lab.worker.join(2)
            message = recv(connection, *args, **kwargs)
            if isinstance(message, str) and json.loads(message).get("request") == request:
                received.set()
                self.assertTrue(release.wait(4))
            return message

        with (
            patch.object(ServerConnection, "recv", held_recv),
            patch.object(threading, "excepthook") as thread_error,
            self.lab(None) as (lab, ws),
        ):
            try:
                self.send(ws, {"type": "text", "text": "Company offline", "request": request})
                self.assertTrue(received.wait(2))
                ws.close()
            finally:
                release.set()
            self.assertTrue(lab.idle.wait(3))
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT link FROM company_state").fetchone()[0], "online")
                self.assertEqual(db.execute("SELECT count(*) FROM local_voice_turns").fetchone()[0], 0)
            thread_error.assert_not_called()

    def test_close_keeps_playback_prefix_read_before_the_socket_closed(self):
        for kind in ("played", "interrupt"):
            with self.subTest(kind=kind):
                received, release = threading.Event(), threading.Event()
                recv = ServerConnection.recv

                def held_recv(connection, *args, **kwargs):
                    message = recv(connection, *args, **kwargs)
                    if isinstance(message, str) and json.loads(message).get("type") == kind:
                        received.set()
                        self.assertTrue(release.wait(4))
                    return message

                with patch.object(ServerConnection, "recv", held_recv), self.lab(None) as (lab, ws):
                    try:
                        self.send(ws, {"type": "text", "text": "Read aloud"})
                        reply = self.until(ws, "reply")
                        timing = {"complete": False} if kind == "played" else {}
                        self.send(ws, {"type": kind, "generation": reply["generation"], "heard": 7, **timing})
                        self.assertTrue(received.wait(2))
                        ws.close()
                    finally:
                        release.set()
                    self.assertTrue(lab.idle.wait(2))
                    with self.store.db() as db:
                        turn = db.execute(
                            "SELECT event_id,state,heard,reply FROM local_voice_turns WHERE session_id=?",
                            (lab.session.id,),
                        ).fetchone()
                        self.assertEqual(tuple(turn)[1:], ("interrupted", 7, None))
                        self.assertEqual(
                            db.execute(
                                "SELECT content FROM messages WHERE event_id=? AND role='assistant'",
                                (turn["event_id"],),
                            ).fetchone()[0],
                            reply["text"][:7],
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
            self.send(ws, {"type": "text", "text": "Continue by text"})
            self.until(ws, "reply")
            self.assertEqual(
                [m["content"] for m in self.store.history("owner") if m["role"] == "assistant"],
                [reply["text"][:5]],
            )
        with self.store.db() as db:
            first = db.execute("SELECT state,heard FROM local_voice_turns ORDER BY generation").fetchone()
            self.assertEqual(tuple(first), ("interrupted", 5))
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
            first = db.execute("SELECT state,heard FROM local_voice_turns").fetchone()
            self.assertEqual(tuple(first), ("interrupted", 5))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_unlocked_retry_does_not_restore_a_prefix_after_switching_context(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Private project wording"
        reply = session.generate(text, *session.begin(text))
        with self.writer():
            self.assertFalse(session.acknowledge(reply["generation"], 9))
            session.interrupt()
        self.assertEqual(self.store.receive("owner", "switch", "Company on drycrew"), "accepted")
        session.retry_stopped_playback()
        self.assertFalse(session.history_persisted)
        self.assertIsNone(session._pending_prefix)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM messages WHERE role='assistant'").fetchone()[0], 0
            )

    def test_played_prefix_saves_in_next_turn_if_writer_unlocks_after_stop(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "First fixture question"
        reply = session.generate(text, *session.begin(text))
        with self.writer() as release:
            self.assertFalse(session.acknowledge(reply["generation"], 8))
            session.interrupt()
            interrupt = session.interrupt

            def unlock_after_stop():
                generation = interrupt()
                self.assertFalse(session.interruption_persisted)
                release.set()
                with self.store.db(timeout=1) as barrier:
                    barrier.execute("BEGIN IMMEDIATE")
                return generation

            with patch.object(session, "interrupt", unlock_after_stop):
                fresh = session.begin("A second question")
        self.assertTrue(session.history_persisted)
        self.assertIsNone(session._pending_prefix)
        with self.store.read_db() as db:
            prefix, last_turn = db.execute(
                "SELECT role,content FROM messages ORDER BY id DESC LIMIT 2"
            ).fetchall()[::-1]
            self.assertEqual(tuple(prefix), ("assistant", reply["text"][:8]))
            self.assertEqual(tuple(last_turn), ("user", "A second question"))
        session.generate("A second question", *fresh)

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
