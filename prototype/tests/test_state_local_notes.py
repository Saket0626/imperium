import sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.local_user_memory import LocalUserMemory
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_local_notes import require_local_notes

class RetainedLocalNotesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(Path(self.temp.name)/'state')
        with database(self.broker.task_path) as db:LocalUserMemory._prepare(self.broker,db)
        self.db=sqlite3.connect(self.broker.task_path);self.addCleanup(self.db.close)
        self.epoch=self.db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        self.pin=self.freeze()
    def freeze(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');return schema_digest(self.db)
    def writable(self):
        self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def note(self,text='PRIVATE_SYNTHETIC',epoch=None,forgotten=0):
        identifier=str(uuid.uuid4());self.db.execute('INSERT INTO local_user_statements VALUES(?,?,?,?,?)',(identifier,epoch or self.epoch,'preference',text,forgotten));return identifier
    def check(self):
        self.freeze();return require_local_notes(self.db,self.pin)
    def test_empty_and_unchanged_connection(self):
        changes=self.db.total_changes;r=require_local_notes(self.db,self.pin)
        self.assertEqual(r['retained_count'],0);self.assertTrue(self.db.in_transaction);self.assertEqual(self.db.total_changes,changes)
        self.assertEqual(self.db.execute('PRAGMA query_only').fetchone(),(1,));self.assertFalse(r['ready_to_start']);self.assertFalse(r['semantic_rows_validated'])
    def test_current_forgotten_and_old_epoch_no_text_output(self):
        self.writable();self.note();self.note(forgotten=1);self.note(epoch=str(uuid.uuid4()))
        r=self.check();self.assertEqual(r['retained_count'],3);self.assertEqual(r['current_unforgotten_count'],1);self.assertNotIn('PRIVATE_SYNTHETIC',repr(r));self.assertFalse(r['consent_renewed'])
    def test_valid_chain_retains_excluded_history(self):
        self.writable();a=self.note('first',forgotten=1);b=self.note('second',forgotten=1);c=self.note('third')
        self.db.executemany('INSERT INTO local_user_supersessions VALUES(?,?,?)',[(a,b,self.epoch),(b,c,self.epoch)])
        self.assertEqual(self.check()['replacement_count'],2)
    def test_invalid_canonical_id_epoch_or_text_refuses(self):
        for field,value in [('id','not-uuid'),('store_epoch','bad'),('text','\tbad')]:
            self.writable();self.db.execute('DELETE FROM local_user_statements');identifier=self.note()
            self.db.execute('UPDATE local_user_statements SET '+field+'=? WHERE id=?',(value,identifier))
            with self.subTest(field=field),self.assertRaisesRegex(RuntimeFault,'^state-local-notes-unavailable$'):self.check()
    def test_orphan_wrong_epoch_kind_or_unexcluded_old_refuses(self):
        for fault in ['orphan','epoch','kind','unexcluded','same-text']:
            self.writable();self.db.execute('DELETE FROM local_user_supersessions');self.db.execute('DELETE FROM local_user_statements')
            a=self.note('first',forgotten=1);b=self.note('second')
            if fault=='orphan':b=str(uuid.uuid4())
            if fault=='kind':self.db.execute("UPDATE local_user_statements SET kind='goal' WHERE id=?",(b,))
            if fault=='unexcluded':self.db.execute('UPDATE local_user_statements SET forgotten=0 WHERE id=?',(a,))
            if fault=='same-text':self.db.execute("UPDATE local_user_statements SET text='first' WHERE id=?",(b,))
            self.db.execute('INSERT INTO local_user_supersessions VALUES(?,?,?)',(a,b,str(uuid.uuid4()) if fault=='epoch' else self.epoch))
            with self.subTest(fault=fault),self.assertRaises(RuntimeFault):self.check()
    def test_cycle_refuses_even_when_every_old_is_excluded(self):
        self.writable();a=self.note('first',forgotten=1);b=self.note('second',forgotten=1)
        self.db.executemany('INSERT INTO local_user_supersessions VALUES(?,?,?)',[(a,b,self.epoch),(b,a,self.epoch)])
        with self.assertRaises(RuntimeFault):self.check()
    def test_retention_limit_and_partial_schema_refuse(self):
        self.writable()
        for i in range(101):self.note(str(i))
        with self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('DELETE FROM local_user_statements');self.db.execute('DROP TABLE local_user_supersessions');self.pin=self.freeze()
        with self.assertRaises(RuntimeFault):require_local_notes(self.db,self.pin)
    def test_wrong_pin_and_writable_connection_refuse(self):
        with self.assertRaises(RuntimeFault):require_local_notes(self.db,'0'*64)
        self.writable()
        with self.assertRaises(RuntimeFault):require_local_notes(self.db,self.pin)

if __name__=='__main__':unittest.main()
