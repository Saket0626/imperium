from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from imperium.lead_calls import LeadCallGrant, LeadCalls, LeadEvent, OwnerApproval, OwnerLeg, TransferReceipt, WaitingCaller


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

    def test_call_window_ending_during_preparation_prevents_submission(self):
        self.now = datetime(2030, 1, 1, 22, 59, 59, tzinfo=timezone.utc)

        def prepare(*args):
            self.now += timedelta(seconds=1)
            return self.dispatch(*args)

        worker = self.worker(dispatch=prepare)
        self.assertEqual(worker.receive("verified"), "not-dispatched")
        self.assertEqual(self.calls, [])
        self.now += timedelta(hours=16)
        self.assertEqual(worker.receive("verified"), "duplicate-not-dispatched")
        self.event = replace(self.event, identifier="next-morning")
        self.assertEqual(self.worker().receive("verified"), "accepted")
        self.assertEqual(len(self.calls), 1)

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


class SyntheticTransfer:
    def __init__(self):
        self.active = True
        self.operations = []
        self.dial_result = None
        self.join_result = "transferred"
        self.after_dial = lambda: None
        self.brief_result = True
        self.owner_isolated = True
        self.approval_result = None
        self.after_brief = lambda: None
        self.after_approval = lambda: None

    def waiting(self, caller):
        return self.active

    def inform(self, caller, text):
        self.operations.append(("inform", caller.call_id, text))

    def dial(self, grant, attempt, current):
        if not current():
            return "not-dispatched"
        self.operations.append(("dial", grant.owner, grant.destination))
        self.after_dial()
        if self.dial_result is not None:
            return self.dial_result
        return OwnerLeg(attempt, grant.owner, grant.destination, "synthetic-owner-leg")

    def brief_owner(self, owner, text, current):
        if not self.owner_isolated or not current():
            return False
        self.operations.append(("brief", owner.leg, text))
        self.after_brief()
        return self.brief_result

    def await_owner_approval(self, owner, challenge, current):
        if not current():
            return "timed-out"
        self.operations.append(("approval", owner.leg))
        self.after_approval()
        if callable(self.approval_result):
            return self.approval_result(owner, challenge)
        if self.approval_result is not None:
            return self.approval_result
        return OwnerApproval(owner.attempt, owner.owner, owner.destination, owner.leg, challenge)

    def join(self, caller, grant, approval, current):
        if not current():
            return "caller-unavailable"
        self.operations.append(("join", caller.call_id, approval.leg))
        return self.join_result

    def release_unjoined(self, approval):
        self.operations.append(("release", approval.leg))


class SyntheticPhoneProvider(SyntheticTransfer):
    """Independent test media endpoints and an authenticated acceptance event."""

    def __init__(self):
        super().__init__()
        self.caller_audio = []
        self.owner_audio = []
        self.acceptance_event = None
        self.owner_accepts = False
        self.acceptance_filter = lambda event: event
        self._key = b"synthetic-phone-provider-fixture"

    def inform(self, caller, text):
        super().inform(caller, text)
        self.caller_audio.append(text)

    def brief_owner(self, owner, text, current):
        if not super().brief_owner(owner, text, current):
            return False
        self.owner_audio.append(text)
        return True

    def _signed_acceptance(self, owner, challenge):
        payload = json.dumps([
            "accept-transfer", owner.attempt, owner.owner, owner.destination, owner.leg, challenge,
        ]).encode()
        return payload, hmac.digest(self._key, payload, "sha256")

    def await_owner_approval(self, owner, challenge, current):
        if not current() or not self.owner_audio or not self.owner_accepts:
            return "timed-out"
        self.acceptance_event = self._signed_acceptance(owner, challenge)
        payload, signature = self.acceptance_filter(self.acceptance_event)
        if not hmac.compare_digest(hmac.digest(self._key, payload, "sha256"), signature):
            return None
        action, *binding = json.loads(payload)
        return OwnerApproval(*binding) if action == "accept-transfer" else None


class WaitingCallerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name).resolve() / "calls.sqlite"
        self.now = datetime(2030, 1, 1, 16, tzinfo=timezone.utc)
        self.grant = LeadCallGrant("firm", "phone", "owner", "destination", "r1", "UTC", 9, 17, 0,
                                   allow_transfer=True)
        self.caller = WaitingCaller("firm", "phone", "waiting-leg", self.now + timedelta(seconds=60))
        self.adapter = SyntheticTransfer()
        self.receipt = None

    def worker(self):
        return LeadCalls(self.database, verify=lambda raw: {"verified": self.caller, "verified-receipt": self.receipt}.get(raw),
                         authorized=lambda *_: self.grant, dispatch=None, clock=lambda: self.now,
                         transfer=self.adapter)

    def test_same_caller_and_approved_owner_leg_join_once(self):
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "transferred")
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "duplicate-transferred")
        self.assertEqual(self.adapter.operations, [
            ("inform", "waiting-leg", "I’ll check whether the owner is available."),
            ("dial", "owner", "destination"),
            ("brief", "synthetic-owner-leg", "A caller is waiting. Confirm if you want to take the call."),
            ("approval", "synthetic-owner-leg"),
            ("join", "waiting-leg", "synthetic-owner-leg"),
        ])

    def test_unverified_expired_and_ungranted_calls_have_no_side_effects(self):
        self.assertEqual(self.worker().receive_waiting_caller("unverified"), "refused")
        self.grant = replace(self.grant, allow_transfer=False)
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "refused")
        self.grant = replace(self.grant, allow_transfer=True)
        self.now = self.caller.expires_at
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "expired")
        self.assertEqual(self.adapter.operations, [])

    def test_no_answer_decline_and_timeout_inform_without_join(self):
        for outcome in ("no-answer", "declined", "timed-out"):
            with self.subTest(outcome=outcome):
                self.caller = replace(self.caller, call_id=outcome)
                self.adapter.operations.clear()
                self.adapter.dial_result = outcome
                self.assertEqual(self.worker().receive_waiting_caller("verified"), outcome)
                self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "inform"])

    def test_hangup_or_revocation_before_join_never_transfers(self):
        self.adapter.after_dial = lambda: setattr(self.adapter, "active", False)
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "caller-unavailable")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "release"])
        self.adapter.active = True
        self.adapter.operations.clear()
        self.caller = replace(self.caller, call_id="second")
        self.adapter.after_dial = lambda: setattr(self, "grant", replace(self.grant, revision="r2"))
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "caller-unavailable")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "release"])

    def test_mismatched_owner_approval_and_transfer_failure_do_not_retry(self):
        self.adapter.dial_result = OwnerApproval("unrelated-attempt", "owner", "destination", "leg", "stale")
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "outcome-unknown")
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "duplicate-outcome-unknown")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial"])
        self.caller = replace(self.caller, call_id="second")
        self.adapter.dial_result = None
        self.adapter.join_result = "transfer-failed"
        self.adapter.operations.clear()
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "transfer-failed")
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "duplicate-transfer-failed")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "brief", "approval", "join", "release", "inform"])

    def test_brief_failure_or_wrong_acceptance_cannot_bridge(self):
        cases = (
            (False, None, "brief-unavailable", ["inform", "dial", "brief", "release", "inform"]),
            (True, "declined", "declined", ["inform", "dial", "brief", "approval", "release", "inform"]),
            (True, "timed-out", "timed-out", ["inform", "dial", "brief", "approval", "release", "inform"]),
            (True, OwnerApproval("unrelated", "owner", "destination", "leg", "stale"), "outcome-unknown",
             ["inform", "dial", "brief", "approval", "release"]),
        )
        for brief, approval, outcome, operations in cases:
            with self.subTest(outcome=outcome):
                self.caller = replace(self.caller, call_id=outcome)
                self.adapter.brief_result = brief
                self.adapter.approval_result = approval
                self.adapter.operations.clear()
                worker = self.worker()
                self.assertEqual(worker.receive_waiting_caller("verified"), outcome)
                self.assertEqual(worker.receive_waiting_caller("verified"), "duplicate-" + outcome)
                self.assertEqual([op[0] for op in self.adapter.operations], operations)

    def test_acceptance_must_match_the_exact_briefed_owner_leg(self):
        worker = self.worker()
        attempt = worker._digest("waiting-caller", self.caller.business, self.caller.source, self.caller.call_id)
        self.adapter.approval_result = lambda owner, challenge: OwnerApproval(
            attempt, owner.owner, owner.destination, "unbriefed-owner-leg", challenge)
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")
        self.assertEqual([op[0] for op in self.adapter.operations],
                         ["inform", "dial", "brief", "approval", "release"])
        self.assertEqual(self.adapter.operations[-1], ("release", "synthetic-owner-leg"))

    def test_adapter_without_private_media_cannot_request_acceptance(self):
        self.adapter.owner_isolated = False
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "brief-unavailable")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "release", "inform"])

    def test_shared_caller_leg_cannot_receive_the_private_briefing(self):
        worker = self.worker()
        attempt = worker._digest("waiting-caller", self.caller.business, self.caller.source, self.caller.call_id)
        self.adapter.dial_result = OwnerLeg(attempt, self.grant.owner, self.grant.destination, self.caller.call_id)
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial"])

    def test_revocation_during_briefing_stops_acceptance(self):
        self.adapter.after_brief = lambda: setattr(self, "grant", replace(self.grant, revision="r2"))
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "caller-unavailable")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "brief", "release"])

    def test_hangup_during_owner_acceptance_cannot_bridge(self):
        self.adapter.after_approval = lambda: setattr(self.adapter, "active", False)
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "caller-unavailable")
        self.assertEqual([op[0] for op in self.adapter.operations],
                         ["inform", "dial", "brief", "approval", "release"])

    def test_signed_owner_acceptance_connects_only_after_private_media(self):
        self.adapter = SyntheticPhoneProvider()
        self.adapter.owner_accepts = True
        worker = self.worker()
        self.assertEqual(worker.receive_waiting_caller("verified"), "transferred")
        self.assertEqual(self.adapter.caller_audio, ["I’ll check whether the owner is available."])
        self.assertEqual(self.adapter.owner_audio, ["A caller is waiting. Confirm if you want to take the call."])
        self.assertEqual([step[0] for step in self.adapter.operations], ["inform", "dial", "brief", "join"])

        accepted_event = self.adapter.acceptance_event
        self.caller = replace(self.caller, call_id="new-caller")
        self.adapter.acceptance_filter = lambda event: accepted_event
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")
        self.assertEqual(sum(step[0] == "join" for step in self.adapter.operations), 1)

    def test_incomplete_adapter_is_refused_before_dial_and_can_be_replaced(self):
        self.adapter.brief_owner = None
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "refused")
        self.assertEqual(self.adapter.operations, [])
        self.adapter = SyntheticTransfer()
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "transferred")

    def test_silent_owner_gets_briefing_but_caller_is_never_joined(self):
        self.adapter = SyntheticPhoneProvider()
        self.assertEqual(self.worker().receive_waiting_caller("verified"), "timed-out")
        self.assertIsNone(self.adapter.acceptance_event)
        self.assertEqual(len(self.adapter.owner_audio), 1)
        self.assertEqual(self.adapter.caller_audio, [
            "I’ll check whether the owner is available.", "The owner could not join this call.",
        ])
        self.assertEqual([step[0] for step in self.adapter.operations],
                         ["inform", "dial", "brief", "release", "inform"])

    def test_tampered_signature_and_stale_challenge_cannot_connect(self):
        self.adapter = SyntheticPhoneProvider()
        self.adapter.owner_accepts = True
        worker = self.worker()
        self.adapter.acceptance_filter = lambda event: (event[0], bytes(len(event[1])))
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")

        self.caller = replace(self.caller, call_id="stale-confirmation")
        attempt = worker._digest("waiting-caller", self.caller.business, self.caller.source, self.caller.call_id)
        owner = OwnerLeg(attempt, self.grant.owner, self.grant.destination, "synthetic-owner-leg")
        premature = self.adapter._signed_acceptance(owner, "0" * 32)
        self.adapter.acceptance_filter = lambda event: premature
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")
        self.assertNotIn("join", [step[0] for step in self.adapter.operations])

    def test_concurrent_transfer_reserves_one_dial(self):
        entered, release = Event(), Event()

        def block_dial():
            entered.set()
            self.assertTrue(release.wait(3))

        self.adapter.after_dial = block_dial
        owner, peer = self.worker(), self.worker()
        with ThreadPoolExecutor(max_workers=1) as executor:
            attempt = executor.submit(owner.receive_waiting_caller, "verified")
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(peer.receive_waiting_caller("verified"), "duplicate-outcome-unknown")
            finally:
                release.set()
            self.assertEqual(attempt.result(timeout=3), "transferred")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "brief", "approval", "join"])

    def test_reconcile_unknown_transfer_requires_exact_authenticated_receipt(self):
        self.adapter.join_result = "unknown-provider-result"
        worker = self.worker()
        self.assertEqual(worker.receive_waiting_caller("verified"), "outcome-unknown")
        attempt = worker._digest("waiting-caller", self.caller.business, self.caller.source, self.caller.call_id)
        receipt = TransferReceipt("firm", "phone", "waiting-leg", attempt, "owner", "destination", "r1",
                                  "transferred", "synthetic-owner-leg")
        peer = self.worker()
        self.assertEqual(peer.reconcile_transfer(receipt), "refused")
        for field in ("owner_leg", "destination", "revision", "attempt", "call_id"):
            self.receipt = replace(receipt, **{field: "substitute"})
            self.assertEqual(peer.reconcile_transfer("verified-receipt"), "refused")
        self.receipt = receipt
        self.assertEqual(peer.reconcile_transfer("verified-receipt"), "transferred")
        self.assertEqual(peer.reconcile_transfer("verified-receipt"), "duplicate-transferred")
        self.receipt = replace(receipt, outcome="transfer-failed")
        self.assertEqual(peer.reconcile_transfer("verified-receipt"), "outcome-conflict")
        self.assertEqual(peer.receive_waiting_caller("verified"), "duplicate-transferred")
        self.assertEqual([op[0] for op in self.adapter.operations], ["inform", "dial", "brief", "approval", "join", "release"])

    def test_terminal_receipt_during_join_survives_late_unknown_result(self):
        worker = self.worker()
        peer = self.worker()

        def join(caller, grant, approval, current):
            self.assertTrue(current())
            self.receipt = TransferReceipt(caller.business, caller.source, caller.call_id,
                                           approval.attempt, grant.owner, grant.destination,
                                           grant.revision, "transferred", approval.leg)
            self.assertEqual(peer.reconcile_transfer("verified-receipt"), "transferred")
            return "unknown-provider-result"

        self.adapter.join = join
        self.assertEqual(worker.receive_waiting_caller("verified"), "transferred")
        self.assertEqual(peer.receive_waiting_caller("verified"), "duplicate-transferred")
        self.assertEqual(sum(op[0] == "dial" for op in self.adapter.operations), 1)
