import json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker
from imperium.reviewed_obligations import ReviewedObligations
from imperium.selected_uploads import SelectedUploads
from imperium.canvas_review_evidence import build_canvas_review_evidence
from imperium.projection_review import ENGINE_PROFILE
from imperium.projection_candidates import projection_candidates
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest
from tools.state_obligation_contexts import require_obligation_contexts
from tests.test_canvas_assignment import resource
from tests import test_projection_candidates as f

class ObligationContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.b=Broker(Path(self.temp.name)/'state');self.store=ReviewedObligations(self.b)
        human=dict(title='Synthetic',role='assignment-due',qualifier=None,applicability='unknown',signup='unknown',time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        r=SelectedUploads(self.b,'canvas').admit(str(uuid.uuid4()),'synthetic.json',[resource().decode()],True,True);self.canvas_source=r['source_id'];s=self.b.source_snapshot(r['source_id']);self.canvas_id=str(uuid.uuid4());self.store.admit_canvas(self.canvas_id,build_canvas_review_evidence(s)['evidence'],human)
        content,_,preview=f.ProjectionCandidateTests().build([f.MASTER,f.MOVE],[f._row('synthetic-weekly','2026-10-26T14:00:00Z','2026-11-09T16:00:00Z','2026-11-09T17:00:00Z')])
        r=SelectedUploads(self.b,'calendar').admit(str(uuid.uuid4()),'synthetic.ics',[content.decode()],True,True);self.calendar_source=r['source_id'];s=self.b.source_snapshot(r['source_id']);row=projection_candidates(preview,content,s)['candidates'][0]
        context=dict(kind='calendar-instance-v1',instance_id=row['instance_id'],engine_profile=ENGINE_PROFILE,preview=preview);self.projection_id=str(uuid.uuid4());self.store.admit(self.projection_id,row['citation'],row['quote'],dict(human,role='fixed-event'),projection=context)
        self.db=sqlite3.connect(self.b.task_path);self.addCleanup(self.db.close);self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');self.pin=schema_digest(self.db);self.writable()
    def writable(self):self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
    def check(self):
        self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');before=self.db.total_changes
        tables=('reviewed_obligations','reviewed_canvas_context','reviewed_projection_context');rows=[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in tables]
        r=require_obligation_contexts(self.db,self.pin);self.assertEqual(before,self.db.total_changes);self.assertEqual(rows,[self.db.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in tables]);self.assertNotIn('Synthetic',repr(r))
        for k in ('semantic_rows_validated','all_historical_contexts_validated','provenance_validated','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        return r
    def test_real_canvas_projection_forgotten_revoked_epoch_recovery(self):
        self.store.forget(self.canvas_id);self.b.revoke('canvas-upload:'+self.canvas_source.split(':')[1]);self.b.quarantine_restore();self.db.execute("UPDATE meta SET value=? WHERE key='epoch'",(str(uuid.uuid4()),))
        self.assertEqual(self.check()['matched_context_count'],2)
    def test_missing_context_orphan_and_cross_kind_links_refuse(self):
        mutations=[('DELETE FROM reviewed_canvas_context',()),('UPDATE reviewed_projection_context SET review_id=?',(str(uuid.uuid4()),)),('UPDATE reviewed_canvas_context SET assignment_key=?',('a'*64,))]
        for sql,args in mutations:
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute(sql,args);self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_obligation_contexts(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_matching_projection_preview_tamper_refuses(self):
        raw=self.db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0];context=json.loads(raw);context['preview']={};self.db.execute('UPDATE reviewed_projection_context SET context=?',(json.dumps(context),))
        with self.assertRaises(RuntimeFault):self.check()
    def test_missing_version_keeps_structurally_linked_context_unconfirmed(self):
        self.db.execute('DELETE FROM sources WHERE id=?',(self.calendar_source,));raw=self.db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0];context=json.loads(raw);context['preview']={};self.db.execute('UPDATE reviewed_projection_context SET context=?',(json.dumps(context),))
        r=self.check();self.assertEqual((r['matched_context_count'],r['unconfirmed_context_count']),(1,1))
    def test_context_duplicate_json_and_nonfinite_refuse(self):
        for value in ('{"kind":"x","kind":"y"}','{"x":NaN}'):
            self.writable();self.db.execute('SAVEPOINT candidate');self.db.execute('UPDATE reviewed_canvas_context SET context=?',(value,));self.db.execute('PRAGMA query_only=ON')
            with self.assertRaises(RuntimeFault):require_obligation_contexts(self.db,self.pin)
            self.db.execute('PRAGMA query_only=OFF');self.db.execute('ROLLBACK TO candidate');self.db.execute('RELEASE candidate')
    def test_writable_wrong_schema_before_context_materialization(self):
        with self.assertRaises(RuntimeFault):require_obligation_contexts(self.db,self.pin)
        self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');q=[];self.db.set_trace_callback(q.append)
        with self.assertRaises(RuntimeFault):require_obligation_contexts(self.db,'0'*64)
        self.assertFalse(any('SELECT review_id' in sql for sql in q))

    def test_exact1000_contexts_and1001_refuse_before_materialization(self):
        import hashlib
        from imperium.projection_review import _encode
        self.db.execute('DELETE FROM reviewed_canvas_context');self.db.execute('DELETE FROM reviewed_obligations WHERE id=?',(self.canvas_id,));self.db.execute('DELETE FROM sources WHERE id=?',(self.calendar_source,))
        stored=self.db.execute('SELECT source_id,grant_id,generation,revision,sha256,store_epoch,citation FROM reviewed_obligations').fetchone()
        raw=self.db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0]
        for i in range(999):
            identifier=str(uuid.uuid4());context=json.loads(raw);context['instance_id']='synthetic-'+str(i)
            key=hashlib.sha256(_encode(list(stored[:6])+[ENGINE_PROFILE,context['instance_id'],json.loads(stored[6])]).encode()).hexdigest()
            self.db.execute('INSERT INTO reviewed_obligations SELECT ?,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,forgotten,?,NULL FROM reviewed_obligations WHERE id=?',(identifier,key,self.projection_id))
            self.db.execute('INSERT INTO reviewed_projection_context VALUES(?,?,?)',(identifier,key,json.dumps(context)))
        self.assertEqual(self.check()['unconfirmed_context_count'],1000);self.writable()
        self.db.execute('INSERT INTO reviewed_projection_context VALUES(?,?,?)',(str(uuid.uuid4()),'a'*64,'{}'));self.db.commit();self.db.execute('PRAGMA query_only=ON');self.db.execute('BEGIN');q=[];self.db.set_trace_callback(q.append)
        with self.assertRaises(RuntimeFault):require_obligation_contexts(self.db,self.pin)
        self.assertFalse(any('SELECT review_id,instance_key,context' in sql for sql in q))

    def test_unavailable_canvas_name_citation_boolean_generation_refuses(self):
        import hashlib
        from imperium.projection_review import _encode
        self.db.execute('DELETE FROM sources WHERE id=?',(self.canvas_source,));raw=self.db.execute('SELECT context FROM reviewed_canvas_context').fetchone()[0];context=json.loads(raw);context['citations']['/name']['grant_generation']=True
        key=hashlib.sha256(_encode(context).encode()).hexdigest()
        self.db.execute('UPDATE reviewed_canvas_context SET context=?,assignment_key=?',(json.dumps(context),key));self.db.execute('UPDATE reviewed_obligations SET canvas_key=? WHERE id=?',(key,self.canvas_id))
        with self.assertRaises(RuntimeFault):self.check()
    def test_unavailable_noncalendar_family_projection_link_refuses(self):
        import hashlib
        from imperium.projection_review import _encode
        row=self.db.execute('SELECT generation,sha256,store_epoch,citation FROM reviewed_obligations WHERE id=?',(self.projection_id,)).fetchone();citation=json.loads(row[3]);citation.update(source_id='plain',revision='v1')
        context=json.loads(self.db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0]);fields=['plain','g',row[0],'v1',row[1],row[2],ENGINE_PROFILE,context['instance_id'],citation];key=hashlib.sha256(_encode(fields).encode()).hexdigest()
        self.db.execute('UPDATE reviewed_obligations SET source_id=?,grant_id=?,revision=?,citation=?,projection_key=? WHERE id=?',('plain','g','v1',json.dumps(citation),key,self.projection_id));self.db.execute('UPDATE reviewed_projection_context SET instance_key=?',(key,))
        with self.assertRaises(RuntimeFault):self.check()

    def test_unavailable_calendar_family_nonuuid_writer_identity_preserved(self):
        import hashlib
        from imperium.projection_review import _encode
        row=self.db.execute('SELECT generation,revision,sha256,store_epoch,citation FROM reviewed_obligations WHERE id=?',(self.projection_id,)).fetchone();citation=json.loads(row[4]);citation['source_id']='calendar:synthetic'
        context=json.loads(self.db.execute('SELECT context FROM reviewed_projection_context').fetchone()[0]);fields=['calendar:synthetic','calendar-upload:synthetic',row[0],row[1],row[2],row[3],ENGINE_PROFILE,context['instance_id'],citation];key=hashlib.sha256(_encode(fields).encode()).hexdigest()
        self.db.execute('UPDATE reviewed_obligations SET source_id=?,grant_id=?,citation=?,projection_key=? WHERE id=?',('calendar:synthetic','calendar-upload:synthetic',json.dumps(citation),key,self.projection_id));self.db.execute('UPDATE reviewed_projection_context SET instance_key=?',(key,))
        self.assertEqual(self.check()['unconfirmed_context_count'],1)

if __name__=='__main__':unittest.main()
