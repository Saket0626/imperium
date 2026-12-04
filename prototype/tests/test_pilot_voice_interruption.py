import unittest
import time
import json
import secrets
import threading
from unittest.mock import Mock, patch

import test_pilot_voice_analysis as fixtures
import test_pilot_revisions as revisions
from copy import deepcopy

from imperium.pilot.voice_interruption import InterruptionGate, opening_comparison, words


class RecognitionGateTests(unittest.TestCase):
    def test_clock_format_does_not_hide_a_different_opening(self):
        for first, second, decision in (
            ("with the three fifteen", "Was that 315?", "opening-disagreement"),
            ("did you say 3:45", "is that three forty-five", "opening-disagreement"),
            ("was that three fifteen", "Was that 3:15?", "equivalent-clock-format"),
            ("ten thirty", "1030", "equivalent-clock-format"),
            ("with the three fifteen", "Was that 3:30?", "other-disagreement"),
            ("three fifteen p m", "315 a m", "other-disagreement"),
            ("was that three fifteen", "was that 3:30?", "clock-disagreement"),
            ("did you say 3:15 a.m.", "did you say three fifteen pm", "clock-disagreement"),
            ("was that three fifteen pm", "was that 3:15 PM?", "other-disagreement"),
            ("was that three fifteen pm", "was that 3:15?", "other-disagreement"),
            ("please go check room three fifteen", "did you want room 315", "other-disagreement"),
        ):
            with self.subTest(first=first, second=second):
                self.assertEqual(opening_comparison(words(first), words(second))[0], decision)
                self.assertEqual(opening_comparison(words(second), words(first))[0], decision)

    def test_quiet_recognized_request_needs_no_energy_threshold(self):
        self.assertEqual(InterruptionGate().offer("could you stay")["basis"], "local-recognition")

    def test_backchannel_and_filler_variations_do_not_confirm(self):
        for text in ("", "mm", "mmm", "mm him", "mm-hm", "uh huh", "um uh"):
            with self.subTest(text=text):
                self.assertIsNone(InterruptionGate().offer(text, final=True))

    def test_backchannel_waits_when_a_partial_guesses_one_word(self):
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("mm how"))
        self.assertIsNone(gate.offer("um uh how"))
        self.assertIsNone(gate.offer("mmm", final=True))
        self.assertFalse(gate.confirmed)

    def test_mixed_hum_with_weak_extra_words_does_not_clear_on_segment_or_flush(self):
        gate = InterruptionGate()
        mixed = {"playback_filtered": True, "playback_mixed": True}
        scores = (0.615473, 0.615473, 0.807834)
        self.assertIsNone(gate.offer("and then", **mixed))
        self.assertIsNone(gate.offer("mm hum", **mixed))
        self.assertIsNone(gate.offer("and then hum", word_confidences=scores, **mixed))
        self.assertIsNone(gate.offer("and then hum", final=True, word_confidences=scores, **mixed))
        self.assertFalse(gate.confirmed)
        self.assertIsNotNone(gate.offer("um could you stay", word_confidences=(0.9, 0.8, 0.77, 0.9), **mixed))
        self.assertIsNotNone(InterruptionGate().offer("um wait", word_confidences=(0.85, 0.73), **mixed))

    def test_split_nasal_backchannel_without_word_scores_holds_playback(self):
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("M M"))
        self.assertIsNone(gate.offer("M M", final=True, playback_filtered=True, playback_mixed=True))
        self.assertFalse(gate.confirmed)
        self.assertIsNotNone(gate.offer("M M actually Friday", final=True))
        self.assertIsNotNone(InterruptionGate().offer("M M", final=True, word_confidences=(0.98, 0.97)))

    def test_mixed_nasal_acknowledgment_does_not_clear_on_a_revised_lone_word(self):
        mixed = {"playback_filtered": True, "playback_mixed": True}
        for partial, final, expected in (
            ("mmm have", "mmm Ohio", False),
            ("mmm Friday", "mmm Friday", True),
            ("mmm have", "mmm wait", True),
        ):
            with self.subTest(final=final):
                gate = InterruptionGate()
                self.assertIsNone(gate.offer("mmm", **mixed))
                self.assertIsNone(gate.offer(partial, **mixed))
                decision = gate.offer(final, final=True, word_confidences=(0.96, 0.93), **mixed)
                self.assertEqual(decision is not None, expected)

    def test_a_final_distinct_mixed_tail_requests_a_repeat_after_echo(self):
        context = {
            "reply": "We can talk for a while or leave a little quiet.",
            "playback_filtered": True,
            "playback_mixed": True,
        }
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("for", **context))
        self.assertTrue(gate.contaminated)
        self.assertIsNone(gate.offer("for a short conversation", **context))
        self.assertEqual(
            gate.offer("for a short conversation", final=True, **context),
            {"review_required": True, "basis": "local-recognition"},
        )

        for text, mixed in (
            ("for a short conversation", False),
            ("for a while conversation", True),
            ("for a short short", True),
            ("for a while or leave a little quiet", True),
        ):
            with self.subTest(text=text, mixed=mixed):
                gate = InterruptionGate()
                context["playback_mixed"] = mixed
                self.assertIsNone(gate.offer("for", **context))
                self.assertIsNone(gate.offer(text, final=True, **context))

    def test_stable_mixed_speech_after_one_echo_word_can_request_a_repeat(self):
        reply = "We can talk for a while or leave a little quiet. You can stop whenever you like."
        for partial, final, mixed, expected in (
            ("you only got a lot for a second", "you only got a lot for a second", True, True),
            ("you heard someone talking outside", "you heard someone talking outside today", True, False),
            ("you only got it", "you only got it", True, False),
            ("you only got a lot for a second", "you only got a lot for a second", False, False),
            ("you can stop whenever you liked", "you can stop whenever you liked", True, False),
        ):
            with self.subTest(partial=partial, final=final, mixed=mixed):
                gate = InterruptionGate()
                context = {"reply": reply, "playback_filtered": True, "playback_mixed": mixed}
                self.assertIsNone(gate.offer("you", **context))
                self.assertIsNone(gate.offer(partial, **context))
                decision = gate.offer(final, final=True, **context)
                self.assertEqual(
                    decision, {"review_required": True, "basis": "local-recognition"} if expected else None
                )

    def test_hesitation_does_not_hide_a_clear_control_or_resolved_words(self):
        self.assertIsNotNone(InterruptionGate().offer("um wait"))
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("mm could"))
        self.assertIsNotNone(gate.offer("mm could you stay"))
        self.assertIsNotNone(InterruptionGate().offer("um Friday", final=True))

    def test_one_word_pause_is_immediate_but_not_authority(self):
        self.assertEqual(InterruptionGate().offer("Wait.")["review_required"], False)

    def test_echo_including_a_control_word_does_not_confirm(self):
        self.assertIsNone(InterruptionGate().offer("wait", reply="Please wait a second."))

    def test_echo_segment_alignment_and_partial_last_word(self):
        gate = InterruptionGate()
        ref = "We can talk for a while or leave a little quiet. You can stop whenever you like."
        for text in ("we can", "we can talk for a while or leave a little quieter", "you can stop when"):
            self.assertIsNone(gate.offer(text, reply=ref))
        self.assertIsNone(gate.offer("you can stop whenever you like", final=True, reply=ref))
        self.assertFalse(gate.contaminated)

    def test_a_changed_date_is_not_discarded_as_an_echo_substitution(self):
        gate = InterruptionGate()
        reference = "we can move it to thursday"
        self.assertIsNone(gate.offer("we can move it to friday", reply=reference))
        self.assertTrue(
            gate.offer("we can move it to friday", final=True, reply=reference)["review_required"]
        )

    def test_transient_last_word_in_ordinary_reply_echo_does_not_confirm(self):
        reference = "I'm still working on it. I don't have a verified result yet."
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("i don't have a very", reply=reference))
        self.assertIsNone(gate.offer("i don't have a verified result yet", final=True, reply=reference))
        self.assertFalse(gate.contaminated)

    def test_confirmed_new_words_and_explicit_stop_escape_ordinary_echo(self):
        reference = "I don't have a verified result yet."
        for text in ("i don't have a very long", "i don't have a wait"):
            with self.subTest(text=text):
                gate = InterruptionGate()
                self.assertIsNone(gate.offer("i don't have a very", reply=reference))
                self.assertTrue(gate.offer(text, reply=reference)["review_required"])

    def test_actual_recognizer_preserves_bounds_for_host_rejection_and_short_tails(self):
        from imperium.pilot.local_voice import OfflineRecognizer

        decoder = Mock()
        decoder.AcceptWaveform.return_value = False
        decoder.PartialResult.return_value = json.dumps({"partial": "x" * 2001})
        decoder.FinalResult.return_value = json.dumps({"text": "x" * 2001})
        with patch("vosk.KaldiRecognizer", return_value=decoder):
            recognizer = OfflineRecognizer(object())
            self.assertEqual(len(recognizer.feed(bytes(2))[1]), 2001)
            self.assertEqual(len(recognizer.flush()), 2001)

    def test_mixed_echo_and_new_words_require_review_without_stripping(self):
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("we can", reply="we can talk"))
        self.assertTrue(gate.offer("we can actually friday", reply="we can talk")["review_required"])

    def test_work_update_is_an_echo_reference_and_does_not_mask_a_correction(self):
        gate = InterruptionGate()
        update = "I'm still working on it. I don't have a verified result yet."
        self.assertIsNone(
            gate.offer("still working on it", reply="Your review is ready.", work_update=update)
        )
        self.assertTrue(gate.offer("wait actually friday", work_update=update)["review_required"])
        fresh = InterruptionGate()
        self.assertIsNone(fresh.offer("still working on it", final=True, work_update=update))
        self.assertFalse(fresh.offer("wait", work_update=update)["review_required"])
        partial = "i don't have a very"
        recovering = InterruptionGate()
        self.assertIsNone(recovering.offer(partial, work_update=update))
        self.assertIsNone(
            recovering.offer("i don't have a verified result yet", final=True, work_update=update)
        )
        self.assertFalse(recovering.contaminated)
        changed = InterruptionGate()
        self.assertIsNone(changed.offer(partial, work_update=update))
        self.assertTrue(
            changed.offer("i don't have a very long time", final=True, work_update=update)["review_required"]
        )
        self.assertTrue(
            InterruptionGate().offer("still working on it stop", work_update=update)["review_required"]
            is False
        )

    def test_single_unknown_word_waits_and_confirmation_is_single_use(self):
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("the"))
        self.assertIsNotNone(gate.offer("is a"))
        self.assertIsNone(gate.offer("another phrase"))

    def test_partial_subtraction_can_distort_one_word_without_creating_a_caller_turn(self):
        reference = "We can talk for a while."
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("we get", reply=reference, playback_filtered=True))
        self.assertIsNone(gate.offer("we get talked", reply=reference, playback_filtered=True))
        self.assertFalse(gate.contaminated)
        self.assertIsNone(gate.offer("we get talk", reply=reference, playback_filtered=True))
        self.assertTrue(gate.contaminated)
        self.assertIsNone(gate.offer("we get talk for a wheel", reply=reference, playback_filtered=True))
        self.assertIsNone(
            gate.offer("we get talk for a wheel", reply=reference, playback_filtered=True, final=True)
        )
        self.assertTrue(gate.offer("wait", reply=reference, playback_filtered=True)["review_required"])
        gate = InterruptionGate()
        self.assertIsNone(
            gate.offer("we get talk for a while", reply=reference, playback_filtered=True, final=True)
        )
        independent = InterruptionGate()
        self.assertIsNone(independent.offer("we need", reply=reference, playback_filtered=True))
        self.assertIsNone(independent.offer("we need lunch", reply=reference, playback_filtered=True))
        self.assertFalse(
            independent.offer("we need lunch", reply=reference, playback_filtered=True, final=True)[
                "review_required"
            ]
        )
        self.assertFalse(
            InterruptionGate().offer("wait", reply=reference, playback_filtered=True)["review_required"]
        )
        self.assertIsNotNone(InterruptionGate().offer("we get", reply=reference))

    def test_filtered_echo_can_reanchor_after_two_wrong_partial_words(self):
        reference = "We can talk for a while, or leave a little quiet."
        gate = InterruptionGate()
        for partial in ("we get", "we get our", "we get our current"):
            self.assertIsNone(gate.offer(partial, reply=reference, playback_filtered=True))
            self.assertFalse(gate.contaminated)
        self.assertIsNone(gate.offer("we get talk for a", reply=reference, playback_filtered=True))
        self.assertTrue(gate.contaminated)
        self.assertIsNone(
            gate.offer("we get talk for a while", reply=reference, playback_filtered=True, final=True)
        )

    def test_filtered_partial_can_confirm_on_divergent_words_or_a_control(self):
        reference = "We can talk for a while."
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("we need lunch", reply=reference, playback_filtered=True))
        self.assertFalse(
            gate.offer("we need lunch before noon", reply=reference, playback_filtered=True)[
                "review_required"
            ]
        )
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("we need lunch", reply=reference, playback_filtered=True))
        self.assertFalse(gate.offer("wait", reply=reference, playback_filtered=True)["review_required"])

    def test_bounds_and_untrusted_strings_cannot_grant_permissions(self):
        for text in (None, "x" * 2001, "a\x00b"):
            with self.assertRaisesRegex(ValueError, "text-bounds"):
                InterruptionGate().offer(text)
        self.assertEqual(set(InterruptionGate().offer("send money now")), {"review_required", "basis"})

    def test_short_partial_after_mixed_echo_waits_for_speech_or_a_control(self):
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("and then", playback_filtered=True, playback_mixed=True))
        self.assertIsNone(gate.offer("mm hum", final=True, playback_filtered=True, playback_mixed=True))
        self.assertFalse(gate.confirmed)
        self.assertFalse(gate.offer("wait", playback_filtered=True, playback_mixed=True)["review_required"])
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("move Friday", playback_filtered=True, playback_mixed=True))
        self.assertFalse(
            gate.offer("move Friday", final=True, playback_filtered=True, playback_mixed=True)[
                "review_required"
            ]
        )

    def test_mixed_short_turn_requires_confident_non_filler_word_when_scores_are_available(self):
        context = {"playback_filtered": True, "playback_mixed": True}
        for partial in ("I'll have", "I’ll have"):
            gate = InterruptionGate()
            self.assertIsNone(gate.offer(partial, **context))
            self.assertIsNone(gate.offer("i hat", final=True, word_confidences=(0.38, 0.21), **context))
            self.assertFalse(gate.confirmed)
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("mmm ohio", final=True, word_confidences=(0.96, 0.68), **context))
        self.assertIsNotNone(gate.offer("hold on", final=True, word_confidences=(1.0, 1.0), **context))
        self.assertIsNotNone(
            InterruptionGate().offer("um Friday", final=True, word_confidences=(0.40, 1.0), **context)
        )
        self.assertIsNotNone(
            InterruptionGate().offer("wait", final=True, word_confidences=(0.20,), **context)
        )
        self.assertIsNotNone(InterruptionGate().offer("move Friday", final=True, word_confidences=(0.6, 0.7)))

    def test_mixed_hold_on_waits_for_finalized_words_and_respects_echo(self):
        context = {"playback_filtered": True, "playback_mixed": True}
        gate = InterruptionGate()
        self.assertIsNone(gate.offer("hold on", **context))
        self.assertIsNone(gate.offer("hold on", word_confidences=(1.0, 0.88), **context))
        self.assertIsNotNone(gate.offer("hold on", word_confidences=(1.0, 0.98), **context))
        self.assertIsNone(gate.offer("hold on actually Friday", **context))
        echoed = InterruptionGate()
        self.assertIsNone(
            echoed.offer(
                "hold on", reply="You can hold on to the rail.", word_confidences=(1.0, 1.0), **context
            )
        )
        self.assertIsNone(
            InterruptionGate().offer("hold on tight", reply="Can you hold onto the rail?", **context)
        )

    def test_local_decoder_confidences_align_to_one_result_and_clear_on_next_feed(self):
        from imperium.pilot.local_voice import OfflineRecognizer

        decoder = Mock()
        decoder.AcceptWaveform.return_value = False
        decoder.PartialResult.return_value = json.dumps({"partial": "hold"})
        decoder.FinalResult.side_effect = [
            json.dumps(
                {"text": "hold on", "result": [{"word": "hold", "conf": 0.8}, {"word": "on", "conf": 1}]}
            ),
            json.dumps(
                {"text": "hold on", "result": [{"word": "hold", "conf": 1}, {"word": "up", "conf": 1}]}
            ),
        ]
        with patch("vosk.KaldiRecognizer", return_value=decoder):
            recognizer = OfflineRecognizer(object(), include_word_confidence=True)
            decoder.SetWords.assert_called_once_with(True)
            self.assertEqual(recognizer.flush(), "hold on")
            self.assertEqual(recognizer.word_confidences, (0.8, 1.0))
            self.assertEqual(recognizer.feed(bytes(2)), (False, "hold"))
            self.assertEqual(recognizer.word_confidences, ())
            self.assertEqual(recognizer.flush(), "hold on")
            self.assertEqual(recognizer.word_confidences, ())


