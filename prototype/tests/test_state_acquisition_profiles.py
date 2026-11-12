import copy,json,sqlite3,tempfile,threading,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from imperium.broker import Broker
from imperium.selected_uploads import SelectedUploads
from imperium.browser_selection import BrowserSelectionStore
from imperium.canvas_account_sources import CanvasAccountSources
from imperium.canvas_read import CanvasReadPage,_path
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_acquisition_profiles import require_acquisition_profiles
from tools.state_fixture_acquisitions import require_fixture_acquisitions
from tools.state_canvas_history import require_canvas_history

class AcquisitionProfilesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);root=Path(self.temp.name)
        self.b=Broker(root/'state');self.selected=SelectedUploads(self.b);self.browser=BrowserSelectionStore(self.b)
        class Client:
            def __init__(self,origin,current,credential):self.origin=origin
            def read(self,operation,course_id,*,cancel):return CanvasReadPage(self.origin,operation,_path(operation,course_id),b'{"id":71}')
            def close(self):pass
        self.s=CanvasAccountSources(self.b,'https://school.example.edu','42',lambda *args:'SYNTHETIC_ONLY',_client=Client);self.addCleanup(self.s.close)
        self.s.issue([dict(operation='course',course_id=71)],expected_generation=0,human_confirmed=True,allow_read=True,allow_storage=True)
        self.api=self.s.read('course',71,cancel=threading.Event())
        self.b.grant('fixture','source-fixture');self.fixtures=root/'fixtures';self.fixtures.mkdir();(self.fixtures/'note.txt').write_text('PRIVATE_MIXED e\u0301  ')
        self.b.import_fixture(str(self.fixtures),'note.txt','import','r','fixture')
        self.selected.admit(str(uuid.uuid4()),'upload.txt',['PRIVATE_MIXED text'],True,True)
        packet=dict(version=1,kind='browser-selection',text='PRIVATE_MIXED browser',source=dict(url='https://example.test/course',tab_id=1,document_id='doc',received_at_ms=0),authority='read-only-source',page='unverified')
        self.browser.admit(str(uuid.uuid4()),packet,True,True)
        self.b.register_source('plain',b'plain','r','fixture')
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;rows=self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall()
        r=require_acquisition_profiles(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(rows,self.db.execute('SELECT * FROM source_acquisitions ORDER BY source_id').fetchall())
        for flag in ['semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_MIXED',repr(r));return r
    def test_actual_mixed_history_and_conservative_legacy_policy(self):
        r=self.check();self.assertEqual((r['selected_count'],r['fixture_acquisition_count'],r['api_source_count'],r['plain_source_count'],r['permit_count']),(2,1,1,1,1))
        with self.assertRaises(RuntimeFault):require_fixture_acquisitions(self.db,self.pin)
    def test_plain_canvas_prefix_labels_pass_new_dispatcher_legacy_canvas_stays_strict(self):
        for name in ['canvas-api:'+str(uuid.uuid4()),'canvas-api:notes']:self.b.register_source(name,b'plain','caller-label','fixture')
        self.assertEqual(self.check()['plain_source_count'],3)
        with self.assertRaises(RuntimeFault):require_canvas_history(self.db,self.pin)
    def test_fixture_import_with_canvas_label_is_not_api(self):
        self.b.import_fixture(str(self.fixtures),'note.txt','canvas-api:notes','r','fixture')
        self.assertEqual(self.check()['fixture_acquisition_count'],2)
    def test_missing_api_metadata_and_partial_signature_tamper_refuse(self):
        raw=self.db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',(self.api['source_id'],)).fetchone()[0]
        self.db.execute('DELETE FROM source_acquisitions WHERE source_id=?',(self.api['source_id'],))
        with self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('UPDATE sources SET revision=? WHERE id=?',('plain',self.api['source_id']))
        with self.assertRaises(RuntimeFault):self.check() # generation-1 child tuple still selects Canvas
        self.writable();self.db.execute('INSERT INTO source_acquisitions VALUES(?,?)',(self.api['source_id'],raw))
        self.db.execute('UPDATE sources SET grant_id=? WHERE id=?',('fixture',self.api['source_id']))
        with self.assertRaises(RuntimeFault):self.check() # metadata still selects Canvas
    def test_unknown_or_orphan_acquisition_refuses(self):
        self.db.execute("INSERT INTO source_acquisitions VALUES('plain','{}')")
        with self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute("DELETE FROM source_acquisitions WHERE source_id='plain'");self.db.execute("INSERT INTO source_acquisitions VALUES('missing','{}')")
        with self.assertRaises(RuntimeFault):self.check()
    def test_deleted_selected_row_is_not_silently_plain(self):
        self.db.execute('DELETE FROM selected_uploads')
        with self.assertRaises(RuntimeFault):self.check()
    def test_revoke_epoch_recovery_history_unchanged(self):
        self.s.revoke();self.b.revoke('fixture')
        self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),));self.db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        self.assertEqual(self.check()['api_source_count'],1)
    def test_actual_api_id_explicitly_overwritten_as_plain_fixture_source(self):
        self.b.grant(self.api['grant_id'],'source-fixture')
        self.b.register_source(self.api['source_id'],b'new fixture','new-caller-label',self.api['grant_id'])
        r=self.check();self.assertEqual((r['api_source_count'],r['plain_source_count']),(0,2))
    def test_wrong_pin_precedes_permit_and_fixture_helpers(self):
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        with patch('tools.state_acquisition_profiles._permit_history') as permit,patch('tools.state_acquisition_profiles._fixture_acquisition') as fixture:
            with self.assertRaises(RuntimeFault):require_acquisition_profiles(self.db,'0'*64)
            permit.assert_not_called();fixture.assert_not_called()
    def test_consistent_claim_forgery_remains_no_provenance(self):
        raw=self.db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',(self.api['source_id'],)).fetchone()[0];m=json.loads(raw);m['origin']='https://forged.example.edu'
        self.db.execute('UPDATE source_acquisitions SET metadata=? WHERE source_id=?',(json.dumps(m),self.api['source_id']))
        self.assertEqual(self.check()['api_source_count'],1)
    def test_plain_prefix_overlap_does_not_relax_api_revision_or_invalid_metadata(self):
        name='canvas-api:'+str(uuid.uuid4());self.b.register_source(name,b'plain','canvas-api-response-v1','fixture')
        with self.assertRaises(RuntimeFault):self.check()

if __name__=='__main__':unittest.main()
