import hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_obligation_sources import require_obligation_sources

class ObligationSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state')
        self.b.grant('g','source-fixture');self.quote='PRIVATE_CANARY e\u0301  ';self.b.register_source('plain',self.quote.encode(),'v1','g')
        s=self.b.source_snapshot('plain');self.c=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        self.h=dict(title='Study',role='action-request',qualifier=None,applicability='unknown',signup='unknown',time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        self.store=ReviewedObligations(self.b);self.id=str(uuid.uuid4());self.store.admit(self.id,self.c,self.quote,self.h)
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close);self.pin_schema()
    def pin_schema(self):
        self.db.rollback();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');before=self.db.total_changes
        snapshot=[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('sources','reviewed_obligations')]
        r=require_obligation_sources(self.db,self.pin);self.assertEqual(before,self.db.total_changes)
        self.assertEqual(snapshot,[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('sources','reviewed_obligations')]);self.assertNotIn('PRIVATE_CANARY',repr(r))
        for k in ('semantic_rows_validated','all_historical_source_quotes_validated','contexts_validated','provenance_validated','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        return r
    def test_actual_matching_unicode_forgotten_revoked_recovery_and_old_epoch(self):
        self.store.forget(self.id);self.b.revoke('g');self.b.quarantine_restore()
        self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.assertEqual(self.check()['matched_count'],1)
    def test_actual_overwrite_then_missing_source_preserves_history(self):
        self.b.register_source('plain',b'new content','v2','g')
        r=self.check();self.assertEqual((r['matched_count'],r['overwritten_source_count']),(0,1));self.writable();self.db.execute('DELETE FROM sources')
        self.assertEqual(self.check()['missing_source_count'],1)
    def test_matching_source_quote_rewrite_and_offset_forgery_refuse(self):
        for quote,citation in [('X'*len(self.quote.encode()),self.c),(self.quote,dict(self.c,start=1,end=1+len(self.quote.encode())))]:
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE reviewed_obligations SET quote=?,citation=?',(quote,json.dumps(citation)));self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_obligation_sources(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_consistent_pair_forgery_and_unchecked_context_not_provenance(self):
        quote='Forged claims';digest=hashlib.sha256(quote.encode()).hexdigest();citation=dict(self.c,sha256=digest,end=len(quote))
        self.db.execute('UPDATE sources SET content=?,sha256=?',(quote.encode(),digest));self.db.execute('UPDATE reviewed_obligations SET quote=?,sha256=?,citation=?',(quote,digest,json.dumps(citation)))
        self.db.execute('INSERT INTO reviewed_projection_context VALUES(?,?,?)',(self.id,'a'*64,'unchecked'))
        self.assertEqual(self.check()['matched_count'],1)
    def test_real_canvas_message_quotes_and_tampering(self):
        from imperium.selected_uploads import SelectedUploads
        from imperium.canvas_review_evidence import build_canvas_review_evidence
        from imperium.gmail_message import decode_gmail_message
        from tests.test_canvas_assignment import resource
        from tests.test_gmail_citation import _resource,_plain
        for kind,content in [('canvas',resource()),('message',_resource(_plain('Synthetic reply')))]:
            receipt=SelectedUploads(self.b,kind).admit(str(uuid.uuid4()),'synthetic.json',[content.decode()],True,True);s=self.b.source_snapshot(receipt['source_id'])
            if kind=='canvas':self.store.admit_canvas(str(uuid.uuid4()),build_canvas_review_evidence(s)['evidence'],dict(self.h,role='assignment-due'))
            else:
                part=decode_gmail_message(content)['texts'][0];quote='Synthetic reply';c=dict(basis='gmail-decoded-part-v1',source_id=s.source_id,revision=s.revision,grant_generation=s.generation,store_epoch=s.store_epoch,resource_sha256=s.sha256,part_path=part['path'],decoded_sha256=part['decoded_sha256'],quote_start=0,quote_end=len(quote),offset_basis='decoded-utf8-bytes')
                self.store.admit(str(uuid.uuid4()),c,quote,dict(self.h,role='reply-needed'))
        self.pin_schema();self.assertEqual(self.check()['matched_count'],3)
        for revision in ('selected-gmail-message-v1','selected-canvas-assignment-v1'):
            self.writable();row=self.db.execute('SELECT id,quote FROM reviewed_obligations WHERE revision=?',(revision,)).fetchone();self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE reviewed_obligations SET quote=? WHERE id=?',('X'*len(row[1].encode()),row[0]));self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_obligation_sources(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_schema_and_writable_refuse_before_added_source_lookup(self):
        with self.assertRaises(RuntimeFault):require_obligation_sources(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');q=[];self.db.set_trace_callback(q.append)
        with self.assertRaises(RuntimeFault):require_obligation_sources(self.db,'0'*64)
        self.assertFalse(any('SELECT id,content,revision' in x for x in q))

if __name__=='__main__':unittest.main()
