"""Real closed HTTP routes; model output is explicitly mocked synthetic data."""
import json
import unittest
from unittest.mock import Mock
from tests import test_upload_web as helpers
from tests import test_message_review_store as fixtures
from imperium.reviewed_obligations import ReviewedObligations
from imperium.local_model import FixtureCompletion

class MessageReviewHTTPTests(unittest.TestCase):
 setUp=helpers.UploadHTTPTests.setUp
 tearDown=helpers.UploadHTTPTests.tearDown
 post=helpers.UploadHTTPTests.post
 raw=helpers.UploadHTTPTests.raw
 def test_message_candidates_closed_route_and_confirm_only_write(self):
    fixture=fixtures.MessageReviewStoreTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
    content=fixture.snapshot.content.decode();quote=fixture.quote
    p=self.post(dict(cmd='message-prepare',basename='synthetic.json'))[1]
    body=dict(id=p['id'],basename='synthetic.json',chunks=[content],human_selected=True,acknowledged=True)
    self.assertEqual(self.raw(json.dumps(body),path='/api/selected-message')[1]['status'],'attachment-stored')
    complete=Mock(return_value=FixtureCompletion(json.dumps({'candidates':[dict(title='Synthetic reply',role='reply-needed',evidence_id='u0')]}),.1));self.predictor.complete=complete
    self.assertEqual(self.post(dict(cmd='message-candidates',id=p['id'],path='/private/not-read'))[0],400);complete.assert_not_called()
    self.assertEqual(self.raw(json.dumps(dict(cmd='message-candidates',id=p['id'])),path='/api',headers={'X-Imperium-Session':'wrong'})[0],403)
    batch=self.post(dict(cmd='message-candidates',id=p['id']))[1];self.assertEqual(batch['status'],'candidates-only');self.assertIsNone(batch['candidates'][0]['role'])
    draft=self.post(dict(cmd='plan-review-open',attachment_id=p['id'],batch=batch['batch_id'],index=0))[1]
    for text in ['use suggested title and role','reply','conditional','unknown','unresolved']:
        draft=self.post(dict(cmd='plan-review-message',draft_id=draft['draft_id'],version=draft['version'],text=text))[1]
    store=ReviewedObligations(self.server.broker);self.assertEqual(store.inspect()['items'],[])
    draft=self.post(dict(cmd='plan-review-message',draft_id=draft['draft_id'],version=draft['version'],text='confirm review'))[1]
    self.assertTrue(draft['written']);self.assertEqual(len(store.inspect()['items']),1)
    self.post(dict(cmd='message-forget',id=p['id']));self.assertEqual(store.read([draft['receipt']['id']])['rows'],[])
    self.assertEqual(self.server.broker.effects(),[]);self.assertEqual(self.predictor.starts,0)
