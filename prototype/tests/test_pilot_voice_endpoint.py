import threading
import time
import unittest
from unittest.mock import patch

import test_pilot_voice_analysis as fixtures
from imperium.pilot.voice_endpoint import EndpointPolicy


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.policy = EndpointPolicy()
        self.check_number = 0

    def check(self, cursor, silence, patience=1100, explicit=False, extra=0):
        self.check_number += 1
        return self.policy.check(f"{self.check_number:024x}", cursor, silence, patience, explicit, extra)

    def test_unfinished_phrase_gets_bounded_extra_patience(self):
        self.policy.observe("I was thinking", 16000)
        self.policy.observe("I was thinking", 32000)
        decision = self.check(32000, 1100)
        self.assertFalse(decision["finish"])
        self.assertEqual(decision["required_silence_ms"], 1900)
        self.policy.observe("I was thinking", 44800)
        self.assertTrue(self.check(44800, 1900)["finish"])

    def test_recent_recognition_revision_settles_before_finish(self):
        self.policy.observe("hello there", 16000)
        self.assertEqual(self.check(16000, 1100)["reason"], "recognizer-settling")
        self.policy.observe("hello there", 20000)
        self.assertTrue(self.check(20000, 1350)["finish"])

    def test_explicit_patience_wins_over_phrase_analysis_and_extra_cues(self):
        self.policy.observe("a story about", 16000)
        decision = self.check(16000, 500, 500, True, 200)
        self.assertTrue(decision["finish"])
        self.assertEqual(decision["required_silence_ms"], 500)

    def test_maximum_adaptive_wait_is_three_seconds(self):
        self.policy.observe("a story about", 16000)
        self.policy.observe("a story about", 80000)
        self.assertEqual(self.check(80000, 2999, 2500, False, 200)["required_silence_ms"], 3000)
        self.assertTrue(self.check(80000, 3000, 2500, False, 200)["finish"])

    def test_plain_complete_phrase_does_not_get_semantic_delay(self):
        self.policy.observe("what time is the meeting", 16000)
        self.policy.observe("what time is the meeting", 40000)
        self.assertTrue(self.check(40000, 1100)["finish"])

    def test_empty_recognition_can_finish_without_inventing_words(self):
        self.policy.observe("", 32000)
        self.assertTrue(self.check(32000, 1100)["finish"])
        self.assertEqual(self.policy.text, "")

    def test_duplicate_check_does_not_count_twice(self):
        self.policy.observe("hello", 32000)
        args = ("a" * 24, 32000, 1100, 1100, True, 0)
        first = self.policy.check(*args)
        self.assertEqual(self.policy.check(*args), first)
        self.assertEqual(self.policy.snapshot()["checks"], 1)

    def test_duplicate_after_new_words_cannot_finish_the_new_phrase(self):
        self.policy.observe("hello", 32000)
        args = ("a" * 24, 32000, 1100, 1100, True, 0)
        self.policy.check(*args)
        self.policy.observe("actually friday", 33600)
        self.assertFalse(self.policy.check(*args)["finish"])

    def test_conflicting_duplicate_is_rejected(self):
        self.policy.observe("", 32000)
        self.policy.check("a" * 24, 32000, 1100, 1100, True, 0)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.policy.check("a" * 24, 32000, 1200, 1100, True, 0)

    def test_accepted_pending_cursor_resolves_once_without_a_second_request(self):
        self.policy.observe("hello", 16000)
        check_id = "a" * 24
        args = (check_id, 32000, 1100, 1100, False, 0)
        self.assertIsNone(self.policy.check(*args, received_cursor=32000))
        self.assertIsNone(self.policy.check(*args, received_cursor=32000))
        self.policy.observe("hello", 24000)
        self.assertIsNone(self.policy.poll())
        self.policy.observe("hello", 32000)
        resolved_id, result = self.policy.poll()
        self.assertEqual(resolved_id, check_id)
        self.assertTrue(result["finish"])
        self.assertEqual(self.policy.check(*args), result)
        self.assertEqual(self.policy.snapshot()["checks"], 1)
        self.assertIsNone(self.policy.poll())

    def test_pending_check_cannot_finish_after_new_words_even_with_explicit_patience(self):
        self.policy.observe("keep Thursday", 16000)
        self.assertIsNone(self.policy.check("a" * 24, 32000, 1100, 500, True, 0, received_cursor=32000))
        self.policy.observe("actually Friday", 32000)
        _, result = self.policy.poll()
        self.assertFalse(result["finish"])
        self.assertEqual(result["reason"], "stale-check")

    def test_pending_check_still_honors_unfinished_phrase_and_decoder_settling(self):
        for text, observed, reason in (
            ("tell me about", 16000, "unfinished-phrase"),
            ("hello there", 31200, "recognizer-settling"),
        ):
            with self.subTest(reason=reason):
                policy = EndpointPolicy()
                policy.observe(text, observed)
                self.assertIsNone(policy.check("a" * 24, 32000, 1100, 1100, False, 0, received_cursor=32000))
                policy.observe(text, 32000)
                _, result = policy.poll()
                self.assertFalse(result["finish"])
                self.assertEqual(result["reason"], reason)

    def test_superseded_pending_check_does_not_reopen_on_duplicate(self):
        first = ("a" * 24, 32000, 1100, 1100, False, 0)
        second = ("b" * 24, 33600, 1200, 1100, False, 0)
        self.policy.observe("hello", 16000)
        self.assertIsNone(self.policy.check(*first, received_cursor=33600))
        self.assertIsNone(self.policy.check(*second, received_cursor=33600))
        self.assertFalse(self.policy.check(*first, received_cursor=33600)["finish"])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.policy.check(first[0], 32000, 1050, 1100, False, 0, received_cursor=33600)
        self.policy.observe("hello", 33600)
        self.assertEqual(self.policy.poll()[0], second[0])
        self.assertIsNone(self.policy.poll())

    def test_pending_check_times_out_and_cannot_later_finish(self):
        now = [20.0]
        policy = EndpointPolicy(clock=lambda: now[0])
        policy.observe("hello", 16000)
        args = ("a" * 24, 32000, 1100, 1100, False, 0)
        self.assertIsNone(policy.check(*args, received_cursor=32000))
        now[0] += 0.40
        _, result = policy.poll()
        self.assertFalse(result["finish"])
        self.assertEqual(result["reason"], "recognizer-pending")
        policy.observe("hello", 32000)
        self.assertIsNone(policy.poll())
        self.assertEqual(policy.check(*args), result)

    def test_manual_finish_retires_a_pending_suggestion(self):
        self.policy.observe("hello", 16000)
        args = ("a" * 24, 32000, 1100, 1100, False, 0)
        self.assertIsNone(self.policy.check(*args, received_cursor=32000))
        self.policy.cancel_pending()
        self.policy.observe("hello", 32000)
        self.assertIsNone(self.policy.poll())
        self.assertFalse(self.policy.check(*args)["finish"])

    def test_check_cache_is_bounded_and_falls_back_to_manual_finish(self):
        self.policy.observe("", 32000)
        for _ in range(32):
            self.check(32000, 1100)
        self.assertEqual(self.check(32000, 1100)["reason"], "manual-finish-required")
        self.assertEqual(len(self.policy.receipts), 32)

    def test_invalid_cursors_and_settings_cannot_change_transcript(self):
        self.policy.observe("keep Friday", 16000)
        for args in (
            ("a" * 24, 16001, 500, 1100, False, 0),
            ("a" * 24, 16000, 5000, 1100, False, 0),
            ("a" * 24, 16000, 500, 100, False, 0),
            ("a" * 24, 16000, 500, 1100, 1, 0),
            ("a" * 24, 16000, 500, 1100, False, 400),
        ):
            with self.assertRaises(ValueError):
                self.policy.check(*args)
        self.assertEqual(self.policy.text, "keep Friday")
        self.assertNotIn("text", self.policy.snapshot())

    def test_heuristic_can_delay_complete_preposition_ending_question(self):
        self.policy.observe("what is that for", 16000)
        self.policy.observe("what is that for", 32000)
        self.assertFalse(self.check(32000, 1100)["finish"])  # Preserved limitation, not intent proof.

    def test_subordinate_clause_and_polite_request_get_bounded_hold(self):
        for prefix in (
            "let me know if",
            "check whether",
            "i can go unless",
            "we can wait until",
            "i would go although",
            "could you please",
            "uh would you please",
        ):
            with self.subTest(prefix=prefix):
                policy = EndpointPolicy()
                policy.observe(prefix, 16000)
                policy.observe(prefix, 32000)
                decision = policy.check("a" * 24, 32000, 1100, 1100, False, 0)
                self.assertFalse(decision["finish"])
                self.assertEqual(decision["required_silence_ms"], 1900)
                self.assertEqual(decision["reason"], "unfinished-phrase")
                policy.observe(prefix, 48000)
                self.assertTrue(policy.check("b" * 24, 48000, 1900, 1100, False, 0)["finish"])
                self.assertTrue(policy.check("c" * 24, 48000, 500, 500, True, 0)["finish"])

    def test_finished_polite_request_and_word_discussion_keep_default_latency(self):
        for phrase in ("send me the summary please", "we can talk for a while", "the word is if"):
            with self.subTest(phrase=phrase):
                policy = EndpointPolicy()
                policy.observe(phrase, 16000)
                policy.observe(phrase, 32000)
                decision = policy.check("a" * 24, 32000, 1100, 1100, False, 0)
                self.assertTrue(decision["finish"])
                self.assertEqual(decision["required_silence_ms"], 1100)

    def test_bare_repair_opening_receives_bounded_patience_not_completed_phrase(self):
        for prefix in (
            "I meant",
            "Wait, I meant",
            "No, I meant",
            "Hold on, actually, I meant",
            "Mm-hm, wait, I meant",
            "Make that",
            "Actually, make that",
        ):
            with self.subTest(prefix=prefix):
                policy = EndpointPolicy()
                policy.observe(prefix, 16000)
                policy.observe(prefix, 33600)
                deferred = policy.check("a" * 24, 33600, 1100, 1100, False, 0)
                self.assertFalse(deferred["finish"])
                self.assertEqual(deferred["required_silence_ms"], 1900)
                self.assertEqual(deferred["reason"], "unfinished-phrase")
                explicit = policy.check("b" * 24, 33600, 1100, 1100, True, 0)
                self.assertTrue(explicit["finish"])
                self.assertEqual(explicit["required_silence_ms"], 1100)
                policy.observe(prefix, 46400)
                self.assertTrue(policy.check("c" * 24, 46400, 1900, 1100, False, 0)["finish"])
                self.assertEqual(
                    policy.check("d" * 24, 46400, 1900, 2500, False, 200)["required_silence_ms"], 3000
                )
        for complete in (
            "That is what I meant.",
            "I meant Friday.",
            "No, I meant Friday December 4, 2026, same time.",
            "The phrase is make that.",
            "Wait, I meant it.",
            "Make that Friday.",
        ):
            with self.subTest(complete=complete):
                policy = EndpointPolicy()
                policy.observe(complete, 16000)
                policy.observe(complete, 33600)
                decision = policy.check("a" * 24, 33600, 1100, 1100, False, 0)
                self.assertTrue(decision["finish"])
                self.assertEqual(decision["required_silence_ms"], 1100)

    def test_repair_target_revision_retires_prior_pause_decision(self):
        self.policy.observe("Wait I meant", 16000)
        original = ("a" * 24, 33600, 1100, 1100, False, 0)
        self.policy.observe("Wait I meant", 33600)
        self.assertFalse(self.policy.check(*original)["finish"])
        self.policy.observe("Wait I meant Friday December 4 2026 same time", 48000)
        self.assertEqual(self.policy.check(*original)["reason"], "stale-check")
        self.policy.observe("Wait I meant Friday December 4 2026 same time", 65600)
        finished = self.check(65600, 1100)
        self.assertTrue(finished["finish"])
        self.assertEqual(finished["required_silence_ms"], 1100)

    def test_cursor_behind_changed_text_cannot_finish_even_with_explicit_patience(self):
        self.policy.observe("what time is it", 16000)
        self.policy.observe("what time is it in chicago", 48000)
        stale = self.check(32000, 1100, explicit=True)
        self.assertFalse(stale["finish"])
        self.assertEqual(stale["reason"], "stale-check")
        self.assertTrue(self.check(48000, 1100, explicit=True)["finish"])
        self.assertEqual(self.policy.snapshot()["stale"], 1)


class EndpointTransportTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def end_check(self, ws, **changes):
        value = {
            "type": "mic-end-check",
            "capture": self.capture_id,
            "check": "a" * 24,
            "cursor": 1600,
            "silence_ms": 50,
            "patience_ms": 500,
            "explicit": True,
            "extra_ms": 0,
        }
        self.send(ws, {**value, **changes})

    def test_end_check_only_suggests_and_cannot_submit_or_flush_capture(self):
        with self.lab(None) as (lab, ws):
            self.send(ws, {"type": "mic-start", "auto": True})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.end_check(ws)
            self.assertFalse(self.until(ws, "end-decision")["finish"])
            self.assertEqual(self.store.history("owner"), [])
            self.assertEqual(lab.endpoint_stats["checks"], 1)
            self.send(ws, {"type": "mic-finish"})
            self.until(ws, "reply")

    def test_bare_repair_pauses_same_actual_capture_before_target_and_manual_finish_wins(self):
        prefix = "Wait I meant"
        full = "Wait I meant Friday December 4 2026 same time"

        class RepairRecognizer(fixtures.Recognizer):
            def feed(self, pcm):
                self.frames += 1
                return False, prefix if self.frames <= 12 else full

            def flush(self):
                return prefix if self.frames <= 12 else full

        for finish_early in (False, True):
            with self.subTest(finish_early=finish_early):
                with patch.object(fixtures, "Recognizer", RepairRecognizer), self.lab(None) as (_, ws):
                    self.send(ws, {"type": "mic-start", "auto": False})

                    def frames():
                        # Each synthetic frame advances 100ms of source audio;
                        # preserve the real host's ±1s ingress timing budget.
                        for _ in range(12):
                            self.audio(ws, bytes(3200))
                            time.sleep(0.1)

                    frames()
                    self.assertEqual(self.until(ws, "transcript")["text"], prefix)
                    first = {"cursor": 19200, "silence_ms": 1100, "patience_ms": 1100, "explicit": False}
                    self.end_check(ws, **first)
                    decision = self.until(ws, "end-decision")
                    self.assertFalse(decision["finish"])
                    self.assertEqual(decision["required_silence_ms"], 1900)
                    self.assertEqual(self.store.history("owner"), [])
                    if not finish_early:
                        frames()
                        for _ in range(25):
                            if self.until(ws, "transcript")["text"] == full:
                                break
                        else:
                            self.fail("replacement referent never arrived")
                        self.end_check(ws, **first)
                        self.assertEqual(self.until(ws, "end-decision")["reason"], "stale-check")
                        self.end_check(
                            ws,
                            check="b" * 24,
                            cursor=38400,
                            silence_ms=1100,
                            patience_ms=1100,
                            explicit=False,
                        )
                        completed = self.until(ws, "end-decision")
                        self.assertTrue(completed["finish"])
                        self.assertEqual(completed["required_silence_ms"], 1100)
                    self.send(ws, {"type": "mic-finish"})
                    for _ in range(25):
                        final = self.until(ws, "transcript")
                        if final["final"]:
                            break
                    self.assertTrue(final["final"])
                    self.assertTrue(final["review_required"])
                    self.assertEqual(final["text"], prefix if finish_early else full)
                    self.assertEqual(self.store.history("owner"), [])
                    self.assertEqual(self.fixture_model.calls, [])

    def test_invalid_end_check_keeps_authenticated_text_available(self):
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.end_check(ws, cursor=999999)
            self.assertEqual(self.until(ws, "capture-error")["code"], "capture-endpoint-invalid")
            self.send(ws, {"type": "text", "text": "hello"})
            self.until(ws, "reply")

    def test_end_check_for_received_audio_waits_until_the_decoder_catches_up(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class HeldRecognizer(fixtures.Recognizer):
            def feed(self, pcm):
                entered.set()
                if not release.wait(2):
                    raise RuntimeError("fixture release missing")
                return super().feed(pcm)

        with patch.object(fixtures, "Recognizer", HeldRecognizer), self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            try:
                self.assertTrue(entered.wait(1))
                self.end_check(ws)
                # The cursor is admitted while ASR is still blocked.
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")
                self.assertFalse(any(e["type"] == "end-decision" for e in self.events))
                self.assertEqual(self.store.history("owner"), [])
            finally:
                release.set()
            self.until(ws, "transcript")
            decision = self.until(ws, "end-decision")
            self.assertEqual(decision["check"], "a" * 24)
            self.assertFalse(decision["finish"])
            self.assertEqual(decision["reason"], "stale-check")
            self.send(ws, {"type": "mic-finish"})
            transcript = self.until(ws, "transcript")
            self.assertTrue(transcript["final"])
            self.assertTrue(transcript["review_required"])
            self.assertEqual(self.store.history("owner"), [])

    def test_stale_capture_check_cannot_finish_current_capture(self):
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            self.end_check(ws, capture="f" * 24)
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.assertFalse(any(e["type"] == "end-decision" for e in self.events))

    def test_queued_check_resolves_in_place_for_unchanged_speech(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class HeldTailRecognizer(fixtures.Recognizer):
            def feed(self, pcm):
                if self.frames == 5:
                    entered.set()
                    if not release.wait(2):
                        raise RuntimeError("fixture release missing")
                return super().feed(pcm)

        with patch.object(fixtures, "Recognizer", HeldTailRecognizer), self.lab(None) as (lab, ws):
            now = lab.clock()
            lab.clock = lambda: now
            self.send(ws, {"type": "mic-start", "auto": False})
            for _ in range(6):
                self.audio(ws, bytes(3200))
            try:
                self.assertTrue(entered.wait(1))
                self.end_check(ws, cursor=9600, silence_ms=550)
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")
                self.assertFalse(any(e["type"] == "end-decision" for e in self.events))
            finally:
                release.set()
            decision = self.until(ws, "end-decision")
            self.assertEqual(decision["check"], "a" * 24)
            self.assertTrue(decision["finish"])
            self.assertEqual(lab.endpoint_stats["checks"], 1)
            self.assertEqual(self.store.history("owner"), [])

    def test_status_update_is_bound_to_real_generating_reply_and_is_not_a_tool_receipt(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Reasoner:
            def respond(self, **context):
                entered.set()
                release.wait(4)
                return {"reply": "A fixture answer.", "action": None}, {}

        self.pilot.reasoner, self.pilot.daily_model_calls = Reasoner(), 10
        with self.lab(None) as (lab, ws):
            now = [time.monotonic()]
            lab.clock = lambda: now[0]
            self.send(ws, {"type": "text", "text": "A fixture question", "request": "b" * 24})
            turn = self.until(ws, "turn")
            self.assertTrue(entered.wait(1))
            now[0] += 2.1
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            progress = self.until(ws, "progress")
            self.assertEqual(
                (progress["generation"], progress["request"], progress["stage"]),
                (turn["generation"], "b" * 24, "reply"),
            )
            self.assertNotIn("checking", progress["message"])
            release.set()
            self.until(ws, "reply")
            self.assertEqual(sum(e["type"] == "progress" for e in self.events), 1)

    def test_fixture_grader_checks_more_than_default_history_window(self):
        from ops.probe_voice_turns import verified_fixture_state

        with self.store.db() as db:
            for i in range(20):
                db.execute(
                    "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                    ("owner", f"fixture-{i}", "user", "A fixture question", i),
                )
                db.execute(
                    "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                    ("owner", f"fixture-{i}", "assistant", "A ", i),
                )
        history, messages, tasks, usage = verified_fixture_state(self.store, 20, "owner")
        self.assertEqual((len(history), messages, tasks, usage), (40, 40, 0, 0))

    def test_fixture_grader_rejects_an_unplayed_tail(self):
        from ops.probe_voice_turns import verified_fixture_state

        with self.store.db() as db:
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,?,?,?)",
                ("owner", "fixture", "assistant", "A fixture response with unplayed tail", 0),
            )
        with self.assertRaisesRegex(AssertionError, "heard-prefix-mismatch"):
            verified_fixture_state(self.store, 1, "owner")


if __name__ == "__main__":
    unittest.main()
