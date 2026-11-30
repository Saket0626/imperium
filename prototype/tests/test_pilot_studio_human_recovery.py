"""Local saved-mute admission, independent of typed resume/work authority."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_human_recovery import current


class HumanRecoveryTests(unittest.TestCase):
    def session(self, *, offline=True):
        directory = TemporaryDirectory(prefix="vance-human-recovery-")
        self.addCleanup(directory.cleanup)
        store = Store(Path(directory.name) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = build_owner_pilot({"state_directory": directory.name}, store, None, "owner", allow_local_only=True, offline=offline, daily_model_calls=0)
        self.addCleanup(pilot.close)
        session = LocalVoiceSession(pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.addCleanup(session.close)
        return session

    def turn(self, session, text):
        request = f"{session.generation + 1:024x}"
        g, event, token = session.begin(text, browser_request=request)
        reply = session.generate(text, g, event, token)
        acknowledged = session.acknowledge_displayed(g, request, len(reply["text"]))
        self.assertEqual(acknowledged, text != "Priority mute")

    def test_exact_offline_mute_scope_rejects_stale_and_current_resume(self):
        s = self.session()
        self.turn(s, "Company on habitat")
        self.assertFalse(current(s, s.context_generation(), s.generation))
        self.turn(s, "Priority mute")
        scope, generation = s.context_generation(), s.generation
        self.assertTrue(current(s, scope, generation))
        self.assertFalse(current(s, scope - 1, generation))
        self.assertFalse(current(s, scope, generation - 1))
        self.assertFalse(current(s, scope, True))
        # New independent mute changing persisted scope cannot be cleared
        # by the old reviewed control.
        with s.store.db() as db:
            db.execute("UPDATE company_state SET generation=generation+1 WHERE account_id='owner'")
        self.assertFalse(current(s, scope, generation))
        self.assertTrue(current(s, scope + 1, generation))
        self.turn(s, "Resume company")
        self.assertFalse(current(s, s.context_generation(), s.generation))
        with s.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 0)

    def test_normal_private_unadmitted_and_revoke(self):
        normal = self.session(offline=False)
        self.turn(normal, "Company on habitat")
        self.turn(normal, "Priority mute")
        self.assertFalse(current(normal, normal.context_generation(), normal.generation))
        offline = self.session()
        self.turn(offline, "Company on drycrew")
        self.turn(offline, "Priority mute")
        scope, g = offline.context_generation(), offline.generation
        self.assertFalse(current(offline, scope, g))
        with offline.store.db() as db:
            db.execute("UPDATE company_state SET context='personal' WHERE account_id='owner'")
        self.assertTrue(current(offline, scope, g))
        with offline.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
        self.assertFalse(current(offline, scope, g))
