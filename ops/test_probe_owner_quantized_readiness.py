"""Synthetic redaction/guard tests only; no owner lookup, process or socket."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import probe_owner_quantized_readiness as probe


class OwnerReadinessProbeTests(unittest.TestCase):
    def test_shortcut_recipe_is_exact_and_not_an_arbitrary_command(self):
        with TemporaryDirectory() as folder:
            config = Path(folder) / "synthetic-private.json"
            config.write_text("{}", encoding="utf-8")
            wrapper = probe.ROOT / "ops/vance-owner-studio.ps1"
            shell = str(Path(folder) / "pwsh.exe")
            arguments = (
                f'-NoProfile -File "{wrapper}" -Account "synthetic-owner" '
                f'-Config "{config}" -Device cpu -OpenBrowser -Offline -QuantizeSpeech'
            )
            result = probe.parse_shortcut(arguments, shell, shell)
            self.assertEqual(result, (shell, str(wrapper), "synthetic-owner", str(config), "cpu"))
            standard = arguments.replace(" -QuantizeSpeech", "")
            self.assertEqual(probe.parse_shortcut(standard, shell, shell, "standard"), result)
            with self.assertRaises(RuntimeError):
                probe.parse_shortcut(arguments, shell, shell, "standard")
            for invalid in (
                arguments.replace("-Offline", ""),
                arguments.replace("-QuantizeSpeech", ""),
                arguments + " -ReconnectGoogle",
                arguments + " -WarmModel",
                arguments + ' -Account "other"',
                arguments.replace(str(wrapper), str(config)),
            ):
                with self.subTest(invalid=True), self.assertRaises(RuntimeError):
                    probe.parse_shortcut(invalid, shell, shell)
            with self.assertRaisesRegex(RuntimeError, "unexpected-shortcut-target"):
                probe.parse_shortcut(arguments, str(config), shell)

    def test_ready_payload_and_supervisor_reports_are_narrowly_redacted(self):
        secret = "SYNTHETIC-PRIVATE-MARKER"
        raw = {
            "type": "ready",
            "local_speech_key": secret,
            "voice": {"saved": secret},
            "studio": {
                "offline": True,
                "account_kind": "owner",
                "tasks": [secret],
                "time_zone": secret,
                "channel": {"available": False, "number": secret},
            },
            "external_execution": False,
            "studio_read_connection_controls": False,
            "stock_voice": {
                "active": secret,
                "voices": [
                    {"id": f"pocket-{id_}", "label": secret} for id_ in ("alba", "anna", "george", "marius")
                ],
            },
            "recognition": {"state": "ready", "reason": secret},
            "local_review": True,
            "local_reminders": True,
            "local_speech_stream": "vance-local-pcm-v1",
            "work_speech_media_protocol": "vance-work-speech-media-v1",
            "capture_protocol": "vance-capture-v2",
            "copy_protocol": "vance-reply-copy-v1",
        }
        safe = probe.ready_projection(raw)
        self.assertNotIn(secret, json.dumps(safe))
        self.assertTrue(safe["exact_four_stock_voices"] and safe["owner_offline"])
        self.assertTrue(safe["copy_protocol"])
        self.assertFalse(safe["external_execution"] or safe["channel_available"])
        self.assertIsNone(probe.ready_projection({})["external_execution"])
        self.assertIsNone(probe.ready_projection({})["channel_available"])
        safe_report = probe.supervisor_projection(
            {
                "mode": "owner-offline",
                "expressive_speech_mode": "pocket-int8-trial",
                "model_mode": "cold-owned",
                "outcome": secret,
                "speech_probe": {"sample_rate": 24000, "frames": 123, "elapsed_ms": 456, "private": secret},
                "config": secret,
                "port_cleanup": {"roles": {"a": {"private": secret}}},
            }
        )
        self.assertNotIn(secret, json.dumps(safe_report))
        self.assertEqual(safe_report["supervisor_outcome"], "unknown")
        self.assertEqual(
            safe_report["speech_probe"], {"sample_rate": 24000, "frames": 123, "elapsed_ms": 456}
        )

    def test_active_runtime_or_warm_host_refuses_before_shortcut_or_launch(self):
        for held, warm in ((True, False), (False, True)):
            with (
                self.subTest(held=held, warm=warm),
                TemporaryDirectory() as folder,
                patch.object(probe, "lock_held", return_value=held),
                patch.object(probe, "warm_host_active", return_value=warm),
                patch.object(probe, "shortcut_recipe") as lookup,
                patch.object(probe, "_WindowsOwned") as launch,
                redirect_stdout(StringIO()),
            ):
                output = Path(folder)
                self.assertEqual(probe.run(output), 1)
                report = json.loads((output / "readiness-redacted.json").read_text(encoding="utf-8"))
                self.assertFalse(report["complete"])
                self.assertEqual(
                    report["failure"], "existing-studio-active" if held else "existing-warm-host-active"
                )
                lookup.assert_not_called()
                launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
