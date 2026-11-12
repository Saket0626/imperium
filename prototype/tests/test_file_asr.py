"""File-only ASR. Doubles cover refusal and cleanup. No model, network, or microphone."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium import file_asr
from imperium.file_asr import (
    CLI_PATH,
    CLI_SHA256,
    SAMPLE_RATE,
    TRANSCRIPT_CAP,
    WAV_CAP,
    WEIGHT_BYTES,
    WEIGHT_PATH,
    WEIGHT_SHA256,
    ASRError,
    Transcript,
    transcribe,
)


def _wav(frames=b"\x00\x01" * 8, rate=SAMPLE_RATE, channels=1, width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(frames)
    return buffer.getvalue()


class _Process:
    def __init__(self, args, kwargs, mode):
        self.args = args
        self.kwargs = kwargs
        self.mode = mode
        self.returncode = None
        self.terminated = False
        self.killed = False
        self.waits = 0
        if mode == "success":
            self.returncode = 0
            _write_transcript(args, b"Hello.\n")
        elif mode == "blank":
            self.returncode = 0
            _write_transcript(args, b" \n")
        elif mode == "nul":
            self.returncode = 0
            _write_transcript(args, b"a\x00b")
        elif mode == "badutf":
            self.returncode = 0
            _write_transcript(args, b"\xff")
        elif mode == "huge":
            self.returncode = 0
            _write_transcript(args, b"a" * (TRANSCRIPT_CAP + 1))
        elif mode == "status":
            self.returncode = 3
            _write_transcript(args, b"Hello.\n")
        elif mode == "missing":
            self.returncode = 0
        elif mode == "late":
            self.returncode = 0
            _write_transcript(args, b"Hello.\n")
        elif mode == "cancel-running":
            self.returncode = None
            _write_transcript(args, b"Hello.\n")
        elif mode == "timeout-file":
            self.returncode = None
            _write_transcript(args, b"Hello.\n")
        elif mode == "timeout-kill":
            self.returncode = None

    def poll(self):
        if self.mode == "stubborn":
            return None
        if self.mode == "late":
            self.mode = "late-seen"
            self.kwargs["cancel"].set()
        return self.returncode

    def wait(self, timeout=None):
        self.waits += 1
        if self.mode == "stubborn":
            raise subprocess.TimeoutExpired(self.args, timeout)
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
        if self.mode != "stubborn":
            self.returncode = -9


def _write_transcript(args, data):
    prefix = args[args.index("--output-file") + 1]
    with open(prefix + ".txt", "wb") as handle:
        handle.write(data)


class _Dirs:
    names = []


_REAL_MKDTEMP = tempfile.mkdtemp


def _mkdtemp(*args, **kwargs):
    path = _REAL_MKDTEMP(*args, **kwargs)
    _Dirs.names.append(path)
    return path


class FileASRTests(unittest.TestCase):
    def setUp(self):
        _Dirs.names = []

    def test_invalid_audio_does_not_launch(self):
        cases = (
            None,
            "hello",
            bytearray(_wav()),
            b"",
            b"x" * (WAV_CAP + 1),
            b"RIFF",
            _wav(channels=2, frames=b"\x00\x01\x00\x02" * 8),
            _wav(rate=16000),
            _wav(width=1, frames=b"\x01" * 8),
            _wav(frames=b""),
        )
        with mock.patch("imperium.file_asr.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            for case in cases:
                with self.subTest(case=type(case).__name__):
                    with self.assertRaises(ASRError) as caught:
                        transcribe(case)
                    self.assertEqual(str(caught.exception), "audio")
            popen.assert_not_called()

    def test_pinned_mismatch_does_not_launch_or_open_a_caller_path(self):
        def fake_open(path, mode="rb"):
            self.assertIn(path, (CLI_PATH, WEIGHT_PATH))
            if path == CLI_PATH:
                return io.BytesIO(b"cli")
            return io.BytesIO(b"www")

        class _Hash:
            def __init__(self):
                self.blocks = b""

            def update(self, block):
                self.blocks += block

            def hexdigest(self):
                if self.blocks == b"cli":
                    return CLI_SHA256
                return "0" * 64

        with mock.patch("builtins.open", fake_open):
            with mock.patch("imperium.file_asr.hashlib.sha256", _Hash):
                with mock.patch("imperium.file_asr.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
                    with self.assertRaises(ASRError) as caught:
                        transcribe(_wav())
        self.assertEqual(str(caught.exception), "unavailable")
        self.assertNotIn(CLI_PATH, str(caught.exception))
        popen.assert_not_called()

    def test_command_is_the_fixed_cli_and_discards_stdio(self):
        wav = _wav()
        result, proc = self._run(wav, "success", home="/Users/example")
        prefix = proc.args[proc.args.index("--output-file") + 1]
        wav_path = proc.args[proc.args.index("--file") + 1]
        self.assertEqual(
            proc.args,
            [
                CLI_PATH,
                "--model",
                WEIGHT_PATH,
                "--file",
                wav_path,
                "--language",
                "en",
                "--threads",
                "2",
                "--no-gpu",
                "--no-prints",
                "--no-timestamps",
                "--no-fallback",
                "--beam-size",
                "1",
                "--best-of",
                "1",
                "--output-txt",
                "--output-file",
                prefix,
            ],
        )
        self.assertFalse(prefix.endswith(".txt"))
        self.assertEqual(os.path.dirname(prefix), os.path.dirname(wav_path))
        self.assertTrue(prefix.startswith(_Dirs.names[-1] + os.sep))
        self.assertIs(proc.kwargs["stdin"], subprocess.DEVNULL)
        self.assertIs(proc.kwargs["stdout"], subprocess.DEVNULL)
        self.assertIs(proc.kwargs["stderr"], subprocess.DEVNULL)
        self.assertFalse(proc.kwargs["shell"])
        self.assertEqual(proc.kwargs["env"], {"PATH": "/usr/bin:/bin", "LANG": "C"})
        self.assertNotIn("HOME", proc.kwargs["env"])
        self.assertNotIn("--server", proc.args)
        self.assertNotIn("http", " ".join(proc.args))
        self.assertIsInstance(result, Transcript)
        self.assertEqual(result.text, "Hello.\n")
        self.assertEqual(result.model, WEIGHT_SHA256)
        self.assertEqual(result.input_hash, hashlib.sha256(wav).hexdigest())
        self.assertIsInstance(result.elapsed, float)
        self.assertGreaterEqual(result.elapsed, 0)
        with self.assertRaises(AttributeError):
            result.text = "changed"
        self.assertFalse(os.path.exists(_Dirs.names[-1]))
        self.assertEqual(WEIGHT_BYTES, 77704715)

    def test_cancel_before_launch_does_not_start(self):
        event = threading.Event()
        event.set()
        with mock.patch("imperium.file_asr.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            with self.assertRaises(ASRError) as caught:
                transcribe(_wav(), event)
            self.assertEqual(str(caught.exception), "cancel")
            popen.assert_not_called()

    def test_bad_cancel_event_does_not_launch(self):
        with mock.patch("imperium.file_asr.subprocess.Popen", side_effect=AssertionError("launched")) as popen:
            with self.assertRaises(ASRError) as caught:
                transcribe(_wav(), "stop")
            self.assertEqual(str(caught.exception), "cancel")
            popen.assert_not_called()

    def test_cancel_stops_a_running_process_and_discards_text(self):
        event = threading.Event()
        _, proc = self._run(_wav(), "cancel-running", cancel=event, expect="cancel")
        self.assertTrue(proc.terminated)
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_exit_after_cancel_is_not_published(self):
        event = threading.Event()
        _, proc = self._run(_wav(), "late", cancel=event, expect="cancel")
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_timeout_kills_and_discards_a_written_transcript(self):
        started = time.monotonic()
        with mock.patch("imperium.file_asr.TIMEOUT_SECONDS", 0.2):
            _, proc = self._run(_wav(), "timeout-file", expect="timeout")
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)
        self.assertGreaterEqual(time.monotonic() - started, 0.2)
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(file_asr.TIMEOUT_SECONDS, 30)
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_failed_status_is_unavailable_even_with_text(self):
        self._run(_wav(), "status", expect="unavailable")
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_spawn_os_error_is_unavailable(self):
        with mock.patch("imperium.file_asr._pinned_files", return_value=(CLI_PATH, WEIGHT_PATH)):
            with mock.patch("imperium.file_asr.tempfile.mkdtemp", _mkdtemp):
                with mock.patch("imperium.file_asr.subprocess.Popen", side_effect=OSError("secret-path")):
                    with self.assertRaises(ASRError) as caught:
                        transcribe(_wav())
        self.assertEqual(str(caught.exception), "unavailable")
        self.assertNotIn("secret-path", str(caught.exception))
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_bad_transcripts_are_refused_and_reaped(self):
        for mode in ("blank", "nul", "badutf", "huge", "missing"):
            with self.subTest(mode=mode):
                _, proc = self._run(_wav(), mode, expect="output")
                self.assertIsNotNone(proc.poll())
                self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_cancel_during_transcript_read_discards_text(self):
        event = threading.Event()
        original = file_asr._read_transcript

        def read(path, cancel_event):
            text = original(path, None)
            event.set()
            return original(path, event)

        with mock.patch("imperium.file_asr._read_transcript", side_effect=read):
            self._run(_wav(), "success", expect="cancel", cancel=event)
        self.assertFalse(os.path.exists(_Dirs.names[-1]))

    def test_stubborn_child_is_not_reaped_and_keeps_its_directory(self):
        with mock.patch("imperium.file_asr.TIMEOUT_SECONDS", 0.05):
            _, proc = self._run(_wav(), "stubborn", expect="unavailable")
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)
        self.assertIsNone(proc.poll())
        directory = _Dirs.names[-1]
        self.assertTrue(os.path.isdir(directory))
        self.assertTrue(os.path.isfile(os.path.join(directory, "clip.wav")))
        self.assertEqual(file_asr.TIMEOUT_SECONDS, 30)
        shutil.rmtree(directory)

    def test_owned_runtime_path_cannot_resolve_outside_job(self):
        with tempfile.TemporaryDirectory() as outside:
            path = os.path.join(outside, "other-cli")
            with open(path, "wb") as handle:
                handle.write(b"not a runtime")
            with mock.patch("imperium.file_asr.CLI_PATH", path), mock.patch(
                "imperium.file_asr._match", side_effect=AssertionError("hashed outside job")
            ):
                with self.assertRaisesRegex(ASRError, "unavailable"):
                    file_asr._pinned_files()

    def test_temporary_directory_creation_error_is_bounded(self):
        with mock.patch("imperium.file_asr._pinned_files", return_value=(CLI_PATH, WEIGHT_PATH)), mock.patch(
            "imperium.file_asr.tempfile.mkdtemp", side_effect=OSError("private-path")
        ):
            with self.assertRaisesRegex(ASRError, "^unavailable$"):
                transcribe(_wav())

    def _run(self, wav, mode, expect=None, home=None, cancel=None):
        holder = {}

        def popen(args, **kwargs):
            kwargs = dict(kwargs)
            kwargs["cancel"] = cancel
            proc = _Process(args, kwargs, mode)
            holder["proc"] = proc
            return proc

        environ = {"HOME": home or "/Users/example", "IMPERIUM_SECRET": "top-secret"}
        with mock.patch.dict(os.environ, environ, clear=True):
            with mock.patch("imperium.file_asr._pinned_files", return_value=(CLI_PATH, WEIGHT_PATH)):
                with mock.patch("imperium.file_asr.tempfile.mkdtemp", _mkdtemp):
                    with mock.patch("imperium.file_asr.subprocess.Popen", popen):
                        if expect is None:
                            result = transcribe(wav, cancel)
                        else:
                            with self.assertRaises(ASRError) as caught:
                                transcribe(wav, cancel)
                            self.assertEqual(str(caught.exception), expect)
                            result = None
        return result, holder["proc"]


if __name__ == "__main__":
    unittest.main()
