"""Bidirectional Twilio audio for one explicitly authorized call.

The host provides the live owner-session check, serial socket I/O and speech
pipeline. This boundary preserves PCM positions and playback evidence.
"""

from __future__ import annotations

from base64 import b64decode, b64encode
from collections import deque
from dataclasses import dataclass
import hmac
import json
import re
import secrets
from threading import Lock
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .audio import PhoneMulawFrames, PcmFrame, TurnBinding


_ACCOUNT = re.compile(r"AC[0-9a-fA-F]{32}")
_CALL = re.compile(r"CA[0-9a-fA-F]{32}")
_STREAM = re.compile(r"MZ[0-9a-fA-F]{32}")
_SIGNATURE = re.compile(r"[A-Za-z0-9+/=]{1,128}")
_MARK = re.compile(r"[a-f0-9]{32}")
_NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,8})")
_FRAME_BYTES = 1600
_PLAYBACK_BYTES = 8000
_PENDING_MARKS = 8
_OFFER_SECONDS = 30
_FORMAT = {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1}


class MediaError(ValueError):
    """Fixed boundary error codes suitable for a private operational counter."""


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _integer(value):
    if not _matches(_NUMBER, value):
        raise MediaError("media-invalid-number")
    return int(value)


@dataclass(frozen=True)
class PlayedPrefix:
    generation: int
    characters: int


@dataclass
class _Mark:
    name: str
    characters: int
    audio_bytes: int
    returned: bool = False


class MediaOffer:
    """A short-lived, single-use stream offer for a PIN-authenticated owner call."""

    def __init__(self, url, account_sid, call_sid, *, authorized, validate, clock=time.monotonic):
        route = urlsplit(url)
        if (
            route.scheme != "wss"
            or not route.hostname
            or route.username is not None
            or route.password is not None
            or route.query
            or route.fragment
            or route.path in {"", "/"}
            or not _matches(_ACCOUNT, account_sid)
            or not _matches(_CALL, call_sid)
            or not all(callable(fn) for fn in (authorized, validate, clock))
        ):
            raise ValueError("invalid-media-offer")
        self.url, self.path = url, route.path
        self.account_sid, self.call_sid = account_sid, call_sid
        self.authorized, self.validate, self.clock = authorized, validate, clock
        self._ticket = secrets.token_hex(24)
        self._expires = clock() + _OFFER_SECONDS
        self._claimed = False
        self._lock = Lock()

    def _available(self):
        return not self._claimed and self.clock() < self._expires and self._authorized()

    def _authorized(self):
        try:
            return self.authorized() is True
        except Exception:
            return False

    def twiml(self):
        with self._lock:
            if not self._available():
                raise MediaError("media-offer-unavailable")
            root = ET.Element("Response")
            stream = ET.SubElement(ET.SubElement(root, "Connect"), "Stream", url=self.url)
            ET.SubElement(stream, "Parameter", name="vance-ticket", value=self._ticket)
            ET.SubElement(root, "Hangup")
            return ET.tostring(root, encoding="unicode")

    def open(self, path, signature, send):
        """Validate an upgrade against the configured URL, before accepting any frame."""
        if (
            path != self.path
            or not _matches(_SIGNATURE, signature)
            or not callable(send)
            or not (
                self.validate(self.url, {}, signature) is True
                or self.validate(self.url.rstrip("/") + "/", {}, signature) is True
            )
        ):
            raise MediaError("media-upgrade-refused")
        with self._lock:
            if not self._available():
                raise MediaError("media-offer-unavailable")
        return MediaStream(self, send)

    def _claim(self, ticket):
        with self._lock:
            if (
                type(ticket) is not str
                or not re.fullmatch(r"[a-f0-9]{48}", ticket)
                or not hmac.compare_digest(ticket, self._ticket)
                or not self._available()
            ):
                raise MediaError("media-start-refused")
            self._claimed = True


