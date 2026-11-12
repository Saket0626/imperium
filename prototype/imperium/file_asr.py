"""File-only transcript through the pinned whisper-cli and ggml-tiny.en weight.

The executable and weight paths are fixed. This module does not download,
install, open a microphone, or play audio. A hash check is a readiness
comparison with the pinned digests, not a claim about containment or network
egress. Discarding stdout and stderr is not a measurement that the child made
no connection. The returned text is editable data, not a send or a command.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import time
import wave


_JOB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".runtime-review",
    "asr-lkllh4hx",
)
CLI_PATH = os.path.join(_JOB, "src", "build", "bin", "whisper-cli")
WEIGHT_PATH = os.path.join(_JOB, "weights", "ggml-tiny.en.bin")
CLI_SHA256 = "cd4246ea0c5edb859020b94f14eb6c6afb7bc86ed6e69a267486850bce5dbcb1"
WEIGHT_SHA256 = "921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f"
WEIGHT_BYTES = 77704715
WAV_CAP = 2 * 1024 * 1024
TRANSCRIPT_CAP = 8192
TIMEOUT_SECONDS = 30
SAMPLE_RATE = 22050
_REASONS = frozenset({"audio", "cancel", "timeout", "output", "unavailable"})


class ASRError(Exception):
    """Bounded reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown asr reason")
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class Transcript:
    text: str
    model: str
    input_hash: str
    elapsed: float


def transcribe(data, cancel_event=None):
    """Transcribe one validated WAV. Does not publish a cancelled result."""
    wav = _wav(data)
    _check_cancel_event(cancel_event)
    if _cancelled(cancel_event):
        raise ASRError("cancel")
    cli, weight = _pinned_files()
    if _cancelled(cancel_event):
        raise ASRError("cancel")
    started = time.monotonic()
    try:
        directory = tempfile.mkdtemp(prefix="imperium-asr-")
    except OSError:
        raise ASRError("unavailable") from None
    proc = None
    reaped = True
    error = None
    text = None
    elapsed = None
    try:
        wav_path = os.path.join(directory, "clip.wav")
        prefix = os.path.join(directory, "transcript")
        _write(wav_path, wav)
        if _cancelled(cancel_event):
            raise ASRError("cancel")
        proc = _spawn(cli, weight, wav_path, prefix)
        _wait(proc, cancel_event)
        text = _read_transcript(prefix + ".txt", cancel_event)
        elapsed = time.monotonic() - started
    except ASRError as caught:
        error = caught
    finally:
        if proc is not None:
            reaped = _reap(proc)
        if reaped:
            try:
                shutil.rmtree(directory)
            except OSError:
                error = ASRError("unavailable")
    if not reaped:
        raise ASRError("unavailable")
    if error is not None:
        raise error
    if _cancelled(cancel_event):
        raise ASRError("cancel")
    return Transcript(
        text=text,
        model=WEIGHT_SHA256,
        input_hash=hashlib.sha256(wav).hexdigest(),
        elapsed=elapsed,
    )


def _wav(data):
    if type(data) is not bytes or not data or len(data) > WAV_CAP:
        raise ASRError("audio")
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            rate = reader.getframerate()
            frames = reader.getnframes()
            comptype = reader.getcomptype()
            payload = reader.readframes(frames)
    except (wave.Error, EOFError, OSError):
        raise ASRError("audio")
    expected = frames * channels * width
    if (
        channels != 1
        or width != 2
        or rate != SAMPLE_RATE
        or frames <= 0
        or comptype != "NONE"
        or len(payload) != expected
    ):
        raise ASRError("audio")
    return data


def _pinned_files():
    root = os.path.realpath(_JOB) + os.sep
    for path in (CLI_PATH, WEIGHT_PATH):
        if not os.path.isfile(path) or not os.path.realpath(path).startswith(root):
            raise ASRError("unavailable")
    _match(CLI_PATH, CLI_SHA256, None)
    _match(WEIGHT_PATH, WEIGHT_SHA256, WEIGHT_BYTES)
    return CLI_PATH, WEIGHT_PATH


def _match(path, digest, size):
    hasher = hashlib.sha256()
    total = 0
    try:
        with open(path, "rb") as handle:
            while True:
                block = handle.read(1024 * 1024)
                if not block:
                    break
                total += len(block)
                if size is not None and total > size:
                    raise ASRError("unavailable")
                hasher.update(block)
    except OSError:
        raise ASRError("unavailable")
    if size is not None and total != size:
        raise ASRError("unavailable")
    if hasher.hexdigest() != digest:
        raise ASRError("unavailable")


def _check_cancel_event(cancel_event):
    if cancel_event is None:
        return
    if not callable(getattr(cancel_event, "is_set", None)):
        raise ASRError("cancel")


def _cancelled(cancel_event):
    if cancel_event is None:
        return False
    try:
        return bool(cancel_event.is_set())
    except Exception:
        raise ASRError("cancel")


def _write(path, payload):
    try:
        with open(path, "wb") as handle:
            handle.write(payload)
    except OSError:
        raise ASRError("unavailable")


def _env():
    """Fixed child environment. HOME is omitted. That is not an egress proof."""
    return {"PATH": "/usr/bin:/bin", "LANG": "C"}


def _spawn(cli, weight, wav_path, prefix):
    # --output-file is the path without an extension. --output-txt appends .txt.
    try:
        return subprocess.Popen(
            [
                cli,
                "--model",
                weight,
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
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=_env(),
            shell=False,
        )
    except OSError:
        raise ASRError("unavailable")


def _wait(proc, cancel_event):
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while proc.poll() is None:
        if _cancelled(cancel_event):
            _stop(proc)
            raise ASRError("cancel")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _stop(proc)
            raise ASRError("timeout")
        try:
            proc.wait(timeout=min(0.05, remaining))
        except subprocess.TimeoutExpired:
            pass
    if _cancelled(cancel_event):
        raise ASRError("cancel")
    if proc.returncode != 0:
        raise ASRError("unavailable")


def _stop(proc):
    """Return True only when poll confirms the child is gone."""
    try:
        if proc.poll() is not None:
            return True
    except OSError:
        return False
    try:
        proc.terminate()
    except OSError:
        pass
    if _wait_stopped(proc):
        return True
    try:
        proc.kill()
    except OSError:
        pass
    return _wait_stopped(proc)


def _wait_stopped(proc):
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return False
    try:
        return proc.poll() is not None
    except OSError:
        return False


def _reap(proc):
    try:
        if proc.poll() is not None:
            return True
    except OSError:
        return False
    return _stop(proc)


def _read_transcript(path, cancel_event):
    try:
        size = os.path.getsize(path)
    except OSError:
        raise ASRError("output")
    if size <= 0 or size > TRANSCRIPT_CAP:
        raise ASRError("output")
    try:
        with open(path, "rb") as handle:
            data = handle.read(TRANSCRIPT_CAP + 1)
    except OSError:
        raise ASRError("output")
    if len(data) != size or b"\x00" in data:
        raise ASRError("output")
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        raise ASRError("output")
    if not text.strip():
        raise ASRError("output")
    if _cancelled(cancel_event):
        raise ASRError("cancel")
    return text
