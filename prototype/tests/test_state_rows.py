import sqlite3
import tempfile
import unittest
from pathlib import Path

from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from evidence.schema_constructor_matrix import GROUPS, prepare
from tools.state_schema import schema_digest
from tools.state_rows import require_row_shape


class RowShapeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(Path(self.temp.name)/'state')
        self.db = sqlite3.connect(self.broker.task_path)
        self.addCleanup(self.db.close)

    def freeze(self, db=None):
        db = db or self.db
        db.commit()
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        return schema_digest(db)  # Trusted disposable construction ONLY.

    def test_base_and_provider_without_writes(self):
        pin = self.freeze()
        self.assertFalse(require_row_shape(self.db, pin, 'tasks')['semantic_rows_validated'])
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.total_changes, 0)
        self.assertEqual(self.db.execute('PRAGMA query_only').fetchone(), (1,))
        with tempfile.TemporaryDirectory() as directory:
            broker = Broker(directory)
            provider = sqlite3.connect(broker.provider_path)
            try:
                result = require_row_shape(provider, self.freeze(provider), 'provider')
                self.assertEqual(result['counts'], {'effects':0,'meta':1})
            finally:
                provider.close()

    def test_all_current_lazy_tables(self):
        self.db.close()
        for group in GROUPS:
            prepare(self.broker, group)
        self.db = sqlite3.connect(self.broker.task_path)
        self.addCleanup(self.db.close)
        result = require_row_shape(self.db, self.freeze(), 'tasks')
        self.assertIn('local_user_statements', result['counts'])
        self.assertIn('local_planning_preferences', result['counts'])
        self.assertFalse(result['consent_renewed'])

    def test_private_content_not_returned(self):
        self.db.execute("INSERT INTO sources VALUES('s',X'505249564154455F43414E415259','r','bad-hash','missing',3)")
        result = require_row_shape(self.db, self.freeze(), 'tasks')
        self.assertNotIn('PRIVATE_CANARY', repr(result))
        self.assertEqual(result['counts']['sources'], 1)
        # This deliberately passes despite invalid semantic hash/reference.
        self.assertFalse(result['semantic_rows_validated'])

    def test_wrong_scalar_type_and_null_primary_refuse(self):
        for identifier, generation in ((None,1), ('g','bad')):
            self.db.execute('DELETE FROM grants')
            self.db.execute("INSERT INTO grants VALUES(?,?,1,'source-fixture')", (identifier,generation))
            pin = self.freeze()
            with self.assertRaises(RuntimeFault):
                require_row_shape(self.db, pin, 'tasks')
            self.db.rollback();self.db.execute('PRAGMA query_only=OFF')

    def test_oversize_cell_and_row_count_refuse(self):
        self.db.execute("INSERT INTO sources VALUES('s',?,'r','h','g',1)", (b'x'*65537,))
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'tasks')
        self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
        self.db.execute('DELETE FROM sources')
        self.db.executemany("INSERT INTO grants VALUES(?,1,0,'source-fixture')", [(str(i),) for i in range(10001)])
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'tasks')

    def test_extra_meta_wrong_epoch_and_recovery_refuse(self):
        for sql in ("INSERT INTO meta VALUES('unexpected','PRIVATE_CANARY')", "UPDATE meta SET value='bad' WHERE key='epoch'", "UPDATE meta SET value='yes' WHERE key='recovery_required'"):
            self.db.execute('SAVEPOINT fixture')
            self.db.execute(sql)
            self.db.execute('PRAGMA query_only=ON')
            pin = schema_digest(self.db)
            with self.assertRaisesRegex(RuntimeFault, '^state-row-shape-unavailable$') as caught:
                require_row_shape(self.db, pin, 'tasks')
            self.assertNotIn('PRIVATE_CANARY', str(caught.exception))
            self.db.execute('PRAGMA query_only=OFF')
            self.db.execute('ROLLBACK TO fixture');self.db.execute('RELEASE fixture')

    def test_wrong_pin_and_connection_preconditions_refuse(self):
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, '0'*64, 'tasks')
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, '0'*64, 'tasks')
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'other')
        self.db.close()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'tasks')

    def test_total_storage_bytes_bounded_across_individually_valid_cells(self):
        self.db.executemany("INSERT INTO sources VALUES(?,?,'r','h','g',1)", [(str(i),b'x'*65536) for i in range(129)])
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):
            require_row_shape(self.db, pin, 'tasks')

    def test_nonfinite_real_and_hidden_columns_refuse(self):
        self.db.execute('CREATE TABLE scalar_fixture(value REAL)')
        self.db.execute('INSERT INTO scalar_fixture VALUES(?)', (float('inf'),))
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'tasks')
        self.db.rollback();self.db.execute('PRAGMA query_only=OFF')
        self.db.execute('DROP TABLE scalar_fixture')
        self.db.execute('CREATE TABLE generated_fixture(value INTEGER, hidden_value INTEGER GENERATED ALWAYS AS (value+1) VIRTUAL)')
        pin = self.freeze()
        with self.assertRaises(RuntimeFault):require_row_shape(self.db, pin, 'tasks')
