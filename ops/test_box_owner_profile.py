"""Box and Todoist child config minimization, using only synthetic protected keys."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import BOX, TODOIST
import run_shared_voice_studio as studio


class BoxOwnerProfileTests(unittest.TestCase):
    def test_both_exact_subjects_survive_minimization_and_keys_remain_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            box_ref = "VANCE_BOX_ENCRYPTION_KEY"
            todoist_ref = "VANCE_TODOIST_ENCRYPTION_KEY"
            profiles = {
                "box": {"enabled": True, "metadata_retention": "transient-only", "operations": ["box.file.get"],
                          "encryption_key_env": box_ref, "expected_subject": "628419472",
                          "expected_enterprise_id": "318937528", "account_context": "oauth-user"},
                "todoist": {"enabled": True, "metadata_retention": "transient-only", "operations": ["todoist.tasks.list"],
                            "encryption_key_env": todoist_ref, "expected_subject": "123456789",
                            "client_id": "tdd_fixtureTodoistClient", "callback_port": 8796, "oauth_local_test": True},
            }
            path.write_text(json.dumps({"version": 1, "state_directory": "state"} | profiles), encoding="utf8")
            args = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review"])
            box_key = Fernet.generate_key().decode()
            todoist_key = Fernet.generate_key().decode()
            inherited = {box_ref: box_key, todoist_ref: todoist_key, "VANCE_UNRELATED_PRIVATE_KEY": "fixture"}
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"box", "todoist"})
            self.assertEqual(keys, {box_ref: box_key, todoist_ref: todoist_key})
            for spec in (BOX, TODOIST):
                key = spec.config_key
                self.assertEqual(selected[key]["expected_subject"], profiles[key]["expected_subject"])
                fields = {"enabled", "metadata_retention", "operations", "encryption_key_env", "expected_subject"}
                if spec is BOX:
                    fields |= {"expected_enterprise_id", "account_context"}
                    for field in fields:
                        self.assertEqual(selected[key][field], profiles[key][field])
                self.assertEqual(set(selected[key]), fields)
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(box_ref, studio.isolated_environment(inherited=inherited))
            self.assertNotIn(todoist_ref, studio.isolated_environment(inherited=inherited))
            for invalid in ({box_ref: box_key, todoist_ref: box_key}, {box_ref: "invalid", todoist_ref: todoist_key}):
                with self.assertRaisesRegex(studio.StudioError, "owner-review-protected-.*-key-not-independent"):
                    studio.owner_review_settings(args, state, inherited=invalid)
            offline = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review", "--owner-offline"])
            self.assertEqual(studio.owner_review_settings(offline, state, inherited=inherited), ({}, {}))

    def test_no_reported_enterprise_pin_is_explicit_and_survives_minimization(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            config = root / "owner.json"
            ref = "VANCE_BOX_ENCRYPTION_KEY"
            profile = {"enabled":True,"metadata_retention":"transient-only",
                "operations":["box.file.get"],"encryption_key_env":ref,"expected_subject":"628419472",
                "expected_enterprise_id":None,"account_context":"oauth-user"}
            config.write_text(json.dumps({"version":1,"state_directory":"state","box":profile}),encoding="utf-8")
            args = studio.parser().parse_args(["--owner-config",str(config),"--owner-account","owner","--owner-local-review"])
            selected, keys = studio.owner_review_settings(args, root/"state", inherited={ref:Fernet.generate_key().decode()})
            self.assertIsNone(selected["box"]["expected_enterprise_id"])
            self.assertEqual(configured_read_capabilities(selected, BOX), BOX.contract().CAPABILITIES)
            self.assertIn(ref, keys)
            del profile["expected_enterprise_id"]
            with self.assertRaises(ValueError):
                configured_read_capabilities({"box": profile}, BOX)
