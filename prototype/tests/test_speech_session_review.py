"""Cancellation settlement and the bounded traceback."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import traceback
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.speech_output import SpeechClip, SpeechError
from imperium.speech_session import SpeechSession, SpeechSessionFault


def _clip():
    return SpeechClip(data=b"synthetic", mime_type="audio/wav", voice="Samantha")


def _rendered(error):
    return "".join(traceback.format_exception(type(error), error, error.__traceback__))


class SpeechSessionReviewTests(unittest.TestCase):
    def test_cancel_hides_renderer_detail_from_the_traceback_without_erasing_context(self):
        started = threading.Event()
        release = threading.Event()
        calls = {"n": 0}

        def renderer(text, cancel_event):
            calls["n"] += 1
            if calls["n"] == 1:
                started.set()
                release.wait(2)
                raise RuntimeError("synthetic-renderer-detail")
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
        session.cancel()
        release.set()
        worker.join(2)
        error = box["error"]
        self.assertIsInstance(error, SpeechSessionFault)
        self.assertEqual(str(error), "cancelled")
        self.assertTrue(error.__suppress_context__)
        self.assertNotIn("synthetic-renderer-detail", _rendered(error))
        self.assertNotIn("clip", box)
        self.assertEqual(session.status(), {"state": "idle"})
        self.assertEqual(session.generate("Next line.").data, b"synthetic")

    def test_cancel_after_settlement_reports_idle_and_keeps_the_committed_result(self):
        def settle_then_cancel(session):
            original = session._settle
            seen = {}

            def after(epoch, event):
                original(epoch, event)
                seen["report"] = session.cancel()
                with self.assertRaises(SpeechSessionFault) as busy:
                    session.generate("overlap")
                seen["overlap"] = str(busy.exception)

            session._settle = after
            return seen

        session = SpeechSession(lambda text, cancel_event: _clip())
        seen = settle_then_cancel(session)
        clip = session.generate("Synthetic speech.")
        self.assertEqual(clip.data, b"synthetic")
        self.assertEqual(seen["report"], {"cancel": "requested", "state": "idle"})
        self.assertEqual(seen["overlap"], "busy")
        self.assertEqual(session.status(), {"state": "idle"})

        def timeout(text, cancel_event):
            raise SpeechError("timeout")

        session = SpeechSession(timeout)
        seen = settle_then_cancel(session)
        with self.assertRaises(SpeechError) as preserved:
            session.generate("Synthetic speech.")
        self.assertEqual(str(preserved.exception), "timeout")
        self.assertEqual(seen["report"], {"cancel": "requested", "state": "idle"})
        self.assertEqual(seen["overlap"], "busy")
        self.assertEqual(session.status(), {"state": "idle"})

    def test_cancel_while_the_renderer_is_blocked_discards_the_clip(self):
        started = threading.Event()
        release = threading.Event()

        def renderer(text, cancel_event):
            started.set()
            release.wait(2)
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
        report = session.cancel()
        self.assertEqual(report, {"cancel": "requested", "state": "cancelling"})
        release.set()
        worker.join(2)
        self.assertIsInstance(box["error"], SpeechSessionFault)
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertNotIn("clip", box)
        self.assertEqual(session.status(), {"state": "idle"})
