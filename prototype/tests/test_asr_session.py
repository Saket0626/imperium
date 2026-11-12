"""Session ownership around a transcriber double. No whisper, microphone, or file."""

from __future__ import annotations

from pathlib import Path
import sys
import hashlib
import threading
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.asr_session import ASRSession, ASRSessionFault
from imperium.file_asr import TRANSCRIPT_CAP, WEIGHT_SHA256, ASRError, Transcript


HASH = hashlib.sha256(b"wav").hexdigest()


def _transcript(text="Synthetic harbor transcript.", model=WEIGHT_SHA256, digest=None, data=b"wav"):
    return Transcript(text=text, model=model, input_hash=digest or hashlib.sha256(data).hexdigest(), elapsed=0.0)


class ASRSessionTests(unittest.TestCase):
    def test_prepare_binds_one_id_and_replay_or_mismatch_is_stale(self):
        calls = []

        def transcriber(data, cancel_event):
            calls.append((data, cancel_event))
            return _transcript(data=data)

        session = ASRSession(transcriber)
        first = session.prepare()
        second = session.prepare()
        self.assertEqual(first["status"], "asr-prepared")
        self.assertEqual(str(uuid.UUID(second["id"])), second["id"])
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual(second["epoch"], first["epoch"] + 1)
        with self.assertRaises(ASRSessionFault) as stale:
            session.recognize(first["id"], first["epoch"], b"wav")
        self.assertEqual(str(stale.exception), "stale")
        self.assertEqual(calls, [])
        result = session.recognize(second["id"], second["epoch"], b"wav-bytes")
        self.assertEqual(result, {"status": "asr-transcript", "id": second["id"],
                                  "epoch": second["epoch"], "text": "Synthetic harbor transcript.",
                                  "model": WEIGHT_SHA256, "input_hash": hashlib.sha256(b"wav-bytes").hexdigest()})
        self.assertIs(calls[0][0], b"wav-bytes")
        self.assertIsInstance(calls[0][1], threading.Event)
        with self.assertRaises(ASRSessionFault) as replay:
            session.recognize(second["id"], second["epoch"], b"wav-bytes")
        self.assertEqual(str(replay.exception), "stale")
        self.assertEqual(len(calls), 1)
        self.assertFalse(any("Synthetic harbor transcript." in str(value)
                             for value in session.__dict__.values()))
        third = session.prepare()
        for epoch in (True, third["epoch"] + 1):
            with self.assertRaises(ASRSessionFault) as mismatched:
                session.recognize(third["id"], epoch, b"wav")
            self.assertEqual(str(mismatched.exception), "stale")
        self.assertEqual(len(calls), 1)
        followed = session.recognize(third["id"], third["epoch"], b"kept")
        self.assertEqual(followed["epoch"], third["epoch"])
        self.assertEqual(len(calls), 2)

    def test_overlap_is_busy_and_does_not_consume_a_newer_reservation(self):
        started = threading.Event()
        release = threading.Event()
        log = []

        def transcriber(data, cancel_event):
            log.append(("enter", data))
            try:
                if data == b"first":
                    started.set()
                    self.assertTrue(release.wait(2))
                    if cancel_event.is_set():
                        raise ASRError("cancel")
                return _transcript(data=data)
            finally:
                log.append(("exit", data))

        session = ASRSession(transcriber)
        prepared = session.prepare()
        box = {}

        def run():
            try:
                box["result"] = session.recognize(prepared["id"], prepared["epoch"], b"first")
            except Exception as error:
                box["error"] = error

        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        self.assertEqual(session.status(), {"state": "rendering"})
        with self.assertRaises(ASRSessionFault) as busy:
            session.recognize(prepared["id"], prepared["epoch"], b"second")
        self.assertEqual(str(busy.exception), "busy")
        self.assertEqual(log, [("enter", b"first")])
        newer = session.prepare()
        self.assertNotEqual(newer["id"], prepared["id"])
        with self.assertRaises(ASRSessionFault) as still_busy:
            session.recognize(newer["id"], newer["epoch"], b"newer")
        self.assertEqual(str(still_busy.exception), "busy")
        self.assertEqual(log, [("enter", b"first")])
        release.set()
        worker.join(2)
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertNotIn("result", box)
        followed = session.recognize(newer["id"], newer["epoch"], b"newer")
        self.assertEqual(followed["id"], newer["id"])
        self.assertEqual(followed["status"], "asr-transcript")
        self.assertEqual(log, [("enter", b"first"), ("exit", b"first"),
                               ("enter", b"newer"), ("exit", b"newer")])

    def test_cancel_discards_late_success_and_does_not_claim_exit(self):
        started = threading.Event()
        release = threading.Event()

        def transcriber(data, cancel_event):
            started.set()
            self.assertTrue(release.wait(2))
            return _transcript(text="Late synthetic transcript.",data=data)

        session = ASRSession(transcriber)
        prepared = session.prepare()
        box = {}

        def run():
            try:
                box["result"] = session.recognize(prepared["id"], prepared["epoch"], b"wav")
            except Exception as error:
                box["error"] = error

        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        report = session.cancel()
        self.assertEqual(report, {"cancel": "requested", "state": "cancelling"})
        self.assertNotIn("exit", str(report))
        self.assertNotIn("reap", str(report))
        release.set()
        worker.join(2)
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertNotIn("result", box)
        self.assertNotIn("Late synthetic transcript.", str(box["error"]))
        self.assertEqual(session.status(), {"state": "idle"})
        with self.assertRaises(ASRSessionFault) as cleared:
            session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(str(cleared.exception), "stale")
        idle = session.cancel()
        self.assertEqual(idle, {"cancel": "requested", "state": "idle"})

    def test_close_discards_late_work_and_refuses_without_joining(self):
        started = threading.Event()
        release = threading.Event()

        def transcriber(data, cancel_event):
            started.set()
            self.assertTrue(release.wait(2))
            return _transcript(data=data)

        session = ASRSession(transcriber)
        prepared = session.prepare()
        box = {}

        def run():
            try:
                box["result"] = session.recognize(prepared["id"], prepared["epoch"], b"wav")
            except Exception as error:
                box["error"] = error

        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        session.close()
        self.assertTrue(worker.is_alive())
        release.set()
        worker.join(2)
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertNotIn("result", box)
        with self.assertRaises(ASRSessionFault) as closed:
            session.prepare()
        self.assertEqual(str(closed.exception), "unavailable")
        with self.assertRaises(ASRSessionFault) as refused:
            session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(str(refused.exception), "unavailable")

    def test_transcriber_errors_and_invalid_results_publish_no_text(self):
        calls = {"transcriber": None}

        def transcriber(data, cancel_event):
            return calls["transcriber"](data, cancel_event)

        session = ASRSession(transcriber)

        def explode(data, cancel_event):
            raise RuntimeError("secret-path")

        calls["transcriber"] = explode
        prepared = session.prepare()
        with self.assertRaises(ASRSessionFault) as unavailable:
            session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(str(unavailable.exception), "unavailable")
        self.assertNotIn("secret-path", str(unavailable.exception))
        self.assertEqual(session.status(), {"state": "idle"})

        def audio(data, cancel_event):
            raise ASRError("audio")

        calls["transcriber"] = audio
        prepared = session.prepare()
        with self.assertRaises(ASRError) as preserved:
            session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(str(preserved.exception), "audio")

        def cancelled(data, cancel_event):
            raise ASRError("cancel")

        calls["transcriber"] = cancelled
        prepared = session.prepare()
        with self.assertRaises(ASRSessionFault) as reported:
            session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(str(reported.exception), "cancelled")

        started = threading.Event()
        release = threading.Event()

        def late_error(data, cancel_event):
            started.set()
            self.assertTrue(release.wait(2))
            raise ASRError("output")

        calls["transcriber"] = late_error
        prepared = session.prepare()
        box = {}

        def run():
            try:
                box["result"] = session.recognize(prepared["id"], prepared["epoch"], b"wav")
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
        self.assertEqual(str(box["error"]), "cancelled")
        self.assertNotIn("output", str(box["error"]))
        self.assertNotIn("result", box)

        class Child(Transcript):
            pass

        rejects = (
            _transcript(text="   "),
            _transcript(text="kept\x00out"),
            _transcript(text="a" * (TRANSCRIPT_CAP + 1)),
            _transcript(text="é" * (TRANSCRIPT_CAP // 2 + 1)),
            _transcript(text="\ud800"),
            _transcript(digest="ab" * 32),
            _transcript(model="not-the-pinned-weight"),
            _transcript(digest="AB" * 32),
            Child(text="Synthetic harbor transcript.", model=WEIGHT_SHA256, input_hash=HASH, elapsed=0.0),
            {"text": "Synthetic harbor transcript."},
        )
        calls["transcriber"] = lambda data, cancel_event: rejects_box["value"]
        rejects_box = {}
        for value in rejects:
            rejects_box["value"] = value
            prepared = session.prepare()
            with self.assertRaises(ASRSessionFault) as invalid:
                session.recognize(prepared["id"], prepared["epoch"], b"wav")
            self.assertEqual(str(invalid.exception), "unavailable")
            self.assertNotIn("Synthetic harbor transcript.", str(invalid.exception))
        prepared = session.prepare()
        calls["transcriber"] = lambda data, cancel_event: _transcript(text="a" * TRANSCRIPT_CAP)
        bounded = session.recognize(prepared["id"], prepared["epoch"], b"wav")
        self.assertEqual(bounded["text"], "a" * TRANSCRIPT_CAP)
        self.assertEqual(session.status(), {"state": "idle"})
