import hashlib,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from imperium.broker import Broker,Busy
from imperium.runtime import RuntimeFault
from tools.owned_state import StateLease,inspect_state
from tools.state_schema import schema_digest,PROFILE
from tools.state_compatibility import CATALOG_PROFILE
from tools.state_quarantine_closed import quarantine_closed_pair


class ClosedQuarantineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name).resolve()/'state';self.release='a'*64
        self.lease=StateLease(self.path,self.release);self.ticket=self.lease.create();self.addCleanup(self.lease.close)
        self.b=Broker(self.path,clock=lambda:100);self.b.grant('booking','booking-fixture')
        t=self.b.prepare(dict(venue='PRIVATE synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200);self.b.admit(t['id']);self.b.issue(t['id'])
        from imperium.local_user_memory import LocalUserMemory
        LocalUserMemory(self.b).save('goal','PRIVATE retained note')
        self.b.grant('source','source-fixture');self.b.register_source('audit',b'PRIVATE retained source','v1','source')
        self.inputs='b'*64;dbs=[]
        try:
            for p in (self.b.task_path,self.b.provider_path):
                db=sqlite3.connect(p);dbs.append(db);db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
            data=dict(profile=CATALOG_PROFILE,schema_profile=PROFILE,inputs_sha256=self.inputs,tasks=[schema_digest(dbs[0])],provider=schema_digest(dbs[1]))
            self.raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode();self.sha=hashlib.sha256(self.raw).hexdigest()
        finally:
            for db in dbs:db.close()

    def run_quarantine(self):return quarantine_closed_pair(self.lease,self.raw,self.sha,self.inputs)
    def rows(self,path,sql):
        db=sqlite3.connect(path)
        try:
            c=db.execute(sql)
            try:return c.fetchall()
            finally:c.close()
        finally:db.close()
    def snapshot(self):return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.path.iterdir() if p.is_file()}

    def test_actual_commit_holds_locks_active_before_writes_and_never_marks_clean(self):
        from tools.state_quarantine_pair import quarantine_store_pair
        before=self.rows(self.b.provider_path,'SELECT * FROM effects')
        def checked(*args):
            self.assertEqual(self.lease._read()[0]['phase'],'active')
            with self.assertRaises(Busy):
                with self.b.ownership():pass
            return quarantine_store_pair(*args)
        with patch('tools.state_quarantine_closed.quarantine_store_pair',side_effect=checked):r=self.run_quarantine()
        self.assertEqual(before,self.rows(self.b.provider_path,'SELECT * FROM effects'))
        self.assertEqual(self.rows(self.b.task_path,'SELECT desired FROM tasks'),[('revoked',)])
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])
        self.assertEqual(r['journal_phase'],'active');self.assertFalse(r['ready_to_start']);self.assertNotIn('PRIVATE',repr(r))
        self.lease.close();ticket=inspect_state(self.path,self.release);self.assertEqual(ticket['phase'],'active')
        with StateLease(self.path,self.release) as other:
            with self.assertRaises(RuntimeFault):other.adopt(ticket)

    def test_wrong_catalog_refuses_without_journal_or_data_mutation(self):
        before=self.snapshot()
        with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):quarantine_closed_pair(self.lease,self.raw,'0'*64,self.inputs)
        self.assertEqual(before,self.snapshot());self.assertEqual(self.lease._ticket(),self.ticket)

    def test_sidecar_busy_lock_and_missing_db_refuse_before_active(self):
        side=self.path/'tasks.sqlite3-wal';side.write_bytes(b'PRIVATE')
        with self.assertRaises(RuntimeFault):self.run_quarantine()
        side.unlink()
        with self.b.ownership():
            with self.assertRaises(RuntimeFault):self.run_quarantine()
        self.b.provider_path.unlink()
        with self.assertRaises(RuntimeFault):self.run_quarantine()
        self.assertFalse(self.b.provider_path.exists());self.assertEqual(self.lease._ticket(),self.ticket)

    def test_failure_after_active_rolls_back_db_but_keeps_active_poisoned(self):
        before=self.rows(self.b.task_path,'SELECT * FROM grants')
        with patch('tools.state_quarantine_closed.quarantine_store_pair',side_effect=RuntimeFault('PRIVATE')):
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-outcome-unknown$'):self.run_quarantine()
        self.assertTrue(self.lease._poisoned);self.assertEqual(self.lease._read()[0]['phase'],'active')
        self.assertEqual(before,self.rows(self.b.task_path,'SELECT * FROM grants'))
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])
        with self.assertRaises(RuntimeFault):self.run_quarantine()

    def test_interrupt_after_active_propagates_with_journal_active(self):
        with patch('tools.state_quarantine_closed.quarantine_store_pair',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.run_quarantine()
        self.assertTrue(self.lease._poisoned);self.assertEqual(self.lease._read()[0]['phase'],'active')
        with self.b.ownership():pass

    def test_present_conflict_preserved_without_replay(self):
        db=sqlite3.connect(self.b.task_path)
        try:db.execute("UPDATE tasks SET outcome='admitted',issued=0,receipt=NULL");db.commit()
        finally:db.close()
        before=self.rows(self.b.provider_path,'SELECT * FROM effects');self.run_quarantine()
        self.assertEqual(before,self.rows(self.b.provider_path,'SELECT * FROM effects'))
        self.assertEqual(self.rows(self.b.task_path,'SELECT outcome,issued,receipt FROM tasks'),[('admitted',0,None)])

    def test_content_and_actual_canvas_permit_rows_survive_closed_quarantine(self):
        from imperium.canvas_account_sources import CanvasAccountSources
        def forbidden(*args):raise AssertionError('no account/client access')
        session=CanvasAccountSources(self.b,'https://school.example.edu','42',forbidden,_client=forbidden)
        session.issue([dict(operation='course',course_id=71)],expected_generation=0,
                      human_confirmed=True,allow_read=True,allow_storage=True)
        tables=['sources','local_user_statements','canvas_api_permits']
        before={t:self.rows(self.b.task_path,'SELECT * FROM '+t) for t in tables}
        self.run_quarantine()
        self.assertEqual(before,{t:self.rows(self.b.task_path,'SELECT * FROM '+t) for t in tables})
        self.assertEqual(session.snapshot()['phase'],'disabled')

    def test_same_bytes_file_replacement_during_reads_refuses_before_active(self):
        import shutil
        from tools.state_preflight import _fresh_connection
        swapped=[]
        def opened(path,stack):
            db=_fresh_connection(path,stack)
            if not swapped:
                copy=self.path/'replacement';shutil.copyfile(self.b.task_path,copy)
                copy.replace(self.b.task_path);swapped.append(True)
            return db
        with patch('tools.state_quarantine_closed._fresh_connection',side_effect=opened):
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):self.run_quarantine()
        self.assertEqual(swapped,[True]);self.assertEqual(self.lease._ticket(),self.ticket)
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

    def assert_write_policy_refuses(self,change):
        real=sqlite3.connect;opened=[];statements=[]
        def connect(*args,**kwargs):
            db=real(*args,**kwargs)
            if '?mode=rw' in str(args[0]):
                opened.append(db);change(db);db.set_trace_callback(statements.append)
            return db
        with patch('tools.state_quarantine_closed.sqlite3.connect',side_effect=connect):
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-outcome-unknown$'):self.run_quarantine()
        self.assertEqual(len(opened),1)
        self.assertNotIn('BEGIN IMMEDIATE',statements)
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])
        self.assertTrue(self.lease._poisoned);self.assertEqual(self.lease._read()[0]['phase'],'active')
        for db in opened:
            with self.assertRaises(sqlite3.ProgrammingError):db.execute('SELECT 1')

    def test_write_synchronous_off_refuses_before_begin(self):
        self.assert_write_policy_refuses(lambda db:db.execute('PRAGMA synchronous=OFF').close())

    def test_write_memory_journal_refuses_without_changing_mode(self):
        self.assert_write_policy_refuses(lambda db:db.execute('PRAGMA journal_mode=MEMORY').close())

    def test_write_registered_length_override_refuses_before_begin(self):
        self.assert_write_policy_refuses(lambda db:db.create_function('length',1,lambda value:len(value) if value is not None else None))

    def test_write_extra_synchronous_is_accepted_without_downgrade(self):
        real=sqlite3.connect;observed=[]
        def connect(*args,**kwargs):
            db=real(*args,**kwargs)
            if '?mode=rw' in str(args[0]):
                db.execute('PRAGMA synchronous=EXTRA').close()
                c=db.execute('PRAGMA synchronous')
                try:observed.append(c.fetchone()[0])
                finally:c.close()
            return db
        with patch('tools.state_quarantine_closed.sqlite3.connect',side_effect=connect):self.run_quarantine()
        self.assertEqual(observed,[3])
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])

    def test_postcommit_identity_failure_is_uncertain_not_clean(self):
        from tools.state_quarantine_closed import _verify
        def checked(*args,**kwargs):
            if kwargs.get('changed'):raise ValueError('PRIVATE')
            return _verify(*args,**kwargs)
        with patch('tools.state_quarantine_closed._verify',side_effect=checked):
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-outcome-unknown$'):self.run_quarantine()
        self.assertEqual(self.rows(self.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])
        self.assertTrue(self.lease._poisoned);self.assertEqual(self.lease._read()[0]['phase'],'active')

if __name__=='__main__':unittest.main()
