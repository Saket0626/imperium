"""Synthetic runtime output crosses the real message/review/store flow."""
import json
import unittest
from imperium.local_model import FixtureCompletion
from imperium.review_conversation import ReviewConversation
from imperium.runtime import RuntimeFault
from tests import test_message_review_store as helpers

class MessageReviewFlowTests(unittest.TestCase):
 setUp=helpers.MessageReviewStoreTests.setUp
 def complete(self):
    return FixtureCompletion(json.dumps({'candidates':[dict(title='Synthetic reply',role='reply-needed',evidence_id='u0')]}),.1)
 def test_explicit_review_preserves_condition_and_unknowns_without_timed_planning(self):
    self.runtime.complete.return_value=self.complete()
    batch=self.upload.candidates(self.identity,'message');row=batch['candidates'][0]
    self.assertEqual(batch['selection_profile'],'gmail-whole-plain-part-selection-v2')
    self.assertIsNone(row['time_text']);self.assertEqual(row['quote'],self.quote)
    self.assertIsNone(row['role']);self.assertEqual(row['suggested_role'],'reply-needed')
    self.assertEqual(row['citation']['basis'],'gmail-decoded-part-v1');self.assertFalse(row['schedule_eligible'])
    self.assertEqual(self.store.inspect()['items'],[])
    review=ReviewConversation(self.upload);draft=review.open(self.identity,batch['batch_id'],0)
    self.assertIsNone(draft['suggested_labels']['role']);self.assertIsNone(draft['human']['deadline'])
    for text in ['use suggested title and role','reply','conditional','unknown','unresolved']:
        draft=review.message(draft['draft_id'],draft['version'],text)
    self.assertEqual(draft['status'],'review-preview');self.assertEqual(self.store.inspect()['items'],[])
    saved=review.message(draft['draft_id'],draft['version'],'confirm review')
    row=self.store.read([saved['receipt']['id']])['rows'][0]
    self.assertEqual(row['quote'],self.quote);self.assertEqual(row['human']['applicability'],'contingent');self.assertEqual(row['human']['signup'],'unknown')
    self.assertEqual(self.store.planning_inputs([row['id']])['work'],[]);self.assertEqual(self.broker.effects(),[])
    self.upload.message_preview(self.identity)
    with self.assertRaises(RuntimeFault) as stopped:review.message(draft['draft_id'],draft['version'],'confirm review')
    self.assertIn(str(stopped.exception),['review-candidate-stale','review-draft-stale'])
 def test_forget_during_extraction_cannot_publish_or_write(self):
    def revoke(*args,**kwargs):
        self.upload.forget(self.identity,'message');return self.complete()
    self.runtime.complete.side_effect=revoke
    from imperium.broker import Rejected
    from imperium.runtime import RuntimeFault
    with self.assertRaises((Rejected,RuntimeFault)):self.upload.candidates(self.identity,'message')
    self.assertEqual(self.store.inspect()['items'],[]);self.assertEqual(self.broker.effects(),[])
 def test_invalid_selection_does_not_retry_legacy_or_publish(self):
    self.runtime.complete.return_value=FixtureCompletion(json.dumps({'candidates':[
        dict(title='Wrong reference',role='reply-needed',evidence_id='u999')]}),.1)
    with self.assertRaisesRegex(RuntimeFault,'selection-unknown-evidence'):
        self.upload.candidates(self.identity,'message')
    self.assertEqual(self.runtime.complete.call_count,1)
    self.assertEqual(self.store.inspect()['items'],[])
 def test_large_whole_part_uses_existing_exact_span_profile_once(self):
    from tests import test_message_obligations as source_helpers
    quote='If enrolled, reply Friday.'
    body='Synthetic background. '*40+quote
    content=source_helpers._resource(source_helpers._plain(body)).decode()
    prepared=self.upload.prepare('long-synthetic.json','message')
    self.upload.admit(prepared['id'],'long-synthetic.json',source_helpers._chunks(content.encode()),True,True,'message')
    self.runtime.complete.return_value=FixtureCompletion(json.dumps({'candidates':[
        dict(title='Reply',role='reply-needed',time_text='Friday',quote=quote,part_path='payload')]}),.1)
    result=self.upload.candidates(prepared['id'],'message')
    self.assertEqual(result['selection_profile'],'gmail-model-quoted-span-v1')
    self.assertEqual(result['candidates'][0]['quote'],quote)
    self.assertEqual(self.runtime.complete.call_count,1)
    self.assertIn('"parts":',self.runtime.complete.call_args.args[0])
    self.assertEqual(self.store.inspect()['items'],[])
 def test_shared_passage_tasks_require_separate_explicit_confirmations(self):
    from tests import test_message_obligations as source_helpers
    body='If enrolled, reply about boats Friday. If assigned, reply about lab Monday.'
    content=source_helpers._resource(source_helpers._plain(body)).decode()
    prepared=self.upload.prepare('two-requests.json','message')
    self.upload.admit(prepared['id'],'two-requests.json',source_helpers._chunks(content.encode()),True,True,'message')
    self.runtime.complete.return_value=FixtureCompletion(json.dumps({'candidates':[
        dict(title=title,role='reply-needed',evidence_id='u0') for title in ['Reply about boats','Reply about lab']]}),.1)
    batch=self.upload.candidates(prepared['id'],'message')
    self.assertEqual(len(batch['candidates']),2)
    self.assertEqual(self.store.inspect()['items'],[])
    review=ReviewConversation(self.upload);saved=[]
    for index in range(2):
        draft=review.open(prepared['id'],batch['batch_id'],index)
        self.assertEqual(draft['quote'],body)
        for text in ['use suggested title and role','reply','conditional','unknown','unresolved']:
            draft=review.message(draft['draft_id'],draft['version'],text)
        self.assertEqual(draft['status'],'review-preview')
        self.assertEqual(len(self.store.inspect()['items']),index)
        saved.append(review.message(draft['draft_id'],draft['version'],'confirm review')['receipt']['id'])
    self.assertNotEqual(saved[0],saved[1])
    rows=self.store.read(saved)['rows']
    self.assertEqual({row['human']['title'] for row in rows},{'Reply about boats','Reply about lab'})
    self.assertTrue(all(row['quote']==body for row in rows))
    self.assertTrue(all(row['human']['applicability']=='contingent' for row in rows))
    self.assertEqual(self.store.planning_inputs(saved)['work'],[])
    self.assertEqual(self.broker.effects(),[])
