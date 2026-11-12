"""Session ownership around a renderer double. No say process, playback, or real clip."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.speech_output import SpeechClip, SpeechError
from imperium.speech_session import SpeechSession, SpeechSessionFault


def _clip():
    return SpeechClip(data=b"synthetic", mime_type="audio/wav", voice="Samantha")


class SpeechSessionTests(unittest.TestCase):
    def test_cancel_during_render_discards_the_clip_and_does_not_claim_exit(self):
        started = threading.Event()
        release = threading.Event()
        seen = {}

        def renderer(text, cancel_event):
            seen["text"] = text
            seen["event"] = cancel_event
            started.set()
            self.assertTrue(release.wait(2))
            return _clip()

        session = SpeechSession(renderer)
        box = {}

        def run():
            try:
                box["clip"] = session.generate("Synthetic speech.")
            except Exception as error:
                box["error"] = error

        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        self.assertEqual(session.status(), {"state": "rendering"})
        report = session.cancel()
        self.assertEqual(report, {"cancel": "requested", "state": "cancelling"})
        self.assertEqual(session.status(), {"state": "cancelling"})
        self.assertTrue(seen["event"].is_set())
        release.set()
        worker.join(2)
        self.assertIsInstance(box["error"], SpeechSessionFault)
        self.assertEqual(box["error"].reason, "cancelled")
        self.assertNotIn("clip", box)
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertEqual(session.status(), {"state": "idle"})
        idle = session.cancel()
        self.assertEqual(idle, {"cancel": "requested", "state": "idle"})
        self.assertEqual(seen["text"], "Synthetic speech.")
        successor = session.generate("Next line.")
        self.assertEqual(successor.voice, "Samantha")
        self.assertEqual(session.status(), {"state": "idle"})

    def test_cancel_during_render_discards_renderer_errors(self):
        for failure in (SpeechError("timeout"), RuntimeError("secret-backend")):
            with self.subTest(failure=type(failure).__name__):
                started = threading.Event()
                release = threading.Event()

                def renderer(text, cancel_event, failure=failure):
                    started.set()
                    self.assertTrue(release.wait(2))
                    raise failure

                session = SpeechSession(renderer)
                box = {}

                def run():
                    try:
                        box["clip"] = session.generate("Synthetic speech.")
                    except Exception as error:
                        box["error"] = error

                worker = threading.Thread(target=run)
                worker.start()
                self.addCleanup(worker.join, 2)
                self.addCleanup(release.set)
                self.assertTrue(started.wait(2))
                session.cancel()
                release.set()
                worker.join(2)
                self.assertIsInstance(box["error"], SpeechSessionFault)
                self.assertEqual(str(box["error"]), "cancelled")
                self.assertNotIn("secret-backend", str(box["error"]))
                self.assertNotIn("timeout", str(box["error"]))
                self.assertNotIn("clip", box)
                self.assertEqual(session.status(), {"state": "idle"})

    def test_a_second_generate_is_busy_and_starts_only_after_the_first_exits(self):
        started = threading.Event()
        release = threading.Event()
        log = []

        def renderer(text, cancel_event):
            log.append(("enter", text))
            if text == "first":
                started.set()
                self.assertTrue(release.wait(2))
            log.append(("exit", text))
            return _clip()

        session = SpeechSession(renderer)
        box = {}

        def run():
            box["clip"] = session.generate("first")

        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        with self.assertRaises(SpeechSessionFault) as busy:
            session.generate("second")
        self.assertEqual(str(busy.exception), "busy")
        self.assertEqual(log, [("enter", "first")])
        self.assertEqual(session.status(), {"state": "rendering"})
        release.set()
        worker.join(2)
        self.assertEqual(log, [("enter", "first"), ("exit", "first")])
        self.assertIs(box["clip"].__class__, SpeechClip)
        session.generate("second")
        self.assertEqual(log, [
            ("enter", "first"), ("exit", "first"), ("enter", "second"), ("exit", "second"),
        ])

    def test_renderer_exception_clears_ownership_and_current_speech_errors_remain(self):
        calls = {"render": None}

        def renderer(text, cancel_event):
            return calls["render"](text, cancel_event)

        def explode(text, cancel_event):
            raise RuntimeError("secret-backend")

        calls["render"] = explode
        session = SpeechSession(renderer)
        with self.assertRaises(SpeechSessionFault) as unavailable:
            session.generate("Synthetic speech.")
        self.assertEqual(str(unavailable.exception), "unavailable")
        self.assertNotIn("secret-backend", str(unavailable.exception))
        self.assertEqual(session.status(), {"state": "idle"})

        def speak(text, cancel_event):
            return _clip()

        calls["render"] = speak
        self.assertEqual(session.generate("after failure").data, b"synthetic")

        for reason in ("text", "timeout", "output", "unavailable"):
            def fail(text, cancel_event, reason=reason):
                raise SpeechError(reason)

            calls["render"] = fail
            with self.assertRaises(SpeechError) as preserved:
                session.generate("Synthetic speech.")
            self.assertEqual(str(preserved.exception), reason)
            self.assertEqual(session.status(), {"state": "idle"})

        def cancelled(text, cancel_event):
            raise SpeechError("cancel")

        calls["render"] = cancelled
        with self.assertRaises(SpeechSessionFault) as reported:
            session.generate("Synthetic speech.")
        self.assertEqual(str(reported.exception), "cancelled")
        self.assertEqual(session.status(), {"state": "idle"})
