import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from imperium.broker import Broker, Busy, Rejected, database
from imperium.selected_file import read_fixture


CONTENT = b'baseline:Monday\ncondition:apply-override\noverride:Friday\n'


class FixtureImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fixtures = self.root / 'fixtures'
        self.fixtures.mkdir()
        (self.fixtures / 'chosen.txt').write_bytes(CONTENT)
        self.broker = Broker(self.root / 'state')

    def imported(self):
        return self.broker.import_fixture(self.fixtures, 'chosen.txt', 'selected:course', 'v1', 'source')

    def counts(self):
        with database(self.broker.task_path) as db:
            return tuple(db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                         for table in ('sources', 'source_acquisitions'))

    def test_denial_and_restore_precede_any_source_open(self):
        for capability in (None, 'memory-fixture', 'source-fixture'):
            with self.subTest(capability=capability):
                if capability:
                    self.broker.grant('source', capability)
                if capability == 'source-fixture':
                    self.broker.quarantine_restore()
                with patch('imperium.selected_file.read_fixture') as reader:
                    with self.assertRaises(Rejected):
                        self.imported()
                    reader.assert_not_called()
                self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(self.broker.effects(), [])

    def test_imported_exact_bytes_plan_and_provenance_survive_restart(self):
        self.broker.grant('source', 'source-fixture')
        receipt = self.imported()
        self.assertEqual(receipt['selected_name'], 'chosen.txt')
        self.assertEqual(receipt['source_id'], 'selected:course')
        self.assertEqual(receipt['sha256'], hashlib.sha256(CONTENT).hexdigest())
        self.assertEqual(receipt['revision_origin'], 'caller-label')
        self.assertNotIn(str(self.fixtures), json.dumps(receipt))
        self.broker = Broker(self.root / 'state')
        plan = self.broker.plan('selected:course')
        self.assertEqual(plan['value'], 'Friday')
        self.assertEqual(plan['source_acquisition'], receipt)
        self.assertEqual(self.counts(), (1, 1))
        self.assertNotIn('baseline:', json.dumps(self.broker.inspect_state()))
        self.broker.revoke('source')
        with self.assertRaises(Rejected):
            self.broker.plan('selected:course')
        self.assertFalse(self.broker.inspect_state()['sources'][0]['eligible'])

    def test_reader_failure_preserves_previous_source_and_receipt(self):
        self.broker.grant('source', 'source-fixture')
        old = self.imported()
        with self.assertRaises(Rejected):
            self.broker.import_fixture(self.fixtures, '../outside', 'selected:course', 'v2', 'source')
        self.assertEqual(self.broker.plan('selected:course')['source_acquisition'], old)
        self.assertEqual(self.counts(), (1, 1))

    def test_fresh_generation_and_restore_guard_after_fault_injected_read(self):
        # Direct database changes here deliberately bypass the cooperating lock
        # to exercise the final guards, not to claim an OS race barrier.
        self.broker.grant('source', 'source-fixture')
        for mode in ('generation', 'restore'):
            with self.subTest(mode=mode):
                def changed(*args, **kwargs):
                    result = read_fixture(*args, **kwargs)
                    with database(self.broker.task_path) as db:
                        if mode == 'generation':
                            db.execute("UPDATE grants SET generation=generation+1 WHERE id='source'")
                        else:
                            db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
                    return result
                with patch('imperium.selected_file.read_fixture', side_effect=changed):
                    with self.assertRaises(Rejected):
                        self.imported()
                self.assertEqual(self.counts(), (0, 0))

    def test_cooperating_revoke_is_busy_until_import_releases_ownership(self):
        self.broker.grant('source', 'source-fixture')
        other = Broker(self.root / 'state')
        def concurrent(*args, **kwargs):
            result = read_fixture(*args, **kwargs)
            with self.assertRaises(Busy):
                other.revoke('source')
            return result
        with patch('imperium.selected_file.read_fixture', side_effect=concurrent):
            self.imported()
        self.assertEqual(self.broker.revoke('source')['state'], 'applied')
        with self.assertRaises(Rejected):
            self.broker.plan('selected:course')

    def test_direct_source_replacement_clears_old_file_acquisition(self):
        self.broker.grant('source', 'source-fixture')
        self.imported()
        self.broker.register_source('selected:course', CONTENT.replace(b'Friday', b'Tuesday'), 'v2', 'source')
        plan = self.broker.plan('selected:course')
        self.assertEqual(plan['value'], 'Tuesday')
        self.assertNotIn('source_acquisition', plan)
        self.assertEqual(self.counts(), (1, 0))

    def test_cli_explicit_selected_file_round_trip(self):
        self.broker.grant('source', 'source-fixture')
        run = subprocess.run([sys.executable, '-m', 'imperium.cli', '--state', str(self.root / 'state'),
            'import-fixture', '--directory', str(self.fixtures), '--name', 'chosen.txt',
            '--source', 'selected:course', '--revision', 'v1', '--grant', 'source'],
            cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=5)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['selected_name'], 'chosen.txt')
        self.assertNotIn('baseline:', run.stdout)
        self.assertEqual(self.broker.plan('selected:course')['value'], 'Friday')
