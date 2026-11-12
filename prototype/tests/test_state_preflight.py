import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from tools.owned_state import StateLease
from tools.state_preflight import inspect_closed_pair

ROOT=Path(__file__).resolve().parents[1]


class ClosedPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name).resolve()/'state'
        self.lease=StateLease(self.path,'a'*64);self.lease.create();self.addCleanup(self.lease.close)
        self.broker=Broker(self.path)
        self.catalog=(ROOT/'evidence/state-schema-catalog-canvas-auth-v639.json').read_bytes()

    def snapshot(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.path.iterdir() if p.is_file()}

    def test_actual_read_only_pair_no_mutation_or_authority(self):
        before=self.snapshot()
        result=inspect_closed_pair(self.lease,self.catalog)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(result['state_path'],str(self.path));self.assertFalse(result['ready_to_start'])
        self.assertFalse(result['recovery_required']);self.assertEqual(len(result['inspection_sha256']),64)
        self.assertFalse(result['compatibility']['consent_renewed'])
        self.assertEqual(inspect_closed_pair(self.lease,self.catalog),result)

    def test_reviewed_followup_profile_does_not_pass_pinned_preflight(self):
        from uuid import uuid4

        from imperium.reviewed_obligations import ReviewedObligations
        from tests.test_local_work_exclusion_peer import HUMAN

        self.assertFalse(inspect_closed_pair(self.lease, self.catalog)['ready_to_start'])
        self.broker.grant('review-source', 'source-fixture')
        quote = 'Synthetic follow-up source'
        self.broker.register_source('fixture:review', quote.encode(), 'v1', 'review-source')
        source = self.broker.source_snapshot('fixture:review')
        citation = dict(source_id=source.source_id, revision=source.revision, sha256=source.sha256,
                        grant_generation=source.generation, start=0, end=len(quote), offset_basis='utf8-bytes')
        reviewed = ReviewedObligations(self.broker)
        identity = str(uuid4())
        human = dict(HUMAN, role='response-awaited', time_form='unresolved', minutes=None,
                     earliest=None, deadline=None)
        reviewed.admit(identity, citation, quote, human)
        receipt = reviewed.set_followup(identity, source.sha256, source.generation,
                                        source.store_epoch, '2031-07-15', 'America/Chicago',
                                        human_confirmed=True)
        self.assertEqual(receipt['status'], 'followup-saved')

        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeFault, 'state-preflight-unavailable'):
            inspect_closed_pair(self.lease, self.catalog)
        self.assertEqual(self.snapshot(), before)

    def test_quarantine_explicitly_reported_not_cleared(self):
        self.broker.quarantine_restore()
        before=self.snapshot()
        self.assertTrue(inspect_closed_pair(self.lease,self.catalog)['recovery_required'])
        self.assertEqual(self.snapshot(),before)

    def test_closed_active_or_missing_lease_refuse(self):
        self.lease.mark_active()
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        self.lease.close()
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        with self.assertRaises(RuntimeFault):inspect_closed_pair(None,self.catalog)

    def test_any_sidecar_presence_refused_without_reading_it(self):
        for suffix in ('-wal','-shm','-journal'):
            path=self.path/('tasks.sqlite3'+suffix);path.write_bytes(b'PRIVATE_CANARY')
            with self.assertRaises(RuntimeFault) as caught:inspect_closed_pair(self.lease,self.catalog)
            self.assertNotIn('PRIVATE_CANARY',str(caught.exception));path.unlink()

    def test_unsafe_files_symlink_hardlink_and_write_permissions_refuse(self):
        original=self.broker.provider_path
        moved=self.path/'provider-backup';original.rename(moved);original.symlink_to(moved)
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        original.unlink();moved.rename(original)
        link=self.path/'provider-link';os.link(original,link)
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        link.unlink();original.chmod(0o666)
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)

    def test_busy_broker_and_missing_file_refuse_without_creation(self):
        with self.broker.ownership():
            with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        self.broker.provider_path.unlink();before=set(self.path.iterdir())
        with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        self.assertEqual(set(self.path.iterdir()),before)

    def test_connection_registry_override_refused_and_all_connections_closed(self):
        original=sqlite3.connect;opened=[]
        def custom(*args,**kwargs):
            db=original(*args,**kwargs);opened.append(db);db.create_function('typeof',1,lambda unused:'integer');return db
        with patch('tools.state_preflight.sqlite3.connect',side_effect=custom):
            with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        for db in opened:
            with self.assertRaises(sqlite3.ProgrammingError):db.execute('SELECT 1')

    def test_same_bytes_replacement_after_open_refused(self):
        original=sqlite3.connect;changed=[]
        def replaced(*args,**kwargs):
            db=original(*args,**kwargs)
            if not changed:
                target=self.broker.task_path;copy=self.path/'replacement';shutil.copyfile(target,copy);copy.replace(target);changed.append(True)
            return db
        with patch('tools.state_preflight.sqlite3.connect',side_effect=replaced):
            with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
        self.assertEqual(changed,[True])

    def test_wrong_catalog_before_db_open_and_interrupt_cleanup(self):
        with patch('tools.state_preflight.sqlite3.connect') as opened:
            with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,b'PRIVATE_CANARY')
            opened.assert_not_called()
        original=sqlite3.connect;connections=[]
        def captured(*args,**kwargs):
            db=original(*args,**kwargs);connections.append(db);return db
        with patch('tools.state_preflight.sqlite3.connect',side_effect=captured),patch('tools.state_preflight.require_store_pair',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):inspect_closed_pair(self.lease,self.catalog)
        self.assertEqual(len(connections),2)
        for db in connections:
            with self.assertRaises(sqlite3.ProgrammingError):db.execute('SELECT 1')
        with self.broker.ownership():pass  # broker lock released; caller still owns lease

    def test_oversize_and_empty_database_refuse_before_sqlite_open(self):
        for size in (16777217,0):
            with self.broker.provider_path.open('r+b') as stream:stream.truncate(size)
            with patch('tools.state_preflight.sqlite3.connect') as opened:
                with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)
                opened.assert_not_called()

    def test_sidecar_created_during_inspection_refuses_result(self):
        from tools.state_compatibility import require_store_pair
        def changed(*args,**kwargs):
            result=require_store_pair(*args,**kwargs)
            (self.path/'tasks.sqlite3-wal').write_bytes(b'synthetic late sidecar')
            return result
        with patch('tools.state_preflight.require_store_pair',side_effect=changed):
            with self.assertRaises(RuntimeFault):inspect_closed_pair(self.lease,self.catalog)

    def test_broker_lock_replacement_invalidates_inspection_identity(self):
        before=self.snapshot()
        first=inspect_closed_pair(self.lease,self.catalog)
        lock=self.path/'broker.lock'
        original_inode=lock.stat().st_ino
        backup=self.path/'old-broker-lock'
        lock.rename(backup)
        lock.write_bytes(b'');lock.chmod(0o600)
        self.assertNotEqual(lock.stat().st_ino,original_inode)
        second=inspect_closed_pair(self.lease,self.catalog)
        self.assertNotEqual(first['inspection_sha256'],second['inspection_sha256'])
        self.assertEqual({k:v for k,v in first.items() if k!='inspection_sha256'},
                         {k:v for k,v in second.items() if k!='inspection_sha256'})
        self.assertEqual({k:v for k,v in self.snapshot().items() if k!='old-broker-lock'},before)
        self.assertEqual(inspect_closed_pair(self.lease,self.catalog),second)
