"""Independent broker review. os._exit is process death after a returned SQLite commit, not host power loss."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

from imperium.broker import Broker, Busy, Rejected


INTENT = {"venue": "Synthetic Tea Room", "date": "2030-06-12", "time": "18:00",
          "timezone": "America/Chicago", "party_size": 2}
PROTO = Path(__file__).resolve().parents[1]


def provider_state(root):
    database = sqlite3.connect(Path(root) / "simulated-provider.sqlite3")
    database.row_factory = sqlite3.Row
    epoch = database.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
    rows = [dict(row) for row in database.execute(
        "SELECT operation, intent_hash, receipt FROM effects ORDER BY operation")]
    database.close()
    return epoch, rows


def task_state(root, operation):
    database = sqlite3.connect(Path(root) / "tasks.sqlite3")
    database.row_factory = sqlite3.Row
    row = database.execute(
        "SELECT id, issued, outcome, desired, receipt, provider_epoch, intent_hash, generation "
        "FROM tasks WHERE id=?", (operation,)).fetchone()
    recovery = database.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone()[0]
    memory = [dict(item) for item in database.execute(
        "SELECT id, value, grant_id, generation, forgotten FROM memory ORDER BY id")]
    database.close()
    return dict(row), recovery, memory


def set_provider_epoch(root, epoch):
    database = sqlite3.connect(Path(root) / "simulated-provider.sqlite3")
    database.execute("UPDATE meta SET value=? WHERE key='epoch'", (epoch,))
    database.commit()
    database.close()


def replace_receipt_body(root, operation, body):
    database = sqlite3.connect(Path(root) / "simulated-provider.sqlite3")
    database.execute("UPDATE effects SET receipt=? WHERE operation=?", (body, operation))
    database.commit()
    database.close()


def run_exit(root, operation, phase):
    script = Path(root) / "exit_child.py"
    script.write_text(textwrap.dedent("""\
        import os, sys
        from imperium.broker import Broker
        root, operation, phase = sys.argv[1:]
        broker = Broker(root, clock=lambda: 100)
        def stop(name):
            if name == phase:
                os._exit(86)
        broker.issue(operation, _fault=stop)
        os._exit(0)
    """))
    return subprocess.run(
        [sys.executable, str(script), root, operation, phase],
        cwd=root,
        env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(PROTO)},
        capture_output=True,
        text=True,
        timeout=15,
    )


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = self.temp.name
        self.broker = Broker(self.root, clock=lambda: 100)
        self.broker.grant("booking", "booking-fixture")

    def admitted(self):
        task = self.broker.prepare(INTENT, "booking", 200)
        self.broker.admit(task["id"])
        return task["id"]

    def test_exit_after_issued_marker_reconciles_without_replay(self):
        operation = self.admitted()
        child = run_exit(self.root, operation, "after-issued")
        self.assertEqual(child.returncode, 86, child.stderr)
        stored, recovery, _ = task_state(self.root, operation)
        epoch, rows = provider_state(self.root)
        self.assertEqual(stored["issued"], 1)
        self.assertEqual(stored["outcome"], "unknown-commit")
        self.assertIsNone(stored["receipt"])
        self.assertEqual(recovery, "0")
        self.assertEqual(rows, [])
        self.assertEqual(epoch, stored["provider_epoch"])
        restarted = Broker(self.root, clock=lambda: 100)
        self.assertEqual(restarted.reconcile(operation)["outcome"], "unknown-commit")
        with self.assertRaises(Rejected):
            restarted.issue(operation)
        self.assertEqual(provider_state(self.root)[1], [])

    def test_exit_after_provider_row_reconciles_once_from_that_row(self):
        operation = self.admitted()
        child = run_exit(self.root, operation, "after-provider-commit")
        self.assertEqual(child.returncode, 86, child.stderr)
        stored, _, _ = task_state(self.root, operation)
        epoch, rows = provider_state(self.root)
        self.assertEqual(stored["outcome"], "unknown-commit")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["operation"], operation)
        self.assertEqual(rows[0]["intent_hash"], stored["intent_hash"])
        receipt = json.loads(rows[0]["receipt"])
        self.assertEqual(receipt["operation"], operation)
        self.assertEqual(receipt["intent_hash"], stored["intent_hash"])
        self.assertEqual(receipt["provider_epoch"], epoch)
        restarted = Broker(self.root, clock=lambda: 100)
        restarted.revoke("booking")
        result = restarted.reconcile(operation)
        self.assertEqual((result["desired"], result["outcome"]), ("revoked", "committed-witness"))
        self.assertEqual(result["receipt"], receipt)
        with self.assertRaises(Rejected):
            restarted.issue(operation)
        self.assertEqual(provider_state(self.root)[1], rows)

    def test_other_process_lock_applies_no_grant_change(self):
        before = task_state(self.root, self.admitted())[0]
        script = Path(self.root) / "lock_child.py"
        script.write_text(textwrap.dedent("""\
            import fcntl, os, sys, time
            from pathlib import Path
            root = Path(sys.argv[1])
            ready, release = root / "lock-ready", root / "lock-release"
            with (root / "broker.lock").open("a+b") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                ready.write_text("held")
                for _ in range(80):
                    if release.exists():
                        os._exit(0)
                    time.sleep(0.05)
            os._exit(2)
        """))
        child = subprocess.Popen(
            [sys.executable, str(script), self.root],
            cwd=self.root,
            env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(PROTO)},
        )
        try:
            deadline = time.monotonic() + 5
            while not (Path(self.root) / "lock-ready").exists():
                if time.monotonic() > deadline:
                    self.fail("lock child did not acquire the broker lock")
                time.sleep(0.02)
            with self.assertRaises(Busy):
                self.broker.grant("booking", "booking-fixture")
            database = sqlite3.connect(Path(self.root) / "tasks.sqlite3")
            generation = database.execute("SELECT generation, active FROM grants WHERE id='booking'").fetchone()
            database.close()
            self.assertEqual(tuple(generation), (1, 1))
            self.assertEqual(task_state(self.root, before["id"])[0]["outcome"], "admitted")
        finally:
            (Path(self.root) / "lock-release").write_text("go")
            child.wait(timeout=5)
        self.assertEqual(child.returncode, 0)
        renewed = self.broker.grant("booking", "booking-fixture")
        self.assertEqual(renewed["generation"], 2)

    def test_replaced_provider_epoch_does_not_dispatch_or_promote(self):
        operation = self.admitted()
        set_provider_epoch(self.root, "replaced-before-issue")
        rejected = self.broker.issue(operation)
        self.assertEqual(rejected["outcome"], "pre-issue-rejected:provider-epoch-unconfirmed")
        self.assertEqual(rejected["issued"], 0)
        self.assertEqual(provider_state(self.root)[1], [])
        fresh = self.admitted()
        child = run_exit(self.root, fresh, "after-provider-commit")
        self.assertEqual(child.returncode, 86, child.stderr)
        set_provider_epoch(self.root, "replaced-before-reconcile")
        restarted = Broker(self.root, clock=lambda: 100)
        result = restarted.reconcile(fresh)
        _, rows = provider_state(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(result["outcome"], "unknown-commit")
        with self.assertRaises(Rejected):
            restarted.issue(fresh)

    def test_cached_witness_is_not_current_after_provider_epoch_replacement(self):
        operation = self.admitted()
        committed = self.broker.issue(operation)
        self.assertEqual(committed["outcome"], "committed-witness")
        set_provider_epoch(self.root, "replaced-after-witness")
        restarted = Broker(self.root, clock=lambda: 100)
        shown = restarted.reconcile(operation)
        live, rows = provider_state(self.root)
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(live, shown["receipt"]["provider_epoch"])
        self.assertNotEqual(shown["outcome"], "committed-witness")

    def test_provider_receipt_body_must_match_its_row(self):
        operation = self.admitted()
        child = run_exit(self.root, operation, "after-provider-commit")
        self.assertEqual(child.returncode, 86, child.stderr)
        stored, _, _ = task_state(self.root, operation)
        replace_receipt_body(self.root, operation, json.dumps({
            "operation": "different-operation",
            "intent_hash": "0" * 64,
            "provider_epoch": stored["provider_epoch"],
            "adapter": "simulated",
            "receipt_id": "tampered",
        }))
        restarted = Broker(self.root, clock=lambda: 100)
        result = restarted.reconcile(operation)
        self.assertEqual(result["outcome"], "unknown-commit")
        self.assertIsNone(result["receipt"])

    def test_regrant_does_not_revive_previous_memory_generation(self):
        self.broker.grant("mem", "memory-fixture")
        self.broker.remember("fact", "synthetic-one", "mem")
        self.broker.revoke("mem")
        self.broker.grant("mem", "memory-fixture")
        self.assertEqual(self.broker.recall(), [])
        _, _, memory = task_state(self.root, self.admitted())
        self.assertEqual(memory[0]["value"], "synthetic-one")
        self.assertEqual(memory[0]["forgotten"], 0)

    def test_known_restore_does_not_keep_memory_authority(self):
        self.broker.grant("mem", "memory-fixture")
        self.broker.remember("fact", "synthetic-fact", "mem")
        self.broker.quarantine_restore()
        with self.subTest("recall"):
            self.assertEqual(self.broker.recall(), [])
        with self.subTest("remember"):
            with self.assertRaises(Rejected):
                self.broker.remember("later", "synthetic-later", "mem")

    def test_quarantine_rejects_new_grant_and_source_but_plan_worked_before(self):
        content = (PROTO / "fixtures" / "syllabus.txt").read_bytes()
        self.broker.grant("syllabus", "source-fixture")
        self.broker.register_source("fixture-syllabus", content, "v1", "syllabus")
        planned = self.broker.plan("fixture-syllabus")
        self.assertEqual(planned["status"], "supported")
        self.assertEqual(planned["value"], "Friday")
        self.assertEqual(planned["reason"], "apply-override")
        self.assertEqual(planned["adapter"], "closed-synthetic-template")
        self.broker.quarantine_restore()
        for call in (
            lambda: self.broker.grant("later", "source-fixture"),
            lambda: self.broker.register_source("fixture-other", content, "v2", "syllabus"),
            lambda: self.broker.plan("fixture-syllabus"),
        ):
            with self.assertRaises(Rejected) as caught:
                call()
            self.assertEqual(str(caught.exception), "restore-unconfirmed")
        database = sqlite3.connect(Path(self.root) / "tasks.sqlite3")
        grants = database.execute("SELECT id FROM grants ORDER BY id").fetchall()
        sources = database.execute("SELECT id, revision FROM sources").fetchall()
        recovery = database.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone()[0]
        database.close()
        self.assertEqual([row[0] for row in grants], ["booking", "syllabus"])
        self.assertEqual([tuple(row) for row in sources], [("fixture-syllabus", "v1")])
        self.assertEqual(recovery, "1")
        restarted = Broker(self.root, clock=lambda: 100)
        self.assertEqual(restarted.status()["store"]["recovery_required"], "1")
        with self.assertRaises(Rejected):
            restarted.plan("fixture-syllabus")

    def test_malformed_current_receipt_keeps_historical_witness(self):
        operation = self.admitted()
        committed = self.broker.issue(operation)
        historical = committed["receipt"]
        self.assertEqual(committed["outcome"], "committed-witness")
        replace_receipt_body(self.root, operation, "{")
        restarted = Broker(self.root, clock=lambda: 100)
        shown = restarted.reconcile(operation)
        _, rows = provider_state(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["receipt"], "{")
        self.assertEqual(shown["outcome"], "unknown-current-provider")
        self.assertEqual(shown["receipt"], historical)
        self.assertEqual(shown["receipt_scope"], "historical-fixture-witness")
        self.assertEqual(shown["evidence_freshness"], "same-epoch")
        with self.assertRaises(Rejected):
            restarted.issue(operation)


if __name__ == "__main__":
    unittest.main()
