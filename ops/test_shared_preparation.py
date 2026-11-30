"""Preparation variants and shared launcher boundary fixtures."""

from contextlib import ExitStack, contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import urlsplit
from unittest.mock import Mock, patch
import wave

from flash_trial_startup import StartupProgress
from test_flash_trial_startup import request
import run_shared_voice_studio as studio


@contextmanager
def temporary_private_output(prefix):
    # A clean source archive intentionally has no .vance directory. Keep
    # exact private-file path validation, but use a task-owned temporary root.
    private_file = studio.private_file
    with TemporaryDirectory(prefix=prefix) as raw:
        root = Path(raw).resolve()
        with patch.object(studio, "private_file", side_effect=lambda path: private_file(path, base=root)):
            yield raw


class SharedPreparationTests(unittest.TestCase):
    def test_static_variants_do_not_claim_owner_data_or_fresh_inference(self):
        for name in ("studio", "offline"):
            page = StartupProgress(threading.Event(), variant=name).page().decode("utf8")
            self.assertIn("Prepare private Studio", page)
            self.assertIn("assistant ready", page)
            self.assertIn('data-mode="' + name + '"', page)
            self.assertIn("Verify model readiness", page)
            self.assertNotIn("Experimental voice conversation", page)
            if name == "offline":
                self.assertIn("No connected service credentials", page)
            else:
                self.assertIn("connected actions require their own authority", page)
                self.assertNotIn("No connected service credentials", page)
        with self.assertRaises(ValueError):
            StartupProgress(threading.Event(), variant="other")

    def test_explicit_private_headless_file_and_cancel_cleanup(self):
        with temporary_private_output("studio-preparation-test-") as raw:
            folder = Path(raw).resolve()
            startup = folder / "startup.url"
            args = studio.parser().parse_args(["--startup-url-file", str(startup)])
            report = {}
            stop = threading.Event()
            with studio.preparation_page(args, stop, report) as progress:
                self.assertIsNotNone(progress)
                parts = urlsplit(startup.read_text(encoding="ascii"))
                self.assertEqual(parts.port, progress.port)
                progress.update("model")
                response = request(
                    parts.port,
                    "/cancel",
                    method="POST",
                    key=parts.fragment,
                    origin=f"http://127.0.0.1:{parts.port}",
                    body=b"",
                )
                self.assertEqual(response[0], 200)
                self.assertTrue(stop.is_set())
            self.assertFalse(startup.exists())
            self.assertTrue(report["preparation_port_closed"])
            self.assertTrue(report["startup_url_retired"])

    def test_interactive_browse_fallback_and_reconnect_not_replaced(self):
        stop = threading.Event()
        args = studio.parser().parse_args(["--open-browser"])
        report = {}
        with patch("webbrowser.open", return_value=False) as launch:
            with studio.preparation_page(args, stop, report) as progress:
                self.assertIsNone(progress)
            self.assertEqual(launch.call_count, 1)
            self.assertEqual(report["preparation_screen"], "browser-not-opened")
            self.assertTrue(report["preparation_port_closed"])
        args.reconnect_google = True
        with patch("webbrowser.open", side_effect=AssertionError("must not replace consent")):
            with studio.preparation_page(args, stop, {}) as progress:
                self.assertIsNone(progress)

    def test_distinct_output_path_and_open_browser_exclusive(self):
        with temporary_private_output("studio-preparation-test-") as raw:
            path = Path(raw) / "shared.url"
            for options in (["--url-file", str(path)], ["--open-browser"], ["--reconnect-google"]):
                args = studio.parser().parse_args(["--startup-url-file", str(path)] + options)
                with (
                    self.assertRaises(studio.StudioError),
                    studio.preparation_page(args, threading.Event(), {}),
                ):
                    pass
                self.assertFalse(path.exists())


