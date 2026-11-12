import hashlib,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_retained_content import require_retained_content

class RetainedContentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state')
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;snapshot=[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ['grants','memory','sources']]
        r=require_retained_content(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(snapshot,[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ['grants','memory','sources']])
        for flag in ['semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_CANARY',repr(r));return r
    def product_rows(self):
        self.b.grant('memory','memory-fixture');self.b.remember('remember','PRIVATE_CANARY e\u0301  ','memory');self.b.forget('remember')
        self.b.grant('source','source-fixture');self.b.register_source('source-id',b'PRIVATE_CANARY\x00\xff','revision','source')
    def test_actual_product_forgotten_revoked_and_reissued_capability_history(self):
        self.product_rows();self.b.revoke('source');self.b.grant('memory','booking-fixture');self.b.quarantine_restore()
        r=self.check();self.assertEqual((r['grant_count'],r['memory_count'],r['source_count']),(2,1,1))
    def test_original_character_and_exact_byte_limits_pass(self):
        grant='😀'*80;source='é'*120;self.b.grant(grant,'memory-fixture');self.b.remember('😀'*80,'é'*2048,grant)
        self.b.grant('s','source-fixture');self.b.register_source(source,b'x'*65536,'😀'*120,'s')
        self.assertEqual(self.check()['source_count'],1)
    def test_empty_memory_and_source_bytes_are_legal_product_history(self):
        self.b.grant('m','memory-fixture');self.b.remember('m','','m');self.b.grant('s','source-fixture');self.b.register_source('s',b'','r','s')
        self.assertEqual(self.check()['memory_count'],1)
    def test_all_known_capabilities_and_inactive_history(self):
        capabilities=('booking-fixture','memory-fixture','source-fixture','profile-fixture',
                      'selected-text','selected-calendar','selected-gmail-message',
                      'selected-canvas-assignment','canvas-api-read','canvas-api-source')
        for i,capability in enumerate(capabilities):self.db.execute('INSERT INTO grants VALUES(?,1,0,?)',(str(i),capability))
        self.assertEqual(self.check()['grant_count'],10)
    def test_invalid_grant_generation_active_capability_identity_refuse(self):
        for column,value in [('id',''),('id','x'*81),('generation',0),('generation',-1),('active',2),('capability','live-authority')]:
            self.writable();self.db.execute('DELETE FROM grants');self.db.execute("INSERT INTO grants VALUES('g',1,1,'source-fixture')");self.db.execute('UPDATE grants SET '+column+'=?',(value,))
            with self.subTest(column=column,value=value),self.assertRaises(RuntimeFault):self.check()
    def test_memory_scalar_semantics_refuse(self):
        self.product_rows()
        for column,value in [('id',''),('grant_id',''),('generation',0),('forgotten',2),('value','é'*2049)]:
            self.writable();self.db.execute("UPDATE memory SET id='m',grant_id='memory',generation=1,forgotten=0,value='valid'");self.db.execute('UPDATE memory SET '+column+'=?',(value,))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
    def test_raw_source_digest_identity_revision_generation_refuse(self):
        self.product_rows()
        for column,value in [('id',''),('revision',''),('grant_id',''),('generation',0),('content',b'changed'),('sha256','A'*64)]:
            self.writable();raw=b'PRIVATE_CANARY\x00\xff';self.db.execute("UPDATE sources SET id='s',revision='r',grant_id='source',generation=1,content=?,sha256=?",(raw,hashlib.sha256(raw).hexdigest()));self.db.execute('UPDATE sources SET '+column+'=?',(value,))
            with self.subTest(column=column),self.assertRaisesRegex(RuntimeFault,'^state-retained-content-unavailable$'):self.check()
    def test_exact1000_count_and_1001_before_content_select(self):
        for i in range(1000):self.db.execute('INSERT INTO grants VALUES(?,1,0,?)',(str(i),'memory-fixture'))
        self.assertEqual(self.check()['grant_count'],1000);self.writable();self.db.execute("INSERT INTO grants VALUES('overflow',1,0,'memory-fixture')")
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_retained_content(self.db,self.pin)
        self.assertFalse(any('SELECT id,generation,active,capability' in q for q in queries))
    def test_wrong_pin_and_writable_connection_before_content_select(self):
        with self.assertRaises(RuntimeFault):require_retained_content(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_retained_content(self.db,'0'*64)
        self.assertFalse(any('SELECT id,value,grant_id' in q for q in queries))
    def test_consistent_forgery_missing_grants_and_unchecked_acquisitions_are_not_provenance(self):
        self.product_rows();self.db.execute('DELETE FROM grants');self.db.execute("INSERT INTO source_acquisitions VALUES('source-id','not-provenance-checked')")
        raw=b'forged';self.db.execute('UPDATE sources SET content=?,sha256=?',(raw,hashlib.sha256(raw).hexdigest()))
        self.assertEqual(self.check()['source_count'],1)

if __name__=='__main__':unittest.main()
