import hashlib,json,sqlite3,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from imperium.broker import Broker,database
from imperium.local_user_memory import LocalUserMemory
from imperium.planning_preferences import PlanningPreferences
from imperium.runtime import RuntimeFault
from tools.state_schema import PROFILE,schema_digest
from tools.state_compatibility import CATALOG_PROFILE
from tools.state_memory_only import require_memory_only_pair

class MemoryOnlyPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state')
        self.tasks=sqlite3.connect(self.b.task_path);self.provider=sqlite3.connect(self.b.provider_path)
        self.addCleanup(self.tasks.close);self.addCleanup(self.provider.close);self.inputs='a'*64
    def freeze(self):
        for db in (self.tasks,self.provider):db.commit();db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        catalog=dict(profile=CATALOG_PROFILE,schema_profile=PROFILE,inputs_sha256=self.inputs,tasks=[schema_digest(self.tasks)],provider=schema_digest(self.provider))
        self.raw=json.dumps(catalog,sort_keys=True,separators=(',',':')).encode();self.sha=hashlib.sha256(self.raw).hexdigest()
    def check(self):return require_memory_only_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)
    def test_empty_base_and_preserved_readonly_snapshots(self):
        self.freeze();r=self.check();self.assertEqual(r['local_note_count'],0);self.assertFalse(r['ready_to_start']);self.assertFalse(r['consent_renewed']);self.assertFalse(r['semantic_rows_validated'])
        for db in (self.tasks,self.provider):self.assertEqual(db.total_changes,0);self.assertTrue(db.in_transaction);self.assertEqual(db.execute('PRAGMA query_only').fetchone(),(1,))
    def test_actual_product_note_replacement_and_retained_preference_pass_without_text(self):
        self.tasks.close();memory=LocalUserMemory(self.b);saved=memory.save('preference','PRIVATE_MEMORY_CANARY');note=saved['records'][0]
        PlanningPreferences(self.b).save(note['id'],saved['store_epoch'],note['kind'],note['text'],'2030-12-03T10:00:00Z','2030-12-03T11:00:00Z',now=lambda:datetime(2030,12,3,9,tzinfo=timezone.utc),current=lambda:None)
        memory.replace(note['id'],saved['store_epoch'],note['kind'],note['text'],'PRIVATE_MEMORY_REPLACEMENT')
        self.tasks=sqlite3.connect(self.b.task_path);self.addCleanup(self.tasks.close);self.freeze();r=self.check()
        self.assertEqual(r['local_note_count'],2);self.assertEqual(r['replacement_count'],1);self.assertEqual(r['preference_count'],1);self.assertNotIn('PRIVATE_MEMORY_CANARY',repr(r))
    def test_profile_appearance_is_allowed_without_renewing_consent(self):
        self.b.set_chat_appearance("light")
        self.b.tracked_goals(title="Synthetic retained goal", criteria="Synthetic outcome")
        self.freeze()
        result = self.check()
        self.assertTrue(result["memory_only_policy_validated"])
        self.assertFalse(result["consent_renewed"])
        self.assertEqual(self.b.chat_appearance(), "light")

    def test_invalid_appearance_and_unknown_metadata_are_refused(self):
        for key, value in (("chat_appearance", "invalid"), ("tracked_goals", "[null]"), ("unknown", "light")):
            with self.subTest(key=key):
                self.tasks.rollback()
                self.tasks.execute("PRAGMA query_only=OFF")
                self.tasks.execute("DELETE FROM meta WHERE key IN ('chat_appearance', 'tracked_goals', 'unknown')")
                self.tasks.execute("INSERT INTO meta VALUES (?, ?)", (key, value))
                self.freeze()
                with self.assertRaises(RuntimeFault):
                    self.check()

    def test_recovery_required_refuses_without_clearing(self):
        self.tasks.execute("UPDATE meta SET value='1' WHERE key='recovery_required'");self.freeze()
        with self.assertRaises(RuntimeFault):self.check()
        self.assertEqual(self.tasks.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone(),('1',))
    def test_populated_grants_sources_and_provider_effects_refuse_preserved(self):
        for db,sql in [(self.tasks,"INSERT INTO grants VALUES('g',1,0,'memory-fixture')"),(self.tasks,"INSERT INTO sources VALUES('s',X'61','r','bad','g',1)"),(self.tasks,"INSERT INTO tasks VALUES('operation','{}','hash','missing',NULL,1,'revoked','unknown-commit',1,NULL,'epoch')"),(self.provider,"INSERT INTO effects VALUES('op','h','historical-receipt')")]:
            for c in (self.tasks,self.provider):c.rollback();c.execute('PRAGMA query_only=OFF')
            self.tasks.execute('DELETE FROM grants');self.tasks.execute('DELETE FROM sources');self.tasks.execute('DELETE FROM tasks');self.provider.execute('DELETE FROM effects');db.execute(sql);self.freeze()
            before=[c.total_changes for c in (self.tasks,self.provider)]
            with self.subTest(sql=sql),self.assertRaises(RuntimeFault):self.check()
            self.assertEqual([c.total_changes for c in (self.tasks,self.provider)],before)
    def test_unknown_populated_table_refuses_while_empty_reviewed_table_passes(self):
        self.tasks.execute('CREATE TABLE future_fixture(value TEXT)');self.freeze();self.assertTrue(self.check()['memory_only_policy_validated'])
        self.tasks.rollback();self.tasks.execute('PRAGMA query_only=OFF');self.tasks.execute("INSERT INTO future_fixture VALUES('not-allowed')");self.freeze()
        with self.assertRaises(RuntimeFault):self.check()
    def test_note_semantic_tampering_refuses(self):
        self.tasks.close();LocalUserMemory(self.b).save('goal','original');self.tasks=sqlite3.connect(self.b.task_path);self.addCleanup(self.tasks.close)
        self.tasks.execute("UPDATE local_user_statements SET text='   '");self.freeze()
        with self.assertRaises(RuntimeFault):self.check()
    def test_wrong_catalog_refuses_before_note_materialization(self):
        self.freeze()
        with patch('tools.state_memory_only.require_preferences') as semantic:
            with self.assertRaises(RuntimeFault):require_memory_only_pair(self.tasks,self.provider,self.raw,'0'*64,self.inputs)
            semantic.assert_not_called()

if __name__=='__main__':unittest.main()
