import copy,hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker
from imperium.selected_uploads import SelectedUploads
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_fixture_acquisitions import require_fixture_acquisitions

class RetainedFixtureAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);root=Path(self.temp.name)
        self.b=Broker(root/'state');self.selected=SelectedUploads(self.b)
        self.fixtures=root/'fixtures';self.fixtures.mkdir();(self.fixtures/'synthetic.txt').write_bytes('PRIVATE_FIXTURE e\u0301  '.encode())
        self.b.grant('file','source-fixture');self.b.import_fixture(str(self.fixtures),'synthetic.txt','fixture-source','revision','file')
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
        self.original=json.loads(self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def replace(self,metadata):self.db.execute('UPDATE source_acquisitions SET metadata=? WHERE source_id=?',(json.dumps(metadata),'fixture-source'))
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;snapshot=self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall()
        r=require_fixture_acquisitions(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(snapshot,self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall())
        for flag in ['semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_FIXTURE',repr(r));return r
    def test_real_import_and_selected_history_with_revoked_grants_recovery(self):
        self.selected.admit(str(uuid.uuid4()),'note.txt',['supplied synthetic'],True,True);self.b.revoke('file');self.b.quarantine_restore()
        r=self.check();self.assertEqual((r['fixture_acquisition_count'],r['selected_count']),(1,1))
    def test_no_current_file_read_and_plain_registered_source_without_acquisition(self):
        (self.fixtures/'synthetic.txt').unlink();self.b.register_source('plain',b'plain','r','file')
        self.assertEqual(self.check()['fixture_acquisition_count'],1)
    def test_current_register_overwrite_removes_old_acquisition(self):
        self.b.register_source('fixture-source',b'new','new','file')
        self.assertEqual(self.check()['fixture_acquisition_count'],0)
    def test_closed_profile_links_names_and_types_refuse(self):
        for changes in [dict(kind='canvas-api-response-v1'),dict(source_id='wrong'),dict(revision='other'),dict(revision_origin='verified'),dict(sha256='0'*64),dict(grant_id='other'),dict(generation=True),dict(selected_name='../private.txt'),dict(coherence='atomic'),dict(extra=True)]:
            self.writable();m=copy.deepcopy(self.original);m.update(changes);self.replace(m)
            with self.subTest(changes=changes),self.assertRaisesRegex(RuntimeFault,'^state-fixture-acquisitions-unavailable$'):self.check()
    def test_file_identity_shape_size_nlink_boolean_and_integer_bounds_refuse(self):
        for changes in [dict(size=0),dict(nlink=2),dict(inode=True),dict(device=-1),dict(mtime_ns=2**129),dict(extra=1)]:
            self.writable();m=copy.deepcopy(self.original);m['file_identity'].update(changes);self.replace(m)
            with self.subTest(changes=changes),self.assertRaises(RuntimeFault):self.check()
    def test_duplicate_nonfinite_oversize_and_orphan_metadata_refuse(self):
        for raw in ['{"kind":1,"kind":2}','{"x":NaN}',' '*8193]:
            self.writable();self.db.execute('UPDATE source_acquisitions SET metadata=?',(raw,))
            with self.subTest(raw=raw[:20]),self.assertRaises(RuntimeFault):self.check()
        self.writable();self.replace(self.original);self.db.execute('DELETE FROM sources')
        with self.assertRaises(RuntimeFault):self.check()
    def test_orphan_selected_and_unknown_acquisition_profile_refuse(self):
        saved=self.selected.admit(str(uuid.uuid4()),'note.txt',['synthetic'],True,True)
        self.db.execute('DELETE FROM selected_uploads WHERE id=?',(saved['id'],))
        with self.assertRaises(RuntimeFault):self.check()
    def test_consistent_identity_and_content_forgery_not_current_provenance(self):
        m=copy.deepcopy(self.original);m['file_identity'].update(inode=1,device=0,mtime_ns=-1,ctime_ns=-1);self.replace(m)
        self.assertEqual(self.check()['fixture_acquisition_count'],1)
        self.writable();raw=b'forged';digest=hashlib.sha256(raw).hexdigest();m.update(sha256=digest);m['file_identity']['size']=len(raw)
        self.db.execute('UPDATE sources SET content=?,sha256=?',(raw,digest));self.replace(m)
        self.assertEqual(self.check()['fixture_acquisition_count'],1)
    def test_wrong_pin_and_writable_connection_refuse(self):
        with self.assertRaises(RuntimeFault):require_fixture_acquisitions(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        with self.assertRaises(RuntimeFault):require_fixture_acquisitions(self.db,'0'*64)
    def test_empty_utf8_import_and_consistently_invalid_utf8_refusal(self):
        (self.fixtures/'empty.txt').write_bytes(b'')
        self.b.import_fixture(str(self.fixtures),'empty.txt','empty-source','r','file')
        self.assertEqual(self.check()['fixture_acquisition_count'],2);self.writable()
        raw=b'\xff';digest=hashlib.sha256(raw).hexdigest();m=copy.deepcopy(self.original)
        m['sha256']=digest;m['file_identity']['size']=1
        self.db.execute("UPDATE sources SET content=?,sha256=? WHERE id='fixture-source'",(raw,digest));self.replace(m)
        with self.assertRaises(RuntimeFault):self.check()

if __name__=='__main__':unittest.main()
