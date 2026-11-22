"""Carrier audio for one authorized Bandwidth call."""

from base64 import b64decode, b64encode
import hmac
import json
import re
import secrets
from threading import Lock
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .audio import PhoneMulawFrames, TurnBinding
from .bandwidth import _ACCOUNT, _json, _matches


_CALL = re.compile(r"c-[A-Za-z0-9-]{1,94}")
_STREAM = re.compile(r"s-[A-Za-z0-9-]{1,94}")
_SEQUENCE = re.compile(r"[1-9][0-9]{0,8}")
_OFFER_SECONDS = 30
_FRAME_BYTES = 1600
_BURST_BYTES = 8000
_STREAM_NAME = "vance-owner"
MEDIA_PATH = "/voice/bandwidth/media/"
_INBOUND_TRACKS = tuple(
    [{"name": "inbound", "mediaFormat": {"encoding": encoding, "sampleRate": 8000}}]
    for encoding in ("PCMU", "audio/PCMU")
)


class BandwidthMediaError(ValueError):
    """Fixed diagnostic codes for the carrier boundary."""


class BandwidthMediaOffer:
    """A single-use authenticated WebSocket destination."""

    def __init__(
        self,
        origin,
        account_id,
        call_id,
        *,
        authorized,
        clock=time.monotonic,
        stream_status=None,
        keypad=None,
    ):
        route = urlsplit(origin)
        if (
            route.scheme != "wss"
            or not route.hostname
            or route.username is not None
            or route.password is not None
            or route.query
            or route.fragment
            or route.path not in {"", "/"}
            or not _matches(_ACCOUNT, account_id)
            or not _matches(_CALL, call_id)
            or not callable(authorized)
            or not callable(clock)
        ):
            raise ValueError("invalid-bandwidth-media-offer")
        offer_id = secrets.token_hex(16)
        self.path = MEDIA_PATH + offer_id
        self.url = origin.rstrip("/") + self.path
        self._stream_status = stream_status(offer_id) if stream_status is not None else {}
        self._keypad = keypad(offer_id) if keypad is not None else None
        self.account_id, self.call_id = account_id, call_id
        self._authorized, self.clock = authorized, clock
        self._username, self._password = "vance-stream", secrets.token_hex(24)
        self._authorization = b64encode(f"{self._username}:{self._password}".encode("ascii")).decode("ascii")
        self._deadline = clock() + _OFFER_SECONDS
        self._claimed = False
        self._lock = Lock()

    def live(self):
        try:
            return self._authorized() is True
        except Exception:
            return False

    def _available(self):
        return not self._claimed and not self.expired() and self.live()

    def expired(self):
        return self.clock() >= self._deadline

    def bxml(self, *, wait_if_claimed=False):
        with self._lock:
            if not (self._available() or wait_if_claimed and self._claimed and self.live()):
                raise BandwidthMediaError("bandwidth-media-offer-unavailable")
            root = ET.Element("Response")
            if not self._claimed:
                if self._keypad is not None:
                    ET.SubElement(root, "StartGather", **self._keypad)
                ET.SubElement(
                    root,
                    "StartStream",
                    name=_STREAM_NAME,
                    mode="bidirectional",
                    tracks="inbound",
                    destination=self.url,
                    destinationUsername=self._username,
                    destinationPassword=self._password,
                    **self._stream_status,
                )
            ET.SubElement(root, "StopStream", name=_STREAM_NAME, wait="true")
            ET.SubElement(root, "Hangup")
            return ET.tostring(root, encoding="unicode")

    def open(self, path, authorization, send, *, transport_open=None):
        if (
            path != self.path
            or not callable(send)
            or (transport_open is not None and not callable(transport_open))
            or type(authorization) is not str
            or len(authorization) > 128
        ):
            raise BandwidthMediaError("bandwidth-media-upgrade-refused")
        scheme, _, value = authorization.partition(" ")
        if (
            scheme.lower() != "basic"
            or not value.isascii()
            or not hmac.compare_digest(value, self._authorization)
        ):
            raise BandwidthMediaError("bandwidth-media-upgrade-refused")
        with self._lock:
            if not self._available():
                raise BandwidthMediaError("bandwidth-media-offer-unavailable")
            self._claimed = True
        return BandwidthMediaStream(self, send, transport_open=transport_open)


