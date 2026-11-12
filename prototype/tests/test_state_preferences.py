import hashlib,sqlite3,tempfile,unittest,uuid
from datetime import datetime,timezone
from pathlib import Path
from imperium.broker import Broker,database
from imperium.local_user_memory import LocalUserMemory
from imperium.planning_preferences import PlanningPreferences
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_preferences import require_preferences

class RetainedPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(Path(self.temp.name)/'state')
        with database(self.b.task_path) as db:PlanningPreferences._prepare(self.b,db)
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.epoch=self.db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        self.note=str(uuid.uuid4());self.text='PRIVATE_NOTE é '
        self.db.execute('INSERT INTO local_user_statements VALUES(?,?,?,?,0)',(self.note,self.epoch,'preference',self.text))
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def pref(self,revoked=0,**changes):
        row=dict(id=str(uuid.uuid4()),note_id=self.note,store_epoch=self.epoch,kind='preference',note_sha256=hashlib.sha256(self.text.encode()).hexdigest(),start='2030-12-03T10:00:00Z',end='2030-12-03T11:00:00Z',revoked=revoked);row.update(changes)
        self.db.execute('INSERT INTO local_planning_preferences VALUES(?,?,?,?,?,?,?,?)',tuple(row.values()));return row
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;r=require_preferences(self.db,self.pin)
        self.assertEqual(self.db.total_changes,before);self.assertTrue(self.db.in_transaction);return r
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def test_valid_current_and_revoked_history_counts_only(self):
        self.pref();self.pref(revoked=1);r=self.check()
        self.assertEqual((r['retained_count'],r['unrevoked_count']),(2,1));self.assertNotIn('PRIVATE_NOTE',repr(r));self.assertFalse(r['ready_to_start']);self.assertFalse(r['semantic_rows_validated']);self.assertFalse(r['consent_renewed'])
    def test_forgotten_old_epoch_and_expired_window_are_retained_not_authority(self):
        self.pref(start='2001-01-01T00:00:00Z',end='2001-01-01T01:00:00Z');self.db.execute('UPDATE local_user_statements SET forgotten=1');self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        self.assertEqual(self.check()['retained_count'],1)
    def test_orphan_epoch_kind_and_hash_tampering_refuse(self):
        for changes in [dict(note_id=str(uuid.uuid4())),dict(store_epoch=str(uuid.uuid4())),dict(kind='goal'),dict(note_sha256='0'*64),dict(note_sha256=hashlib.sha256(self.text.strip().encode()).hexdigest())]:
            self.writable();self.db.execute('DELETE FROM local_planning_preferences');self.pref(**changes)
            with self.subTest(changes=changes),self.assertRaisesRegex(RuntimeFault,'^state-preferences-unavailable$'):self.check()
    def test_noncanonical_id_and_invalid_utc_window_refuse(self):
        for changes in [dict(id='bad'),dict(start='2030-12-03T10:00:01Z'),dict(start='2030-12-03T10:00:00+00:00'),dict(end='2030-12-03T09:00:00Z'),dict(end='2031-01-01T11:00:00Z')]:
            self.writable();self.db.execute('DELETE FROM local_planning_preferences');self.pref(**changes)
            with self.subTest(changes=changes),self.assertRaises(RuntimeFault):self.check()
    def test_revoked_flag_and_duplicate_active_without_index_refuse(self):
        self.db.execute('PRAGMA ignore_check_constraints=ON');self.pref(revoked=2)
        with self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('DELETE FROM local_planning_preferences');self.db.execute('DROP INDEX active_local_work_preference');self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
        self.pref();self.pref()
        with self.assertRaises(RuntimeFault):self.check()
    def test_retained_bound_includes_revoked(self):
        for _ in range(65):self.pref(revoked=1)
        with self.assertRaises(RuntimeFault):self.check()
    def test_wrong_pin_and_writable_connection_refuse(self):
        with self.assertRaises(RuntimeFault):require_preferences(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        with self.assertRaises(RuntimeFault):require_preferences(self.db,'0'*64)
    def test_product_saved_replaced_then_revoked_histories(self):
        self.db.close();memory=LocalUserMemory(self.b)
        saved=memory.save('goal','Original product note');note=saved['records'][0]
        fields=dict(note_id=note['id'],store_epoch=saved['store_epoch'],kind=note['kind'],text=note['text'],start='2030-12-03T10:00:00Z',end='2030-12-03T11:00:00Z')
        preferences=PlanningPreferences(self.b)
        receipt=preferences.save(**fields,now=lambda:datetime(2030,12,3,9,tzinfo=timezone.utc),current=lambda:None)
        preferences.revoke(receipt['records'][0]);memory.replace(note['id'],saved['store_epoch'],note['kind'],note['text'],'Changed product note')
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.assertEqual(self.check()['retained_count'],1)

if __name__=='__main__':unittest.main()
