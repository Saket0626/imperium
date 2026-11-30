"""Zoom user/account pin minimization and independent protected keys (synthetic only)."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import FIGMA, ZOOM
import run_shared_voice_studio as studio


class ZoomOwnerProfileTests(unittest.TestCase):
    def test_self_user_and_account_pins_survive_minimization_and_key_is_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            figma_ref = "VANCE_FIGMA_ENCRYPTION_KEY"
            zoom_ref = "VANCE_ZOOM_ENCRYPTION_KEY"
            profiles = {
                "figma": {"enabled": True, "metadata_retention": "transient-only", "operations": ["figma.file.get"],
                          "encryption_key_env": figma_ref, "expected_subject": "12345678901234567891"},
                "zoom": {"enabled": True, "metadata_retention": "transient-only", "operations": ["zoom.meetings.list"],
                         "encryption_key_env": zoom_ref, "expected_subject": "FixtureZoomSubject001",
                         "expected_account_id": "FixtureZoomAccount001", "account_context": "user-managed",
                         "client_id": "fixture-public-id"},
            }
            path.write_text(json.dumps({"version": 1, "state_directory": "state"} | profiles), encoding="utf8")
            args = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review"])
            figma_key = Fernet.generate_key().decode()
            zoom_key = Fernet.generate_key().decode()
            inherited = {figma_ref: figma_key, zoom_ref: zoom_key, "VANCE_UNRELATED_PRIVATE_KEY": "fixture"}
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"figma", "zoom"})
            self.assertEqual(keys, {figma_ref: figma_key, zoom_ref: zoom_key})
            self.assertEqual(selected["zoom"], {k:v for k,v in profiles["zoom"].items() if k != "client_id"})
            for spec in (FIGMA, ZOOM):
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(zoom_ref, studio.isolated_environment(inherited=inherited))
            for invalid in ({figma_ref: figma_key, zoom_ref: figma_key}, {figma_ref: figma_key, zoom_ref: "invalid"}):
                with self.assertRaisesRegex(studio.StudioError, "owner-review-protected-.*-key-not-independent"):
                    studio.owner_review_settings(args, state, inherited=invalid)
            offline = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review", "--owner-offline"])
            self.assertEqual(studio.owner_review_settings(offline, state, inherited=inherited), ({}, {}))
