import json
import tempfile
import unittest
import uuid
from unittest import mock

from imperium.broker import Broker, Rejected, database
from imperium.reviewed_obligations import ReviewedObligations


class ReviewedObligationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.broker.grant('course','source-fixture')
        self.quote = 'If enrolled, essay due December 3. Registration is NOT confirmed.'
        self.broker.register_source('fixture:review', self.quote.encode(), 'v1','course')
        s = self.broker.source_snapshot('fixture:review')
        self.citation = dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,
            grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        self.human = dict(title='Essay',role='assignment-due',qualifier=None,applicability='applicable',
            signup='not-required',time_form='instant',date=None,start=None,end=None,
            earliest='2030-12-03T14:00:00Z',deadline='2030-12-03T18:00:00Z',minutes=60,
            priority=1,state='open',work_key='course:essay')
        self.store = ReviewedObligations(self.broker)

    def admit(self, **fields):
        review_id = str(uuid.uuid4())
        result = self.store.admit(review_id, self.citation, self.quote, dict(self.human,**fields))
        return review_id, result

    def test_idempotence_exact_provenance_persistence_and_no_effects(self):
        identifier, result = self.admit()
        self.assertTrue(result['schedule_eligible'])
        again = self.store.admit(identifier,self.citation,self.quote,self.human)
        self.assertTrue(again['idempotent'])
        loaded = ReviewedObligations(Broker(self.temp.name)).read([identifier])['rows'][0]
        self.assertEqual(loaded['quote'],self.quote)
        self.assertEqual(loaded['citation'],self.citation)
        self.assertEqual(loaded['human'],self.human)
        with self.assertRaises(Rejected):
            self.store.admit(identifier,self.citation,self.quote,dict(self.human,minutes=120))
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reviewed_obligations').fetchone()[0],1)
        self.assertEqual(self.broker.effects(),[])
        self.assertEqual(self.broker.recall(),[])

    def test_stale_citation_writes_nothing_and_forgotten_ids_are_not_reused(self):
        with self.assertRaises(Rejected):
            self.store.admit(str(uuid.uuid4()),dict(self.citation,start=1),self.quote,self.human)
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reviewed_obligations').fetchone()[0],0)
        identifier,_ = self.admit()
        self.store.forget(identifier)
        self.assertEqual(self.store.read([identifier])['rows'],[])
        with self.assertRaises(Rejected): self.store.admit(identifier,self.citation,self.quote,self.human)

    def test_revocation_between_human_validation_and_atomic_admit_writes_nothing(self):
        from imperium.reviewed_inputs import validate_human
        def validate_then_revoke(quote, human):
            result = validate_human(quote, human)
            self.broker.revoke('course')
            return result
        with mock.patch('imperium.reviewed_inputs.validate_human', side_effect=validate_then_revoke):
            with self.assertRaises(Rejected): self.admit()
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reviewed_obligations').fetchone()[0],0)

    def test_revoke_replacement_and_epoch_exclude_previously_admitted_quote(self):
        for mutation in ('revoke','replace','epoch'):
            with self.subTest(mutation=mutation):
                self.setUp()
                identifier,_ = self.admit()
                if mutation=='revoke': self.broker.revoke('course')
                elif mutation=='replace': self.broker.register_source('fixture:review', b'Changed', 'v2','course')
                else:
                    with self.broker.ownership(),database(self.broker.task_path) as db:
                        db.execute("UPDATE meta SET value='changed' WHERE key='epoch'")
                result=self.store.read([identifier])
                self.assertEqual(result['rows'],[])
                self.assertNotIn(self.quote,json.dumps(result))

    def test_related_records_do_not_duplicate_work_or_choose_a_winner(self):
        first,_=self.admit(); second,_=self.admit()
        result=self.store.planning_inputs([first,second])
        self.assertEqual(result['work'],[])
        self.assertEqual(len(result['rows']),2)
        self.assertEqual(result['conflicts'][0]['reason'],'related-records-require-selection')
        self.store.forget(second)
        proposal=self.store.propose([first],'2030-12-03T14:00:00Z','2030-12-03T18:00:00Z')
        self.assertTrue(proposal['feasible_for_selected_reviewed_inputs'])
        self.assertEqual(self.broker.effects(),[])

    def test_unknown_rows_visible_but_not_a_feasible_complete_schedule(self):
        identifier,_=self.admit(applicability='unknown',minutes=None)
        result=self.store.propose([identifier],'2030-12-03T14:00:00Z','2030-12-03T18:00:00Z')
        self.assertEqual(len(result['rows']),1)
        self.assertIn(identifier,result['ineligible'])
        self.assertFalse(result['feasible_for_selected_reviewed_inputs'])

    def test_date_or_unknown_related_sibling_blocks_partial_automatic_choice(self):
        first,_ = self.admit()
        second,_ = self.admit(time_form='date',date='2030-12-04',earliest=None,deadline=None)
        result = self.store.planning_inputs([first,second])
        self.assertEqual(result['work'],[])
        self.assertEqual(result['conflicts'][0]['reason'],'related-records-require-selection')
        self.assertEqual(len(result['rows']),2)

    def test_revoke_during_proposal_discards_success_and_failure(self):
        for failure in (False,True):
            with self.subTest(failure=failure):
                self.setUp(); identifier,_=self.admit()
                from imperium.day_plan import propose_day
                def calculate(*args):
                    result=propose_day(*args)
                    self.broker.revoke('course')
                    if failure: raise ValueError('stale-calculation-detail')
                    return result
                with mock.patch('imperium.day_plan.propose_day',side_effect=calculate):
                    with self.assertRaises(Rejected) as rejected:
                        self.store.propose([identifier],'2030-12-03T14:00:00Z','2030-12-03T18:00:00Z')
                self.assertNotIn('stale-calculation-detail',str(rejected.exception))
