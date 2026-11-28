"""Exact local follow-up drafting with disposable owner/Google fixtures only."""

import json
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    studio_lead_followup as followup,
    studio_lead_intake as intake,
    studio_lead_queue as queue,
)
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, GMAIL_READ, GMAIL_SEND, EncryptedTokenStore
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import utc

import test_pilot_leads as fixture


class StudioLeadFollowupTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.LeadWorkflowTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.store = self.f.store
        self.config = self.f.config | {"service_categories": []}
        self.workflow = LeadWorkflow(self.store, "owner", self.config, None)
        self.tokens = EncryptedTokenStore(self.f.path.parent / "fixture-google", Fernet.generate_key())
        self.record = {
            "access_token": "synthetic-disposable-token",
            "subject": "synthetic-owner-google-subject",
            "email": "fixture-google-owner@example.test",
            "scopes": [GMAIL_READ, GMAIL_SEND],
            "expires_at": self.f.now + 1200,
        }
        self.tokens.save("owner", self.record)
        self.calls = []

        def connector(*args, **kwargs):
            self.calls.append((args, kwargs))
            raise AssertionError("no provider connector may be opened")

        self.pilot = Pilot(
            self.store,
            reasoner=None,
            sms_adapter=None,
            connector=connector,
            capabilities=dict(CAPABILITIES),
            local_token_store=self.tokens,
        )
        self.addCleanup(self.pilot.close)
        self.session = LocalVoiceSession(self.pilot, "owner")
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.fields = {
            "name": "Synthetic lead",
            "email": "TEST-CONTACT@EXAMPLE.TEST",
            "need": "Fixture website",
        }
        slot = intake.prepare(
            self.session,
            self.session.context_generation(),
            self.session.generation,
            "test-leads",
            2,
            self.fields,
        )
        self.assertEqual(
            slot.confirm(
                self.session,
                self.session.context_generation(),
                self.session.generation,
                slot.preview()["digest"],
            )["status"],
            "saved",
        )
        self.lead = self.workflow.records()[0]
        self.assertEqual(self.lead["stage"], "qualified")

    def selection(self, **override):
        args = dict(
            session=self.session,
            scope=self.session.context_generation(),
            generation=self.session.generation,
            workflow_id="test-leads",
            lead_label="…" + self.lead["id"][-6:],
            updated_at=utc(self.lead["updated"]),
        )
        return followup.prepare(**(args | override))

    def compose(self, slot, subject="Proposed draft", body="Hello,\n\nA literal note."):
        view = slot.view()
        return slot.compose(self.session, view["scope"], view["generation"], view["digest"], subject, body)

    def release(self, slot, review):
        return slot.release(self.session, review["scope"], review["generation"], review["digest"])

    def dump(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def test_exact_literal_one_use_manual_copy_no_action_or_journal_mutation(self):
        self.store.grant("owner", "gmail.send", {"to": "test-contact@example.test"}, self.f.now + 900)
        baseline = self.dump()
        with (
            patch.object(LeadWorkflow, "_propose", side_effect=AssertionError("must not broker")),
            patch.object(self.store, "_enqueue", side_effect=AssertionError("must not enqueue")),
            patch.object(self.store, "approve", side_effect=AssertionError("must not approve")),
        ):
            slot = self.selection()
            entry = slot.view()
            self.assertEqual(entry["recipient"], "test-contact@example.test")
            self.assertEqual(entry["effect"], "local-draft-only")
            self.assertIsNone(entry["subject"])
            self.assertIsNone(entry["body"])
            subject, body = "Synthetic <img src=x>", "Hello,\n\nLiteral <script>text</script> — ñ.\nThanks."
            review = self.compose(slot, subject, body)
            self.assertEqual(
                (review["recipient"], review["subject"], review["body"]), (entry["recipient"], subject, body)
            )
            self.assertNotEqual(review["digest"], entry["digest"])
            self.assertEqual(self.dump(), baseline)
            result = self.release(slot, review)
            self.assertEqual(
                result,
                {
                    "status": "draft-ready",
                    "effect": "local-draft-only",
                    "recipient": entry["recipient"],
                    "subject": subject,
                    "body": body,
                },
            )
            self.assertEqual(self.release(slot, review), {"status": "changed"})
            self.assertIsNone(slot.view())
        self.assertEqual(self.dump(), baseline)
        for forbidden in (
            subject,
            body,
            self.record["access_token"],
            self.record["subject"],
            self.lead["id"],
        ):
            self.assertNotIn(forbidden, json.dumps(entry))
        self.assertFalse(self.calls)

    def test_masked_queue_eligibility_has_no_recipient_or_provider_dependency(self):
        self.pilot.local_token_store = None
        self.pilot.connector = None
        self.pilot.capabilities = {}
        page = queue.project(self.session, self.session.context_generation(), self.session.generation)
        self.assertEqual(len(page["leads"]), 1)
        self.assertTrue(page["leads"][0]["followup_eligible"])
        self.assertNotIn("test-contact@example.test", json.dumps(page))
        LeadWorkflow(self.store, "owner", self.config | {"allowed_recipients": []}, None)
        page = queue.project(self.session, self.session.context_generation(), self.session.generation)
        self.assertTrue(page["leads"][0]["manageable"])
        self.assertFalse(page["leads"][0]["followup_eligible"])
        self.assertIsNone(self.selection())

    def test_closed_literal_input_and_invalid_binding(self):
        for subject, body in (
            ("", "body"),
            (" ", "body"),
            ("header\nBcc: malicious", "body"),
            ("a" * 201, "body"),
            ("Subject", ""),
            ("Subject", "\x00"),
            ("Subject", "x" * 16001),
            ("Subject", "\ud800"),
        ):
            slot = self.selection()
            self.assertIsNone(self.compose(slot, subject, body), repr((subject, body))[:80])
        self.assertIsNone(self.selection(scope=999))
        self.assertIsNone(self.selection(generation=999))
        self.assertIsNone(self.selection(lead_label=self.lead["id"]))
        slot = self.selection()
        entry = slot.view()
        self.assertIsNone(
            slot.compose(self.session, entry["scope"], entry["generation"], "0" * 64, "Subject", "Body")
        )
        self.assertIsNone(slot.view())

    def test_local_draft_independent_of_google_revision_scope_expiry_and_reconnect(self):
        with patch.object(
            self.tokens, "status", side_effect=AssertionError("no Google authorization inspection needed")
        ):
            slot = self.selection()
            review = self.compose(slot)
            self.tokens.save(
                "owner", self.record | {"scopes": [GMAIL_SEND], "expires_at": self.f.now}, expected_revision=1
            )
            self.assertEqual(self.release(slot, review)["status"], "draft-ready")
            slot = self.selection()
            review = self.compose(slot)
            self.assertTrue(self.tokens.revoke("owner", expected_revision=2))
            # Pending revocation fences the old normal session. Apply the
            # ordinary host journal/epoch change, then a fresh owner session
            # can still compose an entirely local draft without Google.
            self.store.revoke("owner", "google", provider_revision=3)
            self.assertEqual(self.release(slot, review), {"status": "changed"})
            self.session.close()
            self.session = LocalVoiceSession(self.pilot, "owner")
            self.session.local_review_enabled = True
            self.addCleanup(self.session.close)
            slot = self.selection()
            self.assertEqual(self.release(slot, self.compose(slot))["status"], "draft-ready")
        self.assertFalse(self.calls)

    def test_permission_config_and_record_drift_no_stale_release(self):
        slot = self.selection()
        review = self.compose(slot)
        self.store.grant("owner", "gmail.send", {"to": "test-contact@example.test"}, self.f.now + 900)
        self.assertEqual(self.release(slot, review)["status"], "draft-ready")
        slot = self.selection()
        review = self.compose(slot)
        LeadWorkflow(self.store, "owner", self.config | {"allowed_recipients": ["other@example.test"]}, None)
        self.assertEqual(self.release(slot, review), {"status": "changed"})
        self.assertIsNone(self.selection())
        LeadWorkflow(self.store, "owner", self.config, None)
        slot = self.selection()
        review = self.compose(slot)
        # A local workflow proposal created elsewhere retires the draft.
        # The test only makes a synthetic broker record, never dispatches it.
        task = self.workflow.propose_followup(
            self.lead["id"], "Fixture prior", "Fixture prior body", "fixture-prior", reply=False
        )
        baseline = self.dump()
        self.assertEqual(self.release(slot, review), {"status": "changed"})
        self.assertIsNone(self.selection())
        self.assertEqual(self.dump(), baseline)
        self.assertEqual(self.store.task(task["id"])["state"], "waiting")
        self.assertFalse(self.calls)

    def test_private_offline_account_epoch_no_provider_and_expiry(self):
        slot = self.selection()
        review = self.compose(slot)
        self.session.owner_offline = True
        self.assertEqual(self.release(slot, review), {"status": "changed"})
        self.assertIsNone(self.selection())
        self.session.owner_offline = False
        slot = self.selection()
        review = self.compose(slot)
        self.f.now += followup.PROOF_LIFETIME
        self.assertEqual(self.release(slot, review), {"status": "changed"})
        self.pilot.capabilities.pop("gmail.send")
        self.pilot.local_token_store = None
        self.pilot.connector = None
        slot = self.selection()
        self.assertEqual(self.release(slot, self.compose(slot))["status"], "draft-ready")
        slot = self.selection()
        review = self.compose(slot)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertEqual(self.release(slot, review), {"status": "changed"})
        self.assertIsNone(self.selection())
