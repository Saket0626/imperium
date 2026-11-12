"""Actual loopback human-review dispatch. Synthetic source and predictor only."""
import json
import unittest
from unittest.mock import Mock
from imperium.local_model import FixtureCompletion
from imperium.reviewed_obligations import ReviewedObligations
from tests import test_upload_web as helpers


class ReviewConversationHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw
    body=helpers.UploadHTTPTests.body

    def open_review(self):
        body=self.body(['Synthetic essay due Friday.'])
        self.identity=body['id'];self.raw(json.dumps(body))
        self.predictor.complete=Mock(return_value=FixtureCompletion(json.dumps({'candidates':[{
            'title':'Synthetic essay','role':'assignment-due','time_text':'Friday',
            'quote':'Synthetic essay due Friday.'}]}),.1))
        result=self.post({'cmd':'attachment-candidates','id':self.identity})[1]
        self.open_body={'cmd':'plan-review-open','attachment_id':self.identity,'batch':result['batch_id'],'index':0}
        self.current=self.post(self.open_body)[1]
        self.assertEqual(self.current['status'],'review-drafting')
        return self.current

    def say(self,text):
        body={'cmd':'plan-review-message','draft_id':self.current['draft_id'],'version':self.current['version'],'text':text}
        self.current=self.post(body)[1];return self.current

    def test_exact_fields_preview_confirmation_and_idempotence_without_model(self):
        self.open_review()
        body=dict(self.open_body,human={'title':'not allowed'})
        self.assertEqual(self.post(body)[0],400)
        invalid={'cmd':'plan-review-message','draft_id':self.current['draft_id'],'version':True,'text':'confirm review'}
        self.assertEqual(self.post(invalid)[0],400)
        self.say('use suggested title and role');preview=self.say('keep unresolved')
        self.assertEqual(preview['status'],'review-preview');self.assertFalse(preview['written'])
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        saved=self.say('confirm review')
        self.assertTrue(saved['written']);self.assertFalse(saved['receipt']['schedule_eligible'])
        again=self.say('confirm review');self.assertTrue(again['receipt']['idempotent'])
        self.assertEqual(len(ReviewedObligations(self.server.broker).inspect()['items']),1)
        plan=self.post({'cmd':'reviewed-day-plan'})[1]
        self.assertEqual(plan['tool'],'day.reviewed')
        self.assertIn(saved['draft_id'],plan['data']['ineligible'])
        self.assertEqual(plan['data']['proposal']['blocks'],[])
        self.assertEqual(plan['effects'],[])
        self.predictor.complete.assert_called_once();self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.server.broker.effects(),[])

    def test_clear_forget_and_changed_batch_refuse_late_confirmation(self):
        for operation in ('chat-clear','attachment-forget','new-batch'):
            with self.subTest(operation=operation):
                self.open_review();self.say('use suggested title and role');ready=self.say('keep unresolved')
                if operation=='new-batch':self.post({'cmd':'attachment-candidates','id':self.identity})
                else:
                    body={'cmd':operation}
                    if operation=='attachment-forget':body['id']=self.identity
                    self.post(body)
                result=self.say('confirm review')
                self.assertEqual(result['status'],'rejected')
                self.assertIn('stale',result['reason'])
                self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])

    def test_new_attachment_preparation_invalidates_old_batch_without_duplicate(self):
        self.open_review();self.say('use suggested title and role');self.say('keep unresolved')
        self.say('confirm review')
        self.assertEqual(len(ReviewedObligations(self.server.broker).inspect()['items']),1)
        prepared=self.post({'cmd':'attachment-prepare','basename':'next.txt'})[1]
        self.assertEqual(prepared['status'],'attachment-prepared')
        reopened=self.post(self.open_body)[1]
        self.assertEqual(reopened['status'],'rejected')
        self.assertIn('stale',reopened['reason'])
        self.assertEqual(len(ReviewedObligations(self.server.broker).inspect()['items']),1)
