import json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_obligation_rows import require_obligation_rows

class ObligationRowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state')
        self.b.grant('g','source-fixture');self.quote='PRIVATE_CANARY e\u0301  ';self.b.register_source('plain',self.quote.encode(),'v1','g')
        s=self.b.source_snapshot('plain');self.c=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        self.h=dict(title='Study',role='action-request',qualifier=None,applicability='unknown',signup='unknown',time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        self.store=ReviewedObligations(self.b);self.id=str(uuid.uuid4());self.store.admit(self.id,self.c,self.quote,self.h)
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close);self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');before=self.db.total_changes
        rows=self.db.execute('SELECT * FROM reviewed_obligations').fetchall();r=require_obligation_rows(self.db,self.pin)
        self.assertEqual(before,self.db.total_changes);self.assertEqual(rows,self.db.execute('SELECT * FROM reviewed_obligations').fetchall());self.assertNotIn('PRIVATE_CANARY',repr(r))
        for k in ('semantic_rows_validated','source_quotes_validated','contexts_validated','provenance_validated','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        return r
    def test_real_admission_forgotten_overwritten_source_revocation_epoch_recovery(self):
        self.store.forget(self.id);self.b.register_source('plain',b'replacement','v2','g');self.b.revoke('g');self.b.quarantine_restore()
        self.assertEqual(self.check()['citation_counts'],dict(raw=1,message=0,canvas=0))
    def test_bad_fields_human_duplicates_and_offsets_refuse(self):
        for column,value in [('id','bad'),('store_epoch','bad'),('generation',0),('sha256','A'*64),('forgotten',2),('human','{"title":"a","title":"b"}'),('human',json.dumps(dict(self.h,minutes=True))),('citation',json.dumps(dict(self.c,end=1))),('projection_key','bad')]:
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE reviewed_obligations SET '+column+'=?',(value,));self.db.execute('PRAGMA query_only=ON')
            with self.subTest(column=column),self.assertRaises(RuntimeFault):require_obligation_rows(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_consistent_forgery_missing_source_and_unchecked_context_explicit(self):
        self.db.execute('DELETE FROM sources');self.db.execute('DELETE FROM grants');self.db.execute('UPDATE reviewed_obligations SET quote=?',('X'*len(self.quote.encode()),))
        self.db.execute('INSERT INTO reviewed_projection_context VALUES(?,?,?)',(self.id,'a'*64,'unchecked'))
        self.assertEqual(self.check()['retained_count'],1)
    def test_pin_writable_and_1000_before_materialization(self):
        with self.assertRaises(RuntimeFault):require_obligation_rows(self.db,self.pin)
        for i in range(999):self.db.execute('INSERT INTO reviewed_obligations SELECT ?,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,forgotten,NULL,NULL FROM reviewed_obligations LIMIT 1',(str(uuid.uuid4()),))
        self.assertEqual(self.check()['retained_count'],1000);self.writable()
        self.db.execute('INSERT INTO reviewed_obligations SELECT ?,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,forgotten,NULL,NULL FROM reviewed_obligations LIMIT 1',(str(uuid.uuid4()),));self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');q=[];self.db.set_trace_callback(q.append)
        with self.assertRaises(RuntimeFault):require_obligation_rows(self.db,self.pin)
        self.assertFalse(any('SELECT id,source_id,grant_id' in s for s in q))

    def test_real_canvas_and_message_admissions_with_closed_citations(self):
        from imperium.selected_uploads import SelectedUploads
        from imperium.canvas_review_evidence import build_canvas_review_evidence
        from imperium.gmail_message import decode_gmail_message
        from tests.test_canvas_assignment import resource
        from tests.test_gmail_citation import _resource, _plain
        for kind,content in [('canvas',resource()),('message',_resource(_plain('Synthetic reply')) )]:
            upload=SelectedUploads(self.b,kind)
            receipt=upload.admit(str(uuid.uuid4()),'synthetic.json',[content.decode()],True,True)
            snapshot=self.b.source_snapshot(receipt['source_id'])
            if kind=='canvas':
                evidence=build_canvas_review_evidence(snapshot)['evidence']
                self.store.admit_canvas(str(uuid.uuid4()),evidence,dict(self.h,role='assignment-due'))
            else:
                part=decode_gmail_message(content)['texts'][0];quote='Synthetic reply'
                citation=dict(basis='gmail-decoded-part-v1',source_id=snapshot.source_id,revision=snapshot.revision,grant_generation=snapshot.generation,store_epoch=snapshot.store_epoch,resource_sha256=snapshot.sha256,part_path=part['path'],decoded_sha256=part['decoded_sha256'],quote_start=0,quote_end=len(quote),offset_basis='decoded-utf8-bytes')
                self.store.admit(str(uuid.uuid4()),citation,quote,dict(self.h,role='reply-needed'))
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
        self.assertEqual(self.check()['citation_counts'],dict(raw=1,message=1,canvas=1))
        for revision in ('selected-gmail-message-v1','selected-canvas-assignment-v1'):
            self.writable();row=self.db.execute('SELECT id,citation FROM reviewed_obligations WHERE revision=?',(revision,)).fetchone();citation=json.loads(row[1]);citation['grant_generation']=True
            self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE reviewed_obligations SET citation=? WHERE id=?',(json.dumps(citation),row[0]));self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_obligation_rows(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')

    def test_raw_offsets_cannot_claim_gmail_revision(self):
        revision='selected-gmail-message-v1'
        self.db.execute('UPDATE reviewed_obligations SET revision=?,citation=?',(revision,json.dumps(dict(self.c,revision=revision))))
        with self.assertRaises(RuntimeFault):self.check()

if __name__=='__main__':unittest.main()
