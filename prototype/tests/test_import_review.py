"""Independent commit checks for one explicit synthetic fixture import."""

import hashlib
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from imperium.broker import Broker, Rejected, database
from imperium.selected_file import read_fixture


CONTENT = b'baseline:Monday\ncondition:apply-override\noverride:Friday\n'
OTHER = b'baseline:Monday\ncondition:apply-override\noverride:Tuesday\n'
WARNING = 'metadata-stable-read; no writer coordination'


class ImportReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fixtures = self.root / 'fixtures'
        self.fixtures.mkdir()
        (self.fixtures / 'chosen.txt').write_bytes(CONTENT)
        self.broker = Broker(self.root / 'state')
        self.broker.grant('source', 'source-fixture')

    def counts(self):
        with database(self.broker.task_path) as db:
            return tuple(db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                         for table in ('sources', 'source_acquisitions'))

    def stored(self):
        with database(self.broker.task_path) as db:
            source = db.execute(
                'SELECT content,revision,sha256,generation FROM sources WHERE id=?',
                ('selected:course',)).fetchone()
            receipt = db.execute(
                'SELECT metadata FROM source_acquisitions WHERE source_id=?',
                ('selected:course',)).fetchone()
        return None if source is None else (source['content'], source['revision'], source['sha256'], source['generation']), None if receipt is None else receipt['metadata']

    def test_digest_mismatch_does_not_commit_source_or_acquisition(self):
        def lie(*args, **kwargs):
            return replace(read_fixture(*args, **kwargs), sha256='0' * 64)
        with patch('imperium.selected_file.read_fixture', side_effect=lie):
            with self.assertRaises(Rejected) as caught:
                self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v1', 'source')
        self.assertEqual(str(caught.exception), 'fixture-read:digest-mismatch')
        self.assertEqual(self.counts(), (0, 0))
        self.assertIsNone(self.stored()[0])
        receipt = self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v1', 'source')
        (self.fixtures / 'chosen.txt').write_bytes(OTHER)
        with patch('imperium.selected_file.read_fixture', side_effect=lie):
            with self.assertRaises(Rejected) as caught:
                self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v2', 'source')
        self.assertEqual(str(caught.exception), 'fixture-read:digest-mismatch')
        self.assertEqual(self.counts(), (1, 1))
        self.assertEqual(self.broker.plan('selected:course')['value'], 'Friday')
        self.assertEqual(self.broker.plan('selected:course')['source_acquisition'], receipt)

    def test_acquisition_insert_abort_rolls_back_source_replacement(self):
        # The trigger aborts one statement inside the broker transaction.
        # It is not a cooperating-lock test and not an OS containment proof.
        old = self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v1', 'source')
        before = self.stored()
        (self.fixtures / 'chosen.txt').write_bytes(OTHER)
        connection = sqlite3.connect(self.broker.task_path)
        connection.execute("""CREATE TRIGGER review_abort_acq BEFORE INSERT ON source_acquisitions
            BEGIN SELECT RAISE(ABORT, 'review-abort'); END""")
        connection.commit()
        connection.close()
        try:
            with self.assertRaises(sqlite3.Error) as caught:
                self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v2', 'source')
            self.assertIn('review-abort', str(caught.exception))
        finally:
            connection = sqlite3.connect(self.broker.task_path)
            connection.execute('DROP TRIGGER IF EXISTS review_abort_acq')
            connection.commit()
            connection.close()
        self.assertEqual(self.stored(), before)
        self.assertEqual(self.counts(), (1, 1))
        plan = self.broker.plan('selected:course')
        self.assertEqual(plan['value'], 'Friday')
        self.assertEqual(plan['source_acquisition'], old)

    def test_regrant_does_not_resurrect_the_imported_generation(self):
        receipt = self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'caller-v1', 'source')
        self.assertEqual(receipt['selected_name'], 'chosen.txt')
        self.assertEqual(receipt['source_id'], 'selected:course')
        self.assertNotEqual(receipt['selected_name'], receipt['source_id'])
        self.assertEqual(receipt['revision'], 'caller-v1')
        self.assertEqual(receipt['revision_origin'], 'caller-label')
        self.assertEqual(receipt['sha256'], hashlib.sha256(CONTENT).hexdigest())
        self.assertEqual(receipt['coherence'], WARNING)
        self.broker.revoke('source')
        renewed = self.broker.grant('source', 'source-fixture')
        self.assertGreater(renewed['generation'], receipt['generation'])
        with self.assertRaises(Rejected) as caught:
            self.broker.plan('selected:course')
        self.assertEqual(str(caught.exception), 'source grant denied or stale')
        visible = self.broker.inspect_state()['sources'][0]
        self.assertEqual(visible['generation'], receipt['generation'])
        self.assertFalse(visible['eligible'])
        self.assertEqual(visible['acquisition']['generation'], receipt['generation'])
        self.assertEqual(visible['acquisition']['sha256'], receipt['sha256'])
        again = self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'caller-v2', 'source')
        self.assertEqual(again['generation'], renewed['generation'])
        self.assertEqual(again['coherence'], WARNING)
        self.assertEqual(again['revision_origin'], 'caller-label')
        plan = self.broker.plan('selected:course')
        self.assertEqual(plan['value'], 'Friday')
        self.assertEqual(plan['grant_generation'], renewed['generation'])
        self.assertEqual(plan['source_acquisition']['generation'], renewed['generation'])

    def test_import_after_direct_register_replaces_bytes_and_old_metadata(self):
        self.broker.register_source('selected:course', OTHER, 'direct-v1', 'source')
        registered = self.broker.plan('selected:course')
        self.assertEqual(registered['value'], 'Tuesday')
        self.assertNotIn('source_acquisition', registered)
        self.assertEqual(self.counts(), (1, 0))
        receipt = self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'file-v1', 'source')
        self.assertEqual(receipt['selected_name'], 'chosen.txt')
        self.assertEqual(receipt['source_id'], 'selected:course')
        self.assertEqual(receipt['revision'], 'file-v1')
        self.assertEqual(receipt['revision_origin'], 'caller-label')
        self.assertEqual(receipt['sha256'], hashlib.sha256(CONTENT).hexdigest())
        self.assertNotEqual(receipt['sha256'], hashlib.sha256(OTHER).hexdigest())
        self.assertEqual(receipt['coherence'], WARNING)
        self.assertEqual(receipt['generation'], self.broker.inspect_state()['grants'][0]['generation'])
        plan = self.broker.plan('selected:course')
        self.assertEqual(plan['value'], 'Friday')
        self.assertEqual(plan['source_acquisition'], receipt)
        self.assertEqual(self.stored()[0][1], 'file-v1')
        self.assertEqual(self.counts(), (1, 1))


if __name__ == '__main__':
    unittest.main()
