"""Actual loopback projection review route; no private calendar, model or effect."""
import json
import unittest
from tests import test_upload_web as helpers
from tests import test_projection_candidates as f
from imperium.calendar_projection import RUNTIME
from imperium.reviewed_obligations import ReviewedObligations

@unittest.skipUnless(RUNTIME.exists(),'optional reviewed recurrence runtime unavailable')
class ProjectionReviewHTTPTests(unittest.TestCase):
 setUp=helpers.UploadHTTPTests.setUp
 tearDown=helpers.UploadHTTPTests.tearDown
 post=helpers.UploadHTTPTests.post
 raw=helpers.UploadHTTPTests.raw
 def test_closed_route_and_typed_review_remain_unwritten_until_confirmation(self):
    p=self.post({'cmd':'calendar-prepare','basename':'synthetic.ics'})[1];content=f._document(f.MASTER,f.MOVE).decode()
    body=dict(id=p['id'],basename='synthetic.ics',human_selected=True,acknowledged=True,chunks=[content[i:i+1024] for i in range(0,len(content),1024)])
    self.assertEqual(self.raw(json.dumps(body),path='/api/selected-calendar')[1]['status'],'attachment-stored')
    projection=self.post(dict(cmd='calendar-project',id=p['id'],start='2026-11-01T00:00:00Z',end='2026-11-20T00:00:00Z'))[1]
    request=dict(cmd='projection-review-open',attachment_id=p['id'],batch=projection['projection_batch_id'],instance_id='synthetic-weekly\n2026-10-26T14:00:00Z')
    self.assertEqual(self.post(dict(request,index=0))[0],400)
    self.assertEqual(self.raw(json.dumps(request),path='/api',headers={'X-Imperium-Session':'wrong'})[0],403)
    draft=self.post(request)[1];self.assertEqual(draft['status'],'review-drafting');self.assertIsNone(draft['human']['start'])
    self.assertIsNone(draft['suggested_labels']['title']);self.assertNotIn('use suggested',draft['question'])
    for text in ['My synthetic class','class','applies','not required','exact time','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z']:
        draft=self.post(dict(cmd='plan-review-message',draft_id=draft['draft_id'],version=draft['version'],text=text))[1]
    self.assertEqual(draft['status'],'review-preview');store=ReviewedObligations(self.server.broker);self.assertEqual(store.inspect()['items'],[])
    draft=self.post(dict(cmd='plan-review-message',draft_id=draft['draft_id'],version=draft['version'],text='confirm review'))[1]
    self.assertTrue(draft['written']);self.assertEqual(len(store.inspect()['items']),1)
    self.post(dict(cmd='calendar-forget',id=p['id']));self.assertEqual(store.read([draft['receipt']['id']])['rows'],[])
    self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
