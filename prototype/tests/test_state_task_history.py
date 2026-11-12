import json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database,digest
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_task_history import require_task_history

INTENT=dict(venue='PRIVATE_SYNTHETIC_TASK é ',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2)

class RetainedTaskHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(Path(self.temp.name)/'state',clock=lambda:100);self.b.grant('booking','booking-fixture')
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def prepare(self,admit=False):
        task=self.b.prepare(INTENT,'booking',200)
        if admit:self.b.admit(task['id'])
        return task['id']
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;rows=self.db.execute('SELECT * FROM tasks ORDER BY id').fetchall()
        r=require_task_history(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(rows,self.db.execute('SELECT * FROM tasks ORDER BY id').fetchall())
        for flag in ['semantic_rows_validated','current_confirmation','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_SYNTHETIC_TASK',repr(r));return r
    def test_prepared_admitted_revoked_and_missing_grant_history(self):
        self.prepare();self.prepare(True);self.b.prepare(INTENT,'',200);self.b.revoke('booking')
        self.assertEqual(self.check()['retained_count'],3)
    def test_actual_commit_interruptions_expiry_revoke_reconcile_epoch_history(self):
        self.b.issue(self.prepare(True))
        for phase in ['after-issued','after-provider-commit']:
            def fault(point):
                if point==phase:raise RuntimeError('synthetic interruption')
            operation=self.prepare(True)
            with self.assertRaises(RuntimeError):self.b.issue(operation,_fault=fault)
            if phase=='after-provider-commit':self.b.reconcile(operation)
        operation=self.prepare(True)
        def expire(point):
            if point=='after-issued':self.b.clock=lambda:201
        self.b.issue(operation,_fault=expire);self.b.clock=lambda:100
        expired=self.prepare(True);self.b.clock=lambda:201;self.b.issue(expired);self.b.clock=lambda:100
        self.b.revoke('booking')
        with database(self.b.provider_path) as provider:provider.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        for effect in self.b.effects():self.b.reconcile(effect['operation'])
        with database(self.b.task_path) as tasks:tasks.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        r=self.check();self.assertEqual((r['retained_count'],r['issued_count'],r['receipt_count']),(5,4,2))
    def test_task_intent_duplicate_nonfinite_closed_shape_and_digest_refuse(self):
        operation=self.prepare()
        for raw in ['{}','[]','{"party_size":NaN}','{"party_size":1,"party_size":2}',json.dumps(dict(INTENT,party_size=True)),json.dumps(dict(INTENT,time='18:00:01'))]:
            self.writable();self.db.execute('UPDATE tasks SET intent=? WHERE id=?',(raw,operation))
            with self.subTest(raw=raw),self.assertRaisesRegex(RuntimeFault,'^state-task-history-unavailable$'):self.check()
        self.writable();self.db.execute('UPDATE tasks SET intent=?,intent_hash=?',(json.dumps(INTENT),'a'*64))
        with self.assertRaises(RuntimeFault):self.check()
    def test_state_tuple_substitutions_refuse(self):
        operation=self.prepare(True)
        for column,value in [('desired','paused'),('outcome','complete'),('generation',0),('issued',2),('receipt','{}')]:
            self.writable();self.db.execute("UPDATE tasks SET desired='running',outcome='admitted',generation=1,issued=0,receipt=NULL")
            self.db.execute('UPDATE tasks SET '+column+'=? WHERE id=?',(value,operation))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
    def test_prepared_and_uncertain_state_constraints(self):
        self.prepare()
        for outcome,generation,issued,receipt in [('prepared',1,0,None),('prepared',None,1,None),('unknown-commit',1,0,None),('unknown-commit',1,1,'{}'),('not-dispatched:provider-epoch-unconfirmed',1,1,None),('pre-issue-rejected:invented',1,0,None)]:
            self.writable();self.db.execute('UPDATE tasks SET outcome=?,generation=?,issued=?,receipt=?',(outcome,generation,issued,receipt))
            with self.subTest(outcome=outcome),self.assertRaises(RuntimeFault):self.check()
    def test_receipt_id_epoch_operation_hash_adapter_and_extra_refuse(self):
        op=self.prepare(True);result=self.b.issue(op);original=result['receipt']
        for changes in [dict(operation=str(uuid.uuid4())),dict(intent_hash='b'*64),dict(provider_epoch=str(uuid.uuid4())),dict(adapter='live'),dict(receipt_id='bad'),dict(extra=True)]:
            self.writable();receipt=dict(original);receipt.update(changes);self.db.execute('UPDATE tasks SET receipt=?',(json.dumps(receipt),))
            with self.subTest(changes=changes),self.assertRaises(RuntimeFault):self.check()
    def test_canonical_task_and_provider_ids_refuse(self):
        op=self.prepare();epoch=self.db.execute('SELECT provider_epoch FROM tasks').fetchone()[0]
        for column in ['id','provider_epoch']:
            self.writable();self.db.execute('UPDATE tasks SET id=?,provider_epoch=?',(op,epoch))
            self.db.execute('UPDATE tasks SET '+column+'=?',(str(uuid.uuid4()).upper(),))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
    def test_exact_json_byte_bounds_and_receipt_duplicate_refuse(self):
        op=self.prepare(True);result=self.b.issue(op)
        intent=json.dumps(INTENT);witness=json.dumps(result['receipt'])
        intent+=' '*(2048-len(intent.encode()));witness+=' '*(2048-len(witness.encode()))
        self.db.execute('UPDATE tasks SET intent=?,receipt=?',(intent,witness))
        self.assertEqual(self.check()['receipt_count'],1)
        for raw_intent,raw_receipt in [(intent+' ',witness),(intent,witness+' '),(intent,'{"receipt_id":"a","receipt_id":"b"}'),(intent,'{"receipt_id":NaN}')]:
            self.writable();self.db.execute('UPDATE tasks SET intent=?,receipt=?',(raw_intent,raw_receipt))
            with self.subTest(receipt=raw_receipt[:30]),self.assertRaises(RuntimeFault):self.check()
    def test_count_limit_and_wrong_pin_before_content_read(self):
        self.prepare();row=list(self.db.execute('SELECT * FROM tasks').fetchone())
        for _ in range(999):
            row[0]=str(uuid.uuid4());self.db.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?)',row)
        self.assertEqual(self.check()['retained_count'],1000);self.writable()
        row[0]=str(uuid.uuid4());self.db.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?)',row)
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');statements=[];self.db.set_trace_callback(statements.append)
        with self.assertRaises(RuntimeFault):require_task_history(self.db,self.pin)
        self.assertFalse(any('SELECT id,intent,intent_hash,generation' in q for q in statements))
        statements.clear()
        with self.assertRaises(RuntimeFault):require_task_history(self.db,'0'*64)
        self.assertFalse(any('SELECT id,intent,intent_hash,generation' in q for q in statements))
    def test_writable_connection_refuses(self):
        with self.assertRaises(RuntimeFault):require_task_history(self.db,self.pin)
    def test_consistent_forgery_missing_effect_not_current_confirmation(self):
        op=self.prepare(True);epoch=self.db.execute('SELECT provider_epoch FROM tasks WHERE id=?',(op,)).fetchone()[0]
        witness=dict(operation=op,intent_hash=digest(INTENT),provider_epoch=epoch,adapter='simulated',receipt_id=str(uuid.uuid4()))
        self.db.execute("UPDATE tasks SET issued=1,outcome='committed-witness',receipt=?",(json.dumps(witness),))
        self.assertEqual(self.check()['receipt_count'],1);self.assertEqual(self.b.effects(),[])

if __name__=='__main__':unittest.main()
