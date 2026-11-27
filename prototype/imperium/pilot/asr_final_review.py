"""Opt-in local, final-only recognition disagreement evidence.

This module is not attached to live transcription/playback or action execution.
The current Vosk result remains the existing host's primary transcript
candidate; the alternate provides only an ephemeral readback clue. The
native final decoder cannot be interrupted mid-inference: callers must use a
separate bounded worker, and stale results are withheld at return. No audio or
transcript is persisted, and optional inference dependencies are loaded lazily.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path
import threading
import time
from typing import Callable

from .audio import TurnBinding
from .voice_interruption import opening_comparison, words


WHISPER_PINS = {
    "tiny.en-encoder.int8.onnx": "0ce578b827c94a961aacb8fa14b02f096504b337e5c94be37c36238cbe3e8bc6",
    "tiny.en-decoder.int8.onnx": "06c0e6ff6348d427e51839219d1c886c18cfdf411e629e33f5e1679bff9c1527",
    "tiny.en-tokens.txt": "306cd27f03c1a714eca7108e03d66b7dc042abe8c258b44c199a7ed9838dd930",
}
MAX_PCM = 16000 * 2 * 15
MAX_REVIEW_SECONDS = 2.0


class LocalAsrReviewError(RuntimeError):
    """Fixed diagnostic categories, never transcript, audio or native details."""


def _pcm(data):
    return type(data) is bytes and 2 <= len(data) <= MAX_PCM and len(data) % 2 == 0


def _text(value):
    return type(value) is str and len(value) <= 2000 and "\x00" not in value


class PinnedWhisperFinal:
    """Existing quantized English Whisper assets, CPU inference, no downloader."""

    def __init__(self, directory):
        directory = Path(directory).resolve()
        try:
            assets = {}
            for name, digest in WHISPER_PINS.items():
                path = directory / name
                if path.is_symlink() or not path.is_file():
                    raise LocalAsrReviewError("local-whisper-asset-unavailable")
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        raise LocalAsrReviewError("local-whisper-asset-pin-mismatch")
                assets[name] = str(path)
            # Installed only in the explicit local research environment.
            import numpy
            import sherpa_onnx

            self._numpy = numpy
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=assets["tiny.en-encoder.int8.onnx"],
                decoder=assets["tiny.en-decoder.int8.onnx"],
                tokens=assets["tiny.en-tokens.txt"],
                language="en",
                task="transcribe",
                provider="cpu",
                num_threads=2,
            )
        except LocalAsrReviewError:
            raise
        except Exception:
            raise LocalAsrReviewError("local-whisper-unavailable") from None
        self._lock = threading.Lock()

    def transcribe(self, pcm):
        """Final text only. No made-up confidence, partials or timing control."""
        if not _pcm(pcm):
            raise LocalAsrReviewError("local-whisper-invalid-pcm")
        if not self._lock.acquire(blocking=False):
            raise LocalAsrReviewError("local-whisper-busy")
        try:
            stream = self._recognizer.create_stream()
            samples = self._numpy.frombuffer(pcm, dtype="<i2").astype(self._numpy.float32) / 32768
            stream.accept_waveform(16000, samples)
            self._recognizer.decode_stream(stream)
            result = stream.result.text.strip()
            if not _text(result):
                raise LocalAsrReviewError("local-whisper-invalid-result")
            return result
        except LocalAsrReviewError:
            raise
        except Exception:
            raise LocalAsrReviewError("local-whisper-decode-unavailable") from None
        finally:
            self._lock.release()


@dataclass(frozen=True)
class FinalRecognitionObservation:
    binding: TurnBinding
    primary: str = field(repr=False)
    alternate: str = field(repr=False)
    comparison: str
    shared_suffix_words: int
    elapsed_ms: float
    # A readback is an invitation to the user, never a replacement transcript.
    readback_suggested: bool
    confidence: None = None


class FinalRecognitionReviewer:
    """Admit one optional final review and withhold stale/busy/failed evidence.

    The callback must bind the exact host session, speaker, capture turn and
    generation, plus any owner/privacy checks that matter to that host. Caller
    supplies the original completion time from the same monotonic clock. A
    provider/model result cannot supply this authority or make work executable.
    """

    def __init__(self, decode: Callable[[bytes], str], *, clock=time.monotonic):
        if not callable(decode) or not callable(clock):
            raise ValueError("local-asr-review-configuration")
        self._decode = decode
        self._clock = clock
        self._busy = threading.Lock()
        self._retired = threading.Event()

    def close(self):
        self._retired.set()

    def _current(self, binding, completed_at, current):
        try:
            now = self._clock()
            return (
                not self._retired.is_set()
                and type(now) in (float, int)
                and math.isfinite(now)
                and 0 <= now - completed_at < MAX_REVIEW_SECONDS
                and current(binding) is True
            )
        except Exception:
            return False

    def observe(self, binding, pcm, primary, *, completed_at, current, critical_detail=False):
        if (
            type(binding) is not TurnBinding
            or not _pcm(pcm)
            or not _text(primary)
            or type(completed_at) not in (float, int)
            or not math.isfinite(completed_at)
            or completed_at < 0
            or not callable(current)
            or type(critical_detail) is not bool
        ):
            raise ValueError("local-asr-review-input")
        if not self._current(binding, completed_at, current) or not self._busy.acquire(blocking=False):
            return None
        try:
            if not self._current(binding, completed_at, current):
                return None
            started = self._clock()
            alternate = self._decode(pcm)
            if not _text(alternate) or not self._current(binding, completed_at, current):
                return None
            comparison, suffix = opening_comparison(words(primary), words(alternate))
            elapsed = (self._clock() - started) * 1000
            if not math.isfinite(elapsed) or elapsed < 0 or not self._current(binding, completed_at, current):
                return None
            # Existing targeted opening/clock disagreements are useful clues.
            # Broader mismatches can warrant a readback only when the host has
            # designated a consequential detail. Neither decoder wins here.
            suggested = comparison in ("opening-disagreement", "clock-disagreement") or (
                critical_detail and comparison == "other-disagreement"
            )
            return FinalRecognitionObservation(
                binding, primary, alternate, comparison, suffix, elapsed, suggested
            )
        except Exception:
            # Native errors, callback failure and malformed results are all
            # optional-review unavailable, not reasons to block conversation.
            return None
        finally:
            self._busy.release()
