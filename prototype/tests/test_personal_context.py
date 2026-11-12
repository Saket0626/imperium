import tempfile
import unittest

from imperium.broker import Broker, Rejected, database
from imperium.personal_context import PersonalContext


class PersonalContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.context = PersonalContext(self.broker)
        self.broker.grant('profile', 'profile-fixture')

    def author(self, **kwargs):
        params = dict(host='synthetic.invalid', account_id='student', grant_id='profile',
                      kind='preference', subject='breakfast', text='Synthetic breakfast at 8 AM')
        params.update(kwargs)
        return self.context.author(**params)

    def read(self, context=None, host='synthetic.invalid', account_id='student', as_of='2030-12-03'):
        return (context or self.context).applicable(host, account_id, as_of)

    def test_durable_explicit_update_forget_and_no_memory_or_effects(self):
        first = self.author()
        restarted = PersonalContext(Broker(self.temp.name))
        self.assertEqual(self.read(restarted)[0]['id'], first['id'])
        second = self.author(text='Synthetic breakfast at 9 AM', supersedes=first['id'])
        self.assertEqual([r['id'] for r in self.read()], [second['id']])
        self.context.forget('synthetic.invalid', 'student', second['id'])
        self.assertEqual(self.read(), [])
        self.assertEqual(self.broker.recall(), [])
        self.assertEqual(self.broker.effects(), [])
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT superseded,forgotten FROM confirmed_profile WHERE id=?', (first['id'],)).fetchone()[:], (1, 0))
            self.assertIn('9 AM', db.execute('SELECT text FROM confirmed_profile WHERE id=?', (second['id'],)).fetchone()[0])

    def test_revoke_regrant_does_not_reactivate_prior_content(self):
        first = self.author()
        self.broker.revoke('profile')
        self.assertEqual(self.read(), [])
        self.broker.grant('profile', 'profile-fixture')
        self.assertEqual(self.read(), [])
        with self.assertRaises(Rejected): self.author(supersedes=first['id'])
        self.author(kind='goal', subject='applications', text='Synthetic goal: ten applications')
        row = self.read()[0]
        self.assertNotIn('completed', row)
        self.assertEqual(row['standing'], 'human-authored')

    def test_account_partition_and_permanent_grant_binding(self):
        first = self.author()
        self.assertEqual(self.read(host='other.invalid'), [])
        self.assertEqual(self.read(account_id='other'), [])
        for change in ({'host': 'other.invalid'}, {'account_id': 'other'}):
            with self.assertRaises(Rejected): self.author(**change)
        self.context.forget('other.invalid', 'student', first['id'])
        self.assertEqual(len(self.read()), 1)
        self.broker.revoke('profile');self.broker.grant('profile','profile-fixture')
        with self.assertRaises(Rejected): self.author(host='other.invalid')

    def test_inclusive_window_and_strict_inputs_have_no_side_effect(self):
        self.author(valid_from='2030-12-03', valid_until='2030-12-04')
        self.assertEqual(self.read(as_of='2030-12-02'), [])
        self.assertEqual(len(self.read(as_of='2030-12-04')), 1)
        self.assertEqual(self.read(as_of='2030-12-05'), [])
        for change in ({'host':'UPPER.invalid'}, {'host':'a\nb'}, {'account_id':'a\nb'},
                       {'text':'\ud800'}, {'kind':'official-source'}, {'text':'x'*4097},
                       {'valid_from':'2030-12-05','valid_until':'2030-12-04'}, {'valid_until':'tomorrow'}):
            with self.assertRaises(Rejected): self.author(**change)
        self.assertEqual(len(self.read()), 1)
        with self.assertRaises(Rejected): self.read(as_of=None)

    def test_explicit_regrant_and_atomic_profile_reopen_have_distinct_semantics(self):
        row = self.author()
        same = self.broker.grant('profile','profile-fixture',reuse_active=True)
        self.assertEqual(same['generation'],1)
        self.assertEqual(self.read()[0]['id'],row['id'])
        with self.assertRaises(Rejected): self.broker.grant('memory','memory-fixture',reuse_active=True)
        self.broker.grant('profile','profile-fixture')
        self.assertEqual(self.read(),[])

    def test_quarantine_and_wrong_capability_refuse_without_mutation(self):
        self.broker.grant('wrong','memory-fixture')
        with self.assertRaises(Rejected): self.author(grant_id='wrong')
        first = self.author()
        self.broker.quarantine_restore()
        with self.assertRaises(Rejected): self.read()
        with self.assertRaises(Rejected): self.author()
        with self.assertRaises(Rejected): self.context.forget('synthetic.invalid','student',first['id'])
