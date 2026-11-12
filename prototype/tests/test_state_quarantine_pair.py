import unittest
from unittest.mock import patch
from tests import test_state_population as population_fixture
from tools.state_quarantine_pair import quarantine_store_pair
from tools.state_population import require_population_pair
from imperium.runtime import RuntimeFault


class PairQuarantineTests(unittest.TestCase):
    # Reuse synthetic constructor setup only, not its tests or production trust.
    setUp = population_fixture.PopulationTests.setUp
    freeze_schema = population_fixture.PopulationTests.freeze_schema
    writable = population_fixture.PopulationTests.writable

    def begin(self):
        self.tasks.commit(); self.tasks.execute('BEGIN IMMEDIATE')
        self.provider.commit(); self.provider.execute('PRAGMA query_only=ON'); self.provider.execute('BEGIN')

    def check(self):
        return quarantine_store_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)

    def rows(self, db, sql):
        c=db.execute(sql)
        try:return c.fetchall()
        finally:c.close()

    def test_real_conflict_revokes_without_reconciling_outcome_or_provider(self):
        self.tasks.execute("UPDATE tasks SET outcome='admitted',issued=0,receipt=NULL")
        self.begin();self.tasks.execute('PRAGMA query_only=ON')
        with self.assertRaises(RuntimeFault):require_population_pair(self.tasks,self.provider,self.raw,self.sha,self.inputs)
        self.tasks.execute('PRAGMA query_only=OFF')
        before=self.rows(self.tasks,'SELECT id,intent,intent_hash,grant_id,generation,expires,outcome,issued,receipt,provider_epoch FROM tasks')
        effects=self.rows(self.provider,'SELECT * FROM effects'); epoch=self.rows(self.tasks,"SELECT value FROM meta WHERE key='epoch'")
        grants=self.rows(self.tasks,'SELECT id,generation FROM grants ORDER BY id');changes=self.provider.total_changes
        r=self.check()
        self.assertEqual(before,self.rows(self.tasks,'SELECT id,intent,intent_hash,grant_id,generation,expires,outcome,issued,receipt,provider_epoch FROM tasks'))
        self.assertEqual(effects,self.rows(self.provider,'SELECT * FROM effects'))
        self.assertEqual(changes,self.provider.total_changes)
        self.assertEqual([(i,g+1) for i,g in grants],self.rows(self.tasks,'SELECT id,generation FROM grants ORDER BY id'))
        self.assertEqual(epoch,self.rows(self.tasks,"SELECT value FROM meta WHERE key='epoch'"))
        self.assertEqual(self.rows(self.tasks,'SELECT desired FROM tasks'),[('revoked',)])
        self.assertFalse(any(x[0] for x in self.rows(self.tasks,'SELECT active FROM grants')))
        for k in ('semantic_rows_validated','history_authenticated','history_reconciled','consent_renewed','ready_to_start'):self.assertFalse(r[k])
        self.assertNotIn('PRIVATE',repr(r));self.assertTrue(self.tasks.in_transaction)
        self.tasks.rollback();self.assertEqual(self.rows(self.tasks,'SELECT desired FROM tasks'),[('running',)])

    def test_orphan_effect_and_all_content_preserved_with_explicit_commit(self):
        self.tasks.execute('DELETE FROM tasks');self.begin()
        before=[self.rows(db,'SELECT * FROM '+table) for db,table in [(self.provider,'effects'),(self.tasks,'sources'),(self.tasks,'reviewed_obligations'),(self.tasks,'local_user_statements')]]
        self.check();self.tasks.commit()
        self.assertEqual(before,[self.rows(db,'SELECT * FROM '+table) for db,table in [(self.provider,'effects'),(self.tasks,'sources'),(self.tasks,'reviewed_obligations'),(self.tasks,'local_user_statements')]])
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])

    def test_wrong_catalog_before_mutation(self):
        self.begin()
        with patch('tools.state_quarantine_pair.quarantine_authority') as mutation:
            with self.assertRaisesRegex(RuntimeFault,'^state-pair-quarantine-unavailable$'):quarantine_store_pair(self.tasks,self.provider,self.raw,'0'*64,self.inputs)
            mutation.assert_not_called()
        self.assertEqual(self.rows(self.tasks,'PRAGMA query_only'),[(0,)])
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

    def test_unknown_populated_provider_refuses_in_trusted_schema(self):
        self.provider.execute('CREATE TABLE future(value TEXT)');self.provider.execute("INSERT INTO future VALUES('PRIVATE')");self.freeze_schema();self.writable();self.begin()
        with self.assertRaises(RuntimeFault):self.check()
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

    def test_authorizer_denial_preserves_earlier_caller_work(self):
        import sqlite3
        self.begin();self.tasks.execute("UPDATE tasks SET outcome='unknown'")
        def authorize(action,table,column,database,trigger):return sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_UPDATE and table=='tasks' else sqlite3.SQLITE_OK
        self.tasks.set_authorizer(authorize)
        with self.assertRaises(RuntimeFault):self.check()
        self.tasks.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        self.assertEqual(self.rows(self.tasks,'SELECT outcome FROM tasks'),[('unknown',)])
        self.assertEqual(self.rows(self.tasks,'SELECT desired FROM tasks'),[('running',)])
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

    def test_interrupt_restores_settings_and_transaction(self):
        self.begin()
        with patch('tools.state_quarantine_pair.require_store_pair',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.check()
        self.assertEqual(self.rows(self.tasks,'PRAGMA query_only'),[(0,)])
        self.assertTrue(self.tasks.in_transaction)
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

    def test_sqlite_write_interrupt_can_abort_entire_caller_transaction(self):
        import sqlite3
        self.begin()
        baseline=self.rows(self.tasks,'SELECT outcome FROM tasks')
        # Earlier caller work lies OUTSIDE the helper savepoint.
        self.tasks.execute("UPDATE tasks SET outcome='unknown'")
        effects=self.rows(self.provider,'SELECT * FROM effects')
        armed=[]
        def trace(sql):
            if sql.startswith('UPDATE main.grants SET active=0'):
                armed.append(True)
        self.tasks.set_trace_callback(trace)
        self.tasks.set_progress_handler(lambda: 1 if armed else 0,1)
        try:
            with self.assertRaisesRegex(RuntimeFault,'^state-pair-quarantine-unavailable$'):
                self.check()
        finally:
            self.tasks.set_progress_handler(None,0)
            self.tasks.set_trace_callback(None)
        self.assertTrue(armed)
        self.assertFalse(self.tasks.in_transaction)
        self.assertEqual(self.rows(self.tasks,'PRAGMA query_only'),[(0,)])
        # SQLite rolled back both the quarantine and the earlier caller update.
        with sqlite3.connect(self.b.task_path) as fresh:
            self.assertEqual(self.rows(fresh,'SELECT outcome FROM tasks'),baseline)
            self.assertEqual(self.rows(fresh,'SELECT desired FROM tasks'),[('running',)])
            self.assertEqual(self.rows(fresh,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])
            self.assertTrue(all(active==1 for active, in self.rows(fresh,'SELECT active FROM grants')))
        fresh.close()
        self.assertEqual(effects,self.rows(self.provider,'SELECT * FROM effects'))

    def test_canvas_permit_history_preserved_without_read_authority(self):
        import threading
        from imperium.canvas_account_sources import CanvasAccountSources, _scope
        from imperium.broker import Rejected, database
        calls=[]
        def forbidden(*args,**kwargs):
            calls.append(True)
            raise AssertionError('no synthetic credential/client should be needed')
        session=CanvasAccountSources(self.b,'https://school.example.edu','42',forbidden,_client=forbidden)
        session.issue([dict(operation='course',course_id=71)],expected_generation=0,
                      human_confirmed=True,allow_read=True,allow_storage=True)
        old_generation=session.snapshot()['generation']
        self.begin()
        permits=self.rows(self.tasks,'SELECT * FROM canvas_api_permits')
        self.assertEqual(len(permits),1)
        self.check()
        self.assertEqual(permits,self.rows(self.tasks,'SELECT * FROM canvas_api_permits'))
        self.tasks.commit()
        self.assertEqual(session.snapshot()['phase'],'disabled')
        with self.assertRaises(Rejected):session.read('course',71,cancel=threading.Event())
        self.assertEqual(calls,[])
        # Recovery gating alone is not the revocation: inactive and generation
        # checks must still exclude the original permit/session after it is 0.
        with database(self.b.task_path) as db:
            db.execute("UPDATE meta SET value='0' WHERE key='recovery_required'")
            with self.assertRaises(Rejected):_scope(db,session._grant,old_generation,session._epoch)
            db.execute('UPDATE grants SET active=1 WHERE id=?',(session._grant,))
            with self.assertRaises(Rejected):_scope(db,session._grant,old_generation,session._epoch)
        self.assertEqual(calls,[])
        self.assertEqual(permits,self.rows(self.tasks,'SELECT * FROM canvas_api_permits'))

    def test_missing_or_writable_provider_transaction_refuses(self):
        self.begin();self.provider.rollback()
        with self.assertRaises(RuntimeFault):self.check()
        self.provider.execute('PRAGMA query_only=OFF');self.provider.execute('BEGIN')
        with self.assertRaises(RuntimeFault):self.check()
        self.assertEqual(self.rows(self.tasks,"SELECT value FROM meta WHERE key='recovery_required'"),[('0',)])

if __name__=='__main__':unittest.main()
