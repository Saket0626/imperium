from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest

from imperium.speech_output import SpeechClip
from imperium.speech_session import SpeechSession
from imperium.voice_calls import RenderedVoiceDelivery, VoiceCalls, VoiceEvent, VoiceGrant, VoiceRoute


class VoiceCallTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = temp.name
        self.database = Path(directory).resolve() / "voice.sqlite"
        self.now = datetime.now(timezone.utc)
        self.personal = VoiceRoute("personal-line", "owner", "personal")
        self.business = VoiceRoute("business-line", "owner", "work", "firm")
        self.grants = {
            (route.account, route.caller): VoiceGrant(route, "r1", self.now + timedelta(minutes=5))
            for route in (self.personal, self.business)
        }
        self.proved_calls = {(account, caller, "same-call") for account, caller in self.grants}
        self.events = {}
        self.turns = []

    def worker(self, business_handler=None, deliver=None):
        def authorized(account, caller, call):
            if (account, caller, call) in self.proved_calls:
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
            verify=self.events.get,
            authorized=authorized,
            handlers={self.personal: respond, self.business: business_handler or respond},
            deliver=deliver or transport,
            clock=lambda: self.now,
        )
        return self.worker_under_test

    def send(self, route, kind, sequence, transcript="", call="same-call"):
        key = route.account, route.caller, kind, sequence
        self.events[key] = VoiceEvent(route.account, route.caller, call, kind, sequence, transcript)
        return self.worker_under_test.receive(key)

    def test_verified_account_and_caller_pick_only_the_bound_context(self):
        worker = self.worker()
        self.assertEqual(worker.receive(VoiceEvent("business-line", "owner", "same-call", "start", 0)), "refused")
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
        self.events["admission"] = VoiceEvent("personal-line", "owner", "same-call", "start", 0)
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
