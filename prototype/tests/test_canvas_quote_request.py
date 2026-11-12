"""Three current selected sources, one local full-source request, no inference."""
from dataclasses import replace
import hashlib,json,threading,unittest
from unittest.mock import patch
from imperium.broker import Rejected,database
from imperium.runtime import RuntimeFault
from imperium.source_quote_request import request_body
from tests import test_canvas_course_session as helpers
from tests.test_canvas_course_uploads import chunks

SOURCE='\ufeffSupplied problem: café e\u0301\r\nUncertain condition remains.\r\n'

class CanvasQuoteTests(unittest.TestCase):
    setUp=helpers.CanvasCourseSessionTests.setUp
    def upload(self,kind,raw):
        name='Homework 11 (supplied).txt' if kind=='text' else 'Supplied.json'
        p=self.s.prepare(name,kind)
        return self.s.admit(p['id'],p['filename'],chunks(raw),True,True,kind)
    choose=helpers.CanvasCourseSessionTests.choose
    bound=helpers.CanvasCourseSessionTests.bound
    def flow(self,raw=None):
        self.wording=self.upload('text',raw or SOURCE.encode())
        self.binding=self.bound()
        return self.quote
    def quote(self,purpose='  Explain the uncertain condition.  '):
        return self.s.quoted_draft(self.wording['id'],self.roster['id'],'canvas-roster',self.binding['binding_id'],purpose)
    def test_complete_source_utf8_request_three_witnesses_listing_and_repeat_no_model(self):
        self.flow();self.s.inspect('text');real=self.b.validate_sources
        with patch.object(self.b,'validate_sources',wraps=real) as check:
            out=self.quote();again=self.quote()
        self.assertEqual(check.call_count,2)
        self.assertEqual([x.source_id for x in check.call_args.args],[self.course['source_id'],self.roster['source_id'],self.wording['source_id']])
        self.assertEqual(out['wording']['body'],request_body('  Explain the uncertain condition.  ',SOURCE))
        self.assertEqual(again['wording'],out['wording'])
        self.assertEqual(out['recipient']['candidate']['quote'],'teacher@example.test')
        self.assertEqual(out['course_source']['sha256'],self.course['sha256'])
        self.assertEqual(out['wording']['evidence'][0]['quote'].encode(),SOURCE.encode())
        self.assertEqual(out['effects'],[]);self.assertFalse(out['send_capable']);self.assertFalse(out['account_write'])
        self.assertEqual(self.runtime.mock_calls,[]);self.assertEqual(self.b.effects(),[])
    def test_invalid_purpose_complete_source_bounds_and_model_refusal(self):
        for purpose in ['', ' ', 'é'*257, 'x\0y']:
            with self.subTest(purpose=repr(purpose)):
                self.flow()
                with self.assertRaises(RuntimeFault):self.quote(purpose)
                self.assertIsNone(self.s._course_choice);self.assertIsNone(self.s.contacts._binding)
        self.flow(b'x'*5000);self.assertEqual(len(self.quote('é'*256)['wording']['evidence'][0]['quote']),5000)
        self.flow(b'x'*5001)
        with self.assertRaisesRegex(RuntimeFault,'quote-source-bound'):self.quote()
        self.flow()
        with self.assertRaisesRegex(RuntimeFault,'contact-kind'):
            self.s.model_draft(self.wording['id'],self.roster['id'],'canvas-roster',self.binding['binding_id'],'Explain')
        self.assertEqual(self.runtime.mock_calls,[])
    def test_non_text_wording_receipt_and_forged_qualification_refuse(self):
        self.flow();actual=self.s.store.receipt
        with patch.object(self.s.store,'receipt',side_effect=lambda _:dict(actual(self.wording['id']),source_id=self.roster['source_id'],sha256=self.roster['sha256'])):
            with self.assertRaises(RuntimeFault):self.quote()
        self.flow();real=self.s.quoting.draft
        def forged(*a):
            r=real(*a);r['qualifications']=[dict(r['evidence'][0],citation=dict(r['evidence'][0]['citation'],store_epoch='old'))];return r
        with patch.object(self.s.quoting,'draft',side_effect=forged):
            with self.assertRaises(RuntimeFault):self.quote()
    def test_each_final_source_revoke_and_event_or_binding_cancel_refuse(self):
        for action in ['course','roster','wording','event','binding']:
            with self.subTest(action=action):
                self.flow();real=self.b.validate_sources
                def race(*snaps):
                    if action in ('course','roster','wording'):self.b.revoke(getattr(self,action)['grant_id'])
                    elif action=='event':self.s._turn_cancel.set()
                    else:self.s.contacts.cancel()
                    real(*snaps)
                with patch.object(self.b,'validate_sources',side_effect=race):
                    with self.assertRaises((Rejected,RuntimeFault)):self.quote()
                self.assertIsNone(self.s.contacts._binding);self.assertIsNone(self.s._course_choice)
    def test_every_invalidating_action_drops_old_choice(self):
        for action in ['cancel','forget-course','forget-roster','forget-wording','prepare','preview','contact-preview','read','tutor']:
            with self.subTest(action=action):
                self.flow()
                if action=='cancel':self.s.cancel()
                elif action.startswith('forget-'):
                    name=action[7:];row=getattr(self,name);self.s.forget(row['id'],{'course':'canvas-courses','roster':'canvas-roster','wording':'text'}[name])
                elif action=='prepare':self.s.prepare('Unrelated.txt')
                elif action=='preview':self.s.course_preview(self.course['id'])
                elif action=='contact-preview':self.s.contact_preview(self.roster['id'],'canvas-roster')
                else:
                    reader=self.s.answers if action=='read' else self.s.tutoring
                    with patch.object(reader,'answer' if action=='read' else 'begin',side_effect=RuntimeFault('fixture-stop')):
                        with self.assertRaises(RuntimeFault):self.s.answer(self.wording['id'],'Explain') if action=='read' else self.s.tutor(self.wording['id'],'Explain')
                with self.assertRaises((RuntimeFault,Rejected)):self.quote()
    def test_cancel_during_unlocked_read_refuses_late_result(self):
        self.flow();entered=threading.Event();release=threading.Event();out=[];real=self.s.quoting.draft
        def held(*a):
            result=real(*a);entered.set();self.assertTrue(release.wait(3));return result
        def run():
            try:out.append(self.quote())
            except Exception as e:out.append(e)
        with patch.object(self.s.quoting,'draft',side_effect=held):
            worker=threading.Thread(target=run);worker.start();self.assertTrue(entered.wait(2));self.s.cancel();release.set();worker.join(3)
        self.assertFalse(worker.is_alive());self.assertIsInstance(out[0],RuntimeFault)
    def test_bounded_validator_distinct_types_exact_key_and_content_one_ownership(self):
        self.flow();snaps=[self.b.source_snapshot(x['source_id']) for x in [self.course,self.roster,self.wording]]
        real=self.b.ownership
        with patch.object(self.b,'ownership',wraps=real) as lock:
            self.b.validate_sources(*snaps);self.assertEqual(lock.call_count,1)
        self.b.validate_sources(*snaps[:2])
        for bad in [[],snaps[:1],snaps+[snaps[0]],[snaps[0],snaps[0]],[snaps[0],{}]]:
            with self.assertRaises(Rejected):self.b.validate_sources(*bad)
        for changes in [dict(generation=9),dict(store_epoch='old'),dict(sha256='0'*64),dict(content=b'changed')]:
            with self.assertRaises(Rejected):self.b.validate_sources(snaps[0],snaps[1],replace(snaps[2],**changes))
        # Preserve the older API's same-source recipient/wording use case.
        self.b.validate_source_pair(snaps[0],snaps[0])

if __name__=='__main__':unittest.main()
