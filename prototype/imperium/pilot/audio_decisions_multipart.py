"""Synthetic-only Audio Decisions wire rehearsal. Never a live provider client.

Only canonical in-memory WAV bytes bound to an exact approved synthetic clip
are accepted; the injected transport can reach numeric IPv4 loopback only.
No provider key, hostname, filesystem input, retry, or durable output.
"""

from array import array
from dataclasses import dataclass, field
from hashlib import sha256
import http.client
import math
import re
import secrets
import struct
import sys
import threading
import time

from . import audio_decisions as decision

PRODUCT = "audio_decisions"
PATH = "/v0/decisions/file"
SAMPLE_RATE = 16000
MAX_BODY = 25_000_000
MAX_WAV = 44 + 120 * SAMPLE_RATE * 2
MAX_RESPONSE = 32768
MAX_CLIPS = 64
# A local conservative PCM sanity floor, not a speech, emotion or quality detector.
MIN_RMS = 32


@dataclass(frozen=True)
class FixtureAdmission:
    """Separate explicit synthetic decisions permissions; never live entitlement."""

    clip: decision.FixtureClip = field(repr=False)
    product: str = PRODUCT
    fixture_entitled: bool = False
    clip_consent: bool = False
    zero_cost_verified: bool = False
    ephemeral_retention: bool = False
    spend_cap_cents: int = 0

    def admits(self, clip):
        return (
            type(clip) is decision.FixtureClip
            and type(self.clip) is decision.FixtureClip
            and self.clip == clip
            and type(self.product) is str
            and self.product == PRODUCT
            and self.fixture_entitled is True
            and self.clip_consent is True
            and self.zero_cost_verified is True
            and self.ephemeral_retention is True
            and type(self.spend_cap_cents) is int
            and self.spend_cap_cents == 0
        )


def validated_samples(clip, wav):
    """Validate exact immutable PCM frame count and bytes without format conversion.

    The clip descriptor carries whole milliseconds; round exact frame duration
    upward by <1ms without changing a byte. Actual start/sample alignment is
    retained (16000 frames per second); accept only exact mono PCM RIFF layout.
    """
    try:
        if (
            type(clip) is not decision.FixtureClip
            or type(wav) is not bytes
            or not 44 + 5 * SAMPLE_RATE * 2 <= len(wav) <= MAX_WAV
            or len(wav) % 2
            or sha256(wav).hexdigest() != clip.clip_sha256
        ):
            raise ValueError()
        (
            riff,
            riff_size,
            form,
            fmt,
            fmt_size,
            encoding,
            channels,
            rate,
            byte_rate,
            alignment,
            bits,
            data,
            size,
        ) = struct.unpack_from("<4sI4s4sIHHIIHH4sI", wav)
        if (
            (riff, form, fmt, fmt_size, encoding, channels, rate, byte_rate, alignment, bits, data)
            != (b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, b"data")
            or riff_size != len(wav) - 8
            or size != len(wav) - 44
        ):
            raise ValueError()
        samples = size // 2
        if (samples * 1000 + SAMPLE_RATE - 1) // SAMPLE_RATE != clip.duration_ms:
            raise ValueError()
        signed = array("h")
        signed.frombytes(wav[44:])
        if sys.byteorder != "little":
            signed.byteswap()
        if len(signed) != samples or math.sqrt(sum(int(x) * x for x in signed) / samples) < MIN_RMS:
            raise ValueError()
        return samples
    except (ValueError, TypeError, struct.error, OverflowError):
        raise decision.DecisionUnavailable("decision-fixture-wav-invalid") from None


@dataclass(frozen=True)
class _Prepared:
    clip: decision.FixtureClip = field(repr=False)
    content_type: str
    body: bytes = field(repr=False)
    samples: int


def _parts(boundary):
    marker = b"--" + boundary.encode("ascii")
    front = b"".join(
        (
            marker,
            b'\r\nContent-Disposition: form-data; name="request"\r\n',
            b"Content-Type: application/json\r\n\r\n",
            decision.request_bytes(),
            b"\r\n",
            marker,
            b'\r\nContent-Disposition: form-data; name="file"; filename="fixture.wav"\r\n',
            b"Content-Type: audio/wav\r\n\r\n",
        )
    )
    return marker, front, b"\r\n" + marker + b"--\r\n"


def prepare(clip, wav, admission):
    """Build the closed ordered multipart envelope in memory, never a request URL."""
    if type(admission) is not FixtureAdmission or not admission.admits(clip):
        raise decision.DecisionUnavailable("decision-fixture-admission-unavailable")
    samples = validated_samples(clip, wav)
    boundary = "vance-fixture-" + secrets.token_hex(16)
    marker, front, tail = _parts(boundary)
    # Do not interpret audio bytes as MIME delimiters. No silent retry.
    if marker in decision.request_bytes() or marker in wav:
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")
    body = front + wav + tail
    if len(body) > MAX_BODY:
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")
    return _Prepared(clip, "multipart/form-data; boundary=" + boundary, body, samples)


