import hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.selected_uploads import SelectedUploads
from imperium.browser_selection import BrowserSelectionStore
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_selected_history import require_selected_history,_chunks

class RetainedSelectedHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state')
        self.stores={kind:SelectedUploads(self.b,kind) for kind in ['text','calendar','message','canvas']}
        self.browser=BrowserSelectionStore(self.b);self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def text(self,value='PRIVATE_SELECTED e\u0301  '):
        return self.stores['text'].admit(str(uuid.uuid4()),'note.txt',_chunks(value.encode()),True,True)
    def browser_row(self):
        packet=dict(version=1,kind='browser-selection',text='PRIVATE_SELECTED browser',source=dict(url='https://canvas.example.test/courses/1',tab_id=7,document_id='doc',received_at_ms=123),authority='read-only-source',page='unverified')
        return self.browser.admit(str(uuid.uuid4()),packet,True,True)
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN')
        before=self.db.total_changes;snapshot=self.db.execute('SELECT * FROM sources ORDER BY id').fetchall()
        r=require_selected_history(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertTrue(self.db.in_transaction)
        self.assertEqual(snapshot,self.db.execute('SELECT * FROM sources ORDER BY id').fetchall())
        for flag in ['semantic_rows_validated','provenance_validated','consent_renewed','ready_to_start']:self.assertFalse(r[flag])
        self.assertNotIn('PRIVATE_SELECTED',repr(r));return r
    def test_actual_four_uploads_and_browser_claims_preserved(self):
        self.text();self.browser_row();fixtures=Path(__file__).resolve().parents[1]/'fixtures'
        for kind,name,label in [('calendar','calendar-chat.ics','calendar.ics'),('message','gmail-message.json','message.json'),('canvas','canvas-assignment.json','canvas.json')]:
            raw=(fixtures/name).read_bytes();saved=self.stores[kind].admit(str(uuid.uuid4()),label,_chunks(raw),True,True)
            self.assertEqual(self.b.source_snapshot(saved['source_id']).content,raw)
        r=self.check();self.assertEqual((r['selected_count'],r['browser_claim_count']),(5,1))
    def test_forget_regrant_capability_and_recovery_history_not_eligibility(self):
        receipt=self.text();self.stores['text'].forget(receipt['id']);self.b.grant(receipt['grant_id'],'source-fixture');self.b.quarantine_restore()
        self.assertEqual(self.check()['selected_count'],1)
    def test_original_unicode_chunk_boundaries_preserve_bytes(self):
        text='é😀'*2000;receipt=self.text(text)
        self.assertEqual(self.b.source_snapshot(receipt['source_id']).content,text.encode())
        self.assertEqual(self.check()['selected_count'],1)
    def test_exact1000_selected_and_overflow_before_selected_read(self):
        saved=self.text();source=self.db.execute('SELECT * FROM sources').fetchone();acquisition=self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0]
        for _ in range(999):
            identity=str(uuid.uuid4());sid='selected:'+identity;gid='upload:'+identity
            self.db.execute("INSERT INTO grants VALUES(?,1,1,'selected-text')",(gid,))
            self.db.execute('INSERT INTO sources VALUES(?,?,?,?,?,1)',(sid,source[1],source[2],source[3],gid))
            self.db.execute('INSERT INTO source_acquisitions VALUES(?,?)',(sid,acquisition))
            self.db.execute('INSERT INTO selected_uploads VALUES(?,?,?,?,?,?)',(identity,saved['filename'],saved['sha256'],sid,gid,saved['origin']))
        self.assertEqual(self.check()['selected_count'],1000);self.writable()
        self.db.execute('INSERT INTO selected_uploads VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),saved['filename'],saved['sha256'],saved['source_id'],saved['grant_id'],saved['origin']))
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');queries=[];self.db.set_trace_callback(queries.append)
        with self.assertRaises(RuntimeFault):require_selected_history(self.db,self.pin)
        self.assertFalse(any('SELECT id,filename,sha256,source_id' in q for q in queries))
    def test_metadata_closed_flags_and_count_types(self):
        self.text();original=json.loads(self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
        for changes in [dict(human_selected=1),dict(acknowledged=1),dict(bytes=True),dict(extra='bad'),dict(scope='authority')]:
            self.writable();m=dict(original);m.update(changes);self.db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(m),))
            with self.subTest(changes=changes),self.assertRaises(RuntimeFault):self.check()
    def test_source_and_selected_link_conflicts_refuse(self):
        self.text()
        for column,value in [('source_id','missing'),('grant_id','wrong'),('id','bad'),('filename','bad/path.txt'),('origin','forged')]:
            self.writable();row=self.db.execute('SELECT id,filename,sha256,source_id,grant_id,origin FROM selected_uploads').fetchone()
            self.db.execute('UPDATE selected_uploads SET '+column+'=?',(value,))
            with self.subTest(column=column),self.assertRaises(RuntimeFault):self.check()
            self.writable();self.db.execute('DELETE FROM selected_uploads');self.db.execute('INSERT INTO selected_uploads VALUES(?,?,?,?,?,?)',row)
    def test_browser_claims_rebuild_packet_hash(self):
        self.browser_row();original=json.loads(self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
        for field,value in [('packet_sha256','0'*64),('page','verified'),('browser_claims',dict(url='https://evil.example.test/',tab_id=7,document_id='doc',received_at_ms=123))]:
            self.writable();m=dict(original);m[field]=value;self.db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(m),))
            with self.subTest(field=field),self.assertRaises(RuntimeFault):self.check()
    def test_missing_acquisition_and_invalid_json_refuse(self):
        self.text()
        for raw in ['{}','{"bytes":1,"bytes":2}','{"x":NaN}',' '*16385]:
            self.writable();self.db.execute('UPDATE source_acquisitions SET metadata=?',(raw,))
            with self.subTest(raw=raw[:20]),self.assertRaises(RuntimeFault):self.check()
        self.writable();self.db.execute('DELETE FROM source_acquisitions')
        with self.assertRaises(RuntimeFault):self.check()
    def test_wrong_pin_writable_and_source_generation_refuse(self):
        with self.assertRaises(RuntimeFault):require_selected_history(self.db,self.pin)
        self.text();self.db.execute('UPDATE sources SET generation=2')
        with self.assertRaises(RuntimeFault):self.check()
        with self.assertRaises(RuntimeFault):require_selected_history(self.db,'0'*64)
    def test_consistent_claim_forgery_and_other_acquisitions_not_checked(self):
        self.browser_row();m=json.loads(self.db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
        from imperium.browser_selection import validate_browser_selection
        claims=dict(m['browser_claims'],document_id='forged-doc')
        record=validate_browser_selection(dict(version=1,kind='browser-selection',text='PRIVATE_SELECTED browser',source=claims,authority='read-only-source',page='unverified'))
        m.update(browser_claims=claims,packet_sha256=record.packet_sha256);self.db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(m),))
        self.db.commit();self.b.grant('s','source-fixture');self.b.register_source('other',b'other','r','s');self.db.execute("INSERT INTO source_acquisitions VALUES('other','unchecked')")
        self.assertEqual(self.check()['browser_claim_count'],1)

if __name__=='__main__':unittest.main()
