"""Actual ephemeral local loopback rehearsal of Audio Decisions multipart wire."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import struct
import threading
import unittest
from unittest.mock import patch
import wave

from imperium.pilot import audio_decisions as decision, audio_decisions_multipart as wire
from test_pilot_audio_decisions import body as fixture_answer


def synthetic_wav(samples=83201, *, silence=False, channels=1, rate=16000, width=2):
    """Authored wire marker only, not a voice, rater clip or acoustic judgment."""
    audio = BytesIO()
    # Distinct authored signal sections check exact order and boundary alignment.
    first = struct.pack("<hhhh", 128, -128, 384, -384)
    second = struct.pack("<hhhh", 640, -640, 1024, -1024)
    cut = samples // 2
    pcm = (first * ((cut + 3) // 4))[: cut * 2] + (second * ((samples - cut + 3) // 4))[: (samples - cut) * 2]
    if silence:
        pcm = bytes(len(pcm))
    with wave.open(audio, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        out.writeframes(pcm)
    return audio.getvalue()


def clip(wav, *, mark="a", duration_ms=None):
    duration = ((len(wav) - 44) // 2 * 1000 + 15999) // 16000 if duration_ms is None else duration_ms
    return decision.FixtureClip("b" * 24, mark * 24, sha256(wav).hexdigest(), duration, True)


def admitted(selected):
    return wire.FixtureAdmission(
        selected, fixture_entitled=True, clip_consent=True, zero_cost_verified=True, ephemeral_retention=True
    )


@contextmanager
def server(
    expected_wav, *, status=200, value=None, content_type="application/json", length=None, on_request=None
):
    """Disposable actual numeric-IPv4 HTTP server; retain only fixture counts."""
    counts = {"post": 0, "verified": 0, "other": 0, "errors": 0}
    payload = json.dumps(fixture_answer()).encode() if value is None else value

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            counts["other"] += 1
            self.send_error(405)

        def do_POST(self):
            counts["post"] += 1
            try:
                assert self.path == wire.PATH
                assert self.headers["X-Hume-Api-Key"] == "fixture-only-not-a-provider-key"
                assert self.headers["Accept"] == "application/json"
                assert self.headers.get("Authorization") is None
                assert self.headers.get("Cookie") is None
                n = int(self.headers["Content-Length"])
                assert 0 < n <= wire.MAX_BODY
                raw = self.rfile.read(n)
                assert len(raw) == n
                parsed = BytesParser(policy=default).parsebytes(
                    b"MIME-Version: 1.0\r\nContent-Type: "
                    + self.headers["Content-Type"].encode("ascii")
                    + b"\r\n\r\n"
                    + raw
                )
                parts = list(parsed.iter_parts())
                assert len(parts) == 2
                assert parts[0].get_param("name", header="content-disposition") == "request"
                assert parts[0].get_filename() is None
                assert parts[0].get_content_type() == "application/json"
                assert parts[0].get_payload(decode=True) == decision.request_bytes()
                decoded = json.loads(parts[0].get_payload(decode=True))
                assert tuple(decoded["questions"]) == decision.DIMENSIONS
                assert parts[1].get_param("name", header="content-disposition") == "file"
                assert parts[1].get_filename() == "fixture.wav"
                assert parts[1].get_content_type() == "audio/wav"
                assert parts[1].get_payload(decode=True) == expected_wav
                assert not parsed.defects and not any(p.defects for p in parts)
                counts["verified"] += 1
                if on_request:
                    on_request()
                if status is None:  # simulate an abrupt loss after reading the exact body
                    self.close_connection = True
                    return
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                if status == 302:
                    self.send_header("Location", "/unexpected-redirect")
                self.send_header("Content-Length", str(len(payload) if length is None else length))
                self.end_headers()
                self.wfile.write(payload)
            except (AssertionError, ValueError, KeyError, OSError, TypeError):
                counts["errors"] += 1
                self.close_connection = True

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as lab:
        thread = threading.Thread(target=lab.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield lab.server_address[1], counts
        finally:
            lab.shutdown()
            thread.join(3)
            assert not thread.is_alive()


class AudioDecisionMultipartTests(unittest.TestCase):
    def setUp(self):
        self.wav = synthetic_wav()
        self.clip = clip(self.wav)
        self.admission = admitted(self.clip)
        self.now = 10.0

    def permit(self, selected=None, *, enabled=True, expires=20):
        return decision.FixturePermit(selected or self.clip, enabled=enabled, expires_at=expires)

    def adapter(self, port):
        transport = wire.FixtureLoopbackTransport(port)
        return wire.HumeDecisionMultipartFixtureAdapter(transport, clock=lambda: self.now), transport

    def evaluate(self, adapter, permit=None, *, wav=None, admission=None, selected=None):
        return adapter.evaluate(
            selected or self.clip,
            permit or self.permit(),
            wav=self.wav if wav is None else wav,
            admission=self.admission if admission is None else admission,
        )

    def test_actual_loopback_exact_order_and_bytes_same_rubric_ephemeral_result(self):
        self.assertEqual(wire.validated_samples(self.clip, self.wav), 83201)
        self.assertEqual(self.clip.duration_ms, 5201)
        prepared = wire.prepare(self.clip, self.wav, self.admission)
        self.assertEqual(prepared.samples, 83201)
        with server(self.wav) as (port, counts):
            adapter, transport = self.adapter(port)
            result = self.evaluate(adapter)
            self.assertEqual(
                (transport.calls, counts["post"], counts["verified"], counts["errors"]), (1, 1, 1, 0)
            )
            self.assertEqual(result.provider, decision.PROVIDER)
            self.assertEqual(result.rubric_sha256, decision.RUBRIC_SHA256)
            self.assertEqual(result.shares[0], (0.5, 0.5))
            self.assertNotIn(self.clip.clip_id, repr(result) + repr(prepared))
            self.assertNotIn(self.clip.clip_sha256, repr(result) + repr(prepared))
            self.assertNotIn("shares", repr(result))
            self.assertNotIn("body=", repr(prepared))
            self.assertNotIn(fixture_answer()["run_id"], repr(result))
            self.assertEqual(counts["other"], 0)
            with self.assertRaisesRegex(decision.DecisionUnavailable, "fixture-unavailable"):
                self.evaluate(adapter)  # new permit still can't repeat same clip
            self.assertEqual(counts["post"], 1)

    def test_each_independent_synthetic_gate_and_permit_is_required_before_network(self):
        with server(self.wav) as (port, counts):
            adapter, transport = self.adapter(port)
            other = clip(self.wav, mark="c")
            for denied in (
                wire.FixtureAdmission(self.clip),
                replace(self.admission, product="expression_measurement"),
                replace(self.admission, clip=other),
                replace(self.admission, fixture_entitled=False),
                replace(self.admission, clip_consent=False),
                replace(self.admission, zero_cost_verified=False),
                replace(self.admission, ephemeral_retention=False),
                replace(self.admission, spend_cap_cents=1),
                replace(self.admission, spend_cap_cents=False),
            ):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "admission-unavailable"):
                    self.evaluate(adapter, admission=denied)
            revoked = self.permit()
            revoked.revoke()
            for invalid in (self.permit(enabled=False), self.permit(other), self.permit(expires=10), revoked):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                    self.evaluate(adapter, permit=invalid)
            self.assertEqual(transport.calls, 0)
            self.assertEqual(counts["post"], 0)

    def test_closed_wav_layout_duration_silence_and_digest_not_inferred_or_converted(self):
        malformed = [
            synthetic_wav(channels=2),
            synthetic_wav(rate=8000),
            synthetic_wav(width=1),
            synthetic_wav(silence=True),
            self.wav + b"EXTRA!",
            self.wav[:-2],
            b"NOPE" + self.wav[4:],
            self.wav[:40] + struct.pack("<I", 2) + self.wav[44:],
        ]
        for raw in malformed:
            selected = clip(raw)
            with self.subTest(size=len(raw)):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "wav-invalid"):
                    wire.prepare(selected, raw, admitted(selected))
        for selected, raw in (
            (self.clip, b"C:/secret.wav"),
            (self.clip, bytearray(self.wav)),
            (self.clip, self.wav[:-2] + b"xx"),
            (replace(self.clip, duration_ms=5200), self.wav),
        ):
            with self.assertRaisesRegex(decision.DecisionUnavailable, "wav-invalid"):
                wire.prepare(selected, raw, admitted(selected))
        small = synthetic_wav(samples=79999)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "wav-invalid"):
            wire.prepare(clip(small), small, admitted(clip(small)))

    def test_direct_fixture_transport_still_requires_exact_prepared_media_and_claimed_permit(self):
        with server(self.wav) as (port, counts):
            _, transport = self.adapter(port)
            prepared = wire.prepare(self.clip, self.wav, self.admission)
            permit = self.permit()
            with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                transport.submit(prepared, permit, self.admission, clock=lambda: self.now)
            permit.claim(self.clip, self.now)
            for forged in (
                replace(prepared, body=b"private body"),
                replace(prepared, samples=1),
                replace(prepared, content_type="private content type"),
            ):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "multipart-invalid"):
                    transport.submit(forged, permit, self.admission, clock=lambda: self.now)
            self.assertEqual(transport.calls, 0)
            self.assertEqual(counts["post"], 0)
            with self.assertRaisesRegex(decision.DecisionUnavailable, "loopback-required"):
                wire.FixtureLoopbackTransport("https://api.cloud.hume.ai")
            with self.assertRaisesRegex(decision.DecisionUnavailable, "loopback-required"):
                wire.HumeDecisionMultipartFixtureAdapter(object())

    def test_late_revoke_and_expiry_drop_already_received_fixture_without_retry(self):
        for event in ("revoke", "expire", "rewind"):
            self.now = 10.0
            permit = self.permit()

            def change():
                if event == "revoke":
                    permit.revoke()
                else:
                    self.now = 20.0 if event == "expire" else 9.0

            with self.subTest(event=event), server(self.wav, on_request=change) as (port, counts):
                adapter, transport = self.adapter(port)
                with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                    self.evaluate(adapter, permit=permit)
                self.assertEqual(counts["post"], 1)
                self.assertEqual(counts["verified"], 1)
                self.now = 10.0
                with self.assertRaises(decision.DecisionUnavailable):
                    self.evaluate(adapter, permit=permit)
                self.assertEqual(transport.calls, 1)

    def test_failure_status_redirect_truncated_or_malformed_response_never_retry(self):
        for kwargs, expected in (
            ({"status": 302}, "transport-unavailable"),
            ({"status": 401}, "transport-unavailable"),
            ({"status": 402}, "transport-unavailable"),
            ({"status": 429}, "transport-unavailable"),
            ({"status": 503}, "transport-unavailable"),
            ({"status": None}, "transport-unavailable"),
            ({"length": 32769}, "response-invalid"),
            ({"length": 0}, "response-invalid"),
            ({"length": 10000}, "response-invalid"),
            ({"value": b"not-json PRIVATE"}, "response-invalid"),
            ({"content_type": "text/html"}, "response-invalid"),
        ):
            with self.subTest(expected=expected, opts=kwargs), server(self.wav, **kwargs) as (port, counts):
                adapter, transport = self.adapter(port)
                with self.assertRaisesRegex(
                    decision.DecisionUnavailable, "^decision-fixture-" + expected + "$"
                ):
                    self.evaluate(adapter)
                self.assertEqual(counts["post"], 1)
                self.assertEqual(counts["other"], 0)
                with self.assertRaisesRegex(decision.DecisionUnavailable, "fixture-unavailable"):
                    self.evaluate(adapter)
                self.assertEqual(transport.calls, 1)

    def test_revoke_after_preparation_before_send_never_opens_socket(self):
        with server(self.wav) as (port, counts):
            adapter, transport = self.adapter(port)
            permit = self.permit()
            prepare = wire.prepare

            def revoked(*args):
                value = prepare(*args)
                permit.revoke()
                return value

            with patch.object(wire, "prepare", side_effect=revoked):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                    self.evaluate(adapter, permit)
            self.assertEqual(counts["post"], 0)
            self.assertEqual(transport.calls, 0)

    def test_two_simultaneous_distinct_permits_one_loopback_effect_and_same_id_never_relabelled(self):
        with server(self.wav) as (port, counts):
            adapter, transport = self.adapter(port)
            barrier = threading.Barrier(2)

            def attempt(permit):
                barrier.wait(timeout=2)
                try:
                    return self.evaluate(adapter, permit).rubric_sha256
                except decision.DecisionUnavailable as exc:
                    return str(exc)

            with ThreadPoolExecutor(max_workers=2) as workers:
                outcomes = list(workers.map(attempt, (self.permit(), self.permit())))
            self.assertCountEqual(outcomes, [decision.RUBRIC_SHA256, "decision-fixture-unavailable"])
            changed = synthetic_wav(samples=83202)
            other = clip(changed)  # same bundle + clip ID, changed bytes
            with self.assertRaisesRegex(decision.DecisionUnavailable, "fixture-unavailable"):
                self.evaluate(
                    adapter, self.permit(other), wav=changed, admission=admitted(other), selected=other
                )
            self.assertEqual(counts["post"], 1)
            self.assertEqual(transport.calls, 1)

    def test_revoke_after_decode_retired_before_result_publication(self):
        permit = self.permit()
        parse = decision.parse_fixture_response

        def decoded(*args):
            result = parse(*args)
            permit.revoke()
            return result

        with server(self.wav) as (port, counts):
            adapter, _ = self.adapter(port)
            with patch.object(decision, "parse_fixture_response", side_effect=decoded):
                with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                    self.evaluate(adapter, permit)
            self.assertEqual(counts["verified"], 1)
