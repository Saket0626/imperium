"""Exercise the local process contract without requiring a Windows voice."""

from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch

from imperium.pilot import windows_phone_synth as speech
from imperium.pilot.contracts import ProviderError
from imperium.pilot.reasoning import Cancellation


_WORKER = r"""
from base64 import b64encode
import json
import sys
import time
for line in sys.stdin.buffer:
    request = json.loads(line)
    text = request["text"]
    if text == "Hold this fixture":
        time.sleep(30)
    if text in ("Acknowledge cancel fixture", "Bad acknowledgment fixture", "Finish before cancel fixture"):
        command = json.loads(sys.stdin.buffer.readline())
        assert command == {"cancel": request["id"]}
        if text != "Finish before cancel fixture":
            number = request["id"] - int(text == "Bad acknowledgment fixture")
            sys.stdout.buffer.write((str(number) + ":cancelled\n").encode("ascii"))
            sys.stdout.buffer.flush()
            continue
    if text == "Unsolicited cancel fixture":
        sys.stdout.buffer.write((str(request["id"]) + ":cancelled\n").encode("ascii"))
        sys.stdout.buffer.flush()
        continue
    if text == "Old request fixture":
        request["id"] -= 1
    if text == "Out of bounds fixture":
        sys.stdout.buffer.write(b"x" * 500000 + b"\n")
        sys.stdout.buffer.flush()
        continue
    prefix = (str(request["id"]) + ":").encode("ascii")
    audio = {
        "Padded fixture": b"\x7f\xff" * 400 + b"\xfe\xff\x7f\x7e" + b"\xff\x7f" * 3000,
        "Short edges fixture": b"\xff\x7e\xff",
        "Silent fixture": b"\xff\x7f" * 500,
    }.get(text, line)
    sys.stdout.buffer.write(prefix + b64encode(audio) + b"\n")
    sys.stdout.buffer.flush()
"""


