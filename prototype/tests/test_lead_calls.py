from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from imperium.lead_calls import LeadCallGrant, LeadCalls, LeadEvent


class LeadCallsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name).resolve() / "lead.sqlite"
        self.grant = LeadCallGrant("firm", "crm", "owner", "configured-number", "revision-1",
                                   "America/Chicago", 9, 17, 60)
        self.event = LeadEvent("firm", "crm", "lead-1", "qualified")
        self.now = datetime(2030, 1, 1, 16, tzinfo=timezone.utc)
        self.calls = []
        self.result = "accepted"

    def worker(self, **overrides):
        options = dict(verify=lambda raw: self.event if raw == "verified" else None,
                       authorized=lambda *_: self.grant, dispatch=self.dispatch, clock=lambda: self.now)
        options.update(overrides)
        return LeadCalls(self.database, **options)

    def dispatch(self, grant, event_id, briefing, current):
        if not current():
            return "not-dispatched"
        self.calls.append((grant, event_id, briefing))
        return self.result

    def test_unverified_wrong_scope_and_quiet_hours_never_dispatch(self):
        worker = self.worker()
        self.assertEqual(worker.receive("unverified"), "refused")
        self.event = replace(self.event, business="other-firm")
        self.assertEqual(worker.receive("verified"), "refused")
        self.event = replace(self.event, business="firm")
        self.now -= timedelta(hours=6)
        self.assertEqual(worker.receive("verified"), "outside-call-hours")
        self.assertEqual(self.calls, [])

    def test_exact_owner_and_restart_replay(self):
        self.assertEqual(self.worker().receive("verified"), "accepted")
        self.assertEqual(self.worker().receive("verified"), "duplicate-accepted")
        self.assertEqual(len(self.calls), 1)
        grant, key, briefing = self.calls[0]
        self.assertEqual(grant, self.grant)
        self.assertEqual(len(key), 64)
        self.assertEqual(briefing, "A qualified lead is ready for review.")
        self.event = replace(self.event, kind="inquiry")
        self.assertEqual(self.worker().receive("verified"), "event-conflict")

    def test_cooldown_and_ambiguous_provider_result(self):
        self.result = "unexpected"
        self.assertEqual(self.worker().receive("verified"), "outcome-unknown")
        self.assertEqual(self.worker().receive("verified"), "duplicate-outcome-unknown")
        self.event = replace(self.event, identifier="lead-2")
        self.assertEqual(self.worker().receive("verified"), "cooldown")
        self.now += timedelta(seconds=60)
        self.result = "no-answer"
        self.assertEqual(self.worker().receive("verified"), "no-answer")
        self.assertEqual(len(self.calls), 2)

    def test_reassigned_owner_invalidates_dispatch(self):
        grants = iter((self.grant, replace(self.grant, owner="other-owner")))
        self.assertEqual(self.worker(authorized=lambda *_: next(grants)).receive("verified"), "not-dispatched")
        self.assertEqual(self.calls, [])

    def test_provider_preparation_rechecks_grant_before_dialing(self):
        def prepare(*args):
            self.grant = replace(self.grant, destination="replacement-number")
            return self.dispatch(*args)

        self.assertEqual(self.worker(dispatch=prepare).receive("verified"), "not-dispatched")
        self.assertEqual(self.calls, [])

    def test_concurrent_duplicate_cannot_dial_twice(self):
        entered, release = Event(), Event()

        def dispatch(*args):
            entered.set()
            self.assertTrue(release.wait(3))
            return self.dispatch(*args)

        owner, peer = self.worker(dispatch=dispatch), self.worker()
        with ThreadPoolExecutor(max_workers=1) as executor:
            attempt = executor.submit(owner.receive, "verified")
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(peer.receive("verified"), "duplicate-outcome-unknown")
            finally:
                release.set()
            self.assertEqual(attempt.result(timeout=3), "accepted")
        self.assertEqual(len(self.calls), 1)
