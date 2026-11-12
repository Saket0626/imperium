import copy,hashlib,json,sqlite3,tempfile,threading,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.canvas_account_sources import CanvasAccountSources
from imperium.canvas_read import CanvasReadPage,_path
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_canvas_history import require_canvas_history

class RetainedCanvasHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state');self.calls=[]
        calls=self.calls
        class Client:
            def __init__(self,origin,current,credential):self.origin=origin;self.current=current
            def read(self,operation,course_id,*,cancel):
                path=_path(operation,course_id);assert self.current(self.origin,operation,path)
                calls.append(operation);body=b'{"id":71,"name":"PRIVATE_SYNTHETIC_CANVAS"}' if operation=='course' else b'[]'
                return CanvasReadPage(self.origin,operation,path,body)
            def close(self):pass
        self.s=CanvasAccountSources(self.b,'https://school.example.edu','42',lambda *args: 'SYNTHETIC_ONLY',_client=Client)
        self.addCleanup(self.s.close)
        self.s.issue([dict(operation=op,course_id=None if op=='courses' else 71) for op in ['courses','course','teacher-enrollments','teacher-users']],expected_generation=0,human_confirmed=True,allow_read=True,allow_storage=True)
        self.saved=self.s.read('course',71,cancel=threading.Event())
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
        self.original=json.loads(self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;calls=list(self.calls);rows=self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall()
        r=require_canvas_history(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertEqual(calls,self.calls);self.assertTrue(self.db.in_transaction)
        self.assertEqual(rows,self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall())
        for flag in ['semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_SYNTHETIC_CANVAS',repr(r));return r
    def meta(self,value):self.db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(value),))
    def test_actual_all_four_response_shapes_and_revoke_history(self):
        for op in ['courses','teacher-enrollments','teacher-users']:self.s.read(op,None if op=='courses' else 71,cancel=threading.Event())
        self.s.forget(self.saved['source_id']);self.s.revoke()
        r=self.check();self.assertEqual((r['permit_count'],r['api_source_count']),(1,4))
    def test_expired_renewed_epoch_and_recovery_history_not_authority(self):
        self.db.execute('UPDATE canvas_api_permits SET expires=0');self.db.commit()
        self.s.issue([dict(operation='courses',course_id=None)],expected_generation=1,human_confirmed=True,allow_read=True,allow_storage=True)
        self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        self.assertEqual(self.check()['api_source_count'],1)
    def test_closed_permit_scope_origins_ids_and_duplicates(self):
        original=self.db.execute('SELECT requests FROM canvas_api_permits').fetchone()[0]
        for raw in ['[]','[{"operation":"send","path":"/api/v1/courses/71"}]','[{"operation":"course","path":"https://evil.example.test/"}]',json.dumps([dict(operation='course',path=_path('course',71))]*2),'{"x":NaN}']:
            self.writable();self.db.execute('UPDATE canvas_api_permits SET requests=?',(raw,))
            with self.subTest(raw=raw[:40]),self.assertRaises(RuntimeFault):self.check()
        for column,value in [('origin','https://school.example.edu/path'),('account_id','0042'),('grant_id','bad'),('store_epoch','bad')]:
            self.writable();self.db.execute('UPDATE canvas_api_permits SET requests=?,origin=?,account_id=?,grant_id=?,store_epoch=?',(original,'https://school.example.edu','42',self.original['parent_grant'],self.original['store_epoch']))
            self.db.execute('UPDATE canvas_api_permits SET '+column+'=?',(value,))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
    def test_closed_metadata_types_scope_ids_and_claims(self):
        for changes in [dict(parent_generation=True),dict(acquired_at=-1),dict(account_identity='verified'),dict(request_path=_path('course',72)),dict(origin='http://school.example.edu'),dict(account_id='0042'),dict(parent_grant='bad'),dict(store_epoch='bad'),dict(sha256='0'*64),dict(extra=True)]:
            self.writable();m=copy.deepcopy(self.original);m.update(changes);self.meta(m)
            with self.subTest(changes=changes),self.assertRaisesRegex(RuntimeFault,'^state-canvas-history-unavailable$'):self.check()
    def test_consistently_invalid_resource_json_and_course_id_refuse(self):
        for raw in [b'{"id":72}',b'[]',b'not json',b'{"id":71,"id":71}']:
            self.writable();digest=hashlib.sha256(raw).hexdigest();self.db.execute('UPDATE sources SET content=?,sha256=?',(raw,digest));m=dict(self.original,sha256=digest);self.meta(m)
            with self.subTest(raw=raw),self.assertRaises(RuntimeFault):self.check()
    def test_missing_acquisition_and_source_link_conflicts_refuse(self):
        for column,value in [('revision','wrong'),('generation',2),('grant_id','bad')]:
            self.writable();self.db.execute('UPDATE sources SET revision=?,generation=1,grant_id=?',('canvas-api-response-v1',self.saved['grant_id']));self.db.execute('UPDATE sources SET '+column+'=?',(value,))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('UPDATE sources SET revision=?,generation=1,grant_id=?',('canvas-api-response-v1',self.saved['grant_id']))
        self.db.execute('DELETE FROM source_acquisitions')
        with self.assertRaises(RuntimeFault):self.check()
    def test_unknown_other_acquisitions_and_deleted_parent_grants_unchecked(self):
        self.db.execute('DELETE FROM grants');self.db.execute("INSERT INTO source_acquisitions VALUES('unrelated','unchecked')")
        self.assertEqual(self.check()['api_source_count'],1)
    def test_consistent_source_claim_forgery_is_not_origin_proof(self):
        m=copy.deepcopy(self.original);m['origin']='https://forged.example.edu';m['account_id']='43';self.meta(m)
        self.assertEqual(self.check()['api_source_count'],1)
    def test_wrong_pin_writable_and_overflow_before_permit_read(self):
        with self.assertRaises(RuntimeFault):require_canvas_history(self.db,self.pin)
        original=self.db.execute('SELECT * FROM canvas_api_permits').fetchone()
        for _ in range(999):self.db.execute('INSERT INTO canvas_api_permits VALUES(?,?,?,?,?,?)',('canvas-api-read:'+str(uuid.uuid4()),)+original[1:])
        self.assertEqual(self.check()['permit_count'],1000);self.writable()
        self.db.execute('INSERT INTO canvas_api_permits VALUES(?,?,?,?,?,?)',('canvas-api-read:'+str(uuid.uuid4()),)+original[1:])
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_canvas_history(self.db,self.pin)
        self.assertFalse(any('SELECT grant_id,origin,account_id' in q for q in queries))
        with self.assertRaises(RuntimeFault):require_canvas_history(self.db,'0'*64)

if __name__=='__main__':unittest.main()
