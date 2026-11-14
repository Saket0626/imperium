from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import hmac
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute
from imperium.speech_output import SpeechClip
from imperium.speech_session import SpeechSession
from imperium.voice_calls import MessagesVoiceHandoff, RenderedVoiceDelivery, VoiceCalls, VoiceEvent, VoiceGrant, VoiceMedia, VoiceRoute, _MessagesVoiceConsent


class VoiceCallTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = temp.name
        self.database = Path(directory).resolve() / "voice.sqlite"
        self.now = datetime.now(timezone.utc)
        self.started = int(self.now.timestamp())
        self.personal = VoiceRoute("personal-line", "owner", "personal")
        self.business = VoiceRoute("business-line", "owner", "work", "firm")
        self.grants = {
            (route.account, route.caller): VoiceGrant(route, "r1", self.now + timedelta(minutes=5))
            for route in (self.personal, self.business)
        }
        self.proved_calls = {(account, caller, "same-call", self.started) for account, caller in self.grants}
        self.events = {}
        self.turns = []

    def worker(self, business_handler=None, deliver=None, media=None, verify=None):
        def authorized(account, caller, call, call_started):
            if (account, caller, call, call_started) in self.proved_calls:
                return self.grants.get((account, caller))
            return None

        def respond(text, current):
            if current():
                return text

        def transport(route, call, sequence, reply, current):
            if not current():
                return False
            self.turns.append((route.profile, call, sequence, reply))
            return True

        self.worker_under_test = VoiceCalls(
            self.database,
            verify=self.events.get if verify is None else verify,
            authorized=authorized,
            handlers={self.personal: respond, self.business: business_handler or respond},
            deliver=(deliver or transport) if media is None else None,
            media=media,
            clock=lambda: self.now,
        )
        return self.worker_under_test

    def send(self, route, kind, sequence, transcript="", call="same-call", started=None):
        key = route.account, route.caller, kind, sequence
        self.events[key] = VoiceEvent(route.account, route.caller, call, kind, sequence,
                                      self.started if started is None else started, transcript)
        return self.worker_under_test.receive(key)

    def test_verified_account_and_caller_pick_only_the_bound_context(self):
        worker = self.worker()
        self.assertEqual(worker.receive(VoiceEvent("business-line", "owner", "same-call", "start", 0, self.started)), "refused")
        self.assertEqual(self.send(self.business, "turn", 1, "before start"), "refused")
        self.assertEqual(self.send(self.business, "start", 0, call="other-call"), "refused")
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.personal, "start", 0), "admitted")
        impostor = replace(self.business, caller="stranger")
        self.assertEqual(self.send(impostor, "turn", 2, "impostor"), "refused")
        self.assertEqual(self.send(impostor, "hangup", 2), "refused")
        self.assertEqual(self.send(self.business, "turn", 1, "work question"), "handled")
        self.assertEqual(self.send(self.personal, "turn", 1, "personal question"), "handled")
        self.assertEqual(self.send(self.business, "turn", 1, "replayed"), "refused")
        self.assertEqual(self.turns, [("work", "same-call", 1, "work question"),
                                      ("personal", "same-call", 1, "personal question")])

    def test_expired_grant_and_early_hangup_block_late_events(self):
        self.worker()
        self.assertEqual(self.send(self.business, "hangup", 4), "closed")
        self.assertEqual(self.send(self.business, "start", 0), "refused")
        self.assertEqual(self.send(self.personal, "start", 0), "admitted")
        self.now += timedelta(minutes=5)
        self.assertEqual(self.send(self.personal, "turn", 1, "expired"), "refused")
        self.assertEqual(self.turns, [])

    def test_hangup_invalidates_in_flight_reply_and_refuses_new_turns(self):
        entered, resume = Event(), Event()
        results, reply = [], []

        def business(text, current):
            entered.set()
            if resume.wait(5) and current():
                reply.append(text)

        self.worker(business)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        thread = Thread(target=lambda: results.append(self.send(self.business, "turn", 1, "reply")))
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.send(self.business, "turn", 2, "parallel"), "busy")
            self.assertEqual(self.send(self.business, "hangup", 3), "closed")
        finally:
            resume.set()
            thread.join(5)
        self.assertEqual(results, ["refused"])
        self.assertEqual(reply, [])
        self.assertEqual(self.send(self.business, "turn", 4, "late"), "refused")
        self.assertEqual(self.send(self.business, "start", 5), "refused")

    def test_context_switch_during_reply_cannot_release_audio(self):
        release = []
        key = self.business.account, self.business.caller
        previous = self.grants[key]

        def business(text, current):
            switched = replace(self.business, business="other-firm")
            self.grants[key] = replace(self.grants[key], route=switched, revision="r2")
            if current():
                release.append(text)
            self.grants[key] = previous

        self.worker(business)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "business reply"), "refused")
        self.assertEqual(release, [])
        self.assertEqual(self.send(self.business, "turn", 2, "still on the line"), "refused")

    def test_restart_refuses_replayed_admission_and_turn(self):
        self.worker()
        self.assertEqual(self.send(self.personal, "start", 0), "admitted")
        self.assertEqual(self.send(self.personal, "turn", 1, "original"), "handled")
        self.worker()
        self.assertEqual(self.send(self.personal, "start", 0), "refused")
        self.assertEqual(self.send(self.personal, "turn", 1, "original"), "refused")
        self.assertEqual(self.send(self.personal, "turn", 2, "new"), "refused")
        self.assertEqual(self.turns, [("personal", "same-call", 1, "original")])
        self.assertNotIn(b"original", self.database.read_bytes())

    def test_second_worker_hangup_blocks_transport_at_delivery(self):
        calls = []

        def deliver(route, call, sequence, reply, current):
            original = self.worker_under_test
            try:
                self.worker()
                self.assertEqual(self.send(route, "hangup", sequence + 1, call=call), "closed")
            finally:
                self.worker_under_test = original
            if current():
                calls.append(reply)
                return True
            return False

        self.worker(deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "in flight"), "refused")
        self.assertEqual(calls, [])

    def test_verified_interrupt_prevents_pending_audio_and_next_turn_works(self):
        submitted = []

        def deliver(route, call, sequence, reply, current):
            if sequence == 1:
                self.assertTrue(current())
                self.assertEqual(self.send(self.personal, "interrupt", 2), "refused")
                self.assertEqual(self.send(route, "interrupt", 2, "unexpected"), "refused")
                self.assertTrue(current())
                self.assertEqual(self.send(route, "interrupt", 2), "interrupted")
                self.assertEqual(self.send(route, "interrupt", 2), "refused")
            if not current():
                return False
            submitted.append(reply)
            return True

        self.worker(deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "discard this reply"), "refused")
        self.assertEqual(submitted, [])
        self.assertEqual(self.send(self.business, "turn", 2, "stale turn"), "refused")
        self.assertEqual(self.send(self.business, "turn", 3, "fresh reply"), "handled")
        self.assertEqual(submitted, ["fresh reply"])

    def test_incomplete_media_adapter_refuses_before_creating_the_journal(self):
        with self.assertRaisesRegex(ValueError, "invalid voice media adapter"):
            self.worker(media=object())
        self.assertFalse(self.database.exists())

    def test_media_interrupt_stops_only_the_exact_call_through_the_submitted_turn(self):
        clip = SpeechClip(b"synthetic-audio", "audio/wav", "Samantha")
        playing = set()
        stopped = []

        def submit(media, audio, current):
            self.assertEqual(audio, clip)
            self.assertTrue(current())
            playing.add(media)
            return True

        def stop(media):
            stopped.append(media)
            scope = media.route, media.call, media.call_started
            playing.difference_update({
                item for item in playing
                if (item.route, item.call, item.call_started) == scope and item.sequence <= media.sequence
            })
            return True

        adapter = RenderedVoiceDelivery(
            sessions={route: SpeechSession(lambda *_args, **_kwargs: clip)
                      for route in (self.personal, self.business)},
            submit=submit, stop_through=stop,
        )
        self.worker(media=adapter)
        for route in (self.personal, self.business):
            self.assertEqual(self.send(route, "start", 0), "admitted")
            self.assertEqual(self.send(route, "turn", 1, "reply"), "handled")
        self.proved_calls.add((self.business.account, self.business.caller, "other-call", self.started))
        self.assertEqual(self.send(self.business, "start", 0, call="other-call"), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "other reply", call="other-call"), "handled")
        self.assertEqual(self.send(self.business, "turn", 2, "newer reply"), "handled")
        self.assertEqual(self.send(self.business, "interrupt", 3), "interrupted")
        self.assertEqual(self.send(self.business, "interrupt", 3), "refused")
        self.assertEqual(stopped, [VoiceMedia(self.business, "same-call", self.started, 2)])
        self.assertEqual(playing, {
            VoiceMedia(self.personal, "same-call", self.started, 1),
            VoiceMedia(self.business, "other-call", self.started, 1),
        })
        self.assertEqual(self.send(self.business, "turn", 4, "fresh reply"), "handled")
        self.assertEqual(len(playing), 3)

    def test_signed_event_for_reused_call_id_requires_new_proof_and_stops_only_new_call(self):
        key = b"synthetic-voice-ingress-fixture"
        stopped = []
        submitted = []

        def sign(event):
            raw = json.dumps(asdict(event)).encode()
            return raw, hmac.digest(key, raw, "sha256")

        def verify(envelope):
            raw, signature = envelope
            if hmac.compare_digest(hmac.digest(key, raw, "sha256"), signature):
                return VoiceEvent(**json.loads(raw))
            return None

        class MediaAdapter:
            def deliver(self, media, reply, current):
                if not current():
                    return False
                submitted.append(media)
                return True

            def stop_through(self, media):
                stopped.append(media)
                return True

        worker = self.worker(media=MediaAdapter(), verify=verify)
        old = VoiceEvent(self.business.account, self.business.caller, "same-call", "start", 0, self.started)
        self.assertEqual(worker.receive(sign(old)), "admitted")
        self.assertEqual(worker.receive(sign(replace(old, kind="turn", sequence=1, transcript="old reply"))),
                         "handled")
        self.assertEqual(worker.receive(sign(replace(old, kind="hangup", sequence=2))), "closed")
        self.assertEqual(stopped, [submitted[0]])

        self.now += timedelta(seconds=2)
        new = replace(old, call_started=self.started + 2)
        self.assertEqual(worker.receive(sign(new)), "refused")
        self.proved_calls.add((new.account, new.caller, new.call, new.call_started))
        self.assertEqual(worker.receive(sign(new)), "admitted")
        self.assertEqual(worker.receive(sign(replace(new, kind="turn", sequence=1, transcript="new reply"))),
                         "handled")

        old_interrupt = replace(old, kind="interrupt", sequence=3)
        new_interrupt = replace(new, kind="interrupt", sequence=3)
        _, old_signature = sign(old_interrupt)
        new_body, _ = sign(new_interrupt)
        self.assertEqual(worker.receive((new_body, old_signature)), "refused")
        self.assertEqual(worker.receive(sign(old_interrupt)), "refused")
        self.assertEqual(worker.receive(sign(replace(old, kind="hangup", sequence=4))), "closed")
        self.assertEqual(stopped, [submitted[0]])
        self.assertEqual(worker.receive(sign(new_interrupt)), "interrupted")
        self.assertEqual(worker.receive(sign(new_interrupt)), "refused")
        self.assertEqual(submitted, [
            VoiceMedia(self.business, old.call, old.call_started, 1),
            VoiceMedia(self.business, new.call, new.call_started, 1),
        ])
        self.assertEqual(stopped, submitted)

    def test_hangup_closes_call_even_when_provider_stop_is_uncertain(self):
        stops = []

        class MediaAdapter:
            def deliver(self, media, reply, current):
                return current()

            def stop_through(self, media):
                stops.append(media)
                raise TimeoutError()

        self.worker(media=MediaAdapter())
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "reply"), "handled")
        self.assertEqual(self.send(self.business, "hangup", 2), "closed-stop-unknown")
        self.assertEqual(self.send(self.business, "turn", 3, "after hangup"), "refused")
        self.assertEqual(self.send(self.business, "hangup", 2), "closed")
        self.assertEqual(stops, [VoiceMedia(self.business, "same-call", self.started, 1)])

    def test_media_interrupt_fences_submission_racing_provider_stop(self):
        stopped = []
        played = []
        test = self

        class MediaAdapter:
            def deliver(self, media, reply, current):
                test.assertTrue(current())
                test.assertEqual(test.send(media.route, "interrupt", 2), "interrupted")
                if media not in stopped:
                    played.append(media)
                    return True
                return False

            def stop_through(self, media):
                stopped.append(media)
                return True

        self.worker(media=MediaAdapter())
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "reply"), "refused")
        self.assertEqual(played, [])
        self.assertEqual(stopped, [VoiceMedia(self.business, "same-call", self.started, 1)])

    def test_completed_stop_does_not_clear_the_target_of_a_newer_submission(self):
        stopped = []
        test = self

        class MediaAdapter:
            def deliver(self, media, reply, current):
                return current()

            def stop_through(self, media):
                stopped.append(media.sequence)
                if media.sequence == 1:
                    test.assertEqual(test.send(test.business, "turn", 3, "later"), "handled")
                return True

        self.worker(media=MediaAdapter())
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "reply"), "handled")
        self.assertEqual(self.send(self.business, "interrupt", 2), "interrupted")
        self.assertEqual(self.send(self.business, "interrupt", 4), "interrupted")
        self.assertEqual(stopped, [1, 3])

    def test_media_stop_uncertainty_is_distinct_and_can_be_rechecked_by_fresh_interrupt(self):
        calls = []

        class MediaAdapter:
            def deliver(self, media, reply, current):
                return current()

            def stop_through(self, media):
                calls.append(media)
                if len(calls) == 1:
                    raise TimeoutError()
                return True

        self.worker(media=MediaAdapter())
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "reply"), "handled")
        self.assertEqual(self.send(self.business, "interrupt", 2), "stop-unknown")
        self.assertEqual(self.send(self.business, "interrupt", 2), "refused")
        self.assertEqual(self.send(self.business, "interrupt", 3), "interrupted")
        self.assertEqual(calls, [VoiceMedia(self.business, "same-call", self.started, 1)] * 2)

    def messages_handoff(self, *, source_scope=("work", "firm"), voice_route=None):
        source = MessagesRoute("messages-account", "messages-thread", "messages-participant")
        events = {
            "calendar": MessagesEvent(source, "calendar", "Show my Google Calendar on 2030-12-03"),
            "professor": MessagesEvent(source, "professor", "Could you email my ACCT professor that I cannot attend?"),
            "cancel-professor": MessagesEvent(source, "cancel-professor", "Cancel my professor email"),
            "replacement": MessagesEvent(source, "replacement", "Show my Google Calendar on 2030-12-04"),
            "stop": MessagesEvent(source, "stop", "STOP"),
        }
        messages = MessagesConversation(
            self.database.parent / "messages.sqlite", source, None, verify=events.get,
            authorized=lambda route: "messages-grant" if route == source else None,
            submit=lambda _route, _grant, _id, _reply, authorize: authorize(),
            context_scope=source_scope,
        )
        self.addCleanup(messages.close)
        consent = {"revision": "handoff-grant"}
        handoff = MessagesVoiceHandoff(
            voice_route=voice_route or self.business, messages_route=source, messages=messages,
            authorized=lambda source_route, destination: consent["revision"]
            if (source_route, destination) == (source, voice_route or self.business) else None,
            fallback=lambda text, current: text if current() else None,
        )
        return messages, handoff, consent

    def test_consented_voice_handoff_projects_only_current_messages_task(self):
        messages, handoff, consent = self.messages_handoff()
        self.assertEqual(messages.receive("calendar"), "accepted")
        self.assertEqual(messages.receive("professor"), "accepted")
        self.worker(handoff)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "Resume my Messages Calendar request"), "handled")
        self.assertIn("2030-12-03", self.turns[-1][3])
        self.assertEqual(self.send(self.business, "turn", 2, "Resume my Messages professor email"), "handled")
        self.assertIn("pending professor email review", self.turns[-1][3])
        self.assertNotIn("ACCT", self.turns[-1][3])
        consent["revision"] = None
        self.assertEqual(self.send(self.business, "turn", 3, "Resume my Messages Calendar request"), "handled")
        self.assertEqual(self.turns[-1][3], "Messages task handoff is unavailable.")

    def test_voice_consent_rechecks_messages_grant_after_provider_lookup(self):
        source = MessagesRoute("assistant", "thread", "participant")
        source_revision = "messages-original"
        replace_during_lookup = False

        def provider_revision(*_):
            nonlocal source_revision
            if replace_during_lookup:
                source_revision = "messages-replacement"
            return "provider-current"

        consent = _MessagesVoiceConsent(self.database, source, self.business,
                                        lambda: source_revision, provider_revision, lambda: self.now)
        self.addCleanup(consent.close)
        expiry = self.now + timedelta(minutes=2)
        review = consent.review(expiry)
        self.assertTrue(consent.approve(review, human_confirmed=True))
        self.assertEqual(consent.authorized(source, self.business), review.token)
        replace_during_lookup = True
        self.assertIsNone(consent.authorized(source, self.business))

    def test_voice_consent_approval_refuses_source_changed_in_provider_lookup(self):
        source = MessagesRoute("assistant", "thread", "participant")
        source_revision = "messages-original"
        replace_during_lookup = False

        def provider_revision(*_):
            nonlocal source_revision
            if replace_during_lookup:
                source_revision = "messages-replacement"
            return "provider-current"

        consent = _MessagesVoiceConsent(self.database, source, self.business,
                                        lambda: source_revision, provider_revision, lambda: self.now)
        self.addCleanup(consent.close)
        review = consent.review(self.now + timedelta(minutes=2))
        replace_during_lookup = True
        self.assertFalse(consent.approve(review, human_confirmed=True))
        self.assertEqual(consent.status(), {"phase": "disabled"})

    def test_handoff_refuses_cross_profile_source_and_wrong_voice_registration(self):
        messages, handoff, _ = self.messages_handoff(source_scope=("personal", None))
        self.assertEqual(messages.receive("calendar"), "accepted")
        self.worker(handoff)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "Resume my Messages Calendar request"), "handled")
        self.assertEqual(self.turns[-1][3], "Messages task handoff is unavailable.")

        messages, handoff, _ = self.messages_handoff(source_scope=("personal", None), voice_route=self.personal)
        self.worker(handoff)
        self.proved_calls.add((self.business.account, self.business.caller, "wrong-registration", self.started))
        self.assertEqual(self.send(self.business, "start", 0, call="wrong-registration"), "admitted")
        self.assertEqual(self.send(self.business, "turn", 2, "Resume my Messages Calendar request",
                                   call="wrong-registration"), "refused")
        self.assertEqual(len(self.turns), 1)

    def test_handoff_rechecks_messages_task_and_consent_at_transport(self):
        messages, handoff, consent = self.messages_handoff()
        self.assertEqual(messages.receive("calendar"), "accepted")
        submitted = []

        def deliver(route, call, sequence, reply, current):
            self.assertTrue(current())
            if sequence == 1:
                self.assertEqual(messages.receive("replacement"), "accepted")
            elif sequence == 2:
                consent["revision"] = "changed"
            else:
                self.assertEqual(messages.receive("stop"), "opted-out")
            if current():
                submitted.append(reply)
                return True
            return False

        self.worker(handoff, deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        for sequence in (1, 2, 3):
            self.assertEqual(self.send(self.business, "turn", sequence, "Resume my Messages Calendar request"),
                             "refused")
        self.assertEqual(submitted, [])

    def test_voice_handoff_rechecks_the_task_after_consent_lookup_replaces_it(self):
        messages, handoff, _ = self.messages_handoff()
        self.assertEqual(messages.receive("calendar"), "accepted")
        submission_in_progress = False

        def authorize(*_):
            if submission_in_progress:
                self.assertEqual(messages.receive("replacement"), "accepted")
            return "handoff-grant"

        def deliver(route, call, sequence, reply, current):
            nonlocal submission_in_progress
            submission_in_progress = True
            if not current():
                return False
            self.turns.append(reply)
            return True

        handoff._authorized = authorize
        self.worker(handoff, deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "Resume my Messages Calendar request"), "refused")
        self.assertEqual(self.turns, [])
        self.assertEqual(messages.pending_calendar_request()["day"], "2030-12-04")

    def test_voice_handoff_rechecks_the_call_after_consent_lookup_hangs_up(self):
        messages, handoff, _ = self.messages_handoff()
        self.assertEqual(messages.receive("calendar"), "accepted")
        submission_in_progress = False

        def authorize(*_):
            if submission_in_progress:
                self.assertIn(self.send(self.business, "hangup", 2), ("closed", "refused"))
            return "handoff-grant"

        def deliver(route, call, sequence, reply, current):
            nonlocal submission_in_progress
            submission_in_progress = True
            if not current():
                return False
            self.turns.append(reply)
            return True

        handoff._authorized = authorize
        self.worker(handoff, deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "Resume my Messages Calendar request"), "refused")
        self.assertEqual(self.turns, [])

    def test_professor_handoff_refuses_delivery_after_messages_cancellation(self):
        messages, handoff, _ = self.messages_handoff()
        self.assertEqual(messages.receive("professor"), "accepted")
        self.assertIsNotNone(messages.claim_pending_professor_review())
        attempted = []

        def deliver(route, call, sequence, reply, current):
            self.assertTrue(current())
            self.assertIn("pending professor email review", reply)
            self.assertNotIn("ACCT", reply)
            self.assertEqual(messages.receive("cancel-professor"), "accepted")
            attempted.append(current())
            return attempted[-1]

        self.worker(handoff, deliver=deliver)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "Resume my Messages professor email"), "refused")
        self.assertEqual(attempted, [False])
        self.assertIsNone(messages.claim_pending_professor_review())

    def test_transport_timeout_consumes_the_turn_without_retry(self):
        attempts = []

        def deliver(route, call, sequence, reply, current):
            self.assertTrue(current())
            attempts.append((route.account, call, sequence))
            raise TimeoutError()

        self.worker(deliver=deliver)
        self.assertEqual(self.send(self.personal, "start", 0), "admitted")
        self.assertEqual(self.send(self.personal, "turn", 1, "reply"), "outcome-unknown")
        self.assertEqual(self.send(self.personal, "turn", 1, "reply"), "refused")
        self.worker(deliver=deliver)
        self.assertEqual(self.send(self.personal, "start", 0), "refused")
        self.assertEqual(attempts, [("personal-line", "same-call", 1)])

    def test_concurrent_workers_reserve_a_call_once(self):
        first, second = self.worker(), self.worker()
        self.events["admission"] = VoiceEvent("personal-line", "owner", "same-call", "start", 0, self.started)
        start = Event()
        results = []

        def receive(worker):
            if start.wait(5):
                results.append(worker.receive("admission"))

        threads = [Thread(target=receive, args=(worker,)) for worker in (first, second)]
        for thread in threads:
            thread.start()
        start.set()
        for thread in threads:
            thread.join(5)
        self.assertCountEqual(results, ["admitted", "refused"])

    def test_rejects_shared_journal(self):
        self.database.touch(mode=0o644)
        self.database.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "journal must be private"):
            self.worker()

    def test_rendered_reply_stays_on_the_exact_call_and_drops_after_hangup(self):
        clip = SpeechClip(b"synthetic-audio", "audio/wav", "Samantha")
        submitted = []

        def render(text, *, cancel_event):
            if text == "late reply":
                self.assertEqual(self.send(self.business, "hangup", 3), "closed")
            return clip

        def submit(route, call, sequence, audio, current):
            if not current():
                return False
            submitted.append((route, call, sequence, audio))
            return True

        transport = RenderedVoiceDelivery(sessions={self.business: SpeechSession(render)}, submit=submit)
        self.worker(deliver=transport)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "first reply"), "handled")
        self.assertEqual(self.send(self.business, "turn", 2, "late reply"), "refused")
        self.assertEqual(self.send(self.personal, "start", 0), "admitted")
        self.assertEqual(self.send(self.personal, "turn", 1, "unconfigured"), "unavailable")
        self.assertEqual(submitted, [(self.business, "same-call", 1, clip)])

    def test_cleanup_frees_capacity_and_clock_rollback_cannot_reopen(self):
        self.worker()
        self.proved_calls.add(("personal-line", "owner", "new-call", self.started))
        with patch("imperium.voice_calls._MAX_CALL_IDS", 1):
            self.assertEqual(self.send(self.personal, "start", 0), "admitted")
            self.assertEqual(self.send(self.personal, "start", 0, call="new-call"), "unavailable")
            self.now += timedelta(hours=1)
            self.grants = {
                key: replace(grant, expires_at=self.now + timedelta(minutes=5))
                for key, grant in self.grants.items()
            }
            new_start = self.started + 3600
            self.proved_calls.add(("personal-line", "owner", "new-call", new_start))
            self.assertEqual(self.send(self.personal, "start", 0), "refused")
            self.assertEqual(self.send(self.personal, "start", 0, call="new-call", started=new_start + 1),
                             "refused")
            self.assertEqual(self.send(self.personal, "start", 0, call="new-call", started=new_start),
                             "admitted")
            self.now -= timedelta(hours=1)
            self.worker()
            self.assertEqual(self.send(self.personal, "start", 0), "refused")

    def test_old_schema_preserves_existing_replay_reservations(self):
        self.database.touch(mode=0o600)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE voice_calls (call TEXT PRIMARY KEY, caller TEXT, closed INTEGER)")
            db.execute("INSERT INTO voice_calls VALUES (?, ?, 0)", (
                VoiceCalls._digest("personal-line", "same-call"),
                VoiceCalls._digest("personal-line", "owner"),
            ))
        self.worker()
        self.assertEqual(self.send(self.personal, "start", 0), "refused")
        self.assertEqual(self.send(self.business, "start", 0), "admitted")

    def test_interrupt_during_speech_render_prevents_transport_submission(self):
        submitted = []
        clip = SpeechClip(b"synthetic-audio", "audio/wav", "Samantha")

        def render(text, *, cancel_event):
            if text == "interrupted":
                self.assertEqual(self.send(self.business, "interrupt", 2), "interrupted")
            return clip

        def submit(route, call, sequence, audio, current):
            self.assertTrue(current())
            submitted.append((route, call, sequence, audio))
            return True

        transport = RenderedVoiceDelivery(sessions={self.business: SpeechSession(render)}, submit=submit)
        self.worker(deliver=transport)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "interrupted"), "refused")
        self.assertEqual(submitted, [])
        self.assertEqual(self.send(self.business, "turn", 3, "next"), "handled")
        self.assertEqual(submitted, [(self.business, "same-call", 3, clip)])

    def test_call_expiry_during_render_suppresses_reply_even_with_live_grant(self):
        submitted = []
        key = self.business.account, self.business.caller
        self.grants[key] = replace(self.grants[key], expires_at=self.now + timedelta(hours=2))

        def render(text, *, cancel_event):
            self.now += timedelta(hours=1)
            return SpeechClip(b"late", "audio/wav", "Samantha")

        transport = RenderedVoiceDelivery(
            sessions={self.business: SpeechSession(render)},
            submit=lambda *args: submitted.append(args),
        )
        self.worker(deliver=transport)
        self.assertEqual(self.send(self.business, "start", 0), "admitted")
        self.assertEqual(self.send(self.business, "turn", 1, "reply"), "refused")
        self.assertEqual(submitted, [])
