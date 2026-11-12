"""File-only macOS speech output through the installed say binary.

The voice, format, and output location are fixed. Text is written to say on
standard input. This module does not play audio, open a microphone, choose a
device, or pass say's network-send option. Leaving that option out of the
argument list is not a measurement that the system made no network connection.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import os
import subprocess
import tempfile
import time
import wave


SAY = "/usr/bin/say"
VOICE = "Samantha"
MIME_TYPE = "audio/wav"
TEXT_CAP = 500
OUTPUT_CAP = 2 * 1024 * 1024
TIMEOUT_SECONDS = 10
SAMPLE_RATE = 22050
_REASONS = frozenset({"text", "cancel", "timeout", "output", "unavailable"})


class SpeechError(Exception):
    """Bounded reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown speech reason")
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class SpeechClip:
    data: bytes
    mime_type: str
    voice: str


def render(text, cancel_event=None):
    """Write one WAVE clip for fixed Samantha speech, then delete the file."""
    payload = _text(text)
    _check_cancel_event(cancel_event)
    if _cancelled(cancel_event):
        raise SpeechError("cancel")
    with tempfile.TemporaryDirectory(prefix="imperium-speech-") as directory:
        path = os.path.join(directory, "clip.wav")
        proc = None
        try:
            proc = _spawn(path)
            _write_stdin(proc, payload)
            _wait(proc, cancel_event)
            data = _read_output(path)
        finally:
            if proc is not None:
                _ensure_reaped(proc)
    if _cancelled(cancel_event):
        raise SpeechError("cancel")
    return SpeechClip(data=data, mime_type=MIME_TYPE, voice=VOICE)


def _text(value):
    if type(value) is not str or "\x00" in value or "[[" in value or "]]" in value:
        raise SpeechError("text")
    try:
        payload = value.encode("utf-8")
    except UnicodeError:
        raise SpeechError("text")
    if not 1 <= len(payload) <= TEXT_CAP:
        raise SpeechError("text")
    return payload


def _check_cancel_event(cancel_event):
    if cancel_event is None:
        return
    if not callable(getattr(cancel_event, "is_set", None)):
        raise SpeechError("cancel")


def _cancelled(cancel_event):
    if cancel_event is None:
        return False
    try:
        return bool(cancel_event.is_set())
    except Exception:
        raise SpeechError("cancel")


def _env():
    """Minimal child environment. HOME is copied unchanged, never replaced."""
    env = {"PATH": "/usr/bin:/bin", "LANG": "C"}
    home = os.environ.get("HOME")
    if type(home) is str and home:
        env["HOME"] = home
    return env


def _spawn(path):
    try:
        return subprocess.Popen(
            [
                SAY,
                "-v",
                VOICE,
                "-o",
                path,
                "--file-format=WAVE",
                "--data-format=LEI16@22050",
                "--channels=1",
                "-f",
                "-",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=_env(),
            shell=False,
        )
    except OSError:
        raise SpeechError("unavailable")


def _write_stdin(proc, payload):
    try:
        proc.stdin.write(payload)
        proc.stdin.close()
    except (OSError, ValueError, AttributeError):
        _stop(proc)
        raise SpeechError("unavailable")


def _wait(proc, cancel_event):
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while proc.poll() is None:
        if _cancelled(cancel_event):
            _stop(proc)
            raise SpeechError("cancel")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _stop(proc)
            raise SpeechError("timeout")
        try:
            proc.wait(timeout=min(0.05, remaining))
        except subprocess.TimeoutExpired:
            pass
    if _cancelled(cancel_event):
        raise SpeechError("cancel")
    if proc.returncode != 0:
        raise SpeechError("unavailable")


def _stop(proc):
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        pass
    try:
        proc.wait(timeout=1)
        return
    except subprocess.TimeoutExpired:
        pass
    except OSError:
        return
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=1)
    except (subprocess.TimeoutExpired, OSError):
        pass


def _ensure_reaped(proc):
    try:
        running = proc.poll() is None
    except OSError:
        return
    if running:
        _stop(proc)


def _read_output(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        raise SpeechError("output")
    if size <= 0 or size > OUTPUT_CAP:
        raise SpeechError("output")
    try:
        with open(path, "rb") as handle:
            data = handle.read(OUTPUT_CAP + 1)
    except OSError:
        raise SpeechError("output")
    if len(data) != size:
        raise SpeechError("output")
    _validate_wav(data)
    return data


def _validate_wav(data):
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            rate = reader.getframerate()
            frames = reader.getnframes()
            comptype = reader.getcomptype()
            payload = reader.readframes(frames)
    except (wave.Error, EOFError, OSError):
        raise SpeechError("output")
    expected = frames * channels * width
    if (
        channels != 1
        or width != 2
        or rate != SAMPLE_RATE
        or frames <= 0
        or comptype != "NONE"
        or len(payload) != expected
    ):
        raise SpeechError("output")
