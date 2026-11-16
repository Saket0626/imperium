"""Management must not depend on the supervised model's private runtime key."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot.cli import main
from imperium.pilot.config import build
from imperium.pilot.reasoning import ChatReasoner, UnconfiguredReasoner
from imperium.pilot.store import Store


class ManagementConfigurationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.config = {
            "version": 1,
            "state_directory": str(self.directory),
            "reasoning": {
                "endpoint": "http://127.0.0.1:8089/v1/chat/completions",
                "model": "vance-local",
                "api_key_env": "VANCE_LOCAL_MODEL_KEY",
                "daily_call_limit": 50,
            },
            "google": {"encryption_key_env": "VANCE_TEST_GOOGLE_KEY"},
        }
        self.config_path = self.directory / "config.json"
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")
        self.store = Store(self.directory / "pilot.sqlite3")
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "a" * 32, "America/Chicago")
        self.environment = {"VANCE_TEST_GOOGLE_KEY": Fernet.generate_key().decode("ascii")}

    def test_grant_persists_without_inference_key_or_model_session(self):
        output, errors = StringIO(), StringIO()
        with (
            patch.dict(os.environ, self.environment, clear=True),
            patch("imperium.pilot.config.ChatReasoner", side_effect=AssertionError("inference constructed")),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            result = main(
                [
                    "--config",
                    str(self.config_path),
                    "grant",
                    "owner",
                    "gmail.search",
                    "--constraints",
                    '{"query":"subject:Vance-test"}',
                    "--hours",
                    "1",
                ]
            )
        self.assertEqual(result, 0, errors.getvalue())
        fresh_store = Store(self.directory / "pilot.sqlite3")
        self.assertTrue(fresh_store.permitted("owner", "gmail.search", {"query": "subject:Vance-test"}))
        self.assertFalse(fresh_store.permitted("owner", "gmail.search", {"query": "unrelated"}))

    def test_management_retains_google_key_requirement_and_has_no_model_allowance(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "missing-secret-environment:VANCE_TEST_GOOGLE_KEY"):
                build(self.config, with_reasoning=False)
        with patch.dict(os.environ, self.environment, clear=True):
            pilot = build(self.config, with_reasoning=False)
        try:
            self.assertIsInstance(pilot.reasoner, UnconfiguredReasoner)
            self.assertEqual(pilot.daily_model_calls, 0)
            self.assertIsNotNone(pilot.connector)
            self.assertIn("gmail.search", pilot.capabilities)
        finally:
            pilot.close()

    def test_default_runtime_requires_model_key_and_preserves_inference_when_supplied(self):
        with patch.dict(os.environ, self.environment, clear=True):
            with self.assertRaisesRegex(ValueError, "missing-secret-environment:VANCE_LOCAL_MODEL_KEY"):
                build(self.config)
        with patch.dict(
            os.environ, self.environment | {"VANCE_LOCAL_MODEL_KEY": "synthetic-runtime-key"}, clear=True
        ):
            pilot = build(self.config)
        try:
            self.assertIsInstance(pilot.reasoner, ChatReasoner)
            self.assertEqual(pilot.daily_model_calls, 50)
        finally:
            pilot.close()


if __name__ == "__main__":
    unittest.main()
