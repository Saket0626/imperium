"""Actual Windows hard gate before any configuration or credentials."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from test_vance_notion_setup_launcher import _OS_ENV

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell fixture")
class TrelloLauncherTests(unittest.TestCase):
    def test_hard_gate_before_configuration(self):
        env = {name: os.environ[name] for name in _OS_ENV if name in os.environ}
        result = subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-File",
                str(ROOT / "ops/vance-trello-setup.ps1"),
                "-Config",
                "nonexistent-fixture",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("OAuth endpoint", result.stderr)
