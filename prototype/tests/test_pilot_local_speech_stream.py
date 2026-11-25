"""Media-only, exact-range browser speech streaming authorization and fencing."""

from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
from unittest import TestCase
from urllib.parse import parse_qs

from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech, STREAM_PROTOCOL
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from test_pilot_local_speech import Reasoner, loopback, wav


class StreamingSpeechTests(TestCase):
    def test_exact_frames_zero_heard_stale_scope_and_interrupt(self):
        calls = []
        blocked = threading.Event()
        release = threading.Event()
        should_block = threading.Event()
        should_truncate = threading.Event()
        audio = wav()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                calls.append(parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                # Deliberately split a signed 16-bit sample across reads.
                self.wfile.write(audio[:47])
                self.wfile.flush()
                if should_truncate.is_set():
                    return
                if should_block.is_set():
                    blocked.set()
                    release.wait(8)
                try:
                    self.wfile.write(audio[47:])
                except OSError:
                    pass

        with TemporaryDirectory() as folder, loopback(Handler) as speech_port:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = Pilot(store, reasoner=Reasoner(), sms_adapter=None, daily_model_calls=20, capabilities={})
            lab = BrowserVoiceLab(pilot, "owner", port=0, speech_renderer=PocketSpeech(speech_port))
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                port = server.socket.getsockname()[1]
                lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:

                    def wire(path, origin=None):
                        return connect(
                            f"ws://127.0.0.1:{port}/{path}", origin=origin or lab.origin, proxy=None
                        )

                    with self.assertRaises(InvalidStatus):
                        wire("speech-stream", "http://example.invalid")
                    with wire("session") as browser:

                        def receive(expected):
                            frame = json.loads(browser.recv(timeout=5))
                            self.assertEqual(frame["type"], expected, frame)
                            return frame

                        def turn(request):
                            browser.send(
                                json.dumps(
                                    {"type": "text", "text": "Tell me something.", "request": request * 24}
                                )
                            )
                            receive("turn")
                            frame = receive("reply")
                            return frame["text"], frame["generation"]

                        browser.send(json.dumps({"token": lab.token}))
                        ready = receive("ready")
                        self.assertEqual(ready["local_speech_stream"], STREAM_PROTOCOL)
                        text, generation = turn("1")
                        exact = {
                            "type": "render",
                            "protocol": STREAM_PROTOCOL,
                            "key": ready["local_speech_key"],
                            "generation": generation,
                            "start": 0,
                            "end": len(text),
                        }

                        for tampered in (
                            {**exact, "key": "wrong"},
                            {**exact, "text": "not the selected text"},
                            {**exact, "end": 181},
                            {**exact, "generation": True},
                        ):
                            with wire("speech-stream") as media:
                                media.send(json.dumps(tampered))
                                with self.assertRaises(ConnectionClosed) as error:
                                    media.recv(timeout=3)
                                self.assertEqual(error.exception.rcvd.code, 1008)
                        self.assertEqual(calls, [])

                        with wire("speech-stream") as media:
                            subset = {**exact, "start": 6, "end": 12}
                            media.send(json.dumps(subset))
                            header = json.loads(media.recv(timeout=3))
                            self.assertEqual(header["type"], "speech-start")
                            self.assertEqual(
                                (header["start"], header["end"], header["sample_rate"], header["format"]),
                                (6, 12, 24000, "pcm16le"),
                            )
                            pcm, sequence = bytearray(), 0
                            while True:
                                frame = media.recv(timeout=3)
                                if isinstance(frame, str):
                                    self.assertEqual(
                                        json.loads(frame),
                                        {"type": "speech-end", "frames": sequence, "samples": 2400},
                                    )
                                    break
                                self.assertEqual(struct.unpack("!I", frame[:4])[0], sequence)
                                self.assertLessEqual(len(frame), 4100)
                                self.assertEqual((len(frame) - 4) % 2, 0)
                                pcm.extend(frame[4:])
                                sequence += 1
                            self.assertEqual(bytes(pcm), audio[44:])
                        self.assertEqual(calls, [{"text": [text[6:12]]}])
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute("SELECT heard FROM local_voice_turns").fetchone()[0], 0
                            )

                        should_truncate.set()
                        with wire("speech-stream") as media:
                            media.send(json.dumps(exact))
                            self.assertEqual(json.loads(media.recv(timeout=3))["type"], "speech-start")
                            self.assertIsInstance(media.recv(timeout=3), bytes)
                            self.assertEqual(
                                json.loads(media.recv(timeout=3)),
                                {"type": "speech-error", "reason": "unavailable"},
                            )
                        should_truncate.clear()
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute("SELECT heard FROM local_voice_turns").fetchone()[0], 0
                            )

                        # An active, blocked renderer must relinquish its slot
                        # on interruption without waiting on sidecar completion.
                        should_block.set()
                        with wire("speech-stream") as media:
                            media.send(json.dumps(exact))
                            self.assertEqual(json.loads(media.recv(timeout=3))["type"], "speech-start")
                            self.assertTrue(blocked.wait(3))
                            first = media.recv(timeout=3)
                            self.assertIsInstance(first, bytes)
                            browser.send(
                                json.dumps({"type": "interrupt", "generation": generation, "heard": 0})
                            )
                            receive("interrupted")
                            stale = json.loads(media.recv(timeout=2))
                            self.assertEqual(stale, {"type": "speech-error", "reason": "stale"})
                        self.assertTrue(lab.speech_slot.acquire(timeout=2))
                        lab.speech_slot.release()
                        release.set()
                        should_block.clear()
                        with wire("speech-stream") as media:
                            media.send(json.dumps(exact))
                            self.assertEqual(
                                json.loads(media.recv(timeout=3)), {"type": "speech-error", "reason": "stale"}
                            )

                        _, new_generation = turn("2")
                        scope = lab.session.context_generation()
                        # PCM has been produced but might still be in the
                        # browser's playback queue. Keep its media socket
                        # alive and context-fenced beyond the terminal marker.
                        with wire("speech-stream") as media:
                            media.send(json.dumps({**exact, "generation": new_generation}))
                            self.assertEqual(json.loads(media.recv(timeout=3))["type"], "speech-start")
                            while True:
                                frame = media.recv(timeout=3)
                                if isinstance(frame, str):
                                    self.assertEqual(json.loads(frame)["type"], "speech-end")
                                    break
                            self.assertEqual(
                                store.receive("owner", "context-change-fixture", "Company on habitat"),
                                "accepted",
                            )
                            self.assertNotEqual(lab.session.context_generation(), scope)
                            self.assertEqual(
                                json.loads(media.recv(timeout=2)), {"type": "speech-error", "reason": "stale"}
                            )
                        with wire("speech-stream") as media:
                            media.send(json.dumps({**exact, "generation": new_generation}))
                            self.assertEqual(
                                json.loads(media.recv(timeout=3)), {"type": "speech-error", "reason": "stale"}
                            )
                        self.assertEqual(len(calls), 4)
                finally:
                    release.set()
                    lab.idle.wait(5)
                    server.shutdown()
                    thread.join(3)
                    pilot.close()
