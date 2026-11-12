import json
import tempfile
import unittest
from unittest.mock import Mock

from imperium.broker import Broker, Rejected, database
from imperium.local_model import FixtureCompletion
from imperium.personal_context import PersonalContext
from imperium.profile_answers import ProfileAnswers
from imperium.runtime import RuntimeFault


class ProfileAnswerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.context = PersonalContext(self.broker)
        self.broker.grant('profile','profile-fixture')
        self.row = self.context.author('synthetic.invalid','demo','profile','preference','Study place','Synthetic quiet library')['id']
        self.runtime = Mock()
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'used_ids':[self.row]}), .1)
        self.answers = ProfileAnswers(self.context, self.runtime)

    def answer(self, **kwargs):
        params = dict(host='synthetic.invalid',account_id='demo',as_of='2030-12-03',question='Where should I study?')
        params.update(kwargs)
        return self.answers.answer(**params)

    def test_current_complete_snapshot_and_cited_records_without_effects(self):
        answer = self.answer()
        self.assertEqual(answer['records'][0]['id'], self.row)
        supplied = json.loads(self.runtime.complete.call_args.args[0].split('\n',1)[1])
        self.assertEqual(supplied['profile'], self.context.applicable('synthetic.invalid','demo','2030-12-03'))
        self.assertEqual(self.runtime.complete.call_args.kwargs, {'max_tokens':512})
        self.assertNotIn('history', supplied)
        self.assertEqual(self.broker.effects(), [])

    def test_other_account_empty_forgotten_and_regranted_never_reach_model(self):
        self.assertEqual(self.answer(account_id='other')['status'],'insufficient-evidence')
        self.context.forget('synthetic.invalid','demo',self.row)
        self.assertEqual(self.answer()['records'],[])
        self.broker.revoke('profile'); self.broker.grant('profile','profile-fixture')
        self.assertEqual(self.answer()['records'],[])
        self.runtime.complete.assert_not_called()

    def test_changed_context_or_epoch_discards_success_and_model_error(self):
        for failure in (False, True):
            for action in ('forget','revoke','replace','epoch'):
                with self.subTest(failure=failure,action=action):
                    self.broker.grant('profile','profile-fixture')
                    current = self.context.author('synthetic.invalid','demo','profile','preference','Study','Synthetic quiet')['id']
                    def complete(*args, **kwargs):
                        if action=='forget': self.context.forget('synthetic.invalid','demo',current)
                        elif action=='revoke': self.broker.revoke('profile')
                        elif action=='replace': self.context.author('synthetic.invalid','demo','profile','preference','Study','Synthetic replacement',supersedes=current)
                        else:
                            with self.broker.ownership(), database(self.broker.task_path) as db:
                                db.execute("UPDATE meta SET value=? WHERE key='epoch'", ('changed-'+str(failure)+action,))
                        if failure: raise RuntimeFault('model-unavailable')
                        return FixtureCompletion(json.dumps({'used_ids':[current]}), .1)
                    self.runtime.complete.side_effect = complete
                    with self.assertRaises(Rejected): self.answer()

    def test_bad_format_unknown_ids_duplicates_and_unsupported_do_not_publish_claim(self):
        for value in ({'used_ids':['unknown']},
                      {'used_ids':[self.row,self.row]},
                      {'used_ids':[self.row],'tool':'send'},
                      {'used_ids':['\ud800']}):
            self.runtime.complete.return_value = FixtureCompletion(json.dumps(value), .1)
            with self.assertRaises(RuntimeFault): self.answer()
        self.runtime.complete.return_value = FixtureCompletion('{"used_ids":[]}', .1)
        self.assertNotIn('Invented',self.answer()['answer'])

    def test_whole_context_limit_question_and_quarantine_refuse_before_model(self):
        self.context.author('synthetic.invalid','demo','profile','goal','Large','x'*4096)
        self.context.author('synthetic.invalid','demo','profile','goal','More','y'*1024)
        with self.assertRaisesRegex(RuntimeFault,'complete-context'): self.answer()
        with self.assertRaisesRegex(RuntimeFault,'profile-question'): self.answer(question='\ud800')
        self.runtime.complete.assert_not_called()
        self.broker.quarantine_restore()
        with self.assertRaises(Rejected): self.answer()

    def test_goal_selection_cannot_publish_model_generated_completion_count(self):
        goal = self.context.author('synthetic.invalid','demo','profile','goal','Applications',
                                   'Synthetic goal: ten applications. No submissions confirmed.')['id']
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'answer':'0','used_ids':[goal]}), .1)
        with self.assertRaises(RuntimeFault): self.answer(question='How many have I submitted?')
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'used_ids':[goal]}), .1)
        result = self.answer(question='How many have I submitted?')
        self.assertEqual(result['status'],'profile-records-selected')
        self.assertIn('completion is not tracked',result['answer'])
        self.assertIn('No submissions confirmed.',result['answer'])
        self.assertNotEqual(result['answer'],'0')
