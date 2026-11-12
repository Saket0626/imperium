"""Current scoped acquisitions -> role evidence; synthetic clients, no network."""
import hashlib
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from imperium.broker import Broker,database
from imperium.canvas_account_sources import CanvasAccountSources
from imperium.canvas_instructor_sources import current_instructor_evidence
from imperium.canvas_instructors import canvas_instructor_claims
from imperium.canvas_read import CanvasReadPage,_path
from imperium.runtime import RuntimeFault

ORIGIN='https://school.example.edu'

class InstructorSourcesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.fetches=[]
        self.resources={'course':{'id':71,'name':'Supplied Accounting','course_code':'ACC'},
            'teacher-enrollments':[{'id':1,'course_id':71,'user_id':9,'type':'TeacherEnrollment','role':'Lecturer','enrollment_state':'active','course_section_id':12},
                                   {'id':2,'course_id':71,'user_id':9,'type':'TeacherEnrollment','role':'Lecturer','enrollment_state':'inactive','course_section_id':13}],
            'teacher-users':[{'id':9,'name':'Synthetic Instructor','email':'prof@example.com'}]}
        self.s=self.session();self.issue();self.ids=self.acquire()
    def session(self,origin=ORIGIN,account='42'):
        test=self
        class Client:
            def __init__(self,origin,current,credential):self.origin,self.current,self.credential=origin,current,credential
            def read(self,operation,course_id,*,cancel):
                path=_path(operation,course_id)
                assert self.current(self.origin,operation,path)
                self.credential(self.origin);test.fetches.append(operation)
                return CanvasReadPage(self.origin,operation,path,json.dumps(test.resources[operation]).encode())
            def close(self):pass
        return CanvasAccountSources(self.b,origin,account,lambda *a:'SYNTHETIC',_client=Client)
    def issue(self,s=None):
        s=s or self.s
        return s.issue([dict(operation=x,course_id=71) for x in self.resources],expected_generation=s.snapshot()['generation'],
            human_confirmed=True,allow_read=True,allow_storage=True)
    def acquire(self,s=None):
        s=s or self.s
        return {label:s.read(op,71,cancel=threading.Event())['source_id'] for label,op in
            [('course','course'),('enrollments','teacher-enrollments'),('users','teacher-users')]}
    def evidence(self,ids=None,event=None):return current_instructor_evidence(self.s,71,self.ids if ids is None else ids,threading.Event() if event is None else event)
    def test_current_three_source_role_section_email_claims_and_no_new_fetch(self):
        before=list(self.fetches);out=self.evidence()
        self.assertEqual(self.fetches,before);self.assertEqual(len(out['sources']),3)
        rows=out['claims']['teacher_enrollments'];self.assertEqual(len(rows),2)
        self.assertEqual([r['fields']['course_section_id']['value'] for r in rows],['12','13'])
        self.assertEqual(rows[0]['person']['email']['value'],'prof@example.com')
        self.assertIn('date-applicability',out['claims']['unresolved'])
        self.assertEqual(out['account_identity'],'configured-unverified')
        for flag in ['contact_verified','recipient_bound','send_capable','schedule_eligible','account_write']:self.assertIs(out[flag],False)
        self.assertIsNone(out['time']);self.assertEqual(out['effects'],[])
        for label,w in out['sources'].items():
            self.assertEqual(w['sha256'],hashlib.sha256(self.b.source_snapshot(w['source_id']).content).hexdigest())
    def test_missing_optional_email_remains_missing_not_login_fallback(self):
        self.resources['teacher-users'][0].pop('email');self.resources['teacher-users'][0]['login_id']='guess@example.com'
        self.ids=self.acquire();out=self.evidence()
        self.assertEqual(out['claims']['teacher_enrollments'][0]['person']['email'],{'state':'missing'})
        self.assertNotIn('guess@example.com',repr(out))
    def test_swapped_labels_duplicate_ids_wrong_course_and_fixture_cannot_enter(self):
        bad=dict(self.ids);bad['users'],bad['enrollments']=bad['enrollments'],bad['users']
        with self.assertRaises(RuntimeFault):self.evidence(bad)
        bad=dict(self.ids);bad['users']=bad['enrollments']
        with self.assertRaises(RuntimeFault):self.evidence(bad)
        with self.assertRaises(RuntimeFault):current_instructor_evidence(self.s,72,self.ids,threading.Event())
        self.b.grant('fixture','source-fixture');self.b.register_source('selected:fake',b'[]','canvas-api-response-v1','fixture')
        bad=dict(self.ids);bad['users']='selected:fake'
        with self.assertRaises(RuntimeFault):self.evidence(bad)
    def test_other_account_origin_or_same_account_other_session_sources_refused(self):
        for origin,account in [(ORIGIN,'43'),('https://other.example.edu','42'),(ORIGIN,'42')]:
            other=self.session(origin,account);self.issue(other);foreign=self.acquire(other)
            with self.assertRaises(RuntimeFault):self.evidence(foreign)
    def test_revoke_renew_expiry_forget_epoch_and_recovery_invalidate(self):
        for change in [lambda:self.s.revoke(),lambda:self.issue(),lambda:self.s.forget(self.ids['users']),
                       lambda:self.sql('UPDATE canvas_api_permits SET expires=0'),
                       lambda:self.sql("UPDATE meta SET value='new' WHERE key='epoch'"),
                       lambda:self.sql("UPDATE meta SET value='1' WHERE key='recovery_required'")]:
            change()
            with self.assertRaises(RuntimeFault):self.evidence()
            self.sql("UPDATE meta SET value='0' WHERE key='recovery_required'")
            self.issue();self.ids=self.acquire()
    def sql(self,statement):
        with self.b.ownership(),database(self.b.task_path) as db:db.execute(statement)
    def test_cancel_revoke_and_generation_change_during_join_never_publish(self):
        for stop in ['event','revoke','renew']:
            event=threading.Event()
            def held(*args):
                result=canvas_instructor_claims(*args)
                if stop=='event':event.set()
                elif stop=='revoke':self.s.revoke()
                else:self.issue()
                return result
            with patch('imperium.canvas_instructor_sources.canvas_instructor_claims',side_effect=held):
                with self.assertRaises(RuntimeFault):self.evidence(event=event)
            if stop!='event':self.issue();self.ids=self.acquire()
    def test_source_changed_during_join_and_private_error_opaque(self):
        def mutate(*args):
            result=canvas_instructor_claims(*args)
            with self.b.ownership(),database(self.b.task_path) as db:
                sid=self.ids['course'];raw=b'{"id":71,"name":"Changed"}';digest=hashlib.sha256(raw).hexdigest()
                db.execute('UPDATE sources SET content=?,sha256=? WHERE id=?',(raw,digest,sid))
                meta=json.loads(db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',(sid,)).fetchone()[0]);meta['sha256']=digest
                db.execute('UPDATE source_acquisitions SET metadata=? WHERE source_id=?',(json.dumps(meta),sid))
            return result
        with patch('imperium.canvas_instructor_sources.canvas_instructor_claims',side_effect=mutate):
            with self.assertRaises(RuntimeFault):self.evidence()
        with patch('imperium.canvas_instructor_sources.canvas_instructor_claims',side_effect=ValueError('PRIVATE_CANARY')):
            try:self.evidence()
            except RuntimeFault as e:
                self.assertEqual(str(e),'canvas-instructor-sources-unavailable');self.assertIsNone(e.__context__)
            else:self.fail('refusal expected')
    def test_nonexact_event_bad_shape_and_preset_cancellation(self):
        event=threading.Event();event.set()
        for bad in [event,None,True]:
            with self.assertRaises(RuntimeFault):current_instructor_evidence(self.s,71,self.ids,bad)
        for bad in [{},dict(self.ids,extra='x'),dict(self.ids,course=3)]:
            with self.assertRaises(RuntimeFault):self.evidence(bad)

if __name__=='__main__':unittest.main()
