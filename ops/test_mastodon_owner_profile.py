"""Mastodon and Todoist child config minimization, using only synthetic protected keys."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import MASTODON, TODOIST
import run_shared_voice_studio as studio


class MastodonOwnerProfileTests(unittest.TestCase):
    def test_both_exact_subjects_survive_minimization_and_keys_remain_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            mastodon_ref = "VANCE_MASTODON_ENCRYPTION_KEY"
            todoist_ref = "VANCE_TODOIST_ENCRYPTION_KEY"
            profiles = {
                "mastodon": {
                    "enabled": True,
                    "metadata_retention": "transient-only",
                    "operations": ["mastodon.list.get"],
                    "encryption_key_env": mastodon_ref,
                    "expected_subject": "https://mastodon.social/users/FixtureOwner",
                    "expected_list_id": "987654323",
                    "expected_app_id": "987654322",
                    "account_context": "expiring-owner-oauth",
                },
                "todoist": {
                    "enabled": True,
                    "metadata_retention": "transient-only",
                    "operations": ["todoist.tasks.list"],
                    "encryption_key_env": todoist_ref,
                    "expected_subject": "123456789",
                    "client_id": "tdd_fixtureTodoistClient",
                    "callback_port": 8796,
                    "oauth_local_test": True,
                },
            }
            path.write_text(
                json.dumps({"version": 1, "state_directory": "state"} | profiles), encoding="utf8"
            )
            args = studio.parser().parse_args(
                ["--owner-config", str(path), "--owner-account", "owner", "--owner-local-review"]
            )
            mastodon_key = Fernet.generate_key().decode()
            todoist_key = Fernet.generate_key().decode()
            inherited = {
                mastodon_ref: mastodon_key,
                todoist_ref: todoist_key,
                "VANCE_UNRELATED_PRIVATE_KEY": "fixture",
            }
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"mastodon", "todoist"})
            self.assertEqual(keys, {mastodon_ref: mastodon_key, todoist_ref: todoist_key})
            for spec in (MASTODON, TODOIST):
                key = spec.config_key
                self.assertEqual(selected[key]["expected_subject"], profiles[key]["expected_subject"])
                fields = {
                    "enabled",
                    "metadata_retention",
                    "operations",
                    "encryption_key_env",
                    "expected_subject",
                }
                if spec is MASTODON:
                    fields |= {"expected_list_id", "expected_app_id", "account_context"}
                    for field in fields:
                        self.assertEqual(selected[key][field], profiles[key][field])
                self.assertEqual(set(selected[key]), fields)
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(mastodon_ref, studio.isolated_environment(inherited=inherited))
            self.assertNotIn(todoist_ref, studio.isolated_environment(inherited=inherited))
            for invalid in (
                {mastodon_ref: mastodon_key, todoist_ref: mastodon_key},
                {mastodon_ref: "invalid", todoist_ref: todoist_key},
            ):
                with self.assertRaisesRegex(
                    studio.StudioError, "owner-review-protected-.*-key-not-independent"
                ):
                    studio.owner_review_settings(args, state, inherited=invalid)
            offline = studio.parser().parse_args(
                [
                    "--owner-config",
                    str(path),
                    "--owner-account",
                    "owner",
                    "--owner-local-review",
                    "--owner-offline",
                ]
            )
            self.assertEqual(studio.owner_review_settings(offline, state, inherited=inherited), ({}, {}))
