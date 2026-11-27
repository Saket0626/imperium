"""An exact one-use work speech grant has no primary or action authority."""

import threading
from unittest import TestCase

from imperium.pilot.work_speech import WorkSpeechGrant


class WorkSpeechGrantTests(TestCase):
    def setUp(self):
        self.now = 100.0
        self.proof = True
        self.message = "Your Calendar request is still running."

    def grant(self, **updates):
        args = dict(
            generation=3,
            request="b" * 24,
            action_id="a" * 32,
            result=False,
            message=self.message,
            current=lambda: self.proof,
            clock=lambda: self.now,
        )
        return WorkSpeechGrant(**(args | updates))

    def claim(self, grant, **overrides):
        return grant.claim(
            **(dict(token=grant.token, generation=3, start=0, end=len(self.message)) | overrides)
        )

    def test_exact_whole_message_one_use(self):
        grant = self.grant()
        self.assertFalse(grant.current())
        for invalid in (
            {"token": "wrong"},
            {"token": "é"},
            {"generation": 4},
            {"generation": True},
            {"start": 1},
            {"end": len(self.message) - 1},
            {"end": True},
        ):
            self.assertIsNone(self.claim(grant, **invalid))
        self.assertEqual(self.claim(grant), self.message)
        self.assertTrue(grant.current())
        self.assertIsNone(self.claim(grant))

    def test_start_ttl_and_later_drain_ttl_are_independent(self):
        grant = self.grant()
        self.now = 101.51
        self.assertIsNone(self.claim(grant))
        fresh = self.grant()
        self.now = 102.0
        self.assertEqual(self.claim(fresh), self.message)
        self.now = 126.0
        self.assertTrue(fresh.current())
        self.now = 126.52
        self.assertFalse(fresh.current())
        self.assertIsNone(self.claim(fresh))

    def test_fresh_proof_checked_before_render_and_every_current_check(self):
        grant = self.grant()
        self.proof = False
        self.assertIsNone(self.claim(grant))
        self.proof = True
        self.assertIsNone(self.claim(grant))
        latest = self.grant(result=True)
        self.assertEqual(self.claim(latest), self.message)
        self.proof = False
        self.assertFalse(latest.current())
        self.proof = True
        self.assertFalse(latest.current())

    def test_retirement_while_proof_check_in_flight_drops_message(self):
        began, release = threading.Event(), threading.Event()

        def blocked():
            began.set()
            release.wait(3)
            return True

        grant = self.grant(current=blocked)
        result = []
        thread = threading.Thread(target=lambda: result.append(self.claim(grant)))
        thread.start()
        self.assertTrue(began.wait(1))
        grant.retire()
        release.set()
        thread.join(3)
        self.assertEqual(result, [None])
        self.assertFalse(grant.current())

    def test_duplicate_concurrent_claim_only_one_can_render(self):
        grant = self.grant()
        ready = threading.Barrier(3)
        outcomes = []

        def worker():
            ready.wait()
            outcomes.append(self.claim(grant))

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        ready.wait()
        for thread in threads:
            thread.join(2)
        self.assertEqual(outcomes.count(self.message), 1)
        self.assertEqual(outcomes.count(None), 1)

    def test_invalid_messages_and_proof_exception_fail_closed(self):
        for overrides in (
            {"message": "x" * 181},
            {"message": "\x00"},
            {"message": "\ud800"},
            {"message": " "},
            {"action_id": "wrong"},
            {"request": "wrong"},
            {"result": 1},
        ):
            with self.assertRaises(ValueError):
                self.grant(**overrides)

        def failed():
            raise RuntimeError("fixture")

        grant = self.grant(current=failed)
        self.assertIsNone(self.claim(grant))
        self.assertFalse(grant.current())
