"""Prevent UI fixture/production route drift without starting a provider."""

import ast
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from studio_asset_contract import static_asset_paths

ROOT = Path(__file__).resolve().parents[1]


class StudioAssetContractTests(unittest.TestCase):
    def test_current_all_html_resources_are_served(self):
        result = static_asset_paths(ROOT)
        self.assertGreater(len(result["routes"]), 60)
        self.assertTrue(set(result["html_resources"]) <= set(result["routes"]))
        self.assertIn("/action-review-deadline.js", result["routes"])
        self.assertIn("/literal-reader-panel.js", result["routes"])

    def test_connection_setup_dependency_exact_host_browser_parity(self):
        from imperium.pilot.connection_directory import _SETUP_DEPENDENCIES

        js = (ROOT / "prototype/imperium/pilot/voice_lab/studio.js").read_text(encoding="utf-8")
        match = re.search(r"const knownSetupDependency=Object.freeze\((\{[^\n]+?\})\);", js)
        self.assertIsNotNone(match)
        self.assertEqual(ast.literal_eval(match.group(1)), _SETUP_DEPENDENCIES)

    def test_missing_or_duplicate_asset_is_not_silently_accepted(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            pilot = root / "prototype/imperium/pilot"
            ui = pilot / "voice_lab"
            ui.mkdir(parents=True)
            (ui / "index.html").write_text('<script src="/missing.js"></script>')
            skeleton = "class BrowserVoiceLab:\n def request(self):\n  assets = %s\n"
            module = pilot / "local_voice.py"
            module.write_text(skeleton % "{'/': ('index.html','text/html')}")
            with self.assertRaisesRegex(AssertionError, "unserved resource"):
                static_asset_paths(root)
            module.write_text(skeleton % "{'/': ('index.html','text/html'), '/': ('index.html','text/html')}")
            with self.assertRaisesRegex(AssertionError, "duplicate static asset routes"):
                static_asset_paths(root)
