import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from imperium.broker import Broker, Rejected, database


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name, clock=lambda: 100)

    def test_metadata_exposes_tombstones_without_reviving_content(self):
        b = self.broker
        for name in ('keep', 'forgotten', 'revoked', 'regranted'):
            b.grant(name, 'memory-fixture')
            b.remember(name, 'CANARY-CONTENT-' + name, name)
        b.forget('forgotten')
        b.revoke('revoked')
        b.grant('regranted', 'memory-fixture')
        result = b.inspect_state()
        self.assertNotIn('CANARY-CONTENT', json.dumps(result))
        eligibility = {row['id']: row['eligible'] for row in result['memory']}
        self.assertEqual(eligibility, dict(keep=True, forgotten=False, revoked=False, regranted=False))
        self.assertEqual([row['id'] for row in b.recall()], ['keep'])
        b.quarantine_restore()
        self.assertFalse(any(row['eligible'] for row in b.inspect_state()['memory']))
        self.assertTrue(b.inspect_state()['recovery_required'])

    def test_inspection_is_bounded_and_does_not_issue(self):
        b = self.broker
        for name in ('a', 'b', 'c'):
            b.grant(name, 'booking-fixture')
        task = b.prepare(dict(venue='Synthetic', date='2030-06-12', time='18:00',
                              timezone='America/Chicago', party_size=2), 'a', 200)
        before = b.show(task['id'])
        result = b.inspect_state(limit=2)
        self.assertEqual([r['id'] for r in result['grants']], ['a', 'b'])
        self.assertTrue(result['truncated']['grants'])
        self.assertFalse(result['truncated']['tasks'])
        self.assertEqual(result['tasks'][0]['stored_outcome'], 'prepared')
        self.assertEqual(b.show(task['id']), before)
        self.assertEqual(b.effects(), [])
        for invalid in (True, 0, 101, '2'):
            with self.assertRaises(Rejected):
                b.inspect_state(invalid)

    def test_cli_inspection_across_processes(self):
        self.broker.grant('source', 'source-fixture')
        self.broker.register_source('fixture', b'baseline:A\ncondition:keep-baseline\noverride:B', 'v1', 'source')
        run = subprocess.run([sys.executable, '-m', 'imperium.cli', '--state', self.temp.name,
                              'inspect', '--limit', '1'], cwd=Path(__file__).resolve().parent.parent,
                             capture_output=True, text=True, timeout=5)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertTrue(result['sources'][0]['eligible'])
        self.assertNotIn('baseline:', run.stdout)
        self.assertEqual(result['sources'][0]['revision'], 'v1')

    def test_stored_outcome_is_distinct_from_current_provider_evidence(self):
        b = self.broker
        b.grant('booking', 'booking-fixture')
        task = b.prepare(dict(venue='Synthetic', date='2030-06-12', time='18:00',
                              timezone='America/Chicago', party_size=2), 'booking', 200)
        b.admit(task['id'])
        b.issue(task['id'])
        with database(b.provider_path) as db:
            db.execute("UPDATE meta SET value='replaced' WHERE key='epoch'")
        snapshot = b.inspect_state()
        self.assertEqual(snapshot['tasks'][0]['stored_outcome'], 'committed-witness')
        self.assertNotIn('outcome', snapshot['tasks'][0])
        self.assertEqual(b.show(task['id'])['outcome'], 'unknown-current-provider')
        self.assertEqual(len(b.effects()), 1)
