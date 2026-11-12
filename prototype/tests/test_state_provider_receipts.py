import json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_provider_receipts import require_provider_receipts

INTENT=dict(venue='SYNTHETIC_PRIVATE_VENUE',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2)

class RetainedProviderReceiptsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(Path(self.temp.name)/'state',clock=lambda:100)
        self.db=sqlite3.connect(self.b.provider_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db)
        self.writable()
    def writable(self):
        self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def row(self,**changes):
        operation=str(uuid.uuid4());digest='a'*64
        receipt=dict(operation=operation,intent_hash=digest,provider_epoch=str(uuid.uuid4()),adapter='simulated',receipt_id=str(uuid.uuid4()))
        receipt.update(changes)
        raw=json.dumps(receipt);self.db.execute('INSERT INTO effects VALUES(?,?,?)',(operation,digest,raw))
        return operation,raw
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;rows=self.db.execute('SELECT * FROM effects ORDER BY operation').fetchall()
        result=require_provider_receipts(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(rows,self.db.execute('SELECT * FROM effects ORDER BY operation').fetchall())
        self.assertFalse(result['ready_to_start']);self.assertFalse(result['current_confirmation'])
        self.assertFalse(result['consent_renewed']);self.assertFalse(result['semantic_rows_validated'])
        self.assertNotIn('receipt_id',repr(result));return result
    def test_empty_and_independent_historical_epochs_are_not_current_confirmation(self):
        self.assertEqual(self.check()['retained_count'],0);self.writable()
        self.row();self.row();self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.assertEqual(self.check()['retained_count'],2)
    def test_actual_issue_interruption_revoke_reconcile_preserves_receipt(self):
        self.db.close();self.b.grant('booking','booking-fixture');task=self.b.prepare(INTENT,'booking',200);self.b.admit(task['id'])
        def fault(phase):
            if phase=='after-provider-commit':raise RuntimeError('synthetic interruption')
        with self.assertRaises(RuntimeError):self.b.issue(task['id'],_fault=fault)
        self.assertEqual(self.b.show(task['id'])['outcome'],'unknown-commit')
        self.b.revoke('booking');self.b.reconcile(task['id'])
        self.db=sqlite3.connect(self.b.provider_path);self.addCleanup(self.db.close)
        self.assertEqual(self.check()['retained_count'],1)
        self.writable();self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),));self.db.commit()
        self.assertEqual(self.b.show(task['id'])['outcome'],'unknown-current-provider')
        self.assertEqual(self.check()['retained_count'],1)
    def test_closed_receipt_binding_types_and_identities_refuse(self):
        for changes in [dict(operation=str(uuid.uuid4())),dict(intent_hash='b'*64),dict(adapter='live'),dict(provider_epoch='bad'),dict(receipt_id=True),dict(receipt_id=str(uuid.uuid4()).upper()),dict(extra='PRIVATE')]:
            self.writable();self.db.execute('DELETE FROM effects');self.row(**changes)
            with self.subTest(changes=changes),self.assertRaisesRegex(RuntimeFault,'^state-provider-receipts-unavailable$'):self.check()
    def test_duplicate_nonfinite_invalid_json_and_oversize_refuse(self):
        for raw in ['{}','[]','{"adapter":"simulated","adapter":"simulated"}','{"x":NaN}','{"x":Infinity}','{"x":-Infinity}','{',' '*2049]:
            self.writable();self.db.execute('DELETE FROM effects');op,_=self.row()
            self.db.execute('UPDATE effects SET receipt=? WHERE operation=?',(raw,op))
            with self.subTest(raw=raw[:40]),self.assertRaises(RuntimeFault):self.check()
    def test_row_operation_and_hash_must_be_canonical(self):
        for column,value in [('operation','bad'),('operation',str(uuid.uuid4()).upper()),('intent_hash','A'*64),('intent_hash','short')]:
            self.writable();self.db.execute('DELETE FROM effects');self.row();self.db.execute('UPDATE effects SET '+column+'=?',(value,))
            with self.subTest(column=column,value=value),self.assertRaises(RuntimeFault):self.check()
    def test_narrow_count_before_receipt_materialization(self):
        for _ in range(1001):self.row()
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        statements=[];self.db.set_trace_callback(statements.append)
        with self.assertRaises(RuntimeFault):require_provider_receipts(self.db,self.pin)
        self.assertFalse(any('SELECT operation,intent_hash,receipt' in q for q in statements))
    def test_exact_count_and_receipt_byte_limits(self):
        op,raw=self.row();padded=raw+' '*(2048-len(raw.encode('utf-8')))
        self.db.execute('UPDATE effects SET receipt=? WHERE operation=?',(padded,op))
        for _ in range(999):self.row()
        self.assertEqual(self.check()['retained_count'],1000)
        self.writable();self.db.execute('UPDATE effects SET receipt=? WHERE operation=?',(padded+' ',op))
        with self.assertRaises(RuntimeFault):self.check()
    def test_wrong_pin_and_writable_connection_refuse_before_receipt_read(self):
        with self.assertRaises(RuntimeFault):require_provider_receipts(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');statements=[];self.db.set_trace_callback(statements.append)
        with self.assertRaises(RuntimeFault):require_provider_receipts(self.db,'0'*64)
        self.assertFalse(any('SELECT operation,intent_hash,receipt' in q for q in statements))
    def test_consistent_synthetic_forgery_is_not_provenance_or_task_check(self):
        self.row();self.assertEqual(self.check()['retained_count'],1)
        self.assertEqual(self.b.inspect_state()['tasks'],[])

if __name__=='__main__':unittest.main()
