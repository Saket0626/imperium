"""Ephemeral, sequenced PCM/phone media for the authenticated local voice lab.

This is a local capture contract, not carrier connectivity or speaker identity.
It never records audio, authorizes work, invents missing samples or retries media.
"""

from collections import OrderedDict
import hashlib
import math
import re
import struct
import time

from .audio import PcmFrame, PhoneMulawFrames, TurnBinding


PROTOCOL = "vance-capture-v2"
HEADER = struct.Struct("!4s12sIIB")
CAPTURE_ID = re.compile(r"[a-f0-9]{24}\Z")


class CaptureError(ValueError):
    """Only fixed media failure categories, never raw audio or transcripts."""


def packet(capture, sequence, start_sample, pcm, *, final=False):
    if (
        type(capture) is not str
        or not CAPTURE_ID.fullmatch(capture)
        or type(sequence) is not int
        or not 0 <= sequence < 2**32
        or type(start_sample) is not int
        or not 0 <= start_sample < 2**32
        or type(final) is not bool
        or type(pcm) is not bytes
    ):
        raise CaptureError("capture-packet-fields")
    return HEADER.pack(b"VNC2", bytes.fromhex(capture), sequence, start_sample, int(final)) + pcm


class CaptureStream:
    def __init__(self, capture, binding: TurnBinding, format, *, clock=time.monotonic):
        if (
            type(capture) is not str
            or not CAPTURE_ID.fullmatch(capture)
            or type(format) is not str
            or format not in {"pcm16", "mulaw8"}
        ):
            raise CaptureError("capture-start-fields")
        self.capture, self.binding, self.format, self.clock = capture, binding, format, clock
        self.rate = 16000 if format == "pcm16" else 8000
        self.maximum = 3200 if format == "pcm16" else 160
        self.next_sequence = self.source_samples = self.output_samples = 0
        self.started = None
        self.decoder: PhoneMulawFrames | None = None
        self.buffer = bytearray()
        self.receipts: OrderedDict[int, tuple] = OrderedDict()
        self.final = False
        self.state = "listening"
        self.last_packet_age_ms: float | None = None
        self.failure: str | None = None
        self.counts = {"received": 0, "duplicates": 0, "stale": 0, "emitted": 0}

    def _frames(self, pcm):
        self.buffer.extend(pcm)
        result = []
        while len(self.buffer) >= 3200:
            data = bytes(self.buffer[:3200])
            del self.buffer[:3200]
            result.append(self._frame(data))
        return result

    def _frame(self, pcm):
        if self.started is None:
            raise CaptureError("capture-no-audio")
        frame = PcmFrame(self.binding, self.output_samples, self.started + self.output_samples / 16000, pcm)
        self.output_samples += frame.samples
        self.counts["emitted"] += 1
        return frame

    def offer(self, raw):
        try:
            return self._offer(raw)
        except CaptureError as error:
            self.failure = str(error)
            self.stop()
            self.state = "failed"
            raise

    def _offer(self, raw):
        if type(raw) is not bytes or len(raw) < HEADER.size:
            raise CaptureError("capture-packet-header")
        magic, capture, sequence, start, flags = HEADER.unpack(raw[: HEADER.size])
        if magic != b"VNC2" or flags not in (0, 1):
            raise CaptureError("capture-packet-header")
        if capture.hex() != self.capture or self.state != "listening":
            self.counts["stale"] += 1
            return []
        pcm = raw[HEADER.size :]
        signature = (start, len(pcm), hashlib.sha256(pcm).digest(), flags)
        if sequence < self.next_sequence:
            if sequence in self.receipts and self.receipts[sequence] != signature:
                raise CaptureError("capture-conflicting-duplicate")
            self.counts["duplicates"] += 1
            return []
        if self.final or sequence != self.next_sequence or start != self.source_samples:
            raise CaptureError("capture-media-gap")
        if not 0 < len(pcm) <= self.maximum or (self.format == "pcm16" and len(pcm) % 2):
            raise CaptureError("capture-packet-size")
        if len(pcm) != self.maximum and not flags:
            raise CaptureError("capture-unmarked-tail")
        samples = len(pcm) // 2 if self.format == "pcm16" else len(pcm)
        now = self.clock()
        if self.started is None:
            self.started = now - samples / self.rate
            if self.format == "mulaw8":
                self.decoder = PhoneMulawFrames(self.binding, self.started)
        age = now - (self.started + start / self.rate)
        self.last_packet_age_ms = age * 1000 if math.isfinite(age) else None
        if (
            self.source_samples + samples > self.rate * 180
            or self.next_sequence >= 10000
            or not -1.000001 <= age <= 1.000001
        ):
            raise CaptureError("capture-media-budget-or-stale")
        self.receipts[sequence] = signature
        if len(self.receipts) > 32:
            self.receipts.popitem(last=False)
        self.next_sequence += 1
        self.source_samples += samples
        self.counts["received"] += 1
        self.final = bool(flags)
        if self.decoder:
            frame = self.decoder.feed(pcm, source_start=start)
            return self._frames(frame.pcm if frame else b"")
        return self._frames(pcm)

    def finish(self, capture):
        if capture != self.capture or self.state != "listening":
            self.counts["stale"] += 1
            return []
        frames = []
        if self.decoder:
            frame = self.decoder.flush()
            frames.extend(self._frames(frame.pcm if frame else b""))
        if self.buffer:
            frames.append(self._frame(bytes(self.buffer)))
            self.buffer.clear()
        self.state = "finished"
        self.receipts.clear()
        return frames

    def stop(self):
        self.buffer.clear()
        self.receipts.clear()
        self.decoder = None
        if self.state not in {"failed", "finished"}:
            self.state = "cancelled"

    def snapshot(self):
        return {
            "state": self.state,
            "format": self.format,
            **self.counts,
            "source_samples": self.source_samples,
            "output_samples": self.output_samples,
            "buffered_bytes": len(self.buffer),
            "last_packet_age_ms": self.last_packet_age_ms,
            "failure": self.failure,
        }