class BandwidthMediaStream:
    """Use from a serial socket owner. Local pacing represents submitted audio."""

    def __init__(self, offer, send, *, transport_open=None):
        self._offer, self._sender = offer, send
        self._transport_open = transport_open
        self._stream_id = None
        self._frames: PhoneMulawFrames | None = None
        self._source_samples = self._sequence = 0
        self._submitted_until = 0
        self.closed = False
        self.generation = 0

    def close(self):
        self.closed = True
        self._frames = None

    def active(self):
        return self._stream_id is not None and self._live()

    def _live(self):
        return (
            not self.closed
            and (self._transport_open is None or self._transport_open())
            and self._offer.live()
        )

    @property
    def stream_id(self):
        return self._stream_id

    def require_live(self):
        if not self._live():
            self.retire()
            raise BandwidthMediaError("bandwidth-media-session-unavailable")

    def retire(self):
        """Discard submitted audio on this socket and close admission."""
        if (
            not self.closed
            and self.audio_since_clear
            and (self._transport_open is None or self._transport_open())
        ):
            self._submitted_until = 0
            try:
                self._send({"eventType": "clear"})
            except BandwidthMediaError:
                pass  # The socket can close between checking it and sending the clear.
        self.close()

    def _metadata(self, event):
        meta = event.get("metadata")
        if (
            type(meta) is not dict
            or meta.get("accountId") != self._offer.account_id
            or meta.get("callId") != self._offer.call_id
            or meta.get("streamName") != _STREAM_NAME
            or not _matches(_STREAM, meta.get("streamId"))
        ):
            raise BandwidthMediaError("bandwidth-media-wrong-stream")
        if meta.get("tracks") not in _INBOUND_TRACKS:
            raise BandwidthMediaError("bandwidth-media-invalid-track")
        return meta["streamId"]

    def receive(self, raw):
        self.require_live()
        try:
            if type(raw) is not str or len(raw) > 4096:
                raise BandwidthMediaError("bandwidth-media-invalid-frame")
            event = _json(raw.encode("utf-8"))
            if type(event) is not dict:
                raise BandwidthMediaError("bandwidth-media-invalid-frame")
            kind = event.get("eventType")
            if self._stream_id is None:
                if kind != "start" or self._offer.clock() >= self._offer._deadline:
                    raise BandwidthMediaError("bandwidth-media-start-refused")
                self._stream_id = self._metadata(event)
                binding = TurnBinding(self._stream_id, "owner-route", self._stream_id, 0)
                self._frames = PhoneMulawFrames(binding, self._offer.clock())
                return None
            if kind == "stop":
                if self._metadata(event) != self._stream_id:
                    raise BandwidthMediaError("bandwidth-media-wrong-stream")
                assert self._frames is not None
                tail = self._frames.flush()
                self.close()
                return tail
            if kind != "media" or event.get("track") != "inbound":
                raise BandwidthMediaError("bandwidth-media-invalid-event")
            sequence = event.get("sequenceNumber")
            if (
                type(sequence) is not str
                or _SEQUENCE.fullmatch(sequence) is None
                or int(sequence) != self._sequence + 1
            ):
                raise BandwidthMediaError("bandwidth-media-sequence-gap")
            payload = b64decode(event["payload"], validate=True)
            if not 1 <= len(payload) <= _FRAME_BYTES:
                raise BandwidthMediaError("bandwidth-media-invalid-payload")
            assert self._frames is not None
            frame = self._frames.feed(payload, source_start=self._source_samples)
            self._sequence += 1
            self._source_samples += len(payload)
            return frame
        except BandwidthMediaError:
            self.close()
            raise
        except (KeyError, TypeError, ValueError, RecursionError):
            self.close()
            raise BandwidthMediaError("bandwidth-media-invalid-frame") from None

    def _send(self, event):
        if self._stream_id is None:
            raise BandwidthMediaError("bandwidth-media-not-started")
        try:
            self._sender(json.dumps(event, separators=(",", ":")))
        except Exception:
            self.close()
            raise BandwidthMediaError("bandwidth-media-transport-failed") from None

    def play(self, generation, mulaw):
        """Submit a chunk within the local pacing budget and return its submission state."""
        self.require_live()
        if type(generation) is not int or generation != self.generation:
            return False
        if (
            type(mulaw) is not bytes
            or not 1 <= len(mulaw) <= _FRAME_BYTES
            or (mulaw.startswith(b"RIFF") and mulaw[8:12] == b"WAVE")
        ):
            raise BandwidthMediaError("bandwidth-media-invalid-playback")
        now = int(self._offer.clock() * 8000)
        until = max(now, self._submitted_until) + len(mulaw)
        if until > now + _BURST_BYTES:
            return False
        self._send(
            {
                "eventType": "playAudio",
                "media": {
                    "contentType": "audio/pcmu",
                    "payload": b64encode(mulaw).decode("ascii"),
                },
            }
        )
        self._submitted_until = until
        return True

    def interrupt(self):
        self.require_live()
        self.generation += 1
        sent_audio = self.audio_since_clear
        self._submitted_until = 0
        if sent_audio:
            self._send({"eventType": "clear"})
        return self.generation

    @property
    def audio_since_clear(self):
        """Track submissions since the last clear, even after the local pacing estimate."""
        return bool(self._submitted_until)

    @property
    def estimated_playback_end(self):
        """Local sample-clock estimate of pending audio, without carrier playback evidence."""
        return self._submitted_until / 8000
