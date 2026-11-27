"""Owner Studio startup does not create a carrier worker or contact Google."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import canvas_provider as canvas
from imperium.pilot.config import build_canvas_services
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_state import snapshot


class StudioOwnerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.store = Store(self.path / "pilot.sqlite3")
        self.store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("owner", verified=True)
        self.enable(True)
        self.key = Fernet.generate_key().decode("ascii")
        self.config = {
            "state_directory": str(self.path),
            "google": {"encryption_key_env": "VANCE_FIXTURE_ENCRYPTION_KEY"},
        }
        env = patch.dict(os.environ, {"VANCE_FIXTURE_ENCRYPTION_KEY": self.key})
        env.start()
        self.addCleanup(env.stop)
        self.tokens = EncryptedTokenStore(self.path / "google", self.key)
        self.tokens.save(
            "owner",
            {
                "access_token": "fixture-secret",
                "refresh_token": "fixture-refresh",
                "expires_at": self.store.clock() + 3600,
                "email": "private@example.test",
                "subject": "private-subject",
                "scopes": list(SCOPES),
            },
        )
        no_network = patch("requests.Session.send", side_effect=AssertionError("No provider access at setup"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def enable(self, enabled):
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=? WHERE id='owner'", (int(enabled),))

    def build(self):
        return build_owner_pilot(self.config, self.store, None, "owner")

    def test_saved_grant_scoped_connector_and_minimal_snapshot(self):
        pilot = self.build()
        self.addCleanup(pilot.close)
        self.assertIsNone(pilot.sms_adapter)
        self.assertEqual(
            {
                name: value
                for name, value in pilot.capabilities.items()
                if name.startswith(("gmail.", "calendar."))
            },
            CAPABILITIES,
        )
        with self.assertRaisesRegex(ProviderError, "local-owner-account-mismatch"):
            pilot.connector("other")
        with pilot.connected("owner") as connector:
            self.assertEqual(connector.account_id, "owner")
        session = LocalVoiceSession(pilot, "owner")
        self.addCleanup(session.close)
        value = snapshot(session, external_execution=True)
        self.assertEqual(value["google"]["state"], "connected")
        self.assertIn("provider reachability was not checked", value["google"]["reason"])
        self.assertFalse(value["channel"]["available"])
        self.assertTrue(value["external_execution"])
        rendered = json.dumps(value)
        for private in ["fixture-secret", "private@example.test", "private-subject", self.key]:
            self.assertNotIn(private, rendered)
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_reject_disabled_unprovisioned_wrong_db_missing_and_revoked_grant(self):
        self.enable(False)
        with self.assertRaisesRegex(ValueError, "local-owner-route-not-verified"):
            self.build()
        self.enable(True)
        self.store.set_provisioned("owner", verified=False)
        with self.assertRaisesRegex(ValueError, "local-owner-route-not-verified"):
            self.build()
        self.store.set_provisioned("owner", verified=True)
        with self.assertRaisesRegex(ValueError, "local-owner-store-mismatch"):
            build_owner_pilot(self.config, Store(self.path / "other.sqlite3"), None, "owner")
        with patch.dict(os.environ, {"VANCE_FIXTURE_ENCRYPTION_KEY": ""}):
            with self.assertRaisesRegex(ValueError, "missing-secret-environment"):
                self.build()
        self.tokens.revoke("owner")
        with self.assertRaisesRegex(ValueError, "local-owner-google-not-connected"):
            self.build()

    def test_crew_profile_cannot_enable_owner_work(self):
        crew_dir = self.path / "crew"
        crew_dir.mkdir()
        crew = Store(crew_dir / "pilot.sqlite3")
        crew.register_local("crew-fixture", "America/Chicago")
        with self.assertRaisesRegex(ValueError, "local-owner-route-not-verified"):
            build_owner_pilot(dict(self.config, state_directory=str(crew_dir)), crew, None, "crew-fixture")

    def test_explicit_offline_owner_has_local_tasks_without_provider_authority(self):
        config = {"state_directory": str(self.path)}
        pilot = build_owner_pilot(config, self.store, None, "owner", allow_local_only=True)
        self.addCleanup(pilot.close)
        self.assertTrue(pilot.local_reminders_enabled)
        self.assertIsNone(pilot.connector)
        self.assertIsNone(pilot.canvas_connector)
        self.assertIsNone(pilot.local_token_store)
        self.assertIsNone(pilot.sms_adapter)
        self.assertIn("reminder.create", pilot.model_capabilities("owner"))
        self.assertFalse(
            any(
                name.startswith(("gmail.", "calendar.", "canvas."))
                for name in pilot.model_capabilities("owner")
            )
        )
        session = LocalVoiceSession(pilot, "owner")
        self.addCleanup(session.close)
        self.assertFalse(snapshot(session, external_execution=True)["external_execution"])

    def test_independent_canvas_owner_mode_requires_saved_scoped_grant(self):
        key_env = "VANCE_CANVAS_FIXTURE_ENCRYPTION_KEY"
        config = {
            "state_directory": str(self.path),
            "canvas": {
                "enabled": True,
                "operations": [canvas.COURSES, canvas.ASSIGNMENTS],
                "encryption_key_env": key_env,
            },
        }
        with patch.dict(os.environ, {key_env: Fernet.generate_key().decode("ascii")}):
            manager, _, _ = build_canvas_services(config, self.store)
            with self.assertRaisesRegex(ValueError, "local-owner-provider-not-connected"):
                build_owner_pilot(config, self.store, None, "owner")
            manager.publish(
                "owner",
                expected_revision=0,
                expected_epoch=self.store.canvas_owner_epoch("owner"),
                origin="https://canvas.example.test",
                canvas_user_id="42",
                scopes=(canvas.COURSES_SCOPE, canvas.ASSIGNMENTS_SCOPE),
                access_token="fixture-token-not-live",
            )
            pilot = build_owner_pilot(config, self.store, None, "owner")
            self.addCleanup(pilot.close)
            self.assertIsNone(pilot.connector)
            self.assertIsNone(pilot.local_token_store)
            self.assertIsNone(pilot.sms_adapter)
            self.assertEqual(set(pilot.canvas_capabilities), {canvas.COURSES, canvas.ASSIGNMENTS})
            with self.assertRaisesRegex(ProviderError, "local-owner-account-mismatch"):
                pilot.canvas_connector("other", manager.load("owner"))
            session = LocalVoiceSession(pilot, "owner")
            self.addCleanup(session.close)
            state = snapshot(session, external_execution=True)
            self.assertEqual(state["canvas"]["state"], "connected")
            self.assertEqual(state["google"]["state"], "unavailable")
            self.assertNotIn("fixture-token-not-live", json.dumps(state))
            with self.store.db() as db:
                db.execute("UPDATE canvas_connections SET event='retired' WHERE account_id='owner'")
            self.assertTrue(manager.status("owner")["connected"])
            with self.assertRaisesRegex(ValueError, "local-owner-provider-not-connected"):
                build_owner_pilot(config, self.store, None, "owner")
