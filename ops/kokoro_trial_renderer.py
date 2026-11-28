"""Isolated synthetic Kokoro callback-to-PCM trial; not a product backend.

Implements the existing exact speech-stream contract without masquerading as
a Pocket stock voice. It has no settings, provider, model or action access.
The native worker is single-occupancy until actual unwind; consumer Stop
does not imply the native generator has already stopped.
"""

from hashlib import sha256
from queue import Empty, Full, Queue
import struct
from threading import Event, Lock, Thread
import time

from imperium.pilot.local_speech import (
    LocalSpeechError,
    MAX_SECONDS,
    MAX_TEXT,
    PCM_FRAME_BYTES,
    PocketSpeech,
    SAMPLE_RATE,
)


MAX_SAMPLES = MAX_SECONDS * SAMPLE_RATE
_DONE = object()


def numpy_pcm(samples):
    import numpy as np

    # Sherpa's callback exposes a float32 ndarray while its final C++ vector
    # becomes Python floats. Quantize identical native float values via one
    # dtype; inferred float64 multiplication can change a 16-bit rounding
    # result by one LSB and fail our exact terminal parity check.
    data = np.asarray(samples, dtype=np.float32)
    if data.ndim != 1 or not 0 < len(data) <= MAX_SAMPLES or not np.isfinite(data).all():
        raise LocalSpeechError("invalid-trial-pcm")
    return np.rint(np.clip(data, -1, 1) * 32767).astype("<i2").tobytes()


class KokoroTrialRenderer:
    """One fixed lab voice; bounded queued frames and exact terminal parity."""

    def __init__(self, engine, *, speaker=9, encoder=numpy_pcm, max_wall_seconds=30.0):
        if engine.sample_rate != SAMPLE_RATE:
            raise LocalSpeechError("invalid-trial-sample-rate")
        if type(speaker) is not int or speaker < 0 or not 0 < max_wall_seconds <= 30:
            raise ValueError("invalid-trial-config")
        self.engine = engine
        self.speaker = speaker
        self.encode = encoder
        self.wall_seconds = max_wall_seconds
        self._worker_slot = Lock()
        self.records = []

    def wait_idle(self, timeout):
        if not self._worker_slot.acquire(timeout=timeout):
            return False
        self._worker_slot.release()
        return True

    def stream(self, text, *, current):
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise LocalSpeechError("invalid-local-speech-text")
        if not current():
            raise LocalSpeechError("stale-local-speech")
        if not self._worker_slot.acquire(blocking=False):
            raise LocalSpeechError("local-speech-busy")
        started = time.perf_counter()
        queue = Queue(maxsize=2)
        retired = Event()
        record = {
            "text": text,
            "speaker_id": self.speaker,
            "callbacks": [],
            "frames": [],
            "worker_complete": False,
            "consumer_complete": False,
            "callback_return_parity": False,
            "worker_exit_ms": None,
            "consumer_exit_ms": None,
            "retired": False,
            "error": None,
            "peak": 0,
            "worker_started_ms": None,
        }
        self.records.append(record)

        def elapsed():
            return (time.perf_counter() - started) * 1000

        def publish(item):
            while not retired.is_set():
                try:
                    queue.put(item, timeout=0.05)
                    return True
                except Full:
                    pass
            return False

        def worker():
            digest = sha256()
            total = 0
            callback_error = None

            def receive(samples, _progress):
                nonlocal total, callback_error
                if retired.is_set() or callback_error:
                    return 0
                arrived = elapsed()
                try:
                    if not 0 < len(samples) <= MAX_SAMPLES - total:
                        raise LocalSpeechError("invalid-trial-pcm")
                    pcm = self.encode(samples)
                    if type(pcm) is not bytes or len(pcm) != len(samples) * 2:
                        raise LocalSpeechError("invalid-trial-pcm")
                    total += len(pcm) // 2
                    digest.update(pcm)
                    record["peak"] = max(
                        record["peak"], max(abs(v[0]) for v in struct.iter_unpack("<h", pcm))
                    )
                    record["callbacks"].append(
                        {"ms": arrived, "encoded_ms": elapsed(), "samples": len(pcm) // 2}
                    )
                    for offset in range(0, len(pcm), PCM_FRAME_BYTES):
                        if not publish(pcm[offset : offset + PCM_FRAME_BYTES]):
                            return 0
                    return int(not retired.is_set())
                except Exception:
                    # Never allow a Python exception to propagate through a
                    # native callback. Report a fixed failure; no success ACK.
                    callback_error = "invalid-trial-callback"
                    return 0

            try:
                record["worker_started_ms"] = elapsed()
                audio = self.engine.generate(text, sid=self.speaker, speed=1.0, callback=receive)
                if retired.is_set():
                    return
                if callback_error:
                    raise LocalSpeechError(callback_error)
                record["callback_sample_total"] = total
                record["returned_samples"] = len(audio.samples)
                record["returned_sample_rate"] = audio.sample_rate
                if audio.sample_rate != SAMPLE_RATE or not total or len(audio.samples) != total:
                    raise LocalSpeechError("trial-return-callback-mismatch")
                pcm = self.encode(audio.samples)
                if len(pcm) != total * 2 or sha256(pcm).digest() != digest.digest():
                    raise LocalSpeechError("trial-return-callback-mismatch")
                record["callback_return_parity"] = True
                record["worker_complete"] = True
                publish(_DONE)
            except LocalSpeechError as error:
                record["error"] = str(error)
                publish(error)
            except Exception:
                record["error"] = "local-trial-speech-unavailable"
                publish(LocalSpeechError(record["error"]))
            finally:
                record["worker_exit_ms"] = elapsed()
                self._worker_slot.release()

        thread = Thread(target=worker, name="vance-kokoro-trial-worker", daemon=True)
        try:
            thread.start()
        except RuntimeError:
            self._worker_slot.release()
            raise LocalSpeechError("local-trial-speech-unavailable") from None
        try:
            while current():
                if elapsed() >= self.wall_seconds * 1000:
                    raise LocalSpeechError("local-trial-speech-timeout")
                try:
                    item = queue.get(timeout=0.05)
                except Empty:
                    if not thread.is_alive():
                        raise LocalSpeechError("local-trial-speech-unavailable") from None
                    continue
                if not current():
                    break
                if item is _DONE:
                    record["consumer_complete"] = True
                    return
                if isinstance(item, LocalSpeechError):
                    raise item
                record["frames"].append({"ms": elapsed(), "samples": len(item) // 2})
                yield item
            raise LocalSpeechError("stale-local-speech")
        finally:
            record["consumer_exit_ms"] = elapsed()
            record["retired"] = not record["consumer_complete"]
            retired.set()
            # Bound consumer cleanup without misrepresenting native unwind.
            # The slot remains held until worker() really exits.
            thread.join(0.1)

    def render(self, text, *, current):
        return PocketSpeech._closed_wav(b"".join(self.stream(text, current=current)))