class WatchTransportTests(unittest.TestCase):
    setUp = fixtures.VoiceAnalysisTests.setUp
    lab = fixtures.VoiceAnalysisTests.lab
    send = fixtures.VoiceAnalysisTests.send
    audio = fixtures.VoiceAnalysisTests.audio
    until = fixtures.VoiceAnalysisTests.until

    def watch(self, ws, generation=0, auto=False):
        self.send(ws, {"type": "mic-start", "auto": auto, "watch": True, "generation": generation})

    def test_unconfirmed_backchannel_never_enters_history(self):
        with patch.object(fixtures.Recognizer, "text", "mm him"), self.lab(None) as (_, ws):
            self.watch(ws)
            self.audio(ws, bytes(3200))
            self.send(ws, {"type": "mic-finish"})
            self.assertEqual(self.until(ws, "watch-ended")["capture"], self.capture_id)
            self.assertFalse(any(e["type"] == "speech-confirmed" for e in self.events))
            self.assertEqual(self.store.history("owner"), [])

    def test_confirmed_capture_survives_playback_stop_with_original_words(self):
        with patch.object(fixtures.Recognizer, "text", "wait actually friday"), self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "hello"})
            reply = self.until(ws, "reply")
            self.watch(ws, reply["generation"])
            self.audio(ws, bytes(3200))
            confirmed = self.until(ws, "speech-confirmed")
            self.assertFalse(confirmed["review_required"])
            self.send(
                ws,
                {
                    "type": "interrupt",
                    "capture": self.capture_id,
                    "generation": reply["generation"],
                    "heard": 5,
                },
            )
            stopped = self.until(ws, "interrupted")
            self.assertFalse(stopped["external_work_cancelled"])
            self.assertGreater(stopped["generation"], reply["generation"])
            self.send(ws, {"type": "mic-finish"})
            final = self.until(ws, "transcript")
            while not final.get("final"):
                final = self.until(ws, "transcript")
            self.assertEqual(final["text"], "wait actually friday")
            self.assertEqual(self.store.history("owner")[-1]["content"], reply["text"][:5])
            self.assertEqual(lab_tasks(self.store), 0)

    def test_unconfirmed_nonce_cannot_preserve_audio_on_stop(self):
        with self.lab(None) as (_, ws):
            self.watch(ws)
            self.send(ws, {"type": "interrupt", "capture": self.capture_id, "generation": 0, "heard": 0})
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.assertFalse(any(e["type"] == "interrupted" for e in self.events))

    def test_stale_generation_watch_is_rejected_without_processing(self):
        with self.lab(None) as (_, ws):
            self.watch(ws, 999)
            self.until(ws, "watch-ended")
            self.assertEqual(self.store.history("owner"), [])

    def test_stale_new_watch_cannot_abandon_an_active_manual_capture(self):
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "mic-start", "auto": False})
            self.audio(ws, bytes(3200))
            self.until(ws, "transcript")
            current = self.capture_id
            ws.send(
                json.dumps(
                    {
                        "type": "mic-start",
                        "auto": False,
                        "capture": secrets.token_hex(12),
                        "format": "pcm16",
                        "watch": True,
                        "generation": 999,
                    }
                )
            )
            self.until(ws, "watch-ended")
            self.send(ws, {"type": "mic-finish", "capture": current})
            self.assertEqual(self.until(ws, "transcript")["text"], "hello")

    def test_old_watch_cannot_interrupt_newer_typed_turn(self):
        with patch.object(fixtures.Recognizer, "text", "wait"), self.lab(None) as (_, ws):
            self.watch(ws)
            old = self.capture_id
            self.send(ws, {"type": "text", "text": "hello"})
            reply = self.until(ws, "reply")
            self.send(ws, {"type": "interrupt", "capture": old, "generation": 0, "heard": 0})
            self.send(
                ws,
                {
                    "type": "played",
                    "generation": reply["generation"],
                    "heard": len(reply["text"]),
                    "complete": True,
                },
            )
            self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
            self.until(ws, "voice-selected")
            self.assertEqual(self.store.history("owner")[-1]["content"], reply["text"])

    def test_ignored_watch_is_bounded_and_has_no_transcript(self):
        # The complete lab lifetime and paced capture must share one
        # synthetic monotonic clock from construction; do not rebase an
        # already-expiring real-time session after a host scheduling gap.
        now = [time.monotonic()]
        with patch.object(fixtures.Recognizer, "text", "um"), self.lab(None, clock=lambda: now[0]) as (lab, ws):
            self.watch(ws)
            for _ in range(120):
                now[0] += 0.1
                self.audio(ws, bytes(3200))
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")
            self.assertEqual(sum(e["type"] == "watch-ended" for e in self.events), 1)
            self.assertEqual(lab.capture_stats["source_samples"], 192000)
            self.assertFalse(any(e["type"] in {"transcript", "speech-confirmed"} for e in self.events))
            self.assertEqual(self.store.history("owner"), [])
            self.assertEqual(lab_tasks(self.store), 0)

    def test_echo_then_new_words_requires_review_and_cannot_auto_submit(self):
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "hello"})
            reply = self.until(ws, "reply")
            prefix = " ".join(reply["text"].split()[:2])
            mixed = prefix + " actually friday"
            frames = iter([(False, prefix), (False, mixed)])
            with (
                patch.object(fixtures.Recognizer, "feed", lambda _, pcm: next(frames)),
                patch.object(fixtures.Recognizer, "flush", lambda _: mixed),
            ):
                self.watch(ws, reply["generation"], auto=True)
                self.audio(ws, bytes(3200))
                self.audio(ws, bytes(3200))
                confirmed = self.until(ws, "speech-confirmed")
                self.assertTrue(confirmed["review_required"])
                self.send(
                    ws,
                    {
                        "type": "interrupt",
                        "capture": self.capture_id,
                        "generation": reply["generation"],
                        "heard": 5,
                    },
                )
                self.until(ws, "interrupted")
                self.send(ws, {"type": "mic-finish"})
                final = self.until(ws, "transcript")
                self.assertEqual(final["text"], mixed)
                self.assertTrue(final["final"])
                self.send(ws, {"type": "voice-select", "voice_id": "fixture", "language": "en-US"})
                self.until(ws, "voice-selected")
            self.assertEqual(sum(r["role"] == "user" for r in self.store.history("owner")), 1)
            self.assertEqual(lab_tasks(self.store), 0)

    def test_text_only_reply_is_not_used_as_an_echo_reference(self):
        request = "a" * 24
        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "hello", "request": request})
            reply = self.until(ws, "reply")
            generation = reply["generation"]
            prefix = " ".join(reply["text"].split()[:2])
            presentation = {
                "type": "reply-presentation",
                "mode": "text",
                "generation": generation,
                "request": request,
            }
            with patch.object(fixtures.Recognizer, "text", prefix):
                self.send(ws, presentation | {"request": "b" * 24})
                self.watch(ws, generation)
                self.audio(ws, bytes(3200))
                self.send(ws, {"type": "mic-finish"})
                self.until(ws, "watch-ended")
                self.assertFalse(any(e["type"] == "speech-confirmed" for e in self.events))

                self.send(ws, presentation)
                self.send(ws, presentation)
                self.send(ws, {"type": "played", "generation": generation, "heard": 5, "complete": False})
                self.watch(ws, generation)
                self.audio(ws, bytes(3200))
                confirmed = self.until(ws, "speech-confirmed")
                self.assertEqual(confirmed["capture"], self.capture_id)
                self.assertFalse(confirmed["review_required"])
                self.send(
                    ws,
                    {"type": "interrupt", "generation": generation, "heard": 5, "capture": self.capture_id},
                )
                self.until(ws, "interrupted")
            self.assertFalse(any(row["role"] == "assistant" for row in self.store.history("owner")))
            self.assertEqual(lab_tasks(self.store), 0)

    def test_spoken_mode_cannot_be_overwritten_by_a_late_text_declaration(self):
        with self.lab(None) as (_, ws):
            request = "a" * 24
            self.send(ws, {"type": "text", "text": "hello", "request": request})
            reply = self.until(ws, "reply")
            generation = reply["generation"]
            prefix = " ".join(reply["text"].split()[:2])
            presentation = {
                "type": "reply-presentation",
                "mode": "speech",
                "generation": generation,
                "request": request,
            }
            self.send(ws, presentation)
            self.send(ws, presentation | {"mode": "text"})
            with patch.object(fixtures.Recognizer, "text", prefix):
                self.watch(ws, generation)
                self.audio(ws, bytes(3200))
                self.send(ws, {"type": "mic-finish"})
                self.until(ws, "watch-ended")
                self.assertFalse(any(e["type"] == "speech-confirmed" for e in self.events))
            self.assertEqual(lab_tasks(self.store), 0)

    def test_recognized_repair_preserves_task_until_new_turn_then_requires_fresh_review(self):
        model = revisions.Model()
        model.plan["action"] = {"name": "calendar.create", "arguments": deepcopy(revisions.THURSDAY)}
        self.pilot.reasoner = model
        self.pilot.daily_model_calls = 10
        self.pilot.capabilities = revisions.CAPABILITIES
        with (
            patch.object(fixtures.Recognizer, "text", "actually, Friday December 4, same time"),
            self.lab(None) as (_, ws),
        ):
            self.send(
                ws,
                {
                    "type": "text",
                    "text": "Propose Practice on Thursday December 3 at 2 PM America/Chicago; invite sam@example.test and send all updates.",
                },
            )
            original = self.until(ws, "reply")
            old = original["action_id"]
            self.assertEqual(self.store.task(old)["state"], "proposed")
            self.watch(ws, original["generation"], auto=True)
            self.audio(ws, bytes(3200))
            self.until(ws, "speech-confirmed")
            self.send(
                ws,
                {
                    "type": "interrupt",
                    "capture": self.capture_id,
                    "generation": original["generation"],
                    "heard": 5,
                },
            )
            self.until(ws, "interrupted")
            self.assertEqual(self.store.task(old)["state"], "proposed")
            model.plan["action"]["arguments"] = deepcopy(revisions.FRIDAY)
            self.send(ws, {"type": "mic-finish"})
            corrected = self.until(ws, "reply")
            self.assertEqual(self.store.task(old)["state"], "cancelled")
            replacement = self.store.task(corrected["action_id"])
            self.assertNotEqual(replacement["id"], old)
            self.assertEqual(replacement["args"]["arguments"], revisions.FRIDAY)
            self.assertEqual(replacement["state"], "proposed")
            self.assertIsNone(replacement["approved_until"])
            self.assertTrue(replacement["args"]["approval_required"])
            self.assertFalse(self.store.approve("owner", old))
            self.assertIsNone(self.pilot.connector)

    def test_old_reply_reference_cannot_suppress_new_generation_input(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Reasoner:
            def respond(self, **context):
                entered.set()
                release.wait(3)
                return {"reply": "A fixture reply", "action": None}, {}

        with self.lab(None) as (_, ws):
            self.send(ws, {"type": "text", "text": "hello"})
            old = self.until(ws, "reply")
            self.pilot.reasoner, self.pilot.daily_model_calls = Reasoner(), 10
            self.send(ws, {"type": "text", "text": "A new fixture question"})
            turn = self.until(ws, "turn")
            self.assertTrue(entered.wait(2))
            with patch.object(fixtures.Recognizer, "text", " ".join(old["text"].split()[:2])):
                self.watch(ws, turn["generation"])
                self.audio(ws, bytes(3200))
                self.assertEqual(self.until(ws, "speech-confirmed")["generation"], turn["generation"])
            self.send(
                ws,
                {
                    "type": "interrupt",
                    "capture": self.capture_id,
                    "generation": turn["generation"],
                    "heard": 0,
                },
            )
            self.until(ws, "interrupted")
            release.set()


def lab_tasks(store):
    with store.db() as db:
        return db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


if __name__ == "__main__":
    unittest.main()
