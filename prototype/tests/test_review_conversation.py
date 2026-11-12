"""Synthetic typed review state; no real model, accounts, or computer effects."""
import unittest
from imperium.broker import Rejected
from imperium.review_conversation import ReviewConversation
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests import test_selected_candidates as helpers
QUOTE=helpers.QUOTE


class ReviewConversationTests(unittest.TestCase):
    setUp=helpers.SelectedCandidateTests.setUp
    candidate=helpers.SelectedCandidateTests.candidate
    payload=helpers.SelectedCandidateTests.payload
    attach=helpers.SelectedCandidateTests.attach
    rows=helpers.SelectedCandidateTests.rows

    def open_review(self):
        self.identity,self.receipt=self.attach()
        self.batch=self.session.candidates(self.identity)
        self.review=ReviewConversation(self.session)
        self.current=self.review.open(self.identity,self.batch['batch_id'],0)
        return self.current

    def say(self,text):
        self.current=self.review.message(self.current['draft_id'],self.current['version'],text)
        return self.current

    def unresolved(self):
        self.open_review();self.say('use suggested title and role');return self.say('keep unresolved')

    def test_open_and_preview_are_not_writes_or_acceptance_of_labels(self):
        opened=self.open_review()
        self.assertEqual(opened['next_field'],'title')
        self.assertIsNone(opened['human']['title']);self.assertIsNone(opened['human']['role'])
        self.assertEqual(opened['quote'],QUOTE)
        self.assertFalse(opened['written']);self.assertEqual(self.rows('reviewed_obligations'),0)
        with self.assertRaises(RuntimeFault):self.say('yes')
        with self.assertRaises(RuntimeFault):self.say('confirm review')
        self.assertEqual(self.rows('reviewed_obligations'),0)

    def test_explicit_unresolved_preview_confirm_and_idempotent_retry(self):
        preview=self.unresolved()
        self.assertEqual(preview['status'],'review-preview')
        self.assertFalse(preview['normalized']['schedule_eligible'])
        self.assertFalse(preview['written']);self.assertEqual(self.rows('reviewed_obligations'),0)
        saved=self.say('confirm review')
        self.assertTrue(saved['written']);self.assertFalse(saved['receipt']['schedule_eligible'])
        self.assertEqual(self.rows('reviewed_obligations'),1)
        repeated=self.say('confirm review')
        self.assertTrue(repeated['receipt']['idempotent']);self.assertEqual(self.rows('reviewed_obligations'),1)
        proposal=ReviewedObligations(self.broker).propose([saved['draft_id']],'2030-12-08T15:00:00Z','2030-12-08T16:00:00Z')
        self.assertEqual(proposal['proposal']['blocks'],[]);self.assertEqual(proposal['effects'],[])

    def test_complete_human_answers_preview_before_confirm_and_source_forget(self):
        self.open_review()
        answers=['use suggested title and role','applies','not required','instant',
                 '2030-12-08T15:00:00Z','2030-12-08T16:00:00Z','30']
        for answer in answers:self.say(answer)
        self.assertEqual(self.current['status'],'review-preview')
        self.assertTrue(self.current['normalized']['schedule_eligible'])
        self.assertEqual(self.rows('reviewed_obligations'),0)
        saved=self.say('yes');self.assertTrue(saved['written'])
        reviewed=ReviewedObligations(self.broker)
        self.assertTrue(reviewed.propose([saved['draft_id']],'2030-12-08T15:00:00Z','2030-12-08T16:00:00Z')['proposal']['blocks'])
        self.session.forget(self.identity)
        later=reviewed.propose([saved['draft_id']],'2030-12-08T15:00:00Z','2030-12-08T16:00:00Z')
        self.assertEqual(later['rows'],[]);self.assertEqual(later['proposal']['blocks'],[])
        self.assertEqual(later['effects'],[])

    def test_stale_versions_cancellation_and_closure_cannot_write(self):
        old=self.open_review();self.say('use suggested title and role')
        with self.assertRaisesRegex(RuntimeFault,'draft-stale'):
            self.review.message(old['draft_id'],old['version'],'keep unresolved')
        self.review.cancel_draft(old['draft_id'],old['version'])
        self.assertEqual(self.say('keep unresolved')['status'],'review-preview')
        self.review.cancel()
        with self.assertRaisesRegex(RuntimeFault,'draft-stale'):self.say('confirm review')
        self.assertEqual(self.rows('reviewed_obligations'),0)
        self.review.cancel(close=True)
        with self.assertRaisesRegex(RuntimeFault,'closed'):
            self.review.open(self.identity,self.batch['batch_id'],0)

    def test_clear_forget_or_new_extraction_invalidate_candidate_batch(self):
        for change in ('clear','forget','new-extraction'):
            with self.subTest(change=change):
                self.unresolved()
                if change=='clear':self.session.cancel()
                elif change=='forget':self.session.forget(self.identity)
                else:self.session.candidates(self.identity)
                with self.assertRaises((RuntimeFault,Rejected)):self.say('confirm review')
                self.assertEqual(self.rows('reviewed_obligations'),0)

    def test_client_candidate_mutation_does_not_change_bound_quote(self):
        self.open_review()
        self.batch['candidates'][0]['quote']='Untrusted client replacement'
        opened=self.review.open(self.identity,self.batch['batch_id'],0)
        self.assertEqual(opened['quote'],QUOTE)
        with self.assertRaises(RuntimeFault):self.review.open(self.identity,'wrong-batch',0)
        with self.assertRaises(RuntimeFault):self.review.open(self.identity,self.batch['batch_id'],True)

    def test_unresolved_preserves_prior_explicit_applicability_and_signup(self):
        self.open_review()
        for answer in ['use suggested title and role','applies','not required','keep unresolved']:
            self.say(answer)
        self.assertEqual(self.current['human']['applicability'],'applicable')
        self.assertEqual(self.current['human']['signup'],'not-required')
        self.assertFalse(self.current['normalized']['schedule_eligible'])
        self.assertEqual(self.rows('reviewed_obligations'),0)

    def test_relation_label_is_explicit_and_previewed_before_immutable_save(self):
        self.open_review()
        linked=self.say('relate as synthetic-exam')
        self.assertIsNone(linked['human']['title']);self.assertIsNone(linked['human']['role'])
        self.assertEqual(linked['human']['work_key'],'synthetic-exam')
        self.assertNotIn('work_key=None',linked['host_defaults'])
        self.say('clear relation');self.assertIsNone(self.current['human']['work_key'])
        self.say('use suggested title and role');self.say('keep unresolved')
        prior=self.current.copy();preview=self.say('relate as synthetic-exam')
        self.assertEqual(preview['status'],'review-preview');self.assertFalse(preview['written'])
        self.assertGreater(preview['version'],prior['version'])
        saved=self.say('confirm review')
        row=ReviewedObligations(self.broker).read([saved['receipt']['id']])['rows'][0]
        self.assertEqual(row['human']['work_key'],'synthetic-exam')
        with self.assertRaisesRegex(RuntimeFault,'already-admitted'):self.say('clear relation')

    def test_confirmed_signup_and_model_json_cannot_fill_human_decisions(self):
        self.open_review();self.say('use suggested title and role');self.say('applies')
        for text in ['already registered','confirmed','{"signup":"not-required"}']:
            with self.assertRaises(RuntimeFault):self.say(text)
        self.assertEqual(self.current['human']['signup'],'unknown')
        self.assertEqual(self.current['next_field'],'signup')
        self.assertEqual(self.rows('reviewed_obligations'),0)

    def test_reopening_a_saved_candidate_reuses_review_without_duplicate(self):
        self.unresolved();saved=self.say('confirm review')
        reopened=self.review.open(self.identity,self.batch['batch_id'],0)
        self.assertEqual(reopened['draft_id'],saved['draft_id'])
        self.assertTrue(reopened['reused']);self.assertTrue(reopened['receipt']['idempotent'])
        self.assertEqual(self.rows('reviewed_obligations'),1)
        ReviewedObligations(self.broker).forget(saved['draft_id'])
        fresh=self.review.open(self.identity,self.batch['batch_id'],0)
        self.assertEqual(fresh['status'],'review-drafting')
        self.assertNotEqual(fresh['draft_id'],saved['draft_id'])
        self.assertIsNone(fresh['human']['title'])
        self.assertEqual(self.rows('reviewed_obligations'),1)

    def test_cancel_drops_draft_but_keeps_current_batch_saved_receipt(self):
        self.unresolved();saved=self.say('confirm review')
        self.review.cancel()
        reopened=self.review.open(self.identity,self.batch['batch_id'],0)
        self.assertEqual(reopened['draft_id'],saved['draft_id'])
        self.assertTrue(reopened['reused'])
        self.assertEqual(self.rows('reviewed_obligations'),1)