class AudioCancellationLauncherTests(unittest.TestCase):
    """Exercise actual launch and authenticated preparation with no native children."""

    class Child:
        def __init__(self, input_pipe=False):
            self.returncode = None
            self.stdin = BytesIO() if input_pipe else None
            self.terminated = False

        def poll(self):
            return self.returncode

        def terminate(self):
            self.terminated = True
            self.returncode = 0

        def wait(self, timeout):
            if self.returncode is None:
                if self.stdin is None or not self.stdin.closed:
                    raise AssertionError("fixture child did not receive owned stop")
                self.returncode = 0
            return self.returncode

    @staticmethod
    def sample():
        stream = BytesIO()
        with wave.open(stream, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(24000)
            output.writeframes(b"\x00\x00" * 120)
        return stream.getvalue()

    def exercise(self, phase):
        from imperium.pilot.local_speech import LocalSpeechError

        with temporary_private_output("studio-audio-cancel-fixture-") as raw:
            folder = Path(raw).resolve()
            isolated = folder / "isolated-studio"
            isolated.mkdir()
            startup = folder / "startup.url"
            session_url = folder / "session.url"
            stop_file = folder / "stop.request"
            args = studio.parser().parse_args(
                [
                    "--ephemeral",
                    "--startup-url-file",
                    str(startup),
                    "--url-file",
                    str(session_url),
                    "--stop-file",
                    str(stop_file),
                ]
            )
            report = {"ready": False, "spend": 0}
            stop = threading.Event()
            roles = []
            children = []
            cancellation_receipts = []
            renderer_error = LocalSpeechError("fixture-render-failure")
            lifetime = Mock()

            def cancel():
                parts = urlsplit(startup.read_text(encoding="ascii"))
                origin = f"http://127.0.0.1:{parts.port}"
                status, _, body = request(parts.port, "/status", key=parts.fragment)
                self.assertEqual(status, 200)
                import json

                self.assertEqual(json.loads(body), {"phase": "audio", "target": None})
                code, _, raw_response = request(
                    parts.port, "/cancel", method="POST", key=parts.fragment, origin=origin, body=b""
                )
                self.assertEqual(code, 200)
                receipt = json.loads(raw_response)
                self.assertEqual(receipt, {"phase": "cancelled", "target": None})
                cancellation_receipts.append(receipt)
                self.assertTrue(stop.is_set())

            def render(text, *, current):
                self.assertEqual(text, "Ready.")
                self.assertTrue(current())
                if phase == "during-render":
                    cancel()
                    self.assertFalse(current())
                    raise LocalSpeechError("stale-local-speech")
                if phase == "render-return":
                    # Cancellation can win while a renderer is returning its
                    # unfinished bytes, rather than raising an error itself.
                    cancel()
                    return b"incomplete cancelled sample"
                if phase == "renderer-error":
                    raise renderer_error
                return self.sample()

            def child_options(*_args, **_kwargs):
                if phase == "before-voice-spawn":
                    cancel()
                return []

            def spawn(command, _environment, *, input_pipe=False):
                if "model-run" in command:
                    role = "model"
                elif "serve" in command:
                    role = "speech"
                elif "imperium.pilot.local_voice" in command:
                    raise AssertionError("voice child must not start after cancellation or failed sample")
                else:
                    raise AssertionError("unexpected synthetic child role")
                roles.append(role)
                child = self.Child(input_pipe)
                children.append(child)
                return child

            # Real launch state machine, private preparation server, authorized
            # cancellation request, stop watcher and cleanup. Only native model/
            # renderer process/health/sample boundaries are synthetic. No real
            # profile, provider configuration, worker or browser can be opened.
            with ExitStack() as stack:
                stack.enter_context(patch.object(studio, "STUDIO", isolated))
                stack.enter_context(patch.object(studio, "check_model_mode"))
                stack.enter_context(patch.object(studio, "validate_pocket"))
                stack.enter_context(patch.object(studio, "isolated_environment", return_value={}))
                stack.enter_context(
                    patch.object(studio, "python_executable", return_value=("fixture-python", {}))
                )
                stack.enter_context(patch.object(studio, "voice_child_environment", return_value={}))
                stack.enter_context(patch.object(studio, "model_configuration", return_value={"version": 1}))
                stack.enter_context(patch.object(studio, "probe_with_stop", return_value={"fixture": True}))
                stack.enter_context(patch.object(studio, "pocket_health", return_value=True))
                stack.enter_context(patch.object(studio, "start_process", side_effect=spawn))
                stack.enter_context(patch.object(studio, "voice_child_options", side_effect=child_options))
                stack.enter_context(
                    patch("imperium.pilot.model_runtime.WindowsLifetime", return_value=lifetime)
                )
                stack.enter_context(
                    patch("imperium.pilot.model_runtime.model_health", return_value={"ready": True})
                )
                stack.enter_context(
                    patch(
                        "imperium.pilot.local_speech.PocketSpeech",
                        return_value=Mock(render=Mock(side_effect=render)),
                    )
                )
                with self.assertRaises(
                    LocalSpeechError if phase == "renderer-error" else studio.StudioStopped
                ) as failure:
                    studio.launch(args, stop, report)

            if phase == "renderer-error":
                self.assertIs(failure.exception, renderer_error)
                self.assertFalse(stop.is_set())
                self.assertEqual(cancellation_receipts, [])
            else:
                self.assertTrue(stop.is_set())
                self.assertEqual(cancellation_receipts, [{"phase": "cancelled", "target": None}])
            self.assertEqual(roles, ["model", "speech"])
            self.assertTrue(all(child.poll() == 0 for child in children))
            self.assertTrue(children[0].stdin.closed and children[1].terminated)
            self.assertFalse(report["ready"])
            self.assertNotIn("launch_ms", report)
            self.assertEqual(
                report["child_reap_status"],
                {"model": "reaped", "speech": "reaped", "browser-voice": "not-started"},
            )
            self.assertTrue(report["children_reaped"] and report["ports_closed"])
            self.assertTrue(report["preparation_port_closed"] and report["startup_url_retired"])
            self.assertFalse(startup.exists() or session_url.exists() or stop_file.exists())
            lifetime.close.assert_called_once_with()

    def test_auth_cancel_during_renderer_is_clean_stop(self):
        self.exercise("during-render")

    def test_auth_cancel_returned_partial_sample_is_not_parsed(self):
        self.exercise("render-return")

    def test_auth_cancel_just_before_voice_spawn_is_clean_stop(self):
        self.exercise("before-voice-spawn")

    def test_genuine_renderer_error_is_not_reported_as_cancel(self):
        self.exercise("renderer-error")


if __name__ == "__main__":
    unittest.main()
