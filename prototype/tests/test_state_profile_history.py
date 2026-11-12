import sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker
from imperium.personal_context import PersonalContext
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_profile_history import require_profile_history

class ProfileHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(Path(self.temp.name)/'state');self.p=PersonalContext(self.b)
        self.b.grant('p','profile-fixture');self.first=self.author()
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close);self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def author(self,**kw):
        args=dict(host='synthetic.invalid',account_id='demo',grant_id='p',kind='goal',subject='Study',text='PRIVATE_CANARY e\u0301  ')
        args.update(kw);return self.p.author(**args)['id']
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');before=self.db.total_changes
        snapshot=[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('profile_grant_accounts','confirmed_profile')]
        r=require_profile_history(self.db,self.pin);self.assertEqual(before,self.db.total_changes)
        self.assertEqual(snapshot,[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('profile_grant_accounts','confirmed_profile')])
        self.assertNotIn('PRIVATE_CANARY',repr(r))
        for k in ('semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        return r
    def test_actual_replacement_forget_regrant_expired_window_recovery(self):
        second=self.author(kind='preference',supersedes=self.first,valid_from='2000-01-01',valid_until='2000-01-02');self.author(supersedes=second)
        self.p.forget('synthetic.invalid','demo',self.first);self.b.revoke('p');self.b.grant('p','booking-fixture');self.b.quarantine_restore()
        self.assertEqual(self.check()['statement_count'],3)
    def test_actual_utf8_boundaries_open_windows(self):
        self.author(subject='é'*40,text='😀'*1024,valid_until='2030-12-03');self.author(valid_from='2030-12-03')
        self.assertEqual(self.check()['statement_count'],3)
    def test_invalid_scalar_text_date_binding_flags(self):
        for col,value in [('id','bad'),('host','Upper.invalid'),('account_id',''),('generation',0),('kind','fact'),('subject','x'*81),('text','x'*4097),('text','a\nb'),('valid_from','2030-1-1'),('valid_until','not-date'),('superseded',2),('forgotten',2),('grant_id','missing')]:
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE confirmed_profile SET '+col+'=?',(value,));self.db.execute('PRAGMA query_only=ON')
            with self.subTest(column=col),self.assertRaises(RuntimeFault):require_profile_history(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_chain_missing_cycle_flag_conflicts(self):
        second=self.author(supersedes=self.first)
        for sql,args in [('UPDATE confirmed_profile SET supersedes=? WHERE id=?',(str(uuid.uuid4()),second)),('UPDATE confirmed_profile SET supersedes=?,superseded=1 WHERE id=?',(second,self.first)),('UPDATE confirmed_profile SET superseded=0 WHERE id=?',(self.first,))]:
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute(sql,args);self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_profile_history(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_consistent_forgery_deleted_grants_not_provenance(self):
        self.db.execute('DELETE FROM grants');self.db.execute("UPDATE confirmed_profile SET text='forged',host='other.invalid'");self.db.execute("UPDATE profile_grant_accounts SET host='other.invalid'")
        self.assertEqual(self.check()['statement_count'],1)
    def test_pin_writable_and_exact_row_bound_before_materialization(self):
        with self.assertRaises(RuntimeFault):require_profile_history(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_profile_history(self.db,'0'*64)
        self.assertFalse(any('SELECT id,host' in q for q in queries));self.writable()
        for i in range(999):self.db.execute('INSERT INTO confirmed_profile SELECT ?,host,account_id,grant_id,generation,kind,subject,text,valid_from,valid_until,supersedes,superseded,forgotten FROM confirmed_profile LIMIT 1',(str(uuid.uuid4()),))
        self.assertEqual(self.check()['statement_count'],1000);self.writable()
        self.db.execute('INSERT INTO confirmed_profile SELECT ?,host,account_id,grant_id,generation,kind,subject,text,valid_from,valid_until,supersedes,superseded,forgotten FROM confirmed_profile LIMIT 1',(str(uuid.uuid4()),))
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries.clear()
        with self.assertRaises(RuntimeFault):require_profile_history(self.db,self.pin)
        self.assertFalse(any('SELECT id,host,account_id' in q for q in queries))

    def test_duplicate_successor_and_missing_binding_refuse(self):
        second=self.author(supersedes=self.first)
        self.db.execute('INSERT INTO confirmed_profile SELECT ?,host,account_id,grant_id,generation,kind,subject,text,valid_from,valid_until,supersedes,superseded,forgotten FROM confirmed_profile WHERE id=?',(str(uuid.uuid4()),second))
        with self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('DELETE FROM confirmed_profile WHERE id NOT IN (?,?)',(self.first,second));self.db.execute('DELETE FROM profile_grant_accounts')
        with self.assertRaises(RuntimeFault):self.check()
    def test_absent_lazy_profile_tables_and_binding_bound(self):
        self.db.close()
        b=Broker(Path(self.temp.name)/'empty');db=sqlite3.connect(b.task_path);self.addCleanup(db.close)
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN');pin=schema_digest(db)
        self.assertEqual(require_profile_history(db,pin)['statement_count'],0)
        # Return to the independently built schema; no candidate-state pin learning.
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        for i in range(999):self.db.execute('INSERT INTO profile_grant_accounts VALUES(?,?,?)',('g'+str(i),'synthetic.invalid','demo'))
        self.assertEqual(self.check()['binding_count'],1000);self.writable()
        self.db.execute("INSERT INTO profile_grant_accounts VALUES('overflow','synthetic.invalid','demo')")
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_profile_history(self.db,self.pin)
        self.assertFalse(any('SELECT grant_id,host,account_id' in q for q in queries))

if __name__=='__main__':unittest.main()
