"""Exact local daily briefing stop uses the existing durable cancel semantics."""

import json
import threading
import time
import unittest

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot import studio_briefing_controls as control
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
import test_pilot_briefing_schedule_status as fixture


class StudioBriefingControlTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.BriefingScheduleStatusTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store, self.pilot, self.session = self.f.store, self.f.pilot, self.f.session

    def binding(self):
        return (self.session.context_generation(), self.session.generation)

    def page(self):
        return control.project(self.session, *self.binding())

    def prepare(self, action):
        return control.prepare(self.session, *self.binding(), action)

    def confirm(self, action, proof, digest=None):
        return control.confirm(self.session, *self.binding(), action, digest or proof["digest"], proof)

    def test_only_verified_schedule_and_exact_second_confirmation(self):
        page = self.page()
        self.assertEqual(page["schedules"], [])
        self.assertFalse(page["setup_pending"])
        proposed = self.f.proposed()
        page = self.page()
        self.assertTrue(page["setup_pending"])
        self.assertIsNone(self.prepare(proposed))
        self.assertEqual(self.store.task(proposed)["state"], "proposed")
        action = self.f.schedule("09:15", first=90)
        before = self.store.task(action)
        page = self.page()
        schedule = next(row for row in page["schedules"] if row["schedule_id"] == action)
        self.assertEqual(schedule["local_time"], "09:15")
        self.assertTrue(schedule["enabled"])
        proof = self.prepare(action)
        self.assertEqual(proof["schedule"], schedule)
        self.assertEqual(self.store.task(action), before)
        self.assertEqual(self.confirm(action, proof, "f" * 64), "unavailable")
        self.assertEqual(
            control.confirm(self.session, *self.binding(), action, proof["digest"], None), "unavailable"
        )
        self.assertTrue(
            next(row for row in self.page()["schedules"] if row["schedule_id"] == action)["enabled"]
        )
        calls = len(self.f.fixture.model.contexts)
        self.assertEqual(self.confirm(action, proof), "stopped")
        stopped = next(row for row in self.page()["schedules"] if row["schedule_id"] == action)
        self.assertFalse(stopped["enabled"])
        self.assertIsNone(stopped["next_at"])
        self.assertEqual(self.store.task(action), before)
        self.assertIsNone(self.prepare(action))
        self.assertEqual(self.confirm(action, proof), "changed")
        self.assertEqual(len(self.f.fixture.model.contexts), calls)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-briefing-stop-confirmed'",
                    (action,),
                ).fetchone()[0],
                1,
            )
        self.assertFalse(self.f.fixture.connector.calls)

    def test_actual_due_scheduler_cascade_issuing_and_terminal_preserved(self):
        action = self.f.schedule("08:30")
        with self.store.read_db() as db:
            due = db.execute("SELECT next_at FROM schedules WHERE id=?", (action,)).fetchone()[0]
        self.f.fixture.now = due
        self.pilot.tick_schedules()
        with self.store.db() as db:
            occurrence = db.execute(
                "SELECT id FROM tasks WHERE parent=? AND kind='briefing'", (action,)
            ).fetchone()[0]
            db.execute("UPDATE tasks SET state='running',stage='issuing' WHERE id=?", (occurrence,))
            pending = self.store._enqueue(db, "owner", "briefing", {}, "fixture-pending", parent=action)
            child = self.store._enqueue(
                db, "owner", "sms", {"body": "Fixture pending child"}, "fixture-child", parent=pending
            )
            terminal = self.store._enqueue(
                db,
                "owner",
                "sms",
                {"body": "Fixture already accepted"},
                "fixture-terminal",
                parent=occurrence,
            )
            db.execute("UPDATE tasks SET state='accepted',stage='issuing' WHERE id=?", (terminal,))
            next_at = db.execute("SELECT next_at FROM schedules WHERE id=?", (action,)).fetchone()[0]
        self.session.close()
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(self.session.close)
        proof = self.prepare(action)
        self.assertIsNotNone(proof)
        self.assertEqual(self.confirm(action, proof), "stopped")
        self.assertEqual(self.store.task(occurrence)["state"], "running")
        self.assertEqual(self.store.task(occurrence)["stage"], "issuing")
        self.assertEqual(self.store.task(terminal)["state"], "accepted")
        self.assertEqual(self.store.task(pending)["state"], "cancelled")
        self.assertEqual(self.store.task(child)["state"], "cancelled")
        with self.store.read_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE parent=? AND kind='briefing'", (action,)
            ).fetchone()[0]
        self.f.fixture.now = next_at
        self.pilot.tick_schedules()
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE parent=? AND kind='briefing'", (action,)
                ).fetchone()[0],
                count,
            )
            self.assertEqual(
                db.execute("SELECT enabled FROM schedules WHERE id=?", (action,)).fetchone()[0], 0
            )
        self.assertFalse(self.f.fixture.connector.calls)

    def test_stale_tick_digest_expiry_scope_and_private_refused(self):
        action = self.f.schedule()
        proof = self.prepare(action)
        with self.store.db() as db:
            db.execute("UPDATE schedules SET next_at=next_at+60 WHERE id=?", (action,))
        self.assertEqual(self.confirm(action, proof), "changed")
        proof = self.prepare(action)
        self.f.fixture.now += control.PROOF_LIFETIME + 1
        self.assertEqual(self.confirm(action, proof), "changed")
        proof = self.prepare(action)
        self.assertIsNone(control.prepare(self.session, 99, self.session.generation, action))
        self.assertIsNone(control.project(self.session, self.session.context_generation(), 99))
        self.session.busy = True
        self.assertIsNone(self.page())
        self.session.busy = False
        self.session.owner_offline = True
        try:
            self.assertIsNone(self.page())
        finally:
            self.session.owner_offline = False
        reply = self.session.generate("Company on habitat", *self.session.begin("Company on habitat"))
        self.assertTrue(self.session.acknowledge(reply["generation"], len(reply["text"]), complete=True))
        self.assertIsNone(self.page())
        self.assertEqual(
            control.confirm(
                self.session, proof["scope"], proof["generation"], action, proof["digest"], proof
            ),
            "unavailable",
        )
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT enabled FROM schedules WHERE id=?", (action,)).fetchone()[0], 1
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-briefing-stop-confirmed'",
                    (action,),
                ).fetchone()[0],
                0,
            )

    def test_authenticated_socket_preview_cancel_exact_confirm_and_replay(self):
        action = self.f.schedule()
        initial = self.store.task(action)
        calls = len(self.f.fixture.model.contexts)
        lab = BrowserVoiceLab(self.pilot, "owner", port=0, local_reviews=True)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**value):
                        wire.send(json.dumps(value))

                    def get(kind):
                        deadline = time.monotonic() + 8
                        while time.monotonic() < deadline:
                            frame = json.loads(wire.recv(timeout=3))
                            if frame["type"] == kind:
                                return frame
                        self.fail(f"missing {kind}")

                    send(token=lab.token, studio_protocol="vance-studio-v1")
                    ready = get("ready")
                    self.assertTrue(ready["studio"]["briefing_controls_available"])
                    binding = {"scope": ready["studio"]["scope"], "generation": 0}

                    def request(kind, nonce, **extra):
                        send(type="studio-briefing-" + kind, request=nonce * 24, **binding, **extra)
                        return get("studio-briefing-" + ("result" if kind == "confirm" else kind))

                    send(type="studio-briefing-list", request="0" * 24, **binding, unexpected=True)
                    listed = request("list", "1")
                    self.assertEqual(listed["request"], "1" * 24)
                    self.assertTrue(listed["page"]["schedules"][0]["enabled"])
                    preview = request("preview", "2", schedule_id=action)["proof"]
                    self.assertIsNotNone(preview)

                    def confirm(nonce, preview_nonce, proof):
                        return request(
                            "confirm",
                            nonce,
                            schedule_id=action,
                            digest=proof["digest"],
                            preview_request=preview_nonce * 24,
                        )

                    self.assertEqual(confirm("3", "9", preview)["status"], "unavailable")
                    self.assertEqual(confirm("4", "2", preview)["status"], "unavailable")
                    preview = request("preview", "5", schedule_id=action)["proof"]
                    send(type="studio-briefing-cancel")
                    self.assertEqual(confirm("6", "5", preview)["status"], "unavailable")
                    preview = request("preview", "7", schedule_id=action)["proof"]
                    stopped = confirm("8", "7", preview)
                    self.assertEqual(stopped["status"], "stopped")
                    self.assertFalse(stopped["page"]["schedules"][0]["enabled"])
                    self.assertEqual(confirm("9", "7", preview)["status"], "unavailable")
            finally:
                lab.idle.wait(5)
                if lab.local_review_worker:
                    lab.local_review_worker.join(5)
                server.shutdown()
                thread.join(3)
        self.assertEqual(self.store.task(action), initial)
        self.assertEqual(len(self.f.fixture.model.contexts), calls)
        self.assertFalse(self.f.fixture.connector.calls)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-briefing-stop-confirmed'",
                    (action,),
                ).fetchone()[0],
                1,
            )

    def test_cancel_requires_normal_current_owner_and_exact_target(self):
        action = self.f.schedule()
        proof = self.prepare(action)
        self.assertIsNone(self.prepare("a" * 32))
        self.assertEqual(
            control.confirm(self.session, *self.binding(), "a" * 32, proof["digest"], proof), "unavailable"
        )
        self.session.close()
        self.assertIsNone(self.page())
        self.assertEqual(self.confirm(action, proof), "unavailable")
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT enabled FROM schedules WHERE id=?", (action,)).fetchone()[0], 1
            )


if __name__ == "__main__":
    unittest.main()
