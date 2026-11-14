from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.lead_decisions import (
    LeadDecisions, PriorityChange, PriorityGrant, PriorityReview, PrioritySource, PrioritySourceEvent,
)


class LeadDecisionsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name).resolve() / "decisions.sqlite"
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.grant = PriorityGrant("business", "manager", "configured-crm", "revision-1",
                                   self.now + timedelta(minutes=5), frozenset({"high"}), allow_review=True)
        self.change = PriorityChange("business", "manager", "configured-crm", "lead", "version-1", "high")
        self.applied = []
        self.result = "applied"

    def worker(self, apply=None):
        return LeadDecisions(self.db, authorized=lambda *_: self.grant,
                             apply=self.apply if apply is None else apply, clock=lambda: self.now)

    def apply(self, change, key, current):
        if not current():
            return "not-dispatched"
        self.applied.append((change, key))
        return self.result

    def test_routine_change_applies_once_and_conflicting_change_cannot_replace_it(self):
        self.assertEqual(self.worker().propose(self.change), "applied")
        self.assertEqual(self.worker().propose(self.change), "duplicate-applied")
        self.grant = replace(self.grant, automatic_priorities=frozenset({"high", "urgent"}))
        self.assertEqual(self.worker().propose(replace(self.change, priority="urgent")), "decision-conflict")
        self.assertEqual([change for change, _ in self.applied], [self.change])

    def test_exact_confirmation_rejects_altered_or_replaced_review(self):
        worker = self.worker()
        urgent = replace(self.change, priority="urgent")
        self.grant = replace(self.grant, allow_review=False)
        self.assertEqual(worker.propose(urgent), "refused")
        self.grant = replace(self.grant, allow_review=True)
        older = worker.propose(urgent)
        current = worker.propose(urgent)
        self.assertIsInstance(current, PriorityReview)
        self.assertIn("outside", current.reason)
        self.assertEqual(self.applied, [])
        self.assertEqual(worker.confirm(older, human_confirmed=True), "refused")
        self.assertEqual(worker.confirm(replace(current, change=self.change), human_confirmed=True), "refused")
        self.assertEqual(worker.confirm(current, human_confirmed=True), "refused")
        current = worker.propose(urgent)
        self.assertEqual(worker.confirm(current, human_confirmed=True), "applied")
        self.assertEqual(worker.confirm(current, human_confirmed=True), "refused")
        self.assertEqual([change for change, _ in self.applied], [urgent])

    def test_foreign_scope_expiry_and_revocation_block_effects(self):
        worker = self.worker()
        for field in ("business", "role", "destination"):
            self.assertEqual(worker.propose(replace(self.change, **{field: "foreign"})), "refused")
        pending = worker.propose(replace(self.change, priority="urgent"))
        self.grant = replace(self.grant, revision="revision-2")
        self.assertEqual(worker.confirm(pending, human_confirmed=True), "not-dispatched")
        self.now = self.grant.expires_at
        self.assertEqual(worker.propose(self.change), "refused")
        self.assertEqual(self.applied, [])

    def test_adapter_must_recheck_and_uncertain_outcomes_never_retry(self):
        def revoke(*args):
            self.grant = None
            return self.apply(*args)

        self.assertEqual(self.worker(apply=revoke).propose(self.change), "not-dispatched")
        self.assertEqual(self.applied, [])
        self.grant = PriorityGrant("business", "manager", "configured-crm", "revision-2",
                                   self.now + timedelta(minutes=5), frozenset({"high"}))
        changed = replace(self.change, version="version-2")
        self.result = "unknown"
        self.assertEqual(self.worker().propose(changed), "outcome-unknown")
        self.assertEqual(self.worker().propose(changed), "duplicate-outcome-unknown")
        self.assertEqual(len(self.applied), 1)

    def test_declined_review_and_stale_record_never_change_crm_state(self):
        worker = self.worker()
        urgent = replace(self.change, priority="urgent")
        review = worker.propose(urgent)
        self.assertEqual(worker.confirm(review, human_confirmed=False), "refused")
        self.assertEqual(worker.confirm(review, human_confirmed=True), "refused")
        writes = []

        def compare_and_set(change, _key, current):
            if not current():
                return "not-dispatched"
            if change.version != "version-2":
                return "stale-record"
            writes.append(change)
            return "applied"

        self.assertEqual(self.worker(apply=compare_and_set).propose(self.change), "stale-record")
        self.assertEqual(writes, [])

    def test_verified_source_is_required_and_revocation_retires_review(self):
        active = True
        event = PrioritySourceEvent("crm", replace(self.change, priority="urgent"))
        source = PrioritySource("business", "crm", lambda raw: event if raw == "verified" else None,
                                lambda _: active)
        worker = LeadDecisions(self.db, authorized=lambda *_: self.grant, apply=self.apply,
                               clock=lambda: self.now, source=source)
        self.assertEqual(worker.propose(self.change), "refused")
        self.assertEqual(worker.receive("unverified"), "refused")
        for substitute in (replace(event, source="other-crm"),
                           replace(event, change=replace(event.change, business="personal"))):
            original = event
            event = substitute
            self.assertEqual(worker.receive("verified"), "refused")
            event = original
        review = worker.receive("verified")
        self.assertEqual(worker.pending_review(), review)
        active = False
        self.assertIsNone(worker.pending_review())
        self.assertEqual(worker.confirm(review, human_confirmed=True), "not-dispatched")
        self.assertEqual(self.applied, [])

    def test_pending_review_is_not_displayed_after_source_check_changes_its_authority(self):
        event = PrioritySourceEvent("crm", replace(self.change, priority="urgent"))
        during_lookup = False

        def current(_):
            if during_lookup:
                self.grant = replace(self.grant, revision="revision-2")
            return True

        worker = LeadDecisions(self.db, authorized=lambda *_: self.grant, apply=self.apply,
                               clock=lambda: self.now, source=PrioritySource(
                                   "business", "crm", lambda _: event, current))
        review = worker.receive(object())
        self.assertEqual(worker.pending_review(), review)
        during_lookup = True
        self.assertIsNone(worker.pending_review())
        self.assertEqual(worker.confirm(review, human_confirmed=True), "not-dispatched")
        self.assertEqual(self.applied, [])

    def test_pending_review_is_not_displayed_if_a_new_record_replaces_it_during_lookup(self):
        event = PrioritySourceEvent("crm", replace(self.change, priority="urgent"))
        replace_during_lookup = False
        replacement = replace(event, change=replace(event.change, version="version-2"))

        def current(candidate):
            if replace_during_lookup and candidate is event:
                worker.receive(replacement)
            return True

        worker = LeadDecisions(self.db, authorized=lambda *_: self.grant, apply=self.apply,
                               clock=lambda: self.now, source=PrioritySource(
                                   "business", "crm", lambda value: value, current))
        prior = worker.receive(event)
        replace_during_lookup = True
        self.assertIsNone(worker.pending_review())
        self.assertEqual(worker.pending_review().change, replacement.change)
        self.assertEqual(worker.confirm(prior, human_confirmed=True), "refused")
        self.assertEqual(self.applied, [])

    def test_source_check_cannot_publish_review_from_a_replaced_grant(self):
        event = PrioritySourceEvent("crm", replace(self.change, priority="urgent"))

        def source_current(_):
            self.grant = replace(self.grant, revision="revision-2")
            return True

        worker = LeadDecisions(self.db, authorized=lambda *_: self.grant, apply=self.apply,
                               clock=lambda: self.now, source=PrioritySource(
                                   "business", "crm", lambda _: event, source_current))
        self.assertEqual(worker.receive(object()), "refused")
        self.assertIsNone(worker.pending_review())
        self.assertEqual(self.applied, [])

    def test_source_check_cannot_replace_grant_inside_adapter_write_fence(self):
        event = PrioritySourceEvent("crm", self.change)
        inside_adapter = False
        original = self.grant

        def source_current(_):
            if inside_adapter:
                self.grant = replace(original, revision="revision-2")
            return True

        def apply(change, key, current):
            nonlocal inside_adapter
            inside_adapter = True
            return self.apply(change, key, current)

        worker = LeadDecisions(self.db, authorized=lambda *_: self.grant, apply=apply,
                               clock=lambda: self.now, source=PrioritySource(
                                   "business", "crm", lambda _: event, source_current))
        self.assertEqual(worker.receive(object()), "not-dispatched")
        self.assertEqual(self.applied, [])
        self.assertEqual(self.grant.revision, "revision-2")

    def test_two_businesses_can_share_storage_without_sharing_decisions(self):
        for business in ("business", "other-business"):
            change = replace(self.change, business=business)
            grant = replace(self.grant, business=business)
            source = PrioritySource(business, "crm",
                                    lambda _: PrioritySourceEvent("crm", change), lambda _: True)
            worker = LeadDecisions(self.db, authorized=lambda *_: grant, apply=self.apply,
                                   clock=lambda: self.now, source=source)
            self.assertEqual(worker.receive("verified"), "applied")
        self.assertEqual([change.business for change, _ in self.applied], ["business", "other-business"])
        self.assertNotEqual(self.applied[0][1], self.applied[1][1])
