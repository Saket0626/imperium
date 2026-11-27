"""Snooze is a local notice preference over the exact verified occurrence."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading
import time
import unittest

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot import studio_reminders as reminders
from imperium.pilot import studio_reminder_monitor as monitor
from imperium.pilot import studio_reminder_snooze as snoozing
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.store import Store, encode
import test_pilot_studio_reminders as reminder_fixture


class StudioReminderSnoozeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = reminder_fixture.StudioReminderTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.store = self.fixture.store
        self.session = self.fixture.session

    def row(self, action):
        with self.store.read_db() as db:
            return dict(db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (action,)).fetchone())

    def state(self, action):
        # Actual readonly connection; no Store migration or write lock.
        with closing(monitor._read_only(Path(self.store.path).resolve())) as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            row = db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (action,)).fetchone()
            return snoozing.current(db, row, self.fixture.now())

    def snooze(self, action, digest, revision=0, minutes=10, scope=None):
        return snoozing.snooze(
            self.session,
            self.session.context_generation() if scope is None else scope,
            action,
            digest,
            revision,
            minutes,
        )

    def due(self, text="Take the practice notebook."):
        action, digest, _, _ = self.fixture.schedule(text=text)
        self.fixture.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        return action, digest

    def reopen(self):
        self.session.close()
        self.store = Store(self.store.path, clock=self.fixture.store.clock)
        self.fixture.pilot.store = self.store
        self.session = LocalVoiceSession(self.fixture.pilot, "owner")
        self.session.local_reminders_enabled = True
        self.addCleanup(self.session.close)
        reminders.initialize(self.store)

    def test_exact_due_snooze_preserves_original_receipt_and_replay_cannot_extend(self):
        action, digest = self.due("PRIVATE TEST REMINDER TEXT")
        original = self.row(action)
        task = self.store.task(action)
        self.assertEqual(self.state(action), snoozing.SnoozeState())
        start = self.fixture.now()
        watch = monitor.ReminderMonitor(Path(self.store.path), "owner")
        self.assertEqual(watch.poll(now=start), "ready")
        self.assertEqual(reminders.notifications(self.session, self.fixture.scope())[0]["snooze_revision"], 0)
        self.assertEqual(self.snooze(action, digest), "snoozed")
        self.assertEqual(self.state(action), snoozing.SnoozeState(1, start + 600, True))
        self.assertEqual(watch.poll(now=start), "idle")
        self.assertEqual(reminders.notifications(self.session, self.fixture.scope()), [])
        saved = reminders.read(self.session, self.fixture.scope())[0]
        self.assertEqual((saved["snooze_revision"], saved["snoozed_until"]), (1, start + 600))
        due_wording = reminders.status_reply(self.session, self.fixture.scope(), "Which reminders are due?")
        self.assertIn("due", due_wording.lower())
        self.assertNotIn("PRIVATE TEST REMINDER TEXT", due_wording)
        spoken = reminders.status_reply(self.session, self.fixture.scope(), "Show snoozed reminders")
        self.assertIn("same local notice can return", spoken)
        self.assertIn("PRIVATE TEST REMINDER TEXT", spoken)
        guidance = reminders.status_reply(
            self.session, self.fixture.scope(), "Snooze the reminder for 10 minutes"
        )
        self.assertIn("Manage", guidance)
        self.assertIn("chang", guidance.lower())
        # A backwards clock step never releases a postponed occurrence early.
        self.fixture.advance(-120)
        self.assertTrue(self.state(action).active)
        self.assertEqual(watch.poll(now=self.fixture.now()), "idle")
        self.assertIn(
            "same local notice can return",
            reminders.status_reply(self.session, self.fixture.scope(), "Show snoozed reminders"),
        )
        self.fixture.advance(120)
        self.assertEqual(self.row(action), original)
        self.assertEqual(self.store.task(action), task)
        self.fixture.advance(1)
        self.assertEqual(self.snooze(action, digest, revision=0), "stale")
        self.assertEqual(self.snooze(action, digest, revision=1, minutes=60), "stale")
        self.assertEqual(self.state(action), snoozing.SnoozeState(1, start + 600, True))
        self.reopen()
        self.assertEqual(self.state(action), snoozing.SnoozeState(1, start + 600, True))
        self.assertEqual(reminders.notifications(self.session, self.session.context_generation()), [])
        self.assertEqual(watch.poll(now=self.fixture.now()), "idle")
        self.fixture.advance(599)
        self.assertEqual(self.state(action), snoozing.SnoozeState(1, start + 600, False))
        self.assertEqual(reminders.tick(self.session)["due"], 0)
        self.assertEqual(watch.poll(now=self.fixture.now()), "ready")
        notice = reminders.notifications(self.session, self.session.context_generation())[0]
        self.assertEqual(
            (notice["action_id"], notice["snooze_revision"], notice["snoozed_until"]), (action, 1, None)
        )
        self.assertEqual(self.snooze(action, digest, revision=0), "stale")
        # A fresh revision allows a new exact owner postponement, not replay.
        self.assertEqual(self.snooze(action, digest, revision=1, minutes=60), "snoozed")
        self.assertEqual(self.state(action), snoozing.SnoozeState(2, start + 4200, True))
        self.assertEqual(self.row(action), original)
        self.assertEqual(self.store.task(action), task)
        self.assertEqual(self.fixture.events(action, "due"), 1)
        self.assertEqual(self.fixture.events(action, "snoozed"), 2)
        with self.store.read_db() as db:
            rows = db.execute("SELECT * FROM studio_reminder_snoozes").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertNotIn("PRIVATE TEST", json.dumps([dict(row) for row in rows]))
            details = [
                row[0]
                for row in db.execute("SELECT detail FROM activity WHERE event='studio-reminder-snoozed'")
            ]
            self.assertNotIn("PRIVATE TEST", json.dumps(details))
        self.fixture.no_external()

    def test_scheduled_wrong_digest_duration_revision_and_private_quiet_cannot_snooze(self):
        action, digest, _, _ = self.fixture.schedule()
        self.assertEqual(self.snooze(action, digest), "unavailable")
        self.fixture.advance(61)
        self.assertEqual(reminders.tick(self.session)["due"], 1)
        for wrong_digest, revision, minutes in (
            ("f" * 64, 0, 10),
            (digest, -1, 10),
            (digest, True, 10),
            (digest, 0, 1),
            (digest, 0, True),
        ):
            with self.subTest(revision=revision, minutes=minutes):
                self.assertEqual(self.snooze(action, wrong_digest, revision, minutes), "unavailable")
        before = self.session.context_generation()
        self.fixture.preferences(quiet_start="00:00", quiet_end="00:00")
        self.assertEqual(self.snooze(action, digest), "unavailable")
        self.fixture.preferences(quiet_start=None, quiet_end=None)
        self.assertEqual(self.store.receive("owner", "private-start", "Company on habitat"), "accepted")
        self.assertEqual(self.snooze(action, digest, scope=before), "unavailable")
        self.assertEqual(self.snooze(action, digest), "unavailable")
        self.assertEqual(self.store.receive("owner", "private-end", "Company off"), "accepted")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id='owner'")
        self.assertEqual(self.snooze(action, digest), "unavailable")
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id='owner'")
        self.assertEqual(self.snooze(action, digest, scope=before), "unavailable")
        self.assertEqual(self.state(action), snoozing.SnoozeState())
        self.assertEqual(self.fixture.events(action, "snoozed"), 0)
        self.assertEqual(self.snooze(action, digest), "snoozed")
        self.fixture.no_external()

    def test_cancel_ack_and_original_deadline_override_snooze(self):
        cancelled, digest = self.due()
        self.assertEqual(self.snooze(cancelled, digest), "snoozed")
        self.assertEqual(
            reminders.cancel(self.session, self.session.context_generation(), cancelled, digest), "cancelled"
        )
        self.assertFalse(self.state(cancelled).active)
        self.assertEqual(self.snooze(cancelled, digest, revision=1), "unavailable")
        acknowledged, digest = self.due()
        self.assertEqual(self.snooze(acknowledged, digest), "snoozed")
        self.assertEqual(
            reminders.acknowledge(self.session, self.session.context_generation(), acknowledged, digest),
            "acknowledged",
        )
        self.assertFalse(self.state(acknowledged).active)
        late, digest = self.due()
        deadline = self.row(late)["notify_until"]
        self.fixture.advance(deadline - self.fixture.now() - 300)
        self.reopen()
        self.assertEqual(self.snooze(late, digest), "window-too-short")
        self.assertEqual(self.state(late), snoozing.SnoozeState())
        self.fixture.advance(300)
        self.assertEqual(self.snooze(late, digest), "unavailable")
        self.assertEqual(reminders.tick(self.session)["expired"], 1)
        self.assertEqual(self.row(late)["state"], "expired")
        self.fixture.no_external()

    def test_competing_owner_sessions_only_one_exact_revision_commits(self):
        action, digest = self.due()
        peer = LocalVoiceSession(self.fixture.pilot, "owner")
        peer.local_reminders_enabled = True
        self.addCleanup(peer.close)
        results = []
        barrier = threading.Barrier(2)

        def worker(session):
            barrier.wait(timeout=3)
            results.append(snoozing.snooze(session, session.context_generation(), action, digest, 0, 10))

        threads = [threading.Thread(target=worker, args=(item,)) for item in (self.session, peer)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(results.count("snoozed"), 1)
        self.assertIn(sorted(results), (["snoozed", "stale"], ["snoozed", "unavailable"]))
        self.assertEqual(self.state(action).revision, 1)
        self.assertEqual(self.fixture.events(action, "snoozed"), 1)
        self.fixture.no_external()

    def test_corrupt_metadata_and_erased_payload_fail_closed(self):
        action, digest = self.due()
        self.assertEqual(self.snooze(action, digest), "snoozed")
        deadline = self.row(action)["notify_until"]
        with self.store.db() as db:
            saved = dict(
                db.execute("SELECT * FROM studio_reminder_snoozes WHERE action_id=?", (action,)).fetchone()
            )
            db.execute(
                "UPDATE studio_reminder_snoozes SET updated_at=?,resume_at=? WHERE action_id=?",
                (deadline - 600, deadline, action),
            )
        # Even a syntactically consistent duration at the original expiry
        # is not a valid postponement; the writer never admits this boundary.
        with self.assertRaisesRegex(ProviderError, "local-reminder-snooze-unverified"):
            self.state(action)
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_reminder_snoozes SET action_digest=?,updated_at=?,resume_at=? WHERE action_id=?",
                ("f" * 64, saved["updated_at"], saved["resume_at"], action),
            )
        with self.assertRaisesRegex(ProviderError, "local-reminder-snooze-unverified"):
            self.state(action)
        self.assertIsNone(reminders.notifications(self.session, self.session.context_generation()))
        self.assertEqual(
            monitor.ReminderMonitor(Path(self.store.path), "owner").poll(now=self.fixture.now()),
            "unavailable",
        )
        self.assertEqual(self.snooze(action, digest, revision=1), "unavailable")
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_reminder_snoozes SET action_digest=? WHERE action_id=?", (digest, action)
            )
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode({"content_erased": True}), action))
        self.assertEqual(self.snooze(action, digest, revision=1), "unavailable")
        self.assertEqual(reminders.notifications(self.session, self.session.context_generation()), [])
        self.assertEqual(
            monitor.ReminderMonitor(Path(self.store.path), "owner").poll(now=self.fixture.now()), "idle"
        )
        self.assertEqual(self.fixture.events(action, "snoozed"), 1)
        self.fixture.no_external()

    def test_pre_migration_readonly_database_does_not_initialize_snooze_table(self):
        action, _ = self.due()
        # Simulate an old (never-snoozed) reminder journal regardless of the
        # writer's eventual additive startup migration. Disposable fixture only.
        with self.store.db() as db:
            db.execute("DROP TABLE IF EXISTS studio_reminder_snoozes")
        uri = Path(self.store.path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(
                snoozing.current(db, self.row(action), self.fixture.now()), snoozing.SnoozeState()
            )
            self.assertIsNone(
                db.execute("SELECT 1 FROM sqlite_master WHERE name='studio_reminder_snoozes'").fetchone()
            )
        self.fixture.no_external()

    def test_authenticated_wire_snooze_has_closed_payload_and_revision_result(self):
        action, digest = self.due()
        lab = BrowserVoiceLab(self.fixture.pilot, "owner", port=0, lifetime=60, local_reviews=True)
        self.assertTrue(lab.local_reminders)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**value):
                        wire.send(json.dumps(value))

                    def get(kind, predicate=lambda _value: True):
                        deadline = time.monotonic() + 8
                        while time.monotonic() < deadline:
                            frame = json.loads(wire.recv(timeout=4))
                            if frame["type"] == kind and predicate(frame):
                                return frame
                        self.fail(f"missing frame {kind}")

                    send(token=lab.token, studio_protocol="vance-studio-v1")
                    self.assertTrue(get("ready")["local_reminders"])
                    notice = get("studio-reminders", lambda value: bool(value.get("notifications")))
                    scope = notice["scope"]
                    exact = {
                        "scope": scope,
                        "action_id": action,
                        "digest": digest,
                        "revision": 0,
                        "minutes": 10,
                    }
                    for fields in (exact | {"scope": scope + 1}, exact | {"digest": "f" * 64}):
                        send(type="studio-reminder-snooze", **fields)
                        self.assertEqual(get("studio-reminder-result")["status"], "unavailable")
                    # An unrecognized field and duration must not acquire local authority.
                    send(type="studio-reminder-snooze", **(exact | {"text": "approve all"}))
                    send(type="studio-reminder-snooze", **(exact | {"minutes": 15}))
                    send(type="studio-reminder-list", scope=scope, offset=0)
                    self.assertIsNone(get("studio-reminder-list")["reminders"][0]["snoozed_until"])
                    self.assertEqual(self.state(action), snoozing.SnoozeState())
                    send(type="studio-reminder-snooze", **exact)
                    result = get("studio-reminder-result")
                    self.assertEqual(
                        (result["operation"], result["status"], result["revision"], result["minutes"]),
                        ("snooze", "snoozed", 0, 10),
                    )
                    get("studio-reminders", lambda value: value.get("notifications") == [])
                    send(type="studio-reminder-snooze", **exact)
                    self.assertEqual(get("studio-reminder-result")["status"], "stale")
                    send(type="studio-reminder-list", scope=scope, offset=0)
                    saved = get("studio-reminder-list")["reminders"][0]
                    self.assertEqual(
                        (saved["snooze_revision"], saved["snoozed_until"]), (1, self.fixture.now() + 600)
                    )
            finally:
                server.shutdown()
                thread.join(3)
                self.assertTrue(lab.idle.wait(3))
                if lab.local_review_worker:
                    lab.local_review_worker.join(3)
        self.assertEqual(self.fixture.events(action, "snoozed"), 1)
        self.fixture.no_external()


if __name__ == "__main__":
    unittest.main()
