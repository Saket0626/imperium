"""Durable local owner-authored email draft and fresh separately approved send."""

from copy import deepcopy
import unittest
from unittest.mock import patch
from imperium.pilot import studio_mail_drafts as d, local_review
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import GMAIL_SEND
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_local_review import LocalReviewTests

EDIT = {"to": "other@example.test", "subject": "Edited subject", "body": "Literal <note>\nDon't change this."}


class MailDraftTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        self.reopen()
        self.source = f.propose()
        self.review = local_review.prepare(f.session, self.source)
        self.assertIsNotNone(self.review)
        self.before = deepcopy(f.http.calls)

    def reopen(self):
        self.f.session.close()
        self.f.session = LocalVoiceSession(
            self.f.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)

    def context(self):
        return self.f.session, self.f.session.context_generation(), self.f.session.generation

    def save(self):
        draft = d.save(*self.context(), self.source, self.review["digest"])
        self.assertIsNotNone(draft)
        self.assertEqual(self.store.task(self.source)["state"], "cancelled")
        self.assertEqual(self.store.task(self.source)["error"], "saved-as-local-draft")
        self.assertEqual(draft["payload"], self.review["arguments"])
        self.assertEqual(self.f.http.calls, self.before)
        self.assertNotIn("send", draft["status"])
        return draft

    def turn(self, text):
        with patch.object(self.f.model, "respond", side_effect=AssertionError("model called")):
            return self.f.turn(text)

    def proposal(self, draft):
        answer = self.turn(d.command(draft["id"], draft["digest"]))
        a = answer["action_id"]
        self.assertIsNotNone(a, answer)
        v = local_review.prepare(self.f.session, a)
        self.assertEqual(v["arguments"], draft["payload"])
        self.assertEqual(self.store.task(a)["state"], "proposed")
        self.assertFalse(self.store.approve("owner", a))
        return a, v

    def test_save_reopen_edit_exact_fresh_review_one_send(self):
        old = self.save()
        self.assertEqual(d.save(*self.context(), self.source, self.review["digest"]), old)
        self.assertEqual(
            local_review.approve(self.f.session, self.source, self.review["digest"]), "unavailable"
        )
        self.reopen()
        self.assertEqual(d.browse(*self.context())["drafts"], [old])
        new = d.change(*self.context(), old["id"], old["digest"], EDIT)
        self.assertEqual(new["revision"], 2)
        self.assertIsNone(d.change(*self.context(), old["id"], old["digest"], EDIT))
        self.assertIsNone(self.turn(d.command(old["id"], old["digest"]))["action_id"])
        a, v = self.proposal(new)
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "review-pending")
        self.assertIsNone(d.change(*self.context(), new["id"], new["digest"], EDIT))
        self.assertEqual(self.f.http.calls, self.before)
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        actual = self.f.http.parsed("sent1")
        self.assertEqual(str(actual["To"]), EDIT["to"])
        self.assertEqual(str(actual["Subject"]), EDIT["subject"])
        self.assertEqual(actual.get_body().get_content().replace("\r\n", "\n").rstrip("\n"), EDIT["body"])
        self.assertEqual(self.f.http.send_count, 1)
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "sent")
        self.assertIsNone(self.turn(d.command(new["id"], new["digest"]))["action_id"])
        self.assertFalse(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.f.http.send_count, 1)

    def test_save_crash_after_source_retire_rolls_back(self):
        with patch.object(d.secrets, "token_hex", side_effect=ProviderError("fixture-crash")):
            self.assertIsNone(d.save(*self.context(), self.source, self.review["digest"]))
        self.assertEqual(self.store.task(self.source)["state"], "proposed")
        self.assertEqual(d.browse(*self.context())["drafts"], [])
        self.save()

    def test_cancelled_review_can_reopen_but_uncertain_cannot(self):
        draft = self.save()
        a, v = self.proposal(draft)
        self.assertTrue(local_review.cancel(self.f.session, a, v["digest"]))
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "draft")
        a, v = self.proposal(draft)
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "approved")
        self.f.http.fail_verify = True
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "uncertain")
        self.assertEqual(self.f.http.send_count, 1)
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "uncertain")
        self.assertIsNone(self.turn(d.command(draft["id"], draft["digest"]))["action_id"])
        self.assertEqual(self.f.http.send_count, 1)

    def test_tampered_sent_receipt_never_claims_verified_or_reopens(self):
        from imperium.pilot.store import encode

        draft = self.save()
        a, v = self.proposal(draft)
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "sent")
        corrupted = self.store.task(a)["result"]
        corrupted["data"]["to"] = "wrong@example.test"
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(corrupted), a))
        self.assertEqual(d.browse(*self.context())["drafts"][0]["status"], "uncertain")
        self.assertIsNone(self.turn(d.command(draft["id"], draft["digest"]))["action_id"])
        self.assertEqual(self.f.http.send_count, 1)

    def test_grant_revoked_no_send_saved_copy_remains(self):
        draft = self.save()
        a, v = self.proposal(draft)
        self.assertEqual(local_review.approve(self.f.session, a, v["digest"]), "approved")
        old = self.f.tokens.load("owner")
        self.f.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != GMAIL_SEND]})
        local_review.run_approved(self.f.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, self.before)
        self.assertFalse(d.browse(*self.context())["gmail_review_available"])
        self.assertEqual(d.browse(*self.context())["drafts"][0]["payload"], draft["payload"])

    def test_delete_clears_only_local_copy_and_stale_replay_refused(self):
        draft = self.save()
        self.assertEqual(
            d.change(*self.context(), draft["id"], draft["digest"], delete=True),
            {"deleted": True, "id": draft["id"]},
        )
        self.assertEqual(d.browse(*self.context())["drafts"], [])
        self.assertIsNone(self.turn(d.command(draft["id"], draft["digest"]))["action_id"])
        self.assertEqual(self.f.http.calls, self.before)
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT payload FROM studio_mail_drafts WHERE id=?", (draft["id"],)).fetchone()[0]
            )
        self.assertEqual(self.store.task(self.source)["args"]["arguments"], draft["payload"])

    def test_owner_route_change_purges_copy(self):
        draft = self.save()
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT payload FROM studio_mail_drafts WHERE id=?", (draft["id"],)).fetchone()[0]
            )
        self.assertIsNone(d.browse(*self.context()))

    def test_retired_source_masked_only_for_reasoning_even_after_delete(self):
        before = str(self.store.history("owner", for_reasoning=True))
        self.assertIn("recipient@example.test", before)
        draft = self.save()
        for value in draft["payload"].values():
            self.assertNotIn(value, str(self.store.history("owner", for_reasoning=True)))
        self.assertIn("recipient@example.test", str(self.store.history("owner", for_reasoning=False)))
        self.assertEqual(
            d.change(*self.context(), draft["id"], draft["digest"], delete=True),
            {"deleted": True, "id": draft["id"]},
        )
        for value in draft["payload"].values():
            self.assertNotIn(value, str(self.store.history("owner", for_reasoning=True)))
        self.assertIn("recipient@example.test", str(self.store.history("owner", for_reasoning=False)))

    def test_source_erasure_triggers_purge(self):
        draft = self.save()
        with self.store.db() as db:
            db.execute(
                "INSERT INTO privacy_jobs(id,account_id,scope,state,updated,result) VALUES('fixture','owner','fixture','complete',?,'{}')",
                (self.f.now,),
            )
            db.execute("INSERT INTO privacy_items VALUES('fixture','owner',?,'task')", (self.source,))
        self.assertEqual(d.browse(*self.context())["drafts"], [])
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT payload FROM studio_mail_drafts WHERE id=?", (draft["id"],)).fetchone()[0]
            )

    def test_save_cannot_retire_approved_or_expired_source(self):
        self.assertEqual(local_review.approve(self.f.session, self.source, self.review["digest"]), "approved")
        self.assertIsNone(d.save(*self.context(), self.source, self.review["digest"]))
        self.assertEqual(self.store.task(self.source)["state"], "waiting")
        self.assertEqual(self.f.http.calls, self.before)
