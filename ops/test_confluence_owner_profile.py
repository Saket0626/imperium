"""Confluence and Todoist child config minimization, using only synthetic protected keys."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import CONFLUENCE, TODOIST
import run_shared_voice_studio as studio


class ConfluenceOwnerProfileTests(unittest.TestCase):
    def test_both_exact_subjects_survive_minimization_and_keys_remain_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            confluence_ref = "VANCE_CONFLUENCE_ENCRYPTION_KEY"
            todoist_ref = "VANCE_TODOIST_ENCRYPTION_KEY"
            profiles = {
                "confluence": {"enabled": True, "metadata_retention": "transient-only", "operations": ["confluence.page.get"],
                          "encryption_key_env": confluence_ref, "expected_subject": "712020:fixture-account-id",
                          "expected_cloud_id": "11111111-1111-1111-1111-111111111111",
                          "expected_site_url": "https://synthetic-wiki.atlassian.net", "account_context": "site-restricted"},
                "todoist": {"enabled": True, "metadata_retention": "transient-only", "operations": ["todoist.tasks.list"],
                            "encryption_key_env": todoist_ref, "expected_subject": "123456789",
                            "client_id": "tdd_fixtureTodoistClient", "callback_port": 8796, "oauth_local_test": True},
            }
            path.write_text(json.dumps({"version": 1, "state_directory": "state"} | profiles), encoding="utf8")
            args = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review"])
            confluence_key = Fernet.generate_key().decode()
            todoist_key = Fernet.generate_key().decode()
            inherited = {confluence_ref: confluence_key, todoist_ref: todoist_key, "VANCE_UNRELATED_PRIVATE_KEY": "fixture"}
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"confluence", "todoist"})
            self.assertEqual(keys, {confluence_ref: confluence_key, todoist_ref: todoist_key})
            for spec in (CONFLUENCE, TODOIST):
                key = spec.config_key
                self.assertEqual(selected[key]["expected_subject"], profiles[key]["expected_subject"])
                fields = {"enabled", "metadata_retention", "operations", "encryption_key_env", "expected_subject"}
                if spec is CONFLUENCE:
                    fields |= {"expected_cloud_id", "expected_site_url", "account_context"}
                    for field in fields:
                        self.assertEqual(selected[key][field], profiles[key][field])
                self.assertEqual(set(selected[key]), fields)
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(confluence_ref, studio.isolated_environment(inherited=inherited))
            self.assertNotIn(todoist_ref, studio.isolated_environment(inherited=inherited))
            for invalid in ({confluence_ref: confluence_key, todoist_ref: confluence_key}, {confluence_ref: "invalid", todoist_ref: todoist_key}):
                with self.assertRaisesRegex(studio.StudioError, "owner-review-protected-.*-key-not-independent"):
                    studio.owner_review_settings(args, state, inherited=invalid)
            offline = studio.parser().parse_args(["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review", "--owner-offline"])
            self.assertEqual(studio.owner_review_settings(offline, state, inherited=inherited), ({}, {}))
