"""Real disposable broker/store Canvas admissions; no accounts or live effects."""
import copy
import json
import sqlite3
import tempfile
import unittest
import uuid
from unittest.mock import patch

from imperium.broker import Broker, Rejected, database
from imperium.canvas_review_evidence import build_canvas_review_evidence
from imperium.reviewed_obligations import ReviewedObligations
from imperium.selected_uploads import SelectedUploads
from tests.test_canvas_assignment import resource


class CanvasReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(self.temp.name)
        self.uploads=SelectedUploads(self.broker,'canvas')
        self.upload_id=str(uuid.uuid4())
        receipt=self.uploads.admit(self.upload_id,'synthetic.json',[resource().decode()],True,True)
        self.source_id=receipt['source_id']
        self.source=self.broker.source_snapshot(self.source_id)
        self.evidence=build_canvas_review_evidence(self.source)['evidence']
        self.store=ReviewedObligations(self.broker)
        self.human=dict(title='Human report work',role='assignment-due',qualifier=None,
            applicability='unknown',signup='unknown',time_form='unresolved',date=None,
            start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        self.id=str(uuid.uuid4())

    def admit(self, **changes):
        return self.store.admit_canvas(self.id,self.evidence,dict(self.human,**changes))

    def counts(self):
        with database(self.broker.task_path) as db:
            return tuple(db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                for table in ['reviewed_obligations','reviewed_canvas_context'])

    def test_persistence_idempotence_evidence_unknowns_and_no_effects(self):
        result=self.admit();self.assertFalse(result['schedule_eligible'])
        again=self.store.admit_canvas(str(uuid.uuid4()),self.evidence,self.human)
        self.assertEqual(again['id'],self.id);self.assertTrue(again['idempotent'])
        reopened=ReviewedObligations(Broker(self.temp.name))
        row=reopened.read([self.id])['rows'][0]
        self.assertEqual(row['canvas']['evidence'],self.evidence)
        self.assertEqual(row['canvas']['student_identity'],'unverified')
        self.assertEqual(row['quote'],self.evidence['fields']['/name']['value'])
        self.assertNotIn('projection',row)
        self.assertEqual(reopened.planning_inputs([self.id])['work'],[])
        self.assertEqual(self.counts(),(1,1));self.assertEqual(self.broker.effects(),[])
        self.assertEqual(self.broker.recall(),[])

    def test_only_explicit_human_time_and_applicability_can_enter_planning(self):
        changes=dict(applicability='applicable',time_form='instant',earliest='2031-08-01T10:00:00Z',
            deadline='2031-08-01T12:00:00Z',minutes=45)
        result=self.admit(**changes);self.assertTrue(result['schedule_eligible'])
        planned=self.store.propose([self.id],'2031-08-01T10:00:00Z','2031-08-01T12:00:00Z')
        self.assertTrue(planned['feasible_for_selected_reviewed_inputs'])
        self.assertEqual(planned['rows'][0]['human']['deadline'],changes['deadline'])
        self.assertNotEqual(changes['deadline'],self.evidence['fields']['/due_at'].get('value'))
        self.assertIn('human-supplied',planned['rows'][0]['canvas']['authority'])
        self.assertEqual(planned['effects'],[])
        with self.assertRaises(Rejected):self.admit(**dict(changes,minutes=90))

    def test_raw_name_or_partial_bundle_cannot_admit_and_writes_nothing(self):
        for section in ('fields','citations'):
            bad=copy.deepcopy(self.evidence);del bad[section]['/due_at']
            with self.assertRaises(Rejected):self.store.admit_canvas(self.id,bad,self.human)
        citation=self.evidence['citations']['/name']
        with self.assertRaises(Rejected):
            self.store.admit(self.id,citation,self.evidence['fields']['/name']['value'],self.human)
        with self.assertRaisesRegex(Rejected,'assignment role'):
            self.admit(role='registration-deadline')
        self.assertEqual(self.counts(),(0,0))

    def test_revoke_before_atomic_admit_and_after_admit_excludes(self):
        from imperium.reviewed_inputs import validate_human
        def revoked(quote,human):
            result=validate_human(quote,human)
            self.uploads.forget(self.upload_id)
            return result
        with patch('imperium.reviewed_inputs.validate_human',side_effect=revoked):
            with self.assertRaises(Rejected):self.admit()
        self.assertEqual(self.counts(),(0,0))

    def test_context_loss_corruption_marker_and_cross_kind_conflict_exclude_replay(self):
        mutations=["DELETE FROM reviewed_canvas_context",
                   "UPDATE reviewed_canvas_context SET context='{}'",
                   "UPDATE reviewed_canvas_context SET context='['",
                   "UPDATE reviewed_obligations SET canvas_key=NULL",
                   "UPDATE reviewed_obligations SET canvas_key='wrong'",
                   "UPDATE reviewed_obligations SET citation='{}'",
                   "UPDATE reviewed_obligations SET projection_key='wrong'",
                   "UPDATE reviewed_canvas_context SET assignment_key='wrong'"]
        for sql in mutations:
            with self.subTest(sql=sql):
                self.setUp();self.admit()
                with database(self.broker.task_path) as db:db.execute(sql)
                result=self.store.read([self.id]);self.assertEqual(result['rows'],[])
                self.assertEqual(result['omitted'][0]['reason'],'source-or-grant-stale')
                with self.assertRaises(Rejected):self.admit()

    def test_source_forget_changed_bytes_generation_and_epoch_exclude(self):
        for mutation in ('forget','bytes','generation','epoch'):
            with self.subTest(mutation=mutation):
                self.setUp();self.admit()
                if mutation=='forget':self.uploads.forget(self.upload_id)
                else:
                    with database(self.broker.task_path) as db:
                        if mutation=='bytes':db.execute('UPDATE sources SET content=? WHERE id=?',(b'changed',self.source_id))
                        elif mutation=='generation':db.execute('UPDATE grants SET generation=generation+1 WHERE id=?',(self.source.grant_id,))
                        else:db.execute("UPDATE meta SET value='restored-epoch' WHERE key='epoch'")
                self.assertEqual(self.store.read([self.id])['rows'],[])
                with self.assertRaises(Rejected):self.admit()

    def test_context_insert_failure_rolls_back_base_row(self):
        with database(self.broker.task_path) as db:
            db.execute("CREATE TRIGGER synthetic_context_failure BEFORE INSERT ON reviewed_canvas_context BEGIN SELECT RAISE(ABORT,'synthetic-failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.admit()
        self.assertEqual(self.counts(),(0,0))

    def test_forgotten_row_cannot_replay_or_reappear_through_new_id(self):
        self.admit();self.store.forget(self.id)
        self.assertEqual(self.store.read([self.id])['rows'],[])
        with self.assertRaises(Rejected):self.admit()
        with self.assertRaises(Rejected):self.store.admit_canvas(str(uuid.uuid4()),self.evidence,self.human)
        self.assertEqual(self.counts(),(1,1))

    def test_recovery_never_promotes_changed_human_role_or_foreign_context(self):
        self.admit()
        with database(self.broker.task_path) as db:
            db.execute('UPDATE reviewed_obligations SET human=? WHERE id=?',
                       (json.dumps(dict(self.human,role='reply-needed')),self.id))
        self.assertEqual(self.store.read([self.id])['rows'],[])
        self.broker.grant('synthetic-text','source-fixture')
        self.broker.register_source('fixture:foreign',b'Other source','v1','synthetic-text')
        foreign=self.broker.source_snapshot('fixture:foreign')
        with database(self.broker.task_path) as db:
            db.execute('''UPDATE reviewed_obligations SET source_id=?,grant_id=?,generation=?,
                revision=?,sha256=?,store_epoch=? WHERE id=?''',
                (foreign.source_id,foreign.grant_id,foreign.generation,foreign.revision,
                 foreign.sha256,foreign.store_epoch,self.id))
        self.assertEqual(self.store.read([self.id])['rows'],[])


if __name__=='__main__':unittest.main()
