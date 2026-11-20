"""Carrier-shaped playback events without provider calls or recorded audio."""

from base64 import b64encode
import json
import unittest
from xml.etree import ElementTree as ET

from twilio.request_validator import RequestValidator

from imperium.pilot.twilio_media import MediaError, MediaOffer, PlayedPrefix


ACCOUNT = "AC" + "1" * 32
CALL = "CA" + "2" * 32
STREAM = "MZ" + "3" * 32
URL = "wss://voice.example.test/voice/media"
CONNECTED = json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"})


def event(number, kind, data, *, stream=STREAM):
    return json.dumps({"event": kind, "sequenceNumber": str(number), "streamSid": stream, kind: data})


def start(ticket, *, call=CALL):
    return event(
        1,
        "start",
        {
            "accountSid": ACCOUNT,
            "callSid": call,
            "streamSid": STREAM,
            "tracks": ["inbound"],
            "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
            "customParameters": {"vance-ticket": ticket},
        },
    )


def media(sequence, chunk, timestamp, mulaw=b"\xff" * 160):
    return event(
        sequence,
        "media",
        {
            "track": "inbound",
            "chunk": str(chunk),
            "timestamp": str(timestamp),
            "payload": b64encode(mulaw).decode(),
        },
    )


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.allowed = True
        self.sent = []
        self.validator = RequestValidator("synthetic-voice-secret")
        self.offer = MediaOffer(
            URL,
            ACCOUNT,
            CALL,
            clock=lambda: self.now,
            validate=self.validator.validate,
            authorized=lambda: self.allowed,
        )
        self.signature = self.validator.compute_signature(URL, {})
        param = ET.fromstring(self.offer.twiml()).find("Connect/Stream/Parameter")
        self.ticket = param.attrib["value"]

    def open(self, *, start_stream=True, send=None):
        stream = self.offer.open("/voice/media", self.signature, send or self.sent.append)
        self.assertIsNone(stream.receive(CONNECTED))
        if start_stream:
            self.assertIsNone(stream.receive(start(self.ticket)))
        return stream

    def test_upgrade_and_start_are_both_scoped_and_offer_claim_is_single_use(self):
        for path, signature in (("/voice/media?other=1", self.signature), ("/voice/media", "invalid")):
            with self.assertRaisesRegex(MediaError, "media-upgrade-refused"):
                self.offer.open(path, signature, self.sent.append)
        wrong = self.open(start_stream=False)
        with self.assertRaisesRegex(MediaError, "media-start-refused"):
            wrong.receive(start(self.ticket, call="CA" + "4" * 32))
        self.assertTrue(wrong.closed)
        other = self.open(start_stream=False)
        self.open()
        with self.assertRaisesRegex(MediaError, "media-start-refused"):
            other.receive(start(self.ticket))
        with self.assertRaisesRegex(MediaError, "media-offer-unavailable"):
            self.offer.twiml()

    def test_offer_expires_before_late_start(self):
        stream = self.open(start_stream=False)
        self.now += 30
        with self.assertRaisesRegex(MediaError, "media-start-refused"):
            stream.receive(start(self.ticket))

    def test_inbound_pcm_without_silent_gap_repair(self):
        stream = self.open()
        first = stream.receive(media(2, 1, 36))
        second = stream.receive(media(3, 2, 56))
        self.assertEqual((first.start_sample, first.samples, first.pcm), (0, 318, bytes(636)))
        self.assertEqual((second.start_sample, second.samples, second.pcm), (318, 320, bytes(640)))
        with self.assertRaisesRegex(MediaError, "media-audio-gap"):
            stream.receive(media(4, 3, 96))
        self.assertTrue(stream.closed)

    def test_out_of_order_marks_only_release_contiguous_played_prefix(self):
        stream = self.open()
        self.assertTrue(stream.play(0, 4, b"\xfe" * 160))
        self.assertTrue(stream.play(0, 9, b"\xfe" * 160))
        first, second = [json.loads(message)["mark"] for message in self.sent[1::2]]
        self.assertIsNone(stream.receive(event(2, "mark", second)))
        self.assertEqual(stream.receive(event(3, "mark", first)), PlayedPrefix(0, 9))
        self.assertIsNone(stream.receive(event(4, "mark", first)))

    def test_clear_retires_old_marks_and_blocks_late_generation_audio(self):
        stream = self.open()
        first_audio, second_audio, new_audio = b"a" * 100, b"b" * 100, b"c" * 100
        self.assertTrue(stream.play(0, 4, first_audio))
        first = json.loads(self.sent[-1])["mark"]
        self.assertEqual(stream.receive(event(2, "mark", first)), PlayedPrefix(0, 4))
        self.assertTrue(stream.play(0, 12, second_audio))
        second = json.loads(self.sent[-1])["mark"]
        self.assertEqual(stream.interrupt(), 1)
        self.assertEqual(json.loads(self.sent[-1]), {"event": "clear", "streamSid": STREAM})
        self.assertFalse(stream.play(0, 20, b"x" * 100))
        self.assertTrue(stream.play(1, 3, new_audio))
        new = json.loads(self.sent[-1])["mark"]
        self.assertIsNone(stream.receive(event(3, "mark", second)))
        self.assertEqual(stream.receive(event(4, "mark", new)), PlayedPrefix(1, 3))

    def test_outbound_budget_is_released_only_after_provider_event(self):
        stream = self.open()
        self.assertTrue(stream.play(0, 5, b"\xff" * 8000))
        self.assertFalse(stream.play(0, 9, b"\xff"))
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(
            stream.receive(event(2, "mark", json.loads(self.sent[-1])["mark"])), PlayedPrefix(0, 5)
        )
        self.assertTrue(stream.play(0, 9, b"\xff"))

    def test_closed_and_revoked_calls_lose_pending_media(self):
        stream = self.open()
        self.assertTrue(stream.play(0, 3, b"x" * 160))
        pending = json.loads(self.sent[-1])["mark"]
        self.allowed = False
        with self.assertRaisesRegex(MediaError, "media-session-unavailable"):
            stream.receive(event(2, "mark", pending))
        self.assertTrue(stream.closed)
        self.allowed = True
        with self.assertRaisesRegex(MediaError, "media-session-unavailable"):
            stream.play(0, 4, b"x" * 160)

    def test_failed_mark_send_retires_the_stream(self):
        def sink(message):
            self.sent.append(message)
            if len(self.sent) == 2:
                raise OSError("fixture transport failed")

        stream = self.open(send=sink)
        with self.assertRaisesRegex(MediaError, "media-transport-failed"):
            stream.play(0, 4, b"x" * 160)
        self.assertTrue(stream.closed)
        self.assertEqual([json.loads(row)["event"] for row in self.sent], ["media", "mark"])
