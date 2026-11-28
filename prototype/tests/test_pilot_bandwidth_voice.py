"""The carrier, model, phone and Google effects in these tests are fixtures."""

import base64
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
from queue import Empty, Queue, SimpleQueue
from random import Random
import re
import socket
import sqlite3
import struct
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from cryptography.fernet import Fernet

from imperium.pilot import contacts
from imperium.pilot.bandwidth import BandwidthAdapter, fits_trial_sms
from imperium.pilot.bandwidth_media import BandwidthMediaError, BandwidthMediaOffer
from imperium.pilot.bandwidth_speech_host import (
    BandwidthSpeechHost,
    _Call,
    _Capture,
    _ClockPrompt,
    _ReadbackCheck,
    _SpokenReply,
    _readback_candidate,
)
from imperium.pilot.bandwidth_speech import speak as render_speech
from imperium.pilot.audio import Mulaw16k, PcmFrame, TurnBinding, decode_mulaw
from imperium.pilot.calendar_plan import CLOCK_QUESTION_REPLY, PERIOD_QUESTION_REPLY
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.expression import ExpressionSidecar
from imperium.pilot.google import CALENDAR_URL, CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.lifecycle import run_web
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.phone_echo import PhoneEcho
from imperium.pilot.recognition import RecognitionError, RecognitionResult, RecognitionWorker
from imperium.pilot.service import Application
from imperium.pilot.sqlite_reads import scoped_readers
from imperium.pilot.presence import bind_turn
from imperium.pilot.profiles import preview_profile, render_event
from imperium.pilot.rbm import RbmChannel, RbmTesterGrant
from imperium.pilot.store import STYLE_PREVIEW_REFERENCE, Store, encode, identity, utc
from imperium.pilot.voice_service import build_voice_services
from imperium.pilot.voice_analysis import FixtureTransport
from test_pilot_google import GoogleHTTP, Response
from test_pilot_rbm import AGENT, TOKEN, RbmTests
from test_pilot_voice_service import BASE, OWNER, SERVICE, Model


ACCOUNT = "1234567"
VOICE_APP = "12345678-1234-1234-1234-123456789abc"
SMS_APP = "87654321-1234-1234-1234-123456789abc"
CALL = "c-95ac8d6e-1a31c52e-b38f-4198-93c1-51633ec68f8d"
PREFIX = "/voice/bandwidth/"
VOICE_BASE = "https://voice-ingress.example.test"
USER, PASSWORD = "fixture-voice", "synthetic-voice-callback-secret"
SMS_USER, SMS_PASSWORD = "fixture-sms", "synthetic-sms-callback-secret-0123456789"


def basic(username, password):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def stream_event(kind="start", **metadata):
    return {
        "eventType": kind,
        "metadata": {
            "accountId": ACCOUNT,
            "callId": CALL,
            "streamId": "s-fixture-stream",
            "streamName": "vance-owner",
            "tracks": [{"name": "inbound", "mediaFormat": {"encoding": "PCMU", "sampleRate": 8000}}],
            **metadata,
        },
    }


def media_frame(sequence, data=b"\xff" * 160):
    return json.dumps(
        {
            "eventType": "media",
            "track": "inbound",
            "sequenceNumber": str(sequence),
            "payload": base64.b64encode(data).decode(),
        }
    )


@contextmanager
def observe_carrier_playback(client, observer):
    if observer is None:
        yield client.recv
        return
    events: Queue = Queue(maxsize=128)
    stopped = threading.Event()

    def read():
        while not stopped.is_set():
            try:
                raw = client.recv(timeout=0.05)
            except TimeoutError:
                continue
            except Exception as error:
                events.put(error, timeout=1)
                return
            message = json.loads(raw)
            if message["eventType"] == "playAudio":
                observer("audio", base64.b64decode(message["media"]["payload"], validate=True))
            elif message["eventType"] == "clear":
                observer("clear", None)
            events.put(raw, timeout=1)

    with ThreadPoolExecutor(1) as pool:
        reader = pool.submit(read)

        def receive(*, timeout):
            try:
                event = events.get(timeout=timeout)
            except Empty:
                if reader.done():
                    reader.result()
                raise TimeoutError("fixture playback receive") from None
            if isinstance(event, Exception):
                raise event
            return event

        try:
            yield receive
        finally:
            stopped.set()
            reader.result(timeout=2)


@contextmanager
def paced_carrier(client, *, observe=None):
    """Send silence while the test observes replies or changes fixture receipts."""
    from websockets.exceptions import ConnectionClosed

    pending = SimpleQueue()
    stopped = threading.Event()

    def pump():
        sequence = offset = 0
        started = time.monotonic()
        waveform, midway, sent = b"", None, None
        while not stopped.is_set():
            if offset == len(waveform):
                try:
                    waveform, midway, sent = pending.get_nowait()
                    if observe is not None:
                        observe(waveform)
                except Empty:
                    waveform, midway, sent = b"\xff" * 160, None, None
                offset = 0
            sequence += 1
            client.send(media_frame(sequence, waveform[offset : offset + 160]))
            offset += 160
            if midway is not None and offset == 11 * 160:
                midway.set()
            if sent is not None and offset == len(waveform):
                sent.set()
            stopped.wait(max(0.0, started + sequence * 0.02 - time.monotonic()))

    def play(waveform, *, during_speech=None):
        done = threading.Event()
        halfway = threading.Event() if during_speech is not None else None
        pending.put((waveform, halfway, done))
        if halfway is not None:
            if not halfway.wait(3):
                raise TimeoutError("Fixture media never reached the speech marker")
            during_speech()
        if not done.wait(2 + len(waveform) / 8000):
            raise TimeoutError("Fixture media did not finish")

    with ThreadPoolExecutor(1) as pool:
        sender = pool.submit(pump)

        def finish():
            stopped.set()
            # A successful text handoff can close the socket while the
            # fixture is still filling silence.
            try:
                sender.result(timeout=2)
            except ConnectionClosed:
                pass

        try:
            yield play, finish
        finally:
            finish()


class SpeechFixture:
    def __init__(self, utterances):
        self.utterances = {decode_mulaw(code)[0]: text for code, text in utterances.items()}
        self.reset()

    def reset(self):
        self.text = ""

    def feed(self, pcm):
        peak = max(sample for (sample,) in struct.iter_unpack("<h", pcm))
        if peak in self.utterances:
            self.text = self.utterances[peak]
        return False, self.text

    def flush(self):
        return self.text


