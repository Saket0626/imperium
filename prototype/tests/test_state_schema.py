"""Disposable SQLite compatibility probes; no native/startup/private-state use."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest, require_schema


class StateSchemaTests(unittest.TestCase):
    @contextmanager
    def database(self, sql='CREATE TABLE notes(id TEXT PRIMARY KEY, body TEXT NOT NULL)'):
        db = sqlite3.connect(':memory:')
        try:
            db.executescript(sql)
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            yield db
        finally:
            db.rollback()
            db.close()

    def refuse(self, db, reason='state-schema-unavailable', expected=None):
        with self.assertRaises(RuntimeFault) as raised:
            if expected is None:
                schema_digest(db)
            else:
                require_schema(db, expected)
        self.assertEqual(str(raised.exception), reason)

    def test_repeated_match_keeps_caller_transaction_and_settings(self):
        with self.database() as db:
            pin = schema_digest(db)
            for _ in range(3):
                self.assertTrue(require_schema(db, pin)['schema_matches'])
            self.assertTrue(db.in_transaction)
            self.assertEqual(db.execute('PRAGMA query_only').fetchone(), (1,))

    def test_structural_drift_refused(self):
        with self.database() as db:
            pin = schema_digest(db)
            db.rollback()
            db.execute('PRAGMA query_only=OFF')
            db.execute('ALTER TABLE notes ADD COLUMN changed TEXT')
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            self.refuse(db, 'state-schema-incompatible', pin)

    def test_changed_header_versions_refused(self):
        with self.database() as db:
            pin = schema_digest(db)
        for pragma in ('user_version', 'application_id'):
            with self.subTest(pragma=pragma), self.database(
                    'CREATE TABLE notes(id TEXT PRIMARY KEY, body TEXT NOT NULL);'
                    'PRAGMA '+pragma+'=3') as db:
                self.refuse(db, 'state-schema-incompatible', pin)

    def test_rows_do_not_change_schema_or_create_authority(self):
        with self.database() as db:
            pin = schema_digest(db)
        with self.database('CREATE TABLE notes(id TEXT PRIMARY KEY, body TEXT NOT NULL);'
                           "INSERT INTO notes VALUES('fixture','not permission')") as db:
            self.assertEqual(schema_digest(db), pin)
            self.assertEqual(set(require_schema(db, pin)),
                             {'profile', 'schema_sha256', 'schema_matches'})

    def test_application_row_reads_denied_by_sqlite_authorizer(self):
        with self.database() as db:
            reads = []
            def authorize(action, table, column, database, source):
                if action == sqlite3.SQLITE_READ:
                    reads.append(table)
                    if table not in ('sqlite_master', 'sqlite_temp_master'):
                        return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(authorize)
            pin = schema_digest(db)
            require_schema(db, pin)
            self.assertTrue(reads)
            self.assertNotIn('notes', reads)
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute('SELECT body FROM notes').fetchall()

    def test_views_and_triggers_refused_without_execution_or_sql_disclosure(self):
        cases = ['CREATE VIEW secret_fixture AS SELECT body FROM notes',
                 'CREATE TRIGGER secret_fixture AFTER INSERT ON notes BEGIN DELETE FROM notes; END']
        for extra in cases:
            with self.subTest(extra=extra), self.database(
                    'CREATE TABLE notes(id TEXT PRIMARY KEY, body TEXT NOT NULL);'+extra) as db:
                self.refuse(db)

    def test_empty_database_refused(self):
        with self.database('') as db:
            self.refuse(db)

    def test_read_transaction_required(self):
        with self.database() as db:
            db.rollback()
            self.refuse(db)
            self.assertFalse(db.in_transaction)

    def test_query_only_required(self):
        with self.database() as db:
            db.execute('PRAGMA query_only=OFF')
            self.refuse(db)
            self.assertEqual(db.execute('PRAGMA query_only').fetchone(), (0,))

    def test_callbacks_for_text_or_rows_refused(self):
        for attr, value in [('text_factory', bytes), ('row_factory', sqlite3.Row)]:
            with self.subTest(attr=attr), self.database() as db:
                setattr(db, attr, value)
                self.refuse(db)

    def test_attached_database_and_temp_object_refused(self):
        with self.database() as db:
            db.execute("ATTACH ':memory:' AS other")
            self.refuse(db)
        with self.database() as db:
            db.rollback()
            db.execute('PRAGMA query_only=OFF')
            db.execute('CREATE TEMP TABLE hidden(x)')
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            self.refuse(db)

    def test_object_and_metadata_bounds(self):
        sql = ';'.join('CREATE TABLE t%d(x)' % n for n in range(129))
        with self.database(sql) as db:
            self.refuse(db)
        with self.database("CREATE TABLE notes(x CHECK(x!='" + 'x'*262144 + "'))") as db:
            self.refuse(db)

    def test_digest_type_format_and_mismatch(self):
        with self.database() as db:
            for pin in (None, False, b'a'*64, 'A'*64, 'a'*63, 'a'*64+'\n'):
                with self.subTest(pin=pin):
                    with self.assertRaisesRegex(RuntimeFault, '^state-schema-unavailable$'):
                        require_schema(db, pin)
            self.refuse(db, 'state-schema-incompatible', '0'*64)

    def test_closed_connection_error_is_opaque(self):
        db = sqlite3.connect(':memory:')
        db.close()
        self.refuse(db)

    def test_current_broker_readonly_file_unchanged(self):
        with tempfile.TemporaryDirectory(prefix='imperium-schema-fixture-') as folder:
            broker = Broker(Path(folder)/'state')
            for path in (broker.task_path, broker.provider_path):
                before = hashlib.sha256(path.read_bytes()).hexdigest()
                names = sorted(p.name for p in path.parent.iterdir())
                db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
                try:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                    pin = schema_digest(db)
                    require_schema(db, pin)
                    with self.assertRaises(sqlite3.OperationalError):
                        db.execute('CREATE TABLE disallowed(x)')
                finally:
                    db.rollback()
                    db.close()
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
                self.assertEqual(sorted(p.name for p in path.parent.iterdir()), names)

    def test_snapshot_is_point_in_time_and_next_transaction_detects_drift(self):
        with tempfile.TemporaryDirectory(prefix='imperium-schema-wal-fixture-') as folder:
            path = Path(folder)/'fixture.sqlite3'
            writer = sqlite3.connect(path)
            reader = None
            try:
                self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
                writer.execute('CREATE TABLE notes(x)')
                writer.commit()
                reader = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
                reader.execute('PRAGMA query_only=ON')
                reader.execute('BEGIN')
                pin = schema_digest(reader)
                writer.execute('ALTER TABLE notes ADD COLUMN later TEXT')
                writer.commit()
                self.assertTrue(require_schema(reader, pin)['schema_matches'])
                reader.rollback()
                reader.execute('BEGIN')
                self.refuse(reader, 'state-schema-incompatible', pin)
            finally:
                if reader is not None:
                    reader.rollback()
                    reader.close()
                writer.close()

    def test_current_lazy_store_profiles_need_separate_trusted_expectations(self):
        from imperium.broker import database
        from imperium.personal_context import PersonalContext
        from imperium.reviewed_obligations import ReviewedObligations
        from imperium.selected_uploads import SelectedUploads
        from imperium.planning_preferences import PlanningPreferences
        with tempfile.TemporaryDirectory(prefix='imperium-schema-stores-fixture-') as folder:
            broker = Broker(Path(folder)/'state')
            def capture():
                db = sqlite3.connect(broker.task_path.as_uri()+'?mode=ro', uri=True)
                try:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                    return schema_digest(db)
                finally:
                    db.rollback()
                    db.close()
            base = capture()
            PersonalContext(broker)
            ReviewedObligations(broker)
            for kind in ('text', 'calendar', 'message', 'canvas'):
                SelectedUploads(broker, kind)
            with broker.ownership(), database(broker.task_path) as db:
                PlanningPreferences._prepare(broker, db)
            expanded = capture()
            self.assertNotEqual(base, expanded)
            self.assertEqual(capture(), expanded)
