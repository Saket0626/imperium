"""Synthetic central/protected journal erasure; no live grant or provider calls."""

from dataclasses import replace
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    local_review,
    studio_tasks_create as host,
    tasks_create_receipt_erase as erase,
    tasks_create_admission as admission,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_tasks_create_provider import CREATE
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.supervision import RuntimeLock
import test_pilot_tasks_create_workflow as workflow

ACCOUNT = workflow.ACCOUNT
TASK = workflow.TASK
REF = "VANCE_GOOGLE_TASKS_CREATE_ENCRYPTION_KEY"


class ReceiptEraseWorkflow(unittest.TestCase):
    def setUp(self):
        self.f = workflow.TasksCreateWorkflow()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store, self.journal = self.f.store, self.f.pilot.tasks_create_journal

    def issue(self, mode=None):
        action = self.f.propose()
        self.f.approve(action)
        if mode is not None:
            self.f.provider.post_mode = mode
        with self.f.provider.server():
            self.assertTrue(local_review.run_approved(self.f.pilot, ACCOUNT, action))
        self.assertEqual(self.store.task(action)["state"], "verified" if mode is None else "uncertain")
        self.assertEqual(self.f.provider.methods().count("POST"), 1)
        return action

    @contextlib.contextmanager
    def no_provider(self):
        with (
            patch("requests.sessions.Session.send", side_effect=AssertionError("no provider requests")),
            patch.object(
                GoogleTasksCreateConnectionStore, "load", side_effect=AssertionError("no grant access")
            ),
        ):
            yield

    def remove(self, action, confirm=lambda *_: True, account=ACCOUNT):
        with self.no_provider():
            return erase.erase_receipt(self.store, self.journal, account, action, confirm=confirm)

    def audit(self, action):
        with self.store.read_db() as db:
            return erase.receipt_erased(db, self.journal, ACCOUNT, action), [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM activity WHERE task_id=? AND event=?", (action, erase.AUDIT)
                )
            ]

    def verify_erased(self, action, approval):
        with self.assertRaises(ProviderError) as err:
            self.journal.recover(ACCOUNT, action)
        self.assertEqual(err.exception.code, "tasks-create-content-erased")
        with self.assertRaises(ProviderError) as err:
            self.journal.prepare(approval)
        self.assertEqual(err.exception.code, "tasks-create-content-erased")
        with self.assertRaises(ProviderError) as err:
            self.journal.prepare(replace(approval, operation_id="f" * 32))
        self.assertEqual(err.exception.code, "tasks-create-approval-reused")
        self.assertTrue(self.audit(action)[0])
        self.assertEqual(len(self.audit(action)[1]), 1)

    def test_verified_local_erasure_retains_original_outcome_and_replay_fences(self):
        action = self.issue()
        initial = self.store.task(action)
        approval = self.journal.recover(ACCOUNT, action)
        self.assertEqual(host.verified_reference(self.f.pilot, initial), TASK)
        self.f.session.close()
        with self.store.read_db() as db:
            messages = [dict(row) for row in db.execute("SELECT * FROM messages")]
            activity = [dict(row) for row in db.execute("SELECT * FROM activity")]
        confirmations = []
        self.assertEqual(self.remove(action, lambda *a: not confirmations.append(a)), "erased")
        self.assertEqual(confirmations, [(action, "verified")])
        self.verify_erased(action, approval)
        self.assertEqual(self.store.task(action), initial)
        self.assertIsNone(host.verified_reference(self.f.pilot, initial))
        from imperium.pilot import studio_activity
        from imperium.pilot.local_voice import LocalVoiceSession

        session = LocalVoiceSession(self.f.pilot, ACCOUNT)
        session.local_review_enabled = True
        self.addCleanup(session.close)
        detail = studio_activity.detail(session, action, session.context_generation())
        self.assertTrue(detail["receipt_content_erased"])
        self.assertEqual(detail["state"], "verified")
        self.assertNotIn("provider_reference", detail)
        # An exact historical verification label cannot resurrect the ID.
        self.assertNotIn(TASK, json.dumps(detail))
        session.close()
        with self.store.read_db() as db:
            self.assertEqual([dict(row) for row in db.execute("SELECT * FROM messages")], messages)
            self.assertEqual(
                [dict(row) for row in db.execute("SELECT * FROM activity WHERE event!=?", (erase.AUDIT,))],
                activity,
            )
        self.assertEqual(self.remove(action, lambda *_: self.fail("already erased")), "already-erased")
        self.assertEqual(len(self.audit(action)[1]), 1)
        # Owner-local central-to-protected crash: exact retry reconstructs only generic audit.
        with self.store.db() as db:
            db.execute("DELETE FROM activity WHERE event=? AND task_id=?", (erase.AUDIT, action))
        self.assertFalse(self.audit(action)[0])
        self.assertEqual(self.remove(action, lambda *_: self.fail("no repeat approval")), "already-erased")
        self.assertTrue(self.audit(action)[0])

    def test_known_and_unknown_uncertain_remain_duplicate_blocked(self):
        for mode in ("mismatch", "malformed"):
            with self.subTest(mode=mode):
                if mode == "malformed":
                    # Fresh fixture so earlier unresolved intent never replays.
                    self.f.doCleanups()
                    self.setUp()
                action = self.issue(mode)
                initial = self.store.task(action)
                approval = self.journal.recover(ACCOUNT, action)
                self.f.session.close()
                self.assertEqual(self.remove(action), "erased")
                self.verify_erased(action, approval)
                self.assertEqual(self.store.task(action), initial)
                with self.store.read_db() as db:
                    self.assertTrue(host.unresolved_same(db, ACCOUNT, workflow.ARGS))

    def test_revoked_and_expired_grant_do_not_gate_erasure(self):
        action = self.issue()
        self.f.session.close()
        first = admission.current_fence(self.store, ACCOUNT)
        mgr = GoogleTasksCreateConnectionStore(
            self.f.path / "google-tasks-create",
            self.f.key,
            current_epoch=lambda owner: admission.admission_epoch(self.store, owner),
            on_change=lambda *a: admission.apply_change(
                self.store, *a, expected_owner_epoch=first.owner_epoch
            ),
            clock=lambda: self.f.now,
        )
        # Revoke through real protected manager; central generation advances.
        self.assertTrue(
            mgr.revoke(ACCOUNT, expected_revision=first.revision, expected_epoch=first.admission_epoch)
        )
        self.f.now += 2000
        self.assertEqual(self.remove(action), "erased")
        self.assertTrue(self.audit(action)[0])

    def test_wrong_or_active_and_tampered_proof_denied(self):
        action = self.f.propose()
        self.assertEqual(self.remove(action), "unavailable")
        self.f.approve(action)
        with self.f.provider.server():
            self.assertTrue(local_review.run_approved(self.f.pilot, ACCOUNT, action))
        self.f.session.close()
        self.assertEqual(self.remove(action, account="peer"), "unavailable")
        self.assertEqual(self.remove("e" * 32), "unavailable")
        self.assertEqual(self.remove(action, lambda *_: False), "cancelled")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=? WHERE id=?", ("a" * 64, action))
        self.assertEqual(self.remove(action, lambda *_: self.fail("bad proof")), "unavailable")
        self.assertIsNotNone(self.journal.recover(ACCOUNT, action))

    def test_scope_change_after_confirmation_denied(self):
        action = self.issue()
        self.f.session.close()

        def change(*_):
            with self.store.db() as db:
                db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (ACCOUNT,))
            return True

        self.assertEqual(self.remove(action, change), "unavailable")
        self.assertIsNotNone(self.journal.recover(ACCOUNT, action))

    def test_worker_lock_and_private_scope_denied(self):
        action = self.issue()
        self.f.session.close()
        lock = RuntimeLock(self.f.path / "runtime/worker.lock")
        self.assertTrue(lock.claim())
        try:
            self.assertEqual(self.remove(action, lambda *_: self.fail("worker active")), "unavailable")
        finally:
            lock.close()
        with self.store.db() as db:
            db.execute(
                "INSERT OR REPLACE INTO company_state(account_id,context,enabled,generation,muted,updated) VALUES(?, 'personal',1,10,0,?)",
                (ACCOUNT, self.f.now),
            )
        self.assertEqual(self.remove(action, lambda *_: self.fail("private scope")), "unavailable")
        self.assertIsNotNone(self.journal.recover(ACCOUNT, action))

    def test_cli_private_tty_existing_key_without_client_or_grant(self):
        action = self.issue()
        self.f.session.close()
        cfg = {
            "version": 1,
            "state_directory": str(self.f.path),
            "google_tasks_create": {"enabled": False, "operations": [CREATE], "encryption_key_env": REF},
        }
        self.f.config_path.write_text(json.dumps(cfg), encoding="utf8")
        argv = ["--config", str(self.f.config_path), "--account", ACCOUNT, "--action-id", action]
        with (
            self.no_provider(),
            patch.dict(os.environ, {REF: self.f.key.decode()}),
            patch("sys.stdin.isatty", return_value=False),
        ):
            self.assertEqual(erase.main(argv), 1)
        with (
            self.no_provider(),
            patch.dict(os.environ, {REF: self.f.key.decode()}),
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", return_value="ERASE LOCAL RECEIPT " + action),
            patch("builtins.print") as printed,
        ):
            self.assertEqual(erase.main(argv), 0)
            self.assertNotIn(TASK, str(printed.call_args_list))
            self.assertNotIn(workflow.ARGS["title"], str(printed.call_args_list))
        self.assertTrue(self.audit(action)[0])

    def test_tombstone_and_audit_must_both_match(self):
        action = self.issue()
        self.f.session.close()
        self.assertEqual(self.remove(action), "erased")
        with self.journal._db() as db:
            db.execute("UPDATE create_operations SET review_key=?", ("f" * 64,))
        self.assertFalse(self.audit(action)[0])
        self.assertEqual(self.remove(action), "unavailable")

    def test_wrong_key_not_a_removal(self):
        action = self.issue()
        self.f.session.close()
        from imperium.pilot.google_tasks_create_journal import TaskCreateJournal

        wrong = TaskCreateJournal(self.journal.path.parent, Fernet.generate_key())
        with self.no_provider():
            self.assertEqual(
                erase.erase_receipt(
                    self.store, wrong, ACCOUNT, action, confirm=lambda *_: self.fail("wrong key")
                ),
                "unavailable",
            )
        self.assertIsNotNone(self.journal.recover(ACCOUNT, action))


@unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Windows PowerShell fixture")
class EraseLauncherFixture(unittest.TestCase):
    def test_copied_launcher_only_existing_dpapi_key_no_client_or_grant(self):
        source = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(prefix="vance-receipt-erasure-fixture-") as folder:
            base = Path(folder).resolve()
            repo = base / "repo"
            ops = repo / "ops"
            state = repo / "state"
            private = base / "secrets"
            ops.mkdir(parents=True)
            (state / "google-tasks-create").mkdir(parents=True)
            private.mkdir()
            wrapper = ops / "vance-google-tasks-create-receipt-erase.ps1"
            for name in (wrapper.name, "vance-provider-secret-reader.ps1"):
                shutil.copyfile(source / "ops" / name, ops / name)
            (state / "pilot.sqlite3").write_bytes(b"fixture-only-stub")
            (state / "google-tasks-create/google-tasks-create-operations.sqlite3").write_bytes(
                b"fixture-only-stub"
            )
            key = Fernet.generate_key().decode()
            config = {
                "version": 1,
                "state_directory": "state",
                "google_tasks_create": {"enabled": False, "operations": [CREATE], "encryption_key_env": REF},
            }
            config_path = repo / "owner.json"
            config_path.write_text(json.dumps(config), encoding="utf8")
            interpreter = Path(sys.executable)
            cfg = interpreter.parent.parent / "pyvenv.cfg"
            if not cfg.is_file():
                self.skipTest("Existing project venv required")
            python = repo / ".vance/activity-env/Scripts/python.exe"
            python.parent.mkdir(parents=True)
            shutil.copyfile(interpreter, python)
            shutil.copyfile(cfg, python.parent.parent / "pyvenv.cfg")
            module = repo / "prototype/imperium/pilot"
            module.mkdir(parents=True)
            (module.parent / "__init__.py").write_text("")
            (module / "__init__.py").write_text("")
            action = "a" * 32
            (module / "tasks_create_receipt_erase.py").write_text(
                "import os,sys\n"
                + f"assert {{n:v for n,v in os.environ.items() if n.startswith('VANCE_')}} == {{{REF!r}:{key!r}}}\n"
                + "assert 'HTTPS_PROXY' not in os.environ and os.environ['PYTHONNOUSERSITE']=='1'\n"
                + f"assert sys.argv[1]=='--config' and sys.argv[3:]==['--account','owner','--action-id',{action!r}]\nprint('FIXTURE_ERASURE_LAUNCH_OK')\n",
                encoding="utf8",
            )
            os_names = (
                "SystemRoot",
                "WINDIR",
                "SYSTEMDRIVE",
                "PATH",
                "TEMP",
                "TMP",
                "LOCALAPPDATA",
                "APPDATA",
                "USERPROFILE",
                "HOMEDRIVE",
                "HOMEPATH",
                "PROGRAMFILES",
                "PROGRAMFILES(X86)",
                "PROGRAMDATA",
                "COMSPEC",
                "PATHEXT",
            )
            environ = {name: os.environ[name] for name in os_names if name in os.environ}
            key_file = private / (REF.lower() + ".dpapi")
            protect = r"""$v=$env:VANCE_FIXTURE_KEY;$b=[Text.Encoding]::UTF8.GetBytes($v);try{$c=[Security.Cryptography.ProtectedData]::Protect($b,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser);[IO.File]::WriteAllBytes($env:VANCE_FIXTURE_FILE,$c)}finally{[Array]::Clear($b,0,$b.Length)}"""
            result = subprocess.run(
                ["pwsh", "-NoProfile", "-NonInteractive", "-Command", protect],
                env=environ | {"VANCE_FIXTURE_KEY": key, "VANCE_FIXTURE_FILE": str(key_file)},
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(key.encode(), key_file.read_bytes())

            def launch():
                return subprocess.run(
                    [
                        "pwsh",
                        "-NoProfile",
                        "-NonInteractive",
                        "-File",
                        str(wrapper),
                        "-Config",
                        str(config_path),
                        "-Account",
                        "owner",
                        "-ActionId",
                        action,
                        "-ProviderSecretDirectory",
                        str(private),
                    ],
                    env=environ
                    | {
                        "VANCE_GOOGLE_TASKS_CREATE_ACCESS_TOKEN": "fixture-unrelated-token",
                        "VANCE_GOOGLE_TASKS_ENCRYPTION_KEY": "fixture-unrelated-peer-key",
                        "HTTPS_PROXY": "http://example.test:1",
                    },
                    capture_output=True,
                    text=True,
                    timeout=20,
                )

            result = launch()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("FIXTURE_ERASURE_LAUNCH_OK", result.stdout)
            self.assertNotIn(key, result.stdout + result.stderr)
            key_file.unlink()
            result = launch()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FIXTURE_ERASURE_LAUNCH_OK", result.stdout)
            self.assertNotIn(key, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
