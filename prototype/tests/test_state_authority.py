import sqlite3
import inspect
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from imperium.broker import Broker, Rejected
from imperium.runtime import RuntimeFault
from imperium.local_user_memory import LocalUserMemory
from tools.state_authority import quarantine_authority
from tools.state_schema import schema_digest


class AuthorityQuarantineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(Path(self.temp.name))
        self.memory = LocalUserMemory(self.broker)
        self.saved = self.memory.save('goal', 'Synthetic retained statement')
        self.db = sqlite3.connect(self.broker.task_path)
        self.addCleanup(self.db.close)
        self.db.execute("INSERT INTO grants VALUES('g',7,1,'source-fixture')")
        self.db.execute("INSERT INTO grants VALUES('inactive',3,0,'memory-fixture')")
        self.db.execute("INSERT INTO sources VALUES('s',X'70726976617465','r','hash','g',7)")
        self.db.execute("INSERT INTO memory VALUES('m','kept','inactive',3,0)")
        self.db.execute("INSERT INTO tasks VALUES('t','private','hash','g',7,999,'running','unknown',1,'receipt','provider')")
        self.db.execute("INSERT INTO canvas_api_permits VALUES('g','https://example.test','account','private',999,'epoch')")
        self.db.commit()
        self.db.execute('BEGIN IMMEDIATE')
        self.db.execute('PRAGMA query_only=ON')
        self.pin = schema_digest(self.db)  # Trusted synthetic construction ONLY.
        self.db.execute('PRAGMA query_only=OFF')

    def rows(self, sql):
        cursor = self.db.execute(sql)
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def test_revokes_without_reading_content_or_renewing_consent(self):
        before = self.rows('SELECT * FROM sources'), self.rows('SELECT * FROM memory')
        epoch = self.rows("SELECT value FROM meta WHERE key='epoch'")
        permits = self.rows('SELECT * FROM canvas_api_permits')
        denied = {'sources', 'memory', 'source_acquisitions', 'local_user_statements', 'local_user_supersessions'}
        def authorizer(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_READ and table in denied:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_READ and table == 'tasks' and column not in ('',):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        self.db.set_authorizer(authorizer)
        result = quarantine_authority(self.db, self.pin)
        self.db.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        self.assertFalse(result['consent_renewed'])
        self.assertTrue(result['recovery_required'])
        self.assertEqual(result['counts'], dict(grants=2, tasks=1, canvas_api_permits=1))
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.rows('SELECT id,generation,active FROM grants ORDER BY id'), [('g',8,0),('inactive',4,0)])
        self.assertEqual(self.rows('SELECT desired,outcome,issued,receipt FROM tasks'), [('revoked','unknown',1,'receipt')])
        self.assertEqual(self.rows('SELECT * FROM canvas_api_permits'), permits)
        self.assertEqual((self.rows('SELECT * FROM sources'), self.rows('SELECT * FROM memory')), before)
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='epoch'"), epoch)
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('1',)])
        self.db.rollback()
        self.assertEqual(self.rows('SELECT active,generation FROM grants WHERE id=\'g\''), [(1,7)])

    def test_wrong_schema_does_not_mutate_or_leave_query_only_on(self):
        with self.assertRaisesRegex(RuntimeFault, 'state-authority-unavailable'):
            quarantine_authority(self.db, '0'*64)
        self.assertEqual(self.rows('PRAGMA query_only'), [(0,)])
        self.assertEqual(self.rows('SELECT active,generation FROM grants WHERE id=\'g\''), [(1,7)])

    def test_malformed_and_overflow_generation_refused(self):
        for generation in (0, -1, 9223372036854775807, 'bad'):
            with self.subTest(generation=generation):
                self.db.execute('UPDATE grants SET generation=? WHERE id=\'g\'', (generation,))
                with self.assertRaises(RuntimeFault):
                    quarantine_authority(self.db, self.pin)
                self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('0',)])
                self.assertEqual(self.rows('SELECT active FROM grants WHERE id=\'g\''), [(1,)])

    def test_write_failure_rolls_back_all_earlier_quarantine_writes(self):
        def authorizer(action, table, column, database, trigger):
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_UPDATE and table == 'tasks' else sqlite3.SQLITE_OK
        self.db.set_authorizer(authorizer)
        with self.assertRaises(RuntimeFault):
            quarantine_authority(self.db, self.pin)
        self.db.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        self.assertEqual(self.rows('SELECT active,generation FROM grants WHERE id=\'g\''), [(1,7)])
        self.assertEqual(self.rows('SELECT desired FROM tasks'), [('running',)])
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('0',)])

    def test_query_only_and_unowned_transaction_refused(self):
        self.db.execute('PRAGMA query_only=ON')
        with self.assertRaises(RuntimeFault):
            quarantine_authority(self.db, self.pin)
        self.db.execute('PRAGMA query_only=OFF')
        self.db.rollback()
        with self.assertRaises(RuntimeFault):
            quarantine_authority(self.db, self.pin)

    def test_invalid_epoch_and_flags_refused(self):
        for statement in ("UPDATE meta SET value='not-uuid' WHERE key='epoch'", 'UPDATE grants SET active=2'):
            with self.subTest(statement=statement):
                self.db.execute('SAVEPOINT fixture')
                self.db.execute(statement)
                with self.assertRaises(RuntimeFault):
                    quarantine_authority(self.db, self.pin)
                self.db.execute('ROLLBACK TO fixture')
                self.db.execute('RELEASE fixture')

    def test_count_limit_before_writes(self):
        self.db.executemany("INSERT INTO grants VALUES(?,1,0,'source-fixture')", [('x'+str(i),) for i in range(9999)])
        with self.assertRaises(RuntimeFault):
            quarantine_authority(self.db, self.pin)
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('0',)])

    def test_committed_quarantine_survives_constructor_without_reactivating(self):
        before = self.rows('SELECT * FROM local_user_statements')
        quarantine_authority(self.db, self.pin)
        self.db.commit()
        self.assertEqual(self.rows('SELECT * FROM local_user_statements'), before)
        with self.assertRaises(RuntimeFault):
            self.memory.read()
        reopened = Broker(self.broker.root)
        with self.assertRaises(Rejected):
            reopened.source_snapshot('s')
        self.assertEqual(self.rows('SELECT active FROM grants'), [(0,), (0,)])
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('1',)])

    def test_interrupt_reraised_and_connection_setting_restored(self):
        with mock.patch('tools.state_authority.require_schema', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                quarantine_authority(self.db, self.pin)
        self.assertEqual(self.rows('PRAGMA query_only'), [(0,)])
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('0',)])

    def test_closed_connection_error_is_opaque(self):
        self.db.close()
        with self.assertRaisesRegex(RuntimeFault, '^state-authority-unavailable$'):
            quarantine_authority(self.db, self.pin)

    def test_interrupt_immediately_after_query_only_on_restores_setting(self):
        lines, start = inspect.getsourcelines(quarantine_authority)
        target = start + next(i for i,line in enumerate(lines) if "db.execute('PRAGMA query_only=ON')" in line) + 1
        triggered = []
        def trace(frame, event, arg):
            if frame.f_code is quarantine_authority.__code__ and event == 'line' and frame.f_lineno == target:
                triggered.append(True)
                raise KeyboardInterrupt()
            return trace
        previous = sys.gettrace()
        try:
            sys.settrace(trace)
            with self.assertRaises(KeyboardInterrupt):
                quarantine_authority(self.db, self.pin)
        finally:
            sys.settrace(previous)
        self.assertEqual(triggered, [True])
        self.assertEqual(self.rows('PRAGMA query_only'), [(0,)])
        self.assertEqual(self.rows("SELECT value FROM meta WHERE key='recovery_required'"), [('0',)])