class BandwidthVoiceTests(unittest.TestCase):
    def setUp(self, *, now=1794844800.0):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.now = now
        self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)
        self.store.register("owner", OWNER, SERVICE, ACCOUNT, "America/Chicago", sms_provider="bandwidth")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.store.grant("owner", "voice.inbound", {}, self.now + 3600)
        self.model = Model()
        self.payloads = []
        self.port = self.voice_port = None

        def send(payload):
            self.payloads.append(payload)
            return dict(
                payload,
                id=f"message{len(self.payloads)}",
                owner=SERVICE,
                direction="out",
                segmentCount=1,
                text="Bandwidth Free Trial Message - " + payload["text"],
            )

        sms = BandwidthAdapter(
            ACCOUNT, SMS_APP, OWNER, SERVICE, SMS_USER, SMS_PASSWORD, SimpleNamespace(send=send)
        )
        self.pilot = Pilot(
            self.store,
            reasoner=self.model,
            sms_adapter=lambda _: sms,
            capabilities=CAPABILITIES,
            daily_model_calls=25,
        )
        self.options = {
            "enabled": True,
            "provider": "bandwidth",
            "public_base_url": VOICE_BASE,
            "application_id": VOICE_APP,
            "callback_username_env": "FIXTURE_VOICE_USERNAME",
            "callback_password_env": "FIXTURE_VOICE_PASSWORD",
        }
        self.config = {
            "state_directory": str(self.directory),
            "public_base_url": BASE,
            "bandwidth": {"owner": {"account_id": ACCOUNT}},
            "voice": {"accounts": {"owner": self.options}},
        }
        self.services = self.build()
        self.runtime = self.services.runtimes["owner"]
        self.app = Application(self.pilot, voice=self.services)
        self.addCleanup(self.model.release.set)

    @contextmanager
    def stream_speech(
        self,
        decoder,
        synthesize,
        *,
        analysis_fixture=None,
        simulated_source=False,
        readback_decoder=None,
        compare_readback_opening=False,
    ):
        from websockets.exceptions import InvalidStatus
        from websockets.sync.client import connect

        self.authenticate()
        host = BandwidthSpeechHost(
            self.runtime,
            CALL,
            decoder=decoder,
            synthesize=synthesize,
            analysis_fixture=analysis_fixture,
            readback_decoder=readback_decoder,
            compare_readback_opening=compare_readback_opening,
        )
        settings = ET.fromstring(host.offer.bxml())[0].attrib
        authorization = basic(settings["destinationUsername"], settings["destinationPassword"])
        receive = _Call.receive

        def receive_fixture_frame(call, frame):
            # These stimuli encode a transcript with a byte marker. Keep its
            # sample position, but measure decoder freshness from socket intake.
            receive(call, replace(frame, captured_at=time.monotonic()))

        with (
            patch.object(_Call, "receive", receive_fixture_frame) if simulated_source else nullcontext(),
            host.listen() as server,
        ):
            address = server.socket.getsockname()
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                target = f"ws://127.0.0.1:{address[1]}" + host.offer.path
                with self.assertRaises(InvalidStatus):
                    connect(target, additional_headers={"Authorization": basic(USER, PASSWORD)})
                # A paced probe can submit a short reply while the client is
                # still sending silence. Give that fixture room to drain.
                with connect(
                    target,
                    additional_headers={"Authorization": authorization},
                    max_queue=64,
                    close_timeout=1,
                ) as client:
                    with self.assertRaises(InvalidStatus):
                        connect(target, additional_headers={"Authorization": authorization})
                    client.send(json.dumps(stream_event()))
                    yield host, client
            finally:
                finished = host.done.wait(3)
                server.shutdown()
                thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertTrue(finished or host.done.is_set(), host.report)

    def quiet_endpoint_with_held_decode(self, *, stale=False):
        entered, release = threading.Event(), threading.Event()
        audio = b"\x89" * 320
        spoken_byte = b"\xb0" if stale else b"\xa0"
        packet_count = 50 if stale else 51

        class HeldFinalFeed(SpeechFixture):
            def __init__(self):
                self.feeds = 0
                super().__init__({spoken_byte: "What time is it?"})

            def feed(self, pcm):
                self.feeds += 1
                if self.feeds == 10:
                    entered.set()
                    if not release.wait(3):
                        raise RuntimeError("fixture-decode-timeout")
                return super().feed(pcm)

        decoder = HeldFinalFeed()
        with self.stream_speech(lambda: decoder, lambda _reply, _token: audio, simulated_source=True) as (
            host,
            client,
        ):
            try:
                # The last packet queues a decode behind an already sufficient
                # quiet interval. No later media can act as a wake-up.
                started = time.monotonic()
                for index in range(packet_count):
                    # End the stale case on a decoder boundary so there is
                    # no buffered tail for the recognizer to reject separately.
                    count = 161 if stale and index == packet_count - 1 else 160
                    data = (spoken_byte if index < 14 else b"\xff") * count
                    time.sleep(max(0, started + index * 0.02 - time.monotonic()))
                    client.send(media_frame(index + 1, data))
                self.assertTrue(entered.wait(1))
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=1.1 if stale else 0.08)
                release.set()
                if not stale:
                    reply = json.loads(client.recv(timeout=0.7))
                    self.assertEqual(reply["eventType"], "playAudio")
                    self.assertEqual(base64.b64decode(reply["media"]["payload"]), audio)
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.15)
            finally:
                release.set()
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(2))
        self.assertEqual(host.report["recognition_recoveries"], 0)
        self.assertEqual(host.report["clear_submissions"], 0)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])
        with self.store.read_db() as db:
            turns = [row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")]
        self.assertEqual(host.report["turns"], len(turns))
        return turns

    def test_streamed_quiet_endpoint_releases_when_decoder_catches_up(self):
        self.assertEqual(self.quiet_endpoint_with_held_decode(), ["What time is it?"])

    def test_streamed_quiet_endpoint_does_not_release_from_stale_audio(self):
        self.assertEqual(self.quiet_endpoint_with_held_decode(stale=True), [])

    def test_streamed_quiet_endpoint_does_not_count_a_packet_gap_as_silence(self):
        decoder = SpeechFixture({b"\xa0": "What time is it?", b"\x90": "What time is it in Chicago?"})
        audio = b"\x89" * 320
        self.model.plan = {"reply": "Let me check the time.", "action": None}
        with self.stream_speech(lambda: decoder, lambda _reply, _token: audio, simulated_source=True) as (
            host,
            client,
        ):
            sequence = 0

            def send_packets(code, count):
                nonlocal sequence
                started = time.monotonic()
                for index in range(count):
                    sequence += 1
                    time.sleep(max(0, started + index * 0.02 - time.monotonic()))
                    client.send(media_frame(sequence, code * 160))

            try:
                send_packets(b"\xa0", 14)
                send_packets(b"\xff", 30)
                # The elapsed gap exceeds base patience, while only 600 ms
                # of quiet samples were actually received.
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.25)
                send_packets(b"\x90", 15)
                send_packets(b"\xff", 41)
                reply = json.loads(client.recv(timeout=1))
                self.assertEqual(reply["eventType"], "playAudio")
            finally:
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(2))
        self.assertEqual(host.report["turns"], 1)
        self.assertEqual(host.report["recognition_recoveries"], 0)
        self.assertEqual(self.actions(), [])
        with self.store.read_db() as db:
            self.assertEqual(
                [row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")],
                ["What time is it in Chicago?"],
            )

    def test_streamed_listening_only_holds_speech_until_explicit_resume(self):
        from imperium.pilot.voice_analysis import CaptureAnalysis

        decoder = SpeechFixture(
            {
                b"\xa0": "Just listen.",
                b"\x92": "Send my private thought to Joe.",
                b"\x93": "You can answer now.",
            }
        )
        discarded = threading.Event()
        clear = _Call._clear
        rendered = []
        analysis_captures = []
        start_analysis = CaptureAnalysis.start

        def observe_analysis(analysis, *args, **options):
            analysis_captures.append(options.get("context"))
            return start_analysis(analysis, *args, **options)

        def observe_clear(call, reason, **options):
            result = clear(call, reason, **options)
            if reason == "listen-only":
                discarded.set()
            return result

        def synthesize(reply, token):
            token.check()
            rendered.append(reply["text"])
            return b"\x89" * 320

        def expect_audio(client):
            while True:
                frame = json.loads(client.recv(timeout=3))
                if frame["eventType"] != "clear":
                    self.assertEqual(frame["eventType"], "playAudio")
                    return

        with (
            patch.object(_Call, "_clear", observe_clear),
            patch.object(CaptureAnalysis, "start", observe_analysis),
            self.stream_speech(
                lambda: decoder, synthesize, simulated_source=True, analysis_fixture="confusion"
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (14 * 160))
            expect_audio(client)
            send(b"\xff" * (30 * 160))
            send(b"\x92" * (14 * 160))
            self.assertTrue(discarded.wait(3))
            self.assertEqual(len(rendered), 1)
            send(b"\x93" * (14 * 160))
            expect_audio(client)
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))

        self.assertEqual(host.report["turns"], 2)
        self.assertEqual(analysis_captures, [0])
        self.assertEqual(
            rendered,
            [
                render_event(event, channel="voice")
                for event in ("listen_only_started", "listen_only_resumed")
            ],
        )
        with self.store.read_db() as db:
            turns = {row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")}
        self.assertEqual(turns, {"Just listen.", "You can answer now."})
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_streamed_correction_clears_playback_and_keeps_exact_calendar_approval(self):
        self.stream_calendar_work(delay_clock_tail=True)

    def test_streamed_progress_follows_an_unrelated_question_during_verification(self):
        self.stream_calendar_work(clock_before_progress=True)

    def test_streamed_calendar_status_uses_saved_voice_speed_with_analysis_enabled(self):
        self.stream_calendar_work(clock_before_progress=True, analysis_mode="confusion")

    def test_streamed_listen_request_silences_progress_without_cancelling_work(self):
        self.stream_calendar_work(listen_during_work=True)

    def test_streamed_correction_after_backchannel_keeps_exact_calendar_approval(self):
        self.stream_calendar_work(acknowledged_correction=True)

    def test_streamed_correction_and_calendar_receipt_use_the_bound_rcs_thread(self):
        self.stream_calendar_work(rcs_review=True)

    def test_streamed_correction_before_review_carries_the_exact_text_window(self):
        self.stream_calendar_work(rcs_review=True, before_review=True)

    def test_owner_can_answer_a_delivered_bandwidth_clock_question_on_rcs(self):
        self.now = datetime.fromisoformat("2026-12-03T18:00:00+00:00").timestamp()
        texts = self.rcs_review_route()
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        self.sms(original, "bandwidth-clock-question")
        self.drain()
        [question] = self.payloads
        self.assertEqual(question["text"], CLOCK_QUESTION_REPLY)
        self.assertEqual(self.store.task(question["tag"])["state"], "submitted")
        self.now += 1
        self.deliver(0)
        self.now += 1
        self.rcs_text("clock-answer-rcs", "From 2 PM to 2:30 PM.")
        self.drain()
        [review] = texts
        [proposal] = self.actions()
        self.assertEqual(proposal["state"], "proposed")
        self.assertIn("APPROVE " + proposal["id"], review["text"])
        self.assertEqual(http.calls, [])
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.rcs_approve("clock-approval-rcs", proposal["id"])
        self.drain()
        self.assertEqual(self.store.task(proposal["id"])["state"], "verified")
        [submitted] = [item[2]["json"] for item in http.calls if item[1].endswith("/freeBusy")]
        self.assertEqual(submitted["timeMin"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(submitted["timeMax"], "2026-12-04T14:30:00-06:00")
        self.assertEqual(self.model.contexts, [])

    def test_cross_channel_correction_uses_authored_sms_time_and_fresh_approval(self):
        self.rcs_review_route()
        http = self.calendar_fixture()
        request = "Schedule Radio practice for Thursday, December 3, 2026 from 2 PM to 2:30 PM."
        correction = "Actually, Friday of that week."
        delayed_at = self.now
        self.now += 3
        self.rcs_text("newer-thursday-rcs", request)
        with self.store.db() as db:
            (event,) = db.execute("SELECT event_id FROM messages WHERE content=?", (request,)).fetchone()
        original = identity("owner", "conversation", event)
        self.now += 1
        self.sms(correction, "delayed-friday-sms", sent_at=delayed_at)
        self.assertEqual(self.store.task(original)["state"], "waiting")
        self.assertEqual(self.actions(), [])
        self.assertEqual(http.create_count, 0)

        self.pilot.store = self.store = Store(self.store.path, clock=lambda: self.now)
        self.sms(correction, "delayed-friday-sms")  # Same provider ID cannot be refreshed on replay.
        self.assertEqual(self.store.task(original)["state"], "waiting")
        self.assertNotIn(correction, [row["content"] for row in self.store.history("owner")])
        self.now += 1
        self.sms(correction, "fresh-friday-sms")
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.drain()
        [replacement] = self.actions()
        self.assertEqual(replacement["state"], "proposed")
        self.assertEqual(http.create_count, 0)
        self.assertTrue(self.payloads)
        self.deliver(0)
        self.now += 1
        self.sms("APPROVE " + replacement["id"], "friday-approval")
        self.drain()
        self.assertEqual(http.create_count, 1)
        self.assertEqual(self.store.task(replacement["id"])["state"], "verified")
        [calendar_event] = http.events.values()
        self.assertEqual(calendar_event["summary"], "Radio practice")
        self.assertEqual(calendar_event["start"]["dateTime"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(calendar_event["end"]["dateTime"], "2026-12-04T14:30:00-06:00")

    def test_relative_week_correction_clarifies_when_signed_send_and_intake_differ(self):
        self.now = datetime.fromisoformat("2026-11-23T06:00:01+00:00").timestamp()
        http = self.calendar_fixture()
        original = self.store.propose_from_channel(
            "owner",
            "distinct-original",
            "calendar.create",
            {
                "calendar_id": "primary",
                "summary": "Radio practice",
                "timezone": "America/Chicago",
                "start": "2026-12-03T14:00:00-06:00",
                "end": "2026-12-03T14:30:00-06:00",
            },
            current=lambda: True,
        )
        self.sms(f"REVISE {original}: Friday this week, same time.", "week-boundary", sent_at=self.now - 2)
        self.drain()
        self.assertEqual(self.store.task(original)["state"], "cancelled")
        self.assertEqual(len(self.actions()), 1)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(http.create_count, 0)
        self.assertTrue(any("Which calendar date" in part["text"] for part in self.payloads))

    def test_cross_channel_correction_cannot_follow_newer_sms_replacement(self):
        self.rcs_review_route()
        self.calendar_fixture()
        action = self.store.propose_from_channel(
            "owner",
            "original-thursday",
            "calendar.create",
            {
                "calendar_id": "primary",
                "summary": "Radio practice",
                "timezone": "America/Chicago",
                "start": "2026-12-03T14:00:00-06:00",
                "end": "2026-12-03T14:30:00-06:00",
            },
            current=lambda: True,
        )
        old_time = self.now + 1
        self.now += 4
        self.sms(f"REVISE {action}: Friday December 4, 2026, same time.", "newer-sms-review")
        self.drain()
        retired, replacement = self.actions()
        self.assertEqual((retired["state"], replacement["state"]), ("cancelled", "proposed"))

        delayed = RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "messageId": "delayed-rcs-revision",
                "text": f"REVISE {action}: Monday December 7, 2026, same time.",
                "sendTime": utc(old_time),
            }
        )
        received = self.pilot.ingest_messages("owner", delayed)
        self.assertEqual(self.store.task(replacement["id"])["state"], "proposed")
        self.assertEqual(received, "stale-inbound")
        self.assertEqual(self.pilot.ingest_messages("owner", delayed), "duplicate")
        chat = RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "messageId": "delayed-rcs-chat",
                "text": "Hello there.",
                "sendTime": utc(old_time),
            }
        )
        self.assertEqual(self.pilot.ingest_messages("owner", chat), "accepted")

    def test_cross_channel_correction_can_follow_an_older_buffered_request(self):
        self.rcs_review_route()
        self.calendar_fixture()
        request = "Schedule Radio practice for Thursday, December 3, 2026 from 2 PM to 2:30 PM."
        authored = self.now
        self.now += 5
        self.rcs_text("buffered-thursday-rcs", request, sent_at=authored)
        self.now += 1
        self.sms("Actually, Friday of that week.", "ordered-friday-sms", sent_at=authored + 2)
        self.drain()
        [proposal] = self.actions()
        self.assertEqual(proposal["state"], "proposed")
        arguments = json.loads(proposal["args"])["arguments"]
        self.assertEqual(arguments["start"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(arguments["end"], "2026-12-04T14:30:00-06:00")

    @contextmanager
    def observe_stream_connection(self):
        admitted = []
        upgrade = BandwidthSpeechHost._upgrade

        def capture_socket(host, connection, request):
            response = upgrade(host, connection, request)
            if response is None:
                admitted.append(connection)
            return response

        with patch.object(BandwidthSpeechHost, "_upgrade", capture_socket):
            yield admitted

    def speak_until_held(self, client, held):
        # Leave room in the server's receive queue for transport loss while its host thread is paused.
        for sequence in range(1, 85):
            code = b"\xa0" if sequence <= 15 else b"\xff"
            client.send(media_frame(sequence, code * 160))
            if held.wait(0.02):
                return
        self.fail("The stream did not reach the held boundary")

    def test_stream_transport_loss_fences_correction_before_turn_admission(self):
        from websockets.protocol import State

        original = "Schedule Radio practice for Thursday, December 3, 2026 from 2 PM to 2:30 PM."
        correction = "Actually, Friday of that week."
        self.calendar_fixture()
        self.rcs_review_route()
        self.rcs_text("pending-thursday", original)
        with self.store.db() as db:
            (source,) = db.execute("SELECT event_id FROM messages WHERE content=?", (original,)).fetchone()
        pending = identity("owner", "conversation", source)
        self.assertEqual(self.store.task(pending)["state"], "waiting")

        reached, release = threading.Event(), threading.Event()
        begin = LocalVoiceSession.begin

        def pause_begin(session, text, **kwargs):
            self.assertEqual(text, correction)
            reached.set()
            self.assertTrue(release.wait(4))
            return begin(session, text, **kwargs)

        with (
            self.observe_stream_connection() as admitted,
            patch.object(LocalVoiceSession, "begin", pause_begin),
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": correction}),
                lambda reply, token: b"\xff" * 320,
                simulated_source=True,
            ) as (host, client),
        ):
            try:
                self.speak_until_held(client, reached)
                client.socket.shutdown(socket.SHUT_RDWR)
                admitted[0].recv_events_thread.join(2)
                self.assertIs(admitted[0].state, State.CLOSED)
            finally:
                release.set()
            self.assertTrue(host.done.wait(3))
        self.assertEqual(self.store.task(pending)["state"], "waiting")
        self.assertEqual(self.actions(), [])
        self.assertEqual(host.report["turns"], 0)
        self.assertEqual(host.report["outcome"], "socket-closed")
        self.assertNotIn(correction, [row["content"] for row in self.store.history("owner")])

    def test_stream_transport_close_fences_text_handoff_before_outbox_commit(self):
        from websockets.protocol import State

        command = "Text me instead."
        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        reached, worker_release, worker_done, host_held, host_release = (threading.Event() for _ in range(5))
        start = _Call._start_turn
        enqueue = self.store.queue_voice_handoff
        turns: list[Future] = []

        def hold_worker(*args, **kwargs):
            reached.set()
            try:
                self.assertTrue(worker_release.wait(4))
                return enqueue(*args, **kwargs)
            finally:
                worker_done.set()

        def hold_socket_thread(call, text, *args, **kwargs):
            start(call, text, *args, **kwargs)
            self.assertIsNotNone(call.future)
            turns.append(call.future[0])
            host_held.set()
            self.assertTrue(host_release.wait(5))

        with (
            self.observe_stream_connection() as admitted,
            patch.object(_Call, "_start_turn", hold_socket_thread),
            patch.object(self.store, "queue_voice_handoff", hold_worker),
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": command}),
                lambda reply, token: b"\xff" * 320,
                simulated_source=True,
            ) as (host, client),
        ):
            try:
                self.speak_until_held(client, host_held)
                self.assertTrue(reached.wait(3))
                client.close()
                admitted[0].recv_events_thread.join(2)
                self.assertIs(admitted[0].state, State.CLOSED)
                worker_release.set()
                self.assertTrue(worker_done.wait(3))
            finally:
                worker_release.set()
                host_release.set()
            self.assertTrue(host.done.wait(3))
        # The socket closes while reasoning winds down. Join the turn before
        # the fixture checks and deletes its SQLite journal.
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            turns[0].result(timeout=3)
        self.assertEqual(self.store.status("owner")["tasks"], [])
        self.assertEqual(host.report["outcome"], "socket-closed")
        self.assertEqual(host.report["timing"], [])
        self.assertIn(command, [row["content"] for row in self.store.history("owner")])

    def test_stream_transport_close_preserves_a_committed_text_handoff(self):
        command = "Text me instead."
        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        rendering, release, rendered = (threading.Event() for _ in range(3))

        def synthesize(reply, token):
            rendering.set()
            try:
                self.assertTrue(release.wait(4))
                token.check()
                return b"\xff" * 320
            finally:
                rendered.set()

        with self.stream_speech(
            lambda: SpeechFixture({b"\xa0": command}), synthesize, simulated_source=True
        ) as (host, client):
            try:
                self.speak_until_held(client, rendering)
                [queued] = self.store.status("owner")["tasks"]
                self.assertEqual((queued["kind"], queued["state"]), ("sms", "waiting"))
                client.close()
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
            self.assertTrue(rendered.wait(3))
        self.assertEqual(host.report["outcome"], "socket-closed")
        self.assertEqual(host.report["timing"], [])
        self.drain()
        self.assertEqual(len(self.payloads), 1)
        self.assertEqual(self.payloads[0]["tag"], queued["id"])
        self.assertEqual(self.payloads[0]["to"], [OWNER])
        self.assertEqual(self.store.task(queued["id"])["state"], "submitted")
        self.deliver(0)
        self.assertEqual(self.store.task(queued["id"])["state"], "delivered")
        self.drain()
        self.assertEqual(len(self.payloads), 1)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT content FROM messages WHERE role='assistant'").fetchall(), [])

    def test_status_question_during_echo_tail_can_clear_the_new_clock_reply(self):
        self.stream_calendar_work(rcs_review=True, before_review=True, status_during_echo=True)

    def test_generic_readback_requires_fresh_words_before_pending_calendar_review(self):
        self.stream_pending_restatement()

    def test_uninterrupted_weak_correction_reads_back_before_revising(self):
        self.stream_pending_restatement(quiet_first=True)

    def test_spoken_period_requires_the_exact_text_clarification_delivery_before_intake(self):
        for delivery in ("before", "missing", "during"):
            with self.subTest(delivery=delivery):
                case = BandwidthVoiceTests()
                case.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
                try:
                    case.stream_text_clock_answer("period", delivery)
                finally:
                    case.doCleanups()

    def test_spoken_daypart_preserves_the_exact_review_and_delivery_gate(self):
        for answer, period, delivery in (
            ("In the afternoon.", "pm", "before"),
            ("In the morning, please.", "am", "before"),
            ("In the evening.", "pm", "missing"),
        ):
            with self.subTest(answer=answer, delivery=delivery):
                case = BandwidthVoiceTests()
                case.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
                try:
                    case.stream_text_clock_answer("period", delivery, answer=answer, period=period)
                finally:
                    case.doCleanups()

    def test_phone_submitted_question_does_not_supply_playback_evidence(self):
        self.rcs_review_route()
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        spoken = []

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            return b"\x08" * 320

        with (
            self.stream_speech(
                lambda: SpeechFixture(
                    {b"\xa0": "Schedule Rehearsal on 2026-12-04 at three for one hour.", b"\x84": "P M."}
                ),
                synthesize,
                simulated_source=True,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            for code in (b"\xa0", b"\x84"):
                send(b"\xff" * (160 * 23) + code * (160 * 22))
                self.assertEqual(json.loads(client.recv(timeout=5))["eventType"], "playAudio")
            self.assertIn("repeat the full request with the time and AM or PM", spoken[0])
            self.assertIn("day and full time", spoken[1])
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["playback_evidence"], "unavailable")
        self.assertEqual(self.actions(), [])
        self.assertEqual(http.calls, [])
        with self.store.read_db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM messages WHERE role='assistant'").fetchone())

    def test_correct_approved_calendar_window_during_same_call(self):
        self.stream_text_clock_answer("period", "before", correct=True)

    def test_spoken_calendar_correction_fences_claimed_worker_before_issue(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="before-issue")

    def test_spoken_calendar_correction_reconciles_after_provider_acceptance(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="after-acceptance")

    def test_spoken_calendar_correction_recovers_a_rate_limited_write(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="after-rate-limit")

    def test_spoken_calendar_correction_checks_for_unreserved_write_after_issue(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="after-issue")

    def test_spoken_calendar_correction_uses_proof_after_google_reserves(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="after-reserve")

    def test_spoken_calendar_restatement_updates_booking_verified_during_readback(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="before-repeat")

    def test_spoken_calendar_restatement_reports_stale_review_without_overwriting(self):
        self.stream_text_clock_answer("period", "before", correct=True, race="stale-review")

    def test_new_rcs_review_preserves_outside_edits_after_stale_phone_update(self):
        self.stream_text_clock_answer(
            "period", "before", correct=True, race="stale-review", refresh_stale="approve"
        )

    def test_stale_calendar_refresh_clarifies_an_outside_time_change(self):
        self.stream_text_clock_answer(
            "period", "before", correct=True, race="stale-review", refresh_stale="clock-changed"
        )

    def test_stale_calendar_refresh_discards_read_when_google_is_disconnected(self):
        self.stream_text_clock_answer(
            "period", "before", correct=True, race="stale-review", refresh_stale="disconnected"
        )

    def test_stale_calendar_refresh_removes_saved_read_and_cancels_review_on_disconnect(self):
        self.stream_text_clock_answer(
            "period", "before", correct=True, race="stale-review", refresh_stale="disconnect-after-review"
        )

    def stale_calendar_guest_review(self, attendee_read, *, notice_order=None):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        self.model.plan["action"]["arguments"]["attendees"] = ["joe@example.test"]
        self.rcs_text(
            "book-with-guest",
            request.replace("invite Joe", "invite joe@example.test and send all updates"),
        )
        self.drain()
        [created] = self.actions()
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        receipt_index = len(texts)
        self.rcs_approve("approve-book-with-guest", created["id"])
        self.drain()
        self.assertEqual(self.store.task(created["id"])["state"], "verified")
        self.rcs_review_delivery(texts, receipt_index)
        self.pilot.reasoner = None

        begin = len(texts)
        self.now += 1
        self.rcs_text("propose-guest-reschedule", "Actually, Friday of that week, same time.")
        self.drain()
        _, stale = self.actions()
        self.assertEqual(self.store.task(stale["id"])["state"], "proposed")
        self.rcs_review_delivery(texts, begin)
        [event] = http.events.values()
        event["etag"] = '"outside-guest-edit"'
        if attendee_read == "changed":
            event["attendees"] = [{"email": "unreviewed@example.test"}]
        elif attendee_read == "incomplete":
            event["attendeesOmitted"] = True
        else:
            event["attendees"] = [
                {
                    "email": "joe@example.test",
                    "responseStatus": "accepted",
                    "optional": True,
                    "comment": "Private guest note",
                }
            ]
        self.now += 1
        self.rcs_approve("approve-old-guest-reschedule", stale["id"])
        self.drain()
        self.assertEqual(self.store.task(stale["id"])["error"], "calendar-version-changed")
        self.assertEqual(http.patch_count, 0)
        before = len(http.calls)
        first_reply = len(texts)
        self.now += 1
        self.rcs_text("refresh-guest-reschedule", f"REVISE {stale['id']}: Friday of that week, same time.")
        if notice_order is not None:
            self.finish_stale_guest_review_in_order(notice_order, http, texts, first_reply, stale["id"])
        self.drain()
        expected_reads = 1 if notice_order in {None, "failed-outbox"} else 2
        self.assertEqual([method for method, _, _ in http.calls[before:]], ["GET"] * expected_reads)
        self.assertEqual((http.create_count, http.patch_count, len(self.model.contexts)), (1, 0, 1))
        return http, texts, first_reply

    def finish_stale_guest_review_in_order(self, notice_order, http, texts, first_reply, stale_id):
        from imperium.pilot.privacy import require_sms_submission

        refresh = self.store.claim()
        self.assertEqual(refresh["kind"], "revision_reconcile")
        if notice_order == "failed-outbox":
            self.pilot._run_task(refresh)
            with self.store.db() as db:
                changed = db.execute(
                    "UPDATE tasks SET state='failed',error='fixture-terminal-send-failure' "
                    "WHERE parent=? AND kind='sms' AND state='waiting'",
                    (refresh["id"],),
                ).rowcount
                self.assertEqual(changed, 1)
            return

        # This account's worker is serial. A retry delay allows the owner turn
        # to observe a genuinely pending read using the regular scheduler.
        http.override = lambda *_: Response(status=429)
        self.pilot._run_task(refresh)
        retry = self.store.task(refresh["id"])
        self.assertEqual(retry["state"], "waiting")
        paused_until = self.now + 30
        if notice_order == "queued":
            self.store.set_preferences(
                "owner", {"temporary_restriction": {"channels": ["sms"], "until": paused_until}}
            )
        self.assertTrue(self.pilot.run_once())
        if notice_order == "sent":
            self.assertTrue(self.pilot.run_once())
            [progress] = texts[first_reply:]
            self.assertIn("I'm checking the current booking", progress["text"])
        if notice_order == "reserved":
            progress = self.store.claim()
            self.assertEqual(progress["kind"], "sms")
            self.assertTrue(self.store.prepare_sms(progress)["allowed"])
            self.now += 1
            self.rcs_text(
                "replace-pending-refresh", f"REVISE {stale_id}: Friday December 4, 2026, same time."
            )
            self.assertEqual(self.store.task(refresh["id"])["state"], "cancelled")
            with self.assertRaisesRegex(ProviderError, "work-notice-stale"):
                require_sms_submission(self.store, self.pilot.local_token_store, progress)
            self.store.finish(progress, "failed", error="work-notice-stale")
        else:
            self.now = retry["due"]
            self.assertTrue(self.pilot.run_once())
            self.assertEqual(self.store.task(refresh["id"])["state"], "failed")
            if notice_order == "queued":
                self.assertEqual(texts[first_reply:], [])
                self.now = paused_until + 1

    def test_stale_guest_calendar_refresh_preserves_rsvp_with_a_fresh_approval(self):
        http, texts, first_reply = self.stale_calendar_guest_review("same")
        self.assertEqual(len(texts[first_reply:]), 1)
        _, _, fresh = self.actions()
        proposal = self.store.task(fresh["id"])
        self.assertEqual(proposal["state"], "proposed")
        self.assertIsNone(proposal["approved_until"])
        args = proposal["args"]["arguments"]
        self.assertEqual(args["etag"], '"outside-guest-edit"')
        self.assertEqual(args["attendees"], ["joe@example.test"])
        self.assertEqual(args["send_updates"], "all")
        self.assertEqual(args["start"], "2026-12-04T14:00:00-06:00")
        review = "".join(item["text"] for item in texts[first_reply:])
        self.assertIn("joe@example.test", review)
        self.assertNotIn("Private guest note", review)
        self.assertIn("APPROVE " + fresh["id"], review)

        self.now += 1
        self.rcs_approve("early-fresh-guest-review", fresh["id"])
        self.drain()
        self.assertEqual(self.store.task(fresh["id"])["state"], "proposed")
        self.assertEqual(http.patch_count, 0)
        self.rcs_review_delivery(texts, first_reply)
        self.now += 1
        self.rcs_approve("approved-fresh-guest-review", fresh["id"])
        self.drain()
        self.assertEqual(self.store.task(fresh["id"])["state"], "verified")
        self.assertEqual(http.patch_count, 1)
        [event] = http.events.values()
        self.assertEqual(event["start"]["dateTime"], args["start"])
        self.assertEqual(event["end"]["dateTime"], args["end"])
        self.assertEqual(event["attendees"][0]["responseStatus"], "accepted")
        self.assertTrue(event["attendees"][0]["optional"])
        [wire] = [options for method, _, options in http.calls if method == "PATCH"]
        self.assertEqual(wire["headers"]["If-Match"], '"outside-guest-edit"')
        self.assertEqual(wire["params"], {"sendUpdates": "all"})
        self.assertNotIn("attendees", wire["json"])
        followups = "".join(item["text"] for item in texts[first_reply:])
        self.assertIn("Confirmed in Google Calendar", followups)
        self.assertNotIn("Private guest note", followups)

    def test_stale_guest_calendar_refresh_holds_changed_guests_for_confirmation(self):
        http, texts, first_reply = self.stale_calendar_guest_review("changed")
        self.assertEqual(len(self.actions()), 2)
        self.assertEqual(len(texts[first_reply:]), 1)
        reply = "".join(item["text"] for item in texts[first_reply:])
        self.assertIn("guest list changed", reply)
        self.assertNotIn("unreviewed@example.test", reply)
        self.assertNotIn("APPROVE ", reply)
        self.assertEqual(http.patch_count, 0)

    def test_stale_guest_calendar_refresh_holds_an_incomplete_guest_read(self):
        http, texts, first_reply = self.stale_calendar_guest_review("incomplete")
        self.assertEqual(len(self.actions()), 2)
        self.assertEqual(len(texts[first_reply:]), 1)
        self.assertNotIn("APPROVE ", "".join(item["text"] for item in texts[first_reply:]))
        self.assertEqual(http.patch_count, 0)

    def test_stale_guest_calendar_refresh_acknowledges_a_pending_read(self):
        http, texts, first_reply = self.stale_calendar_guest_review("changed", notice_order="sent")
        progress, outcome = [item["text"] for item in texts[first_reply:]]
        self.assertIn("I'm checking the current booking", progress)
        self.assertIn("guest list changed", outcome)
        self.assertEqual(http.patch_count, 0)

    def test_stale_guest_calendar_refresh_withholds_a_queued_progress_reply(self):
        http, texts, first_reply = self.stale_calendar_guest_review("incomplete", notice_order="queued")
        [outcome] = texts[first_reply:]
        self.assertIn("change is on hold", outcome["text"])
        history = self.store.history("owner", for_reasoning=True)
        self.assertFalse(any("I'm checking the current booking" in item["content"] for item in history))
        self.assertEqual(http.patch_count, 0)

    def test_stale_guest_calendar_refresh_withholds_a_reserved_progress_reply(self):
        http, texts, first_reply = self.stale_calendar_guest_review("changed", notice_order="reserved")
        [outcome] = texts[first_reply:]
        self.assertIn("guest list changed", outcome["text"])
        self.assertEqual(http.patch_count, 0)

    def test_stale_guest_calendar_refresh_replies_when_the_outbox_has_definitely_failed(self):
        http, texts, first_reply = self.stale_calendar_guest_review(
            "incomplete", notice_order="failed-outbox"
        )
        [fallback] = texts[first_reply:]
        self.assertIn("change is on hold", fallback["text"])
        self.assertEqual(http.patch_count, 0)

    def finish_refreshed_clock_review(self, texts, http, stale_id, scenario):
        begin = len(http.calls)
        first_reply = len(texts)
        self.now += 1
        request = f"REVISE {stale_id}: Saturday of that week, same time."
        if scenario in {"clock-changed", "plain-approve"}:
            request = "Actually, Saturday of that week, same time."
        if scenario == "clock-changed":
            (current,) = http.events.values()
            current["start"]["dateTime"] = "2026-12-04T16:00:00-06:00"
            current["end"]["dateTime"] = "2026-12-04T17:00:00-06:00"
        elif scenario == "disconnected":
            http.before = lambda: self.pilot.local_token_store.revoke("owner")
        self.rcs_text("refresh-stale-calendar", request)
        self.drain()
        self.assertEqual([method for method, _, _ in http.calls[begin:]], ["GET"])
        if scenario in {"clock-changed", "disconnected"}:
            self.assertEqual(len(self.actions()), 2)
            self.assertEqual(http.patch_count, 0)
            new_messages = "".join(item["text"] for item in texts[first_reply:])
            self.assertNotIn("APPROVE ", new_messages)
            if scenario == "clock-changed":
                self.assertIn("exact date, time and time zone", new_messages)
            else:
                self.assertNotIn("Rehearsal changed externally", new_messages)
                with self.store.read_db() as db:
                    self.assertFalse(
                        db.execute(
                            "SELECT 1 FROM tasks WHERE kind='revision_reconcile' "
                            "AND json_extract(result,'$.calendar_snapshot') IS NOT NULL"
                        ).fetchone()
                    )
            return None
        self.assertEqual(self.store.task(stale_id)["state"], "failed")
        self.assertEqual(self.store.task(stale_id)["error"], "calendar-version-changed")
        _, _, fresh = self.actions()
        proposal = self.store.task(fresh["id"])
        self.assertEqual(proposal["state"], "proposed")
        self.assertIsNone(proposal["approved_until"])
        self.assertEqual(proposal["args"]["name"], "calendar.update")
        payload = proposal["args"]["arguments"]
        (current,) = http.events.values()
        self.assertEqual(payload["event_id"], current["id"])
        self.assertEqual(payload["etag"], current["etag"])
        self.assertEqual(payload["summary"], current["summary"])
        self.assertNotIn("description", payload)
        review_index = next(
            i for i in range(first_reply, len(texts)) if "APPROVE " + fresh["id"] in texts[i]["text"]
        )
        self.assertIn("Rehearsal changed externally", texts[review_index]["text"])
        self.assertIn("2026-12-05T15:00:00-06:00", texts[review_index]["text"])
        before_approval = len(http.calls)
        self.now += 1
        self.rcs_approve("before-refreshed-review-delivery", fresh["id"])
        self.drain()
        self.assertEqual(self.store.task(fresh["id"])["state"], "proposed")
        self.assertEqual(len(http.calls), before_approval)
        self.rcs_review_delivery(texts[: review_index + 1], review_index)
        if scenario == "disconnect-after-review":
            with self.store.read_db() as db:
                snapshot = db.execute(
                    "SELECT result FROM tasks WHERE kind='revision_reconcile' "
                    "AND json_type(result,'$.calendar_snapshot')='object'"
                ).fetchone()
            self.assertEqual(json.loads(snapshot[0])["calendar_snapshot"]["etag"], '"outside-edit"')
            self.pilot.local_token_store.revoke("owner")
            self.pilot.sync_google_disconnect("owner")
            self.now += 1
            self.rcs_approve("approve-revoked-refreshed-review", fresh["id"])
            self.drain()
            self.assertEqual(self.store.task(fresh["id"])["state"], "cancelled")
            self.assertEqual(len(http.calls), before_approval)
            with self.store.read_db() as db:
                self.assertFalse(
                    db.execute(
                        "SELECT 1 FROM tasks WHERE kind='revision_reconcile' "
                        "AND json_type(result,'$.calendar_snapshot')='object'"
                    ).fetchone()
                )
            return None
        receipt_index = len(texts)
        self.now += 1
        self.rcs_approve("approve-refreshed-clock", fresh["id"])
        self.drain()
        self.assertTrue(self.store.task(fresh["id"])["result"]["verified"])
        self.assertEqual((http.create_count, http.patch_count), (1, 1))
        (saved,) = http.events.values()
        self.assertEqual(saved["id"], current["id"])
        self.assertEqual(saved["start"]["dateTime"], "2026-12-05T15:00:00-06:00")
        self.assertEqual(saved["summary"], "Rehearsal changed externally")
        self.assertEqual(saved["description"], "An outside edit to the location notes.")
        (patch_request,) = [options for method, _, options in http.calls[begin:] if method == "PATCH"]
        self.assertEqual(patch_request["headers"]["If-Match"], '"outside-edit"')
        receipt = "".join(item["text"] for item in texts[receipt_index:])
        self.assertIn("Confirmed in Google Calendar", receipt)
        self.assertIn("Sat, Dec 5, 2026", receipt)
        self.rcs_review_delivery(texts, receipt_index)
        return receipt

    @contextmanager
    def calendar_worker_at(self, http, action_id, race):
        reached, release = threading.Event(), threading.Event()
        mark_issuing, request = self.store.mark_issuing, http.request
        tokens = self.pilot.local_token_store

        def pause():
            reached.set()
            self.assertTrue(release.wait(30), "Calendar worker was never released")

        def around_issue(task):
            target = task["id"] == action_id
            if target and race == "before-issue":
                pause()
            issuing = mark_issuing(task)
            if target and race == "after-issue" and issuing:
                pause()
            return issuing

        def after_response(method, url, **options):
            create = method == "POST" and url.endswith("/events")
            if create and race == "after-rate-limit":
                http.override = lambda *_: Response(status=429)
            result = request(method, url, **options)
            if create:
                pause()
            return result

        def after_reservation(account_id, operation_id, digest, **options):
            result = reserve(account_id, operation_id, digest, **options)
            if operation_id == action_id and options.get("reserve") and result["state"] == "new":
                pause()
            return result

        self.assertTrue(self.pilot.run_once())  # Send the already queued approval acknowledgment.
        if race == "after-reserve":
            reserve = tokens.operation
            hook = patch.object(tokens, "operation", after_reservation)
        elif race in {"after-acceptance", "after-rate-limit"}:
            hook = patch.object(http, "request", after_response)
        else:
            hook = patch.object(self.store, "mark_issuing", around_issue)
        with hook, ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_once)

            def finish():
                release.set()
                self.assertTrue(worker.result(timeout=4))

            try:
                self.assertTrue(reached.wait(4), "Calendar worker missed the chosen boundary")
                live = self.store.task(action_id)
                self.assertEqual(live["state"], "running")
                self.assertEqual(live["stage"], "ready" if race == "before-issue" else "issuing")
                yield finish
            finally:
                finish()

    def stream_text_clock_answer(
        self,
        kind,
        delivery,
        *,
        native=None,
        answer=None,
        period="pm",
        correct=False,
        race=None,
        refresh_stale=None,
    ):
        if kind == "period":
            original = "Schedule Rehearsal on 2026-12-04 at three for one hour."
            prompt, answer = PERIOD_QUESTION_REPLY, answer or "P M."
            operation = "calendar.create"
            hours = ("03", "04") if period == "am" else ("15", "16")
            expected = tuple(f"2026-12-04T{hour}:00:00-06:00" for hour in hours)
        else:
            original = "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
            prompt, answer = CLOCK_QUESTION_REPLY, "From two p m to two thirty p m."
            operation = "calendar.availability"
            expected = ("2026-12-04T14:00:00-06:00", "2026-12-04T14:30:00-06:00")
        texts = self.rcs_review_route()
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        self.rcs_text("clock-question-source", original)
        self.drain()
        (question,) = texts
        self.assertEqual(question["text"], prompt)
        self.assertEqual(self.store.task(question["tag"])["state"], "submitted")
        self.assertEqual(self.actions(), [])
        self.assertEqual(http.calls, [])

        def deliver_question():
            self.now += 1
            self.rcs_review_delivery(texts, 0)

        if delivery == "before":
            deliver_question()
        self.now += 1
        rendered, spoken = [], []
        capture_started = threading.Event()
        receive = _Call.receive
        finish_before_repeat = race in {"before-repeat", "stale-review"}
        interrupt_fixture = finish_before_repeat and native is None
        disconnected = refresh_stale in {"disconnected", "disconnect-after-review"}
        weak = "Actually Monday of that week, same time."

        class Decoder(SpeechFixture):
            def flush(self):
                self.word_confidences = (0.3 if self.text == weak else 0.99,) * len(self.text.split())
                return self.text

        def observe_capture(call, frame):
            receive(call, frame)
            if call.capture is not None:
                capture_started.set()

        def deliver_during_answer():
            self.assertTrue(capture_started.wait(2))
            deliver_question()

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            samples = 24000 if interrupt_fixture and len(spoken) == 1 else 320
            audio = native.synthesize(reply, token) if native is not None else b"\x08" * samples
            rendered.append(audio)
            return audio

        def hear(client, index):
            received = bytearray()
            await_clear = interrupt_fixture and index == 1
            while len(rendered) <= index or len(received) < len(rendered[index]):
                packet = json.loads(client.recv(timeout=6))
                if index and packet == {"eventType": "clear"}:
                    await_clear = False
                    continue
                self.assertEqual(packet["eventType"], "playAudio")
                if not await_clear:
                    received.extend(base64.b64decode(packet["media"]["payload"], validate=True))
                if interrupt_fixture and index == 0:
                    self.assertTrue(rendered[0].startswith(received))
                    return
            self.assertEqual(received, rendered[index])

        with (
            patch.object(_Call, "receive", observe_capture) if delivery == "during" else nullcontext(),
            self.stream_speech(
                (lambda: native.decoder)
                if native is not None
                else lambda: Decoder(
                    {
                        b"\xa0": answer,
                        b"\x90": "Actually, Saturday of that week, same time.",
                        b"\x91": weak,
                        b"\x92": "Any update on that?",
                    }
                ),
                synthesize,
                simulated_source=native is None,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            audio = native.audio if native is not None else b"\xa0" * (160 * 22)
            send(audio, during_speech=deliver_during_answer if delivery == "during" else None)
            hear(client, 0)
            if correct:
                (old,) = self.actions()
                self.drain()
                self.assertEqual(len(texts), 2)
                self.assertTrue(all(value in texts[1]["text"] for value in expected))
                self.rcs_review_delivery(texts, 1)
                self.now += 1
                self.rcs_approve("approve-original-clock-action", old["id"])
                self.drain(stop=lambda: self.store.task(old["id"])["state"] == "waiting")
                self.assertGreater(self.store.task(old["id"])["approved_until"], self.now)
                self.assertEqual(http.calls, [])

                held_at = "after-acceptance" if finish_before_repeat else race
                accepted = held_at == "after-acceptance"
                rejected = held_at == "after-rate-limit"
                reconcile = race in {"after-issue", "after-reserve", "after-acceptance", "after-rate-limit"}
                initial_receipt = None
                old_work = self.calendar_worker_at(http, old["id"], held_at) if held_at else nullcontext()
                with old_work as finish:
                    self.assertEqual(http.create_count, int(accepted))
                    self.assertEqual(http.patch_count, 0)
                    if accepted:
                        (prior_event,) = http.events.values()
                        self.assertEqual(
                            (prior_event["start"]["dateTime"], prior_event["end"]["dateTime"]), expected
                        )
                        original_event_id = prior_event["id"]
                        accepted_requests = len(http.calls)
                    self.now += 1
                    first = b"\x91" if interrupt_fixture else b"\x90"
                    send(native.correction_audio if native is not None else first * (160 * 22))
                    try:
                        hear(client, 1)
                    except Exception as error:
                        host.done.wait(1)
                        raise AssertionError((host.report, spoken)) from error
                    asked_to_repeat = spoken[-1] == render_event("transcript_readback", channel="voice")
                    if finish_before_repeat:
                        self.assertTrue(asked_to_repeat, spoken)
                    if asked_to_repeat:
                        self.assertEqual(
                            self.store.task(old["id"])["state"], "running" if race else "waiting"
                        )
                        self.assertEqual(len(self.actions()), 1)
                        self.assertEqual(http.create_count, int(accepted))
                        self.assertEqual(http.patch_count, 0)
                        if finish_before_repeat:
                            first_receipt = len(texts)
                            finish()
                            self.assertTrue(self.store.task(old["id"])["result"]["verified"])
                            self.assertEqual(len(self.actions()), 1)
                            self.drain()
                            initial_receipt = "".join(item["text"] for item in texts[first_receipt:])
                            self.assertIn("Fri, Dec 4, 2026", initial_receipt)
                            self.assertIn("Confirmed in Google Calendar", initial_receipt)
                            self.rcs_review_delivery(texts, first_receipt)
                        self.now += 1
                        send(native.restatement_audio if native is not None else b"\x90" * (160 * 22))
                        hear(client, 2)
                    if reconcile:
                        self.assertEqual(
                            spoken[-1], render_event("calendar_correction_checking", channel="voice")
                        )
                        self.assertEqual(len(self.actions()), 1)
                        [revision] = self.store.status("owner")["revisions"]
                        self.assertEqual(revision["state"], "reconcile-required")
                    elif not accepted:
                        self.assertEqual(self.store.task(old["id"])["state"], "cancelled", spoken)
                    else:
                        self.assertEqual(self.store.task(old["id"])["state"], "verified", spoken)
                        self.assertIn("original booking", spoken[-1])
                        self.assertIn("exact update", spoken[-1])
                old_state = "verified" if accepted else "failed" if rejected else "cancelled"
                if reconcile:
                    self.assertEqual(self.store.task(old["id"])["state"], "uncertain")
                    if rejected:
                        self.assertEqual(
                            self.pilot.local_token_store.rate_limited_operation_ids("owner", [old["id"]]),
                            {old["id"]},
                        )
                    self.drain()
                    self.assertEqual(self.store.task(old["id"])["state"], old_state)
                if rejected:
                    original = self.store.task(old["id"])
                    self.assertEqual(original["error"], "google-rate-limited")
                    self.assertEqual(original["result"], {"dispatch": "rate-limited"})
                    self.assertIsNone(original["approved_until"])
                    self.assertEqual([method for method, _, _ in http.calls], ["GET", "POST"])
                    self.assertEqual(http.events, {})
                elif accepted:
                    recovered_requests = http.calls[accepted_requests:]
                    self.assertTrue(recovered_requests)
                    self.assertTrue(all(method == "GET" for method, _, _ in recovered_requests))
                else:
                    expected_reads = (
                        ["GET"] if race in {"before-issue", "after-issue", "after-reserve"} else []
                    )
                    self.assertEqual([method for method, _, _ in http.calls], expected_reads)
                    if reconcile:
                        expected_error = (
                            "google-write-not-submitted"
                            if race == "after-reserve"
                            else "no-connector-write-reservation"
                        )
                        self.assertEqual(self.store.task(old["id"])["error"], expected_error)
                _, replacement = self.actions()
                self.assertEqual(replacement["state"], "proposed", spoken)
                task = self.store.task(replacement["id"])
                self.assertIsNone(task["approved_until"])
                self.assertEqual(task["args"]["name"], "calendar.update" if accepted else "calendar.create")
                if accepted:
                    self.assertEqual(task["args"]["arguments"]["event_id"], original_event_id)
                    self.assertEqual(task["args"]["arguments"]["etag"], '"v1"')
                expected = tuple(value.replace("2026-12-04", "2026-12-05") for value in expected)
                self.drain()
                review_index = next(
                    i for i, item in enumerate(texts) if "APPROVE " + replacement["id"] in item["text"]
                )
                self.assertTrue(all(value in texts[review_index]["text"] for value in expected))
                prior_requests = len(http.calls)

                self.now += 1
                self.rcs_approve("replay-original-clock-action", old["id"])
                self.rcs_approve("approve-undelivered-replacement", replacement["id"])
                self.drain()
                self.assertEqual(self.store.task(old["id"])["state"], old_state)
                self.assertEqual(self.store.task(replacement["id"])["state"], "proposed")
                self.assertEqual(len(http.calls), prior_requests)

                self.rcs_review_delivery(texts[: review_index + 1], review_index)
                self.now += 1
                receipt_index = len(texts)
                if race == "stale-review":
                    (prior_event,) = http.events.values()
                    prior_event.update(
                        etag='"outside-edit"',
                        summary="Rehearsal changed externally",
                        description="An outside edit to the location notes.",
                    )
                self.rcs_approve("approve-corrected-clock-action", replacement["id"])
                self.drain()
                self.assertEqual(http.create_count, 1)
                (saved,) = http.events.values()
                outcome = self.store.task(replacement["id"])
                receipt = "".join(item["text"] for item in texts[receipt_index:])
                if race == "stale-review":
                    self.assertEqual(outcome["state"], "failed")
                    self.assertEqual(outcome["error"], "calendar-version-changed")
                    self.assertEqual(http.patch_count, 0)
                    self.assertEqual(saved["summary"], "Rehearsal changed externally")
                    self.assertEqual(saved["start"]["dateTime"], "2026-12-04T15:00:00-06:00")
                    self.assertIn("changed in Google Calendar", receipt)
                    self.assertIn("new review", receipt)
                    self.assertNotIn("Confirmed in Google Calendar", receipt)
                    stale_requests = len(http.calls)
                    self.now += 1
                    self.rcs_approve("replay-stale-clock-approval", replacement["id"])
                    self.drain()
                    self.assertEqual(len(http.calls), stale_requests)
                else:
                    self.assertTrue(outcome["result"]["verified"])
                    self.assertEqual(http.patch_count, int(accepted))
                    self.assertEqual((saved["start"]["dateTime"], saved["end"]["dateTime"]), expected)
                    self.assertEqual(saved["summary"], "Rehearsal")
                    self.assertIn("Google Calendar", receipt)
                    self.assertIn("Sat, Dec 5, 2026", receipt)
                self.assertEqual(self.payloads, [])
                self.rcs_review_delivery(texts, receipt_index)
                if finish_before_repeat:
                    self.assertEqual(self.model.contexts, [])
                    provider_requests = len(http.calls)
                    self.now += 1
                    send(native.status_audio if native is not None else b"\x92" * (160 * 22))
                    hear(client, 3)
                    self.assertEqual(len(http.calls), provider_requests)
                    if race == "stale-review":
                        self.assertEqual(spoken[-1], render_event("calendar_review_stale", channel="voice"))
                    else:
                        self.assertIn("Google Calendar last confirmed", spoken[-1])
                        self.assertIn("Saturday, December 5th, 2026", spoken[-1])
                fresh_receipt = (
                    self.finish_refreshed_clock_review(texts, http, replacement["id"], refresh_stale)
                    if refresh_stale
                    else None
                )

            stop_media()
            if not disconnected:
                client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))

        self.assertEqual(
            host.report["outcome"], "call-ended-by-fence" if disconnected else "carrier-stop", host.report
        )
        self.assertEqual(self.model.contexts, [])
        with self.store.read_db() as db:
            transcripts = db.execute(
                "SELECT content FROM messages WHERE account_id='owner' AND role='user' "
                "AND event_id LIKE 'local-voice:%' ORDER BY id"
            ).fetchall()
        if correct:
            if not disconnected:
                self.assertEqual(len(transcripts), 3 if finish_before_repeat else 2)
            return {
                "transcripts": [row[0] for row in transcripts],
                "spoken": spoken,
                "requested_restatement": asked_to_repeat,
                "race": race,
                "original_state": self.store.task(old["id"])["state"],
                "original_error": self.store.task(old["id"])["error"],
                "fixture_writes": http.create_count + http.patch_count,
                "fixture_creates": http.create_count,
                "fixture_updates": http.patch_count,
                "original_receipt_before_repeat": initial_receipt,
                "replacement_state": outcome["state"],
                "fresh_receipt": fresh_receipt,
                "call_outcome": host.report["outcome"],
                "receipt": receipt,
            }
        self.assertEqual(http.calls, [])
        ((transcript,),) = transcripts
        result = {"transcript": transcript, "spoken": spoken[0], "review": None}
        if delivery != "before":
            self.assertEqual(self.actions(), [])
            self.assertIn("full time", spoken[0])
            return result
        (action,) = self.actions()
        self.assertEqual(action["state"], "proposed")
        task = self.store.task(action["id"])
        self.assertEqual(task["args"]["name"], operation)
        arguments = task["args"]["arguments"]
        fields = ("start", "end") if kind == "period" else ("time_min", "time_max")
        self.assertEqual(tuple(arguments[key] for key in fields), expected)
        if kind == "period":
            self.assertEqual(arguments["summary"], "Rehearsal")
        self.assertTrue(task["args"]["approval_required"])
        self.assertIsNone(task["approved_until"])
        self.drain()
        (_, review) = texts
        self.assertTrue(all(value in review["text"] for value in expected))
        self.assertEqual(http.calls, [])
        self.rcs_review_delivery(texts, 1)
        self.now += 1
        self.rcs_approve("approve-clock-action", action["id"])
        self.drain()
        self.assertTrue(self.store.task(action["id"])["result"]["verified"])
        if kind == "period":
            self.assertEqual(http.create_count, 1)
            (saved,) = http.events.values()
            self.assertEqual((saved["start"]["dateTime"], saved["end"]["dateTime"]), expected)
            self.assertEqual(saved["summary"], "Rehearsal")
        else:
            self.assertEqual(http.create_count, 0)
            ((method, url, options),) = http.calls
            self.assertEqual((method, url.rsplit("/", 1)[1]), ("POST", "freeBusy"))
            self.assertEqual(options["json"]["items"], [{"id": "primary"}])
            self.assertEqual((options["json"]["timeMin"], options["json"]["timeMax"]), expected)
        receipt = "".join(item["text"] for item in texts[2:])
        self.assertIn("Google Calendar" if kind == "period" else "I checked your selected calendars", receipt)
        self.rcs_review_delivery(texts, 2)
        self.assertEqual(self.payloads, [])
        return result | {"review": arguments, "fixture_writes": http.create_count, "receipt": receipt}

    def test_opening_comparison_asks_for_fresh_words_before_bound_review(self):
        calls = []

        def alternate(pcm, cancelled):
            calls.append(len(pcm))
            return "actually thursday of that week" if len(calls) == 1 else "actually friday of that week"

        result = self.stream_pending_restatement(readback_decoder=alternate)
        self.assertEqual(
            [row["opening_comparison"] for row in result["timing"] if "opening_comparison" in row],
            ["opening-disagreement", "agree"],
        )
        self.assertEqual(result["fixture_calendar_writes"], 1)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(0 < size <= 6 * 32000 for size in calls))

    def test_opening_comparison_timeout_keeps_only_primary_words(self):
        self.stream_opening_comparison_deadline(new_speech=False)

    def test_opening_comparison_discards_result_after_new_speech(self):
        self.stream_opening_comparison_deadline(new_speech=True)

    def stream_opening_comparison_deadline(self, *, new_speech):
        opening = "Tell me something."
        weak = "Check the studio today."
        primary = "Could you check whether the studio is free?"
        fresh = "Tell me one more thing."
        self.model.plan = {"reply": "I'm listening.", "action": None}
        decode_started, decode_cancelled = threading.Event(), threading.Event()
        calls = []
        spoken = []

        class Decoder(SpeechFixture):
            def flush(self):
                self.word_confidences = tuple(0.3 if self.text == weak else 0.99 for _ in self.text.split())
                return self.text

        def alternate(pcm, cancelled):
            calls.append(len(pcm))
            if len(calls) > 1:
                return fresh
            decode_started.set()
            if cancelled.wait(5):
                decode_cancelled.set()
            return "Check whether the studio is free."

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            if len(spoken) == 1:
                return b"\x08" * (70 * 320)
            return bytes([32 + len(spoken)]) * 320

        def hear(client, marker):
            for _ in range(80):
                event = json.loads(client.recv(timeout=5))
                if (
                    event["eventType"] == "playAudio"
                    and base64.b64decode(event["media"]["payload"]) == marker * 320
                ):
                    return
            self.fail("Expected audio was not submitted")

        with (
            self.stream_speech(
                lambda: Decoder({b"\xa0": opening, b"\x90": weak, b"\x84": primary, b"\x87": fresh}),
                synthesize,
                simulated_source=True,
                readback_decoder=alternate,
                compare_readback_opening=True,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (160 * 14))
            hear(client, b"\x08")
            send(b"\x90" * (160 * 24))
            hear(client, b"\x22")
            self.assertEqual(spoken[1], render_event("transcript_readback", channel="voice"))
            send(b"\xff" * (160 * 23) + b"\x84" * (160 * 20))
            self.assertTrue(decode_started.wait(4))
            if new_speech:
                send(b"\x87" * (160 * 20))
            hear(client, b"\x23")
            self.assertTrue(decode_cancelled.wait(1))
            self.assertEqual(
                spoken,
                ["I'm listening.", render_event("transcript_readback", channel="voice"), "I'm listening."],
            )
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))

        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(
            [row["opening_comparison"] for row in host.report["timing"] if "opening_comparison" in row],
            ["agree" if new_speech else "timeout"],
        )
        with self.store.db() as db:
            turns = [
                row[0]
                for row in db.execute(
                    "SELECT content FROM messages WHERE event_id LIKE 'local-voice:%' AND role='user' ORDER BY id"
                )
            ]
        self.assertEqual(turns, [opening, fresh if new_speech else primary])
        self.assertEqual(self.actions(), [])
        self.assertEqual(len(calls), 2 if new_speech else 1)

    def stream_pending_restatement(self, native=None, *, readback_decoder=None, quiet_first=False):
        texts = self.rcs_review_route()
        http = self.calendar_fixture()
        opening = "Preview style Butler."
        pending = "Schedule Radio practice for Thursday, December 3, 2026 from 3 PM to 4 PM."
        weak = "actually saturday of that week"
        correction = "wait actually friday of that week"
        clipped_text = "actually friday of that we"
        clipped = native is not None and native.clipped
        repeat = render_event("transcript_readback", channel="voice")
        repeat_louder = render_event("transcript_readback_retry", channel="voice")
        rephrase = render_event("transcript_readback_rephrase", channel="voice")
        spoken, rendered, received = [], [], []
        preview_received = bytearray()
        returned_preview = getattr(native, "returned_preview", None)
        presented_initial = None
        repeat_inputs = (b"\x90", b"\x85") if native else (b"\x90", b"\x85", b"\x86")
        if clipped:
            repeat_inputs = ()
            correction = "schedule radio practice friday this week from three pm to four pm"
            self.model.plan = {
                "reply": "",
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.create",
                        "day": {"kind": "date", "value": "2026-12-04"},
                        "start_time": "15:00",
                        "end_time": "16:00",
                        "timezone": "America/Chicago",
                        "calendar_id": "primary",
                        "summary": "Radio practice",
                        "send_updates": "none",
                    },
                },
            }

        class Decoder(SpeechFixture):
            def flush(self):
                self.word_confidences = tuple(0.3 if self.text == weak else 0.99 for _ in self.text.split())
                return self.text

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            audio = (
                native.synthesize(reply, token)
                if native
                else b"\x08" * (16000 if len(spoken) == 1 and not quiet_first else 320)
            )
            rendered.append(audio)
            return audio

        def receive(client, index, *, done=True, minimum_samples=0):
            chunks = bytearray()
            clears = 0
            for _ in range(300):
                message = json.loads(client.recv(timeout=5))
                if message["eventType"] == "clear":
                    chunks.clear()
                    clears += 1
                    continue
                packet = base64.b64decode(message["media"]["payload"], validate=True)
                if index == 0 or (index == 1 and not quiet_first and not clears):
                    preview_received.extend(packet)
                if index == 1 and not quiet_first and not clears:
                    continue
                chunks.extend(packet)
                if (not done and len(chunks) >= minimum_samples) or (
                    done and len(rendered) > index and len(chunks) >= len(rendered[index])
                ):
                    self.assertTrue(rendered[index].startswith(chunks), spoken)
                    received.append(len(chunks))
                    return clears
            self.fail("Expected a complete reply")

        with (
            self.stream_speech(
                (lambda: native.decoder)
                if native
                else lambda: Decoder(
                    {
                        b"\xa0": opening,
                        b"\x90": weak,
                        b"\x85": "yes",
                        b"\x86": weak,
                        b"\x84": correction,
                        b"\x87": "actually friday of that week",
                    }
                ),
                synthesize,
                simulated_source=native is None,
                readback_decoder=readback_decoder,
                compare_readback_opening=readback_decoder is not None,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def say(code, *, quiet=False):
                nonlocal presented_initial
                audio = native.audio[code] if native else code * (160 * 20)
                if code == b"\x90" and returned_preview is not None:
                    audio = returned_preview(bytes(preview_received[:5120]), audio)
                    presented_initial = sha256(audio).hexdigest()
                prelude = b"\xff" * 6400 if quiet else b""
                send(prelude + audio + b"\xff" * (-len(audio) % 160))

            say(b"\xa0")
            receive(
                client,
                0,
                done=quiet_first,
                minimum_samples=5120 if returned_preview is not None else 0,
            )
            self.assertEqual(spoken[0], preview_profile("butler"))
            self.rcs_text("pending-before-repeat", pending)
            with self.store.db() as db:
                (source,) = db.execute("SELECT event_id FROM messages WHERE content=?", (pending,)).fetchone()
            original = identity("owner", "conversation", source)

            def assert_no_review():
                self.assertEqual(self.actions(), [])
                self.assertEqual(texts, [])
                self.assertEqual(http.create_count, 0)
                self.assertEqual(self.model.contexts, [])

            review_index = None
            readbacks = 0
            for index, code in enumerate(repeat_inputs, start=1):
                say(code, quiet=quiet_first or index > 1)
                self.assertEqual(receive(client, index), int(index == 1 and not quiet_first), host.report)
                if index == 1 and returned_preview is not None and spoken[index] != repeat:
                    self.assertIn("The corrected Calendar request is ready for review", spoken[index])
                    review_index = index
                    break
                expected_prompt = repeat_louder if code == b"\x86" else repeat
                self.assertEqual(spoken[index], expected_prompt, (index, host.report))
                readbacks += 1
                self.assertEqual(self.store.task(original)["state"], "waiting")
                assert_no_review()
            if clipped:
                say(b"\x90")
                self.assertEqual(receive(client, 1), 1)
                self.assertIn("give me the full updated details", spoken[1])
                self.assertEqual(self.store.task(original)["state"], "cancelled")
                assert_no_review()
            repeated_restatement = False
            if review_index is None:
                say(b"\x84", quiet=True)
                review_index = 2 if clipped else len(repeat_inputs) + 1
                self.assertEqual(receive(client, review_index, done=not clipped), 0)
                repeated_restatement = bool(
                    (native or readback_decoder)
                    and not clipped
                    and spoken[review_index] in {repeat, repeat_louder, rephrase}
                )
                if repeated_restatement:
                    if readback_decoder is not None:
                        self.assertEqual(spoken[review_index], rephrase)
                    readbacks += 1
                    self.assertEqual(self.store.task(original)["state"], "waiting")
                    assert_no_review()
                    say(b"\x87", quiet=True)
                    correction = "actually friday of that week"
                    review_index += 1
                    self.assertEqual(receive(client, review_index, done=False), 0)
            self.assertIn("in your RCS thread", spoken[review_index])
            self.assertEqual(len(self.model.contexts), int(clipped))
            self.assertEqual(self.store.task(original)["state"], "cancelled")
            (action,) = self.actions()
            self.assertEqual(action["state"], "proposed")
            self.drain()
            (review,) = texts
            self.assertIn("2026-12-04T15:00:00-06:00", review["text"])
            self.assertIn("2026-12-04T16:00:00-06:00", review["text"])
            self.assertEqual(http.create_count, 0)
            self.rcs_review_delivery(texts, 0)
            self.now += 1
            self.rcs_approve("approve-after-repeat", action["id"])
            self.drain()
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))

        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["turns"], review_index + 1)
        self.assertEqual(
            [row["kind"] for row in host.report["timing"]].count("transcript-readback"),
            readbacks,
        )
        with self.store.db() as db:
            rows = db.execute(
                "SELECT content FROM messages WHERE event_id LIKE 'local-voice:%' AND role='user' ORDER BY id"
            ).fetchall()
        transcripts = ["preview style butler" if native else opening]
        if clipped:
            transcripts.append(clipped_text)
        if returned_preview is not None and not readbacks and rows[-1][0] == "actually friday of that week":
            # The return can mask the standalone Wait while leaving the exact repair intact.
            correction = rows[-1][0]
        self.assertEqual([row[0] for row in rows], [*transcripts, correction])
        self.assertEqual(http.create_count, 1)
        (event,) = http.events.values()
        self.assertEqual(event["start"]["dateTime"], "2026-12-04T15:00:00-06:00")
        self.assertEqual(event["end"]["dateTime"], "2026-12-04T16:00:00-06:00")
        self.assertTrue(self.store.task(action["id"])["result"]["verified"])
        followup = "".join(part["text"] for part in texts[1:])
        self.assertIn("Confirmed in Google Calendar", followup)
        self.assertIn("Fri, Dec 4, 2026 at 3:00 PM CST to 4:00 PM CST", followup)
        self.rcs_review_delivery(texts, 1)
        self.assertEqual(self.payloads, [])
        self.assertTrue(rendered[0].startswith(preview_received))
        if quiet_first:
            self.assertEqual(preview_received, rendered[0])
        else:
            self.assertLess(len(preview_received), len(rendered[0]))
        return host.report | {
            "received_samples": received,
            "fixture_calendar_writes": http.create_count,
            "model_fixture_requests": len(self.model.contexts),
            "resolution": "full-request" if clipped else "carried-window",
            "repeated_restatement": repeated_restatement,
            "initial_readback": readbacks > 0,
            "preview_render_sha256": sha256(rendered[0]).hexdigest(),
            "preview_received_sha256": sha256(preview_received).hexdigest(),
            "preview_received_samples": len(preview_received),
            "presented_initial_sha256": presented_initial,
        }

    def rcs_review_route(self):
        texts = []
        self.review_grant = RbmTesterGrant(AGENT, OWNER, "ACCEPTED", "fixture-voice-rcs", self.now + 3600)

        def post(url, *, params, json, **kwargs):
            self.assertEqual(
                url, f"https://us-rcsbusinessmessaging.googleapis.com/v1/phones/{OWNER}/agentMessages"
            )
            provider_id = params["messageId"]
            with self.store.db() as db:
                row = db.execute(
                    "SELECT id,stage FROM tasks WHERE native_message_id=?", (provider_id,)
                ).fetchone()
            self.assertEqual(row["stage"], "issuing")
            texts.append(
                {"tag": row["id"], "provider_id": provider_id, "text": json["contentMessage"]["text"]}
            )
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"name": f"phones/{OWNER}/agentMessages/{provider_id}"},
                close=lambda: None,
            )

        self.pilot.messages["owner"] = RbmChannel(
            AGENT,
            OWNER,
            region="us",
            webhook_token=TOKEN,
            tester_grant=lambda agent, phone: self.review_grant,
            post=post,
            clock=lambda: self.now,
        )
        return texts

    def rcs_review_delivery(self, texts, start):
        for item in texts[start:]:
            signed = RbmTests.signed(
                {
                    "eventType": "DELIVERED",
                    "agentId": AGENT,
                    "senderPhoneNumber": OWNER,
                    "eventId": "delivery-" + item["provider_id"],
                    "messageId": item["provider_id"],
                }
            )
            self.assertEqual(self.pilot.messages_delivery("owner", signed), "reconciled")

    def rcs_approve(self, identifier, action):
        self.rcs_text(identifier, "APPROVE " + action)

    def rcs_text(self, identifier, text, *, sent_at=None):
        signed = RbmTests.signed(
            {
                "agentId": AGENT,
                "senderPhoneNumber": OWNER,
                "messageId": identifier,
                "text": text,
                "sendTime": utc(self.now if sent_at is None else sent_at),
            }
        )
        self.assertEqual(self.pilot.ingest_messages("owner", signed), "accepted")

    def test_rcs_calendar_notice_uses_verified_replacement_on_original_route(self):
        self.assert_rcs_calendar_notice_delivers_current_event(independent=False)

    def test_rcs_calendar_notice_uses_separate_verified_update_on_original_route(self):
        self.assert_rcs_calendar_notice_delivers_current_event(independent=True)

    def assert_rcs_calendar_notice_delivers_current_event(self, *, independent):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        arguments = self.model.plan["action"]["arguments"]
        del arguments["attendees"], arguments["send_updates"]
        self.rcs_text("native-delayed-calendar", request.replace(" and invite Joe.", "."))
        self.drain()
        (first,) = self.actions()
        old = first["id"]
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.rcs_approve("native-approve-old-calendar", old)
        self.drain(stop=lambda: self.store.task(old)["state"] == "verified")
        notice = identity("owner", "sms", old + ":reply:0")
        self.assertEqual(self.store.task(notice)["state"], "waiting")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now + 1200, notice))
        self.now += 1
        if independent:
            saved = self.store.task(old)
            [event] = http.events.values()
            args = saved["args"]["arguments"] | {
                "event_id": event["id"],
                "etag": event["etag"],
                "start": event["start"]["dateTime"].replace("2026-12-03", "2026-12-04"),
                "end": event["end"]["dateTime"].replace("2026-12-03", "2026-12-04"),
            }
            binding = saved["approval_binding"]
            self.assertIsNotNone(binding)
            self.store.propose_from_channel(
                "owner",
                "native-separate-update",
                "calendar.update",
                args,
                current=lambda: True,
                messages_binding=binding,
            )
        else:
            self.rcs_text("native-correct-calendar", f"REVISE {old}: Friday December 4, 2026, same time.")
        self.drain()
        (_, correction) = self.actions()
        replacement = correction["id"]
        self.assertEqual(correction["state"], "proposed")
        index = next(i for i, item in enumerate(texts) if "APPROVE " + replacement in item["text"])
        self.rcs_review_delivery(texts, index)
        self.now += 1
        self.rcs_approve("native-approve-calendar-correction", replacement)
        self.drain(stop=lambda: self.store.task(replacement)["state"] == "verified")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, notice))
        receipt_index = len(texts)
        self.drain()
        self.assertEqual(len(texts[receipt_index:]), 1)
        [reply] = texts[receipt_index:]
        self.assertIn("Fri, Dec 4, 2026", reply["text"])
        self.assertEqual(self.store.task(reply["tag"])["parent"], replacement)
        self.assertEqual(self.store.task(notice)["state"], "cancelled")
        self.rcs_review_delivery(texts, receipt_index)
        self.assertEqual(self.store.task(reply["tag"])["state"], "delivered")
        self.assertEqual(self.payloads, [])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 1, 1))

    def uncertain_calendar_from_rcs(self):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        arguments = self.model.plan["action"]["arguments"]
        del arguments["attendees"], arguments["send_updates"]
        self.rcs_text("native-recheck-calendar", request.replace(" and invite Joe.", "."))
        self.drain()
        (first,) = self.actions()
        action = first["id"]
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        http.fail_create = "after"
        self.rcs_approve("native-approve-calendar-for-recheck", action)
        self.drain(stop=lambda: self.store.task(action)["state"] == "uncertain")
        notice = identity("owner", "sms", action + ":reply:0")
        self.assertEqual(self.store.task(notice)["state"], "waiting")
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now + 1200, notice))
        self.now += 1
        return http, texts, action, notice

    def test_rcs_owner_recheck_recovers_one_calendar_event_after_restart(self):
        http, texts, action, notice = self.uncertain_calendar_from_rcs()
        self.rcs_text("native-calendar-recheck", "Please check Google again.")
        with self.store.read_db() as db:
            queued_id = db.execute(
                "SELECT id FROM tasks WHERE kind='conversation' AND json_extract(args,'$.text')=?",
                ("Please check Google again.",),
            ).fetchone()[0]
        queued = self.store.task(queued_id)
        self.assertEqual(queued["args"]["recheck_target"], action)
        self.assertNotIn("status_target", queued["args"])
        self.pilot.store = self.store = Store(self.store.path, clock=lambda: self.now)
        calls_at = len(http.calls)
        receipt_index = len(texts)
        self.drain()
        self.assertEqual([method for method, _, _ in http.calls[calls_at:]], ["GET"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.store.task(notice)["error"], "owner-rechecked-outcome")
        [reply] = texts[receipt_index:]
        self.assertIn("Thu, Dec 3, 2026", reply["text"])
        self.assertIn("Confirmed in Google Calendar", reply["text"])
        self.rcs_review_delivery(texts, receipt_index)
        self.assertEqual(self.store.task(reply["tag"])["state"], "delivered")
        self.assertEqual(self.payloads, [])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_rcs_owner_recheck_keeps_its_native_thread_responsive(self):
        http, texts, action, _ = self.uncertain_calendar_from_rcs()
        reading, release, stop = (threading.Event() for _ in range(3))
        calls, model_calls = len(http.calls), len(self.model.contexts)
        first = len(texts)

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read did not return")

        def wait_for_reply(phrase):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if matched := [item for item in texts[first:] if phrase in item["text"]]:
                    self.assertEqual(len(matched), 1)
                    return matched[0]
                time.sleep(0.025)
            self.fail(f"No native reply containing {phrase!r}")

        http.before = hold_read
        self.rcs_text("native-held-calendar-recheck", "Could you check Google again?")
        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(self.pilot.run_worker, stop)
            try:
                self.assertTrue(reading.wait(4))
                self.now += 3
                self.rcs_text("native-question-during-check", "What time is it?")
                wait_for_reply("Central")
                acknowledgment = wait_for_reply("checking what Google recorded")
                self.assertEqual(self.store.task(action)["state"], "uncertain")
                self.assertEqual(self.payloads, [])
                release.set()
                verified = wait_for_reply("Confirmed in Google Calendar")
                deadline = time.monotonic() + 4
                while (
                    self.store.task(verified["tag"])["state"] != "submitted" and time.monotonic() < deadline
                ):
                    time.sleep(0.025)
                self.rcs_review_delivery([acknowledgment, verified], 0)
                self.assertEqual(self.store.task(verified["tag"])["state"], "delivered")
            finally:
                release.set()
                stop.set()
            worker.result(timeout=5)
        self.assertEqual(len(texts[first:]), 3)
        self.assertEqual(self.payloads, [])
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_spoken_owner_recheck_uses_bound_rcs_action(self):
        http, texts, action, notice = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Could you check Google again?"
        turn = session.begin(request)
        session.request_id = "spoken-recheck"
        # Later requests may enter the shared history while the voice job runs.
        self.rcs_text("newer-rcs-activity", "What time is it?")
        text_count = len(texts)
        calls, model_calls = len(http.calls), len(self.model.contexts)
        self.assertEqual(
            session.generate(request, *turn, defer_status_playback=True)["type"], "playback-pending"
        )
        reply = session.prepare_playback(turn[0], "spoken-recheck", include_binding=True)
        self.assertEqual(reply["status_target"], action)
        self.assertIn("Google Calendar last confirmed", reply["text"])
        self.assertIn("Thursday", reply["text"])
        self.assertEqual(reply["timing"]["work_status"]["state"], "verified")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(notice)["state"], "waiting")
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))
        self.assertEqual(len(texts), text_count)
        self.assertEqual(self.payloads, [])

    def test_spoken_owner_recheck_reconciles_through_signed_gather(self):
        http, texts, action, notice = self.uncertain_calendar_from_rcs()
        entry = self.authenticate()
        text_count = len(texts)
        calls, model_calls = len(http.calls), len(self.model.contexts)
        status, pending = self.follow(entry, text="Please check Google again.")
        self.assertEqual(status, "200 OK")
        self.wait(1)
        poll = ET.fromstring(pending).find("Redirect")
        status, reply = self.follow(poll)
        self.assertEqual(status, "200 OK")
        self.assertIn("Google Calendar last confirmed", " ".join(ET.fromstring(reply).itertext()))
        self.assertEqual(self.follow(poll), (status, reply))
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(len(texts), text_count)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET due=? WHERE id=?", (self.now, notice))
        self.drain()
        [result_text] = texts[text_count:]
        self.assertIn("Confirmed in Google Calendar", result_text["text"])
        self.rcs_review_delivery(texts, text_count)
        self.assertEqual(self.store.task(result_text["tag"])["state"], "delivered")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))
        self.assertEqual(self.payloads, [])

    def test_private_home_voice_recheck_uses_exact_draft_through_signed_gather(self):
        from imperium.pilot import presence

        http = self.calendar_fixture()
        self.pilot.capabilities.update(CAPABILITIES)

        def text(event_id, body):
            first = len(self.payloads)
            self.now += 1
            self.sms(body, event_id)
            self.drain()
            self.deliver(first)
            return self.store.task(identity("owner", "conversation", event_id))["result"]

        text("home-call-context", "Company on habitat")
        text("home-call-link", "Company online")
        text(
            "home-call-draft",
            'HOME QUEUE {"to":"home@example.test","subject":"Radio check","body":"All clear."}',
        )
        [draft] = presence.inspect(self.store, "owner", "habitat")["drafts"]
        action = text("home-call-review", "HOME REVIEW " + draft["id"])["action"]
        http.fail_send = "after"
        text("home-call-approve", "APPROVE " + action)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(http.send_count, 1)
        text("home-call-loss", "Company offline")
        text("home-call-reconnect", "Company online")
        self.now += 1

        entry = self.authenticate()
        calls, model_calls = len(http.calls), len(self.model.contexts)
        status, pending = self.follow(entry, text="HOME RECHECK " + draft["id"])
        self.assertEqual(status, "200 OK")
        self.wait(1)
        poll = ET.fromstring(pending).find("Redirect")
        status, reply = self.follow(poll)
        self.assertEqual(status, "200 OK")
        speech = " ".join(ET.fromstring(reply).itertext())
        self.assertIn("Sent folder", speech)
        self.assertIn("delivery is unconfirmed", speech)
        self.assertEqual(self.follow(poll), (status, reply))
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET", "GET"])
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual((http.send_count, len(self.model.contexts)), (1, model_calls))
        [sent] = http.messages
        message = http.parsed(sent)
        self.assertEqual(str(message["To"]), "home@example.test")
        self.assertEqual(str(message["Subject"]), "Radio check")
        self.assertEqual(message.get_content().strip(), "All clear.")

    def test_spoken_owner_recheck_keeps_a_signed_stream_responsive(self):
        http, texts, action, _ = self.uncertain_calendar_from_rcs()
        calls, model_calls = len(http.calls), len(self.model.contexts)
        text_count = len(texts)
        speech = []
        reading, release = threading.Event(), threading.Event()

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read was not released")

        http.before = hold_read

        def synthesize(reply, token):
            token.check()
            speech.append(reply["text"])
            return bytes([0x90 + len(speech)]) * 960

        with (
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": "Check Google again.", b"\xa1": "What time is it?"}),
                synthesize,
                simulated_source=True,
            ) as (host, client),
            ThreadPoolExecutor(1) as pool,
        ):

            def wait_for_speech(phrase):
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    try:
                        message = json.loads(client.recv(timeout=deadline - time.monotonic()))
                    except TimeoutError:
                        break
                    if message["eventType"] == "playAudio":
                        marker = base64.b64decode(message["media"]["payload"], validate=True)[0] - 0x91
                        if phrase in speech[marker]:
                            return
                self.fail(f"No playback containing {phrase!r}. Synthesized {speech!r}")

            with paced_carrier(client) as (speak, stop):
                speak(b"\xa0" * 160 * 14)
                wait_for_speech("Google")
                self.assertEqual(len(http.calls), calls)
                with self.store.read_db() as db:
                    [job] = db.execute(
                        "SELECT kind,state,parent FROM tasks WHERE kind='google_recheck'"
                    ).fetchall()
                self.assertEqual(tuple(job), ("google_recheck", "waiting", action))
                check = pool.submit(self.pilot.run_once)
                try:
                    self.assertTrue(reading.wait(3))
                    time.sleep(0.25)
                    speak(b"\xa1" * 160 * 14)
                    wait_for_speech("Central")
                    wait_for_speech("still")
                    self.assertFalse(check.done())
                    self.assertEqual(self.store.task(action)["state"], "uncertain")
                finally:
                    release.set()
                self.assertTrue(check.result(timeout=3))
                wait_for_speech("Google Calendar last confirmed")
                stop()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(sum("Google Calendar last confirmed" in reply for reply in speech), 1)
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))
        self.assertEqual(len(texts), text_count)
        self.assertEqual(self.payloads, [])

    def test_spoken_owner_recheck_drops_a_result_after_interruption(self):
        http, _, action, notice = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Please recheck Google."
        turn = session.begin(request)
        http.before = session.interrupt
        calls, model_calls = len(http.calls), len(self.model.contexts)
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            session.generate(request, *turn)
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(self.store.task(notice)["state"], "waiting")
        reply = session.generate(request, *session.begin(request))
        self.assertEqual(reply["timing"]["work_status"]["state"], "verified")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET", "GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_background_spoken_recheck_recovers_one_job_after_reopen(self):
        http, _, action, _ = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        calls = len(http.calls)
        bindings = []
        for text in ("Check Google again.", "Please recheck Google."):
            queued = session.generate(text, *session.begin(text), background_recheck=True)
            self.assertIsNone(queued["action_id"])
            bindings.append(queued["timing"]["work_recheck"])
        self.assertEqual(bindings[0], bindings[1])
        self.assertEqual(bindings[0]["target"], action)
        self.assertEqual(len(http.calls), calls)
        abandoned = self.store.claim()
        self.assertEqual(abandoned["id"], bindings[0]["job"])
        self.assertLess(abandoned["lease_until"], abandoned["expires"])
        self.pilot.store = self.store = Store(self.store.path, clock=lambda: self.now)
        self.now = abandoned["lease_until"] + 1
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(bindings[0]["job"])["state"], "verified")
        self.assertEqual(self.store.task(bindings[0]["job"])["attempts"], 2)
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_background_spoken_recheck_rejects_revoked_access(self):
        http, _, action, _ = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Check Google again."
        queued = session.generate(text, *session.begin(text), background_recheck=True)
        job = queued["timing"]["work_recheck"]["job"]
        calls = len(http.calls)
        self.pilot.local_token_store.revoke("owner")
        self.pilot.run_once()
        self.assertEqual(self.store.task(job)["state"], "cancelled")
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(len(http.calls), calls)
        self.assertIsNone(self.store.task(action)["result"])

    def test_background_spoken_recheck_survives_stopping_the_reply(self):
        http, _, action, notice = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Check Google again."
        turn = session.begin(text)
        queued = session.generate(text, *turn, background_recheck=True)
        job = queued["timing"]["work_recheck"]["job"]
        http.before = session.interrupt
        calls = len(http.calls)
        self.assertTrue(self.pilot.run_once())
        self.assertFalse(session.current(turn[0]))
        self.assertIsNone(session.reply)
        self.assertEqual(self.store.task(job)["state"], "verified")
        self.assertEqual(self.store.task(action)["state"], "verified")
        self.assertEqual(self.store.task(notice)["state"], "waiting")
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_background_spoken_recheck_reports_missing_provider_evidence(self):
        from imperium.pilot.local_voice import _WorkProgress

        http, _, action, _ = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Check Google again."
        turn = session.begin(text)
        queued = session.generate(text, *turn, background_recheck=True)
        job = queued["timing"]["work_recheck"]["job"]
        calls = len(http.calls)
        http.events.clear()
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(job)["state"], "uncertain")
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        watch = _WorkProgress(turn[0], None, turn[1], action, recheck_id=job)
        watching, result = session.work_progress(watch, include_result=True)
        self.assertTrue(watching)
        self.assertIn("may have reached Google", result.message)
        self.assertNotIn("last confirmed", result.message)
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 0))

    def test_background_spoken_recheck_fences_old_voice_scope(self):
        http, _, action, _ = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "Check Google again."
        queued = session.generate(text, *session.begin(text), background_recheck=True)
        job = queued["timing"]["work_recheck"]["job"]
        calls = len(http.calls)
        self.sms("Company on habitat", "retire-recheck-context")
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(job)["state"], "cancelled")
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(len(http.calls), calls)

    def test_background_spoken_recheck_keeps_browser_and_text_responsive(self):
        from websockets.sync.client import connect
        from websockets.sync.server import serve
        from imperium.pilot.local_voice import BrowserVoiceLab, WORK_PROGRESS_PROTOCOL, WORK_RESULT_PROTOCOL

        http, _, action, _ = self.uncertain_calendar_from_rcs()
        calls = len(http.calls)
        reading, release, stop_worker = threading.Event(), threading.Event(), threading.Event()

        def hold_read():
            reading.set()
            if not release.wait(12):
                raise TimeoutError("Fixture Google read was not released")

        http.before = hold_read
        lab = BrowserVoiceLab(self.pilot, "owner", port=0)
        with (
            patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0),
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
            ThreadPoolExecutor(1) as pool,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            serving = threading.Thread(target=server.serve_forever)
            serving.start()
            worker = None
            try:
                with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                    def send(**frame):
                        wire.send(json.dumps(frame))

                    def receive(expected):
                        frame = json.loads(wire.recv(timeout=4))
                        self.assertEqual(frame["type"], expected, frame)
                        return frame

                    def turn(text, request):
                        send(type="text", text=text, request=request)
                        receive("turn")
                        return receive("reply")

                    send(
                        token=lab.token,
                        work_progress_protocol=WORK_PROGRESS_PROTOCOL,
                        work_result_protocol=WORK_RESULT_PROTOCOL,
                    )
                    receive("ready")
                    first = turn("Check Google again.", "1" * 24)
                    self.assertEqual(first["work_action_id"], action)
                    self.assertIsNone(first["action_id"])
                    self.assertEqual(len(http.calls), calls)
                    worker = pool.submit(self.pilot.run_worker, stop_worker)
                    self.assertTrue(reading.wait(3))
                    self.assertEqual(receive("work-progress")["action_id"], action)
                    self.sms("What time is it?", "text-during-voice-recheck")
                    side = turn("What time is it?", "2" * 24)
                    self.assertIn("Central", side["text"])
                    self.assertEqual(side["work_action_id"], action)
                    deadline = time.monotonic() + 3
                    while not self.payloads and time.monotonic() < deadline:
                        time.sleep(0.025)
                    self.assertEqual(len(self.payloads), 1)
                    self.assertIn("Central", self.payloads[0]["text"])
                    self.assertEqual(self.store.task(action)["state"], "uncertain")
                    release.set()
                    result = receive("work-result")
                    self.assertEqual((result["request"], result["action_id"]), (side["request"], action))
                    self.assertIn("Google Calendar last confirmed", result["message"])
                    binding = {key: result[key] for key in ("generation", "request", "action_id")}
                    send(type="prepare-work-result", **(binding | {"generation": first["generation"]}))
                    send(type="prepare-work-result", **binding)
                    self.assertEqual(receive("work-result-playback")["message"], result["message"])
            finally:
                release.set()
                stop_worker.set()
                if worker is not None:
                    worker.result(timeout=4)
                server.shutdown()
                serving.join(3)
                self.assertTrue(lab.idle.wait(3))
        self.assertEqual([method for method, *_ in http.calls[calls:]], ["GET"])
        self.assertEqual((http.create_count, http.patch_count, len(http.events)), (1, 0, 1))

    def test_spoken_owner_recheck_clarifies_multiple_targets(self):
        http, _, action, _ = self.uncertain_calendar_from_rcs()
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        first = "Recheck Google."
        contender = self.native_voice_search()["action_id"]
        self.assertIsNotNone(contender)
        turn = session.begin(first)
        self.assertTrue(self.store.cancel("owner", contender))
        calls, model_calls = len(http.calls), len(self.model.contexts)
        reply = session.generate(first, *turn)
        self.assertIn("Which Google action", reply["text"])
        self.assertEqual(reply["timing"]["work_status"]["resolution"], "ambiguous")
        self.assertEqual(len(http.calls), calls)
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

    def test_spoken_owner_recheck_keeps_normal_work_out_of_company(self):
        http, _, action, _ = self.uncertain_calendar_from_rcs()
        self.sms("Company on habitat", "separate-voice-context")
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Check Google again."
        calls, model_calls = len(http.calls), len(self.model.contexts)
        reply = session.generate(request, *session.begin(request))
        self.assertEqual(reply["timing"]["work_status"]["resolution"], "unavailable")
        self.assertNotIn("Radio practice", reply["text"])
        self.assertEqual(len(http.calls), calls)
        self.assertEqual(len(self.model.contexts), model_calls)
        self.assertEqual(self.store.task(action)["state"], "uncertain")

    def native_voice_search(self):
        self.model.plan = {
            "reply": "",
            "action": {"name": "gmail.search", "arguments": {"query": "fixture radio log"}},
        }
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Search my Gmail for the fixture radio log."
        return session.generate(request, *session.begin(request))

    def test_voice_review_requires_native_delivery_approval_and_live_grant(self):
        texts = self.rcs_review_route()
        result = self.native_voice_search()
        action = result["action_id"]
        self.drain()
        (review,) = texts
        self.assertEqual(self.store.task(review["tag"])["state"], "submitted")
        self.now += 1
        self.rcs_approve("before-delivery", action)
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "proposed")
        self.rcs_review_delivery([review], 0)

        self.now += 1
        self.sms("APPROVE " + action, "wrong-approval-route")
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "proposed")
        (refusal,) = self.payloads
        self.assertIn("approval is unavailable", refusal["text"])

        self.now += 1
        self.rcs_approve("bound-approval", action)
        self.drain(stop=lambda: self.store.task(action)["state"] == "waiting")
        self.review_grant = None
        self.pilot.connector = lambda _: self.fail("Revoked review must stop before Google access")
        self.drain()
        self.assertEqual(self.store.task(action)["error"], "permission-missing-or-revoked")
        self.assertEqual(len(self.payloads), 1)

    def test_voice_cannot_queue_a_review_when_bound_rcs_is_unavailable(self):
        texts = self.rcs_review_route()
        self.review_grant = None
        result = self.native_voice_search()
        self.assertIsNone(result["action_id"])
        self.assertIn("couldn't queue a review", result["text"])
        self.drain()
        self.assertEqual(self.actions(), [])
        self.assertEqual(texts, [])
        self.assertEqual(self.payloads, [])

    def test_voice_reconciliation_keeps_the_original_native_review_binding(self):
        self.rcs_review_route()
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "sam@example.test", "subject": "Practice", "body": "Are you free?"},
            },
        }
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        request = "Send an email to sam@example.test. Subject Practice. Body Are you free?"
        original = session.generate(request, *session.begin(request))["action_id"]
        self.assertIsNotNone(original)
        with self.store.db() as db:
            db.execute("UPDATE tasks SET state='uncertain',stage='issuing' WHERE id=?", (original,))
        correction = "Wait, actually, change the subject to Friday practice."
        session.begin(correction)
        with self.store.db() as db:
            [job] = db.execute("SELECT args FROM tasks WHERE kind='revision_reconcile'").fetchall()
        args = json.loads(job["args"])
        self.assertIs(args["voice_review_native"], True)
        self.assertEqual(args["messages_binding"], self.store.task(original)["args"]["messages_binding"])

    def test_streamed_handoff_ends_on_matching_text_delivery(self):
        self.stream_text_handoff()

    def test_repeated_voice_handoff_on_one_stream_waits_for_the_original_receipt(self):
        self.stream_text_handoff(repeat=True)

    def test_streamed_handoff_does_not_close_a_newer_voice_turn(self):
        self.stream_text_handoff(continue_call=True)

    def test_streamed_handoff_keeps_the_call_open_on_failed_delivery(self):
        self.stream_text_handoff(outcome="failed")

    def test_streamed_handoff_says_when_delivery_is_uncertain(self):
        self.stream_text_handoff(outcome="uncertain")

    def test_streamed_handoff_discards_uncertainty_if_delivery_reconciles_during_synthesis(self):
        self.stream_text_handoff(outcome="uncertain", during_notice="delivery")

    def test_streamed_handoff_notice_yields_to_new_speech_during_synthesis(self):
        self.stream_text_handoff(outcome="uncertain", during_notice="voice")

    def test_streamed_handoff_reports_missing_receipt_when_the_wait_ends(self):
        self.stream_text_handoff(outcome="no-receipt")

    def test_streamed_handoff_keeps_call_open_if_delivery_arrives_after_wait(self):
        self.stream_text_handoff(outcome="no-receipt", during_notice="delivery", rcs=True)

    def test_streamed_handoff_uses_matching_rcs_receipt_and_continues_the_thread(self):
        self.stream_text_handoff(rcs=True)

    def test_delivered_rcs_handoff_stays_on_the_call_if_the_thread_was_revoked(self):
        self.stream_text_handoff(rcs=True, revoked=True)

    def test_streamed_predispatch_route_loss_lets_the_caller_keep_talking(self):
        self.pilot.sms_adapter.handoff_available = lambda _: True
        texts = self.rcs_review_route()
        command, follow_up = "Text me instead.", "Could we keep talking?"
        decoder = SpeechFixture({b"\xa0": command, b"\x92": follow_up})
        spoken = []

        def synthesize(reply, _token):
            spoken.append(reply["text"])
            sample = b"\x30" if "thread is unavailable" in reply["text"] else b"\x17"
            return sample * 960

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def audio(sample, *, allow_clear=False):
                for index in range(3):
                    packet = json.loads(client.recv(timeout=5))
                    if index == 0 and allow_clear and packet["eventType"] == "clear":
                        packet = json.loads(client.recv(timeout=5))
                    self.assertEqual(packet["eventType"], "playAudio")
                    self.assertEqual(base64.b64decode(packet["media"]["payload"]), sample * 320)

            send(b"\xa0" * 2240 + b"\xff" * 7360)
            audio(b"\x17")
            self.assertIn("queued a text", spoken[0])
            with self.store.db() as db:
                [before] = db.execute(
                    "SELECT id,state FROM tasks WHERE kind='sms' AND json_extract(args,'$.voice_handoff')"
                ).fetchall()
            self.assertEqual(before["state"], "waiting")
            self.review_grant = None
            audio(b"\x30")
            self.assertIn("thread is unavailable", spoken[1])
            self.assertEqual(self.store.task(before["id"])["state"], "waiting")
            send(b"\x92" * 2240 + b"\xff" * 7360)
            audio(b"\x17", allow_clear=True)
            self.assertIn(follow_up, [item["content"] for item in self.model.contexts[-1]["history"]])
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.drain()
        self.assertEqual(self.store.task(before["id"])["state"], "failed")
        self.assertEqual(texts, [])
        self.assertEqual(self.payloads, [])

    def stream_text_handoff(
        self,
        *,
        continue_call=False,
        outcome="delivered",
        during_notice=None,
        rcs=False,
        revoked=False,
        repeat=False,
    ):
        from websockets.exceptions import ConnectionClosedOK

        self.pilot.sms_adapter.handoff_available = lambda account: account["id"] == "owner"
        texts = self.rcs_review_route() if rcs else self.payloads
        spoken = []
        wait_ends = outcome == "no-receipt"
        command = "Text me instead."
        next_turn = command if repeat else "Could we keep talking?"
        decoder = SpeechFixture({b"\xa0": command, b"\x92": next_turn})
        notice_rendering, release_notice = threading.Event(), threading.Event()
        next_turn_armed, next_turn_received = threading.Event(), threading.Event()
        receive = _Call.receive

        def observe_speech(call, frame):
            receive(call, frame)
            if next_turn_armed.is_set() and call.capture is not None:
                next_turn_received.set()

        def render_notice():
            notice_rendering.set()
            if not release_notice.wait(3):
                raise RuntimeError("fixture-render-timeout")

        def synthesize(reply, _token):
            spoken.append(reply["text"])
            if wait_ends and "The text was delivered." in reply["text"]:
                return b"\x33" * 960
            if any(
                wording in reply["text"]
                for wording in ("couldn't confirm", "didn't go through", "The text was delivered.")
            ):
                if during_notice is not None:
                    render_notice()
                return b"\x30" * 960
            return b"\x17" * 960

        with (
            patch.object(_Call, "receive", observe_speech),
            patch("imperium.pilot.bandwidth_speech_host.VOICE_HANDOFF_TTL", 1.8)
            if wait_ends
            else nullcontext(),
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def receive_audio(sample=b"\x17", *, allow_clear=False):
                for index in range(3):
                    packet = json.loads(client.recv(timeout=5))
                    if index == 0 and allow_clear and packet["eventType"] == "clear":
                        packet = json.loads(client.recv(timeout=5))
                    self.assertEqual(packet["eventType"], "playAudio")
                    self.assertEqual(base64.b64decode(packet["media"]["payload"]), sample * 320)

            def send_frames(frames, *, during_speech=None):
                try:
                    send(b"".join(frame * 160 for frame in frames), during_speech=during_speech)
                except TimeoutError as error:
                    self.fail(f"{error}: {host.report}")

            def turn(code, *, during_speech=None, allow_clear=False):
                def after_intake():
                    self.assertTrue(next_turn_received.wait(3), host.report)
                    during_speech()

                if during_speech is not None:
                    next_turn_armed.set()
                send_frames(
                    [code] * 14 + [b"\xff"] * 46, during_speech=after_intake if during_speech else None
                )
                receive_audio(allow_clear=allow_clear)

            def expect_quiet():
                send_frames([b"\xff"] * 20)
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0)

            def deliver_text():
                if rcs:
                    self.rcs_review_delivery(texts, 0)
                else:
                    self.deliver(0)

            turn(b"\xa0")
            self.assertIn("queued a text", spoken[0])
            if outcome == "uncertain":
                sms_client = self.pilot.sms_adapter("owner").client
                submit_sms = sms_client.send

                def lose_response(payload):
                    submit_sms(payload)
                    raise ProviderError("bandwidth-submission-uncertain", uncertain=True)

                with patch.object(sms_client, "send", side_effect=lose_response):
                    self.drain()
            else:
                self.drain()
            (payload,) = texts
            self.assertEqual(payload["text"], "We can pick up here by text.")
            if outcome == "uncertain":
                self.assertEqual(self.store.task(payload["tag"])["state"], "uncertain")
            else:
                self.assertEqual(self.store.task(payload["tag"])["state"], "submitted")
                expect_quiet()
                if repeat:
                    turn(b"\x92")
                    self.assertIn("awaiting delivery", spoken[1])
                    self.drain()
                    self.assertEqual(len(texts), 1)
                if continue_call:
                    turn(b"\x92", during_speech=deliver_text)
                elif rcs and not wait_ends:
                    wrong = RbmTests.signed(
                        {
                            "eventType": "DELIVERED",
                            "agentId": AGENT,
                            "senderPhoneNumber": SERVICE,
                            "eventId": "wrong-recipient",
                            "messageId": payload["provider_id"],
                        }
                    )
                    self.assertEqual(self.pilot.messages_delivery("owner", wrong), "refused")
                    expect_quiet()
                    if revoked:
                        self.review_grant = None
                    deliver_text()
                elif not wait_ends:
                    self.deliver(0, outcome=outcome)
                state = "submitted" if wait_ends else "undelivered" if outcome == "failed" else outcome
                self.assertEqual(self.store.task(payload["tag"])["state"], state)
            if during_notice is not None:
                try:
                    self.assertTrue(notice_rendering.wait(2))
                    if during_notice == "delivery":
                        deliver_text()
                        self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
                    else:
                        turn(b"\x92", during_speech=release_notice.set, allow_clear=True)
                finally:
                    release_notice.set()
            if wait_ends or (during_notice is None and (revoked or outcome != "delivered")):
                late_receipt = wait_ends and during_notice == "delivery"
                receive_audio(b"\x33" if late_receipt else b"\x30")
                notice = spoken[2] if late_receipt else spoken[1]
                if revoked:
                    expected = "The text was delivered."
                    self.assertIn("thread", notice)
                    self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
                elif late_receipt:
                    expected = "The text was delivered."
                    self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
                else:
                    expected = (
                        "couldn't confirm" if outcome in {"no-receipt", "uncertain"} else "didn't go through"
                    )
                self.assertIn(expected, notice)
                expect_quiet()
                if wait_ends and not late_receipt:
                    turn(b"\x92", during_speech=deliver_text)
                    self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
                else:
                    turn(b"\x92")
                self.assertNotIn(notice, [item["content"] for item in self.model.contexts[-1]["history"]])
            handoff_completed = not wait_ends and (
                during_notice == "delivery" or (not continue_call and outcome == "delivered" and not revoked)
            )
            if not handoff_completed:
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.4)
                stop_media()
                client.send(json.dumps(stream_event("stop")))
            else:
                with self.assertRaises(ConnectionClosedOK):
                    client.recv(timeout=1.6)
            self.assertTrue(host.done.wait(3))

        self.assertEqual(
            host.report["outcome"], "text-handoff-delivered" if handoff_completed else "carrier-stop"
        )
        self.assertEqual(host.report["playback_evidence"], "unavailable")
        self.assertEqual(len(texts), 1)
        if rcs:
            self.assertEqual(self.payloads, [])
        if handoff_completed:
            with self.runtime.adapter._db(read_only=True) as db:
                call = db.execute(
                    "SELECT state FROM voice_calls WHERE call_sid=?", (host.offer.call_id,)
                ).fetchone()
            self.assertEqual(call["state"], "closed")
            self.assertEqual(self.model.contexts, [])
            follow_up = "I'm here. Can we talk about the project?"
            if rcs:
                self.now += 1
                self.rcs_text("after-stream-handoff", follow_up)
            else:
                self.sms(follow_up, "after-stream-handoff")
            self.drain()
            history = [item["content"] for item in self.model.contexts[-1]["history"]]
            self.assertIn(command, history)
            self.assertNotIn(spoken[0], history)
            if rcs:
                self.assertEqual(len(texts), 2)
                self.rcs_review_delivery(texts, 1)
                self.assertEqual(self.store.task(texts[-1]["tag"])["state"], "delivered")
                self.assertEqual(self.payloads, [])

    def test_streamed_analysis_fixture_matches_decoded_audio_and_adjusts_speed(self):
        self.stream_analysis_trial("confusion", expected_speed=0.9)

    def test_streamed_analysis_preserves_an_explicit_speed(self):
        self.stream_analysis_trial("confusion", explicit_speed=True)

    def test_streamed_analysis_is_off_without_owner_opt_in(self):
        self.stream_analysis_trial("confusion", enabled=False)

    def test_streamed_analysis_opt_out_during_capture_keeps_normal_speed(self):
        self.stream_analysis_trial("confusion", opt_out_during_capture=True)

    def test_streamed_analysis_opt_out_during_synthesis_replaces_unsent_audio(self):
        self.stream_analysis_trial(
            "confusion", preferences_during_render={"analysis": {"enabled": False, "provider": "none"}}
        )

    def test_streamed_analysis_explicit_speed_during_synthesis_replaces_unsent_audio(self):
        self.stream_analysis_trial(
            "confusion",
            expected_speed=1.1,
            preferences_during_render={"voice": {"speed": 1.1, "speed_explicit": True}},
        )

    def test_streamed_analysis_opt_out_clears_already_queued_adapted_playback(self):
        self.stream_analysis_trial("confusion", expected_speed=0.9, opt_out_during_playback=True)

    def test_streamed_analysis_provider_loss_keeps_the_call_responsive(self):
        self.stream_analysis_trial("loss")

    def test_streamed_analysis_settings_reader_never_holds_playback(self):
        self.stream_analysis_trial("confusion", blocked_reader=True)

    def stream_analysis_trial(
        self,
        mode,
        *,
        expected_speed=1.0,
        explicit_speed=False,
        blocked_reader=False,
        enabled=True,
        opt_out_during_capture=False,
        preferences_during_render=None,
        opt_out_during_playback=False,
        native_decoder=None,
        native_synthesizer=None,
        native_audio=None,
        voice_id=None,
    ):
        profile = {
            "analysis": {"enabled": enabled, "provider": "hume-expression" if enabled else "none"},
        }
        if explicit_speed:
            profile["voice"] = {"speed": 1.0, "speed_explicit": True}
        if voice_id:
            profile.setdefault("voice", {})["voice_id"] = voice_id
        self.store.set_preferences("owner", {"communication": profile})
        received_frames, recognized_frames, spoken = [], [], []
        entered, release = threading.Event(), threading.Event()
        rendering, release_audio = threading.Event(), threading.Event()
        send = FixtureTransport.send
        preferences = LocalVoiceSession.analysis_preferences
        submit_audio = _Call._submit_audio

        def observe(transport, frame):
            if isinstance(frame, bytes):
                received_frames.append(frame)
            return send(transport, frame)

        def read(session, **kwargs):
            if blocked_reader:
                entered.set()
                release.wait(5)
            return preferences(session, **kwargs)

        decoder = native_decoder or SpeechFixture({b"\xa0": "What time is it?"})
        feed = decoder.feed
        prepare = getattr(decoder, "prepare", None)

        def observe_recognition(frame):
            recognized_frames.append(frame)
            return feed(frame)

        decoder.feed = observe_recognition
        if prepare is not None:

            def prepare_unrecorded():
                prepare()
                recognized_frames.clear()

            decoder.prepare = prepare_unrecorded

        def synthesize(reply, token):
            token.check()
            if voice_id:
                self.assertEqual(reply["voice"]["voice_id"], voice_id)
            speed = reply["voice"]["speed"]
            if preferences_during_render and not spoken:
                self.assertEqual(speed, 0.9)
                rendering.set()
                self.assertTrue(release_audio.wait(3))
            code = b"\x88" if preferences_during_render and speed == 0.9 else b"\x89"
            samples = 3200 if opt_out_during_playback else 320
            audio = native_synthesizer(reply, token) if native_synthesizer else code * samples
            spoken.append((reply["text"], speed, audio))
            return audio

        def hold_after_first_packet(call, now):
            if call.metrics["submitted_chunks"] == 1 and not release_audio.is_set():
                return
            return submit_audio(call, now)

        waveform = native_audio if native_audio is not None else b"\xa0" * 2240
        with (
            patch.object(FixtureTransport, "send", observe),
            patch.object(LocalVoiceSession, "analysis_preferences", read),
            patch.object(_Call, "_submit_audio", hold_after_first_packet)
            if opt_out_during_playback
            else nullcontext(),
            self.stream_speech(lambda: decoder, synthesize, analysis_fixture=mode) as (host, client),
        ):
            try:
                began = time.monotonic()
                audio = b"\xff" * 3200 + waveform + b"\xff" * 8800
                disabled = False
                for sequence, offset in enumerate(range(0, len(audio), 160), 1):
                    client.send(media_frame(sequence, audio[offset : offset + 160]))
                    time.sleep(max(0, began + sequence / 50 - time.monotonic()))
                    if opt_out_during_capture and received_frames and not disabled:
                        self.store.set_preferences(
                            "owner", {"communication": {"analysis": {"enabled": False, "provider": "none"}}}
                        )
                        disabled = True
                received = bytearray()
                if preferences_during_render:
                    self.assertTrue(rendering.wait(3))
                    self.store.set_preferences(
                        "owner", {"communication": profile | preferences_during_render}
                    )
                    release_audio.set()
                while not received or len(received) < len(spoken[0][2]):
                    output = json.loads(client.recv(timeout=4))
                    self.assertEqual(output["eventType"], "playAudio")
                    chunk = base64.b64decode(output["media"]["payload"], validate=True)
                    self.assertTrue(0 < len(chunk) <= 320)
                    received.extend(chunk)
                    if opt_out_during_playback:
                        self.store.set_preferences(
                            "owner", {"communication": {"analysis": {"enabled": False, "provider": "none"}}}
                        )
                        release_audio.set()
                        self.assertEqual(json.loads(client.recv(timeout=3)), {"eventType": "clear"})
                        with self.assertRaises(TimeoutError):
                            client.recv(timeout=0.2)
                        break
                expected_audio = b"\x89" * 320 if preferences_during_render else spoken[0][2]
                self.assertEqual(
                    received, expected_audio[:320] if opt_out_during_playback else expected_audio
                )
                if opt_out_during_capture:
                    self.assertTrue(disabled)
                if blocked_reader:
                    self.assertTrue(entered.is_set())
                    self.assertFalse(release.is_set())
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
                release_audio.set()
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["turns"], 1)
        if opt_out_during_playback:
            self.assertEqual(host.report["clear_reasons"], {"analysis-preference-changed": 1})
        self.assertEqual(len(spoken), 2 if preferences_during_render else 1)
        if preferences_during_render:
            self.assertEqual(spoken[0][0], spoken[1][0])
        self.assertRegex(spoken[0][0], r"\d+:\d+")
        self.assertEqual(spoken[-1][1], expected_speed)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])
        if mode and enabled and not blocked_reader:
            self.assertGreater(len(received_frames), 0)
            self.assertTrue(
                received_frames == recognized_frames[: len(received_frames)],
                "Analysis and recognition must receive the same decoded frame prefix",
            )
        else:
            self.assertEqual(received_frames, [])
        with self.store.db() as db:
            rows = db.execute("SELECT role,content FROM messages").fetchall()
        spoken_question = "what time is it" if native_decoder is not None else "What time is it?"
        self.assertEqual([tuple(row) for row in rows], [("user", spoken_question)])
        return {
            "timing": host.report["timing"],
            "analysis_frames": len(received_frames),
            "speed": spoken[0][1],
            "pcm_audio": bytes(received),
            "reply": spoken[0][0],
        }

    def _phone_analysis_context_switch(self, hold_read, expected_opens):
        self.store.set_preferences(
            "owner", {"communication": {"analysis": {"enabled": True, "provider": "hume-expression"}}}
        )
        entered, release, observed = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)
        preferences, run = LocalVoiceSession.analysis_preferences, ExpressionSidecar._run
        open_transport, send = FixtureTransport.open, FixtureTransport.send
        reads, opens, frames = 0, 0, 0

        def read(session, **kwargs):
            nonlocal reads
            reads += 1
            if reads == hold_read:
                entered.set()
                release.wait(4)
            return preferences(session, **kwargs)

        def finish(sidecar):
            try:
                run(sidecar)
            finally:
                observed.set()

        def open_provider(transport):
            nonlocal opens
            opens += 1
            if hold_read == 1:
                observed.set()
            return open_transport(transport)

        def send_frame(transport, value):
            nonlocal frames
            if isinstance(value, bytes):
                frames += 1
                observed.set()
            return send(transport, value)

        with (
            patch.object(LocalVoiceSession, "analysis_preferences", read),
            patch.object(ExpressionSidecar, "_run", finish),
            patch.object(FixtureTransport, "open", open_provider),
            patch.object(FixtureTransport, "send", send_frame),
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": "What time is it?"}),
                lambda *_: b"\x89" * 320,
                analysis_fixture="confusion",
            ) as (host, client),
        ):
            try:
                for sequence in range(1, 7):
                    client.send(media_frame(sequence, b"\xa0" * 160))
                self.assertTrue(entered.wait(2))
                self.assertEqual(
                    self.store.receive("owner", "new-private-scope", "Company on personal"), "accepted"
                )
                release.set()
                self.assertTrue(observed.wait(2))
                self.assertEqual(opens, expected_opens)
                self.assertEqual(frames, 0)
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["turns"], 0)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_phone_analysis_cannot_open_after_private_context_change(self):
        self._phone_analysis_context_switch(hold_read=1, expected_opens=0)

    def test_phone_analysis_cannot_send_queued_audio_after_private_context_change(self):
        self._phone_analysis_context_switch(hold_read=2, expected_opens=1)

    def test_phone_context_switch_discards_an_open_utterance_until_fresh_speech(self):
        first_feed, changed = threading.Event(), threading.Event()
        scopes = []
        feed = _Call._send_to_decoder

        def observe(call, capture, frame, size):
            if changed.is_set():
                scopes.append(capture.context)
            else:
                first_feed.set()
            return feed(call, capture, frame, size)

        decoder = SpeechFixture({b"\xa0": "Older private words", b"\xb0": "What time is it?"})
        with (
            patch.object(_Call, "_send_to_decoder", observe),
            self.stream_speech(lambda: decoder, lambda *_: b"\x89" * 320) as (host, client),
        ):
            sequence = 0

            def send(code, count):
                nonlocal sequence
                for _ in range(count):
                    sequence += 1
                    client.send(media_frame(sequence, code * 160))
                    time.sleep(0.02)

            send(b"\xa0", 10)
            self.assertTrue(first_feed.wait(2))
            self.assertEqual(self.store.receive("owner", "private-switch", "Company on personal"), "accepted")
            changed.set()
            send(b"\xa0", 15)
            send(b"\xff", 48)
            send(b"\xb0", 16)
            send(b"\xff", 52)
            message = json.loads(client.recv(timeout=3))
            self.assertEqual(message["eventType"], "playAudio")
            self.assertTrue(scopes)
            self.assertEqual(set(scopes), {1})
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["turns"], 1)
        self.assertEqual(host.report["context_changes"], 1)
        self.assertGreaterEqual(host.report["context_discarded_samples"], 16000 * 720 // 1000)
        with self.store.db() as db:
            turns = db.execute(
                "SELECT content FROM messages WHERE role='user' AND event_id LIKE 'local-voice:%'"
            ).fetchall()
        self.assertEqual([row[0] for row in turns], ["What time is it?"])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_phone_context_switch_keeps_old_preroll_out_of_the_new_utterance(self):
        remembered = threading.Event()
        starts = []
        remember, feed = _Call._remember, _Call._send_to_decoder

        def observe_preroll(call, frame):
            remember(call, frame)
            if frame.start_sample == 1278:
                remembered.set()

        def observe_feed(call, capture, frame, size):
            starts.append(capture.start)
            return feed(call, capture, frame, size)

        with (
            patch.object(_Call, "_remember", observe_preroll),
            patch.object(_Call, "_send_to_decoder", observe_feed),
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": "What time is it?"}),
                lambda *_: b"\x89" * 320,
            ) as (host, client),
        ):
            for sequence in range(1, 6):
                client.send(media_frame(sequence, b"\xfe" * 160))
                time.sleep(0.02)
            self.assertTrue(remembered.wait(2))
            self.assertEqual(self.store.receive("owner", "quiet-switch", "Company on personal"), "accepted")
            for sequence in range(6, 71):
                client.send(media_frame(sequence, (b"\xa0" if sequence < 24 else b"\xff") * 160))
                time.sleep(0.02)
            self.assertEqual(json.loads(client.recv(timeout=3))["eventType"], "playAudio")
            self.assertGreaterEqual(starts[0], 1600)
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["turns"], 1)
        self.assertEqual(host.report["context_discarded_samples"], 2)

    def test_phone_context_switch_clears_the_last_submitted_playback_packet(self):
        work = self.store.enqueue(
            "owner",
            "action",
            {"name": "gmail.send", "arguments": {"to": "example@example.test", "body": "Queued work"}},
            "independent-work",
        )
        before = self.store.task(work)
        with self.stream_speech(
            lambda: SpeechFixture({b"\xa0": "What time is it?"}), lambda *_: b"\x89" * 320
        ) as (host, client):
            for sequence in range(1, 64):
                client.send(media_frame(sequence, (b"\xa0" if sequence < 17 else b"\xff") * 160))
                time.sleep(0.02)
            self.assertEqual(json.loads(client.recv(timeout=3))["eventType"], "playAudio")
            self.assertEqual(
                self.store.receive("owner", "playback-switch", "Company on personal"), "accepted"
            )
            self.assertEqual(json.loads(client.recv(timeout=1)), {"eventType": "clear"})
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["clear_reasons"], {"voice-context": 1})
        self.assertEqual(self.store.task(work), before)

    def test_priority_control_clears_submitted_stream_audio_before_closing(self):
        from websockets.exceptions import ConnectionClosed

        with self.stream_speech(
            lambda: SpeechFixture({b"\xa0": "What time is it?"}), lambda *_: b"\x89" * 320
        ) as (host, client):
            for sequence in range(1, 64):
                client.send(media_frame(sequence, (b"\xa0" if sequence < 17 else b"\xff") * 160))
                time.sleep(0.02)
            self.assertEqual(json.loads(client.recv(timeout=3))["eventType"], "playAudio")
            self.sms("Priority mute", "mute-submitted-playback")
            try:
                control = json.loads(client.recv(timeout=1))
            except ConnectionClosed:
                self.fail("The stream closed without clearing submitted audio")
            self.assertEqual(control, {"eventType": "clear"})
            with self.assertRaises(ConnectionClosed):
                client.recv(timeout=1)
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "call-ended-by-fence")
        self.assertEqual(host.report["reason"], "bandwidth-media-session-unavailable")
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_priority_control_clears_audio_if_mute_lands_after_packet_admission(self):
        from websockets.exceptions import ConnectionClosed

        armed, muted = threading.Event(), threading.Event()
        context_frame = _Call.context_frame

        def mute_before_context_check(call, frame):
            if armed.is_set() and not muted.is_set():
                self.sms("Priority mute", "mute-after-packet-admission")
                muted.set()
            return context_frame(call, frame)

        with (
            patch.object(_Call, "context_frame", mute_before_context_check),
            self.stream_speech(
                lambda: SpeechFixture({b"\xa0": "What time is it?"}), lambda *_: b"\x89" * 320
            ) as (host, client),
        ):
            for sequence in range(1, 64):
                client.send(media_frame(sequence, (b"\xa0" if sequence < 17 else b"\xff") * 160))
                time.sleep(0.02)
            self.assertEqual(json.loads(client.recv(timeout=3))["eventType"], "playAudio")
            armed.set()
            client.send(media_frame(64))
            self.assertTrue(muted.wait(3))
            self.assertEqual(json.loads(client.recv(timeout=1)), {"eventType": "clear"})
            with self.assertRaises(ConnectionClosed):
                client.recv(timeout=1)
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "call-ended-by-fence")
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_streamed_progress_is_withdrawn_if_work_finishes_during_synthesis(self):
        self.stream_calendar_work(finish_during_synthesis=True)

    def test_streamed_calendar_result_follows_the_current_answer(self):
        self.stream_availability_result()

    def test_streamed_calendar_result_withdraws_changed_evidence_during_synthesis(self):
        self.stream_availability_result(change_receipt=True)

    def test_streamed_calendar_result_can_be_interrupted_without_repeating(self):
        self.stream_availability_result(interrupt_result=True)

    def test_streamed_calendar_result_clears_playback_if_the_receipt_changes(self):
        self.stream_availability_result(change_during_playback=True)

    def stream_availability_result(
        self, *, change_receipt=False, change_during_playback=False, interrupt_result=False, native=None
    ):
        http = self.calendar_fixture()
        decoder = SpeechFixture(
            {
                b"\xa0": "Check when I am free tomorrow from eight AM to noon.",
                b"\x86": "What time is it?",
                b"\x83": "Wait.",
            }
        )
        if native:
            decoder = native.decoder
        provider_entered, release_provider = threading.Event(), threading.Event()
        side_entered, release_side = threading.Event(), threading.Event()
        result_entered, release_result = threading.Event(), threading.Event()
        rendered = []
        audio_by_code = {}
        first_received_at = {}

        def render_audio(reply, token, code, size=320):
            audio = native.synthesize(reply, token) if native else code * size
            audio_by_code[code] = audio
            return audio

        def held_read():
            provider_entered.set()
            self.assertTrue(release_provider.wait(18 if native else 9))

        def synthesize(reply, token):
            token.check()
            text = reply["text"]
            rendered.append(text)
            if text.startswith("You're busy from 9 to 10 a.m."):
                result_entered.set()
                if change_receipt:
                    self.assertTrue(release_result.wait(5))
                return render_audio(
                    reply, token, b"\x89", 24000 if interrupt_result or change_during_playback else 320
                )
            if "verified result" in text:
                return render_audio(reply, token, b"\x08")
            if "exact action" in text:
                return render_audio(reply, token, b"\xa0")
            if text == render_event("wait_for_change", channel="voice"):
                return render_audio(reply, token, b"\x79")
            self.assertRegex(text, r"\d+:\d+")
            side_entered.set()
            self.assertTrue(release_side.wait(5))
            return render_audio(reply, token, b"\x99")

        def expect_audio(client, code):
            frame = json.loads(client.recv(timeout=4))
            first_received_at[code] = time.monotonic()
            self.assertEqual(frame["eventType"], "playAudio", frame)
            chunks = bytearray(base64.b64decode(frame["media"]["payload"]))
            self.assertEqual(chunks, audio_by_code[code][:320])
            if native:
                while len(chunks) < len(audio_by_code[code]):
                    frame = json.loads(client.recv(timeout=4))
                    self.assertEqual(frame["eventType"], "playAudio", frame)
                    chunks.extend(base64.b64decode(frame["media"]["payload"]))
                self.assertEqual(chunks, audio_by_code[code])

        def source_audio(code):
            clip = native.audio[code] if native else code * (14 * 160)
            return clip + b"\xff" * (-len(clip) % 160)

        def remove_provider_window(action):
            receipt = self.store.task(action)["result"]
            del receipt["data"]["provider_window"]
            with self.store.db() as db:
                db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(receipt), action))

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=not native) as (host, client),
            paced_carrier(client) as (send, stop_media),
            ThreadPoolExecutor(1) as pool,
        ):
            try:
                send(source_audio(b"\xa0"))
                expect_audio(client, b"\xa0")
                [proposal] = self.actions()
                action = proposal["id"]
                self.assertEqual(proposal["state"], "proposed")
                self.assertEqual(http.calls, [])
                self.drain()
                self.deliver(0)
                self.now += 1
                self.sms("APPROVE " + action, "availability-approved")
                self.drain(stop=lambda: self.store.task(action)["state"] == "waiting")
                self.assertTrue(self.pilot.run_once())  # Approval acknowledgment.
                before_result = len(self.payloads)
                http.before = held_read
                worker = pool.submit(self.pilot.run_once)
                self.assertTrue(provider_entered.wait(3))
                expect_audio(client, b"\x08")
                send(b"\xff" * (22 * 160) + source_audio(b"\x86"))
                self.assertTrue(side_entered.wait(4))
                self.assertFalse(worker.done())
                provider_released_at = time.monotonic()
                release_provider.set()
                self.assertTrue(worker.result(timeout=3))
                self.assertEqual(self.store.task(action)["state"], "verified")
                self.assertFalse(result_entered.is_set())
                release_side.set()
                expect_audio(client, b"\x99")
                self.assertTrue(result_entered.wait(4))
                if change_receipt:
                    remove_provider_window(action)
                    release_result.set()
                else:
                    expect_audio(client, b"\x89")
                if change_during_playback:
                    remove_provider_window(action)
                if interrupt_result:
                    send(source_audio(b"\x83"))
                if interrupt_result or change_during_playback:
                    for _ in range(60):
                        frame = json.loads(client.recv(timeout=3))
                        if frame["eventType"] == "clear":
                            break
                        self.assertEqual(base64.b64decode(frame["media"]["payload"]), b"\x89" * 320)
                    else:
                        self.fail("Streaming playback did not clear the obsolete result audio")
                if interrupt_result:
                    expect_audio(client, b"\x79")
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.75)
                self.drain()
                self.deliver(before_result)
                result_parts = [
                    part
                    for part in self.payloads[before_result:]
                    if self.store.task(part["tag"])["parent"] == action
                ]
                if change_receipt or change_during_playback:
                    self.assertEqual(result_parts, [])
                    notice = self.store.task(identity("owner", "sms", action + ":reply:0"))
                    self.assertEqual(
                        (notice["state"], notice["error"]), ("cancelled", "status-no-longer-current")
                    )
                else:
                    self.assertTrue(result_parts)
                    for part in result_parts:
                        self.assertEqual(self.store.task(part["tag"])["state"], "delivered")
                    text = "".join(re.sub(r"^\(\d+/\d+\) ", "", part["text"]) for part in result_parts)
                    self.assertIn("9:00 AM CST", text)
                    self.assertIn("10:00 AM CST", text)
                self.assertEqual(len(http.calls), 1)
                method, url, request = http.calls[0]
                self.assertEqual((method, url), ("POST", CALENDAR_URL + "/freeBusy"))
                self.assertEqual(
                    request["json"],
                    {
                        "timeMin": "2026-11-17T08:00:00-06:00",
                        "timeMax": "2026-11-17T12:00:00-06:00",
                        "items": [{"id": "primary"}],
                        "calendarExpansionMax": 10,
                    },
                )
                result_text = next(
                    text for text in rendered if text.startswith("You're busy from 9 to 10 a.m.")
                )
                with self.store.read_db() as db:
                    self.assertFalse(
                        db.execute("SELECT 1 FROM messages WHERE content=?", (result_text,)).fetchone()
                    )
            finally:
                release_provider.set()
                release_side.set()
                release_result.set()
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "carrier-stop")
        final = [entry for entry in host.report["timing"] if entry["kind"] == "work-result"]
        if change_receipt:
            self.assertTrue(all(entry["submitted_chunks"] == 0 for entry in final))
            self.assertEqual(host.report["withdrawn_progress"], 1)
        elif interrupt_result or change_during_playback:
            self.assertEqual(len(final), 1)
            self.assertLess(final[0]["submitted_samples"], 24000)
            reason = "caller-interruption" if interrupt_result else "work-result-withdrawn"
            self.assertEqual(host.report["clear_reasons"], {reason: 1})
        else:
            self.assertEqual(len(final), 1)
            self.assertEqual(final[0]["submitted_samples"], len(audio_by_code[b"\x89"]))
        return host.report | {
            "fixture_to_first_result_ms": (first_received_at[b"\x89"] - provider_released_at) * 1000
            if b"\x89" in first_received_at
            else None,
        }

    def test_late_socket_polls_keep_sample_cadence_with_bounded_catch_up(self):
        call = object.__new__(_Call)
        issued = []
        call.stream = SimpleNamespace(
            generation=3,
            play=lambda generation, pcm: issued.append((generation, pcm)) or True,
            estimated_playback_end=0.0,
        )
        call.session = SimpleNamespace(current=lambda generation: generation == 2)
        call.capture = None
        call.timing = []
        call.echo = PhoneEcho()
        reply = _SpokenReply(2, 3, "fixture", b"x" * 1600, {})
        with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.0):
            call._receive_reply(reply, {"end_of_speech_at": 9.0})
        for actual, deadline in ((10.0, 10.04), (10.055, 10.08), (10.08, 10.12), (10.5, 10.52)):
            call.stream.estimated_playback_end = 10.14 if actual == 10.08 else 0.0
            with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=actual):
                call._submit_audio(actual)
            self.assertAlmostEqual(call.play_at, deadline)
            self.assertAlmostEqual(call.echo_until, 10.44 if actual == 10.08 else actual + 0.34)
        self.assertEqual(issued, [(3, b"x" * 320)] * 4)
        self.assertEqual(call.metrics["submitted_samples"], 1280)
        self.assertAlmostEqual(call.metrics["submission_span_ms"], 500)

    def test_reply_ready_during_caller_speech_stays_off_wire(self):
        self.stream_reply_at_caller_onset("Wait, actually Friday.")

    def test_reply_ready_during_backchannel_resumes_without_a_clear(self):
        self.stream_reply_at_caller_onset("mm him")

    def test_expired_reply_words_do_not_block_a_wait_during_next_synthesis(self):
        self.model.plan = {"reply": "Please wait for the update.", "action": None}
        first, stale, repair = (code * 320 for code in (b"\x89", b"\x98", b"\x79"))
        rendering = SimpleQueue()
        rendered = []
        release = threading.Event()
        decoder = SpeechFixture(
            {b"\xa0": "Check the project name.", b"\x90": "What time is it?", b"\x80": "Wait."}
        )

        def synthesize(reply, token):
            rendered.append(reply["text"])
            if "wait for the update" in reply["text"]:
                return first
            if "time" in reply["text"].casefold():
                rendering.put(token)
                if not release.wait(4):
                    raise RuntimeError("fixture-render-timeout")
                token.check()
                return stale
            return repair

        def audio():
            result = json.loads(client.recv(timeout=3))
            self.assertEqual(result["eventType"], "playAudio")
            return base64.b64decode(result["media"]["payload"])

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            try:
                send(b"\xa0" * (14 * 160))
                self.assertEqual(audio(), first)
                send(b"\xff" * (24 * 160))
                send(b"\x90" * (14 * 160))
                blocked = rendering.get(timeout=3)
                send(b"\x80" * (14 * 160))
                self.assertTrue(blocked.event.wait(0.6), "The earlier spoken 'wait' masked the caller.")
                self.assertEqual(json.loads(client.recv(timeout=2))["eventType"], "clear")
                release.set()
                self.assertEqual(audio(), repair)
                stop_media()
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        self.assertEqual(host.report["turns"], 3)
        self.assertEqual(host.report["clear_reasons"], {"caller-interruption": 1})
        self.assertEqual(rendered[-1], render_event("wait_for_change", preferences={}, channel="voice"))
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_reply_started_during_backchannel_capture_becomes_an_echo_reference(self):
        rendering, release = threading.Event(), threading.Event()
        reply_audio = b"\x89" * 6400
        decoder = SpeechFixture(
            {b"\xa0": "Check the project name.", b"\x90": "mm him", b"\x80": "The project is called Iris."}
        )

        def synthesize(reply, token):
            rendering.set()
            if not release.wait(4):
                raise RuntimeError("fixture-render-timeout")
            token.check()
            return reply_audio

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            try:
                send(b"\xa0" * (14 * 160))
                self.assertTrue(rendering.wait(3))
                send(b"\x90" * (14 * 160))
                release.set()
                first = json.loads(client.recv(timeout=3))
                self.assertEqual(first["eventType"], "playAudio")
                send(b"\x80" * (18 * 160))
                received = bytearray(base64.b64decode(first["media"]["payload"]))
                while len(received) < len(reply_audio):
                    event = json.loads(client.recv(timeout=2))
                    self.assertEqual(event["eventType"], "playAudio")
                    received.extend(base64.b64decode(event["media"]["payload"]))
                self.assertEqual(received, reply_audio)
                send(b"\xff" * (50 * 160))
                stop_media()
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        self.assertEqual(host.report["turns"], 1)
        self.assertEqual(host.report["clear_submissions"], 0)
        self.assertTrue(host.report["timing"][0]["released_after_backchannel"])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def stream_reply_at_caller_onset(self, interruption):
        rendered, onset, decode = (threading.Event() for _ in range(3))
        release_reply = threading.Event()
        stimulus = b"\x90"
        marker = b"\x89" * 320
        next_marker = b"\x98" * 320

        class HeldDecoder(SpeechFixture):
            def feed(self, pcm):
                final, text = super().feed(pcm)
                if text == interruption:
                    onset.set()
                    if not decode.wait(4):
                        raise RuntimeError("fixture-decode-timeout")
                return final, text

        decoder = HeldDecoder({b"\xa0": "What time is it?", stimulus: interruption})

        def synthesize(reply, token):
            initial = not rendered.is_set()
            rendered.set()
            if not release_reply.wait(4):
                raise RuntimeError("fixture-render-timeout")
            token.check()
            return marker if initial else next_marker

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            try:
                send(b"\xa0" * (14 * 160))
                self.assertTrue(rendered.wait(4), host.report)
                send(stimulus * (15 * 160))
                self.assertTrue(onset.wait(2))
                release_reply.set()
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.16)
                decode.set()
                send(b"\xff" * (57 * 160))
                event = json.loads(client.recv(timeout=2))
                self.assertEqual(event["eventType"], "playAudio")
                self.assertEqual(
                    base64.b64decode(event["media"]["payload"]),
                    marker if interruption == "mm him" else next_marker,
                )
                stop_media()
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                decode.set()
                release_reply.set()
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["clear_submissions"], 0)
        self.assertEqual(host.report["clear_reasons"], {})
        self.assertEqual(host.report["turns"], 1 if interruption == "mm him" else 2)
        first = host.report["timing"][0]
        self.assertTrue(first["held_for_caller"])
        if interruption == "mm him":
            self.assertGreater(first["first_audio_hold_ms"], 100)
            # A late poll may let the bounded hold expire first. The
            # explicit early-release branch is exercised on a fixed clock.
            self.assertEqual(first["submitted_samples"], len(marker))
        else:
            self.assertEqual(first["submitted_samples"], 0)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_unresolved_noise_and_backchannel_continuation_have_bounded_holds(self):
        call = object.__new__(_Call)
        issued = []
        call.stream = SimpleNamespace(
            generation=3,
            play=lambda generation, pcm: issued.append((generation, pcm)) or True,
            estimated_playback_end=0.0,
        )
        call.session = SimpleNamespace(current=lambda generation: generation == 2)
        call.timing = []
        call.echo = PhoneEcho()
        reply = _SpokenReply(2, 3, "fixture", b"x" * 640, {})
        for backchannel, deadline in ((False, 1.20), (True, 1.85)):
            with self.subTest(backchannel=backchannel):
                issued.clear()
                call.capture = SimpleNamespace(
                    recognized_backchannel=lambda: backchannel,
                    resumed_after_pause=True,
                    backchannel_quiet=lambda: False,
                )
                with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.0):
                    call._receive_reply(reply, {"end_of_speech_at": 9.0})
                call._submit_audio(10 + deadline - 0.01)
                self.assertEqual(issued, [])
                first = 10 + deadline + 0.01
                with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=first):
                    call._submit_audio(first)
                with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=first + 0.04):
                    call._submit_audio(first + 0.04)
                self.assertEqual(issued, [(3, b"x" * 320)] * 2)
                self.assertAlmostEqual(call.metrics["first_audio_hold_ms"], (first - 10) * 1000)

    def test_backchannel_release_needs_stable_words_and_decoded_quiet(self):
        capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, True, "")
        capture.endpoint.observe("mm", 11200)
        capture.endpoint.observe("mm him", 14080)
        self.assertTrue(capture.recognized_backchannel())
        self.assertFalse(capture.backchannel_quiet())
        capture.endpoint.observe("mm him", 15680)
        self.assertTrue(capture.backchannel_quiet())
        capture.last_voice_end = 16000
        self.assertFalse(capture.backchannel_quiet())

    def test_phone_readback_keeps_only_aligned_scores_across_final_segments(self):
        for watch, mixed, first, more, expected in (
            (True, True, ("move it to Friday", (0.51, 1.0, 1.0, 1.0)), ("", ()), None),
            (True, False, ("move it to Friday", (0.51, 1.0, 1.0, 1.0)), ("", ()), None),
            (True, False, ("move it", (1.0, 1.0)), ("to Friday", (1.0, 1.0)), "move it to Friday"),
            (True, False, ("move it", (1.0, 1.0)), ("to Friday", (1.0, 0.51)), None),
            (True, False, ("move-it .", (0.51, 1.0)), ("to Friday", (1.0, 1.0)), "move-it . to Friday"),
            (False, False, ("how are you", (0.51, 1.0, 1.0)), ("", ()), "how are you"),
            (False, False, ("mmm actually Friday", (1.0, 1.0, 0.51)), ("", ()), None),
            (False, False, ("Actually Friday", (1.0, 1.0)), ("", ()), "Actually Friday"),
            (False, False, ("Actually talk slower", (1.0, 1.0, 0.51)), ("", ()), "Actually talk slower"),
        ):
            with self.subTest(watch=watch, mixed=mixed, first=first, more=more):
                call = object.__new__(_Call)
                call.compare_readback_opening = False
                capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, watch, "")
                capture.gate.confirmed = True
                capture.voiced = 6400
                capture.playback_mixed = mixed
                capture.finishing_at = 1.0
                call.capture = capture
                call.recognition = SimpleNamespace(current=lambda _: True, cancel=lambda: None)
                for kind, (text, scores) in (("feed", first), ("flush", more)):
                    call._decode(
                        RecognitionResult(
                            1, capture.id, kind, 6400, final=True, text=text, word_confidences=scores
                        )
                    )
                self.assertEqual(call.pending[0], expected)
                self.assertIsNone(call.capture)

    def test_mixed_phone_readback_detects_a_revised_opening_despite_high_confidence(self):
        unstable = (
            ("get on", False),
            ("I'm currently", False),
            ("congressional", False),
            ("get on for a short conversation", True),
        )
        correction = (
            ("weight", False),
            ("wait", False),
            ("wait for", False),
            ("wait", True),
            ("Friday", False),
            ("act", False),
            ("actually", False),
            ("actually Friday", True),
        )
        for mixed, hypotheses, expected in (
            (True, unstable, None),
            (False, unstable, "get on for a short conversation"),
            (True, correction, "wait actually Friday"),
        ):
            with self.subTest(mixed=mixed, expected=expected):
                call = object.__new__(_Call)
                call.compare_readback_opening = False
                capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, True, "")
                capture.gate.confirmed = True
                capture.voiced = 6400
                capture.playback_mixed = mixed
                capture.finishing_at = 1.0
                call.capture = capture
                call.recognition = SimpleNamespace(current=lambda _: True, cancel=lambda: None)
                for index, (text, final) in enumerate(hypotheses):
                    kind = "flush" if index == len(hypotheses) - 1 else "feed"
                    call._decode(
                        RecognitionResult(
                            1,
                            capture.id,
                            kind,
                            index * 1600,
                            final=final,
                            text=text,
                            word_confidences=(0.99,) * len(text.split()) if final else (),
                        )
                    )
                self.assertEqual(call.pending[0], expected)
                self.assertIsNone(call.capture)

    def test_clean_restatement_still_requires_reliable_words(self):
        text = "Actually this Friday after lunch"
        for scores, expected in (
            ((1.0, 1.0, 0.4, 1.0, 1.0), None),
            ((0.99,) * 5, text),
        ):
            with self.subTest(expected=expected):
                call = object.__new__(_Call)
                call.compare_readback_opening = False
                capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, False, "")
                capture.voiced = 6400
                capture.awaiting_restatement = True
                capture.finishing_at = 1.0
                call.capture = capture
                call.restatement_until = 10.0
                call.recognition = SimpleNamespace(current=lambda _: True, cancel=lambda: None)
                call._decode(
                    RecognitionResult(1, capture.id, "flush", 6400, True, text, word_confidences=scores)
                )
                self.assertEqual(call.pending[0], expected)
                self.assertEqual(call.restatement_until, 10.0 if expected is None else 0.0)

    def test_post_backchannel_yield_preserves_packet_order_and_resumes_after_quiet(self):
        from imperium.pilot.bandwidth_speech_host import _PlaybackYield

        call = object.__new__(_Call)
        issued = []
        call.stream = SimpleNamespace(
            generation=3,
            play=lambda generation, pcm: issued.append((generation, pcm)) or True,
            estimated_playback_end=0.0,
        )
        call.session = SimpleNamespace(current=lambda generation: generation == 2)
        call.capture = None
        call.timing = []
        call.echo = PhoneEcho()
        with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.0):
            call._receive_reply(
                _SpokenReply(2, 3, "fixture", b"x" * 320 + b"y" * 320, {}), {"end_of_speech_at": 9.0}
            )
            call._submit_audio(10.0)
        hold = call.playback_yield = _PlaybackYield(11.0)
        binding = TurnBinding("fixture", "owner", "call", 1)

        def observe(voiced, now):
            return hold.observe(PcmFrame(binding, 0, now - 0.02, bytes(640)), voiced, now)

        self.assertFalse(observe(True, 10.05))
        self.assertFalse(observe(False, 10.07))
        self.assertFalse(hold.holding(10.07))
        for now in (10.10, 10.12, 10.14):
            self.assertFalse(observe(True, now))
        self.assertTrue(observe(True, 10.16))
        call._submit_audio(10.17)
        self.assertEqual(issued, [(3, b"x" * 320)])
        with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.43):
            call._submit_audio(10.43)
        self.assertEqual(issued, [(3, b"x" * 320), (3, b"y" * 320)])
        self.assertIsNone(call.playback_yield)

    def test_post_backchannel_yield_expires_even_during_remaining_activity(self):
        from imperium.pilot.bandwidth_speech_host import _PlaybackYield

        hold = _PlaybackYield(11.0)
        binding = TurnBinding("fixture", "owner", "call", 1)
        self.assertTrue(hold.observe(PcmFrame(binding, 0, 10.02, bytes(2560)), True, 10.10))
        for now in (10.30, 10.50, 10.70, 10.90, 10.94):
            hold.observe(PcmFrame(binding, 0, now - 0.08, bytes(2560)), True, now)
        self.assertTrue(hold.holding(10.94))
        hold.observe(PcmFrame(binding, 0, 10.88, bytes(2560)), True, 10.96)
        self.assertFalse(hold.holding(10.96))
        self.assertFalse(_PlaybackYield(11.0).observe(PcmFrame(binding, 0, 10.93, bytes(2560)), True, 11.01))

    def test_post_backchannel_yield_uses_fresh_audio_without_matched_return(self):
        from dataclasses import replace
        from imperium.pilot.bandwidth_speech_host import _PlaybackYield

        binding = TurnBinding("fixture", "owner", "call", 1)
        for condition in ("late-packets", "before-playback", "filtered-return", "fresh-caller"):
            with self.subTest(condition=condition):
                call = object.__new__(_Call)
                call.playback = b"remaining-reply"
                call.playback_yield = _PlaybackYield(11.0)
                call.received_frames = call.max_media_lag_ms = 0
                call.echo = SimpleNamespace(
                    reduce=lambda frame, now: replace(frame) if condition == "filtered-return" else frame
                )
                call.recovery = None
                call.capture = SimpleNamespace(finishing_at=10.0, cleared_echo_until=0.0)
                call._remember = lambda frame: None
                call.metrics = {}
                for index in range(4):
                    captured = (9.87 if condition == "before-playback" else 10.02) + index * 0.02
                    frame = PcmFrame(binding, index * 320, captured, struct.pack("<320h", *((800,) * 320)))
                    delay = {"late-packets": 0.40, "before-playback": 0.20}.get(condition, 0.02)
                    received = captured + delay
                    with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=received):
                        call.receive(frame)
                self.assertEqual(call.playback, b"remaining-reply")
                self.assertEqual(
                    bool(call.metrics.get("yielded_after_backchannel")), condition == "fresh-caller"
                )
                if condition == "fresh-caller":
                    assert call.playback_yield is not None
                    self.assertTrue(call.playback_yield.holding(10.11))
                    with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.4):
                        call.receive(frame)
                        call.receive(replace(frame, captured_at=10.38))
                    self.assertFalse(call.playback_yield.holding(10.4))

    def test_hesitation_and_possible_echo_keep_the_normal_hold(self):
        capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, True, "")
        capture.endpoint.observe("um", 8800)
        capture.endpoint.observe("um", 13600)
        self.assertFalse(capture.recognized_backchannel())
        capture.endpoint.observe("mm", 14400)
        capture.endpoint.observe("mm", 16000)
        self.assertTrue(capture.recognized_backchannel())
        capture.playback_filtered = True
        self.assertFalse(capture.recognized_backchannel())

    def test_unresolved_short_watch_keeps_one_pause_for_a_late_wait(self):
        capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 5120, 0.32, True, "")
        capture.voiced = 5120
        self.assertEqual(capture.endpoint_patience(), 1520)
        capture.endpoint.observe("wait", 19000)
        capture.gate.offer("wait")
        self.assertEqual(capture.endpoint_patience(), 1520)
        capture.endpoint.observe("wait actually Friday", 36000)
        self.assertEqual(capture.endpoint_patience(), 720)

        for watch, voiced in ((False, 5120), (True, 1600), (True, 8320)):
            with self.subTest(watch=watch, voiced=voiced):
                capture = _Capture("fixture", 0, 0, (), 0, 0, 0, voiced, voiced / 16000, watch, "")
                capture.voiced = voiced
                self.assertEqual(capture.endpoint_patience(), 720)

    def test_shorter_decoder_packets_preserve_backchannel_stability(self):
        capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 4800, 0.3, True, "")
        with patch("imperium.pilot.bandwidth_speech_host._FRAME_SAMPLES", 640):
            capture.endpoint.observe("mmm", 12000)
            capture.endpoint.observe("mmm", 12960)
            self.assertFalse(capture.backchannel_quiet())
            capture.endpoint.observe("mmm", 13600)
            self.assertTrue(capture.backchannel_quiet())

    def test_streamed_backchannel_does_not_create_an_owner_turn_between_replies(self):
        def synthesize(*_):
            self.fail("A backchannel requested an assistant reply")

        with self.stream_speech(lambda: SpeechFixture({b"\xa0": "mm him"}), synthesize) as (host, client):
            began = time.monotonic()
            for sequence, code in enumerate([b"\xa0"] * 14 + [b"\xff"] * 52, 1):
                client.send(media_frame(sequence, code * 160))
                time.sleep(max(0, began + sequence / 50 - time.monotonic()))
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["turns"], 0)
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)

    def test_guessed_word_after_backchannel_does_not_cut_streamed_reply(self):
        guessed = threading.Event()
        question = "What time is it?"

        class BackchannelDecoder(SpeechFixture):
            def feed(self, pcm):
                final, text = super().feed(pcm)
                if text == "mm how":
                    guessed.set()
                return final, text

            def flush(self):
                return "mmm" if self.text == "mm how" else super().flush()

        decoder = BackchannelDecoder({b"\xa0": question, b"\x90": "mm how"})
        samples = b"\x08" * (320 * 24)
        with (
            self.stream_speech(lambda: decoder, lambda *_: samples, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def packet():
                event = json.loads(client.recv(timeout=5))
                self.assertEqual(event["eventType"], "playAudio")
                return base64.b64decode(event["media"]["payload"], validate=True)

            send(b"\xa0" * (160 * 15))
            actual = bytearray(packet())
            send(b"\x90" * (160 * 16))
            self.assertTrue(guessed.wait(3))
            while len(actual) < len(samples):
                actual.extend(packet())
            self.assertEqual(actual, samples)
            with self.assertRaises(TimeoutError):
                client.recv(timeout=0.8)
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(4))
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(host.report["clear_submissions"], 0)
        self.assertEqual(host.report["turns"], 1)
        with self.store.db() as db:
            self.assertEqual(
                [tuple(row) for row in db.execute("SELECT role,content FROM messages")], [("user", question)]
            )
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.payloads, [])

    def calendar_fixture(self):
        http = GoogleHTTP()
        tokens = EncryptedTokenStore(self.directory / "google-fixture", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=http, clock=lambda: self.now
        )
        self.pilot.local_token_store = tokens
        return http

    def calendar_guest_voice_request(self):
        http = self.calendar_fixture()
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-12-03"},
                    "start_time": "14:00",
                    "end_time": "14:30",
                    "timezone": "America/Chicago",
                    "calendar_id": "primary",
                    "summary": "Radio practice",
                    "attendees": ["guess@example.test"],
                    "send_updates": "all",
                },
            },
        }
        return http, (
            "Schedule Radio practice on Thursday December 3, 2026, "
            "from 2 PM to 2:30 PM America/Chicago and invite Joe."
        )

    def gather_calendar_handoff(self, request, *, delay_after_question=0):
        entry = self.authenticate()
        status, pending = self.follow(entry, text=request)
        self.assertEqual(status, "200 OK")
        self.wait(1)
        status, question = self.follow(ET.fromstring(pending).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertEqual((self.actions(), self.payloads), ([], []))
        self.now += delay_after_question
        status, pending = self.follow(ET.fromstring(question).find("Gather"), text="Text me instead.")
        self.assertEqual(status, "200 OK")
        self.wait(2)
        status, reply = self.follow(ET.fromstring(pending).find("Redirect"))
        self.assertEqual(status, "200 OK")
        return ET.fromstring(reply).find("Gather")

    def stream_question_to_text(self, request):
        decoder = SpeechFixture({b"\xa0": request, b"\x92": "Text me instead."})
        spoken = []

        def synthesize(reply, _token):
            spoken.append(reply["text"])
            return b"\x17" * 960

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            for code in (b"\xa0", b"\x92"):
                send(code * 2240 + b"\xff" * 7360)
                received = 0
                while received < 3:
                    try:
                        packet = json.loads(client.recv(timeout=5))
                    except TimeoutError:
                        self.fail(f"No playback for fixture turn {code!r}: {host.report}, {spoken}")
                    self.assertIn(packet["eventType"], {"clear", "playAudio"})
                    received += packet["eventType"] == "playAudio"
                if code == b"\xa0":
                    self.assertIn("text me instead", spoken[0])
                    self.assertEqual((self.actions(), self.payloads), ([], []))
                    send(b"\xff" * 4800)
            self.assertIn("queued a text", spoken[-1])
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM messages WHERE role='assistant' AND event_id LIKE 'local-voice:%'"
                ).fetchone()[0],
                0,
            )

    def test_stream_calendar_guest_handoff_preserves_the_draft_and_requires_approval(self):
        http, request = self.calendar_guest_voice_request()
        self.stream_question_to_text(request)
        self.drain()
        [handoff] = self.payloads
        self.assertEqual(
            handoff["text"], "For the Calendar draft, send me each guest's email address or say no guests."
        )
        self.assertEqual(self.store.task(handoff["tag"])["state"], "submitted")
        self.now += 1
        self.deliver(0)
        self.now += 1
        self.pilot.reasoner = None
        answer = "Use joe@example.test and lee@example.test."
        self.sms(answer, "guest-after-stream")
        self.sms(answer, "guest-after-stream")
        self.drain()
        [action] = self.actions()
        operation = self.store.task(action["id"])
        self.assertEqual(operation["state"], "proposed")
        self.assertEqual(
            operation["args"]["calendar_plan"]["guest_question"]["handoff_task_id"], handoff["tag"]
        )
        self.assertEqual(http.create_count, 0)
        self.assertEqual(len(self.model.contexts), 1)

        self.now += 1
        self.sms("APPROVE " + action["id"], "guest-stream-early-approval")
        self.drain()
        self.assertEqual(self.store.task(action["id"])["state"], "proposed")
        self.assertEqual(http.create_count, 0)
        self.deliver(1)
        self.now += 1
        self.sms("APPROVE " + action["id"], "guest-stream-approval")
        self.drain()
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        [event] = http.events.values()
        self.assertEqual(event["summary"], "Radio practice")
        self.assertEqual(event["start"]["dateTime"], "2026-12-03T14:00:00-06:00")
        self.assertEqual(event["end"]["dateTime"], "2026-12-03T14:30:00-06:00")
        self.assertEqual(
            [attendee["email"] for attendee in event["attendees"]], ["joe@example.test", "lee@example.test"]
        )
        self.assertEqual(http.create_count, 1)

    def gather_work_handoff(self):
        http = self.calendar_fixture()
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.model.plan = {
            "reply": "Draft prepared.",
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "earlier@example.test", "subject": "Separate", "body": "Earlier draft."},
            },
        }
        self.sms(
            'Draft an email to earlier@example.test with subject "Separate" and body "Earlier draft."',
            "earlier-work",
        )
        self.drain()
        [earlier] = self.actions()
        self.now += 1
        entry = self.authenticate()
        self.model.plan = {
            "reply": "Draft prepared.",
            "action": {
                "name": "gmail.send",
                "arguments": {"to": "crew@example.test", "subject": "Radio check", "body": "Ready."},
            },
        }
        request = 'Draft an email to crew@example.test with subject "Radio check" and body "Ready."'
        status, xml = self.follow(entry, text=request)
        self.assertEqual(status, "200 OK")
        self.wait(1)
        status, voice_review = self.follow(ET.fromstring(xml).find("Redirect"))
        self.assertEqual(status, "200 OK")
        _, spoken = self.actions()
        self.now += 1
        status, xml = self.follow(ET.fromstring(voice_review).find("Gather"), text="Text me instead.")
        self.assertEqual(status, "200 OK")
        self.wait(2)
        status, queued = self.follow(ET.fromstring(xml).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertIn("queued a text", queued)
        self.drain()
        [handoff] = [
            payload for payload in self.payloads if payload["text"] == "We can pick up here by text."
        ]
        self.now += 1
        self.deliver(0)
        self.assertEqual(self.store.task(handoff["tag"])["state"], "delivered")
        return http, earlier, spoken

    def test_delivered_gather_handoff_binds_the_first_sms_status_to_spoken_work(self):
        http, earlier, spoken = self.gather_work_handoff()
        self.now += 1
        model_calls = len(self.model.contexts)
        self.sms("Any update?", "status-after-gather-handoff")
        turn = identity("owner", "conversation", "status-after-gather-handoff")
        self.assertEqual(self.store.task(turn)["args"].get("status_target"), spoken["id"])
        self.drain()
        result = self.store.task(turn)["result"]
        self.assertIn("waiting for exact approval", result["reply"])
        self.assertEqual(result["presentation"]["work_status"]["task_id"], spoken["id"])
        self.assertEqual(self.store.task(earlier["id"])["state"], "proposed")
        self.assertEqual(http.calls, [])
        self.assertEqual(len(self.model.contexts), model_calls)

    def test_delivered_gather_handoff_rechecks_only_the_spoken_gmail_send(self):
        http, earlier, spoken = self.gather_work_handoff()
        action = spoken["id"]
        self.now += 1
        http.fail_send = "after"
        self.assertTrue(self.store.approve("owner", action))
        self.drain()
        self.assertEqual(self.store.task(action)["state"], "uncertain")
        self.assertEqual(http.send_count, 1)
        calls_at, replies_at, model_calls = len(http.calls), len(self.payloads), len(self.model.contexts)

        self.pilot.store = self.store = Store(self.store.path, clock=lambda: self.now)
        self.sms("Please check Google again.", "recheck-after-gather-handoff")
        turn = identity("owner", "conversation", "recheck-after-gather-handoff")
        self.assertEqual(self.store.task(turn)["args"].get("recheck_target"), action)
        self.drain()
        self.sms("Please check Google again.", "recheck-after-gather-handoff")
        self.drain()
        self.assertEqual([method for method, _, _ in http.calls[calls_at:]], ["GET", "GET"])
        verified = self.store.task(action)
        self.assertEqual(verified["state"], "verified")
        self.assertEqual(self.store.task(earlier["id"])["state"], "proposed")
        self.assertEqual(len(self.model.contexts), model_calls)
        replies = self.payloads[replies_at:]
        self.assertTrue(all(self.store.task(item["tag"])["parent"] == turn for item in replies), replies)
        self.assertIn("Sent folder", " ".join(item["text"] for item in replies))
        self.deliver(replies_at)
        self.assertTrue(all(self.store.task(item["tag"])["state"] == "delivered" for item in replies))
        [sent] = http.messages
        message = http.parsed(sent)
        self.assertEqual(str(message["To"]), "crew@example.test")
        self.assertEqual(str(message["Subject"]), "Radio check")
        self.assertEqual(message.get_content().rstrip("\r\n"), "Ready.")
        self.assertEqual(http.send_count, 1)

    def gather_mail_recipient_handoff(self):
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        contacts.save(self.store, "owner", "Alex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "alex.rivera@example.test")
        texts = self.rcs_review_route()
        self.gather_calendar_handoff(
            'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        )
        return http, texts

    def test_gather_mail_recipient_handoff_delivers_the_pending_question_and_exact_review(self):
        http, texts = self.gather_mail_recipient_handoff()
        self.drain()
        [question] = texts
        self.assertIn("Alex Chen", question["text"])
        self.assertIn("Alex Rivera", question["text"])
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.rcs_text("recipient", "Please use Alex Rivera")
        self.drain()
        [action] = self.actions()
        saved = self.store.task(action["id"])
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(
            saved["args"]["arguments"],
            {
                "to": "alex.rivera@example.test",
                "subject": "Arrival",
                "body": "Ten minutes late.",
            },
        )
        self.assertEqual(http.calls, [])
        self.assertEqual(self.model.contexts, [])
        self.rcs_review_delivery(texts, 1)
        self.now += 1
        self.rcs_approve("approval", action["id"])
        self.drain()
        self.assertEqual(http.send_count, 1)
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        sent = http.parsed("sent1")
        self.assertEqual(str(sent["To"]), "alex.rivera@example.test")
        self.assertEqual(str(sent["Subject"]), "Arrival")
        self.assertEqual(sent.get_content().rstrip("\r\n"), "Ten minutes late.")

    def test_gather_mail_recipient_handoff_cannot_bind_an_early_or_wrong_route_answer(self):
        http, texts = self.gather_mail_recipient_handoff()
        self.drain()
        self.now += 1
        self.rcs_text("early-recipient", "Alex Rivera")
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.drain()
        self.assertEqual(self.actions(), [])
        self.assertIn("after it arrives", texts[-1]["text"])
        self.now += 1
        self.sms("Alex Rivera", "wrong-route-answer")
        self.drain()
        saved = self.store.task(identity("owner", "conversation", "wrong-route-answer"))["result"]
        self.assertIn("repeat the email request", saved["reply"])
        self.assertEqual(self.actions(), [])
        self.assertEqual((http.calls, self.model.contexts), ([], []))

    def test_gather_mail_recipient_handoff_requires_a_fresh_answer_after_delivery(self):
        http, texts = self.gather_mail_recipient_handoff()
        self.drain()
        early = self.now
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.rcs_text("carrier-held-recipient", "Alex Chen", sent_at=early)
        self.drain()
        self.assertEqual(self.actions(), [])
        self.assertIn("after it arrives", texts[-1]["text"])
        self.now += 1
        self.rcs_text("fresh-recipient", "Alex Rivera, please")
        self.drain()
        [action] = self.actions()
        saved = self.store.task(action["id"])
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(saved["args"]["arguments"]["to"], "alex.rivera@example.test")
        self.assertEqual((http.calls, self.model.contexts), ([], []))

    def test_gather_mail_recipient_handoff_skips_a_contact_changed_before_send(self):
        http, texts = self.gather_mail_recipient_handoff()
        contacts.save(self.store, "owner", "Alex Rivera", "changed@example.test")
        self.drain()
        self.assertEqual((texts, self.actions(), http.calls, self.model.contexts), ([], [], [], []))

    def test_gather_mail_recipient_handoff_checks_contact_changes_after_delivery(self):
        http, texts = self.gather_mail_recipient_handoff()
        self.drain()
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.assertTrue(contacts.remove(self.store, "owner", "Alex Chen"))
        self.now += 1
        self.rcs_text("answer-with-stale-contact", "Alex Rivera")
        self.drain()
        self.assertIn("repeat the email request", texts[-1]["text"])
        self.assertEqual((self.actions(), http.calls, self.model.contexts), ([], [], []))

    def test_gather_mail_recipient_handoff_late_delivery_keeps_the_call_open(self):
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.runtime.max_call_seconds = self.runtime.adapter.max_call_seconds = 1200
        contacts.save(self.store, "owner", "Alex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "alex.rivera@example.test")
        watch = self.gather_calendar_handoff(
            'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."',
            delay_after_question=898,
        )
        self.assertTrue(watch.attrib["gatherUrl"].endswith("handoff=1"))
        self.assertTrue(self.pilot.run_once())
        [handoff] = self.payloads
        self.now += 2
        self.deliver(0)
        self.assertEqual(self.store.task(handoff["tag"])["state"], "delivered")
        status, reply = self.follow(watch, text="Speech timeout elapsed before transcription", digits="")
        self.assertEqual(status, "200 OK")
        resumed = ET.fromstring(reply).find("Gather")
        self.assertIsNotNone(resumed, reply)
        self.assertIn("repeat the email request", resumed.findtext("SpeakSentence"))
        self.assertNotIn("handoff=1", resumed.attrib["gatherUrl"])
        self.assertEqual((self.actions(), http.calls, self.model.contexts), ([], [], []))

    def test_gather_mail_recipient_handoff_allows_an_unrelated_question_after_expiry(self):
        http, texts = self.gather_mail_recipient_handoff()
        self.drain()
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 900
        self.pilot.daily_model_calls = 1
        self.model.plan = {"reply": "A kestrel is a small falcon.", "action": None}
        self.rcs_text("ordinary-question", "What is a kestrel?")
        self.drain()
        self.assertIn("small falcon", texts[-1]["text"])
        self.assertEqual((self.actions(), http.calls, len(self.model.contexts)), ([], [], 1))

    def test_gather_mail_recipient_handoff_asks_for_an_address_when_sms_changes_a_name(self):
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        self.pilot.sms_adapter.handoff_available = lambda _: True
        contacts.save(self.store, "owner", "Alex Muñoz", "alex.munoz@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "alex.rivera@example.test")
        self.gather_calendar_handoff(
            'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        )
        self.drain()
        [handoff] = self.payloads
        self.assertIn("exact email address", handoff["text"])
        self.now += 1
        self.deliver(0)
        self.now += 1
        self.sms("Alex Rivera", "hidden-alias-answer")
        self.drain()
        self.assertEqual(self.actions(), [])
        self.assertIn("email address", self.payloads[-1]["text"])
        self.now += 1
        self.deliver(1)
        self.now += 1
        self.sms("alex.rivera@example.test", "explicit-address-after-handoff")
        self.drain()
        [action] = self.actions()
        saved = self.store.task(action["id"])
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(saved["args"]["arguments"]["to"], "alex.rivera@example.test")
        self.assertIn(handoff["tag"], saved["args"]["mail_handoff_sources"])
        self.assertEqual((http.calls, self.model.contexts), ([], []))

    def test_stream_mail_recipient_handoff_uses_sms_delivery_without_assuming_playback(self):
        http = self.calendar_fixture()
        self.pilot.daily_model_calls = 0
        self.pilot.sms_adapter.handoff_available = lambda _: True
        contacts.save(self.store, "owner", "Alex Chen", "alex.chen@example.test")
        contacts.save(self.store, "owner", "Alex Rivera", "alex.rivera@example.test")
        self.stream_question_to_text(
            'Draft an email to Alex with subject "Arrival" and body "Ten minutes late."'
        )
        self.drain()
        [handoff] = self.payloads
        self.assertIn("Alex Chen", handoff["text"])
        self.assertIn("Alex Rivera", handoff["text"])
        self.now += 1
        self.deliver(0)
        self.now += 1
        self.sms("Use Alex Chen", "recipient-after-stream-handoff")
        self.sms("Use Alex Chen", "recipient-after-stream-handoff")
        self.drain()
        [action] = self.actions()
        saved = self.store.task(action["id"])
        self.assertEqual(saved["state"], "proposed")
        self.assertEqual(saved["args"]["arguments"]["to"], "alex.chen@example.test")
        self.assertEqual((http.calls, self.model.contexts), ([], []))
        self.now += 1
        self.deliver(1)
        self.now += 1
        self.sms("APPROVE " + action["id"], "mail-approval-after-stream")
        self.drain()
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        self.assertEqual(http.send_count, 1)
        sent = http.parsed("sent1")
        self.assertEqual(str(sent["To"]), "alex.chen@example.test")
        self.assertEqual(str(sent["Subject"]), "Arrival")
        self.assertEqual(sent.get_content().rstrip("\r\n"), "Ten minutes late.")

    def test_gather_calendar_guest_handoff_asks_again_after_an_early_answer(self):
        http, request = self.calendar_guest_voice_request()
        self.gather_calendar_handoff(request)
        self.drain()
        [handoff] = self.payloads
        self.pilot.reasoner = None
        self.now += 1
        self.sms("joe@example.test", "handoff-early-answer")
        self.now += 1
        self.deliver(0)
        self.drain()
        result = self.store.task(identity("owner", "conversation", "handoff-early-answer"))["result"]
        self.assertIn("before I could confirm", result["reply"])
        self.assertEqual(self.actions(), [])
        self.now += 1
        self.sms("No guests.", "handoff-fresh-answer")
        self.drain()
        [action] = self.actions()
        task = self.store.task(action["id"])
        self.assertEqual(task["state"], "proposed")
        self.assertEqual(task["args"]["arguments"]["attendees"], [])
        self.assertEqual(task["args"]["arguments"]["send_updates"], "none")
        self.assertEqual(task["args"]["calendar_plan"]["guest_question"]["handoff_task_id"], handoff["tag"])
        self.assertEqual((len(self.model.contexts), http.create_count), (1, 0))

    def test_gather_calendar_guest_handoff_continues_on_the_bound_rcs_thread(self):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        self.gather_calendar_handoff(request)
        with self.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=json_set(json_remove(args,'$.calendar_handoff'),"
                "'$.calendar_guest_handoff',json_extract(args,'$.calendar_handoff')) "
                "WHERE json_type(args,'$.calendar_handoff')='object'"
            )
        self.drain()
        [handoff] = texts
        self.assertIn("each guest's email address", handoff["text"])
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.pilot.reasoner = None
        self.rcs_text("guest-rcs-answer", "joe@example.test")
        self.drain()
        [action] = self.actions()
        self.assertEqual(self.store.task(action["id"])["state"], "proposed")
        self.assertEqual((len(self.model.contexts), http.create_count, self.payloads), (1, 0, []))
        self.rcs_review_delivery(texts, 1)
        self.now += 1
        self.rcs_approve("guest-rcs-approval", action["id"])
        self.drain()
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        [event] = http.events.values()
        self.assertEqual(event["attendees"], [{"email": "joe@example.test"}])
        self.assertEqual((http.create_count, self.payloads), (1, []))

    def test_gather_calendar_guest_handoff_rejects_an_answer_on_sms_to_an_rcs_question(self):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        self.gather_calendar_handoff(request)
        self.drain()
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.pilot.reasoner = None
        self.sms("joe@example.test", "handoff-wrong-route")
        self.drain()
        result = self.store.task(identity("owner", "conversation", "handoff-wrong-route"))["result"]
        self.assertIn("couldn't match", result["reply"])
        self.assertEqual((self.actions(), http.create_count), ([], 0))

    def test_gather_calendar_guest_handoff_holds_its_queued_question_after_disconnect(self):
        http, request = self.calendar_guest_voice_request()
        self.gather_calendar_handoff(request)
        self.pilot.local_token_store.revoke("owner")
        self.pilot.sync_google_disconnect("owner")
        self.drain()
        self.assertEqual((self.payloads, self.actions(), http.create_count), ([], [], 0))

    def test_gather_calendar_handoff_does_not_send_an_expired_question(self):
        http, request = self.calendar_guest_voice_request()
        self.runtime.max_call_seconds = self.runtime.adapter.max_call_seconds = 1200
        self.gather_calendar_handoff(request, delay_after_question=898)
        self.now += 2
        self.drain()
        self.assertEqual((self.payloads, self.actions(), http.calls), ([], [], []))

    def test_legacy_calendar_handoff_rechecks_the_question_after_sms_reservation(self):
        http, request = self.calendar_guest_voice_request()
        self.runtime.max_call_seconds = self.runtime.adapter.max_call_seconds = 1200
        self.gather_calendar_handoff(request, delay_after_question=898)
        with self.store.db() as db:
            operation = db.execute(
                "UPDATE tasks SET expires=?,args=json_set(json_remove(args,'$.calendar_handoff'),"
                "'$.calendar_guest_handoff',json_extract(args,'$.calendar_handoff')) "
                "WHERE json_type(args,'$.calendar_handoff')='object' RETURNING id",
                (self.now + 120,),
            ).fetchone()[0]
        prepare = self.store.prepare_sms

        def prepare_then_expire(task, **options):
            decision = prepare(task, **options)
            self.assertTrue(decision["allowed"])
            self.now += 2
            return decision

        with patch.object(self.store, "prepare_sms", prepare_then_expire):
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.store.task(operation)["state"], "failed")
        self.assertEqual((self.payloads, self.actions(), http.calls), ([], [], []))

    def test_gather_calendar_handoff_late_delivery_keeps_the_call_open(self):
        http, request = self.calendar_guest_voice_request()
        self.runtime.max_call_seconds = self.runtime.adapter.max_call_seconds = 1200
        watch = self.gather_calendar_handoff(request, delay_after_question=898)
        self.assertTrue(watch.attrib["gatherUrl"].endswith("handoff=1"))
        self.assertTrue(self.pilot.run_once())
        [handoff] = self.payloads
        self.now += 2
        self.deliver(0)
        self.assertEqual(self.store.task(handoff["tag"])["state"], "delivered")
        status, reply = self.follow(watch, text="Speech timeout elapsed before transcription", digits="")
        self.assertEqual(status, "200 OK")
        resumed = ET.fromstring(reply).find("Gather")
        self.assertIsNotNone(resumed, reply)
        self.assertIn("fresh Calendar request", resumed.findtext("SpeakSentence"))
        self.assertNotIn("handoff=1", resumed.attrib["gatherUrl"])
        status, pending = self.follow(resumed, text="123 + 456")
        self.assertEqual(status, "200 OK")
        self.wait(3)
        self.assertIn("579", self.follow(ET.fromstring(pending).find("Redirect"))[1])
        self.assertEqual((len(self.payloads), self.actions(), http.calls), (1, [], []))

    def test_stream_calendar_handoff_late_rcs_delivery_keeps_the_call_open(self):
        http, request = self.calendar_guest_voice_request()
        texts = self.rcs_review_route()
        self.runtime.max_call_seconds = self.runtime.adapter.max_call_seconds = 1200
        decoder = SpeechFixture({b"\xa0": request, b"\x92": "Text me instead.", b"\x93": "123 + 456"})
        spoken = []

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            return b"\x17" * 320

        with (
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def expect_audio(phrase):
                frame = json.loads(client.recv(timeout=4))
                self.assertEqual(frame["eventType"], "playAudio", frame)
                self.assertIn(phrase, spoken[-1])

            send(b"\xa0" * 2240 + b"\xff" * 7360)
            expect_audio("guest question in your text thread")
            send(b"\xff" * 4800)
            self.now += 898
            send(b"\x92" * 2240 + b"\xff" * 7360)
            expect_audio("queued a text")
            self.assertTrue(self.pilot.run_once())
            self.assertEqual(len(texts), 1)
            self.now += 2
            self.rcs_review_delivery(texts, 0)
            expect_audio("fresh Calendar request")
            send(b"\xff" * 4800 + b"\x93" * 2240 + b"\xff" * 7360)
            expect_audio("579")
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))
        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual((len(texts), self.payloads, self.actions(), http.calls), (1, [], [], []))

    def test_calendar_guest_handoff_reuses_a_repeat_but_stays_with_its_topic(self):
        http, request = self.calendar_guest_voice_request()
        voice = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(voice.close)

        def speak(text):
            reply = voice.generate(text, *voice.begin(text))
            self.assertIsNone(reply["action_id"])
            return reply["text"]

        self.assertIn("each exact email address", speak(request))
        self.assertIn("queued a text", speak("Text me instead."))
        self.drain()
        self.assertIn("awaiting delivery", speak("Text me instead."))
        self.drain()
        [handoff] = self.payloads
        self.assertIn("Calendar draft", handoff["text"])
        self.now += 1
        self.deliver(0)

        self.assertIn("579", speak("123 + 456"))
        self.assertIn("queued a text", speak("Text me instead."))
        self.drain()
        self.assertEqual(len(self.payloads), 2)
        self.assertEqual(self.payloads[1]["text"], "We can pick up here by text.")
        self.now += 1
        self.deliver(1)
        self.pilot.reasoner = None
        self.now += 1
        self.sms("joe@example.test", "guest-after-unrelated-handoff")
        self.drain()
        self.assertEqual((self.actions(), http.create_count), ([], 0))

    def test_stream_calendar_time_handoff_keeps_the_original_booking_date(self):
        self.now = datetime.fromisoformat("2026-12-31T23:59:00-06:00").timestamp()
        self.store.grant("owner", "voice.inbound", {}, self.now + 3600)
        http = self.calendar_fixture()
        self.pilot.reasoner = None
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.stream_question_to_text("Schedule Rehearsal tomorrow at three for one hour.")
        self.drain()
        [handoff] = self.payloads
        self.assertEqual(handoff["text"], "Did you mean AM or PM for that Calendar request?")
        self.assertNotIn("Rehearsal", handoff["text"])
        self.assertEqual((self.actions(), http.create_count), ([], 0))
        self.now += 1
        self.deliver(0)
        self.now += 70
        self.pilot.store = self.store = Store(self.directory / "pilot.sqlite3", clock=lambda: self.now)

        self.sms("PM", "after-midnight-period")
        self.sms("PM", "after-midnight-period")
        self.drain()
        [action] = self.actions()
        proposal = self.store.task(action["id"])
        self.assertEqual(proposal["state"], "proposed")
        self.assertEqual(
            proposal["args"]["calendar_plan"]["clock_question"]["handoff_task_id"], handoff["tag"]
        )
        self.assertEqual(http.create_count, 0)
        self.now += 1
        self.deliver(1)
        self.now += 1
        self.sms("APPROVE " + action["id"], "approve-time-handoff")
        self.drain()
        self.assertEqual(self.store.task(action["id"])["state"], "verified")
        [event] = http.events.values()
        self.assertEqual(event["summary"], "Rehearsal")
        self.assertEqual(event["start"]["dateTime"], "2027-01-01T15:00:00-06:00")
        self.assertEqual(event["end"]["dateTime"], "2027-01-01T16:00:00-06:00")
        self.assertEqual((http.create_count, self.model.contexts), (1, []))

    def test_gather_calendar_time_handoff_requires_a_fresh_rcs_answer_before_a_calendar_read(self):
        self.now = datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp()
        self.store.grant("owner", "voice.inbound", {}, self.now + 3600)
        http = self.calendar_fixture()
        texts = self.rcs_review_route()
        self.pilot.reasoner = None
        self.gather_calendar_handoff(
            "Check my primary calendar this Thursday from 10 AM to 11 AM, actually Friday at four."
        )
        self.drain()
        [handoff] = texts
        reply = "From 2 PM to 2:30 PM."
        self.assertIn("start and end", handoff["text"])
        self.assertNotIn("Friday", handoff["text"])
        self.now += 1
        self.rcs_text("early-time-handoff", reply)
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.drain()
        self.assertIn("before I could confirm", texts[-1]["text"])
        self.assertEqual((self.actions(), http.calls), ([], []))
        self.now += 1
        self.rcs_text("fresh-time-handoff", reply)
        self.drain()
        [action] = self.actions()
        notice = self.store.task(action["id"])
        self.assertEqual(notice["state"], "proposed")
        self.assertEqual(notice["args"]["calendar_plan"]["clock_question"]["handoff_task_id"], handoff["tag"])
        self.assertEqual(http.calls, [])
        self.rcs_review_delivery(texts, 2)
        self.now += 1
        self.rcs_approve("approve-rcs-time-handoff", action["id"])
        self.drain()
        task = self.store.task(action["id"])
        self.assertEqual(task["state"], "verified")
        window = task["args"]["arguments"]
        self.assertEqual(window["time_min"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(window["time_max"], "2026-12-04T14:30:00-06:00")
        self.assertEqual(len(http.calls), 1)
        self.assertTrue(http.calls[0][1].endswith("/freeBusy"))
        self.assertEqual((http.create_count, self.payloads), (0, []))

    def test_gather_calendar_time_handoff_rejects_an_answer_on_a_different_route(self):
        http = self.calendar_fixture()
        texts = self.rcs_review_route()
        self.pilot.reasoner = None
        self.gather_calendar_handoff("Schedule Rehearsal on 2026-12-04 at three for one hour.")
        self.drain()
        [handoff] = texts
        self.assertIn("AM or PM", handoff["text"])
        self.now += 1
        self.rcs_review_delivery(texts, 0)
        self.now += 1
        self.sms("PM", "period-on-wrong-route")
        self.drain()
        result = self.store.task(identity("owner", "conversation", "period-on-wrong-route"))["result"]
        self.assertIn("day and full time", result["reply"])
        self.assertEqual((self.actions(), http.calls), ([], []))

    def test_gather_calendar_time_handoff_discards_an_unsent_question_after_forget(self):
        http = self.calendar_fixture()
        self.pilot.reasoner = None
        self.pilot.sms_adapter.handoff_available = lambda _: True
        self.gather_calendar_handoff("Schedule Rehearsal on 2026-12-04 at three for one hour.")
        self.store.forget("owner", "old-context")
        with self.store.read_db() as db:
            self.assertFalse(
                db.execute("SELECT 1 FROM activity WHERE event='calendar-period-question'").fetchone()
            )
        self.drain()
        self.assertEqual((self.actions(), http.calls, self.payloads), ([], [], []))

    def stream_calendar_work(
        self,
        *,
        finish_during_synthesis=False,
        acknowledged_correction=False,
        resume_during_reply=False,
        native=None,
        rcs_review=False,
        before_review=False,
        status_during_echo=False,
        delay_clock_tail=False,
        clock_before_progress=False,
        listen_during_work=False,
        analysis_mode=None,
    ):
        from websockets.exceptions import ConnectionClosed

        http = self.calendar_fixture()
        if analysis_mode is not None:
            self.store.set_preferences(
                "owner", {"communication": {"analysis": {"enabled": True, "provider": "hume-expression"}}}
            )
        texts = self.rcs_review_route() if rcs_review else self.payloads
        thursday = (
            "Create Radio practice on Thursday December 3, 2026, "
            "from 2 PM to 2:30 PM America/Chicago on my primary calendar."
        )
        friday = (
            "Mmm, actually, Friday December 4, 2026, same time."
            if acknowledged_correction
            else ("Wait, actually, Friday December 4, 2026, same time.")
        )
        if before_review:
            self.assertTrue(rcs_review)
            thursday = "Preview style Butler."
            friday = "Wait, actually, Friday of that week."
        start_clock, end_clock = ("15:00", "16:00") if native else ("14:00", "14:30")
        reasoning_timeout = getattr(native, "reasoning_timeout", 5)
        expected_summary = "Radio practice"
        pending = (
            "Schedule Radio practice for Thursday, December 3, 2026 "
            f"from {3 if native else 2} PM to {'4 PM' if native else '2:30 PM'}."
        )
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-12-03"},
                    "start_time": start_clock,
                    "end_time": end_clock,
                    "timezone": "America/Chicago",
                    "calendar_id": "primary",
                    "summary": "Radio practice",
                    "send_updates": "none",
                },
            },
        }
        clock_question = "Just listen." if listen_during_work else "What time is it?"
        status_question = "Any update on Radio practice?"
        speech, rendered, speeds, wire, starts = [], [], [], [], []
        input_positions = {}
        latest_input = None
        recorded = time.monotonic()
        progress_render, release_render, busy_read = (threading.Event() for _ in range(3))
        first_rendered, release_first = threading.Event(), threading.Event()
        receive_frame = _Call.receive
        submit_audio = _Call._submit_audio
        clock_tail_delayed = threading.Event()

        def release_at_acknowledgment(call, frame):
            receive_frame(call, frame)
            if first_rendered.is_set() and call.capture is not None and call.capture.watch:
                release_first.set()

        def delay_second_clock_chunk(call, now):
            first_chunk = call.playback == b"\x99" * 640
            submit_audio(call, now)
            if first_chunk and call.playback == b"\x99" * 320:
                call.play_at += 0.24
                clock_tail_delayed.set()

        decoder = SpeechFixture(
            {
                b"\xa0": thursday,
                b"\x90": friday,
                b"\x83": "wait",
                b"\x86": clock_question,
                b"\x84": status_question,
                b"\x8e": "You can answer now.",
            }
        )
        if native:
            thursday, friday, clock_question, status_question = native.transcripts
            decoder = native.decoder

        def synthesize(reply, token):
            token.check()
            speech.append(reply["text"])
            speeds.append(reply["voice"]["speed"])
            if len(speech) == 1 and not native:
                decoder.utterances[decode_mulaw(b"\x85")[0]] = reply["text"]
            if not listen_during_work and len(speech) == (4 if clock_before_progress else 3):
                progress_render.set()
                if finish_during_synthesis:
                    self.assertTrue(release_render.wait(7))
            if native:
                self.assertEqual(reply["voice"]["voice_id"], "sapi:Microsoft David Desktop")
                audio = native.synthesize(reply, token)
                rendered.append(audio)
                if resume_during_reply and len(rendered) == 1:
                    first_rendered.set()
                    self.assertTrue(release_first.wait(5))
                return audio
            chunks_by_turn = {
                1: (b"\xa0", 100),
                2: (b"\x90", 20),
                3: (b"\x08", 45),
                4: (b"\x99", 2),
                5: (b"\x89", 2),
            }
            if clock_before_progress:
                chunks_by_turn[3], chunks_by_turn[4] = chunks_by_turn[4], chunks_by_turn[3]
            if listen_during_work:
                chunks_by_turn[3], chunks_by_turn[4] = chunks_by_turn[4], (b"\x7a", 2)
            code, chunks = chunks_by_turn[len(speech)]
            audio = code * 320 * chunks
            rendered.append(audio)
            return audio

        incoming = SimpleQueue()
        stop_audio = threading.Event()
        wire_lock = threading.Lock()

        def record(kind, data):
            nonlocal latest_input
            with wire_lock:
                position = len(wire)
                wire.append((time.monotonic() - recorded, kind, data))
                if kind == "inbound":
                    latest_input = position
                return position

        def read_native(client):
            while not stop_audio.is_set():
                try:
                    event = json.loads(client.recv(timeout=0.1))
                except TimeoutError:
                    continue
                except ConnectionClosed:
                    return
                kind = event["eventType"]
                payload = (
                    base64.b64decode(event["media"]["payload"], validate=True) if kind == "playAudio" else b""
                )
                incoming.put((event, record(kind, payload)))

        def waveform_for(code, count):
            waveform = native.audio.get(code) if native else None
            waveform = waveform if waveform is not None else code * 160 * count
            return waveform + b"\xff" * (-len(waveform) % 160)

        def feed(*segments):
            waveform = b"".join(waveform_for(*segment) for segment in segments)
            try:
                send(waveform)
            except TimeoutError as error:
                self.fail(f"{error}: {host.report}")
            if native:
                with wire_lock:
                    for code, _ in segments:
                        if code != b"\xff":
                            input_positions[code] = latest_input

        wire_position = None

        def receive_until(client, wanted, code=None, *, timeout=5):
            nonlocal wire_position
            for _ in range(175):
                try:
                    if native:
                        event, wire_position = incoming.get(timeout=timeout)
                    else:
                        event = json.loads(client.recv(timeout=timeout))
                except (ConnectionClosed, Empty):
                    self.fail(f"Call stopped producing {wanted} events: {host.report}")
                if event["eventType"] == wanted and (
                    code is None or base64.b64decode(event["media"]["payload"]) == code * 320
                ):
                    return event
            self.fail(f"Expected a {wanted} event")

        def receive_reply(client, index, code, *, complete=False, minimum_samples=0, first_timeout=5):
            expected = None if native else code
            event = receive_until(client, "playAudio", expected, timeout=first_timeout)
            if native:
                starts.append((wire_position, index))
            size = len(base64.b64decode(event["media"]["payload"], validate=True))
            target = len(rendered[index]) if complete else min(minimum_samples, len(rendered[index]))
            while size < target:
                event = receive_until(client, "playAudio", expected)
                size += len(base64.b64decode(event["media"]["payload"], validate=True))

        checking, release = threading.Event(), threading.Event()
        verification_ms = verification_started_at = None

        def hold_verification():
            nonlocal verification_ms, verification_started_at
            began = time.monotonic()
            verification_started_at = began - recorded
            checking.set()
            self.assertTrue(release.wait(18 if clock_before_progress else 10))
            verification_ms = (time.monotonic() - began) * 1000

        def before_write():
            http.before = hold_verification

        def before_lookup():
            http.before = before_write

        observe = LocalVoiceSession.work_progress

        def briefly_busy(session, work, **options):
            if not finish_during_synthesis and progress_render.is_set() and not busy_read.is_set():
                busy_read.set()
                problem = sqlite3.OperationalError("database is locked")
                problem.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise problem
            return observe(session, work, **options)

        with (
            patch.object(LocalVoiceSession, "work_progress", briefly_busy),
            patch.object(_Call, "receive", release_at_acknowledgment)
            if resume_during_reply
            else nullcontext(),
            patch.object(_Call, "_submit_audio", delay_second_clock_chunk)
            if delay_clock_tail
            else nullcontext(),
            self.stream_speech(
                lambda: decoder,
                synthesize,
                analysis_fixture=native.analysis if native else analysis_mode,
                simulated_source=native is None,
            ) as (host, client),
            paced_carrier(
                client, observe=(lambda waveform: record("inbound", waveform)) if native else None
            ) as (send, stop_media),
            ThreadPoolExecutor(2) as pool,
        ):
            reader = pool.submit(read_native, client) if native else None
            try:
                feed((b"\xa0", 14))
                if resume_during_reply:
                    self.assertTrue(first_rendered.wait(reasoning_timeout))
                else:
                    receive_reply(client, 0, b"\xa0", first_timeout=reasoning_timeout)
                if before_review:
                    self.assertEqual(speech[0], preview_profile("butler"))
                    self.assertEqual(self.actions(), [])
                    self.rcs_text("pending-thursday-rcs", pending)
                    with self.store.db() as db:
                        (source,) = db.execute(
                            "SELECT event_id FROM messages WHERE content=?", (pending,)
                        ).fetchone()
                    original = self.store.task(identity("owner", "conversation", source))
                    self.assertEqual(original["state"], "waiting")
                else:
                    [original] = self.actions()
                    self.assertEqual(original["state"], "proposed")
                    proposed_title = json.loads(original["args"])["arguments"]["summary"]
                    if reasoning_timeout > 5:
                        # Speech fixes the words and the repair must preserve the
                        # model's proposed capitalization of those exact words.
                        self.assertEqual(proposed_title.casefold(), expected_summary.casefold())
                        expected_summary = proposed_title
                    else:
                        self.assertEqual(proposed_title, expected_summary)
                    expected_review = (
                        "Approve the exact action in your RCS thread"
                        if rcs_review
                        else "Approve the exact action by SMS"
                    )
                    self.assertIn(expected_review, speech[0])
                if before_review:
                    feed((b"\x90", 12))
                elif not native:
                    if acknowledged_correction:
                        feed((b"\x85", 10), (b"\xff", 48), (b"\x90", 12))
                    else:
                        # The source pause belongs to the waveform. Waiting for
                        # a clear frame can extend it past the turn boundary.
                        feed((b"\x85", 10), (b"\xff", 48), (b"\x83", 12), (b"\xff", 50), (b"\x90", 12))
                else:
                    feed((b"\x90" if acknowledged_correction else b"\x83", 12))
                if resume_during_reply:
                    receive_reply(client, 0, b"\xa0")
                self.assertEqual(receive_until(client, "clear"), {"eventType": "clear"})
                if native and not acknowledged_correction and not before_review:
                    feed((b"\xff", 24), (b"\x90", 12))
                receive_reply(client, 1, b"\x90", complete=True, first_timeout=reasoning_timeout)
                if before_review:
                    self.assertIn(
                        "The corrected Calendar request is ready for review in your RCS thread",
                        speech[1],
                        host.report,
                    )
                    (new,) = self.actions()
                    old = self.store.task(original["id"])
                    self.assertEqual(old["error"], "request-superseded-by-correction")
                    self.assertEqual(self.model.contexts, [])
                else:
                    self.assertIn("old approval doesn't apply", speech[1])
                    old, new = self.actions()
                self.assertEqual(old["state"], "cancelled")
                self.assertEqual(new["state"], "proposed")
                self.assertEqual(http.create_count, 0)
                self.drain()
                if rcs_review:
                    (review,) = texts
                    self.assertIn(f"2026-12-04T{start_clock}:00-06:00", review["text"])
                    self.assertIn(f"2026-12-04T{end_clock}:00-06:00", review["text"])
                    self.assertIn("APPROVE " + new["id"], review["text"])
                    if before_review:
                        self.now += 1
                        self.rcs_approve("early-approval-for-corrected-rcs", new["id"])
                        self.drain()
                        self.assertEqual(self.store.task(new["id"])["state"], "proposed")
                        self.assertIn("couldn't confirm the full review", texts[-1]["text"])
                        self.assertIn("haven't applied your approval", texts[-1]["text"])
                        self.assertEqual(http.create_count, 0)
                    self.rcs_review_delivery([review], 0)
                else:
                    self.deliver(0)
                self.now += 1
                first_response = len(texts)
                if rcs_review:
                    self.rcs_approve("approve-streamed-friday-rcs", new["id"])
                else:
                    self.sms("APPROVE " + new["id"], "approve-streamed-friday")
                self.drain(stop=lambda: self.store.task(new["id"])["state"] == "waiting")
                self.assertTrue(self.pilot.run_once())  # Approval acknowledgment.
                http.before = before_lookup
                worker = pool.submit(self.pilot.run_once)
                self.assertTrue(checking.wait(3))
                if finish_during_synthesis:
                    self.assertTrue(progress_render.wait(5))
                elif clock_before_progress or listen_during_work:
                    feed((b"\xff", 22), (b"\x86", 14))
                    receive_reply(client, 2, b"\x99", complete=True)
                    if listen_during_work:
                        self.assertEqual(speech[2], render_event("listen_only_started", channel="voice"))
                        with self.assertRaises(TimeoutError):
                            client.recv(timeout=3)
                    else:
                        self.assertRegex(speech[2], r"\d+:\d+")
                        self.assertFalse(worker.done())
                        receive_reply(client, 3, b"\x08", complete=True)
                        self.assertTrue(busy_read.is_set())
                        self.assertIn("Calendar request", speech[3])
                        self.assertIn("verified result", speech[3])
                else:
                    receive_reply(
                        client, 2, b"\x08", minimum_samples=getattr(native, "progress_audio_samples", 0)
                    )
                    self.assertTrue(busy_read.is_set())
                    self.assertIn("verified result", speech[2])
                    self.assertEqual(self.store.task(new["id"])["state"], "running")
                    feed((b"\x86", 14))
                    self.assertEqual(receive_until(client, "clear"), {"eventType": "clear"})
                    receive_reply(client, 3, b"\x99", complete=True)
                    self.assertRegex(speech[3], r"\d+:\d+")
                active = self.store.task(new["id"])
                self.assertEqual(active["state"], "running")
                self.assertIsNone(active["result"])
                if before_review:
                    self.assertNotIn("Confirmed in Google Calendar", "".join(part["text"] for part in texts))
                self.assertFalse(worker.done())
                release.set()
                self.assertTrue(worker.result(timeout=4))
                release_render.set()
                if listen_during_work:
                    self.assertEqual(self.store.task(new["id"])["state"], "verified")
                    self.assertEqual(len(speech), 3)
                    feed((b"\xff", 22), (b"\x8e", 14))
                    receive_reply(client, 3, b"\x7a", complete=True)
                    self.assertEqual(speech[3], render_event("listen_only_resumed", channel="voice"))
                self.model.plan = {
                    "reply": "The model answer is not evidence.",
                    "action": {"name": "task.status", "arguments": {"family": "calendar"}},
                }
                # Count the gap from the last clock-reply packet, including under a late submission.
                silence_frames = 5 if status_during_echo else 20
                feed((b"\xff", silence_frames), (b"\x84", 14))
                receive_reply(
                    client,
                    3 if finish_during_synthesis else 4,
                    b"\x99" if finish_during_synthesis else b"\x89",
                    complete=True,
                    first_timeout=reasoning_timeout,
                )
                self.assertIn("Google Calendar last confirmed", speech[-1])
                self.assertIn("Friday, December 4th, 2026", speech[-1])
                if analysis_mode is not None:
                    self.assertEqual(speeds[2], 0.9)
                    self.assertEqual(speeds[-1], 1.0)
            finally:
                release.set()
                release_first.set()
                release_render.set()
                stop_audio.set()
                if reader:
                    reader.result(timeout=3)
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(3))

        self.assertEqual(host.report["outcome"], "carrier-stop")
        transcripts = [thursday, friday]
        if not finish_during_synthesis:
            transcripts.append(clock_question)
        if listen_during_work:
            transcripts.append("You can answer now.")
        transcripts.append(status_question)
        self.assertEqual(sum(host.report["clear_reasons"].values()), host.report["clear_submissions"])
        expected_clears = 1 if finish_during_synthesis or clock_before_progress or listen_during_work else 2
        if status_during_echo:
            expected_clears += 1
            self.assertEqual(host.report["clear_reasons"], {"caller-interruption": expected_clears})
            tail_clear = host.report["interruptions"][-1]
            self.assertEqual(tail_clear["unsent_reply_samples_at_clear"], 0)
            self.assertGreater(tail_clear["estimated_playback_end_to_onset_ms"], 0)
        if delay_clock_tail:
            self.assertTrue(clock_tail_delayed.is_set())
        self.assertEqual(host.report["clear_submissions"], expected_clears, host.report["clear_reasons"])
        self.assertEqual(host.report["turns"], len(transcripts))
        self.assertEqual(host.report["playback_evidence"], "unavailable")
        if resume_during_reply:
            self.assertTrue(host.report["timing"][0].get("yielded_after_backchannel"))
        progress = [row for row in host.report["timing"] if row["kind"] == "work-progress"]
        if finish_during_synthesis:
            self.assertEqual(progress, [])
            self.assertEqual(host.report["withdrawn_progress"], 1)
        elif listen_during_work:
            self.assertEqual(progress, [])
        else:
            self.assertEqual(len(progress), 1)
            self.assertGreater(progress[0]["submitted_chunks"], 0)
            self.assertGreaterEqual(progress[0]["first_submission_ms"], 1900)
            self.assertEqual(host.report["withdrawn_progress"], 0)
        with self.store.db() as db:
            rows = db.execute(
                "SELECT role,content FROM messages WHERE event_id LIKE 'local-voice:%' ORDER BY id"
            ).fetchall()
            turns = db.execute("SELECT reply,heard,state FROM local_voice_turns").fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [("user", request) for request in transcripts],
        )
        self.assertEqual([tuple(turn) for turn in turns], [(None, 0, "interrupted")] * len(transcripts))
        self.drain()
        self.assertEqual(http.create_count, 1)
        [((calendar, event_id), event)] = list(http.events.items())
        self.assertEqual(event["summary"], expected_summary)
        self.assertEqual(event["start"]["dateTime"], f"2026-12-04T{start_clock}:00-06:00")
        self.assertEqual(event["end"]["dateTime"], f"2026-12-04T{end_clock}:00-06:00")
        self.assertEqual(event["attendees"], [])
        receipt = self.store.task(new["id"])["result"]
        self.assertEqual((calendar, event_id), ("primary", receipt["external_id"]))
        response = "".join(
            re.sub(r"^\(\d+/\d+\) ", "", part["text"])
            for part in texts[first_response:]
            if self.store.task(part["tag"])["parent"] == new["id"]
        )
        self.assertIn("Confirmed in Google Calendar", response)
        self.assertIn('"Radio practice"', response)
        self.assertNotIn("recorded your approval", response)
        expected_window = "3:00 PM CST to 4:00 PM CST" if native else "2:00 PM CST to 2:30 PM CST"
        self.assertIn(f"Fri, Dec 4, 2026 at {expected_window}", response)
        if rcs_review:
            self.rcs_review_delivery(texts, first_response)
            self.assertEqual(self.payloads, [])
            self.assertEqual(self.store.task(texts[-1]["tag"])["state"], "delivered")
        else:
            self.deliver(first_response)
        result = host.report | {
            "fixture_verification_held_ms": verification_ms,
            "first_progress_read_busy": busy_read.is_set(),
            "calendar_writes": http.create_count,
        }
        if before_review:
            result.update(
                initial_request=old["state"],
                approval_route="rcs",
                correction_model_requests=0,
                model_requests=len(self.model.contexts),
            )
        if native:
            sent = []
            sources = (
                (b"\xa0", b"\x90", None, b"\x84")
                if finish_during_synthesis
                else (b"\xa0", b"\x90", b"\x86", None, b"\x84")
                if clock_before_progress
                else (b"\xa0", b"\x90", None, b"\x86", b"\x84")
            )
            for (begin, index), (end, _) in zip(starts, starts[1:] + [(len(wire), None)], strict=True):
                chunks = []
                submitted = []
                cleared = False
                for stamp, event, data in wire[begin:end]:
                    if event == "clear":
                        self.assertFalse(cleared)
                        cleared = True
                    elif event == "playAudio":
                        self.assertFalse(cleared, "Cancelled audio reached the fixture client")
                        chunks.append(data)
                        submitted.append(stamp)
                received = b"".join(chunks)
                self.assertTrue(received and rendered[index].startswith(received))
                self.assertEqual(len(received) == len(rendered[index]), not cleared)
                sent.append(
                    {
                        "text": speech[index],
                        "samples": len(received),
                        "cleared": cleared,
                        "speed": speeds[index],
                        "wire_submission_span_ms": (submitted[-1] - submitted[0]) * 1000,
                    }
                )
            result.update(
                wire=wire,
                reply_starts=[begin for begin, _ in starts],
                reply_sources=[input_positions.get(sources[index]) for _, index in starts],
                verification_started_at=verification_started_at,
                replies=sent,
                follow_up=response,
                follow_up_messages=[part["text"] for part in texts[first_response:]],
                receipt=receipt,
            )
        return result

    def test_stream_interruption_before_submission_discards_the_late_render(self):
        first, second = "Tell me about turtles.", "Wait, tell me about whales."
        old_audio, new_audio = b"\x91" * 320, b"\x92" * 320
        self.model.plan = {"reply": "Here is the first answer.", "action": None}
        entered, release = threading.Event(), threading.Event()
        rendered = []
        old_tokens = []

        def synthesize(reply, token):
            rendered.append(reply["text"])
            if len(rendered) == 1:
                self.model.plan = {"reply": "Here is the new answer.", "action": None}
                old_tokens.append(token)
                entered.set()
                self.assertTrue(release.wait(5))
                return old_audio  # Deliberately returns a render after cancellation.
            return new_audio

        with (
            self.stream_speech(lambda: SpeechFixture({b"\xa0": first, b"\x90": second}), synthesize) as (
                host,
                client,
            ),
            paced_carrier(client) as (play, stop_media),
        ):
            try:
                play(b"\xa0" * (24 * 160))
                self.assertTrue(entered.wait(3))
                play(b"\x90" * (24 * 160))
                self.assertTrue(old_tokens[0].event.wait(3))
                release.set()
                received = json.loads(client.recv(timeout=4))
                self.assertEqual(received["eventType"], "playAudio")
                self.assertEqual(base64.b64decode(received["media"]["payload"]), new_audio)
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.1)
                stop_media()
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        self.assertEqual(len(rendered), 2)
        self.assertEqual(host.report["clear_submissions"], 0)
        self.assertEqual([row["content"] for row in self.store.history("owner")], [first, second])
        self.assertEqual((self.actions(), self.payloads), ([], []))

    def test_stream_revoke_during_synthesis_drops_all_late_audio(self):
        from websockets.exceptions import ConnectionClosedError

        entered, release, cancelled = (threading.Event() for _ in range(3))

        def synthesize(reply, token):
            entered.set()
            release.wait(4)
            if token.event.is_set():
                cancelled.set()
            return b"\xff" * 320

        try:
            with self.stream_speech(lambda: SpeechFixture({b"\xa0": "What time is it?"}), synthesize) as (
                host,
                client,
            ):
                burst = [b"\xa0"] * 15 + [b"\xff"] * 47
                for sequence, code in enumerate(burst, 1):
                    client.send(media_frame(sequence, code * 160))
                    time.sleep(0.02)
                self.assertTrue(entered.wait(3))
                self.store.revoke("owner", "voice.inbound")
                with self.assertRaises(ConnectionClosedError):
                    client.recv(timeout=3)
        finally:
            release.set()
        self.assertTrue(cancelled.wait(3))
        self.assertEqual(host.report["outcome"], "call-ended-by-fence")
        self.assertEqual(host.report["timing"], [])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM messages WHERE role='assistant'").fetchone()[0], 0
            )

    def test_decoder_backlog_reasks_and_accepts_only_fresh_speech(self):
        self.recover_from_decoder_stall("backlog")

    def test_final_echo_after_interruption_requests_a_repeat(self):
        self.stream_ambiguous_echo_repeat(contaminated=False)

    def test_playback_clear_filters_returned_audio_only_during_the_current_capture(self):
        for ending in ("expiry", "cancel", "finish"):
            with self.subTest(ending=ending):
                call = object.__new__(_Call)
                call.compare_readback_opening = False
                capture = _Capture("repair", 0, 0, (), 0, 0, 10, 1920, 10.12, True, "I can check")
                capture.voiced = 1920
                call.capture = capture
                call.recognition = SimpleNamespace(
                    current=lambda _: True,
                    cancel=lambda: None,
                    offer=lambda *_: True,
                    finish=lambda _: True,
                )
                cleared = []
                call.stream = SimpleNamespace(
                    audio_since_clear=True,
                    estimated_playback_end=10.11,
                    interrupt=lambda: cleared.append("carrier"),
                )
                call.session = SimpleNamespace(interrupt=lambda: cleared.append("session"))
                call.future = call.pending = call.analysis = call.recovery = None
                call.preroll = SimpleNamespace(clear=lambda: None)
                call.echo_until = 10.6
                call.reference, call.playback = capture.reference, b"queued"
                call.playback_yield = None
                call.received_frames = call.max_media_lag_ms = call.clears = call.last_filtered_sample = 0
                call.clear_reasons = Counter()
                call.interruptions = []
                call.echo = PhoneEcho()
                reference = Random(21).randbytes(640)
                call.echo.submitted(reference, 10)
                binding = TurnBinding("session", "owner-route", "call", 0)
                pcm = Mulaw16k().feed(reference[33:194], source_start=0)
                audible = struct.pack(
                    "<320h", *(round(sample * 0.5) for (sample,) in struct.iter_unpack("<h", pcm))
                )
                packet = PcmFrame(binding, 1920, 10.12, audible)
                with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.15):
                    call._decode(RecognitionResult(1, capture.id, "feed", 1920, text="wait", ready_at=10.12))
                    call.receive(packet)
                self.assertEqual(cleared, ["carrier", "session"])
                self.assertEqual(call.clear_reasons, {"caller-interruption": 1})
                self.assertEqual(call.interruptions[0]["unsent_reply_samples_at_clear"], len(b"queued"))
                self.assertAlmostEqual(call.interruptions[0]["estimated_playback_end_to_onset_ms"], -110)
                self.assertEqual(call.playback, b"")
                self.assertIsNone(call.pending)
                self.assertEqual(capture.voiced, 1920)
                self.assertLessEqual(
                    max(abs(sample) for (sample,) in struct.iter_unpack("<h", capture.buffer)), 1
                )

                if ending == "cancel":
                    call._reset_capture()
                else:
                    quiet = PcmFrame(binding, 2240, 10.14, bytes(640))
                    if ending == "finish":
                        # A finished capture drops the reference even if the
                        # recognition worker has yet to reply with its flush.
                        capture.next_check = 1
                        with (
                            patch.object(capture.endpoint, "check", return_value={"finish": True}),
                            patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.17),
                        ):
                            call.receive(quiet)
                        self.assertEqual(capture.finishing_at, 10.17)
                    else:
                        with patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=10.46):
                            call.receive(quiet)
                self.assertFalse(call.echo.reference)
                self.assertEqual(call.last_filtered_sample, 0)
                self.assertEqual(cleared, ["carrier", "session"])

    def test_contaminated_interruption_waits_for_quiet_and_requests_a_repeat(self):
        self.stream_ambiguous_echo_repeat(contaminated=True)

    def test_candidate_readback_requires_fresh_words_and_calendar_approval(self):
        opening = "Tell me something."
        ambiguous = "Create Radio practice Thursday at two."
        tentative = "Create Radio practice Friday at two."
        restatement = (
            "Create Radio practice on Friday December 4, 2026, "
            "from 2 PM to 2:30 PM America/Chicago on my primary calendar."
        )
        self.model.plan = {"reply": "I'm listening.", "action": None}

        class Decoder(SpeechFixture):
            def reset(self):
                super().reset()
                self.word_confidences = ()

            def flush(self):
                self.word_confidences = tuple(
                    0.3 if self.text == ambiguous else 0.99 for _ in self.text.split()
                )
                return self.text

        decoded, spoken = [], []

        def alternate(pcm, cancelled):
            self.assertFalse(cancelled.is_set())
            self.assertTrue(0 < len(pcm) <= 6 * 32000)
            decoded.append(len(pcm))
            return tentative

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            if len(spoken) == 1:
                return b"\x08" * (70 * 320)
            return bytes([32 + len(spoken)]) * 320

        def receive_audio(client, code):
            for _ in range(80):
                message = json.loads(client.recv(timeout=5))
                if (
                    message["eventType"] == "playAudio"
                    and base64.b64decode(message["media"]["payload"]) == code * 320
                ):
                    return
            self.fail("Expected audio was not submitted")

        http = GoogleHTTP()
        tokens = EncryptedTokenStore(self.directory / "candidate-google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=http, clock=lambda: self.now
        )
        self.pilot.local_token_store = tokens
        with (
            self.stream_speech(
                lambda: Decoder(
                    {
                        b"\xa0": opening,
                        b"\x90": ambiguous,
                        b"\x85": "yeah",
                        b"\x87": "no",
                        b"\x86": restatement,
                    }
                ),
                synthesize,
                simulated_source=True,
                readback_decoder=alternate,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (160 * 14))
            receive_audio(client, b"\x08")
            send(b"\x90" * (160 * 24))
            receive_audio(client, b"\x22")
            self.assertIn(tentative, spoken[1])
            self.assertIn("Please repeat or correct that.", spoken[1])
            self.assertEqual(len(decoded), 1)
            self.assertEqual(self.actions(), [])
            send(b"\xff" * (160 * 23) + b"\x85" * (160 * 14))
            receive_audio(client, b"\x23")
            self.assertEqual(spoken[2], render_event("transcript_readback", channel="voice"))
            send(b"\xff" * (160 * 23) + b"\x87" * (160 * 14))
            receive_audio(client, b"\x24")
            self.assertEqual(spoken[3], render_event("transcript_readback", channel="voice"))
            self.assertEqual(len(self.model.contexts), 1)
            self.assertEqual(self.actions(), [])
            self.assertEqual(http.create_count, 0)

            self.model.plan = {
                "reply": "",
                "action": {
                    "name": "calendar.plan",
                    "arguments": {
                        "operation": "calendar.create",
                        "day": {"kind": "date", "value": "2026-12-04"},
                        "start_time": "14:00",
                        "end_time": "14:30",
                        "timezone": "America/Chicago",
                        "calendar_id": "primary",
                        "summary": "Radio practice",
                        "send_updates": "none",
                    },
                },
            }
            send(b"\xff" * (160 * 23) + b"\x86" * (160 * 16))
            receive_audio(client, b"\x25")
            (proposal,) = self.actions()
            self.assertEqual(proposal["state"], "proposed")
            self.assertEqual(http.create_count, 0)
            self.drain()
            self.deliver(0)
            self.now += 1
            self.sms("APPROVE " + proposal["id"], "candidate-followup-approval")
            self.drain()
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(4))

        self.assertEqual(host.report["outcome"], "carrier-stop")
        self.assertEqual(
            [row["kind"] for row in host.report["timing"]][1:4],
            [
                "candidate-readback",
                "transcript-readback",
                "transcript-readback",
            ],
        )
        self.assertEqual(http.create_count, 1)
        (event,) = http.events.values()
        self.assertEqual(event["start"]["dateTime"], "2026-12-04T14:00:00-06:00")
        self.assertEqual(event["end"]["dateTime"], "2026-12-04T14:30:00-06:00")
        response = "".join(re.sub(r"^\(\d+/\d+\) ", "", row["text"]) for row in self.payloads)
        self.assertIn("Confirmed in Google Calendar", response)
        with self.store.db() as db:
            messages = [
                row[0]
                for row in db.execute(
                    "SELECT content FROM messages WHERE event_id LIKE 'local-voice:%' ORDER BY id"
                )
            ]
        self.assertEqual(messages, [opening, restatement])

    def test_readback_deadline_or_new_speech_discards_a_late_candidate(self):
        for expires in (True, False):
            with self.subTest(expires=expires):
                call = object.__new__(_Call)
                capture = _Capture("fixture", 0, 0, (), 0, 0, 0, 6400, 0.4, True, "")
                capture.segments.append("Thursday at two")
                cancelled, worker = threading.Event(), Future()
                call.readback_worker = worker
                call.readback_check = _ReadbackCheck(capture, {}, 10, cancelled, worker)
                with patch.object(call, "_start_turn") as ready:
                    call._poll_readback(11)
                    ready.assert_not_called()
                    if expires:
                        call._poll_readback(11.25)
                        ready.assert_called_once_with(
                            None, capture, {"readback_check_ms": 1250.0}, candidate=None
                        )
                    else:
                        call._cancel_readback()
                        ready.assert_not_called()
                    self.assertTrue(cancelled.is_set())
                    self.assertIs(call.readback_worker, worker)
                    ready.reset_mock()
                    worker.set_result("Friday at two")
                    call._poll_readback(11.3)
                    ready.assert_not_called()
                    self.assertIsNone(call.readback_worker)

    def test_readback_candidate_rejects_agreement_echo_and_filler(self):
        for value in ("Thursday at TWO.", "I can help", "mm hum", "Monday\n at two", "Friday " * 100):
            with self.subTest(value=value):
                self.assertIsNone(_readback_candidate(value, "Thursday at two", "I can help today"))
        self.assertEqual(
            _readback_candidate("Friday at two.", "Thursday at two", "I can help today"), "Friday at two."
        )

    def test_bare_clock_must_agree_within_the_same_unchanged_prompt(self):
        intake = ("America/Chicago", 7)
        prompt = _ClockPrompt(3, intake, until=20)
        capture = _Capture("fixture", 0, 3, intake, 0, 0, 10, 6400, 10.4, False, "", clock_prompt=prompt)
        for live, boundary, now, alternate, decision, answer in (
            (prompt, intake, 11, ["3", "15", "pm"], "heard", "3:15 p.m."),
            (prompt, intake, 11, ["3", "15"], "repeat", None),
            (prompt, intake, 11, ["3", "15", "am"], "repeat", None),
            (prompt, intake, 11, [], "repeat", None),
            (prompt, ("America/Chicago", 8), 11, ["3", "15", "pm"], "stale", None),
            (prompt, intake, 21, ["3", "15", "pm"], "stale", None),
            (_ClockPrompt(3, intake, until=20), intake, 11, ["3", "15", "pm"], "stale", None),
        ):
            with self.subTest(decision=decision, boundary=boundary, now=now):
                # Even the same numeric fields in another call cannot reuse this prompt.
                call = object.__new__(_Call)
                call.clock_prompt = live
                call.session = SimpleNamespace(
                    account_id="owner", store=SimpleNamespace(intake_context=lambda _: boundary)
                )
                with (
                    patch.object(call, "_start_turn") as start,
                    patch("imperium.pilot.bandwidth_speech_host.time.monotonic", return_value=now),
                ):
                    call._finish_clock_answer("three fifteen p m", capture, {}, alternate)
                    start.assert_called_once_with(
                        None, capture, {"clock_answer_check": decision}, clock_answer=answer
                    )

    def stream_ambiguous_echo_repeat(self, *, contaminated):
        opening = "Tell me something."
        reply = "I can check that for you. Tell me what you want to do next."
        repeat = render_event("transcript_readback", preferences={}, channel="voice")
        partial = "Thursday at nine"
        echo = "i can check that for you"
        self.model.plan = {"reply": reply, "action": None}
        words_by_marker = {b"\xa0": opening, b"\x90": echo if contaminated else partial}
        if contaminated:
            words_by_marker[b"\x85"] = echo + " actually friday"

        class Decoder(SpeechFixture):
            def flush(self):
                return echo if self.text == partial else self.text

        spoken = []
        marker, repeat_marker = b"\x08" * 320, b"\x28" * 320

        def synthesize(value, token):
            token.check()
            text = value["text"]
            spoken.append(text)
            return repeat_marker if text == repeat else marker * 70

        with (
            self.stream_speech(lambda: Decoder(words_by_marker), synthesize, simulated_source=True) as (
                host,
                client,
            ),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (160 * 15))
            packet = json.loads(client.recv(timeout=5))
            self.assertEqual(base64.b64decode(packet["media"]["payload"]), marker)
            if contaminated:
                send(b"\x90" * (160 * 16) + b"\x85" * (160 * 25))
            else:
                send(b"\x90" * (160 * 24))
            while json.loads(client.recv(timeout=4))["eventType"] != "clear":
                pass
            packet = json.loads(client.recv(timeout=4))
            self.assertEqual(base64.b64decode(packet["media"]["payload"]), repeat_marker)
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(4))

        self.assertEqual(spoken, [reply, repeat])
        self.assertEqual(host.report["clear_submissions"], 1)
        self.assertEqual(host.report["turns"], 2)
        self.assertEqual(host.report["timing"][-1]["kind"], "transcript-readback")
        with self.store.db() as db:
            self.assertEqual(
                [tuple(row) for row in db.execute("SELECT role,content FROM messages")], [("user", opening)]
            )
        self.assertEqual(len(self.model.contexts), 1)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_stale_in_decoder_queue_reasks_and_accepts_only_fresh_speech(self):
        self.recover_from_decoder_stall("stale")

    def test_repeated_decoder_backlog_fences_the_call(self):
        self.recover_from_decoder_stall("backlog", repeat_failure=True)

    def test_decoder_backlog_without_fresh_quiet_times_out(self):
        from websockets.exceptions import ConnectionClosedError

        decoder = SpeechFixture({b"\xa0": "Send an email to sam@example.test."})
        with (
            patch.object(
                RecognitionWorker, "offer", side_effect=RecognitionError("capture-recognition-backlog")
            ),
            self.stream_speech(
                lambda: decoder,
                lambda *_: self.fail("Recovery played before fresh quiet"),
                simulated_source=True,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (160 * 15))
            stop_media()
            with self.assertRaises(ConnectionClosedError):
                client.recv(timeout=6)
        self.assertEqual(host.report["recognition_recoveries"], 1)
        self.assertEqual(host.report["reason"], "capture-recognition-backlog")
        self.assertEqual(host.report["turns"], 0)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def recover_from_decoder_stall(self, failure, *, repeat_failure=False):
        from websockets.exceptions import ConnectionClosedError

        old_request = "Send an email to sam@example.test."
        next_request = "What time is it?"
        decoder = SpeechFixture({b"\xa0": old_request, b"\x90": next_request})
        marker = b"\x28" * 320
        spoken = []
        offer = RecognitionWorker.offer
        fresh = RecognitionWorker.fresh
        faults_left = 2 if repeat_failure else 1

        def offer_with_backlog(worker, capture, frame):
            nonlocal faults_left
            if failure == "backlog" and faults_left:
                faults_left -= 1
                raise RecognitionError("capture-recognition-backlog")
            return offer(worker, capture, frame)

        def age_in_queue(worker, frame):
            nonlocal faults_left
            if failure == "stale" and faults_left:
                faults_left -= 1
                return False
            return fresh(worker, frame)

        def synthesize(reply, token):
            token.check()
            spoken.append(reply["text"])
            return marker

        with (
            patch.object(RecognitionWorker, "offer", offer_with_backlog),
            patch.object(RecognitionWorker, "fresh", age_in_queue),
            self.stream_speech(lambda: decoder, synthesize, simulated_source=True) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):

            def expect_audio():
                packet = json.loads(client.recv(timeout=5))
                self.assertEqual(packet["eventType"], "playAudio")
                self.assertEqual(base64.b64decode(packet["media"]["payload"]), marker)

            # Keep speaking the rejected request after the first fault. The
            # remainder may not be treated as a new utterance.
            send(b"\xa0" * (160 * 40))
            expect_audio()
            self.assertEqual(
                spoken,
                [render_event("transcript_readback", preferences={}, channel="voice")],
            )
            if repeat_failure:
                try:
                    send(b"\x90" * (160 * 6))
                except TimeoutError:
                    # The fence can close before the fixture sends the tail.
                    self.assertTrue(host.done.wait(1), host.report)
                with self.assertRaises(ConnectionClosedError):
                    client.recv(timeout=4)
            else:
                send(b"\xff" * (160 * 22) + b"\x90" * (160 * 16))
                expect_audio()
                self.assertRegex(spoken[-1], r"\d+:\d+")
                stop_media()
                client.send(json.dumps(stream_event("stop")))
            self.assertTrue(host.done.wait(5))

        self.assertEqual(faults_left, 0)
        self.assertEqual(host.report["recognition_recoveries"], 1)
        self.assertEqual(host.report["turns"], 1 if repeat_failure else 2)
        self.assertEqual(host.report["reason"], "capture-recognition-backlog" if repeat_failure else None)
        self.assertEqual(host.report["outcome"], "call-ended-by-fence" if repeat_failure else "carrier-stop")
        with self.store.db() as db:
            records = db.execute("SELECT role,content FROM messages ORDER BY id").fetchall()
        self.assertEqual(
            [tuple(record) for record in records], [] if repeat_failure else [("user", next_request)]
        )
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_late_media_reports_capture_lag_before_any_action(self):
        from websockets.exceptions import ConnectionClosedError

        received = threading.Event()
        original = _Call.receive

        def receive(call, frame):
            original(call, frame)
            received.set()

        decoder = SpeechFixture({b"\xa0": "Send an email to sam@example.test."})
        with (
            patch.object(_Call, "receive", receive),
            self.stream_speech(lambda: decoder, lambda *_: self.fail("Stale speech reached synthesis")) as (
                host,
                client,
            ),
        ):
            client.send(media_frame(1))
            self.assertTrue(received.wait(2))
            time.sleep(1.2)
            for seq in range(2, 8):
                client.send(media_frame(seq, b"\xa0" * 160))
            with self.assertRaises(ConnectionClosedError):
                client.recv(timeout=3)

        self.assertEqual(host.report["outcome"], "call-ended-by-fence")
        self.assertEqual(host.report["reason"], "capture-recognition-stale")
        self.assertGreaterEqual(host.report["max_local_media_lag_ms"], 1000)
        self.assertGreater(host.report["media_frames"], 1)
        self.assertEqual(host.report["recognition"]["failure"], "capture-recognition-stale")
        self.assertEqual(host.report["recognition"]["decoded"], 0)
        self.assertEqual(host.report["turns"], 0)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def test_socket_reuses_reads_without_reusing_snapshots_or_write_access(self):
        def grant(db):
            return db.execute(
                "SELECT 1 FROM grants WHERE account_id='owner' AND capability='voice.inbound'"
            ).fetchone()

        with scoped_readers():
            with self.store.read_db() as original:
                self.assertIsNotNone(grant(original))
            with self.store.read_db() as outer:
                self.assertIs(outer, original)
                self.assertIsNotNone(grant(outer))
                self.store.revoke("owner", "voice.inbound")
                with self.store.read_db() as nested:
                    self.assertIsNot(nested, outer)
                    self.assertIsNone(grant(nested))
                self.assertIsNotNone(grant(outer))
            with self.store.read_db() as following:
                self.assertIs(following, nested)
                self.assertIsNone(grant(following))
                with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                    following.execute("UPDATE accounts SET enabled=0")

        for handle in (original, following):
            with self.assertRaisesRegex(sqlite3.ProgrammingError, "closed"):
                handle.execute("SELECT 1")

    def test_socket_current_rechecks_context_after_session_check(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        text = "What time is it?"
        generation, event, token = session.begin(text)
        session.generate(text, generation, event, token)
        active = session._active_session

        def switch_after_check(*args, **kwargs):
            row = active(*args, **kwargs)
            with self.store.db() as writer:
                bind_turn(self.store, writer, "owner", "other-channel-selection", "Company on habitat")
            return row

        with scoped_readers():
            self.assertTrue(session.current(generation))
            with patch.object(session, "_active_session", side_effect=switch_after_check):
                self.assertFalse(session.current(generation))

    def test_socket_authorization_reads_a_grant_revoked_during_account_lookup(self):
        self.authenticate()
        lookup = self.runtime._account

        def revoke_after_account(db):
            account = lookup(db)
            self.store.revoke("owner", "voice.inbound")
            return account

        with scoped_readers():
            self.assertTrue(self.runtime.authorized(CALL, "voice.turn"))
            with patch.object(self.runtime, "_account", side_effect=revoke_after_account):
                self.assertFalse(self.runtime.authorized(CALL, "voice.turn"))

    def test_streamed_status_replaces_a_proposal_that_verified_during_synthesis(self):
        self.stream_status_race("completion")

    def test_streamed_status_recovers_when_work_verifies_before_first_audio(self):
        self.stream_status_race("completion-before-frame")

    def test_streamed_status_recovers_when_work_verifies_mid_reply(self):
        self.stream_status_race("completion-during-audio")

    def test_streamed_status_refresh_is_bounded_when_evidence_keeps_changing(self):
        self.stream_status_race("changed-twice")

    def test_caller_can_interrupt_the_status_refresh(self):
        self.stream_status_race("caller-resumes")

    def test_streamed_status_drops_a_receipt_on_google_disconnect_during_synthesis(self):
        self.stream_status_race("disconnect-before-audio")

    def test_streamed_status_clears_after_a_pending_disconnect_marker(self):
        self.stream_status_race("disconnect-during-audio")

    def test_model_speech_checks_pending_google_disconnect_before_audio(self):
        self.stream_google_disconnect(already_playing=False)

    def test_model_speech_checks_pending_google_disconnect_during_audio(self):
        self.stream_google_disconnect(already_playing=True)

    def stream_google_disconnect(self, *, already_playing):
        tokens = EncryptedTokenStore(self.directory / "ordinary-voice-google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "scopes": list(SCOPES),
                "expires_at": self.now + 3600,
                "email": "owner@example.test",
                "subject": "ordinary-voice-fixture",
            },
        )
        self.pilot.local_token_store = tokens
        epoch = self.store.account("owner")["epoch"]
        entered, release = threading.Event(), threading.Event()

        def synthesize(reply, token):
            self.assertIn("Iris", reply["text"])
            entered.set()
            if not already_playing:
                self.assertTrue(release.wait(5))
            return b"\x92" * 320 * 35

        decoder = SpeechFixture({b"\xa0": "What project did we discuss?"})
        with self.stream_speech(lambda: decoder, synthesize) as (host, client):
            try:
                began = time.monotonic()
                for sequence, code in enumerate([b"\xa0"] * 14 + [b"\xff"] * 46, 1):
                    client.send(media_frame(sequence, code * 160))
                    time.sleep(max(0, began + sequence * 0.02 - time.monotonic()))
                self.assertTrue(entered.wait(3))
                if already_playing:
                    self.assertEqual(json.loads(client.recv(timeout=4))["eventType"], "playAudio")
                tokens.revoke("owner")
                self.assertEqual(self.store.account("owner")["epoch"], epoch)
                release.set()
                if already_playing:
                    for _ in range(4):
                        if json.loads(client.recv(timeout=1))["eventType"] == "clear":
                            break
                    else:
                        self.fail("The pending disconnect did not clear model speech")
                with self.assertRaises(TimeoutError):
                    client.recv(timeout=0.2)
                client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        self.assertEqual(self.store.account("owner")["epoch"], epoch)
        self.assertEqual(self.payloads, [])

    def stream_status_race(self, scenario):
        from websockets.exceptions import ConnectionClosedError

        before_first = scenario in {"completion-before-frame", "changed-twice", "caller-resumes"}
        during_audio = scenario in {"completion-during-audio", "disconnect-during-audio"}
        start, end = "2026-12-04T14:00:00-06:00", "2026-12-04T14:30:00-06:00"
        arguments = {"summary": "Fixture practice", "start": start, "end": end, "timezone": "America/Chicago"}
        target = self.store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": arguments},
            "status-race",
            state="proposed",
        )
        tokens = EncryptedTokenStore(self.directory / "voice-status-google", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "scopes": list(SCOPES),
                "expires_at": self.now + 3600,
                "email": "owner@example.test",
                "subject": "status-fixture",
            },
        )
        self.pilot.local_token_store = tokens
        entered, release = threading.Event(), threading.Event()
        received_resumed_speech = threading.Event()
        speech = []

        def verify():
            receipt = {
                "provider": "google",
                "operation": "calendar.create",
                "external_id": "voice-status-event",
                "verified": True,
                "retrieved_at": utc(self.now),
                "data": {
                    "calendar_id": "primary",
                    "event_id": "voice-status-event",
                    "etag": "status-fixture-etag",
                    "summary": arguments["summary"],
                    "attendees": [],
                    "start": {"dateTime": start, "timeZone": "America/Chicago"},
                    "end": {"dateTime": end, "timeZone": "America/Chicago"},
                    "status": "verified-current-event",
                },
            }
            with self.store.db() as db:
                db.execute(
                    "UPDATE tasks SET state='verified',result=? WHERE id=?", (json.dumps(receipt), target)
                )

        if scenario.startswith("disconnect-"):
            verify()

        def synthesize(reply, token):
            token.check()
            speech.append(reply["text"])
            if len(speech) == 1 and not before_first and not during_audio:
                entered.set()
                self.assertTrue(release.wait(5))
            if len(speech) == 2 and scenario == "changed-twice":
                with self.store.db() as db:
                    db.execute("UPDATE tasks SET state='uncertain',result=NULL WHERE id=?", (target,))
                entered.set()
            if len(speech) == 2 and scenario == "caller-resumes":
                entered.set()
                self.assertTrue(release.wait(5))
            code = b"\x92" if "Google Calendar last confirmed" in reply["text"] else b"\x91"
            if scenario == "caller-resumes" and len(speech) > 2:
                code = b"\x93"
            return code * 320 * 25

        receive_reply = _Call._receive_reply

        def verify_after_initial_synthesis(call, reply, timings):
            if before_first and len(speech) == 1:
                verify()
            receive_reply(call, reply, timings)

        receive_audio = _Call.receive

        def observe_resumed_speech(call, frame):
            # These tests vary saved evidence during synthesis, independently of
            # the wall-clock jitter of the synthetic carrier packet generator.
            receive_audio(call, replace(frame, captured_at=time.monotonic()))
            if scenario == "caller-resumes" and entered.is_set() and call.capture is not None:
                received_resumed_speech.set()

        close_call = _Call.close

        def close_fixture(call):
            close_call(call)
            # The fixture's synthesis is bounded. Reap it before removing SQLite on Windows.
            call.reasoning.shutdown(wait=True)

        utterances = {b"\xa0": "STATUS " + target, b"\xa1": "What time is it?"}
        with (
            patch.object(_Call, "_receive_reply", verify_after_initial_synthesis),
            patch.object(_Call, "receive", observe_resumed_speech),
            patch.object(_Call, "close", close_fixture),
            self.stream_speech(lambda: SpeechFixture(utterances), synthesize) as (host, client),
        ):
            try:
                began = time.monotonic()
                for sequence, code in enumerate([b"\xa0"] * 14 + [b"\xff"] * 46, 1):
                    client.send(media_frame(sequence, code * 160))
                    time.sleep(max(0, began + sequence * 0.02 - time.monotonic()))
                if during_audio:
                    first = json.loads(client.recv(timeout=4))
                    self.assertEqual(first["eventType"], "playAudio")
                    if scenario == "completion-during-audio":
                        self.assertEqual(base64.b64decode(first["media"]["payload"]), b"\x91" * 320)
                        verify()
                    else:
                        self.assertEqual(base64.b64decode(first["media"]["payload"]), b"\x92" * 320)
                        tokens.revoke("owner")
                    for _ in range(25):
                        if json.loads(client.recv(timeout=3))["eventType"] == "clear":
                            break
                    else:
                        self.fail("The updated status did not clear the media buffer")
                    if scenario == "completion-during-audio":
                        updated = json.loads(client.recv(timeout=3))
                        self.assertEqual(updated["eventType"], "playAudio")
                        self.assertEqual(base64.b64decode(updated["media"]["payload"]), b"\x92" * 320)
                    else:
                        with self.assertRaises(TimeoutError):
                            client.recv(timeout=0.15)
                elif scenario == "completion-before-frame":
                    first = json.loads(client.recv(timeout=3))
                    self.assertEqual(first["eventType"], "playAudio")
                    self.assertEqual(base64.b64decode(first["media"]["payload"]), b"\x92" * 320)
                elif scenario == "changed-twice":
                    self.assertTrue(entered.wait(4), host.report)
                    with self.assertRaises(TimeoutError):
                        client.recv(timeout=0.25)
                elif scenario == "caller-resumes":
                    try:
                        for _ in range(180):
                            if entered.is_set():
                                break
                            sequence += 1
                            client.send(media_frame(sequence))
                            time.sleep(max(0, began + sequence * 0.02 - time.monotonic()))
                        self.assertTrue(entered.is_set(), host.report)
                        for code in [b"\xa1"] * 14 + [b"\xff"] * 46:
                            sequence += 1
                            client.send(media_frame(sequence, code * 160))
                            time.sleep(max(0, began + sequence * 0.02 - time.monotonic()))
                    except ConnectionClosedError:
                        self.assertTrue(host.done.wait(3))
                        self.fail(host.report)
                    self.assertTrue(received_resumed_speech.wait(3), host.report)
                    release.set()
                    for _ in range(4):
                        message = json.loads(client.recv(timeout=3))
                        if message["eventType"] == "playAudio":
                            self.assertEqual(base64.b64decode(message["media"]["payload"]), b"\x93" * 320)
                            break
                    else:
                        self.fail("No fresh answer to the caller's new question")
                else:
                    self.assertTrue(entered.wait(3), host.report)
                    if scenario == "completion":
                        verify()
                    else:
                        tokens.revoke("owner")
                    release.set()
                    if scenario == "completion":
                        first = json.loads(client.recv(timeout=4))
                        self.assertEqual(base64.b64decode(first["media"]["payload"]), b"\x92" * 320)
                    else:
                        with self.assertRaises(ConnectionClosedError):
                            client.recv(timeout=4)
                if scenario != "disconnect-before-audio":
                    client.send(json.dumps(stream_event("stop")))
                self.assertTrue(host.done.wait(3))
            finally:
                release.set()
        if scenario == "completion":
            self.assertEqual(len(speech), 2)
            self.assertIn("can't confirm the full review reached you", speech[0])
            self.assertIn("Google Calendar last confirmed", speech[1])
            [reply] = host.report["timing"]
            self.assertEqual(reply["status_render_attempts"], 2)
        elif scenario.startswith("completion-"):
            self.assertEqual(len(speech), 2)
            self.assertIn("can't confirm the full review reached you", speech[0])
            self.assertIn("Google Calendar last confirmed", speech[1])
            self.assertEqual(host.report["withdrawn_status"], 1)
            self.assertEqual(host.report["clear_submissions"], int(during_audio))
            self.assertEqual(host.report["timing"][-1]["status_render_attempts"], 2)
            self.assertEqual(speech[1].startswith("Update. "), during_audio)
        elif scenario == "changed-twice":
            self.assertEqual(len(speech), 2)
            self.assertEqual(host.report["withdrawn_status"], 2)
            self.assertEqual(host.report["clear_submissions"], 0)
            self.assertTrue(all(row["submitted_chunks"] == 0 for row in host.report["timing"]))
        elif scenario == "caller-resumes":
            self.assertEqual(len(speech), 3)
            self.assertEqual(host.report["turns"], 2)
            self.assertEqual(self.store.task(target)["state"], "verified")
            self.assertTrue(all(row["kind"] != "status-refresh" for row in host.report["timing"]))
        elif scenario == "disconnect-during-audio":
            self.assertEqual(host.report["withdrawn_status"], 1)
            self.assertEqual(host.report["clear_submissions"], 1)
        else:
            self.assertEqual(host.report["timing"], [])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM messages WHERE role='assistant'").fetchone()[0], 0
            )
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.payloads, [])
        return host.report

    def build(self):
        with patch.dict("os.environ", {"FIXTURE_VOICE_USERNAME": USER, "FIXTURE_VOICE_PASSWORD": PASSWORD}):
            services = build_voice_services(self.pilot, self.config)
        self.addCleanup(services.close)
        return services

    def test_media_reservation_requires_pin_and_excludes_gather_after_reopen(self):
        adapter = self.runtime.adapter
        with self.assertRaisesRegex(ProviderError, "voice-media-refused"):
            adapter.prepare_media(CALL)
        status, _ = self.post(PREFIX + "initiate", self.voice_event("initiate"), basic(USER, PASSWORD))
        self.assertEqual(status, "200 OK")
        with self.assertRaisesRegex(ProviderError, "voice-media-refused"):
            adapter.prepare_media(CALL)
        gather = self.authenticate()
        offer = adapter.prepare_media(CALL)
        root = ET.fromstring(offer.bxml())
        self.assertEqual([verb.tag for verb in root], ["StartStream", "StopStream", "Hangup"])
        self.assertEqual(root[0].attrib["mode"], "bidirectional")
        self.assertEqual(root[0].attrib["tracks"], "inbound")
        self.assertEqual(root[0].attrib["destination"], "wss://voice-ingress.example.test" + offer.path)
        self.assertEqual(root[1].attrib, {"name": root[0].attrib["name"], "wait": "true"})
        self.assertNotIn(PASSWORD, offer.bxml())
        status, body = self.follow(gather, text="Can you hear me?")
        self.assertEqual(status, "200 OK")
        self.assertEqual([verb.tag for verb in ET.fromstring(body)], ["Hangup"])
        reopened = self.build().runtimes["owner"].adapter
        with self.assertRaisesRegex(ProviderError, "voice-media-already-offered"):
            reopened.prepare_media(CALL)
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.payloads, [])

    def test_media_rejection_is_bound_and_safe_to_retry_after_disconnect(self):
        self.authenticate()
        offer = self.runtime.adapter.prepare_media(CALL)
        info = ET.fromstring(offer.bxml())[0].attrib
        expected_url = info["streamEventUrl"]
        expected_auth = basic(info["username"], info["password"])
        self.assertEqual(info["streamEventMethod"], "POST")
        self.assertNotEqual(expected_auth, basic(info["destinationUsername"], info["destinationPassword"]))
        event = self.carrier_media_event(
            info, "mediaStreamRejected", cause="connection-error", errorMessage="private provider detail"
        )
        other_url = expected_url[:-32] + "1" * 32
        for target, body, auth in (
            (expected_url, event, basic(USER, PASSWORD)),
            (other_url, event, expected_auth),
            (expected_url, event | {"applicationId": SMS_APP}, expected_auth),
            (expected_url, event | {"callId": "c-foreign"}, expected_auth),
            (expected_url, event | {"eventType": []}, expected_auth),
            (
                expected_url,
                event | {"mediaStream": event["mediaStream"] | {"destination": "wss://other.test"}},
                expected_auth,
            ),
            (
                expected_url,
                event | {"mediaStream": event["mediaStream"] | {"tracks": ["outbound"]}},
                expected_auth,
            ),
            (expected_url, event | {"eventTime": utc(self.now - 3600)}, expected_auth),
        ):
            with self.subTest(body=body, target=target):
                self.assertEqual(self.post(target, body, auth), ("403 Forbidden", ""))
        self.assertEqual(self.static("disconnect"), ("204 No Content", ""))
        self.services = self.build()
        self.app = Application(self.pilot, voice=self.services)
        self.assertEqual(self.post(expected_url, event, expected_auth), ("204 No Content", ""))
        self.assertEqual(
            self.post(expected_url, event | {"cause": "error"}, expected_auth), ("204 No Content", "")
        )
        [record] = self.media_status_records()
        self.assertEqual(record["external_id"], "s-fixture-stream")
        self.assertEqual(
            record["data"],
            {
                "status": "media-stream-rejected",
                "call_id": CALL,
                "source": "carrier-callback",
                "cause": "connection-error",
                "conversation_verified": False,
            },
        )
        self.assertNotIn("private provider detail", json.dumps(record))
        self.assertNotIn(offer.path, json.dumps(record))
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertEqual(
                db.execute("SELECT state FROM voice_calls WHERE call_sid=?", (CALL,)).fetchone()[0], "closed"
            )
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM voice_billing").fetchone()[0], 0)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])

    def media_status_records(self):
        with self.store.db() as db:
            records = db.execute(
                "SELECT detail FROM activity WHERE event='voice-provider-status' ORDER BY id"
            )
            return [record for row in records if (record := json.loads(row[0]))["operation"] == "voice.media"]

    def carrier_media_event(self, info, kind, **fields):
        return self.voice_event(
            kind,
            mediaStream={
                "id": "s-fixture-stream",
                "name": info["name"],
                "destination": info["destination"],
                "tracks": ["inbound"],
                "type": "WebSocket",
                "startTime": utc(self.now),
            },
            **fields,
        )

    def test_bandwidth_media_frames_and_clear_on_authenticated_loopback(self):
        from websockets.exceptions import ConnectionClosedError, InvalidStatus
        from websockets.sync.client import connect
        from websockets.sync.server import serve

        self.authenticate()
        offer = self.runtime.adapter.prepare_media(CALL)
        stream_settings = ET.fromstring(offer.bxml())[0].attrib
        header = basic(stream_settings["destinationUsername"], stream_settings["destinationPassword"])
        streams = {}
        outcomes, errors = [], []

        def upgrade(ws, request):
            try:
                credentials = request.headers.get_all("Authorization")
                streams[ws] = offer.open(
                    request.path, credentials[0] if len(credentials) == 1 else None, ws.send
                )
            except BandwidthMediaError:
                return ws.respond(403, "Refused")
            return None

        def run(ws):
            stream = streams.pop(ws)
            try:
                self.assertIsNone(stream.receive(ws.recv(timeout=3)))
                for _ in range(2):
                    frame = stream.receive(ws.recv(timeout=3))
                    outcomes.append((frame.start_sample, frame.samples, frame.pcm))
                self.assertEqual(stream.interrupt(), 1)
                self.assertFalse(stream.play(0, b"\xfe" * 160))
                self.assertTrue(stream.play(1, b"\xff" * 160))
                self.assertEqual(stream.interrupt(), 2)
                self.assertEqual(stream.interrupt(), 3)
                self.assertFalse(stream.play(1, b"\xfe" * 160))
                self.assertFalse(stream.play(2, b"\xfe" * 160))
                self.assertTrue(stream.play(3, b"\xfd" * 160))
                self.assertEqual(stream.interrupt(), 4)
                with self.assertRaisesRegex(BandwidthMediaError, "bandwidth-media-session-unavailable"):
                    stream.receive(ws.recv(timeout=3))
                ws.close(code=1008, reason="Revoked")
            except BaseException as error:
                errors.append(error)
            finally:
                stream.close()

        with serve(run, "127.0.0.1", 0, process_request=upgrade, max_size=4096) as server:
            address = server.socket.getsockname()
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                target = f"ws://127.0.0.1:{address[1]}" + offer.path
                with self.assertRaises(InvalidStatus) as denied:
                    connect(target, additional_headers={"Authorization": basic(USER, PASSWORD)})
                self.assertEqual(denied.exception.response.status_code, 403)
                with connect(target, additional_headers={"Authorization": header}) as ws:
                    ws.send(json.dumps(stream_event()))
                    ws.send(media_frame(1))
                    ws.send(media_frame(2))
                    first, clear, second, second_clear = (json.loads(ws.recv(timeout=3)) for _ in range(4))
                    self.assertEqual(first["eventType"], "playAudio")
                    self.assertEqual(first["media"]["contentType"], "audio/pcmu")
                    self.assertEqual(base64.b64decode(first["media"]["payload"]), b"\xff" * 160)
                    self.assertEqual(clear, {"eventType": "clear"})
                    self.assertEqual(base64.b64decode(second["media"]["payload"]), b"\xfd" * 160)
                    self.assertEqual(second_clear, {"eventType": "clear"})
                    with self.assertRaises(InvalidStatus):
                        connect(target, additional_headers={"Authorization": header})
                    self.store.revoke("owner", "voice.inbound")
                    ws.send(media_frame(3))
                    with self.assertRaises(ConnectionClosedError):
                        ws.recv(timeout=3)
            finally:
                server.shutdown()
                thread.join(3)
                self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(outcomes, [(0, 318, bytes(636)), (318, 320, bytes(640))])
        self.assertEqual(self.model.contexts, [])
        self.assertEqual(self.payloads, [])

    def test_media_rejects_foreign_metadata_gaps_and_expired_start(self):
        def new_offer():
            return BandwidthMediaOffer(
                "wss://voice.example.test", ACCOUNT, CALL, authorized=lambda: True, clock=lambda: self.now
            )

        def connect_offer(offer):
            settings = ET.fromstring(offer.bxml())[0].attrib
            return offer.open(
                offer.path,
                basic(settings["destinationUsername"], settings["destinationPassword"]),
                lambda _: None,
            )

        for metadata in ({"accountId": "2345678"}, {"callId": "c-other"}, {"tracks": []}):
            with self.subTest(metadata=metadata):
                stream = connect_offer(new_offer())
                with self.assertRaises(BandwidthMediaError):
                    stream.receive(json.dumps(stream_event(**metadata)))
                self.assertTrue(stream.closed)
        stream = connect_offer(new_offer())
        self.now += 31
        with self.assertRaisesRegex(BandwidthMediaError, "bandwidth-media-start-refused"):
            stream.receive(json.dumps(stream_event()))
        stream = connect_offer(new_offer())
        stream.receive(json.dumps(stream_event()))
        with self.assertRaisesRegex(BandwidthMediaError, "bandwidth-media-sequence-gap"):
            stream.receive(media_frame(2))

    def test_media_paces_submission_and_flushes_only_the_bound_stream(self):
        sent = []
        offer = BandwidthMediaOffer(
            "wss://voice.example.test", ACCOUNT, CALL, authorized=lambda: True, clock=lambda: self.now
        )
        settings = ET.fromstring(offer.bxml())[0].attrib
        stream = offer.open(
            offer.path, basic(settings["destinationUsername"], settings["destinationPassword"]), sent.append
        )
        stream.receive(json.dumps(stream_event()))
        first = stream.receive(media_frame(1))
        for _ in range(5):
            self.assertTrue(stream.play(0, b"\xff" * 1600))
        self.assertFalse(stream.play(0, b"\xff"))
        self.now += 0.25
        self.assertTrue(stream.play(0, b"\xff" * 1600))
        tail = stream.receive(json.dumps(stream_event("stop")))
        self.assertEqual((tail.start_sample, first.samples + tail.samples), (318, 320))
        self.assertTrue(stream.closed)
        self.assertEqual(len(sent), 6)

    def post(self, target, event, authorization, **overrides):
        raw = json.dumps(event).encode() if not isinstance(event, bytes) else event
        url = urlsplit(target)
        if self.port is not None:
            self.assertFalse(overrides)
            is_voice = url.path.startswith(PREFIX)
            if url.netloc:
                self.assertEqual(f"{url.scheme}://{url.netloc}", VOICE_BASE)
            connection = HTTPConnection("127.0.0.1", self.voice_port if is_voice else self.port, timeout=5)
            try:
                target = url.path + ("?" + url.query if url.query else "")
                connection.request(
                    "POST", target, raw, {"Content-Type": "application/json", "Authorization": authorization}
                )
                response = connection.getresponse()
                if url.path.startswith(PREFIX):
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return f"{response.status} {response.reason}", response.read().decode()
            finally:
                connection.close()
        fields = {
            "PATH_INFO": url.path,
            "QUERY_STRING": url.query,
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "HTTP_AUTHORIZATION": authorization,
            "wsgi.input": BytesIO(raw),
        } | overrides
        result = []
        body = b"".join(self.app(fields, lambda status, headers: result.append((status, dict(headers)))))
        if url.path.startswith(PREFIX):
            self.assertEqual(result[0][1]["Cache-Control"], "no-store")
        return result[0][0], body.decode()

    def start_loopback(self, *, mounted=None):
        if mounted is None:
            with socket.socket() as web, socket.socket() as voice:
                web.bind(("127.0.0.1", 0))
                voice.bind(("127.0.0.1", 0))
                self.port, self.voice_port = web.getsockname()[1], voice.getsockname()[1]
            mounted = self.services.bandwidth_ingress({"account": "owner", "port": self.voice_port})
        stop = threading.Event()
        server = threading.Thread(
            target=run_web, args=(self.app, "127.0.0.1", self.port, stop), kwargs={"ingress": mounted}
        )
        server.start()

        def close():
            stop.set()
            server.join(5)
            self.assertFalse(server.is_alive())

        self.addCleanup(close)
        for _ in range(100):
            try:
                status, _ = self.post(PREFIX + "initiate", {}, "Basic invalid")
                self.assertEqual(status, "403 Forbidden")
                return close
            except ConnectionRefusedError:
                stop.wait(0.02)
        self.fail("The fixture voice application did not start.")

    def test_mounted_pin_selects_one_stream_and_keeps_the_private_listener_separate(self):
        self.mounted_speech_roundtrip()

    def test_mounted_keypad_stop_is_fenced_to_active_playback(self):
        self.mounted_speech_roundtrip(keypad_stop=True)

    def mounted_speech_roundtrip(
        self, *, vosk_model=None, utterance=None, keypad_stop=False, playback_observer=None, keypad_audio=None
    ):
        from websockets.exceptions import ConnectionClosedError, InvalidStatus
        from websockets.sync.client import connect

        native = vosk_model is not None
        with socket.socket() as web, socket.socket() as voice, socket.socket() as media:
            for listener in (web, voice, media):
                listener.bind(("127.0.0.1", 0))
            self.port, self.voice_port, audio_port = (
                listener.getsockname()[1] for listener in (web, voice, media)
            )
        options = {
            "account": "owner",
            "port": self.voice_port,
            "streaming": {"port": audio_port, "vosk_model": str(vosk_model or self.directory)},
        }
        if keypad_stop:
            options["streaming"]["keypad_stop"] = True
            scheduled = self.store.enqueue("owner", "briefing", {}, "independent-keypad-test-work")
            saved_work = self.store.task(scheduled)
        keypad_clear_ms = []
        speech = []

        def synthesize(reply, token):
            token.check()
            speech.append(reply["text"])
            return keypad_audio if keypad_audio is not None else b"\x89" * (48000 if keypad_stop else 1920)

        synthesize.prepare = lambda: None
        with ExitStack() as stack:
            if not native:

                def recognizer(_, *, include_word_confidence):
                    self.assertTrue(include_word_confidence)
                    return SpeechFixture({b"\xa0": "What time is it?"})

                stack.enter_context(
                    patch.dict("sys.modules", {"vosk": SimpleNamespace(Model=lambda _: object())})
                )
                stack.enter_context(
                    patch(
                        "imperium.pilot.local_voice.OfflineRecognizer",
                        side_effect=recognizer,
                    )
                )
                factory = stack.enter_context(
                    patch(
                        "imperium.pilot.windows_phone_synth.WindowsPhoneSynthesizer",
                        return_value=nullcontext(synthesize),
                    )
                )
            mounted = stack.enter_context(
                self.services.mounted_bandwidth_ingress(options, private_port=self.port)
            )
            if not native:
                factory.assert_called_once_with(trim_trailing_padding=True)
            stop = self.start_loopback(mounted=mounted)
            stack.callback(stop)
            link = self.pin_link()
            number = self.services.issue_pin("owner", call_sid=CALL)
            invalid = "c-fixture-wrong-pin"
            rejected = ET.fromstring(self.static("initiate", callId=invalid)[1]).find("Gather")
            bad = self.follow(rejected, callId=invalid, digits=number)[1]
            self.assertEqual([node.tag for node in ET.fromstring(bad)], ["SpeakSentence", "Hangup"])
            with self.runtime.adapter._db(read_only=True) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM voice_media_offers").fetchone()[0], 0)
            status, xml = self.follow(link, digits=number)
            self.assertEqual(status, "200 OK")
            self.assertEqual(self.follow(link, digits=number), (status, xml))
            bxml = ET.fromstring(xml)
            expected_verbs = ["StartStream", "StopStream", "Hangup"]
            if keypad_stop:
                expected_verbs.insert(0, "StartGather")
            self.assertEqual([node.tag for node in bxml], expected_verbs)
            info = bxml.find("StartStream").attrib
            provider_route = urlsplit(info["destination"])
            self.assertEqual(provider_route.netloc, urlsplit(VOICE_BASE).netloc)
            self.assertEqual(provider_route.scheme, "wss")
            carrier_auth = basic(info["username"], info["password"])
            for kind, fields in (("mediaStreamStopped", {"cause": "closed"}), ("mediaStreamStarted", {})):
                self.assertEqual(
                    self.post(
                        info["streamEventUrl"], self.carrier_media_event(info, kind, **fields), carrier_auth
                    ),
                    ("204 No Content", ""),
                )
            private = HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                private.request(
                    "POST",
                    PREFIX + "initiate",
                    json.dumps(self.voice_event("initiate")),
                    {"Content-Type": "application/json", "Authorization": basic(USER, PASSWORD)},
                )
                self.assertEqual(private.getresponse().status, 404)
            finally:
                private.close()
            endpoint = f"ws://127.0.0.1:{audio_port}"
            authorization = basic(info["destinationUsername"], info["destinationPassword"])
            for path, header, expected in (
                ("/health", authorization, 404),
                (provider_route.path + "?extra=1", authorization, 404),
                (provider_route.path, basic(USER, PASSWORD), 403),
            ):
                with self.assertRaises(InvalidStatus) as refused:
                    connect(endpoint + path, additional_headers={"Authorization": header})
                self.assertEqual(refused.exception.response.status_code, expected)

            target = endpoint + provider_route.path
            with (
                connect(
                    target,
                    additional_headers={"Authorization": authorization},
                    max_queue=64,
                    close_timeout=1,
                ) as client,
                observe_carrier_playback(client, playback_observer) as receive,
            ):
                client.send(json.dumps(stream_event()))
                replay = ET.fromstring(self.follow(link, digits=number)[1])
                self.assertEqual([node.tag for node in replay], ["StopStream", "Hangup"])
                self.assertEqual(replay[0].get("wait"), "true")
                with self.assertRaises(InvalidStatus):
                    connect(target, additional_headers={"Authorization": authorization})
                concurrent = "c-fixture-concurrent"
                other_link = ET.fromstring(self.static("initiate", callId=concurrent)[1]).find("Gather")
                other_pin = self.services.issue_pin("owner", call_sid=concurrent)
                busy = ET.fromstring(self.follow(other_link, callId=concurrent, digits=other_pin)[1])
                self.assertEqual([node.tag for node in busy], ["SpeakSentence", "Hangup"])
                waveform = utterance if native else b"\xa0" * 2240
                audio = b"\xff" * 3200 + waveform + b"\xff" * 9000
                sequence = 0

                def feed():
                    nonlocal sequence
                    started = time.monotonic()
                    for index, offset in enumerate(range(0, len(audio), 160), 1):
                        sequence += 1
                        client.send(media_frame(sequence, audio[offset : offset + 160]))
                        time.sleep(max(0, started + index / 50 - time.monotonic()))

                def receive_audio(play=None):
                    if play is None:
                        play = json.loads(receive(timeout=4))
                    self.assertEqual(play["eventType"], "playAudio")
                    return base64.b64decode(play["media"]["payload"], validate=True)

                feed()
                chunks = []
                for _ in range(6):
                    chunks.append(receive_audio())
                received = b"".join(chunks)
                self.assertEqual(len(received), 1920)
                if native:
                    self.assertGreater(len(set(received)), 12)
                else:
                    self.assertEqual(
                        received, keypad_audio[:1920] if keypad_audio is not None else b"\x89" * 1920
                    )
                    self.assertRegex(speech[0], r"\d+:\d+")
                if keypad_stop:
                    keypad = bxml.find("StartGather").attrib
                    keypad_url = keypad["dtmfUrl"]
                    keypad_auth = basic(keypad["username"], keypad["password"])
                    key = self.voice_event("dtmf", digit="*")
                    self.assertEqual(self.post(keypad_url, key, carrier_auth)[0], "403 Forbidden")
                    self.assertEqual(
                        self.post(keypad_url, key | {"callId": concurrent}, keypad_auth)[0], "403 Forbidden"
                    )
                    wrong_query = f"call={CALL}&offer={'1' * 32}"
                    wrong_auth = basic(*self.runtime.adapter._credentials("keypad", wrong_query))
                    for target, event, auth in (
                        (keypad_url, key | {"digit": "#"}, keypad_auth),
                        (keypad_url, key | {"eventTime": utc(self.now - 3)}, keypad_auth),
                        (f"{VOICE_BASE}{PREFIX}keypad?{wrong_query}", key, wrong_auth),
                    ):
                        self.assertEqual(self.post(target, event, auth), ("204 No Content", ""))
                    for _ in range(5):
                        receive_audio()

                    def press_and_clear(event):
                        if playback_observer is not None:
                            playback_observer("before-keypad", None)
                        began = time.perf_counter()
                        if playback_observer is not None:
                            playback_observer("caller-onset", None)
                        self.assertEqual(self.post(keypad_url, event, keypad_auth), ("204 No Content", ""))
                        if playback_observer is not None:
                            playback_observer("keypad-response", None)
                        for _ in range(50):
                            message = json.loads(receive(timeout=2))
                            if message["eventType"] == "clear":
                                keypad_clear_ms.append((time.perf_counter() - began) * 1000)
                                return
                            receive_audio(message)
                        self.fail("Keypad press did not clear active playback")

                    press_and_clear(key)
                    with self.assertRaises(TimeoutError):
                        receive(timeout=0.15)
                    self.now += 1.7
                    feed()
                    receive_audio()
                    self.assertEqual(self.post(keypad_url, key, keypad_auth), ("204 No Content", ""))
                    delayed = key | {"eventTime": utc(self.now - 1.5)}
                    self.assertEqual(self.post(keypad_url, delayed, keypad_auth), ("204 No Content", ""))
                    for _ in range(5):
                        receive_audio()
                    press_and_clear(self.voice_event("dtmf", digit="*"))
                    self.assertEqual(self.store.task(scheduled), saved_work)
                self.assertEqual(self.static("disconnect"), ("204 No Content", ""))
                with self.assertRaises(ConnectionClosedError):
                    for _ in range(64):
                        receive(timeout=4)
            reply = ET.fromstring(self.follow(link, digits=number)[1])
            self.assertEqual([node.tag for node in reply], ["Hangup"])
            other = ET.fromstring(self.follow(other_link, callId=concurrent, digits=other_pin)[1])
            self.assertEqual([node.tag for node in other], ["Hangup"])
            with self.runtime.adapter._db(read_only=True) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM voice_media_offers").fetchone()[0], 1)
            draining_call = "c-fixture-managed-stop"
            drain_link = ET.fromstring(self.static("initiate", callId=draining_call)[1]).find("Gather")
            drain_pin = self.services.issue_pin("owner", call_sid=draining_call)
            drain_offer = ET.fromstring(self.follow(drain_link, callId=draining_call, digits=drain_pin)[1])
            drain_info = drain_offer.find("StartStream").attrib
            with connect(
                endpoint + urlsplit(drain_info["destination"]).path,
                additional_headers={
                    "Authorization": basic(
                        drain_info["destinationUsername"], drain_info["destinationPassword"]
                    )
                },
                close_timeout=1,
            ) as client:
                client.send(json.dumps(stream_event(callId=draining_call, streamId="s-fixture-managed-stop")))
                closing = time.perf_counter()
                stack.close()
                with self.assertRaises(ConnectionClosedError):
                    client.recv(timeout=4)
                shutdown_ms = (time.perf_counter() - closing) * 1000
        with socket.socket() as check:
            check.settimeout(0.4)
            for port in (self.port, self.voice_port, audio_port):
                self.assertNotEqual(check.connect_ex(("127.0.0.1", port)), 0)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.payloads, [])
        records = self.media_status_records()
        original_call = [item for item in records if item["data"]["call_id"] == CALL]
        self.assertEqual(
            [item["data"]["status"] for item in original_call],
            [
                "media-stream-stopped",
                "media-stream-started",
                "media-socket-ended",
            ],
        )
        self.assertTrue(all(item["external_id"] == "s-fixture-stream" for item in original_call))
        self.assertTrue(all(not item["data"]["conversation_verified"] for item in records))
        self.assertEqual(original_call[-1]["data"]["source"], "local-socket")
        self.assertEqual(original_call[-1]["data"]["turns"], 2 if keypad_stop else 1)
        if keypad_stop:
            self.assertEqual(original_call[-1]["data"]["keypad_stops"], 2)
        else:
            self.assertNotIn("keypad_stops", original_call[-1]["data"])
        with self.store.db() as db:
            rows = db.execute("SELECT role,content FROM messages").fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [("user", "what time is it" if native else "What time is it?")] * (2 if keypad_stop else 1),
        )
        return {
            "native": native,
            "reply_bytes": len(received),
            "wsgirequest_media_handoff": True,
            "managed_stop_closes_media_ms": shutdown_ms,
        } | ({"keypad_clear_ms": keypad_clear_ms} if keypad_stop else {})

    def test_mount_validates_ports_and_leaves_existing_listener_owned(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            in_use = occupied.getsockname()[1]
            private = 8794 if in_use != 8794 else 8795
            callback = 8792 if in_use != 8792 else 8793
            config = {
                "account": "owner",
                "port": callback,
                "streaming": {
                    "port": in_use,
                    "vosk_model": str(self.directory),
                },
            }
            for changed in (
                {"port": private},
                {"port": callback},
                {"host": "0.0.0.0"},
                {"vosk_model": str(self.directory / "missing")},
            ):
                options = config | {"streaming": config["streaming"] | changed}
                with self.assertRaisesRegex(ValueError, "invalid-bandwidth-streaming-configuration"):
                    with self.services.mounted_bandwidth_ingress(options, private_port=private):
                        self.fail("Invalid listener settings were used")

            stopped = []

            @contextmanager
            def synth(*, trim_trailing_padding):
                self.assertTrue(trim_trailing_padding)
                try:
                    yield SimpleNamespace(prepare=lambda: None)
                finally:
                    stopped.append(True)

            with (
                patch.dict("sys.modules", {"vosk": SimpleNamespace(Model=lambda _: object())}),
                patch("imperium.pilot.windows_phone_synth.WindowsPhoneSynthesizer", side_effect=synth),
                self.assertRaises(OSError),
            ):
                with self.services.mounted_bandwidth_ingress(config, private_port=private):
                    self.fail("An occupied media port was opened")
            self.assertEqual(stopped, [True])
            self.assertEqual(occupied.getsockname()[1], in_use)
            self.assertIn("Gather", self.static("initiate")[1])

    def test_ingress_only_accepts_the_configured_owner_and_exact_voice_routes(self):
        other_account = "2345678"
        other_owner, other_number = "+13125550121", "+13125550122"
        other_password = "other-synthetic-voice-callback"
        self.store.register(
            "other", other_owner, other_number, other_account, "America/Chicago", sms_provider="bandwidth"
        )
        self.store.set_provisioned("other", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='other'")
        self.store.grant("other", "voice.inbound", {}, self.now + 3600)
        self.config["bandwidth"]["other"] = {"account_id": other_account}
        self.config["voice"]["accounts"]["other"] = self.options | {
            "callback_password_env": "OTHER_VOICE_KEY"
        }
        with patch.dict("os.environ", {"OTHER_VOICE_KEY": other_password}):
            self.services = self.build()
        self.app = Application(self.pilot, voice=self.services, include_sms=False)

        path = PREFIX + "initiate"
        other = self.voice_event(
            "initiate", accountId=other_account, **{"from": other_owner, "to": other_number}
        )
        self.assertIn("Gather", self.post(path, other, basic(USER, other_password))[1])
        self.assertIsNone(self.services.bandwidth_ingress(None))
        callback, port = self.services.bandwidth_ingress({"account": "owner", "port": 8792})
        self.assertEqual(port, 8792)
        self.app = callback
        self.assertEqual(self.post(path, other, basic(USER, other_password))[0], "403 Forbidden")
        self.assertEqual(self.post(path, other, basic(USER, PASSWORD))[0], "403 Forbidden")
        event = self.voice_event("initiate")
        for blocked in (
            "/health",
            "/v1/chat/completions",
            "/sms/owner/bandwidth",
            "/voice/inbound",
            PREFIX + "initiate/",
            PREFIX + "initiate?extra=1",
            PREFIX + "unknown",
        ):
            self.assertEqual(self.post(blocked, event, basic(USER, PASSWORD))[0], "404 Not Found")
        self.assertEqual(
            self.post(path, event, basic(USER, PASSWORD), SCRIPT_NAME="/mount")[0], "404 Not Found"
        )
        self.assertEqual(
            self.post(path, event, basic(USER, PASSWORD), REQUEST_METHOD="GET")[0], "404 Not Found"
        )
        self.assertIn("Gather", self.post(path, event, basic(USER, PASSWORD))[1])
        for options in (
            {},
            {"account": "owner", "port": True},
            {"account": "owner", "port": 65536},
            {"account": "owner", "port": 8792, "host": "0.0.0.0"},
            {"account": "missing", "port": 8792},
        ):
            with self.assertRaises(ValueError):
                self.services.bandwidth_ingress(options)

    def voice_event(self, kind, **fields):
        return {
            "accountId": ACCOUNT,
            "applicationId": VOICE_APP,
            "callId": CALL,
            "direction": "inbound",
            "from": OWNER,
            "to": SERVICE,
            "eventType": kind,
            "eventTime": utc(self.now),
            "startTime": utc(self.now),
        } | fields

    def static(self, kind, **fields):
        return self.post(PREFIX + kind, self.voice_event(kind, **fields), basic(USER, PASSWORD))

    def follow(self, node, **fields):
        redirect = node.tag == "Redirect"
        method = "redirect" if redirect else "gather"
        return self.post(
            node.attrib[method + "Url"],
            self.voice_event(method, **fields),
            basic(node.attrib["username"], node.attrib["password"]),
        )

    def pin_link(self):
        status, body = self.static("initiate")
        self.assertEqual(status, "200 OK")
        return ET.fromstring(body).find("Gather")

    def authenticate(self):
        pin = self.services.issue_pin("owner")
        link = self.pin_link()
        status, body = self.follow(link, digits=pin)
        self.assertEqual(status, "200 OK")
        return ET.fromstring(body).find("Gather")

    def test_gather_capture_policy_refuses_speech_after_priority_mute(self):
        entry = self.authenticate()
        self.sms("Priority mute", "owner-voice-mute")
        status, body = self.follow(entry, text="Text me instead.")
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])
        self.assertEqual(self.follow(entry, text="Company online"), (status, body))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages WHERE event_id LIKE 'voice:%'").fetchone()[0], 0
            )
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_priority_control_reordered_mute_closes_existing_call_without_retiring_work(self):
        from imperium.pilot import presence

        entry = self.authenticate()
        self.sms("Company on habitat", "enter-habitat")
        sent_at = self.now
        self.now += 10
        self.sms("Company off", "leave-habitat")
        with self.store.read_db() as db:
            self.assertGreater(
                db.execute("SELECT expires FROM voice_sessions WHERE account_id='owner'").fetchone()[0],
                self.now,
            )

        action = self.store.enqueue(
            "owner",
            "action",
            {
                "name": "gmail.send",
                "arguments": {"to": "home@example.test", "subject": "Fixture", "body": "Hello."},
            },
            "independent-work",
            state="proposed",
        )
        self.now += 10
        self.sms("Human channel", "delayed-human-channel", sent_at=sent_at)
        self.assertTrue(presence._state(self.store, "owner")["muted"])
        self.assertEqual(self.store.task(action)["state"], "proposed")
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT expires FROM voice_sessions WHERE account_id='owner'").fetchone()[0], 0
            )
        status, body = self.follow(entry, text="This transcript arrived late.")
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])

        self.now += 1
        self.sms("Resume company", "fresh-explicit-resume")
        self.assertFalse(presence._state(self.store, "owner")["muted"])
        self.sms("Human channel", "delayed-human-channel", sent_at=sent_at)
        self.sms("Human channel", "expired-human-channel", sent_at=self.now - 301)
        self.assertFalse(presence._state(self.store, "owner")["muted"])
        self.assertEqual(self.follow(entry, text="Still the old call."), (status, body))
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)
        self.assertEqual((self.model.contexts, self.payloads), ([], []))

    def test_priority_control_tied_resume_requires_a_newer_timestamp(self):
        from imperium.pilot import presence

        entry = self.authenticate()
        self.sms("Priority mute", "priority-now")
        muted_at = self.now
        generation = presence._state(self.store, "owner")["generation"]
        self.now += 1
        self.sms("Resume company", "tied-resume", sent_at=muted_at)
        tied = presence._state(self.store, "owner")
        self.assertEqual((tied["muted"], tied["generation"]), (1, generation))
        self.assertEqual(presence.turn(self.store, "owner", "tied-resume")["command"], "resume-superseded")
        self.now += 1
        self.sms("Resume company", "new-resume")
        self.assertFalse(presence._state(self.store, "owner")["muted"])
        _, body = self.follow(entry, text="The old call has no new authority.")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])
        with self.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_gather_capture_policy_refuses_post_pin_speech_in_shared_room(self):
        pin = self.services.issue_pin("owner")
        link = self.pin_link()
        self.sms("Company on drycrew", "owner-shared-room")
        status, body = self.follow(link, digits=pin)
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])
        self.assertEqual(self.static("initiate"), (status, body))
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_gather_resume_discards_late_shared_room_callback_after_context_reopens(self):
        old_gather = self.authenticate()
        self.sms("Company on drycrew", "enter-room")
        self.sms("Company on habitat", "leave-room")
        self.services.close()
        self.services = self.build()
        self.app = Application(self.pilot, voice=self.services)
        status, body = self.follow(old_gather, text="Company offline")
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT link FROM company_state").fetchone()[0], "unknown")
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_gather_handoff_distinguishes_carrier_silence_from_speech(self):
        self.pilot.sms_adapter.handoff_available = lambda _: True
        entry = self.authenticate()
        status, pending = self.follow(entry, text="Text me instead.")
        self.assertEqual(status, "200 OK")
        self.wait(1)
        status, body = self.follow(ET.fromstring(pending).find("Redirect"))
        self.assertEqual(status, "200 OK")
        watch = ET.fromstring(body).find("Gather")
        self.assertIsNotNone(watch)
        self.assertTrue(watch.attrib["gatherUrl"].endswith("&turn=2&handoff=1"))
        self.assertTrue(self.pilot.run_once())
        self.assertEqual(len(self.payloads), 1)
        self.now += 10
        status, body = self.follow(watch, text="Speech timeout elapsed before transcription", digits="")
        self.assertEqual(status, "200 OK")
        resumed = ET.fromstring(body).find("Gather")
        self.assertIn("couldn't verify", resumed.findtext("SpeakSentence"))
        self.assertNotIn("handoff=1", resumed.attrib["gatherUrl"])
        self.assertEqual(self.model.contexts, [])
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertEqual(db.execute("SELECT sequence FROM voice_calls").fetchone()[0], 1)
        self.deliver(0)
        self.assertEqual(self.follow(watch, text=""), ("200 OK", body))
        status, next_turn = self.follow(resumed, text="123 + 456")
        self.assertEqual(status, "200 OK")
        self.wait(2)
        self.assertIn("579", self.follow(ET.fromstring(next_turn).find("Redirect"))[1])
        self.assertEqual(len(self.payloads), 1)

    def test_gather_handoff_allows_new_speech_before_delivery(self):
        self.pilot.sms_adapter.handoff_available = lambda _: True
        entry = self.authenticate()
        _, pending = self.follow(entry, text="Text me instead.")
        self.wait(1)
        _, body = self.follow(ET.fromstring(pending).find("Redirect"))
        watch = ET.fromstring(body).find("Gather")
        self.assertIsNotNone(watch)
        self.assertTrue(self.pilot.run_once())
        status, next_turn = self.follow(watch, text="123 + 456")
        self.assertEqual(status, "200 OK")
        self.wait(2)
        self.deliver(0)
        status, _ = self.follow(entry, text="Speech timeout elapsed before transcription", digits="")
        self.assertEqual(status, "403 Forbidden")
        status, response = self.follow(ET.fromstring(next_turn).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertIn("579", response)
        self.assertIsNotNone(ET.fromstring(response).find("Gather"))
        self.assertEqual(len(self.payloads), 1)

    def wait(self, sequence, expected="ready"):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.runtime.adapter._db(read_only=True) as db:
                row = db.execute("SELECT state FROM voice_turns WHERE sequence=?", (sequence,)).fetchone()
            if row and row["state"] == expected:
                return
            time.sleep(0.005)
        self.fail(f"Turn {sequence} did not reach {expected}.")

    def sms(self, text, receipt, *, sent_at=None):
        status, _ = self.post(
            "/sms/owner/bandwidth",
            [
                {
                    "type": "message-received",
                    "to": SERVICE,
                    "time": utc(self.now),
                    "message": {
                        "id": receipt,
                        "owner": SERVICE,
                        "applicationId": SMS_APP,
                        "from": OWNER,
                        "to": [SERVICE],
                        "direction": "in",
                        "time": utc(self.now if sent_at is None else sent_at),
                        "text": text,
                    },
                }
            ],
            basic(SMS_USER, SMS_PASSWORD),
        )
        self.assertEqual(status, "200 OK")

    def deliver(self, first, *, outcome="delivered"):
        for index, payload in enumerate(self.payloads[first:], start=first + 1):
            self.assertEqual((payload["to"], payload["from"]), ([OWNER], SERVICE))
            status, _ = self.post(
                "/sms/owner/bandwidth",
                [
                    {
                        "type": f"message-{outcome}",
                        "to": OWNER,
                        "message": {
                            "id": f"message{index}",
                            "owner": SERVICE,
                            "applicationId": SMS_APP,
                            "from": SERVICE,
                            "to": [OWNER],
                            "direction": "out",
                            "segmentCount": 1,
                            "tag": payload["tag"],
                        },
                    }
                ],
                basic(SMS_USER, SMS_PASSWORD),
            )
            self.assertEqual(status, "200 OK")

    def drain(self, *, stop=None):
        for _ in range(40):
            if stop and stop():
                return
            if not self.pilot.run_once():
                if not stop:
                    return
            self.now += 11
        self.fail("The fixture worker did not reach its expected state.")

    def actions(self):
        with self.store.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM tasks WHERE kind='action' ORDER BY rowid")]

    def test_opt_in_uses_a_separate_journal_and_disallows_dialing(self):
        self.assertTrue(self.runtime.adapter.database.name.endswith(".bandwidth.sqlite3"))
        for action in (self.services.dial, self.services.reconcile):
            with self.assertRaisesRegex(ProviderError, "voice-outbound-unavailable"):
                action("owner", "a" * 32)
        self.options["enabled"] = False
        self.assertFalse(self.build().runtimes)
        self.options.update(enabled=True, calls_per_24h=1)
        with self.assertRaisesRegex(ValueError, "invalid-bandwidth-voice-options"):
            self.build()
        self.config["bandwidth"]["owner"]["account_id"] = "7654321"
        with self.assertRaisesRegex(ValueError, "voice-provider-account-mismatch"):
            self.build()

    def test_bounds_authentication_and_exact_event_shape(self):
        class Unreadable:
            def read(self, count):
                raise AssertionError("An unauthenticated body was read.")

        url, event = PREFIX + "initiate", self.voice_event("initiate")
        self.assertEqual(
            self.post(url, event, basic(SMS_USER, SMS_PASSWORD), **{"wsgi.input": Unreadable()})[0],
            "403 Forbidden",
        )
        self.assertEqual(
            self.post(url, event, basic(USER, PASSWORD), CONTENT_LENGTH="65537")[0], "413 Payload Too Large"
        )
        self.assertEqual(
            self.post(url, b'{"callId":"one","callId":"two"}', basic(USER, PASSWORD))[0], "400 Bad Request"
        )
        for fields in (
            {"callId": "another-provider"},
            {"applicationId": SMS_APP},
            {"from": SERVICE},
            {"direction": "outbound"},
            {"parentCallId": CALL},
            {"eventTime": utc(self.now - 301)},
            {"eventType": "gather"},
        ):
            self.assertEqual(self.static("initiate", **fields)[0], "403 Forbidden")
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_calls").fetchone()[0], 0)

    def test_pin_redelivery_must_match_and_credentials_are_link_scoped(self):
        pin = self.services.issue_pin("owner")
        link = self.pin_link()
        self.assertNotEqual(link.attrib["password"], PASSWORD)
        self.assertNotIn(PASSWORD, ET.tostring(link, encoding="unicode"))
        status, first = self.follow(link, digits=pin)
        self.assertEqual(status, "200 OK")
        self.assertEqual(self.follow(link, digits=pin), (status, first))
        self.assertEqual([node.tag for node in ET.fromstring(self.follow(link, digits="x")[1])], ["Hangup"])
        speech = ET.fromstring(first).find("Gather")
        self.assertEqual(
            self.post(
                speech.attrib["gatherUrl"],
                self.voice_event("gather", text="Hello"),
                basic(link.attrib["username"], link.attrib["password"]),
            )[0],
            "403 Forbidden",
        )
        self.assertEqual(self.follow(speech, text="Hello", callId=CALL + "-other")[0], "403 Forbidden")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT consumed,attempts FROM voice_pins").fetchone()[:], (1, 1))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_events").fetchone()[0], 0)

    def test_out_of_order_disconnect_stays_terminal_and_duplicate_status_counts_once(self):
        fields = {"answerTime": utc(self.now - 4), "endTime": utc(self.now)}
        self.assertEqual(self.static("disconnect", **fields), ("204 No Content", ""))
        self.assertEqual(
            self.static("disconnect", **(fields | {"answerTime": utc(self.now - 3)})), ("204 No Content", "")
        )
        self.services.close()
        self.services = self.build()
        self.app = Application(self.pilot, voice=self.services)
        self.assertEqual([node.tag for node in ET.fromstring(self.static("initiate")[1])], ["Hangup"])
        self.assertEqual(self.model.contexts, [])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT provider, units, cost FROM usage").fetchone()[:],
                ("bandwidth-voice", 4, None),
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM voice_status_receipts").fetchone()[0], 1)

    def test_disconnect_while_reasoning_suppresses_reply_and_proposal(self):
        speech = self.authenticate()
        self.model.block = True
        self.model.plan = {"action": {"name": "calendar.delete", "arguments": {}}, "reply": "Done"}
        status, waiting = self.follow(speech, text="Please make a change to my meeting.")
        self.assertEqual(status, "200 OK")
        self.assertTrue(self.model.entered.wait(2))
        redirect = ET.fromstring(waiting).find("Redirect")
        self.assertEqual(self.static("disconnect"), ("204 No Content", ""))
        self.model.release.set()
        self.wait(1, "cancelled")
        self.assertEqual([node.tag for node in ET.fromstring(self.follow(redirect)[1])], ["Hangup"])
        self.assertEqual((self.actions(), self.payloads), ([], []))

    def test_relative_calendar_date_with_disagreeing_clocks_asks_before_inference(self):
        self.now = datetime.fromisoformat("2026-11-24T00:00:02-06:00").timestamp()
        self.store.grant("owner", "voice.inbound", {}, self.now + 3600)
        speech = self.authenticate()
        self.pilot.daily_model_calls = 0
        status, waiting = self.follow(
            speech,
            text="Check my primary calendar tomorrow from 9 AM to 10 AM.",
            eventTime=utc(self.now - 4),
        )
        self.assertEqual(status, "200 OK")
        self.wait(1)
        status, result = self.follow(ET.fromstring(waiting).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertIn(
            "Which exact calendar date should I use?", ET.fromstring(result).findtext("Gather/SpeakSentence")
        )
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_local_voice_preferences_apply_to_authenticated_phone_playback(self):
        self.store.set_preferences(
            "owner",
            {
                "communication": {
                    "voice": {
                        "accent": "British English",
                        "language": "es-MX",
                        "voice_id": "bandwidth:joey",
                        "pronunciations": {"José": "ho-ZAY", "José Luis": "ho-ZAY loo-EES"},
                    }
                }
            },
        )
        self.start_loopback()
        speech = self.authenticate()
        self.assertEqual(speech.attrib["language"], "es-MX")
        self.assertEqual(speech.find("SpeakSentence").attrib["voice"], "joey")

        def reply(sequence, text):
            nonlocal speech
            status, waiting = self.follow(speech, text=text)
            self.assertEqual(status, "200 OK")
            self.wait(sequence)
            status, body = self.follow(ET.fromstring(waiting).find("Redirect"))
            self.assertEqual(status, "200 OK")
            speech = ET.fromstring(body).find("Gather")
            self.assertEqual(speech.attrib["language"], "es-MX")
            return speech.find("SpeakSentence")

        presentation = reply(1, "Preview style Butler.")
        self.assertEqual(presentation.attrib["voice"], "emma")
        self.assertEqual(
            "".join(presentation.itertext()),
            "You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both?",
        )
        preferences = self.store.account("owner")["preferences"]["communication"]
        self.assertEqual(
            (preferences["wording_profile"], preferences["voice"]["voice_id"]), ("friend", "bandwidth:joey")
        )
        slower = reply(2, "Talk slower.")
        self.assertEqual(slower.attrib["voice"], "joey")
        self.assertEqual(slower.find("prosody").get("rate"), "90%")
        self.assertEqual(
            slower.find("prosody/lang").get("{http://www.w3.org/XML/1998/namespace}lang"), "es-MX"
        )
        pronunciation = reply(3, "Voice pronunciation preview JOSÉ.")
        self.assertEqual(pronunciation.find(".//sub").attrib["alias"], "ho-ZAY")
        changed = reply(4, "Style here Robotic.")
        self.assertEqual(changed.attrib["voice"], "joey")
        ordinary = "José Luis and José visited. José-Ann uses José+desk@example.test."
        self.model.plan = {"reply": ordinary, "action": None}
        dialogue = reply(5, "Who visited in the story?")
        self.assertEqual("".join(dialogue.itertext()), ordinary)
        self.assertEqual(
            [(node.text, node.get("alias")) for node in dialogue.findall(".//sub")],
            [("José Luis", "ho-ZAY loo-EES"), ("José", "ho-ZAY")],
        )
        self.assertEqual(len(self.model.contexts), 1)
        self.assertEqual(self.model.contexts[0]["wording_profile"], "robotic")
        sample = preview_profile("butler")
        self.assertIn(sample, [row["content"] for row in self.store.history("owner")])
        context = [row["content"] for row in self.model.contexts[0]["history"] if row["role"] == "assistant"]
        self.assertNotIn(sample, context)
        self.assertIn(STYLE_PREVIEW_REFERENCE, context)
        self.assertEqual(self.store.history("owner")[-1]["content"], ordinary)
        reply(6, "Voice pronunciation reset José.")
        again = reply(7, "Who did you mention again?")
        self.assertEqual([node.text for node in again.findall(".//sub")], ["José Luis"])
        self.assertEqual((self.actions(), self.payloads), ([], []))

    def test_tts_only_emits_standard_voices_and_bounded_literal_substitutions(self):
        root = ET.Element("Response")
        phrase = "Jose\u0301, <Hangup/>. " + "José " * 40
        render_speech(
            root,
            phrase,
            {
                "voice_id": "bandwidth:emma_enh",
                "accent": "British English",
                "pronunciations": {"José": "ho-ZAY", "Hangup": "<Dial>"},
            },
            pronounce=True,
        )
        parsed = ET.fromstring(ET.tostring(root, encoding="unicode"))
        self.assertEqual(parsed.find("SpeakSentence").attrib["voice"], "emma")
        self.assertEqual(len(parsed.findall(".//sub")), 24)
        self.assertTrue(all(node.attrib == {"alias": "ho-ZAY"} for node in parsed.findall(".//sub")))
        self.assertNotIn("Hangup", {node.tag for node in parsed.iter()})
        self.assertIn("<Hangup/>", "".join(parsed.itertext()))

    def test_signed_duration_question_returns_exact_bxml_without_inference(self):
        self.pilot.daily_model_calls = 0
        speech = self.authenticate()
        status, waiting = self.follow(speech, text="How many seconds are in a quarter of an hour?")
        self.assertEqual(status, "200 OK")
        self.wait(1)
        status, body = self.follow(ET.fromstring(waiting).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertEqual(ET.fromstring(body).findtext(".//SpeakSentence"), "0.25 hours equals 900 seconds.")
        self.assertEqual((self.model.contexts, self.actions(), self.payloads), ([], [], []))

    def test_revocation_after_reading_speech_settings_fences_bxml(self):
        speech = self.authenticate()
        status, waiting = self.follow(speech, text="What number is twice four?")
        self.assertEqual(status, "200 OK")
        self.wait(1)
        with self.runtime.adapter._db(read_only=True) as db:
            self.assertIsNone(db.execute("SELECT reply FROM voice_turns WHERE sequence=1").fetchone()[0])
        snapshot = self.runtime.adapter.speech_options

        def revoke_after_read(*args):
            options = snapshot(*args)
            self.store.revoke("owner", "voice.inbound")
            return options

        with patch.object(self.runtime.adapter, "speech_options", side_effect=revoke_after_read):
            status, body = self.follow(ET.fromstring(waiting).find("Redirect"))
        self.assertEqual(status, "200 OK")
        self.assertEqual([node.tag for node in ET.fromstring(body)], ["Hangup"])

    def test_corrected_calendar_work_requires_exact_sms_and_returns_verified_result(self):
        self.store.set_preferences(
            "owner",
            {"communication": {"voice": {"pronunciations": {"Radio practice": "Different Event"}}}},
        )
        self.start_loopback()
        http = GoogleHTTP()
        tokens = EncryptedTokenStore(self.directory / "google-fixture", Fernet.generate_key())
        tokens.save(
            "owner",
            {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "expires_at": self.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture-owner",
            },
        )
        self.pilot.connector = lambda account: GoogleConnector(
            account, tokens, session=http, clock=lambda: self.now
        )
        with self.store.db() as db:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                ("owner", "fixture-sms-history", "user", "The radio project is called Iris.", self.now - 10),
            )
        speech = self.authenticate()

        def speak(sequence, text):
            nonlocal speech
            status, waiting = self.follow(speech, text=text)
            self.assertEqual(status, "200 OK")
            root = ET.fromstring(waiting)
            self.assertEqual(root.find("Pause").get("duration"), "2")
            redirect = root.find("Redirect")
            self.assertEqual(self.follow(speech, text=text), (status, waiting))
            self.assertEqual(self.follow(speech, text=text + " changed")[0], "403 Forbidden")
            self.wait(sequence)
            status, body = self.follow(redirect)
            self.assertEqual(status, "200 OK")
            speech = ET.fromstring(body).find("Gather")
            self.assertIsNone(speech.find(".//sub"))
            return speech.findtext("SpeakSentence")

        self.model.plan = {"reply": "The radio project is called Iris.", "action": None}
        self.assertIn("Iris", speak(1, "What did we name the radio project?"))
        self.assertIn(
            "The radio project is called Iris.",
            [message["content"] for message in self.model.contexts[0]["history"]],
        )
        self.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-12-03"},
                    "start_time": "14:00",
                    "end_time": "14:30",
                    "timezone": "America/Chicago",
                    "calendar_id": "primary",
                    "summary": "Radio practice",
                    "send_updates": "none",
                },
            },
        }
        self.assertIn(
            "Approve the exact action by SMS",
            speak(
                2,
                "Create Radio practice on Thursday December 3, 2026, "
                "from 2 PM to 2:30 PM America/Chicago on my primary calendar.",
            ),
        )
        [old] = self.actions()
        self.drain()
        self.deliver(0)
        self.now += 1
        self.sms("APPROVE " + old["id"], "approve-thursday")
        self.drain(stop=lambda: self.store.task(old["id"])["state"] == "waiting")
        self.assertEqual(http.create_count, 0)
        self.assertIn("old approval doesn't apply", speak(3, "Actually, Friday December 4, 2026, same time."))
        self.assertEqual(self.store.task(old["id"])["state"], "cancelled")
        _, replacement = self.actions()
        start = len(self.payloads)
        self.drain()
        self.deliver(start)
        self.now += 1
        self.sms("APPROVE " + replacement["id"], "approve-friday")
        self.drain(stop=lambda: self.store.task(replacement["id"])["state"] == "waiting")
        self.assertTrue(self.pilot.run_once())
        self.assertIn("recorded your approval", self.payloads[-1]["text"])
        self.assertEqual(self.store.task(replacement["id"])["state"], "waiting")
        self.assertEqual(http.create_count, 0)

        checking, release = threading.Event(), threading.Event()

        def hold_verification():
            checking.set()
            if not release.wait(6):
                raise AssertionError("The fixture verification was not released.")

        def before_write():
            http.before = hold_verification

        def before_lookup():
            http.before = before_write

        http.before = before_lookup
        self.model.plan = {
            "reply": "It is on the calendar.",
            "action": {"name": "task.status", "arguments": {"family": "calendar"}},
        }
        with ThreadPoolExecutor(1) as pool:
            work = pool.submit(self.pilot.run_once)
            try:
                self.assertTrue(checking.wait(3))
                pending = speak(4, "Is the radio practice on my calendar yet?")
                self.assertIn("don't have a verified result", pending)
            finally:
                release.set()
            self.assertTrue(work.result(timeout=4))

        heard = speak(5, "Any update on that calendar event?")
        self.assertIn("Google Calendar last confirmed", heard)
        self.assertIn("Friday, December 4th, 2026", heard)
        start = len(self.payloads)
        self.sms("APPROVE " + replacement["id"], "approve-friday")
        self.drain()
        self.assertEqual(http.create_count, 1)
        [((calendar, event_id), event)] = list(http.events.items())
        receipt = self.store.task(replacement["id"])["result"]
        self.assertEqual((calendar, event_id), ("primary", receipt["external_id"]))
        self.assertEqual(event["summary"], "Radio practice")
        self.assertEqual(
            event["start"], {"dateTime": "2026-12-04T14:00:00-06:00", "timeZone": "America/Chicago"}
        )
        self.assertEqual(event["end"]["dateTime"], "2026-12-04T14:30:00-06:00")
        self.assertEqual(event["attendees"], [])
        outgoing = []
        for payload in self.payloads[start:]:
            part = re.fullmatch(r"\(([1-9][0-9]*)/([1-9][0-9]*)\) (.*)", payload["text"])
            if part:
                outgoing.append((int(part[1]), int(part[2]), part[3]))
        self.assertEqual([(index, total) for index, total, _ in outgoing], [(1, 2), (2, 2)])
        # Verified printable receipt SMS is literal ASCII, unlike the reversible
        # escaped review envelope. Decode no JSON: the actual handset body
        # must retain the title's ordinary quotation marks and exact parts.
        receipt_text = "".join(part for _, _, part in outgoing)
        self.assertIn('"Radio practice"', receipt_text)
        self.assertNotIn(r'\"Radio practice\"', receipt_text)
        self.assertTrue(all(fits_trial_sms(payload["text"]) for payload in self.payloads[start:]))
        self.assertIn("Confirmed in Google Calendar", receipt_text)
        self.assertIn("Fri, Dec 4, 2026 at 2:00 PM CST to 2:30 PM CST", receipt_text)
        self.assertNotIn("Thu,", receipt_text)
        self.deliver(start)
        for payload in self.payloads[start:]:
            self.assertEqual(self.store.task(payload["tag"])["state"], "delivered")
        self.assertEqual(self.static("disconnect"), ("204 No Content", ""))
