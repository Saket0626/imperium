"""Real loopback HTTP quote chain and cancellation, no account or model."""
import json,unittest
from imperium.source_quote_request import request_body
from tests import test_canvas_course_web as helpers
from tests.test_canvas_quote_request import SOURCE

class CanvasQuoteHTTPTests(unittest.TestCase):
    setUp=helpers.CanvasCourseHTTPTests.setUp
    tearDown=helpers.CanvasCourseHTTPTests.tearDown
    post=helpers.CanvasCourseHTTPTests.post
    raw=helpers.CanvasCourseHTTPTests.raw
    upload=helpers.CanvasCourseHTTPTests.upload
    workflow=helpers.CanvasCourseHTTPTests.workflow
    def flow(self):
        name='Supplied Homework 11.txt';p=self.post(dict(cmd='attachment-prepare',basename=name))[1]
        status,w=self.raw(json.dumps(dict(id=p['id'],basename=name,chunks=[SOURCE],human_selected=True,acknowledged=True)))
        self.assertEqual(status,200);self.assertEqual(w['status'],'attachment-stored')
        course,roster,b=self.workflow()
        return w,course,roster,dict(cmd='local-quote-draft',wording_id=w['id'],recipient_id=roster['id'],recipient_kind='canvas-roster',binding_id=b['binding_id'],purpose='Explain this complete problem.')
    def test_quote_route_current_three_sources_and_model_route_still_refuses(self):
        w,course,roster,body=self.flow()
        self.post(dict(cmd='attachment-list'))
        status,out=self.post(body);self.assertEqual((status,out['status']),(200,'local-quote-draft'))
        self.assertEqual(out['wording']['body'],request_body(body['purpose'],SOURCE));self.assertEqual(out['course_source']['sha256'],course['sha256'])
        self.assertEqual(out['recipient']['source']['sha256'],roster['sha256']);self.assertFalse(out['send_capable'])
        self.assertEqual(self.post(dict(body,cmd='local-model-draft'))[1]['status'],'rejected')
        self.assertEqual(self.post(dict(body,to='attacker@example.test'))[0],400)
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.server.broker.effects(),[])
    def test_clear_stop_and_each_forget_refuse_without_erasing_history(self):
        for action in ['chat-clear','model-stop','wording','course','roster']:
            with self.subTest(action=action):
                w,c,r,body=self.flow()
                if action in ('chat-clear','model-stop'):self.post(dict(cmd=action))
                else:
                    row,cmd={'wording':(w,'attachment-forget'),'course':(c,'canvas-courses-forget'),'roster':(r,'canvas-roster-forget')}[action]
                    self.post(dict(cmd=cmd,id=row['id']))
                out=self.post(body)[1];self.assertEqual(out['status'],'rejected');self.assertNotIn(SOURCE,json.dumps(out))
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.server.broker.effects(),[])

if __name__=='__main__':unittest.main()
