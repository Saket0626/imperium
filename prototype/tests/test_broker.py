import json
import tempfile
import threading
import unittest

from imperium.broker import Broker, Busy, Rejected, database


INTENT = {"venue": "Synthetic Tea Room", "date": "2030-06-12", "time": "18:00",
          "timezone": "America/Chicago", "party_size": 2}


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name, clock=lambda: 100)
        self.broker.grant("booking", "booking-fixture")

    def test_reopen_prunes_only_expired_calendar_reviews(self):
        from imperium.google_calendar import CalendarRetentionStore

        clock = [100]
        broker = Broker(self.temp.name, clock=lambda: clock[0])
        store = CalendarRetentionStore(broker)
        window = ('2030-03-10T06:00:00Z', '2030-03-11T05:00:00Z')
        first = store.retain('calendar', 'a' * 64, window, {b'a' * 32: b'b' * 32}, lambda: True)
        clock[0] += 30
        second = store.retain('workspace', 'c' * 64, window, {}, lambda: True)
        clock[0] = first['expires']
        Broker(self.temp.name, clock=lambda: clock[0])
        with database(broker.task_path) as db:
            value = db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone()[0]
            self.assertEqual(json.loads(value), {'calendar': first, 'workspace': second})
        Broker(self.temp.name, clock=lambda: clock[0], prune_calendar_retention=True)
        with database(broker.task_path) as db:
            value = db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone()[0]
            self.assertEqual(json.loads(value), {'workspace': second})
            self.assertEqual(db.execute("SELECT COUNT(*) FROM grants").fetchone()[0], 1)
        clock[0] = second['expires']
        Broker(self.temp.name, clock=lambda: clock[0], prune_calendar_retention=True)
        with database(broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone())

    def test_reopen_leaves_quarantined_and_malformed_calendar_reviews_for_state_review(self):
        from imperium.google_calendar import CalendarRetentionStore

        clock = [100]
        broker = Broker(self.temp.name, clock=lambda: clock[0])
        window = ('2030-03-10T06:00:00Z', '2030-03-11T05:00:00Z')
        saved = CalendarRetentionStore(broker).retain('calendar', 'a' * 64, window, {}, lambda: True)
        clock[0] = saved['expires']
        cases = [
            ('known restore', '1', json.dumps({'calendar': saved})),
            ('malformed', '0', '{"calendar":{}}'),
            ('deep malformed', '0', '['*1200 + ']'*1200),
            ('different epoch', '0', json.dumps({'calendar': dict(saved, epoch='00000000-0000-0000-0000-000000000000')})),
            ('clock rollback', '0', json.dumps({'calendar': dict(saved, created=clock[0]+1, expires=clock[0]+86401)})),
        ]
        for label, recovery, raw in cases:
            with self.subTest(label=label):
                with database(broker.task_path) as db:
                    db.execute("UPDATE meta SET value=? WHERE key='recovery_required'", (recovery,))
                    db.execute("INSERT OR REPLACE INTO meta VALUES('calendar_retained_review',?)", (raw,))
                Broker(self.temp.name, clock=lambda: clock[0], prune_calendar_retention=True)
                with database(broker.task_path) as db:
                    row = db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone()
                    self.assertEqual(row[0], raw)

    def admitted(self):
        task = self.broker.prepare(INTENT, "booking", 200)
        self.broker.admit(task["id"])
        return task["id"]

    def test_preparation_has_no_effect_and_issue_has_one_matching_witness(self):
        task = self.broker.prepare(INTENT, "booking", 200)
        self.assertEqual(self.broker.effects(), [])
        self.assertIsNone(task["generation"])
        self.broker.admit(task["id"])
        result = self.broker.issue(task["id"])
        self.assertEqual(result["outcome"], "committed-witness")
        self.assertEqual(result["receipt"]["intent_hash"], result["intent_hash"])
        with self.assertRaises(Rejected):
            self.broker.issue(task["id"])
        self.assertEqual(len(self.broker.effects()), 1)

    def test_completed_revoke_rejects_previously_admitted_task(self):
        operation = self.admitted()
        self.broker.revoke("booking")
        result = self.broker.issue(operation)
        self.assertEqual(result["outcome"], "pre-issue-rejected:revoked")
        self.assertFalse(result["issued"])
        self.assertEqual(self.broker.effects(), [])

    def test_expired_grant_generation_and_known_restore_do_not_dispatch(self):
        operation = self.admitted()
        self.broker.clock = lambda: 200
        self.assertEqual(self.broker.issue(operation)["outcome"], "pre-issue-rejected:expired")
        self.broker.clock = lambda: 100
        other = self.admitted()
        self.broker.grant("booking", "booking-fixture")
        self.assertEqual(self.broker.issue(other)["outcome"], "pre-issue-rejected:stale-generation")
        third = self.admitted()
        self.broker.quarantine_restore()
        self.assertEqual(self.broker.issue(third)["outcome"], "pre-issue-rejected:restore-unconfirmed")
        self.assertEqual(self.broker.effects(), [])

    def test_interruption_after_issue_without_effect_never_replays(self):
        operation = self.admitted()
        def interrupt(phase):
            if phase == "after-issued":
                raise RuntimeError("injected interruption")
        with self.assertRaises(RuntimeError):
            self.broker.issue(operation, _fault=interrupt)
        restarted = Broker(self.temp.name, clock=lambda: 100)
        self.assertEqual(restarted.reconcile(operation)["outcome"], "unknown-commit")
        with self.assertRaises(Rejected):
            restarted.issue(operation)
        self.assertEqual(restarted.effects(), [])

    def test_interruption_after_provider_commit_recovers_without_resubmit(self):
        operation = self.admitted()
        def interrupt(phase):
            if phase == "after-provider-commit":
                raise RuntimeError("injected interruption")
        with self.assertRaises(RuntimeError):
            self.broker.issue(operation, _fault=interrupt)
        restarted = Broker(self.temp.name, clock=lambda: 100)
        self.assertEqual(restarted.show(operation)["outcome"], "unknown-commit")
        restarted.revoke("booking")
        result = restarted.reconcile(operation)
        self.assertEqual((result["desired"], result["outcome"]), ("revoked", "committed-witness"))
        self.assertEqual(len(restarted.effects()), 1)

    def test_revoke_cannot_commit_in_issued_to_dispatch_gap(self):
        operation = self.admitted()
        paused, resume = threading.Event(), threading.Event()
        failures = []
        def pause(phase):
            if phase == "after-issued":
                paused.set()
                if not resume.wait(3):
                    raise RuntimeError("test gate timed out")
        def issue():
            try:
                self.broker.issue(operation, _fault=pause)
            except Exception as error:
                failures.append(error)
        worker = threading.Thread(target=issue)
        worker.start()
        try:
            self.assertTrue(paused.wait(3))
            with self.assertRaises(Busy):
                self.broker.revoke("booking")
        finally:
            resume.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, [])
        self.assertEqual(self.broker.revoke("booking")["state"], "applied")
        result = self.broker.show(operation)
        self.assertEqual((result["desired"], result["outcome"]), ("revoked", "committed-witness"))
        self.assertEqual(len(self.broker.effects()), 1)

    def test_restart_retains_positive_memory_and_filters_forget_revoke(self):
        for source in ("keep", "forget", "revoke"):
            self.broker.grant(source, "memory-fixture")
            self.broker.remember(source, "synthetic:" + source, source)
        self.assertEqual(len(self.broker.recall()), 3)
        self.assertEqual(self.broker.forget("forget")["purge"], "not-run")
        self.broker.revoke("revoke")
        restarted = Broker(self.temp.name, clock=lambda: 100)
        self.assertEqual(restarted.recall(), [{"id": "keep", "value": "synthetic:keep"}])

    def test_missing_or_wrong_capability_does_not_admit(self):
        self.broker.grant("memory", "memory-fixture")
        for grant in ("absent", "memory"):
            task = self.broker.prepare(INTENT, grant, 200)
            with self.assertRaises(Rejected):
                self.broker.admit(task["id"])
        self.assertEqual(self.broker.effects(), [])

    def test_expiry_during_issue_window_stops_before_effect(self):
        operation = self.admitted()
        def expire(phase):
            if phase == "after-issued":
                self.broker.clock = lambda: 201
        result = self.broker.issue(operation, _fault=expire)
        self.assertEqual(result["outcome"], "not-dispatched:expired")
        self.assertEqual(self.broker.effects(), [])
        with self.assertRaises(Rejected):
            self.broker.issue(operation)

    def test_frozen_intent_and_bounded_rejection(self):
        intent = dict(INTENT)
        task = self.broker.prepare(intent, "booking", 200)
        intent["venue"] = "Changed afterward"
        self.assertEqual(self.broker.show(task["id"])["intent"]["venue"], INTENT["venue"])
        for field, value in (("date", "20300612"), ("time", "18:00:59"), ("timezone", "X" * 1000),
                             ("party_size", True), ("venue", "   ")):
            bad = dict(INTENT)
            bad[field] = value
            with self.assertRaises(Rejected):
                self.broker.prepare(bad, "booking", 200)
        with self.assertRaises(Rejected):
            self.broker.prepare(INTENT, "booking", float("nan"))
        self.assertEqual(self.broker.effects(), [])


if __name__ == "__main__":
    unittest.main()
