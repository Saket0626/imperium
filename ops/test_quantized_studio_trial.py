"""Explicit local quantized speech trial; mock native processes, no owner data."""

from contextlib import ExitStack, redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
import wave

import run_shared_voice_studio as studio


def wav():
    output = BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(24000)
        stream.writeframes(b"\x90\x01" * 100)
    return output.getvalue()


class QuantizedSpeechTrial(unittest.TestCase):
    def test_explicit_flag_conflicts_with_disabled_voice_and_does_not_change_scope(self):
        default = studio.parser().parse_args([])
        trial = studio.parser().parse_args(["--quantize-speech"])
        self.assertFalse(default.quantize_speech)
        self.assertTrue(trial.quantize_speech)
        self.assertEqual(
            {k: v for k, v in vars(trial).items() if k != "quantize_speech"},
            {k: v for k, v in vars(default).items() if k != "quantize_speech"},
        )
        for owner in (False, True):
            self.assertEqual(
                studio.voice_child_options(default, owner, 23001),
                studio.voice_child_options(trial, owner, 23001),
            )
        for flags in (
            ["--no-expressive-speech", "--quantize-speech"],
            ["--quantize-speech", "--no-expressive-speech"],
        ):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                studio.parser().parse_args(flags)

    def launch_fake(self, quantized, speech_fails=False):
        with TemporaryDirectory() as raw, ExitStack() as patches:
            state = Path(raw).resolve()
            lease = Mock(port=23000, key="x" * 48, closed=False)
            lease.poll.side_effect = lambda: 1 if lease.closed else None
            lease.liveness_snapshot.return_value = {"state": "active"}

            def release():
                lease.closed = True
                return True

            lease.close.side_effect = release
            voice, speech = Mock(returncode=0), Mock(returncode=0)
            voice.poll.return_value = speech.poll.return_value = 0

            def stub(name, **kwargs):
                return patches.enter_context(patch.object(studio, name, **kwargs))

            stub("STUDIO", new=state / "studio")
            stub("check_model_mode")
            stub("profile_state", return_value=(state, "crew-test", False))
            stub("owner_review_settings", return_value=({}, {}))
            stub("private_file", side_effect=lambda path: path)
            stub("acquire_model_lease", return_value=lease)
            stub("ports", return_value=[23001, 23002])
            stub("socket_closed", return_value=True)
            stub("loopback_port_state", return_value="refused")
            stub("private_url", return_value=None)
            verify = stub("validate_pocket")
            failure = studio.StudioError("local-speech-not-ready")
            stub(
                "wait_until",
                side_effect=[True, True, failure] if speech_fails else [True, True, True, "fixture-link"],
            )
            start = stub("start_process", side_effect=[speech, voice])
            stopped = stub("stop_process")
            lifetime = patches.enter_context(patch("imperium.pilot.model_runtime.WindowsLifetime"))
            renderer = patches.enter_context(patch("imperium.pilot.local_speech.PocketSpeech"))
            renderer.return_value.render.return_value = wav()
            args = studio.parser().parse_args(
                ["--warm-model", "--ephemeral"] + (["--quantize-speech"] if quantized else [])
            )
            report = {}
            if speech_fails:
                with self.assertRaisesRegex(studio.StudioError, "local-speech-not-ready"):
                    studio.launch(args, threading.Event(), report)
                self.assertEqual(start.call_count, 1)
                self.assertNotIn("ready", report)
                renderer.assert_not_called()
            else:
                studio.launch(args, threading.Event(), report)
                self.assertTrue(report["ready"])
                self.assertEqual(start.call_count, 2)
                self.assertIn("imperium.pilot.local_voice", start.call_args_list[1].args[0])
                self.assertEqual(report["provider_workers_started"], 0)
                self.assertFalse(report["external_execution"])
            verify.assert_called_once()
            command, environment = start.call_args_list[0].args
            expected = [
                str(studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                "23001",
                "--config",
                str(studio.POCKET_CONFIG),
                "--default-voice",
                str(studio.POCKET_VOICE),
            ]
            self.assertEqual(command, expected + (["--quantize"] if quantized else []))
            self.assertNotIn(studio.KEY_ENV, environment)
            self.assertEqual(environment["HF_HUB_OFFLINE"], "1")
            self.assertEqual(
                report["expressive_speech_mode"], "pocket-int8-trial" if quantized else "pocket-default"
            )
            self.assertTrue(report["ports_closed"])
            self.assertTrue(report["children_reaped"])
            self.assertTrue(report["warm_lease_reset_confirmed"])
            self.assertEqual(sum(call.args[0] is speech for call in stopped.call_args_list), 1)
            self.assertFalse(any(call.args[0] is lease for call in stopped.call_args_list))
            lease.close.assert_called_once()
            lifetime.return_value.close.assert_called_once()

    def test_default_and_explicit_native_args_are_exact_with_same_cleanup(self):
        self.launch_fake(False)
        self.launch_fake(True)

    def test_quantized_start_failure_no_default_retry_and_owned_cleanup(self):
        self.launch_fake(True, True)


if __name__ == "__main__":
    unittest.main()
