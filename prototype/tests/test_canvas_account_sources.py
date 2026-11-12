"""Scoped acquisition/admission tests; synthetic clients, no account/network."""
import dataclasses
import json
import tempfile
import threading
import unittest
import uuid
from imperium.broker import Broker, Busy, Rejected, database
from imperium.canvas_account_sources import CanvasAccountSources, PROFILE
from imperium.canvas_read import CanvasReadClient, CanvasReadPage, _path

ORIGIN='https://school.example.edu'

class AccountSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.calls=[];self.hook=lambda:None
        self.content=b'{"id":71,"name":"SYNTHETIC course"}'
        self.creds=[];self.closed=0
        test=self
        class Client:
            def __init__(self,origin,current,credential):
                self.origin,self.current,self.credential=origin,current,credential
            def read(self,operation,course_id,*,cancel):
                path=_path(operation,course_id)
                if not self.current(self.origin,operation,path):raise ValueError('not current')
                self.credential(self.origin)
                test.calls.append((operation,path))
                test.hook()
                return CanvasReadPage(self.origin,operation,path,test.content)
            def close(self):test.closed+=1
        self.factory=Client
        self.s=CanvasAccountSources(self.b,ORIGIN,'42',self.credential,_client=Client)
    def credential(self,origin,account):
        self.creds.append((origin,account));return 'SYNTHETIC_ONLY'
    def issue(self,session=None,gen=None):
        s=session or self.s
        return s.issue([{'operation':'course','course_id':71}],expected_generation=s.snapshot()['generation'] if gen is None else gen,
            human_confirmed=True,allow_read=True,allow_storage=True)
    def read(self,event=None):return self.s.read('course',71,cancel=event or threading.Event())
    def count(self):
        with database(self.b.task_path) as db:return db.execute('SELECT count(*) FROM sources').fetchone()[0]
    def test_disabled_and_closed_scope_no_credential_or_fetch(self):
        self.assertEqual(self.s.snapshot()['phase'],'disabled')
        with self.assertRaises(Rejected):self.read()
        self.assertEqual((self.calls,self.creds),([],[]))
        self.s.close()
        with self.assertRaises(Rejected):self.issue()
    def test_explicit_flags_closed_scope_and_generation(self):
        base=dict(expected_generation=0,human_confirmed=True,allow_read=True,allow_storage=True)
        for flag in ['human_confirmed','allow_read','allow_storage']:
            args=dict(base);args[flag]=1
            with self.assertRaises(Rejected):self.s.issue([{'operation':'course','course_id':71}],**args)
        for scope in [[],[{'operation':'send','course_id':71}],[{'operation':'course','course_id':71,'extra':1}],
                      [{'operation':'course','course_id':71}]*2]:
            with self.assertRaises(ValueError):self.s.issue(scope,**base)
        self.issue()
        with self.assertRaises(Rejected):self.issue(gen=0)
        with self.assertRaises(AttributeError):self.s.origin='https://other.example.edu'
    def test_assignment_discovery_cannot_be_granted_as_a_retained_api_source(self):
        scope=[{'operation':'course-assignments','course_id':71}]
        with self.assertRaisesRegex(Rejected,'canvas scope refused'):
            self.s.issue(scope,expected_generation=0,human_confirmed=True,allow_read=True,allow_storage=True)
        self.assertEqual(self.s.snapshot()['generation'],0)
        self.assertEqual((self.calls,self.creds,self.count()),([],[],0))

    def test_typed_source_current_snapshot_no_fixture_or_action_authority(self):
        self.issue();r=self.read();snap=self.b.source_snapshot(r['source_id'])
        self.assertEqual(snap.content,self.content);self.assertEqual(snap.revision,PROFILE)
        self.assertEqual(self.creds,[(ORIGIN,'42')]);self.assertEqual(r['account_identity'],'configured-unverified')
        self.assertEqual(r['effects'],[])
        for k in ['contact_verified','recipient_bound','send_capable','schedule_eligible']:self.assertIs(r[k],False)
        with self.assertRaises(Rejected):self.b.grant('bad','canvas-api-read')
        with self.assertRaises(Rejected):self.b.register_source('bad',b'{}',PROFILE,r['grant_id'])
        self.assertEqual(self.closed,1)
    def test_out_of_scope_and_malformed_response_never_admit(self):
        self.issue()
        with self.assertRaises(Rejected):self.s.read('course',72,cancel=threading.Event())
        self.assertEqual(self.creds,[])
        for content in [b'{"id":72}',b'[]',b'not json',b'{"id":71,"id":71}',b'x'*65537]:
            self.content=content
            with self.assertRaisesRegex(Rejected,'^canvas source read refused$'):self.read()
        self.assertEqual(self.count(),0)
    def test_revoke_renew_cancel_and_external_revoke_during_fetch(self):
        self.issue()
        for stop in [lambda:self.s.revoke(),lambda:self.issue(),lambda:self.b.revoke(self.s._grant)]:
            if self.s.snapshot()['phase']!='active':self.issue()
            self.hook=stop
            with self.assertRaises(Rejected):self.read()
            self.assertEqual(self.count(),0)
        self.issue();event=threading.Event();self.hook=event.set
        with self.assertRaises(Rejected):self.read(event)
        self.assertEqual(self.count(),0)
    def test_registration_before_factory_callback_and_close_cleanup(self):
        def factory(*args):
            self.s.revoke();return self.factory(*args)
        self.s._client=factory;self.issue()
        with self.assertRaises(Rejected):self.read()
        self.assertEqual(self.calls,[]);self.assertEqual(self.creds,[]);self.assertEqual(self.closed,1)
        self.assertEqual(self.s._reads,{})
    def test_expiry_renewal_and_epoch_change_never_revive_old_sources(self):
        self.issue();r=self.read()
        with database(self.b.task_path) as db:db.execute('UPDATE canvas_api_permits SET expires=0')
        with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
        self.issue();r2=self.read()
        with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
        with database(self.b.task_path) as db:db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        with self.assertRaises(Rejected):self.b.source_snapshot(r2['source_id'])
        with self.assertRaises(Rejected):self.read()
        self.issue();self.read()
        with self.assertRaises(Rejected):self.b.source_snapshot(r2['source_id'])
    def test_per_source_forget_after_revoke_is_exclusion_not_purge(self):
        self.issue();r=self.read();other=CanvasAccountSources(self.b,ORIGIN,'42',self.credential,_client=self.factory)
        with self.assertRaises(Rejected):other.forget(r['source_id'])
        self.s.revoke();self.assertEqual(self.s.forget(r['source_id'])['purge'],'not-run')
        with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
        with database(self.b.task_path) as db:
            self.assertEqual(db.execute('SELECT content FROM sources WHERE id=?',(r['source_id'],)).fetchone()[0],self.content)
    def test_metadata_tamper_and_content_hash_fail_closed(self):
        self.issue();r=self.read()
        with database(self.b.task_path) as db:original=db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0]
        for key,value in [('origin','https://other.example.edu'),('account_id','43'),('parent_generation',True),
                          ('store_epoch','wrong'),('sha256','0'*64),('profile','source-fixture'),('request_path','/bad')]:
            meta=json.loads(original);meta[key]=value
            with database(self.b.task_path) as db:db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(meta),))
            with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
        with database(self.b.task_path) as db:
            db.execute('UPDATE source_acquisitions SET metadata=?',(original,));db.execute('UPDATE sources SET content=?',(b'changed',))
        with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
    def test_busy_revoke_does_not_claim_database_revoked(self):
        self.issue();r=self.read()
        with self.b.ownership():
            with self.assertRaises(Busy):self.s.revoke()
        self.assertFalse(self.s._active)
        self.assertEqual(self.b.source_snapshot(r['source_id']).content,self.content)
        self.s.revoke()
        with self.assertRaises(Rejected):self.b.source_snapshot(r['source_id'])
    def test_callback_errors_are_opaque_and_no_admission(self):
        self.issue()
        def private():raise RuntimeError('PRIVATE_CANARY_TOKEN')
        self.hook=private
        try:self.read()
        except Rejected as error:
            self.assertEqual(str(error),'canvas source read refused');self.assertIsNone(error.__context__)
        else:self.fail('expected refusal')
        self.assertEqual(self.count(),0);self.assertEqual(self.s._reads,{})
    def test_api_read_storage_does_not_authorize_brief_or_tutor_model(self):
        from unittest.mock import Mock
        from imperium.source_answers import SourceAnswers
        from imperium.source_tutor import SourceTutor
        from imperium.runtime import RuntimeFault
        self.issue();r=self.read();runtime=Mock()
        for reader in [SourceAnswers(self.b,runtime),SourceTutor(self.b,runtime)]:
            with self.assertRaisesRegex(RuntimeFault,'^canvas-model-disabled$'):
                reader.answer(r['source_id'],'explain',threading.Event())
        runtime.complete.assert_not_called()
    def test_real_client_composition_and_credential_revoke_before_transport(self):
        transports=[]
        def factory(origin,current,credential):
            return CanvasReadClient(origin,current,credential,_transport=lambda *args:(transports.append(args) or (200,'application/json',None,self.content)))
        self.s._client=factory;self.issue();r=self.read()
        self.assertEqual(len(transports),1);self.assertEqual(transports[0][:3],(ORIGIN,'/api/v1/courses/71','SYNTHETIC_ONLY'))
        self.assertEqual(self.b.source_snapshot(r['source_id']).content,self.content)
        def revoked(origin,account):
            self.s.revoke();return 'SYNTHETIC_ONLY'
        self.s._credential=revoked
        with self.assertRaises(Rejected):self.read()
        self.assertEqual(len(transports),1);self.assertEqual(self.count(),1)
    def test_recovery_required_and_preset_or_nonexact_events(self):
        self.issue()
        event=threading.Event();event.set()
        for bad in [event,None,True,object()]:
            with self.assertRaises(Rejected):self.s.read('course',71,cancel=bad)
        with database(self.b.task_path) as db:db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        with self.assertRaises(Rejected):self.read()
        with self.assertRaises(Rejected):self.issue()
        self.assertEqual(self.calls,[]);self.assertEqual(self.count(),0)
    def test_held_overlap_cap_same_event_and_old_failure_preserves_new_grant(self):
        self.issue();entered=threading.Event();release=threading.Event();errors=[];event=threading.Event()
        def hold():entered.set();self.assertTrue(release.wait(3))
        self.hook=hold
        def run():
            try:self.read(event)
            except Rejected:errors.append('refused')
        t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(2))
        try:
            with self.assertRaises(Rejected):self.read(event)
            self.issue();self.hook=lambda:None
            current=self.read()
        finally:release.set();t.join(3)
        self.assertFalse(t.is_alive());self.assertEqual(errors,['refused'])
        self.assertEqual(self.b.source_snapshot(current['source_id']).content,self.content)
        self.assertEqual(self.s.snapshot()['phase'],'active');self.assertEqual(self.count(),1)

if __name__=='__main__':unittest.main()
