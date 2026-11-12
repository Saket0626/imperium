import hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from imperium.broker import Broker,database
from imperium.runtime import RuntimeFault
from tools.state_schema import PROFILE,schema_digest
from tools.state_compatibility import CATALOG_PROFILE
from tools.state_history_pair import require_history_pair

INTENT=dict(venue='PRIVATE_SYNTHETIC_PAIR',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2)

class RetainedHistoryPairTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(Path(self.temp.name)/'state',clock=lambda:100);self.b.grant('booking','booking-fixture')
        self.tasks=sqlite3.connect(self.b.task_path);self.provider=sqlite3.connect(self.b.provider_path)
        self.addCleanup(self.tasks.close);self.addCleanup(self.provider.close);self.inputs='a'*64
        for db in (self.tasks,self.provider):db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        # Fixture's trusted build schema; populated rows never choose these pins.
        catalog=dict(profile=CATALOG_PROFILE,schema_profile=PROFILE,inputs_sha256=self.inputs,tasks=[schema_digest(self.tasks)],provider=schema_digest(self.provider))
        self.raw=json.dumps(catalog,sort_keys=True,separators=(',',':')).encode();self.sha=hashlib.sha256(self.raw).hexdigest();self.writable()
    def writable(self):
        for db in (self.tasks,self.provider):db.rollback();db.execute('PRAGMA query_only=OFF')
    def issue(self,phase=None):
        task=self.b.prepare(INTENT,'booking',200);self.b.admit(task['id'])
        if phase:
            def fault(point):
                if point==phase:raise RuntimeError('synthetic interruption')
            with self.assertRaises(RuntimeError):self.b.issue(task['id'],_fault=fault)
        else:self.b.issue(task['id'])
        return task['id']
    def check(self):
        for db in (self.tasks,self.provider):db.commit();db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        before=[db.total_changes for db in (self.tasks,self.provider)]
        snapshots=[db.execute('SELECT * FROM '+table+' ORDER BY 1').fetchall() for db,table in [(self.tasks,'tasks'),(self.provider,'effects')]]
        r=require_history_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)
        self.assertEqual(before,[db.total_changes for db in (self.tasks,self.provider)])
        self.assertEqual(snapshots,[db.execute('SELECT * FROM '+table+' ORDER BY 1').fetchall() for db,table in [(self.tasks,'tasks'),(self.provider,'effects')]])
        for flag in ['semantic_rows_validated','current_confirmation','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_SYNTHETIC_PAIR',repr(r));return r
    def test_real_commits_and_both_interruptions_are_preserved(self):
        self.issue();self.issue('after-provider-commit');self.issue('after-issued')
        r=self.check();self.assertEqual((r['task_count'],r['effect_count'],r['matched_effect_count'],r['pending_task_witness_count']),(3,2,2,1))
        self.assertEqual(r['orphan_effect_count'],0);self.assertEqual(r['missing_effect_receipt_count'],0)
    def test_orphan_provider_and_missing_provider_history_remain_unconfirmed(self):
        orphan=self.issue();missing=self.issue()
        self.tasks.execute('DELETE FROM tasks WHERE id=?',(orphan,));self.provider.execute('DELETE FROM effects WHERE operation=?',(missing,))
        r=self.check();self.assertEqual((r['orphan_effect_count'],r['missing_effect_receipt_count'],r['matched_effect_count']),(1,1,0))
    def test_old_epochs_revoke_reconcile_recovery_not_current_authority(self):
        op=self.issue();self.b.revoke('booking')
        with database(self.b.provider_path) as db:db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.b.reconcile(op);self.tasks.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        self.assertEqual(self.check()['matched_effect_count'],1)
        self.assertEqual(self.tasks.execute('SELECT outcome FROM tasks').fetchone(),('unknown-current-provider',))
    def test_present_hash_epoch_and_receipt_id_conflicts_refuse_unchanged(self):
        self.issue();original=self.provider.execute('SELECT receipt FROM effects').fetchone()[0]
        for changes in [dict(intent_hash='b'*64),dict(provider_epoch=str(uuid.uuid4())),dict(receipt_id=str(uuid.uuid4()))]:
            self.writable();receipt=json.loads(original);receipt.update(changes)
            self.provider.execute('UPDATE effects SET intent_hash=?,receipt=?',(receipt['intent_hash'],json.dumps(receipt)))
            self.provider.commit();before=self.provider.execute('SELECT * FROM effects').fetchall()
            with self.subTest(changes=changes),self.assertRaisesRegex(RuntimeFault,'^state-history-pair-unavailable$'):self.check()
            self.assertEqual(before,self.provider.execute('SELECT * FROM effects').fetchall())
    def test_effect_cannot_link_to_unissued_task(self):
        self.issue();self.tasks.execute("UPDATE tasks SET issued=0,outcome='admitted',receipt=NULL")
        with self.assertRaises(RuntimeFault):self.check()
    def test_effect_cannot_link_to_not_dispatched_task(self):
        self.issue();self.tasks.execute("UPDATE tasks SET outcome='not-dispatched:expired',receipt=NULL")
        with self.assertRaises(RuntimeFault):self.check()
    def test_parsed_receipt_equivalence_not_byte_identity(self):
        self.issue();receipt=json.loads(self.provider.execute('SELECT receipt FROM effects').fetchone()[0])
        self.provider.execute('UPDATE effects SET receipt=?',(' '+json.dumps(receipt,indent=3)+' ',))
        self.assertEqual(self.check()['matched_effect_count'],1)
    def test_wrong_catalog_precedes_both_semantic_helpers(self):
        for db in (self.tasks,self.provider):db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        with patch('tools.state_history_pair.require_task_history') as task,patch('tools.state_history_pair.require_provider_receipts') as provider:
            with self.assertRaises(RuntimeFault):require_history_pair(self.tasks,self.provider,self.raw,'0'*64,self.inputs)
            task.assert_not_called();provider.assert_not_called()
    def test_individual_semantic_tampering_and_swapped_roles_refuse(self):
        self.issue();self.tasks.execute("UPDATE tasks SET outcome='invented'")
        with self.assertRaises(RuntimeFault):self.check()
        with self.assertRaises(RuntimeFault):require_history_pair(self.provider,self.tasks,self.raw,self.sha,self.inputs)
    def test_consistent_pair_forgery_passes_not_provenance(self):
        self.issue();receipt=json.loads(self.provider.execute('SELECT receipt FROM effects').fetchone()[0]);receipt['receipt_id']=str(uuid.uuid4())
        self.tasks.execute('UPDATE tasks SET receipt=?',(json.dumps(receipt),));self.provider.execute('UPDATE effects SET receipt=?',(json.dumps(receipt),))
        self.assertEqual(self.check()['matched_effect_count'],1)

if __name__=='__main__':unittest.main()
