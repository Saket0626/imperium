import hashlib
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from tools.state_schema import PROFILE, schema_digest
from tools.state_compatibility import CATALOG_PROFILE, MAX_CATALOG_BYTES, MAX_TASK_SCHEMAS, require_store_pair


class StorePairTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = Broker(self.temp.name)
        self.tasks = sqlite3.connect(self.broker.task_path)
        self.provider = sqlite3.connect(self.broker.provider_path)
        self.addCleanup(self.tasks.close);self.addCleanup(self.provider.close)
        for db in (self.tasks,self.provider):
            db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        self.inputs = 'a'*64
        self.catalog = dict(profile=CATALOG_PROFILE,schema_profile=PROFILE,inputs_sha256=self.inputs,
                            tasks=[schema_digest(self.tasks)],provider=schema_digest(self.provider))

    def check(self, catalog=None, **changes):
        raw = json.dumps(self.catalog if catalog is None else catalog,sort_keys=True,separators=(',',':')).encode()
        fields = dict(tasks=self.tasks,provider=self.provider,catalog_bytes=raw,
                      catalog_sha256=hashlib.sha256(raw).hexdigest(),inputs_sha256=self.inputs)
        fields.update(changes)
        return require_store_pair(**fields)

    def test_exact_pair_read_only_closed_result(self):
        result = self.check()
        self.assertFalse(result['ready_to_start']);self.assertFalse(result['consent_renewed'])
        self.assertFalse(result['semantic_rows_validated'])
        self.assertEqual(result['tasks']['shape']['counts']['meta'],2)
        self.assertEqual(result['provider']['shape']['counts'],{'meta':1,'effects':0})
        for db in (self.tasks,self.provider):
            self.assertTrue(db.in_transaction);self.assertEqual(db.total_changes,0)
            self.assertEqual(db.execute('PRAGMA query_only').fetchone(),(1,))

    def test_wrong_catalog_hash_or_input_binding_refuses_before_db_reads(self):
        for changes in [dict(catalog_sha256='0'*64),dict(inputs_sha256='b'*64),dict(catalog_bytes=b'PRIVATE_CANARY'),dict(catalog_bytes=b'x'*(MAX_CATALOG_BYTES+1))]:
            with patch('tools.state_compatibility.schema_digest') as read:
                with self.assertRaisesRegex(RuntimeFault,'^state-pair-incompatible-or-unavailable$') as caught:
                    self.check(**changes)
                read.assert_not_called();self.assertNotIn('PRIVATE_CANARY',str(caught.exception))

    def test_closed_profile_lists_and_legacy_refuse(self):
        for changes in [dict(extra=True),dict(schema_profile='imperium-exact-sqlite-schema-v1'),dict(tasks=[]),dict(tasks=['0'*64]*2),dict(tasks=['f'*64,'0'*64]),dict(tasks=['A'*64]),dict(provider=False),dict(tasks=['0'*64]*257)]:
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeFault):self.check(dict(self.catalog,**changes))

    def test_unlisted_schema_and_swapped_roles_refuse(self):
        with self.assertRaises(RuntimeFault):self.check(dict(self.catalog,tasks=['0'*64]))
        with self.assertRaises(RuntimeFault):self.check(tasks=self.provider,provider=self.tasks)
        with self.assertRaises(RuntimeFault):self.check(provider=self.tasks)

    def test_bad_provider_rows_refuse_whole_pair(self):
        self.provider.rollback();self.provider.execute('PRAGMA query_only=OFF')
        self.provider.execute("UPDATE meta SET value='PRIVATE_CANARY'");self.provider.commit()
        self.provider.execute('PRAGMA query_only=ON');self.provider.execute('BEGIN')
        with self.assertRaises(RuntimeFault) as caught:self.check()
        self.assertNotIn('PRIVATE_CANARY',str(caught.exception))
        self.assertTrue(self.tasks.in_transaction)

    def test_duplicate_json_key_and_malformed_utf8_refuse(self):
        for raw in [b'{"profile":1,"profile":2}',b'\xff']:
            with self.assertRaises(RuntimeFault):self.check(catalog_bytes=raw,catalog_sha256=hashlib.sha256(raw).hexdigest())

    def test_missing_snapshot_and_closed_connection_refuse(self):
        self.provider.rollback()
        with self.assertRaises(RuntimeFault):self.check()
        self.provider.close()
        with self.assertRaises(RuntimeFault):self.check()

    def test_large_fixed_catalog_keeps_exact_hash_and_input_guards_and_closed_count_bound(self):
        allowed=sorted(set(self.catalog['tasks']+[hashlib.sha256(str(i).encode()).hexdigest() for i in range(767)]))
        self.assertEqual(len(allowed),768)
        candidate=dict(self.catalog,tasks=allowed)
        raw=(json.dumps(candidate,sort_keys=True,indent=2)+'\n').encode()
        self.assertGreater(len(raw),32768);self.assertLessEqual(len(raw),MAX_CATALOG_BYTES)
        result=self.check(candidate,catalog_bytes=raw,catalog_sha256=hashlib.sha256(raw).hexdigest())
        self.assertFalse(result['ready_to_start']);self.assertFalse(result['consent_renewed'])
        too_many=sorted(hashlib.sha256(str(i).encode()).hexdigest() for i in range(MAX_TASK_SCHEMAS+1))
        with patch('tools.state_compatibility.schema_digest') as read:
            with self.assertRaises(RuntimeFault):self.check(dict(self.catalog,tasks=too_many))
            with self.assertRaises(RuntimeFault):self.check(candidate,catalog_bytes=raw,catalog_sha256='0'*64)
            read.assert_not_called()