class MediaStream:
    """Receive and send one stream from a single socket owner.

    Playback receives only synthesized audio tied to an exact prefix. Unplayed
    data never reaches conversation history through this transport.
    """

    def __init__(self, offer, send):
        self._offer, self._sender = offer, send
        self._stream: str | None = None
        self._frames: PhoneMulawFrames | None = None
        self._connected = False
        self.closed = False
        self.generation = 0
        self._sequence = self._chunk = self._offset = 0
        self._first_timestamp: int | None = None
        self._marks: deque[_Mark] = deque()
        self._buffer_bytes = self._last_prefix = 0

    def close(self):
        self.closed = True
        self._frames = None
        self._marks.clear()
        self._buffer_bytes = 0

    def _require_live(self):
        if self.closed or not self._offer._authorized():
            self.close()
            raise MediaError("media-session-unavailable")

    def _send(self, event, **data):
        try:
            self._sender(
                json.dumps({"event": event, "streamSid": self._stream, **data}, separators=(",", ":"))
            )
        except Exception:
            self.close()
            raise MediaError("media-transport-failed") from None

    def receive(self, raw) -> PcmFrame | PlayedPrefix | None:
        self._require_live()
        try:
            if type(raw) is not str or len(raw) > 4096:
                raise MediaError("media-invalid-frame")
            frame = json.loads(raw)
            if type(frame) is not dict:
                raise MediaError("media-invalid-frame")
            if not self._connected:
                if frame != {"event": "connected", "protocol": "Call", "version": "1.0.0"}:
                    raise MediaError("media-invalid-connection")
                self._connected = True
                return None
            sequence = _integer(frame.get("sequenceNumber"))
            if sequence != self._sequence + 1:
                raise MediaError("media-sequence-gap")
            self._sequence = sequence
            if self._stream is None:
                self._start(frame)
                return None
            if frame.get("streamSid") != self._stream:
                raise MediaError("media-wrong-stream")
            return self._dispatch(frame)
        except MediaError:
            self.close()
            raise
        except (KeyError, TypeError, ValueError, RecursionError):
            self.close()
            raise MediaError("media-invalid-frame") from None

    def _start(self, frame):
        start = frame.get("start")
        stream = frame.get("streamSid")
        if (
            frame.get("event") != "start"
            or type(start) is not dict
            or not _matches(_STREAM, stream)
            or start.get("streamSid") != stream
            or start.get("callSid") != self._offer.call_sid
            or start.get("accountSid") != self._offer.account_sid
            or start.get("tracks") != ["inbound"]
            or start.get("mediaFormat") != _FORMAT
            or type(start.get("customParameters")) is not dict
        ):
            raise MediaError("media-start-refused")
        self._offer._claim(start["customParameters"].get("vance-ticket"))
        self._stream = stream
        # This binding describes the continuous carrier input. The speech host
        # assigns separate utterance generations after turn detection.
        self._frames = PhoneMulawFrames(TurnBinding(stream, "owner-route", stream, 0), self._offer.clock())

    def _dispatch(self, frame):
        event = frame.get("event")
        if event not in ("media", "mark", "dtmf", "stop") or type(data := frame.get(event)) is not dict:
            raise MediaError("media-invalid-event")
        if event == "media":
            return self._inbound(data)
        if event == "mark":
            return self._played(data.get("name"))
        if event == "dtmf":
            if data.get("track") != "inbound" or data.get("digit") not in tuple("0123456789*#"):
                raise MediaError("media-invalid-dtmf")
            return None
        if (data.get("accountSid"), data.get("callSid")) != (self._offer.account_sid, self._offer.call_sid):
            raise MediaError("media-wrong-call")
        self.close()
        return None

    def _inbound(self, media):
        chunk, timestamp = _integer(media.get("chunk")), _integer(media.get("timestamp"))
        pcm = b64decode(media["payload"], validate=True)
        if media.get("track") != "inbound" or not 8 <= len(pcm) <= _FRAME_BYTES or len(pcm) % 8:
            raise MediaError("media-invalid-payload")
        start = timestamp if self._first_timestamp is None else self._first_timestamp
        if chunk != self._chunk + 1 or (timestamp - start) * 8 != self._offset:
            raise MediaError("media-audio-gap")
        assert self._frames is not None
        frame = self._frames.feed(pcm, source_start=self._offset)
        self._first_timestamp = start
        self._chunk, self._offset = chunk, self._offset + len(pcm)
        return frame

    def play(self, generation, characters, mulaw):
        self._require_live()
        if self._stream is None:
            raise MediaError("media-not-started")
        if type(generation) is not int or generation != self.generation:
            return False
        if (
            type(characters) is not int
            or not self._last_prefix < characters <= 3000
            or type(mulaw) is not bytes
            or not 1 <= len(mulaw) <= _PLAYBACK_BYTES
            or (mulaw.startswith(b"RIFF") and mulaw[8:12] == b"WAVE")
        ):
            raise MediaError("media-invalid-playback")
        if len(self._marks) >= _PENDING_MARKS or self._buffer_bytes + len(mulaw) > _PLAYBACK_BYTES:
            return False
        mark = _Mark(secrets.token_hex(16), characters, len(mulaw))
        self._marks.append(mark)
        self._buffer_bytes += mark.audio_bytes
        self._last_prefix = characters
        self._send("media", media={"payload": b64encode(mulaw).decode("ascii")})
        self._send("mark", mark={"name": mark.name})
        return True

    def interrupt(self):
        """Retire queued marks before sending clear. Returned old marks are discarded."""
        self._require_live()
        had_audio = bool(self._marks)
        self._marks.clear()
        self._buffer_bytes = self._last_prefix = 0
        self.generation += 1
        if had_audio:
            self._send("clear")
        return self.generation

    def _played(self, name):
        if not _matches(_MARK, name):
            raise MediaError("media-invalid-mark")
        for mark in self._marks:
            if mark.name == name:
                mark.returned = True
                break
        prefix = None
        while self._marks and self._marks[0].returned:
            first = self._marks.popleft()
            self._buffer_bytes -= first.audio_bytes
            prefix = PlayedPrefix(self.generation, first.characters)
        return prefix
