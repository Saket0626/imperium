"""File-only speech output. Doubles cover refusal and cleanup; one installed voice writes a WAV. No playback."""

from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium import speech_output
from imperium.speech_output import (
    OUTPUT_CAP,
    SAMPLE_RATE,
    TEXT_CAP,
    TIMEOUT_SECONDS,
    VOICE,
    SpeechClip,
    SpeechError,
    render,
)


SAMANTHA_LINE = "Samantha" + (" " * 12) + "en_US" + (" " * 4) + "# Hello! My name is Samantha."


def _wav(frames=b"\x00\x01" * 8, rate=SAMPLE_RATE, channels=1, width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(frames)
    return buffer.getvalue()


class _Stdin:
    def __init__(self):
        self.buffer = bytearray()
        self.closed = False

    def write(self, data):
        self.buffer += data
        return len(data)

    def close(self):
        self.closed = True


class _Process:
    def __init__(self, args, kwargs, mode):
        self.args = args
        self.kwargs = kwargs
        self.mode = mode
        self.stdin = _Stdin()
        self.returncode = None
        self.terminated = False
        self.killed = False
        self.waits = 0
        if mode == "success":
            self.returncode = 0
            _write_output(args, _wav())
        elif mode == "bad":
            self.returncode = 0
            _write_output(args, b"not-a-wave")
        elif mode == "stereo":
            self.returncode = 0
            _write_output(args, _wav(channels=2, frames=b"\x00\x01\x00\x02" * 8))
        elif mode == "rate":
            self.returncode = 0
            _write_output(args, _wav(rate=44100))
        elif mode == "empty":
            self.returncode = 0
            _write_output(args, _wav(frames=b""))
        elif mode == "huge":
            self.returncode = 0
            _write_output(args, b"x" * (OUTPUT_CAP + 1))
        elif mode == "status":
            self.returncode = 3
            _write_output(args, _wav())
        elif mode == "missing":
            self.returncode = 0
        elif mode == "late":
            self.returncode = 0
            _write_output(args, _wav())
        elif mode == "cancel-running":
            self.returncode = None
        elif mode == "timeout-file":
            self.returncode = None
            _write_output(args, _wav())
        elif mode == "timeout-kill":
            self.returncode = None

    def poll(self):
        if self.mode == "late":
            self.mode = "late-seen"
            self.kwargs["cancel"].set()
        return self.returncode

    def wait(self, timeout=None):
        self.waits += 1
        if self.mode == "cancel-running":
            self.kwargs["cancel"].set()
        if self.returncode is None:
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.returncode

    def terminate(self):
        self.terminated = True
        if self.mode == "cancel-running":
            self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


def _write_output(args, data):
    path = args[args.index("-o") + 1]
    with open(path, "wb") as handle:
        handle.write(data)


class _Temp(tempfile.TemporaryDirectory):
    names = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _Temp.names.append(self.name)


class SpeechOutputTests(unittest.TestCase):
    def setUp(self):
        _Temp.names = []

    def test_invalid_text_does_not_launch(self):
        cases = (
            None,
            1,
            True,
            b"hello",
            "",
            "\x00",
            "a\x00b",
            "[[",
            "]]",
            "hello [[slnc 200]] there",
            "\ud800",
            "a" * (TEXT_CAP + 1),
            "é" * 251,
        )
        with mock.patch("imperium.speech_output.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            for case in cases:
                with self.subTest(case=repr(case)):
                    with self.assertRaises(SpeechError) as caught:
                        render(case)
                    self.assertEqual(caught.exception.reason, "text")
                    self.assertEqual(str(caught.exception), "text")
                    self.assertNotIn(repr(case), str(caught.exception))
            popen.assert_not_called()

    def test_valid_text_is_stdin_and_the_command_is_fixed(self):
        text = "é" * 250
        self.assertEqual(len(text.encode("utf-8")), TEXT_CAP)
        proc = self._run(text, "success", home="/Users/example")
        self.assertEqual(bytes(proc.stdin.buffer), text.encode("utf-8"))
        self.assertTrue(proc.stdin.closed)
        self.assertNotIn(text, proc.args)
        self.assertNotIn("-n", proc.args)
        self.assertNotIn("--network-send", proc.args)
        self.assertNotIn("-a", proc.args)
        self.assertEqual(
            proc.args,
            [
                "/usr/bin/say",
                "-v",
                "Samantha",
                "-o",
                proc.args[proc.args.index("-o") + 1],
                "--file-format=WAVE",
                "--data-format=LEI16@22050",
                "--channels=1",
                "-f",
                "-",
            ],
        )
        self.assertIs(proc.kwargs["stdout"], subprocess.DEVNULL)
        self.assertIs(proc.kwargs["stderr"], subprocess.DEVNULL)
        self.assertIs(proc.kwargs["stdin"], subprocess.PIPE)
        self.assertFalse(proc.kwargs["shell"])
        self.assertEqual(proc.kwargs["env"], {"PATH": "/usr/bin:/bin", "LANG": "C", "HOME": "/Users/example"})
        self.assertNotIn("IMPERIUM_SECRET", proc.kwargs["env"])
        output = proc.args[proc.args.index("-o") + 1]
        self.assertNotEqual(os.path.dirname(output), "/Users/example")
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_home_is_omitted_when_the_parent_has_none(self):
        env = os.environ.copy()
        env.pop("HOME", None)
        proc = self._run("hello", "success", environ=env, clear=True)
        self.assertNotIn("HOME", proc.kwargs["env"])

    def test_cancel_before_launch_does_not_start(self):
        event = threading.Event()
        event.set()
        with mock.patch("imperium.speech_output.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            with self.assertRaises(SpeechError) as caught:
                render("hello", event)
            self.assertEqual(str(caught.exception), "cancel")
            popen.assert_not_called()

    def test_bad_cancel_event_does_not_launch(self):
        with mock.patch("imperium.speech_output.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            with self.assertRaises(SpeechError) as caught:
                render("hello", "stop")
            self.assertEqual(str(caught.exception), "cancel")
            popen.assert_not_called()

    def test_cancel_stops_a_running_process_and_discards_output(self):
        event = threading.Event()
        proc = self._run("hello", "cancel-running", cancel=event, expect="cancel")
        self.assertTrue(proc.terminated)
        self.assertFalse(proc.killed)
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_exit_after_cancel_is_not_a_clip(self):
        event = threading.Event()
        proc = self._run("hello", "late", cancel=event, expect="cancel")
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_timeout_kills_and_does_not_return_a_written_file(self):
        started = time.monotonic()
        with mock.patch("imperium.speech_output.TIMEOUT_SECONDS", 0.2):
            proc = self._run("hello", "timeout-kill", expect="timeout")
        elapsed = time.monotonic() - started
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)
        self.assertGreaterEqual(elapsed, 0.2)
        self.assertLess(elapsed, 3)
        self.assertEqual(speech_output.TIMEOUT_SECONDS, 10)
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_timeout_discards_an_early_file(self):
        with mock.patch("imperium.speech_output.TIMEOUT_SECONDS", 0.2):
            proc = self._run("hello", "timeout-file", expect="timeout")
        self.assertTrue(proc.killed)
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_failed_status_is_unavailable_even_with_a_wav(self):
        self._run("hello", "status", expect="unavailable")
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_spawn_os_error_is_unavailable(self):
        with mock.patch("imperium.speech_output.tempfile.TemporaryDirectory", _Temp):
            with mock.patch("imperium.speech_output.subprocess.Popen", side_effect=OSError("secret-path")):
                with self.assertRaises(SpeechError) as caught:
                    render("hello")
        self.assertEqual(str(caught.exception), "unavailable")
        self.assertNotIn("secret-path", str(caught.exception))

    def test_bad_missing_and_oversized_output_are_refused(self):
        for mode in ("bad", "stereo", "rate", "empty", "huge", "missing"):
            with self.subTest(mode=mode):
                self._run("hello", mode, expect="output")
                self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_cancel_during_output_validation_discards_the_clip(self):
        event = threading.Event()
        original = speech_output._validate_wav
        def validate(data):
            original(data)
            event.set()
        with mock.patch("imperium.speech_output._validate_wav", side_effect=validate):
            self._run("hello", "success", expect="cancel", cancel=event)
        self.assertFalse(os.path.exists(_Temp.names[-1]))

    def test_installed_samantha_writes_one_mono_pcm_wav(self):
        listing = subprocess.run(
            ["/usr/bin/say", "-v", "?"],
            check=False,
            capture_output=True,
            timeout=10,
            env=speech_output._env(),
        )
        self.assertEqual(listing.returncode, 0)
        lines = listing.stdout.decode("utf-8", "replace").splitlines()
        samantha = [line for line in lines if line.startswith("Samantha ")]
        if not samantha:
            self.skipTest("Samantha voice entry absent")
        self.assertIn(SAMANTHA_LINE, samantha)
        started = time.monotonic()
        with mock.patch("imperium.speech_output.tempfile.TemporaryDirectory", _Temp):
            clip = render("Synthetic speech check.")
        elapsed = time.monotonic() - started
        self.assertIsInstance(clip, SpeechClip)
        self.assertEqual(clip.voice, VOICE)
        self.assertEqual(clip.mime_type, "audio/wav")
        self.assertLessEqual(len(clip.data), OUTPUT_CAP)
        self.assertFalse(os.path.exists(_Temp.names[-1]))
        with wave.open(io.BytesIO(clip.data), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            rate = reader.getframerate()
            frames = reader.getnframes()
            comptype = reader.getcomptype()
        self.assertEqual((channels, width, rate, comptype), (1, 2, SAMPLE_RATE, "NONE"))
        self.assertGreater(frames, 0)
        print(
            "speech-clip bytes={0} rate={1} channels={2} width={3} frames={4} seconds={5:.3f} elapsed={6:.3f}".format(
                len(clip.data), rate, channels, width, frames, frames / rate, elapsed
            ),
            flush=True,
        )

    def _run(self, text, mode, expect=None, home=None, environ=None, clear=False, cancel=None):
        holder = {}

        def popen(args, **kwargs):
            kwargs = dict(kwargs)
            kwargs["cancel"] = cancel
            proc = _Process(args, kwargs, mode)
            holder["proc"] = proc
            return proc

        if environ is None:
            environ = {"HOME": home, "IMPERIUM_SECRET": "top-secret"} if home else {"IMPERIUM_SECRET": "top-secret"}
        with mock.patch.dict(os.environ, environ, clear=clear):
            with mock.patch("imperium.speech_output.tempfile.TemporaryDirectory", _Temp):
                with mock.patch("imperium.speech_output.subprocess.Popen", popen):
                    if expect is None:
                        clip = render(text, cancel)
                    else:
                        with self.assertRaises(SpeechError) as caught:
                            render(text, cancel)
                        self.assertEqual(str(caught.exception), expect)
                        clip = None
        if clip is not None:
            self.assertEqual(clip.voice, VOICE)
            self.assertEqual(clip.mime_type, "audio/wav")
            self.assertTrue(clip.data.startswith(b"RIFF"))
        return holder["proc"]


if __name__ == "__main__":
    unittest.main()
