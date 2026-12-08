"""Real authenticated media endpoints share one snapshot of literal aliases."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest import TestCase
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech, STREAM_PROTOCOL
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.pronunciation_aliases import PROTOCOL
from imperium.pilot.store import Store
from test_pilot_local_speech import loopback, wav


class Model:
    reply = "Hello Zoë 🚀. José Luis met Ana."

    def respond(self, **_):
        return {"reply": self.reply, "action": None}, {"total_tokens": 1}


class PronunciationMediaTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "pilot.sqlite3")
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.model = Model()
        self.pilot = Pilot(self.store, reasoner=self.model, sms_adapter=None, daily_model_calls=20)
        self.addCleanup(self.pilot.close)
        self.preferences({"Zoë": "ZOH ee", "José": "ho ZAY", "José Luis": "ho ZAY loo EES"})
        self.calls = []

    def preferences(self, aliases):
        self.store.set_preferences("owner", {"communication": {"voice": {"pronunciations": aliases}}})

    @contextmanager
    def room(self, negotiate=True):
        calls = self.calls

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                calls.append(parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(wav())

        with loopback(Handler) as speech_port:
            lab = BrowserVoiceLab(self.pilot, "owner", port=0, speech_renderer=PocketSpeech(speech_port))
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                port = server.socket.getsockname()[1]
                lab.port, lab.origin = port, f"http://127.0.0.1:{port}"
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as ws:
                        self.ws, self.lab = ws, lab
                        self.send(
                            token=lab.token, **({"pronunciation_protocol": PROTOCOL} if negotiate else {})
                        )
                        ready = self.until("ready")
                        self.assertEqual(ready.get("pronunciation_protocol"), PROTOCOL if negotiate else None)
                        self.key = ready["local_speech_key"]
                        yield
                finally:
                    server.shutdown()
                    worker.join(3)
                    self.assertTrue(lab.idle.wait(3))

    def send(self, **fields):
        self.ws.send(json.dumps(fields))

    def until(self, kind):
        for _ in range(20):
            value = json.loads(self.ws.recv(timeout=4))
            if value["type"] == kind:
                return value
        self.fail("missing frame " + kind)

    def turn(self, text="Tell me about the astronomers.", request="a"):
        self.send(type="text", text=text, request=request * 24)
        self.until("turn")
        return self.until("reply")

    def fetch(self, generation, start, end):
        try:
            with urlopen(
                Request(
                    f"{self.lab.origin}/speech?generation={generation}&start={start}&end={end}",
                    headers={"X-Vance-Speech-Key": self.key},
                ),
                timeout=4,
            ) as response:
                return response.read()
        except HTTPError as error:
            error.close()
            raise

    def stream(self, generation, start, end, error=None):
        with connect(
            self.lab.origin.replace("http://", "ws://") + "/speech-stream", origin=self.lab.origin, proxy=None
        ) as ws:
            ws.send(
                json.dumps(
                    {
                        "type": "render",
                        "protocol": STREAM_PROTOCOL,
                        "key": self.key,
                        "generation": generation,
                        "start": start,
                        "end": end,
                    }
                )
            )
            header = json.loads(ws.recv(timeout=4))
            if error:
                self.assertEqual(header, {"type": "speech-error", "reason": error})
                return
            self.assertEqual((header["type"], header["start"], header["end"]), ("speech-start", start, end))
            data = bytearray()
            while True:
                frame = ws.recv(timeout=4)
                if isinstance(frame, str):
                    self.assertEqual(json.loads(frame)["type"], "speech-end")
                    break
                data.extend(frame[4:])
            self.assertEqual(bytes(data), wav()[44:])

    def test_both_media_paths_use_bound_guides_and_original_receipt_coordinates(self):
        with self.room():
            value = self.turn()
            text, generation = value["text"], value["generation"]
            self.assertEqual(text, self.model.reply)
            self.assertTrue(value["apply_pronunciations"])
            self.assertEqual(
                [text[a["start"] : a["end"]] for a in value["pronunciation_aliases"]], ["Zoë", "José Luis"]
            )
            self.assertFalse(value["pronunciation_conflict"])
            first, second = value["pronunciation_aliases"]

            # A saved preference edit applies only to a subsequent reply.
            self.preferences({"Zoë": "new guide", "José Luis": "different guide"})
            self.assertEqual(self.fetch(generation, 0, len(text)), wav())
            self.assertEqual(self.calls[-1]["text"], ["Hello ZOH ee 🚀. ho ZAY loo EES met Ana."])
            self.stream(generation, second["start"], second["end"])
            self.assertEqual(self.calls[-1]["text"], ["ho ZAY loo EES"])
            self.assertTrue(self.lab.speech_slot.acquire(timeout=2))
            self.lab.speech_slot.release()
            before = len(self.calls)
            with self.assertRaises(HTTPError) as split:
                self.fetch(generation, first["start"] + 1, len(text))
            self.assertEqual(split.exception.code, 400)
            self.stream(generation, 0, second["end"] - 1, error="invalid-range")
            self.assertEqual(len(self.calls), before)
            with self.store.read_db() as db:
                self.assertEqual(db.execute("SELECT heard FROM local_voice_turns").fetchone()[0], 0)
            self.send(type="played", generation=generation, heard=len(text), complete=True)
            self.send(type="voice-select", voice_id="fixture", language="en-US")
            self.until("voice-selected")
            with self.store.read_db() as db:
                self.assertEqual(
                    db.execute("SELECT state,heard FROM local_voice_turns").fetchone()[:],
                    ("played", len(text)),
                )
                self.assertEqual(
                    db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()[0], text
                )
            with self.assertRaises(HTTPError) as stale:
                self.fetch(generation, 0, len(text))
            self.assertEqual(stale.exception.code, 409)

            new = self.turn(request="b")
            self.assertEqual(new["pronunciation_aliases"][0]["guide"], "new guide")

    def test_studio_renders_spoken_amounts_from_exact_display_spans(self):
        with self.room():
            value = self.turn("18% tip on $64.51, split 4 ways")
            text, generation = value["text"], value["generation"]
            self.assertEqual(self.fetch(generation, 0, len(text)), wav())
            self.assertIn("seventy six dollars and twelve cents", self.calls[-1]["text"][0])
            share = value["pronunciation_aliases"][-1]
            self.assertEqual(text[share["start"]:share["end"]], "$19.03")
            self.stream(generation, share["start"], share["end"])
            self.assertEqual(self.calls[-1]["text"], ["nineteen dollars and three cents"])

    def test_render_bound_conflict_no_match_and_exact_control_do_not_invent_audio(self):
        self.preferences({"Zoë": "a" * 160})
        self.model.reply = "Look at " + "x " * 65 + "Zoë."
        with self.room():
            value = self.turn()
            generation, text = value["generation"], value["text"]
            with self.assertRaises(HTTPError) as oversized:
                self.fetch(generation, 0, len(text))
            self.assertEqual(oversized.exception.code, 400)
            self.stream(generation, 0, len(text), error="invalid-range")
            self.assertEqual(self.calls, [])
            alias = value["pronunciation_aliases"][0]
            self.assertEqual(self.fetch(generation, alias["start"], alias["end"]), wav())
            self.assertEqual(self.calls[-1]["text"], ["a" * 160])

            self.preferences({"Zoë": "first", "ZOË": "second"})
            self.model.reply = "Zoë arrived."
            conflict = self.turn(request="b")
            self.assertTrue(conflict["pronunciation_conflict"])
            self.assertEqual(conflict["pronunciation_aliases"], [])
            self.assertEqual(self.fetch(conflict["generation"], 0, len(conflict["text"])), wav())
            self.assertEqual(self.calls[-1]["text"], [conflict["text"]])

            self.model.reply = "The telescope is blue."
            unmatched = self.turn(request="c")
            self.assertFalse(unmatched["pronunciation_conflict"])
            self.assertEqual(unmatched["pronunciation_aliases"], [])
            control = self.turn("Voice pronunciation set Zoë as ZOH ee", request="d")
            self.assertFalse(control["apply_pronunciations"])
            self.assertIn("zoë", control["text"].casefold())
            self.assertEqual(control["pronunciation_aliases"], [])
            self.assertEqual(self.fetch(control["generation"], 0, len(control["text"])), wav())
            self.assertEqual(self.calls[-1]["text"], [control["text"]])

    def test_legacy_browser_does_not_negotiate_alias_media(self):
        with self.room(negotiate=False):
            reply = self.turn()
            self.assertTrue(reply["apply_pronunciations"])
            self.assertNotIn("pronunciation_aliases", reply)
            self.assertEqual(self.fetch(reply["generation"], 0, len(reply["text"])), wav())
            self.assertEqual(self.calls[-1]["text"], [reply["text"]])

    def test_acknowledgement_cannot_split_active_alias_and_interruption_retires_plan(self):
        session = LocalVoiceSession(self.pilot, "owner")
        self.addCleanup(session.close)
        session.browser_pronunciations = True
        text = "Tell me about the astronomers."
        reply = session.generate(text, *session.begin(text))
        alias = reply["pronunciation_aliases"][0]
        with self.assertRaises(ValueError):
            session.acknowledge(reply["generation"], alias["start"] + 1)
        self.assertTrue(session.acknowledge(reply["generation"], alias["start"]))
        session.interrupt()
        self.assertEqual(session.reply_aliases, ())
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()[0],
                reply["text"][: alias["start"]],
            )
