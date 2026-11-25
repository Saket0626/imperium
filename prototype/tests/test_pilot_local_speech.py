"""Exact-reply expressive synthesis is independently authorized and disposable."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen
import wave

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store


def wav():
    buffer = BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        clip.writeframes(b"\x01\x01" * 2400)
    return buffer.getvalue()


@contextmanager
def loopback(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()


class PocketTests(unittest.TestCase):
    def test_exact_text_and_reconstructed_wav(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                requests.append(
                    (self.path, parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                )
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(wav())

        with loopback(Handler) as port:
            renderer = PocketSpeech(port)
            text = "Zoë, you're free at noon."
            with wave.open(BytesIO(renderer.render(text, current=lambda: True))) as audio:
                self.assertEqual(audio.getframerate(), 24000)
                self.assertEqual(audio.getnframes(), 2400)
            self.assertEqual(requests, [("/tts", {"text": [text]})])
            with self.assertRaises(LocalSpeechError):
                renderer.render(text, current=lambda: False)
            with self.assertRaises(LocalSpeechError):
                renderer.render("x" * 181, current=lambda: True)
        self.assertEqual(len(requests), 1)

    def test_terminal_framing_and_truncated_stream(self):
        exact = wav()
        placeholder = bytearray(exact)
        struct.pack_into("<I", placeholder, 4, 0xFFFFFFFF)
        struct.pack_into("<I", placeholder, 40, 0xFFFFFFFF)

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            mode = "chunked"

            def log_message(self, *_):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Connection", "close")
                if self.mode.startswith("chunked"):
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    payload = bytes(placeholder if self.mode == "chunked" else placeholder[:100])
                    self.wfile.write(f"{len(payload):x}\r\n".encode() + payload + b"\r\n")
                    if self.mode == "chunked":
                        self.wfile.write(b"0\r\n\r\n")
                else:
                    if self.mode == "content-length-truncated":
                        self.send_header("Content-Length", str(len(exact)))
                    self.end_headers()
                    self.wfile.write(bytes(placeholder) if self.mode == "unframed" else exact[:100])
                self.close_connection = True

        with loopback(Handler) as port:
            renderer = PocketSpeech(port)
            self.assertEqual(b"".join(renderer.stream("Ready.", current=lambda: True)), exact[44:])
            for mode in ("chunked-truncated", "content-length-truncated", "close-truncated", "unframed"):
                Handler.mode = mode
                pcm = bytearray()
                with self.subTest(mode=mode), self.assertRaises(LocalSpeechError):
                    for frame in renderer.stream("Ready.", current=lambda: True):
                        pcm.extend(frame)
                if mode == "unframed":
                    self.assertEqual(pcm, b"")
                else:
                    self.assertGreater(len(pcm), 0)
                # Error path releases both the reader slot and transport.
                self.assertTrue(renderer._reader_slot.acquire(timeout=1))
                renderer._reader_slot.release()


class Reasoner:
    def respond(self, **context):
        return {"reply": "Hello Zoë 🚀. This is the exact reply.", "action": None}, {"total_tokens": 12}


class RecordingSpeech:
    def __init__(self):
        self.calls = []
        self.wait = None
        self.started = threading.Event()

    def render(self, text, *, current):
        self.calls.append(text)
        self.started.set()
        if self.wait is not None:
            if not self.wait.wait(5):
                raise LocalSpeechError("fixture-timeout")
        if not current():
            raise LocalSpeechError("stale")
        return wav()


class SharedSpeechTests(unittest.TestCase):
    def test_authenticated_exact_reply_and_stale_render(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = Pilot(store, reasoner=Reasoner(), sms_adapter=None, daily_model_calls=20, capabilities={})
            self.addCleanup(pilot.close)
            renderer = RecordingSpeech()
            lab = BrowserVoiceLab(pilot, "owner", port=0, speech_renderer=renderer)
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                port = server.socket.getsockname()[1]
                lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as wire:

                        def send(**value):
                            wire.send(json.dumps(value))

                        def receive(expected):
                            value = json.loads(wire.recv(timeout=5))
                            self.assertEqual(value["type"], expected, value)
                            return value

                        send(token=lab.token)
                        ready = receive("ready")
                        speech_key = ready["local_speech_key"]
                        self.assertNotEqual(speech_key, lab.token)
                        self.assertFalse(ready["external_execution"])
                        send(type="text", text="Tell me a short fact about space.", request="1" * 24)
                        receive("turn")
                        spoken = receive("reply")
                        text, generation = spoken["text"], spoken["generation"]

                        def fetch(key, suffix=None):
                            route = suffix or f"?generation={generation}&start=0&end={len(text)}"
                            return urlopen(
                                Request(lab.origin + "/speech" + route, headers={"X-Vance-Speech-Key": key}),
                                timeout=6,
                            )

                        with self.assertRaises(HTTPError) as missing:
                            fetch("wrong")
                        self.assertEqual(missing.exception.code, 403)
                        with self.assertRaises(HTTPError) as invalid:
                            fetch(
                                speech_key, f"?generation={generation}&start=0&end={len(text) + 1}&text=other"
                            )
                        self.assertEqual(invalid.exception.code, 400)
                        self.assertEqual(renderer.calls, [])
                        with fetch(speech_key) as response:
                            self.assertEqual(response.read(), wav())
                            self.assertEqual(response.headers["Cache-Control"], "no-store")
                        self.assertEqual(renderer.calls, [text])
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute("SELECT heard FROM local_voice_turns").fetchone()[0], 0
                            )
                        # A renderer blocked during interruption cannot leak late audio.
                        renderer.wait = threading.Event()
                        renderer.started.clear()
                        outcome = []

                        def old_render():
                            try:
                                with fetch(speech_key) as response:
                                    outcome.append(response.status)
                            except HTTPError as error:
                                outcome.append(error.code)

                        request_thread = threading.Thread(target=old_render)
                        request_thread.start()
                        self.assertTrue(renderer.started.wait(3))
                        send(type="interrupt", generation=generation, heard=0)
                        self.assertEqual(receive("interrupted")["type"], "interrupted")
                        renderer.wait.set()
                        request_thread.join(6)
                        self.assertEqual(outcome, [409])
                        with self.assertRaises(HTTPError) as stale:
                            fetch(speech_key)
                        self.assertEqual(stale.exception.code, 409)
                finally:
                    if renderer.wait is not None:
                        renderer.wait.set()
                    lab.idle.wait(8)
                    server.shutdown()
                    thread.join(5)
                    pilot.close()
