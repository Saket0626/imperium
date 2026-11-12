import hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from imperium.broker import Broker
from imperium.personal_context import PersonalContext
from imperium.local_user_memory import LocalUserMemory
from imperium.selected_uploads import SelectedUploads
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest,PROFILE
from tools.state_compatibility import CATALOG_PROFILE
from tools.state_population import require_population_pair

class PopulationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state',clock=lambda:100)
        self.b.grant('booking','booking-fixture');self.b.grant('profile','profile-fixture');self.b.grant('source','source-fixture')
        PersonalContext(self.b).author('synthetic.invalid','demo','profile','goal','Study','PRIVATE_POPULATION profile')
        LocalUserMemory(self.b).save('preference','PRIVATE_POPULATION note')
        SelectedUploads(self.b).admit(str(uuid.uuid4()),'synthetic.txt',['PRIVATE_POPULATION selected'],True,True)
        self.quote='PRIVATE_POPULATION raw';self.b.register_source('raw',self.quote.encode(),'v1','source');s=self.b.source_snapshot('raw')
        c=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        h=dict(title='Study',role='action-request',qualifier=None,applicability='unknown',signup='unknown',time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        ReviewedObligations(self.b).admit(str(uuid.uuid4()),c,self.quote,h)
        task=self.b.prepare(dict(venue='Synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200);self.b.admit(task['id']);self.b.issue(task['id'])
        self.task_id=task['id'];self.tasks=sqlite3.connect(self.b.task_path);self.provider=sqlite3.connect(self.b.provider_path);self.addCleanup(self.tasks.close);self.addCleanup(self.provider.close);self.inputs='a'*64;self.freeze_schema();self.writable()
    def freeze_schema(self):
        for db in (self.tasks,self.provider):db.commit();db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        data=dict(profile=CATALOG_PROFILE,schema_profile=PROFILE,inputs_sha256=self.inputs,tasks=[schema_digest(self.tasks)],provider=schema_digest(self.provider));self.raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode();self.sha=hashlib.sha256(self.raw).hexdigest()
    def writable(self):
        for db in (self.tasks,self.provider):db.rollback();db.execute('PRAGMA query_only=OFF')
    def check(self):
        for db in (self.tasks,self.provider):db.commit();db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        before=[db.total_changes for db in (self.tasks,self.provider)]
        snapshot=[db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for db,t in [(self.tasks,'tasks'),(self.tasks,'sources'),(self.tasks,'reviewed_obligations'),(self.provider,'effects')]]
        r=require_population_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)
        self.assertEqual(before,[db.total_changes for db in (self.tasks,self.provider)]);self.assertEqual(snapshot,[db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for db,t in [(self.tasks,'tasks'),(self.tasks,'sources'),(self.tasks,'reviewed_obligations'),(self.provider,'effects')]])
        self.assertNotIn('PRIVATE_POPULATION',repr(r))
        for k in ('semantic_rows_validated','history_authenticated','current_confirmation','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        return r
    def test_mixed_real_histories_are_preserved_without_readiness(self):
        r=self.check();self.assertEqual((r['task_count'],r['effect_count'],r['selected_source_count'],r['plain_source_count'],r['profile_statement_count'],r['matched_quote_count']),(1,1,1,1,1,1));self.assertTrue(r['closed_populated_table_policy_validated'])
    def test_recovery_and_missing_versions_or_counterparts_count_only(self):
        self.tasks.execute("UPDATE meta SET value='1' WHERE key='recovery_required'");self.tasks.execute("DELETE FROM sources WHERE id='raw'");self.provider.execute('DELETE FROM effects')
        r=self.check();self.assertTrue(r['recovery_required']);self.assertEqual((r['missing_effect_receipt_count'],r['missing_quote_source_count']),(1,1))
    def test_unknown_populated_table_refuses_even_with_trusted_schema(self):
        self.tasks.execute('CREATE TABLE future_fixture(value TEXT)');self.freeze_schema();self.assertTrue(self.check()['closed_populated_table_policy_validated']);self.writable();self.tasks.execute("INSERT INTO future_fixture VALUES('PRIVATE_POPULATION unknown')")
        with self.assertRaises(RuntimeFault):self.check()
    def test_unknown_provider_population_refuses(self):
        self.provider.execute('CREATE TABLE future_effects(value TEXT)');self.freeze_schema();self.writable();self.provider.execute("INSERT INTO future_effects VALUES('unreviewed')")
        with self.assertRaises(RuntimeFault):self.check()
    def test_present_task_provider_conflict_and_bad_semantic_rows_refuse(self):
        for sql in ["UPDATE tasks SET outcome='admitted',issued=0,receipt=NULL", "UPDATE confirmed_profile SET kind='fact'", "UPDATE local_user_statements SET text='   '"]:
            self.writable();self.tasks.execute('SAVEPOINT candidate');self.tasks.execute(sql);self.tasks.execute('PRAGMA query_only=ON');self.tasks.commit();self.tasks.execute('BEGIN');self.provider.execute('PRAGMA query_only=ON');self.provider.execute('BEGIN')
            with self.assertRaises(RuntimeFault):require_population_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)
            # A new fixture each iteration avoids masking with the earlier tamper.
            if sql != "UPDATE local_user_statements SET text='   '":self.setUp()
    def test_wrong_catalog_before_any_semantic_helper(self):
        for db in (self.tasks,self.provider):db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        with patch('tools.state_population.require_history_pair') as history:
            with self.assertRaises(RuntimeFault):require_population_pair(self.tasks,self.provider,self.raw,'0'*64,self.inputs)
            history.assert_not_called()

    def test_orphan_effect_and_pending_witness_are_not_replayed(self):
        task=self.b.prepare(dict(venue='Synthetic pending',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200);self.b.admit(task['id'])
        def fault(point):
            if point=='after-provider-commit':raise RuntimeError('synthetic interruption')
        with self.assertRaises(RuntimeError):self.b.issue(task['id'],_fault=fault)
        self.tasks.execute('DELETE FROM tasks WHERE id=?',(self.task_id,))
        r=self.check();self.assertEqual((r['orphan_effect_count'],r['pending_task_witness_count'],r['effect_count']),(1,1,2))

if __name__=='__main__':unittest.main()
