"""Actual optional recurrence engine -> typed human review -> local planning input."""
import unittest
from tests import test_calendar_admission as h
from tests import test_projection_candidates as f
from imperium.calendar_projection import RUNTIME
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault

@unittest.skipUnless(RUNTIME.exists(),'optional reviewed recurrence runtime unavailable')
class ProjectionFlowTests(unittest.TestCase):
 setUp=h.CalendarAdmissionTests.setUp
 attach=h.CalendarAdmissionTests.attach
 def open(self):
    self.identity,_=self.attach(f._document(f.MASTER,f.MOVE).decode())
    self.result=self.uploads.projection(self.identity,'2026-11-01T00:00:00Z','2026-11-20T00:00:00Z')
    self.instance='synthetic-weekly\n2026-10-26T14:00:00Z'
    self.draft=self.review.open_projection(self.identity,self.result['projection_batch_id'],self.instance)
    return self.draft
 def say(self,text):
    self.draft=self.review.message(self.draft['draft_id'],self.draft['version'],text);return self.draft
 def fill(self):
    for text in ['My synthetic class','class','applies','not required','exact time','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z']:self.say(text)
 def test_instance_evidence_no_automatic_fields_then_confirm_and_dedup(self):
    opened=self.open();store=ReviewedObligations(self.broker)
    self.assertTrue(self.result['review_candidates']);self.assertTrue(all(row['title'] is None for row in self.result['review_candidates']))
    self.assertIsNone(opened['suggested_labels']['title']);self.assertNotIn('use suggested',opened['question'])
    with self.assertRaisesRegex(RuntimeFault,'review-labels-unavailable'):self.say('use suggested title and role')
    self.assertIsNone(opened['human']['role']);self.assertIsNone(opened['human']['start'])
    self.assertEqual(opened['projection']['instance_id'],self.instance)
    self.assertEqual([e['kind'] for e in opened['projection']['evidence']],['master','override'])
    with self.assertRaisesRegex(RuntimeFault,'review-text-phrase'):self.say('confirm review')
    self.fill();self.assertEqual(self.draft['status'],'review-preview');self.assertEqual(store.inspect()['items'],[])
    saved=self.say('confirm review');identifier=saved['receipt']['id']
    self.assertTrue(saved['written']);self.assertEqual(store.read([identifier])['rows'][0]['projection']['instance_id'],self.instance)
    self.assertEqual(len(store.planning_inputs([identifier])['hard']),1)
    # Different window/new draft must reuse the original reviewed instance.
    later=self.uploads.projection(self.identity,'2026-11-02T00:00:00Z','2026-11-20T00:00:00Z')
    self.draft=self.review.open_projection(self.identity,later['projection_batch_id'],self.instance);self.fill()
    repeated=self.say('confirm review');self.assertTrue(repeated['receipt']['idempotent']);self.assertEqual(repeated['receipt']['id'],identifier)
    reopened=self.review.open_projection(self.identity,later['projection_batch_id'],self.instance)
    self.assertTrue(reopened['reused']);self.assertEqual(len(store.inspect()['items']),1)
    self.assertEqual(self.broker.effects(),[]);self.runtime.complete.assert_not_called()
 def test_clear_new_view_and_forget_make_confirmation_stale(self):
    self.open();self.fill();self.uploads.cancel()
    with self.assertRaisesRegex(RuntimeFault,'stale'):self.say('confirm review')
    self.assertEqual(ReviewedObligations(self.broker).inspect()['items'],[])
    result=self.uploads.projection(self.identity,'2026-11-01T00:00:00Z','2026-11-20T00:00:00Z')
    self.draft=self.review.open_projection(self.identity,result['projection_batch_id'],self.instance);self.fill();self.uploads.forget(self.identity,'calendar')
    with self.assertRaisesRegex(RuntimeFault,'stale'):self.say('confirm review')
    self.assertEqual(ReviewedObligations(self.broker).inspect()['items'],[])
