from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
import unittest

from imperium.voice_calls import VoiceCalls, VoiceEvent, VoiceGrant, VoiceRoute


class VoiceCallTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.personal = VoiceRoute("personal-line", "owner", "personal")
        self.business = VoiceRoute("business-line", "owner", "work", "firm")
        self.grants = {
            (route.account, route.caller): VoiceGrant(route, "r1", self.now + timedelta(minutes=5))
            for route in (self.personal, self.business)
        }
        self.events = {}
        self.turns = []

    def worker(self, business_handler=None):
        def authorized(account, caller, call):
            if call == "same-call":
                return self.grants.get((account, caller))
            return None

        def personal(text, current):
            if current():
                self.turns.append(("personal", text))

        def business(text, current):
            if current():
                self.turns.append(("work", text))

        self.worker_under_test = VoiceCalls(
            verify=self.events.get,
            authorized=authorized,
            handlers={self.personal: personal, self.business: business_handler or business},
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
        self.assertEqual(self.turns, [("work", "work question"), ("personal", "personal question")])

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
