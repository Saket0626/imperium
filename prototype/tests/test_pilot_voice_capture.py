"""Media sequence/tail faults through the real authenticated voice WebSocket."""

from dataclasses import replace
import json
import secrets
import threading
import unittest
from unittest.mock import patch

from imperium.pilot.audio import TurnBinding
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.voice_capture import CaptureError, CaptureStream, packet
import test_pilot_voice_analysis as fixtures


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.binding = TurnBinding("session", "unverified-input", "turn", 1)
        self.capture = "a" * 24
        self.stream = CaptureStream(self.capture, self.binding, "pcm16", clock=lambda: self.now)

    def test_pcm_tail_preserved_with_exact_positions_and_capture_times(self):
        first = self.stream.offer(packet(self.capture, 0, 0, b"\x01\0" * 1600))[0]
        self.now += 0.11
        self.assertEqual(self.stream.offer(packet(self.capture, 1, 1600, b"\x02\0" * 73, final=True)), [])
        last = self.stream.finish(self.capture)[0]
        self.assertEqual((first.start_sample, last.start_sample, last.samples), (0, 1600, 73))
        self.assertAlmostEqual(last.captured_at, first.captured_at + 0.1)
        self.assertEqual(last.pcm, b"\x02\0" * 73)
        self.assertEqual(self.stream.snapshot()["output_samples"], 1673)
        self.assertEqual(self.stream.snapshot()["buffered_bytes"], 0)

    def test_mulaw_boundary_flush_has_exact_double_sample_count(self):
        phone = CaptureStream(self.capture, self.binding, "mulaw8", clock=lambda: self.now)
        frames = []
        for i in range(5):
            self.now += 0.02
            frames += phone.offer(packet(self.capture, i, i * 160, b"\xff" * 160))
        frames += phone.finish(self.capture)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].pcm, bytes(3200))
        self.assertEqual((phone.source_samples, phone.output_samples), (800, 1600))

    def test_duplicate_drops_without_changing_source_clock(self):
        value = packet(self.capture, 0, 0, bytes(3200))
        self.stream.offer(value)
        self.assertEqual(self.stream.offer(value), [])
        self.now += 0.1
        self.assertEqual(len(self.stream.offer(packet(self.capture, 1, 1600, bytes(3200)))), 1)
        self.assertEqual(self.stream.snapshot()["duplicates"], 1)
        self.assertEqual(self.stream.source_samples, 3200)

    def test_conflicting_duplicate_gap_or_reordering_retire_capture(self):
        for mode in ("conflict", "gap", "position"):
            stream = CaptureStream(self.capture, self.binding, "pcm16", clock=lambda: self.now)
            stream.offer(packet(self.capture, 0, 0, bytes(3200)))
            value = (
                packet(self.capture, 0, 0, b"\x01\0" * 1600)
                if mode == "conflict"
                else packet(self.capture, 2 if mode == "gap" else 1, 3200, bytes(3200))
            )
            with self.subTest(mode=mode), self.assertRaises(CaptureError):
                stream.offer(value)
            self.assertEqual(stream.snapshot()["state"], "failed")
            self.assertEqual(stream.finish(self.capture), [])
            self.assertEqual(stream.offer(packet(self.capture, 1, 1600, bytes(3200))), [])

    def test_old_capture_and_old_finish_cannot_enter_new_capture(self):
        self.assertEqual(self.stream.offer(packet("b" * 24, 0, 0, bytes(3200))), [])
        self.assertEqual(self.stream.finish("b" * 24), [])
        self.assertEqual(len(self.stream.offer(packet(self.capture, 0, 0, bytes(3200)))), 1)
        self.assertEqual(self.stream.snapshot()["stale"], 2)

    def test_cancel_discards_unplayed_tail_and_rejects_more_audio(self):
        self.stream.offer(packet(self.capture, 0, 0, bytes(100), final=True))
        self.stream.stop()
        self.assertEqual(self.stream.snapshot()["buffered_bytes"], 0)
        self.assertEqual(self.stream.finish(self.capture), [])
        self.assertEqual(self.stream.offer(packet(self.capture, 1, 50, bytes(3200))), [])

    def test_stale_or_fast_media_budget_is_bounded(self):
        self.stream.offer(packet(self.capture, 0, 0, bytes(3200)))
        self.now += 1.2
        with self.assertRaisesRegex(CaptureError, "budget-or-stale"):
            self.stream.offer(packet(self.capture, 1, 1600, bytes(3200)))
        stream = CaptureStream(self.capture, self.binding, "pcm16", clock=lambda: 1000.0)
        with self.assertRaisesRegex(CaptureError, "budget-or-stale"):
            for i in range(20):
                stream.offer(packet(self.capture, i, i * 1600, bytes(3200)))

    def test_header_and_packet_shape_bounds_do_not_retain_audio(self):
        for raw in (
            b"bad",
            packet(self.capture, 0, 0, b"\0"),
            packet(self.capture, 0, 0, bytes(3202)),
            packet(self.capture, 0, 0, bytes(100)),
        ):
            with self.subTest(size=len(raw)):
                stream = CaptureStream(self.capture, self.binding, "pcm16", clock=lambda: self.now)
                with self.assertRaises(CaptureError):
                    stream.offer(raw)
                self.assertEqual(stream.snapshot()["buffered_bytes"], 0)
                self.assertNotIn("pcm", stream.snapshot())

    def test_receipt_cache_bounded_and_final_packet_is_terminal(self):
        for i in range(40):
            self.now += 0.1
            self.stream.offer(packet(self.capture, i, i * 1600, bytes(3200), final=i == 39))
        self.assertEqual(len(self.stream.receipts), 32)
        with self.assertRaisesRegex(CaptureError, "media-gap"):
            self.stream.offer(packet(self.capture, 40, 64000, bytes(3200)))

    def test_binding_is_preserved_without_claiming_speaker_identity(self):
        frame = self.stream.offer(packet(self.capture, 0, 0, bytes(3200)))[0]
        self.assertEqual(frame.binding, self.binding)
        self.assertNotEqual(frame.binding, replace(self.binding, generation=2))


class StreamingCaptureTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def final_transcript(self, ws):
        for _ in range(15):
            value = self.until(ws, "transcript")
            if value["final"]:
                return value
        self.fail("capture never finalized")

    def test_drycrew_voice_requires_explicit_submission_even_with_auto_requested(self):
        self.assertEqual(self.store.receive("owner", "crew", "Company on drycrew"), "accepted")
        self.assertEqual(self.store.receive("owner", "online", "Company online"), "accepted")
        with patch.object(fixtures.Recognizer, "text", "Company offline"), self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "mic-finish"})
            reviewed = self.final_transcript(ws)
            self.assertEqual(reviewed["text"], "Company offline")
            self.assertTrue(reviewed.get("review_required"))
            self.send(ws, {"type": "voice-select", "voice_id": "fixture-voice", "language": "en-US"})
            self.until(ws, "voice-selected")
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT link FROM company_state").fetchone()[0], "online")
                self.assertEqual(db.execute("SELECT count(*) FROM local_voice_turns").fetchone()[0], 0)
            approval = {"type": "text", "text": reviewed["text"], "review": reviewed["capture"]}
            self.send(ws, {**approval, "request": "a" * 24})
            self.assertIn("offline", self.until(ws, "reply")["text"])
            self.send(ws, {**approval, "request": "a" * 24})
            self.send(ws, {**approval, "request": "b" * 24})
            error = self.until(ws, "error")
            self.assertEqual((error["request"], error["code"]), ("b" * 24, "voice-transcript-stale"))
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM local_voice_turns").fetchone()[0], 1)

    def test_finished_room_transcript_cannot_change_the_new_context(self):
        for text in ("Company offline", "Company offline."):
            with self.subTest(text=text), patch.object(fixtures.Recognizer, "text", "Company offline"):
                prefix = secrets.token_hex(8)
                self.assertEqual(
                    self.store.receive("owner", prefix + "dry", "Company on drycrew"), "accepted"
                )
                with self.lab(None) as (_, ws):
                    self.send(ws, {"type": "mic-start", "auto": True})
                    self.audio(ws, bytes(3200))
                    self.until(ws, "transcript")
                    self.send(ws, {"type": "mic-finish"})
                    review = self.final_transcript(ws)
                    self.assertTrue(review["review_required"])
                    for tag, command in (("habitat", "Company on habitat"), ("online", "Company online")):
                        self.assertEqual(self.store.receive("owner", prefix + tag, command), "accepted")
                    self.send(
                        ws, {"type": "text", "text": text, "request": "a" * 24, "review": review["capture"]}
                    )
                    error = self.until(ws, "error")
                    self.assertEqual((error["request"], error["code"]), ("a" * 24, "voice-transcript-stale"))
                    with self.store.db() as db:
                        self.assertEqual(
                            tuple(db.execute("SELECT context,link FROM company_state").fetchone()),
                            ("habitat", "online"),
                        )
                        self.assertEqual(
                            db.execute(
                                "SELECT count(*) FROM messages WHERE event_id LIKE 'local-voice:%' AND role='user' AND content=?",
                                (text,),
                            ).fetchone()[0],
                            0,
                        )
                    self.send(ws, {"type": "text", "text": "Company status"})
                    self.assertIn("online", self.until(ws, "reply")["text"])

    def test_review_keeps_its_capture_context_until_the_journal_write(self):
        self.assertEqual(self.store.receive("owner", "room", "Company on drycrew"), "accepted")
        begin = LocalVoiceSession.begin

        def switch_context(session, text, **intake):
            self.assertEqual(self.store.receive("owner", "next", "Company on habitat"), "accepted")
            return begin(session, text, **intake)

        with patch.object(fixtures.Recognizer, "text", "Company offline"), self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "mic-finish"})
            review = self.final_transcript(ws)
            with patch.object(LocalVoiceSession, "begin", switch_context):
                self.send(
                    ws,
                    {
                        "type": "text",
                        "text": "Company offline.",
                        "request": "a" * 24,
                        "review": review["capture"],
                    },
                )
                self.assertEqual(self.until(ws, "error")["code"], "voice-context-changed")
            with self.store.db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM local_voice_turns").fetchone()[0], 0)

    def test_priority_muted_session_refuses_direct_capture_but_keeps_text(self):
        self.assertEqual(self.store.receive("owner", "crew", "Company on drycrew"), "accepted")
        self.assertEqual(self.store.receive("owner", "mute", "Priority mute"), "accepted")
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.assertEqual(self.until(ws, "capture-error")["code"], "capture-priority-muted")
            self.send(ws, {"type": "text", "text": "Company status"})
            self.assertIn("paused", self.until(ws, "reply")["text"])

    def test_tail_and_manual_review_do_not_run_or_remember_unreviewed_audio(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            ws.send(packet(self.capture_id, 1, 1600, bytes(146), final=True))
            self.send(ws, {"type": "mic-finish"})
            self.assertEqual(self.final_transcript(ws)["text"], "hello")
            self.assertEqual(lab.capture_stats["output_samples"], 1673)
            self.assertEqual(self.store.history("owner"), [])
            self.send(ws, {"type": "text", "text": "hi"})
            self.assertEqual(self.until(ws, "reply")["type"], "reply")

    def test_stale_packet_and_finish_drop_across_capture_restart(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            old = self.capture_id
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "mic-cancel", "capture": old})
            self.send(ws, {"type": "mic-start", "auto": True})
            ws.send(packet(old, 1, 1600, bytes(3200)))
            self.send(ws, {"type": "mic-finish", "capture": old})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.send(ws, {"type": "mic-finish"})
            self.until(ws, "reply")
            self.assertEqual(lab.capture_stats["stale"], 1)
            self.assertEqual(lab.capture_stats["source_samples"], 1600)
            self.assertEqual(len([e for e in self.events if e["type"] == "turn"]), 1)

    def test_gap_and_conflicting_duplicate_keep_text_fallback(self):
        for mode in ("gap", "conflict"):
            with self.subTest(mode=mode), self.lab(None) as (lab, ws):
                before = self.store.history("owner")
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.until(ws, "transcript")
                bad = (
                    packet(self.capture_id, 2, 3200, bytes(3200))
                    if mode == "gap"
                    else packet(self.capture_id, 0, 0, b"\x01\0" * 1600)
                )
                ws.send(bad)
                error = self.until(ws, "capture-error")
                self.assertIn(error["code"], {"capture-media-gap", "capture-conflicting-duplicate"})
                self.assertEqual(self.store.history("owner"), before)
                self.send(ws, {"type": "text", "text": "hello"})
                self.assertEqual(self.until(ws, "reply")["type"], "reply")

    def test_duplicate_start_and_packet_are_idempotent(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            same = packet(self.capture_id, 0, 0, bytes(3200))
            ws.send(same)
            self.until(ws, "transcript")
            ws.send(
                json.dumps({"type": "mic-start", "auto": True, "capture": self.capture_id, "format": "pcm16"})
            )
            ws.send(same)
            ws.send(packet(self.capture_id, 1, 1600, bytes(3200)))
            self.send(ws, {"type": "mic-finish"})
            self.until(ws, "reply")
            self.assertEqual(lab.capture_stats["duplicates"], 1)
            self.assertEqual(lab.capture_stats["source_samples"], 3200)

    def test_mulaw_packets_decode_and_flush_in_actual_streaming_path(self):
        with self.lab(None) as (lab, ws):
            capture = secrets.token_hex(12)
            ws.send(json.dumps({"type": "mic-start", "auto": False, "capture": capture, "format": "mulaw8"}))
            for i in range(5):
                ws.send(packet(capture, i, i * 160, b"\xff" * 160))
            ws.send(packet(capture, 5, 800, b"\xff" * 40, final=True))
            ws.send(json.dumps({"type": "mic-finish", "capture": capture}))
            self.assertEqual(self.final_transcript(ws)["text"], "hello")
            self.assertEqual(
                (lab.capture_stats["source_samples"], lab.capture_stats["output_samples"]), (840, 1680)
            )
            self.assertEqual(self.store.history("owner"), [])

    def test_media_failure_does_not_cancel_existing_proposal(self):
        class Reasoner:
            def respond(self, **context):
                return {
                    "reply": "Done.",
                    "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
                }, {}

        self.pilot.reasoner = Reasoner()
        self.pilot.daily_model_calls = 5
        self.pilot.capabilities["calendar.create"] = {
            "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
        }
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "Draft a meeting"})
            reply = self.until(ws, "reply")
            action = reply["action_id"]
            self.assertEqual(self.store.task(action)["state"], "proposed")
            self.send(ws, {"type": "mic-start", "auto": True})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            ws.send(packet(self.capture_id, 3, 4800, bytes(3200)))
            self.until(ws, "capture-error")
            self.assertEqual(self.store.task(action)["state"], "proposed")
            self.assertEqual(self.store.task(action)["args"]["arguments"], {"summary": "Thursday"})

    def test_audio_correction_fences_old_generation_and_requires_fresh_review(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Reasoner:
            def respond(self, **context):
                text = context["history"][-1]["content"]
                if "Thursday" in text:
                    entered.set()
                    release.wait(3)
                return {
                    "reply": "Done.",
                    "action": {"name": "calendar.create", "arguments": {"summary": text}},
                }, {}

        self.pilot.reasoner = Reasoner()
        self.pilot.daily_model_calls = 5
        self.pilot.capabilities["calendar.create"] = {
            "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
        }
        with patch.object(fixtures.Recognizer, "text", "Create Thursday"), self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.audio(ws, bytes(3200))
            self.send(ws, {"type": "mic-finish"})
            old = self.until(ws, "turn")
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "interrupt", "generation": old["generation"], "heard": 0})
            self.until(ws, "interrupted")
            with patch.object(fixtures.Recognizer, "text", "Actually Friday"):
                self.send(ws, {"type": "mic-start", "auto": True})
                self.audio(ws, bytes(3200))
                self.send(ws, {"type": "mic-finish"})
                self.until(ws, "waiting")
                release.set()
                reply = self.until(ws, "reply")
            task = self.store.task(reply["action_id"])
            self.assertEqual(task["state"], "proposed")
            self.assertEqual(task["args"]["arguments"], {"summary": "Actually Friday"})
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 1
                )

    def test_overlong_final_transcript_is_rejected_without_truncation_or_work(self):
        with patch.object(fixtures.Recognizer, "flush", lambda _: "x" * 2001), self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.audio(ws, bytes(3200))
            self.send(ws, {"type": "mic-finish"})
            self.assertEqual(self.until(ws, "capture-error")["code"], "capture-transcript-bounds")
            self.assertEqual(self.store.history("owner"), [])
            self.send(ws, {"type": "text", "text": "hello"})
            self.until(ws, "reply")

    def test_cancel_before_client_receives_turn_ack_fences_model_proposal(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Reasoner:
            def respond(self, **context):
                entered.set()
                release.wait(3)
                return {
                    "reply": "Done.",
                    "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
                }, {}

        self.pilot.reasoner = Reasoner()
        self.pilot.daily_model_calls = 5
        self.pilot.capabilities["calendar.create"] = {
            "parameters": {"properties": {"summary": {"type": "string"}}, "required": ["summary"]}
        }
        with self.lab(None) as (lab, ws):
            request = "a" * 24
            self.send(ws, {"type": "text", "text": "Create Thursday", "request": request})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "cancel-reply", "request": request})
            self.until(ws, "interrupted")
            release.set()
            # A factual control proves recovery without invoking this deliberately
            # action-producing fixture reasoner for a new, unrelated greeting.
            self.send(ws, {"type": "text", "text": "12 + 5", "request": "b" * 24})
            self.assertEqual(self.until(ws, "reply")["request"], "b" * 24)
            with self.store.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                )

    def test_cancel_queued_replacement_does_not_run_or_replay_it(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        calls = []

        class Reasoner:
            def respond(self, **context):
                calls.append(context["history"][-1]["content"])
                entered.set()
                release.wait(3)
                return {"reply": "A fixture answer.", "action": None}, {}

        self.pilot.reasoner = Reasoner()
        self.pilot.daily_model_calls = 5
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "text", "text": "First question", "request": "a" * 24})
            self.assertTrue(entered.wait(2))
            self.send(ws, {"type": "text", "text": "Replacement question", "request": "b" * 24})
            self.until(ws, "waiting")
            self.send(ws, {"type": "cancel-reply", "request": "b" * 24})
            self.send(ws, {"type": "voice-select", "voice_id": "local-fixture", "language": "en-US"})
            self.until(ws, "voice-selected")  # Cancellation reached ingress before model release.
            release.set()
            self.send(ws, {"type": "text", "text": "12 + 5", "request": "c" * 24})
            self.until(ws, "reply")
            self.assertEqual(calls, ["First question"])


if __name__ == "__main__":
    unittest.main()
