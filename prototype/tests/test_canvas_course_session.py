"""Explicit course choice and two current sources guard local drafts."""
import hashlib,json,tempfile,unittest
from unittest.mock import Mock,patch
from imperium.broker import Broker,Rejected,database
from imperium.selected_uploads import UploadSession
from imperium.runtime import RuntimeFault
from tests.test_canvas_course_uploads import wrapper,chunks,resources

class CanvasCourseSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.runtime=Mock();self.s=UploadSession(self.b,self.runtime);self.addCleanup(self.s.close)
    def upload(self,kind,raw):
        p=self.s.prepare('supplied.json',kind)
        return self.s.admit(p['id'],p['filename'],chunks(raw),True,True,kind)
    def choose(self):
        self.course=self.upload('canvas-courses',b'[{"id":72,"name":"Accounting"},{"id":"71","name":"Accounting"}]')
        p=self.s.course_preview(self.course['id'])
        c=self.s.course_choose(self.course['id'],p['review_id'],1,True)
        self.assertEqual(c['course']['course_id'],'71');return c
    def bound(self):
        c=self.choose();self.roster=self.upload('canvas-roster',wrapper())
        self.s.instructor_preview(self.roster['id'],c['choice_id'])
        p=self.s.contact_preview(self.roster['id'],'canvas-roster')
        return self.s.contact_bind(self.roster['id'],'canvas-roster',p['review_id'],0,True,True)
    def test_expected_roster_preparation_preserves_explicit_choice_and_literal_draft(self):
        b=self.bound();d=self.s.local_draft(self.roster['id'],'canvas-roster',b['binding_id'],'My words — next Wednesday.')
        self.assertEqual(d['to_claim'],'teacher@example.test');self.assertEqual(d['body'],'My words — next Wednesday.')
        self.assertFalse(d['send_capable']);self.assertFalse(d['account_write']);self.assertEqual(self.b.effects(),[]);self.assertEqual(self.runtime.mock_calls,[])
        self.assertNotIn('teacher@example.test',repr(self.s._course_choice));self.assertNotIn('teacher@example.test',repr(self.s._roster_review))
    def test_no_name_autoselection_wrong_index_and_one_shot_review(self):
        r=self.upload('canvas-courses',b'[{"id":71},{"id":72}]');p=self.s.course_preview(r['id'])
        for i,flag in [(True,True),(2,True),(0,1),(0,False)]:
            with self.assertRaises(RuntimeFault):self.s.course_choose(r['id'],p['review_id'],i,flag)
        self.s.course_choose(r['id'],p['review_id'],1,True)
        with self.assertRaises(RuntimeFault):self.s.course_choose(r['id'],p['review_id'],0,True)
    def test_instructor_and_contact_steps_require_current_selected_course_and_matching_roster(self):
        c=self.choose();parts=resources();parts[0]=parts[0].replace('71','72');parts[1]=parts[1].replace('71','72')
        r=self.upload('canvas-roster',wrapper(parts))
        with self.assertRaisesRegex(RuntimeFault,'mismatch'):self.s.instructor_preview(r['id'],c['choice_id'])
        with self.assertRaises(RuntimeFault):self.s.contact_preview(r['id'],'canvas-roster')
    def test_cancel_unrelated_prepare_and_new_preview_clear_old_binding(self):
        for action in ['cancel','prepare','preview','forget']:
            with self.subTest(action=action):
                self.setUp();b=self.bound()
                if action=='cancel':self.s.cancel()
                elif action=='prepare':self.s.prepare('other.txt','text')
                elif action=='preview':self.s.course_preview(self.course['id'])
                else:self.s.forget(self.course['id'],'canvas-courses')
                with self.assertRaises((RuntimeFault,Rejected)):self.s.local_draft(self.roster['id'],'canvas-roster',b['binding_id'],'body')
    def test_either_source_revoke_and_final_pair_race_refuse_and_drop_contact(self):
        for side in ['course','roster','final-race']:
            with self.subTest(side=side):
                self.setUp();b=self.bound()
                if side=='final-race':
                    real=self.b.validate_source_pair
                    def race(a,z):self.b.revoke(self.course['grant_id']);real(a,z)
                    with patch.object(self.b,'validate_source_pair',side_effect=race):
                        with self.assertRaises((RuntimeFault,Rejected)):self.s.local_draft(self.roster['id'],'canvas-roster',b['binding_id'],'body')
                else:
                    self.b.revoke((self.course if side=='course' else self.roster)['grant_id'])
                    with self.assertRaises((RuntimeFault,Rejected)):self.s.local_draft(self.roster['id'],'canvas-roster',b['binding_id'],'body')
                self.assertIsNone(self.s.contacts._binding)
    def test_changed_course_bytes_behind_review_refuses_and_no_model_branch(self):
        c=self.choose();raw=b'[{"id":71,"name":"Changed"}]'
        with self.b.ownership(),database(self.b.task_path) as db:
            db.execute('UPDATE sources SET content=?,sha256=? WHERE id=?',(raw,hashlib.sha256(raw).hexdigest(),self.course['source_id']))
        with self.assertRaises(RuntimeFault):self.upload('canvas-roster',wrapper())
        with self.assertRaisesRegex(RuntimeFault,'contact-kind'):self.s.model_draft('x','y','canvas-roster','z','purpose')
        self.assertEqual(self.runtime.mock_calls,[])

if __name__=='__main__':unittest.main()
