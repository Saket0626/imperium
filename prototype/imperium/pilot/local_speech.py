"""Exact-text narration using a configured, local Pocket TTS sidecar.

This module has no access to accounts, tools, approvals, or provider results.
The caller owns authority and supplies the exact text selected for presentation.
"""

from contextlib import closing
from http.client import HTTPConnection, HTTPException
from io import BytesIO
from queue import Empty, Full, Queue
from contextlib import suppress
import socket
import struct
import threading
import time
from urllib.parse import urlencode
import wave

from .pocket_voice_catalog import StockVoiceBank

SAMPLE_RATE = 24000
MAX_SECONDS = 20
MAX_TEXT = 180
PCM_FRAME_BYTES = 4096
RETIRED_READER_GRACE = 0.15
STREAM_PROTOCOL = "vance-local-pcm-v1"
STOCK_PREVIEW_TEXT = "Good morning. I'm Vance. We can get some work done, or just take a moment to talk."


class LocalSpeechError(RuntimeError):
    pass


class PocketSpeech:
    """One bounded, non-generative-text request to a loopback speech renderer."""

    def __init__(
        self, port: int, *, stock_bank: StockVoiceBank | None = None, cache_stock_previews: bool = False
    ):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("invalid-local-speech-port")
        self.port = port
        self._reader_slot = threading.Lock()
        self._reader_state_lock = threading.Lock()
        self._reader_state: tuple[threading.Event, threading.Event] | None = None
        self._stock_bank = stock_bank
        self._stock_voice = "pocket-george"
        self._selection_lock = threading.Lock()
        # Only the fixed public comparison phrase, never conversation PCM.
        # The renderer/asset-bank lifetime bounds these few in-memory clips.
        self._cache_stock_previews = cache_stock_previews is True
        self._preview_bytes: dict[str, bytes] = {}
        self._preview_lock = threading.Lock()

    @property
    def stock_voices(self):
        return self._stock_bank.available if self._stock_bank is not None else ()

    @property
    def stock_voice(self):
        with self._selection_lock:
            return self._stock_voice

    def select_stock_voice(self, voice_id: str):
        if voice_id not in self.stock_voices:
            raise LocalSpeechError("stock-voice-unavailable")
        with self._selection_lock:
            self._stock_voice = voice_id

    def _reserve_reader(self, current):
        """Wait briefly for known retired reader cleanup, never a live render."""
        cancelled, done = threading.Event(), threading.Event()
        deadline = time.monotonic() + RETIRED_READER_GRACE
        waited = False
        while current():
            if waited and time.monotonic() >= deadline:
                raise LocalSpeechError("local-speech-busy")
            with self._reader_state_lock:
                if self._reader_slot.acquire(blocking=False):
                    self._reader_state = (cancelled, done)
                    return cancelled, done
                prior = self._reader_state
                if prior is None or not prior[0].is_set():
                    raise LocalSpeechError("local-speech-busy")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LocalSpeechError("local-speech-busy")
            # The old consumer has already stopped. Await only its reader
            # exit; do not queue or dispatch another active native request.
            waited = True
            prior[1].wait(min(0.025, remaining))
        raise LocalSpeechError("stale-local-speech")

    def _release_reader(self, done):
        with self._reader_state_lock:
            self._reader_state = None
            self._reader_slot.release()
            done.set()

    def stream(self, text: str, *, current, _preview_voice=None):
        """Yield bounded, aligned PCM without buffering a complete utterance.

        A retired session or media socket stops the media queue immediately.
        The underlying read is shut down best-effort (even when Windows has
        detached the response socket); a single reader slot prevents old
        stalled reads from accumulating or overlapping new local renders.
        """
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise LocalSpeechError("invalid-local-speech-text")
        if not current():
            raise LocalSpeechError("stale-local-speech")
        if _preview_voice is not None and _preview_voice not in self.stock_voices:
            raise LocalSpeechError("stock-voice-unavailable")
        # Bind each render to exactly the selected local stock identity. A new
        # preference cannot modify already-running synthesis or its PCM frames.
        with self._selection_lock:
            voice_id = self._stock_voice if _preview_voice is None else _preview_voice
        cancelled, done = self._reserve_reader(current)
        # A newer turn can retire this request during the bounded handoff.
        try:
            still_current = current()
        except BaseException:
            self._release_reader(done)
            raise
        if not still_current:
            self._release_reader(done)
            raise LocalSpeechError("stale-local-speech")
        queue: Queue[bytes | LocalSpeechError | None] = Queue(maxsize=2)

        def publish(item):
            while not cancelled.is_set():
                try:
                    queue.put(item, timeout=0.05)
                    return
                except Full:
                    continue

        def read_pcm():
            try:
                with closing(
                    self._read_pcm(text, voice_id=voice_id, current=lambda: not cancelled.is_set())
                ) as chunks:
                    for chunk in chunks:
                        publish(chunk)
                        if cancelled.is_set():
                            return
                publish(None)
            except LocalSpeechError as error:
                publish(error)
            finally:
                self._release_reader(done)

        reader = threading.Thread(target=read_pcm, name="vance-local-pcm-reader", daemon=True)
        try:
            reader.start()
        except RuntimeError:
            self._release_reader(done)
            raise LocalSpeechError("local-speech-unavailable") from None
        try:
            while current():
                try:
                    item = queue.get(timeout=0.05)
                except Empty:
                    if not reader.is_alive():
                        raise LocalSpeechError("local-speech-unavailable") from None
                    continue
                if not current():
                    break
                if isinstance(item, LocalSpeechError):
                    raise item
                if item is None:
                    return
                yield item
            raise LocalSpeechError("stale-local-speech")
        finally:
            cancelled.set()
            reader.join(0.1)

    def _read_pcm(self, text, *, voice_id, current):
        fields = {"text": text}
        if voice_id != "pocket-george":
            if self._stock_bank is None:
                raise LocalSpeechError("stock-voice-unavailable")
            try:
                fields["voice_url"] = self._stock_bank.url_for(voice_id)
            except ValueError:
                raise LocalSpeechError("stock-voice-unavailable") from None
        form = urlencode(fields).encode("ascii")
        finished = threading.Event()
        monitor = None
        transport = None
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=8)) as connection:
                connection.connect()
                # HTTPConnection may detach/close its original socket when
                # a response is connection-close framed. Hold a separate
                # reference so cancellation can still wake response.read1.
                transport = connection.sock.dup() if connection.sock is not None else None

                def cancel_stale():
                    while not finished.wait(0.05):
                        if not current():
                            if transport is not None:
                                with suppress(OSError):
                                    transport.shutdown(socket.SHUT_RDWR)
                            return

                monitor = threading.Thread(target=cancel_stale, name="vance-local-pcm-stop", daemon=True)
                monitor.start()
                if not current():
                    raise LocalSpeechError("stale-local-speech")
                connection.request(
                    "POST", "/tts", form, {"Content-Type": "application/x-www-form-urlencoded"}
                )
                with connection.getresponse() as response:
                    if response.status != 200 or response.getheader("Content-Type") != "audio/wav":
                        raise LocalSpeechError("local-speech-unavailable")
                    header = response.read(44)
                    if (
                        len(header) != 44
                        or header[:4] != b"RIFF"
                        or header[8:20] != b"WAVEfmt \x10\x00\x00\x00"
                        or header[20:24] != b"\x01\x00\x01\x00"
                        or struct.unpack_from("<I", header, 24)[0] != SAMPLE_RATE
                        or struct.unpack_from("<I", header, 28)[0] != SAMPLE_RATE * 2
                        or header[32:40] != b"\x02\x00\x10\x00data"
                    ):
                        raise LocalSpeechError("invalid-local-speech-format")
                    declared = struct.unpack_from("<I", header, 40)[0]
                    # Pocket may use placeholder WAV lengths. Chunked HTTP's
                    # terminating chunk (or a complete Content-Length) is a
                    # reliable transport boundary; bare connection-close is
                    # not, unless the WAV declares an exact bounded size.
                    exact_wav = (
                        0 < declared <= SAMPLE_RATE * 2 * MAX_SECONDS
                        and declared % 2 == 0
                        and struct.unpack_from("<I", header, 4)[0] == declared + 36
                    )
                    framed = response.chunked or response.length is not None
                    if not framed and not exact_wav:
                        raise LocalSpeechError("unframed-local-speech")
                    total, carry = 0, b""
                    while True:
                        if not current():
                            raise LocalSpeechError("stale-local-speech")
                        data = response.read1(PCM_FRAME_BYTES - len(carry))
                        if not data:
                            break
                        total += len(data)
                        if total > SAMPLE_RATE * 2 * MAX_SECONDS:
                            raise LocalSpeechError("local-speech-too-long")
                        data = carry + data
                        aligned = len(data) // 2 * 2
                        carry = data[aligned:]
                        if aligned:
                            if not current():
                                raise LocalSpeechError("stale-local-speech")
                            yield data[:aligned]
                    if (
                        not current()
                        or not total
                        or carry
                        or (exact_wav and total != declared)
                        or (response.length is not None and response.length != 0)
                    ):
                        raise LocalSpeechError("incomplete-local-speech")
        except (OSError, ValueError, HTTPException) as error:
            raise LocalSpeechError("local-speech-unavailable") from error
        finally:
            finished.set()
            if monitor is not None:
                monitor.join(0.2)
            if transport is not None:
                transport.close()

    def phone_chunks(self, text: str, *, current):
        """Experimental local phone-format stream; no carrier or playback authority.

        Each yielded block is at most 40ms of 8 kHz mu-law. The final block
        may be shorter. A caller still needs generation/transport fences
        and explicit playback evidence; this method does not establish them.
        """
        from .audio import Pcm24kToMulaw

        converter = Pcm24kToMulaw()
        pending = bytearray()
        with closing(self.stream(text, current=current)) as frames:
            for pcm in frames:
                if not current():
                    raise LocalSpeechError("stale-local-speech")
                pending.extend(converter.feed(pcm, source_start=converter.source_samples))
                while len(pending) >= 320:
                    if not current():
                        raise LocalSpeechError("stale-local-speech")
                    packet = bytes(pending[:320])
                    del pending[:320]
                    yield packet
            converter.finish()
            if not current():
                raise LocalSpeechError("stale-local-speech")
            if pending:
                yield bytes(pending)

    def render(self, text: str, *, current) -> bytes:
        return self._closed_wav(b"".join(self.stream(text, current=current)))

    def preview(self, voice_id: str, *, current) -> bytes:
        """Render a fixed reference without changing a saved voice or chat."""
        if not current():
            raise LocalSpeechError("stale-local-speech")
        if voice_id not in self.stock_voices:
            raise LocalSpeechError("stock-voice-unavailable")
        if self._cache_stock_previews:
            with self._preview_lock:
                cached = self._preview_bytes.get(voice_id)
            if cached is not None:
                # Do not present a stored reference as evidence of a current
                # running renderer when the owned local sidecar has failed.
                self._preview_health(current)
                return cached
        audio = self._closed_wav(
            b"".join(self.stream(STOCK_PREVIEW_TEXT, current=current, _preview_voice=voice_id))
        )
        if not current():
            raise LocalSpeechError("stale-local-speech")
        if self._cache_stock_previews and 44 < len(audio) <= 44 + SAMPLE_RATE * MAX_SECONDS * 2:
            with self._preview_lock:
                # Only publish completed current public reference bytes. The
                # existing speech-slot gate serializes actual preview users.
                if current() and voice_id in self.stock_voices:
                    self._preview_bytes[voice_id] = audio
        return audio

    def _preview_health(self, current):
        if not current():
            raise LocalSpeechError("stale-local-speech")
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=0.5)) as connection:
                connection.request("GET", "/health")
                with connection.getresponse() as response:
                    if response.status != 200:
                        raise LocalSpeechError("local-speech-unavailable")
        except (OSError, HTTPException) as error:
            raise LocalSpeechError("local-speech-unavailable") from error
        if not current():
            raise LocalSpeechError("stale-local-speech")

    @staticmethod
    def _closed_wav(pcm: bytes) -> bytes:
        # Pocket streams with placeholder WAV lengths. Return a closed, valid
        # container rather than trusting those header fields in the browser.
        result = BytesIO()
        with wave.open(result, "wb") as output:
            output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            output.writeframes(pcm)
        return result.getvalue()