def _validate_prepared(prepared):
    if (
        type(prepared) is not _Prepared
        or type(prepared.body) is not bytes
        or type(prepared.content_type) is not str
        or not 0 < len(prepared.body) <= MAX_BODY
        or type(prepared.samples) is not int
    ):
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")
    match = re.fullmatch(r"multipart/form-data; boundary=(vance-fixture-[a-f0-9]{32})", prepared.content_type)
    if not match:
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")
    marker, front, tail = _parts(match[1])
    if not prepared.body.startswith(front) or not prepared.body.endswith(tail):
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")
    wav = prepared.body[len(front) : -len(tail)]
    if (
        marker in wav
        or marker in decision.request_bytes()
        or validated_samples(prepared.clip, wav) != prepared.samples
    ):
        raise decision.DecisionUnavailable("decision-fixture-multipart-invalid")


class FixtureLoopbackTransport:
    """Bounded injected fixture transport; cannot reach a provider or use a credential."""

    def __init__(self, port):
        if type(port) is not int or not 1 <= port <= 65535:
            raise decision.DecisionUnavailable("decision-fixture-loopback-required")
        self._port = port
        self._lock = threading.Lock()
        self._used = set()
        self.calls = 0

    def submit(self, prepared, permit, admission, *, clock=time.monotonic):
        _validate_prepared(prepared)
        if type(admission) is not FixtureAdmission or not admission.admits(prepared.clip):
            raise decision.DecisionUnavailable("decision-fixture-admission-unavailable")
        if (
            type(permit) is not decision.FixturePermit
            or not callable(clock)
            or not permit.current(prepared.clip, clock())
        ):
            raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
        with self._lock:
            # Claim before I/O; ambiguous fixture response never silently retries.
            identity = (prepared.clip.bundle_id, prepared.clip.clip_id)
            if identity in self._used or len(self._used) >= MAX_CLIPS:
                raise decision.DecisionUnavailable("decision-fixture-unavailable")
            self._used.add(identity)
            self.calls += 1
        connection = http.client.HTTPConnection("127.0.0.1", self._port, timeout=3)
        try:
            if not permit.current(prepared.clip, clock()):
                raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
            connection.set_debuglevel(0)
            connection.request(
                "POST",
                PATH,
                body=prepared.body,
                headers={
                    "Content-Type": prepared.content_type,
                    "Content-Length": str(len(prepared.body)),
                    "Accept": "application/json",
                    "Connection": "close",
                    # Test-only marker checks the documented header position.
                    # This fixed string is NOT a credential; no key is loaded.
                    "X-Hume-Api-Key": "fixture-only-not-a-provider-key",
                },
            )
            with connection.getresponse() as reply:
                # http.client does not follow redirects; read only success body.
                if reply.status != 200:
                    raise decision.DecisionUnavailable("decision-fixture-transport-unavailable")
                if reply.getheader("Content-Type", "").split(";", 1)[
                    0
                ].lower() != "application/json" or reply.getheader("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise decision.DecisionUnavailable("decision-fixture-response-invalid")
                if reply.getheader("Transfer-Encoding") is not None:
                    raise decision.DecisionUnavailable("decision-fixture-response-invalid")
                size = reply.getheader("Content-Length", "")
                if not size.isascii() or not size.isdecimal() or not 0 < int(size) <= MAX_RESPONSE:
                    raise decision.DecisionUnavailable("decision-fixture-response-invalid")
                body = reply.read(MAX_RESPONSE + 1)
                if len(body) != int(size):
                    raise decision.DecisionUnavailable("decision-fixture-response-invalid")
            return decision.FixtureResponse(prepared.clip, decision.RUBRIC_SHA256, body)
        except decision.DecisionUnavailable:
            raise
        except (OSError, http.client.HTTPException, ValueError, OverflowError):
            raise decision.DecisionUnavailable("decision-fixture-transport-unavailable") from None
        finally:
            connection.close()


class HumeDecisionMultipartFixtureAdapter:
    """Ephemeral same-rubric evaluation from a strictly admitted synthetic WAV."""

    def __init__(self, transport, *, clock=time.monotonic):
        if type(transport) is not FixtureLoopbackTransport or not callable(clock):
            raise decision.DecisionUnavailable("decision-fixture-loopback-required")
        self._transport, self._clock = transport, clock

    def evaluate(self, clip, permit, *, wav, admission):
        if type(clip) is not decision.FixtureClip or type(permit) is not decision.FixturePermit:
            raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
        if type(admission) is not FixtureAdmission or not admission.admits(clip):
            raise decision.DecisionUnavailable("decision-fixture-admission-unavailable")
        permit.claim(clip, self._clock())
        prepared = prepare(clip, wav, admission)
        if not permit.current(clip, self._clock()):
            raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
        try:
            response = self._transport.submit(prepared, permit, admission, clock=self._clock)
        except decision.DecisionUnavailable:
            raise
        except Exception:
            raise decision.DecisionUnavailable("decision-fixture-transport-unavailable") from None
        if not permit.current(clip, self._clock()):
            raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
        result = decision.parse_fixture_response(clip, response)
        if not permit.current(clip, self._clock()):
            raise decision.DecisionUnavailable("decision-fixture-permit-unavailable")
        return result
