"""Closed disposable schemas show why encoding belongs in a compatibility pin."""
from contextlib import contextmanager,closing
import sqlite3,unittest
from imperium.runtime import RuntimeFault
from tools.state_schema import schema_digest,require_schema

class EncodingTests(unittest.TestCase):
    @contextmanager
    def fixture(self,encoding):
        with closing(sqlite3.connect(':memory:',isolation_level=None)) as db:
            db.execute('PRAGMA encoding="'+encoding+'"').close()
            db.execute('CREATE TABLE t(x TEXT COLLATE BINARY)').close()
            db.executemany('INSERT INTO t VALUES(?)',[('\ue000',),('\U00010000',)]).close()
            db.execute('PRAGMA query_only=ON').close();db.execute('BEGIN').close()
            try:yield db
            finally:db.rollback()
    def test_same_sql_different_encodings_refuse_the_same_expected_pin(self):
        with self.fixture('UTF-8') as db:pin=schema_digest(db)
        digests={pin}
        for encoding in ['UTF-16le','UTF-16be']:
            with self.fixture(encoding) as db:
                digests.add(schema_digest(db))
                with self.assertRaisesRegex(RuntimeFault,'^state-schema-incompatible$'):require_schema(db,pin)
        self.assertEqual(len(digests),3)
    def test_synthetic_binary_order_differs_without_any_sql_schema_change(self):
        observed={}
        for encoding in ['UTF-8','UTF-16le','UTF-16be']:
            with self.fixture(encoding) as db:
                with closing(db.execute('SELECT x FROM t ORDER BY x COLLATE BINARY')) as cursor:
                    observed[encoding]=[ord(row[0]) for row in cursor.fetchall()]
        self.assertEqual(observed['UTF-8'],[0xe000,0x10000])
        self.assertEqual(observed['UTF-16le'],[0x10000,0xe000])
        self.assertEqual(observed['UTF-16be'],[0x10000,0xe000])
    def test_v1_fixture_pin_is_not_silently_accepted_by_v2_profile(self):
        # Observed legacy digest for this exact disposable fixture, not a release allowlist.
        legacy='97e3dcdb21401b1155c1be89176e6e125d6855df107b5b462e37a05ebb6e0556'
        with self.fixture('UTF-8') as db:
            with self.assertRaisesRegex(RuntimeFault,'^state-schema-incompatible$'):require_schema(db,legacy)
            result=require_schema(db,schema_digest(db))
            self.assertEqual(result['profile'],'imperium-exact-sqlite-schema-encoding-v2')
            self.assertEqual(set(result),{'profile','schema_sha256','schema_matches'})
