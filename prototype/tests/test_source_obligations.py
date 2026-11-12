import json
import tempfile
import unittest
from unittest.mock import Mock

from imperium.broker import Broker, Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.source_obligations import SourceObligations


class ObligationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.broker.grant('note', 'source-fixture')
        self.raw = '⭐ Synthetic café: Register by December 8. Exam sits December 10. No signup confirmed.'.encode()
        self.broker.register_source('fixture:note', self.raw, 'v1', 'note')
        self.runtime = Mock()
        self.extractor = SourceObligations(self.broker, self.runtime)
        self.rows = [dict(title='Register', role='registration-deadline', time_text='December 8',
                          quote='Register by December 8.'),
                     dict(title='Exam', role='exam-sitting', time_text='December 10', quote='Exam sits December 10.')]
        self.reply(self.rows)

    def reply(self, rows):
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'candidates': rows}), .1)

    def test_roles_remain_candidates_with_exact_bytes_and_complete_context(self):
        result = self.extractor.extract('fixture:note')
        self.assertEqual(result['complete_source'], self.raw.decode())
        self.assertEqual([v['role'] for v in result['candidates']], ['registration-deadline', 'exam-sitting'])
        for row in result['candidates']:
            c = row['citation']
            self.assertEqual(self.raw[c['start']:c['end']].decode(), row['quote'])
            self.assertFalse(row['schedule_eligible'])
            self.assertEqual(row['state'], 'candidate')
            self.assertNotIn('deadline', row)
        supplied = json.loads(self.runtime.complete.call_args.args[0].split('\n', 1)[1])
        self.assertEqual(supplied['source'], self.raw.decode())
        self.assertEqual(self.broker.effects(), [])

    def test_missing_time_and_empty_extraction_do_not_invent_dates(self):
        self.reply([dict(title='Unknown', role='action-request', time_text=None, quote='No signup confirmed.')])
        self.assertIsNone(self.extractor.extract('fixture:note')['candidates'][0]['time_text'])
        self.reply([])
        empty = self.extractor.extract('fixture:note')
        self.assertEqual(empty['candidates'], [])
        self.assertEqual(empty['complete_source'], self.raw.decode())
        self.assertEqual(empty['source_evidence']['source_id'], 'fixture:note')

    def test_quote_time_role_duplicates_and_schema_refuse_whole_reply(self):
        for change in [{'quote': 'Not in source'}, {'time_text': 'December 12'}, {'role': 'confirmed-signup'},
                       {'title': '\ud800'}, {'completed': True}]:
            rows = [dict(self.rows[0], **change)]
            self.reply(rows)
            with self.assertRaises(RuntimeFault): self.extractor.extract('fixture:note')
        self.reply([self.rows[0], self.rows[0]])
        with self.assertRaisesRegex(RuntimeFault, 'duplicate'): self.extractor.extract('fixture:note')
        self.reply(self.rows * 4)
        with self.assertRaises(RuntimeFault): self.extractor.extract('fixture:note')

    def test_denied_stale_and_oversized_never_reach_model(self):
        self.broker.revoke('note')
        with self.assertRaises(Rejected): self.extractor.extract('fixture:note')
        self.broker.grant('note', 'source-fixture')
        with self.assertRaises(Rejected): self.extractor.extract('fixture:note')
        self.broker.register_source('fixture:note', b'x' * 5001, 'v2', 'note')
        with self.assertRaisesRegex(RuntimeFault, 'too-large'): self.extractor.extract('fixture:note')
        self.runtime.complete.assert_not_called()

    def test_revoke_or_replacement_during_inference_discards_candidates(self):
        def revoke(_, **kwargs):
            self.broker.revoke('note')
            return FixtureCompletion(json.dumps({'candidates': self.rows}), .1)
        self.runtime.complete.side_effect = revoke
        with self.assertRaises(Rejected): self.extractor.extract('fixture:note')
        self.broker.grant('note', 'source-fixture')
        self.broker.register_source('fixture:note', self.raw, 'v2', 'note')
        def replace(_, **kwargs):
            self.broker.register_source('fixture:note', b'Replacement', 'v3', 'note')
            return FixtureCompletion(json.dumps({'candidates': self.rows}), .1)
        self.runtime.complete.side_effect = replace
        with self.assertRaises(Rejected): self.extractor.extract('fixture:note')


if __name__ == '__main__': unittest.main()
