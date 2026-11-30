"""Miro and Todoist child config minimization, using only synthetic protected keys."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import MIRO, TODOIST
import run_shared_voice_studio as studio


class MiroOwnerProfileTests(unittest.TestCase):
    def test_both_exact_subjects_survive_minimization_and_keys_remain_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            miro_ref = "VANCE_MIRO_ENCRYPTION_KEY"
            todoist_ref = "VANCE_TODOIST_ENCRYPTION_KEY"
            profiles = {
                "miro": {"enabled": True, "metadata_retention": "transient-only", "operations": ["miro.board.get"],
                          "encryption_key_env": miro_ref, "expected_subject": "12345678901234567891",
                          "expected_team_id": "23845791827345678901", "account_context": "expiring-user-oauth"},
                "todoist": {"enabled": True, "metadata_retention": "transient-only", "operations": ["todoist.tasks.list"],
                            "encryption_key_env": todoist_ref, "expected_subject": "123456789",
                            "client_id": "tdd_fixtureTodoistClient", "callback_port": 8796, "oauth_local_test": True},
            }
            path.write_text(json.dumps({"version": 1, "state_directory": "state"} | profiles), encoding="utf8")
            args = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review"])
            miro_key = Fernet.generate_key().decode()
            todoist_key = Fernet.generate_key().decode()
            inherited = {miro_ref: miro_key, todoist_ref: todoist_key, "VANCE_UNRELATED_PRIVATE_KEY": "fixture"}
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"miro", "todoist"})
            self.assertEqual(keys, {miro_ref: miro_key, todoist_ref: todoist_key})
            for spec in (MIRO, TODOIST):
                key = spec.config_key
                self.assertEqual(selected[key]["expected_subject"], profiles[key]["expected_subject"])
                fields = {"enabled", "metadata_retention", "operations", "encryption_key_env", "expected_subject"}
                if spec is MIRO:
                    fields |= {"expected_team_id", "account_context"}
                    for field in fields:
                        self.assertEqual(selected[key][field], profiles[key][field])
                self.assertEqual(set(selected[key]), fields)
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(miro_ref, studio.isolated_environment(inherited=inherited))
            self.assertNotIn(todoist_ref, studio.isolated_environment(inherited=inherited))
            for invalid in ({miro_ref: miro_key, todoist_ref: miro_key}, {miro_ref: "invalid", todoist_ref: todoist_key}):
                with self.assertRaisesRegex(studio.StudioError, "owner-review-protected-.*-key-not-independent"):
                    studio.owner_review_settings(args, state, inherited=invalid)
            offline = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review", "--owner-offline"])
            self.assertEqual(studio.owner_review_settings(offline, state, inherited=inherited), ({}, {}))
