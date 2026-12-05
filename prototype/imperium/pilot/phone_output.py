"""Bounded serial-consumer queue for incremental local phone speech.

No provider, socket, playback, work or approval authority. A phone host may
hold one packet for pacing; it must recheck its own current generation before
sending it and independently settle actual playback evidence.
"""

from contextlib import closing
from dataclasses import dataclass, field
from queue import Empty, Full, Queue
from threading import Event, Thread

from .local_speech import LocalSpeechError


@dataclass(frozen=True)
class PhoneOutputPacket:
    generation: int
    start_sample: int
    audio: bytes = field(repr=False)


class PhoneOutputQueue:
    """At most two queued 40ms blocks, one worker, one serial consumer."""

    def __init__(self, renderer, text, *, generation):
        if type(generation) is not int or not 0 <= generation < 2**53:
            raise ValueError("invalid-phone-output-generation")
        if not callable(getattr(renderer, "phone_chunks", None)):
            raise ValueError("invalid-phone-output-renderer")
        self.generation = generation
        self._queue: Queue[PhoneOutputPacket] = Queue(maxsize=2)
        self._retired, self._finished = Event(), Event()
        self._error = False
        self._worker = Thread(
            target=self._produce, args=(renderer, text), daemon=True, name="vance-phone-output"
        )
        self._worker.start()

    def _produce(self, renderer, text):
        offset = 0
        tail = None

        def publish(data):
            nonlocal offset
            packet = PhoneOutputPacket(self.generation, offset, data)
            while not self._retired.is_set():
                try:
                    self._queue.put(packet, timeout=0.025)
                    offset += len(data)
                    return True
                except Full:
                    continue
            return False

        try:
            with closing(renderer.phone_chunks(text, current=lambda: not self._retired.is_set())) as packets:
                for data in packets:
                    if self._retired.is_set():
                        return
                    if (
                        tail is not None
                        or type(data) is not bytes
                        or not 1 <= len(data) <= 320
                        or offset + len(data) > 8_000 * 20
                    ):
                        raise LocalSpeechError("invalid-phone-output-packet")
                    if len(data) < 320:
                        # A short packet is only valid as the final tail. Do
                        # not publish it until the source closes normally.
                        tail = data
                    elif not publish(data):
                        return
            if offset == 0 and tail is None:
                raise LocalSpeechError("empty-phone-output")
            if tail is not None:
                publish(tail)
        except Exception:
            # The public status intentionally contains no renderer exception,
            # text or audio. A partial result is never reported as complete.
            self._error = not self._retired.is_set()
        finally:
            self._finished.set()

    def take(self, generation):
        """Nonblocking; removed packets are not replayed by this queue."""
        if (
            type(generation) is not int
            or generation != self.generation
            or self._retired.is_set()
            or self._finished.is_set()
            and self._error
        ):
            return None
        try:
            packet = self._queue.get_nowait()
        except Empty:
            return None
        return None if self._retired.is_set() or self._finished.is_set() and self._error else packet

    def state(self, generation):
        if type(generation) is not int or generation != self.generation or self._retired.is_set():
            return "retired"
        if self._finished.is_set() and self._error:
            return "failed"
        if not self._finished.is_set() or not self._queue.empty():
            return "pending"
        return "render-drained"

    def retire(self):
        """Bounded shutdown; False means caller must not start a replacement."""
        self._retired.set()
        self._worker.join(0.25)
        while True:
            try:
                self._queue.get_nowait()
            except Empty:
                break
        return not self._worker.is_alive()
