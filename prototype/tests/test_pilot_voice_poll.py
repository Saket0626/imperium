"""Actual local poll/worker ordering with synthetic context controls, no model IO."""

import inspect
import json
import threading
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_voice_contention as fixtures


class PollRaceTests(unittest.TestCase):
    setUp = fixtures.VoiceContentionTests.setUp
    lab = fixtures.VoiceContentionTests.lab
    send = fixtures.VoiceContentionTests.send
    until = fixtures.VoiceContentionTests.until

    def test_consumed_pending_snapshot_cannot_interrupt_the_new_control_reply(self):
        entered, release_worker, captured, release_poll = [threading.Event() for _ in range(4)]
        self.addCleanup(release_worker.set)
        self.addCleanup(release_poll.set)
        original = LocalVoiceSession.context_generation
        armed = threading.Event()

        def context(session, db=None):
            if (
                db is None
                and armed.is_set()
                and inspect.currentframe().f_back.f_code.co_name == "handle"
                and not captured.is_set()
            ):
                captured.set()
                release_poll.wait(5)
            return original(session, db)

        def respond(**_):
            entered.set()
            release_worker.wait(5)
            return {"action": None, "reply": "Obsolete fixture reply."}, {}

        self.pilot.reasoner.respond = respond
        with patch.object(LocalVoiceSession, "context_generation", context), self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Fixture question"})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "text", "text": "Company on habitat"})
            self.until(ws, "waiting")
            armed.set()
            self.assertTrue(captured.wait(2))
            release_worker.set()
            reply = self.until(ws, "reply")
            self.assertEqual(reply["company"]["context"], "habitat")
            self.assertIsNotNone(lab.session.reply)
            release_poll.set()
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            next_event = json.loads(ws.recv(timeout=2))
            self.assertEqual(next_event["type"], "voice-selected")
            self.assertEqual(lab.session.generation, reply["generation"])
            self.assertEqual(lab.session.reply, reply["text"])
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )


if __name__ == "__main__":
    unittest.main()
