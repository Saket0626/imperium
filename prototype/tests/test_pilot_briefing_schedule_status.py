"""Read actual verified saved briefing schedules without a model or provider."""

import json
import threading
import unittest

import test_pilot_service as service_fixture
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession, PLAYBACK_PROTOCOL
from imperium.pilot.store import identity
from imperium.pilot.work_status import BRIEFING_SCHEDULE_TARGET, is_briefing_schedule_query, refresh, respond


QUESTION = "At what time is my daily briefing scheduled?"


class BriefingScheduleStatusTests(unittest.TestCase):
    def setUp(self):
        fixture = service_fixture.PilotServiceTests()
        fixture.setUp()
        self.fixture = fixture
        self.addCleanup(fixture.doCleanups)
        self.store, self.pilot = fixture.store, fixture.pilot
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)

    def proposed(self, clock="08:30", *, first=80):
        f = self.fixture
        previous = {row["id"] for row in self.store.status("owner")["tasks"] if row["kind"] == "action"}
        f.model.plan = {
            "action": {"name": "briefing.schedule", "arguments": {"local_time": clock}},
            "reply": "",
        }
        self.assertEqual(f.post(f"Set a daily briefing for {clock}.", first), "200 OK")
        f.drain()
        new = [
            row["id"]
            for row in self.store.status("owner")["tasks"]
            if row["kind"] == "action" and row["id"] not in previous
        ]
        self.assertEqual(len(new), 1)
        action = new[0]
        self.assertEqual(self.store.task(action)["state"], "proposed")
        return action

    def schedule(self, clock="08:30", *, first=80):
        action = self.proposed(clock, first=first)
        f = self.fixture
        self.assertEqual(f.post("APPROVE " + action, first + 1), "200 OK")
        f.drain()
        self.assertEqual(self.store.task(action)["state"], "verified")
        with self.store.read_db() as db:
            row = db.execute("SELECT local_time,enabled FROM schedules WHERE id=?", (action,)).fetchone()
            self.assertEqual(tuple(row), (clock, 1))
        return action

    def voice(self, question=QUESTION, *, defer=False):
        generation, event_id, token = self.session.begin(question)
        reply = self.session.generate(question, generation, event_id, token, defer_status_playback=defer)
        return generation, event_id, reply

    def test_narrow_schedule_questions_never_capture_setup_content_or_prior_work(self):
        for text in (
            QUESTION,
            "What time is my briefing?",
            "When does my morning briefing run?",
            "Is my daily briefing active?",
            "What's my briefing schedule?",
            "Do I have a daily briefing schedule?",
        ):
            self.assertTrue(is_briefing_schedule_query(text), text)
        for text in (
            "Set my daily briefing for 8:30 AM.",
            "Did you schedule my briefing?",
            "Read the latest briefing.",
            "When is my briefing scheduled? Change it to 8 AM.",
            "What does my briefing say?",
            "What should my briefing schedule be?",
            "What time did I ask you to schedule my briefing?",
        ):
            self.assertFalse(is_briefing_schedule_query(text), text)

    def test_none_and_pending_proposal_are_honest_direct_voice_reads(self):
        f = self.fixture
        before = len(f.model.contexts)
        _, _, none = self.voice()
        self.assertIn("verified daily briefing schedule", none["text"])
        self.assertEqual(none["timing"]["model_ms"], 0.0)
        self.assertEqual(none["timing"]["work_status"]["status_target"], BRIEFING_SCHEDULE_TARGET)
        self.assertEqual(none["timing"]["work_status"]["schedules"], [])
        self.assertEqual(len(f.model.contexts), before)
        action = self.proposed()
        before = len(f.model.contexts)
        _, _, pending = self.voice()
        self.assertIn("setup is pending", pending["text"])
        self.assertTrue(pending["timing"]["work_status"]["setup_pending"])
        self.assertEqual(pending["timing"]["work_status"]["schedules"], [])
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.assertEqual(len(f.model.contexts), before)
        self.assertEqual(f.connector.calls, [])

    def test_model_unavailable_does_not_block_saved_schedule_read(self):
        self.schedule()
        self.pilot.reasoner = None
        _, _, result = self.voice()
        self.assertIn("8:30 AM", result["text"])
        self.assertEqual(result["timing"]["model_ms"], 0.0)

    def test_verified_schedule_and_fresh_sms_before_dispatch(self):
        f = self.fixture
        action = self.schedule()
        self.fixture.sends.clear()
        before = len(f.model.contexts)
        status = identity("owner", "conversation", "SM" + f"{92:032x}")
        self.assertEqual(f.post(QUESTION, 92), "200 OK")
        self.assertTrue(self.pilot.run_once())
        saved = self.store.task(status)["result"]
        self.assertIn("8:30 AM", saved["reply"])
        evidence = saved["presentation"]["work_status"]
        self.assertEqual(evidence["status_target"], BRIEFING_SCHEDULE_TARGET)
        self.assertEqual(evidence["schedules"][0]["schedule_id"], action)
        self.assertTrue(evidence["schedules"][0]["enabled"])
        # Cancel after composing the status, before the actual SMS fixture
        # submission. The old active-time text must not leave the queue.
        self.assertEqual(f.post("CANCEL " + action, 93), "200 OK")
        f.drain()
        bodies = [item["body"] for item in f.sends]
        self.assertTrue(any("schedule I can verify is off" in body for body in bodies), bodies)
        self.assertFalse(any("8:30 AM CST" in body for body in bodies), bodies)
        self.assertEqual(len(f.model.contexts), before)
        self.assertEqual(f.connector.calls, [])

    def test_voice_off_before_playback_uses_current_schedule_snapshot(self):
        action = self.schedule()
        count = len(self.fixture.model.contexts)
        generation, _, pending = self.voice(defer=True)
        self.assertEqual(pending["type"], "playback-pending")
        # The actual approved fixture schedule remains durable but is now off.
        self.assertEqual(self.fixture.post("CANCEL " + action, 94), "200 OK")
        self.fixture.drain()
        value = self.session.prepare_playback(generation, None, include_binding=True)
        self.assertIsNotNone(value)
        self.assertEqual(value["status_target"], BRIEFING_SCHEDULE_TARGET)
        self.assertIn("schedule I can verify is off", value["text"])
        self.assertFalse(value["timing"]["work_status"]["schedules"][0]["enabled"])
        self.assertEqual(len(self.fixture.model.contexts), count)

    def test_stale_task_epoch_and_receipt_do_not_disclose_time(self):
        action = self.schedule()
        with self.store.db() as db:
            db.execute("UPDATE tasks SET epoch=epoch-1 WHERE id=?", (action,))
        _, _, reply = self.voice()
        self.assertEqual(reply["timing"]["work_status"]["schedules"], [])
        self.assertNotIn("8:30", reply["text"])

    def test_mismatching_schedule_receipt_is_not_verified(self):
        action = self.schedule()
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=? WHERE id=?", ('{"schedule_id":"not-this-schedule"}', action)
            )
        _, _, reply = self.voice()
        self.assertEqual(reply["timing"]["work_status"]["schedules"], [])
        self.assertNotIn("8:30", reply["text"])

    def test_multiple_current_schedules_and_due_read_do_not_claim_delivery(self):
        first = self.schedule("08:30", first=80)
        second = self.schedule("17:45", first=90)
        with self.store.read_db() as db:
            expected_due = db.execute(
                "SELECT MIN(next_at) FROM schedules WHERE id IN (?,?)", (first, second)
            ).fetchone()[0]
        self.fixture.now = expected_due
        self.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        # The status read alone never ticks the scheduler or dispatches work.
        _, _, reply = self.voice()
        self.assertIn("8:30 AM", reply["text"])
        self.assertIn("5:45 PM", reply["text"])
        self.assertIn("not delivery confirmations", reply["text"])
        evidence = reply["timing"]["work_status"]
        self.assertEqual({row["schedule_id"] for row in evidence["schedules"]}, {first, second})
        self.assertTrue(any(row["due"] for row in evidence["schedules"]))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='briefing'").fetchone()[0], 0)
        self.assertEqual(self.fixture.connector.calls, [])

    def test_none_snapshot_refreshes_if_a_schedule_is_approved_before_playback(self):
        generation, _, pending = self.voice(defer=True)
        self.assertEqual(pending["type"], "playback-pending")
        action = self.schedule()
        value = self.session.prepare_playback(generation, None, monitor_browser=True)
        self.assertIsNotNone(value)
        self.assertIn("8:30 AM", value["text"])
        self.assertEqual(value["timing"]["work_status"]["schedules"][0]["schedule_id"], action)
        self.assertEqual(self.fixture.post("CANCEL " + action, 94), "200 OK")
        self.fixture.drain()
        withdrawn = self.session.withdraw_changed_browser_status()
        self.assertIsNotNone(withdrawn)
        self.assertEqual(withdrawn["type"], "status-withdrawn")

    def test_authenticated_loopback_releases_current_schedule_not_stale_none(self):
        try:
            from websockets.sync.client import connect
            from websockets.sync.server import serve
        except ImportError:
            self.skipTest("optional voice-lab dependency not installed")
        lab = BrowserVoiceLab(self.pilot, "owner", port=0)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as ws:

                    def send(value):
                        ws.send(json.dumps(value))

                    def until(kind):
                        for _ in range(10):
                            value = json.loads(ws.recv(timeout=3))
                            if value["type"] == kind:
                                return value
                        self.fail(f"no {kind} event")

                    send({"token": lab.token, "playback_protocol": PLAYBACK_PROTOCOL})
                    until("ready")
                    request = "a" * 24
                    send({"type": "text", "text": QUESTION, "request": request})
                    turn = until("turn")
                    pending = until("playback-pending")
                    self.assertEqual(pending["generation"], turn["generation"])
                    action = self.schedule()
                    calls = len(self.fixture.model.contexts)
                    send({"type": "prepare-playback", "generation": turn["generation"], "request": request})
                    reply = until("reply")
                    self.assertEqual(reply["request"], request)
                    self.assertIn("8:30 AM", reply["text"])
                    self.assertEqual(reply["timing"]["work_status"]["schedules"][0]["schedule_id"], action)
                    self.assertEqual(len(self.fixture.model.contexts), calls)
                    send(
                        {
                            "type": "played",
                            "generation": turn["generation"],
                            "heard": len(reply["text"]),
                            "complete": True,
                        }
                    )
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
        self.assertEqual(self.fixture.connector.calls, [])

    def test_active_schedule_does_not_disclose_in_company_context(self):
        self.schedule()
        f = self.fixture
        self.assertEqual(f.post("Company on habitat", 95), "200 OK")
        f.drain()
        _, event_id, _ = self.session.begin(QUESTION)
        with self.assertRaisesRegex(ProviderError, "work-status-context-changed"):
            respond(self.store, self.store.account("owner"), QUESTION, event_id, channel="voice")

    def test_schedule_target_cannot_refresh_unrelated_or_other_account_turn(self):
        self.schedule()
        generation, event_id, _ = self.voice("What is the capital of France?")
        with self.store.read_db() as db:
            with self.assertRaisesRegex(ProviderError, "work-status-context-changed"):
                refresh(
                    self.store,
                    db,
                    self.store.account("owner"),
                    event_id,
                    BRIEFING_SCHEDULE_TARGET,
                    channel="voice",
                )
        account = dict(self.store.account("owner"), id="another-account")
        with self.assertRaisesRegex(ProviderError, "work-status-context-changed"):
            respond(self.store, account, QUESTION, event_id, channel="voice")


if __name__ == "__main__":
    unittest.main()
