"""Exact OS-held owner role proof; local session rows only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.pilot import studio_owner_role as role
from imperium.pilot.local_voice import SCHEMA as VOICE_SCHEMA
from imperium.pilot.store import Store


class OwnerStudioRoleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="vance-owner-role-tests-")
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "pilot.sqlite3", clock=lambda: 1000.0)
        for account, phone, number in (
            ("owner", "+13125550101", "+13125550102"),
            ("other", "+13125550103", "+13125550104"),
        ):
            self.store.register(account, phone, number, "123456", "America/Chicago", sms_provider="bandwidth")
            self.store.set_provisioned(account, verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
            db.executescript(VOICE_SCHEMA + role.SCHEMA)

    def instance(self, account="owner"):
        r = role.OwnerStudioRole(self.store, account)
        self.addCleanup(r.close)
        return r

    def claim(self, account="owner"):
        r = self.instance(account)
        self.assertTrue(r.claim())
        self.assertIsNotNone(r.marker)
        return r

    def session(self, id, account="owner"):
        return SimpleNamespace(
            id=id,
            account_id=account,
            store=self.store,
            epoch=self.store.account(account)["epoch"],
            owner_studio_role_claimed=True,
            crew_profile=False,
        )

    def seed(self, id, *, account="owner", marker=None, mode="offline", expires=1200):
        s = self.session(id, account)
        with self.store.db() as db:
            db.execute("INSERT INTO local_voice_sessions VALUES(?,?,?,?)", (id, account, s.epoch, expires))
            if mode:
                db.execute("INSERT INTO studio_session_origins VALUES(?,?)", (id, mode))
            if marker is not None:
                db.execute("INSERT INTO studio_owner_role_sessions VALUES(?,?,?)", (id, account, marker))
            for state in ("ready", "generating", "played"):
                db.execute(
                    "INSERT INTO local_voice_turns(event_id,session_id,account_id,generation,state,reply,heard,created) VALUES(?,?,?,1,?,?,0,1000)",
                    (id + state, id, account, state, "synthetic text"),
                )
        return s

    def recover(self, r, id="new"):
        s = self.session(id, r.account)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            count = r.retire_prior(db, s, 1000.0)
            db.execute("INSERT INTO local_voice_sessions VALUES(?,?,?,?)", (id, s.account_id, s.epoch, 1200))
            db.execute("INSERT INTO studio_session_origins VALUES(?, 'normal')", (id,))
            r.bind(db, s)
        return count, s

    def rows(self):
        with self.store.read_db() as db:
            return {r[0]: r[1] for r in db.execute("SELECT id,expires FROM local_voice_sessions")}

    def test_exact_stable_os_lock_and_concurrent_denial(self):
        old = self.claim()
        marker = old.marker
        self.seed("old", marker=marker)
        contender = self.instance()
        self.assertFalse(contender.claim())
        self.assertEqual(self.rows(), {"old": 1200})
        self.assertTrue(self.claim("other").marker != marker)
        old.close()
        fresh = self.claim()
        self.assertEqual(fresh.marker, marker)
        count, s = self.recover(fresh)
        self.assertEqual(count, 1)
        self.assertEqual(self.rows(), {"old": 0, "new": 1200})
        with self.store.read_db() as db:
            self.assertEqual(role.prior_session_wait_seconds(db, s, 1000), None)
            states = {
                r[0]: (r[1], r[2]) for r in db.execute("SELECT event_id,state,reply FROM local_voice_turns")
            }
        self.assertEqual(states["oldready"], ("interrupted", None))
        self.assertEqual(states["oldgenerating"], ("interrupted", None))
        self.assertEqual(states["oldplayed"], ("played", "synthetic text"))

    def test_legacy_carrier_foreign_and_different_marker_are_untouched(self):
        r = self.claim()
        m = r.marker
        self.seed("exact", marker=m, mode="normal")
        self.seed("unmarked", marker=None)
        self.seed("carrier", marker=None, mode=None)
        self.seed("foreign", account="other", marker=m)
        self.seed("different", marker="a" * 64)
        self.seed("wrong-origin", marker=m, mode=None)
        task = self.store.enqueue(
            "owner", "action", {"name": "calendar.create", "arguments": {}}, "fixture", due=1200
        )
        baseline = self.store.task(task)
        epoch = self.store.account("owner")["epoch"]
        count, s = self.recover(r)
        self.assertEqual(count, 1)
        self.assertEqual(
            self.rows(),
            {
                "exact": 0,
                "unmarked": 1200,
                "carrier": 1200,
                "foreign": 1200,
                "different": 1200,
                "wrong-origin": 1200,
                "new": 1200,
            },
        )
        self.assertEqual(self.store.task(task), baseline)
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        with self.store.read_db() as db:
            self.assertEqual(role.prior_session_wait_seconds(db, s, 1000), 200)

    def test_replaced_or_malformed_role_file_never_retires_old_marker(self):
        r = self.claim()
        m = r.marker
        path = r.lock.path
        self.seed("old", marker=m)
        r.close()
        path.unlink()
        replacement = self.claim()
        self.assertNotEqual(replacement.marker, m)
        count, _ = self.recover(replacement)
        self.assertEqual(count, 0)
        self.assertEqual(self.rows()["old"], 1200)
        replacement.close()
        path.write_bytes(b"malformed")
        uncertain = self.instance()
        self.assertTrue(uncertain.claim())
        self.assertIsNone(uncertain.marker)
        count, s = self.recover(uncertain, "unmarked-new")
        self.assertEqual(count, 0)
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM studio_owner_role_sessions WHERE session_id=?", (s.id,)).fetchone()
            )
        self.assertEqual(self.rows()["old"], 1200)

    def test_retire_rechecks_exact_live_owner_and_lock(self):
        r = self.claim()
        self.seed("old", marker=r.marker)
        session = self.session("new")
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
        with self.assertRaises(ValueError):
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                r.retire_prior(db, session, 1000)
        self.assertEqual(self.rows()["old"], 1200)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        r.close()
        with self.assertRaises(ValueError):
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                r.retire_prior(db, session, 1000)
        self.assertEqual(self.rows()["old"], 1200)

    def test_role_identity_change_before_commit_rolls_back_retirement(self):
        r = self.claim()
        marker = r.marker
        self.seed("old", marker=marker)
        session = self.session("new")
        with patch.object(r, "_identity", side_effect=[marker, marker, None]):
            with self.assertRaises(ValueError):
                with self.store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    r.retire_prior(db, session, 1000)
        self.assertEqual(self.rows()["old"], 1200)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT state,reply FROM local_voice_turns WHERE event_id='oldready'").fetchone()[
                    0
                ],
                "ready",
            )


if __name__ == "__main__":
    unittest.main()
