"""Planner and Todoist child config minimization, using only synthetic protected keys."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography.fernet import Fernet

from imperium.pilot.config import configured_read_capabilities
from imperium.pilot.read_providers import PLANNER, TODOIST
import run_shared_voice_studio as studio


class PlannerOwnerProfileTests(unittest.TestCase):
    def test_both_exact_subjects_survive_minimization_and_keys_remain_independent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "owner.json"
            state = root / "state"
            microsoft_planner_ref = "VANCE_MICROSOFT_PLANNER_ENCRYPTION_KEY"
            todoist_ref = "VANCE_TODOIST_ENCRYPTION_KEY"
            profiles = {
                "microsoft_planner": {
                    "enabled": True,
                    "metadata_retention": "transient-only",
                    "operations": ["planner.plan.get"],
                    "encryption_key_env": microsoft_planner_ref,
                    "expected_subject": "11111111-1111-1111-1111-111111111111",
                    "tenant_id": "22222222-2222-2222-2222-222222222222",
                    "expected_group_id": "33333333-3333-3333-3333-333333333333",
                    "client_id": "44444444-4444-4444-4444-444444444444",
                    "account_context": "work-school-delegated",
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
            microsoft_planner_key = Fernet.generate_key().decode()
            todoist_key = Fernet.generate_key().decode()
            inherited = {
                microsoft_planner_ref: microsoft_planner_key,
                todoist_ref: todoist_key,
                "VANCE_UNRELATED_PRIVATE_KEY": "fixture",
            }
            selected, keys = studio.owner_review_settings(args, state, inherited=inherited)
            self.assertEqual(set(selected), {"microsoft_planner", "todoist"})
            self.assertEqual(keys, {microsoft_planner_ref: microsoft_planner_key, todoist_ref: todoist_key})
            for spec in (PLANNER, TODOIST):
                key = spec.config_key
                self.assertEqual(selected[key]["expected_subject"], profiles[key]["expected_subject"])
                fields = {
                    "enabled",
                    "metadata_retention",
                    "operations",
                    "encryption_key_env",
                    "expected_subject",
                }
                if spec is PLANNER:
                    fields |= {"tenant_id", "expected_group_id", "client_id", "account_context"}
                    for field in fields:
                        self.assertEqual(selected[key][field], profiles[key][field])
                self.assertEqual(set(selected[key]), fields)
                self.assertEqual(configured_read_capabilities(selected, spec), spec.contract().CAPABILITIES)
            self.assertNotIn(microsoft_planner_ref, studio.isolated_environment(inherited=inherited))
            self.assertNotIn(todoist_ref, studio.isolated_environment(inherited=inherited))
            for invalid in (
                {microsoft_planner_ref: microsoft_planner_key, todoist_ref: microsoft_planner_key},
                {microsoft_planner_ref: "invalid", todoist_ref: todoist_key},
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
