import tempfile
import unittest

from imperium.broker import Broker, Rejected
from imperium.reviewed_obligations import validate_citation


class ReviewedCitationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.broker.grant('course', 'source-fixture')
        self.broker.register_source('fixture:review', 'Préface. If enrolled, register by December 3.'.encode(), 'v1', 'course')
        self.snapshot = self.broker.source_snapshot('fixture:review')
        self.quote = 'If enrolled, register by December 3.'
        start = self.snapshot.content.index(self.quote.encode())
        self.citation = dict(source_id=self.snapshot.source_id, revision=self.snapshot.revision,
            sha256=self.snapshot.sha256, grant_generation=self.snapshot.generation,
            start=start, end=start+len(self.quote.encode()), offset_basis='utf8-bytes')

    def test_exact_utf8_citation_and_locked_snapshot_helper_agree(self):
        validate_citation(self.snapshot, self.citation, self.quote)
        from imperium.broker import database
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.assertEqual(self.snapshot, self.broker._source_snapshot(db, self.snapshot.source_id))
        self.assertEqual(self.broker.effects(), [])

    def test_shifted_edited_missing_extra_bool_and_wrong_source_refuse(self):
        for fields in ({'start': self.citation['start']-1}, {'end': True}, {'grant_generation':True},
                       {'revision':'v2'}, {'sha256':'x'*64}, {'source_id':'other'},
                       {'offset_basis':'characters'}, {'host':'unbound'}):
            with self.subTest(fields=fields), self.assertRaises(Rejected):
                validate_citation(self.snapshot, dict(self.citation, **fields), self.quote)
        with self.assertRaises(Rejected):
            validate_citation(self.snapshot, {k:v for k,v in self.citation.items() if k != 'sha256'}, self.quote)
        for quote in ('If enrolled', 'If enrolled, register by December 4.', '\ud800', '\x00'):
            with self.subTest(quote=repr(quote)), self.assertRaises(Rejected):
                validate_citation(self.snapshot, self.citation, quote)

    def test_old_citation_rejected_against_replacement_and_new_generation(self):
        self.broker.register_source('fixture:review', b'Synthetic replacement', 'v2', 'course')
        with self.assertRaises(Rejected):
            validate_citation(self.broker.source_snapshot('fixture:review'), self.citation, self.quote)
        self.broker.revoke('course')
        with self.assertRaises(Rejected): self.broker.source_snapshot('fixture:review')
        self.broker.grant('course','source-fixture')
        self.broker.register_source('fixture:review', self.snapshot.content, 'v1','course')
        with self.assertRaises(Rejected):
            validate_citation(self.broker.source_snapshot('fixture:review'), self.citation, self.quote)
