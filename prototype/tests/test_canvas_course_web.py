"""Actual loopback routes: selected courses and roster to a literal local draft."""
import json,unittest
from tests import test_upload_web as upload_helpers
from tests.test_canvas_course_uploads import wrapper,chunks

class CanvasCourseHTTPTests(unittest.TestCase):
    setUp=upload_helpers.UploadHTTPTests.setUp
    tearDown=upload_helpers.UploadHTTPTests.tearDown
    post=upload_helpers.UploadHTTPTests.post
    raw=upload_helpers.UploadHTTPTests.raw
    def upload(self,kind,raw):
        p=self.post({'cmd':kind+'-prepare','basename':'Synthetic.json'})[1]
        status,r=self.raw(json.dumps(dict(id=p['id'],basename='Synthetic.json',human_selected=True,acknowledged=True,chunks=chunks(raw))),path='/api/selected-'+kind)
        self.assertEqual((status,r['status']),(200,'attachment-stored'));return r
    def workflow(self):
        course=self.upload('canvas-courses',b'[{"id":72,"name":"Accounting"},{"id":71,"name":"Accounting"}]')
        p=self.post({'cmd':'canvas-courses-preview','id':course['id']})[1]
        c=self.post({'cmd':'canvas-course-choose','id':course['id'],'review_id':p['review_id'],'index':1,'human_selected':True})[1]
        self.assertEqual(c['status'],'course-chosen')
        roster=self.upload('canvas-roster',wrapper())
        r=self.post({'cmd':'canvas-instructors-preview','id':roster['id'],'choice_id':c['choice_id']})[1]
        self.assertEqual(r['status'],'canvas-roster-claims')
        p=self.post({'cmd':'contact-preview','id':roster['id'],'kind':'canvas-roster'})[1]
        b=self.post({'cmd':'contact-bind','id':roster['id'],'kind':'canvas-roster','review_id':p['review_id'],'index':0,'human_selected':True,'acknowledged':True})[1]
        self.assertEqual(b['status'],'contact-bound');return course,roster,b
    def test_real_routes_preserve_course_choice_and_user_body_without_model_or_account_effect(self):
        course,roster,b=self.workflow();body='Literal user words about Wednesday.'
        status,d=self.post({'cmd':'local-draft','id':roster['id'],'kind':'canvas-roster','binding_id':b['binding_id'],'body':body})
        self.assertEqual((status,d['status']),(200,'local-draft'));self.assertEqual(d['body'],body)
        self.assertEqual(d['to_claim'],'teacher@example.test');self.assertEqual(d['chosen_course']['course_id'],'71')
        self.assertEqual(d['course_source']['sha256'],course['sha256']);self.assertEqual(d['source']['sha256'],roster['sha256'])
        self.assertFalse(d['account_write']);self.assertFalse(d['send_capable']);self.assertEqual(self.predictor.starts,0);self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.server.broker.effects(),[])
    def test_new_upload_paths_use_existing_auth_exact_path_framing_and_closed_commands(self):
        for kind in ['canvas-courses','canvas-roster']:
            path='/api/selected-'+kind
            self.assertEqual(self.raw('{}',path,{'X-Imperium-Session':'wrong'})[0],403)
            self.assertEqual(self.raw('{}',path+'?x')[0],404)
            self.assertEqual(self.raw(b' '*131073,path)[0],400)
        self.assertEqual(self.post({'cmd':'canvas-course-choose','id':'x','review_id':'y','index':0,'human_selected':True,'send':True})[0],400)
        self.assertEqual(self.post({'cmd':'canvas-course-choose','id':'x','review_id':'y','index':True,'human_selected':True})[0],400)
        self.assertEqual(self.server.broker.effects(),[])
    def test_clear_and_forget_invalidate_pair_but_preserve_excluded_source_history(self):
        course,roster,b=self.workflow();request={'cmd':'local-draft','id':roster['id'],'kind':'canvas-roster','binding_id':b['binding_id'],'body':'body'}
        self.post({'cmd':'chat-clear'});self.assertEqual(self.post(request)[1]['status'],'rejected')
        self.post({'cmd':'canvas-courses-forget','id':course['id']})
        items=self.post({'cmd':'canvas-courses-list'})[1]['items'];self.assertEqual(len(items),1);self.assertFalse(items[0]['eligible'])
        self.assertEqual(self.post(request)[1]['status'],'rejected')

if __name__=='__main__':unittest.main()