class WindowsPhoneSynthesisTests(unittest.TestCase):
    def setUp(self):
        self.started = []

        def launch():
            process = subprocess.Popen(
                [sys.executable, "-u", "-c", _WORKER],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self.started.append(process)
            return process

        launch_patch = patch.object(speech, "_launch", side_effect=launch)
        launch_patch.start()
        self.addCleanup(launch_patch.stop)

    def test_phone_render_trims_only_the_trailing_padding(self):
        token = Cancellation()
        padded = {"text": "Padded fixture", "voice": {}}
        body = b"\xfe\xff\x7f\x7e"
        with speech.WindowsPhoneSynthesizer() as raw:
            self.assertEqual(raw(padded, token), b"\x7f\xff" * 400 + body + b"\xff\x7f" * 3000)
        with speech.WindowsPhoneSynthesizer(trim_trailing_padding=True) as phone:
            self.assertEqual(phone(padded, token), b"\x7f\xff" * 400 + body + b"\xff\x7f" * 160)
            self.assertEqual(phone({"text": "Short edges fixture", "voice": {}}, token), b"\xff\x7e\xff")
            self.assertEqual(phone({"text": "Silent fixture", "voice": {}}, token), b"\xff\x7f" * 500)
            self.assertEqual(phone(padded, token), b"\x7f\xff" * 400 + body + b"\xff\x7f" * 160)
            self.assertEqual(len(self.started), 2)

    def test_reuses_the_process_and_keeps_the_request_as_data(self):
        text = "Say Jos\u00e9.\nNo new request."
        with speech.WindowsPhoneSynthesizer() as synth:
            synth.prepare()
            token = Cancellation()
            request = {
                "text": text,
                "voice": {
                    "voice_id": "sapi:Fixture Voice",
                    "accent": "British English",
                    "speed": 0.8,
                    "pronunciations": {"Jos\u00e9": "ho-zay"},
                },
            }
            first = json.loads(synth(request, token))
            self.assertEqual(
                first, {"id": 2, "text": text, "rate": -2, "voice": "Fixture Voice", "locale": "en-GB"}
            )
            preview = json.loads(synth(request | {"timing": {"style_preview": "butler"}}, token))
            self.assertEqual((preview["voice"], preview["locale"]), ("", "en-GB"))
            pronunciation = json.loads(synth(request | {"apply_pronunciations": True}, token))
            self.assertEqual(pronunciation["text"], text.replace("Jos\u00e9", "ho-zay"))
            default = json.loads(synth({"text": "Next fixture", "voice": {}}, token))
            self.assertEqual(
                (default["id"], default["rate"], default["voice"], default["locale"]), (5, 0, "", "")
            )
            self.assertEqual(len(self.started), 1)
        self.assertIsNotNone(self.started[0].poll())

    def test_inflight_cancellation_retires_the_busy_process_and_future_reply_is_fresh(self):
        token, entered = Cancellation(), Event()
        exchange = speech._exchange
        writes = []

        def mark(process, payload, result, sent):
            writes.append(sent)
            entered.set()
            exchange(process, payload, result, sent)

        with speech.WindowsPhoneSynthesizer() as synth, ThreadPoolExecutor(1) as pool:
            synth.prepare()
            reply = {"text": "Hold this fixture", "voice": {}}
            with patch.object(speech, "_exchange", side_effect=mark):
                pending = pool.submit(synth, reply, token)
                self.assertTrue(entered.wait(3))
                self.assertTrue(writes[0].wait(3))
                with self.assertRaisesRegex(RuntimeError, "local-speech-busy"):
                    synth(reply, Cancellation())
                token.cancel()
                with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
                    pending.result(timeout=3)
            self.assertIsNotNone(self.started[0].poll())
            result = json.loads(synth({"text": "Replacement fixture", "voice": {}}, Cancellation()))
            self.assertEqual(result["text"], "Replacement fixture")
            self.assertEqual(len(self.started), 2)

    def test_completed_inflight_cancellation_settles_only_the_current_request(self):
        exchange = speech._exchange
        for interrupted, reuse in (
            ("Acknowledge cancel fixture", True),
            ("Finish before cancel fixture", True),
            ("Bad acknowledgment fixture", False),
        ):
            with self.subTest(interrupted=interrupted):
                token, entered = Cancellation(), Event()
                writes = []

                def mark(*args):
                    if len(args) == 4:
                        writes.append(args[3])
                    entered.set()
                    exchange(*args)

                started = len(self.started)
                with speech.WindowsPhoneSynthesizer() as synth, ThreadPoolExecutor(1) as pool:
                    synth.prepare()
                    with patch.object(speech, "_exchange", side_effect=mark):
                        pending = pool.submit(synth, {"text": interrupted, "voice": {}}, token)
                        self.assertTrue(entered.wait(3))
                        if writes:
                            self.assertTrue(writes[0].wait(3))
                        token.cancel()
                        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
                            pending.result(timeout=3)
                    self.assertEqual(self.started[started].poll() is None, reuse)
                    next_reply = json.loads(
                        synth({"text": "Fresh reply fixture", "voice": {}}, Cancellation())
                    )
                    self.assertEqual((next_reply["id"], next_reply["text"]), (3, "Fresh reply fixture"))
                    self.assertEqual(len(self.started) - started, 1 if reuse else 2)

    def test_cancellation_after_the_complete_response_keeps_the_worker_ready(self):
        token, decode = Cancellation(), speech.b64decode

        def cancel_after_decode(*args, **kwargs):
            audio = decode(*args, **kwargs)
            token.cancel()
            return audio

        with speech.WindowsPhoneSynthesizer() as synth:
            synth.prepare()
            with (
                patch.object(speech, "b64decode", side_effect=cancel_after_decode),
                self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"),
            ):
                synth({"text": "Discarded completed reply", "voice": {}}, token)
            self.assertIsNone(self.started[0].poll())
            ready = {"text": "Next fixture after interruption", "voice": {}}
            following = json.loads(synth(ready, Cancellation()))
            self.assertEqual((following["id"], following["text"]), (3, ready["text"]))
            self.assertEqual(len(self.started), 1)
        self.assertIsNotNone(self.started[0].poll())

    def test_stale_oversized_and_stalled_replies_are_retired_without_retry(self):
        with speech.WindowsPhoneSynthesizer() as synth:
            for text in ("Old request fixture", "Out of bounds fixture", "Unsolicited cancel fixture"):
                with self.assertRaisesRegex(RuntimeError, "local-speech-invalid-response"):
                    synth({"text": text, "voice": {}}, Cancellation())
                self.assertIsNotNone(self.started[-1].poll())
            with patch.object(speech, "_TIMEOUT", 0.25):
                with self.assertRaisesRegex(TimeoutError, "local-speech-timeout"):
                    synth({"text": "Hold this fixture", "voice": {}}, Cancellation())
            self.assertEqual(len(self.started), 4)
            self.assertTrue(all(process.poll() is not None for process in self.started))
