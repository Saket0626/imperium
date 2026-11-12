"""Actual loopback calendar admission framing; synthetic bytes only."""
import json
import unittest
from tests import test_upload_web as helpers
from tests.test_calendar_admission import calendar
from imperium.web import UPLOAD_BODY_CAP


class CalendarHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def body(self):
        prepared=self.post({'cmd':'calendar-prepare','basename':'synthetic.ics'})[1]
        return dict(id=prepared['id'],basename='synthetic.ics',human_selected=True,acknowledged=True,chunks=[calendar()])

    def test_dedicated_path_headers_parser_refusal_and_no_model(self):
        body=self.body()
        self.assertEqual(self.raw(json.dumps(body))[1]['reason'],'attachment-canceled')
        self.assertEqual(self.raw(json.dumps(body),path='/api/selected-calendar?x')[0],404)
        self.assertEqual(self.raw(json.dumps(body),path='/api/selected-calendar',headers={'X-Imperium-Session':'wrong'})[0],403)
        bad=dict(body,chunks=[calendar().replace('\r\n','\n')])
        self.assertEqual(self.raw(json.dumps(bad),path='/api/selected-calendar')[1]['reason'],'attachment-calendar-framing')
        self.assertEqual(self.post({'cmd':'calendar-list'})[1]['items'],[])
        saved=self.raw(json.dumps(body),path='/api/selected-calendar')[1]
        self.assertEqual(saved['kind'],'calendar');self.assertTrue(saved['eligible'])
        self.assertEqual(self.post({'cmd':'attachment-list'})[1]['items'],[])
        result=self.post({'cmd':'calendar-candidates','id':body['id']})[1]
        self.assertEqual(len(result['candidates']),1);self.assertEqual(result['coverage'],'complete')
        self.assertIsNone(result['candidates'][0]['role'])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.raw(b' '*(UPLOAD_BODY_CAP+1),path='/api/selected-calendar')[0],400)
        self.assertEqual(self.raw(b' '*8193,path='/api')[0],400)

    def test_clear_and_forget_invalidate_review_and_replay(self):
        body=self.body();self.raw(json.dumps(body),path='/api/selected-calendar')
        found=self.post({'cmd':'calendar-candidates','id':body['id']})[1]
        opened=self.post({'cmd':'plan-review-open','attachment_id':body['id'],'batch':found['batch_id'],'index':0})[1]
        self.assertEqual(opened['status'],'review-drafting')
        self.post({'cmd':'chat-clear'})
        stale=self.post({'cmd':'plan-review-preview','draft_id':opened['draft_id'],'version':opened['version']})[1]
        self.assertEqual(stale['reason'],'review-draft-stale')
        self.assertTrue(self.post({'cmd':'calendar-list'})[1]['items'][0]['eligible'])
        self.post({'cmd':'calendar-forget','id':body['id']})
        self.assertFalse(self.post({'cmd':'calendar-list'})[1]['items'][0]['eligible'])
        self.assertEqual(self.post({'cmd':'calendar-candidates','id':body['id']})[1]['reason'],'attachment-excluded')
        self.assertEqual(self.server.broker.effects(),[])
