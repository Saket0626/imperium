"""Actual disposable child lifecycle with retained caller notes/windows only."""
import fcntl,sqlite3,threading,unittest
from datetime import datetime,timezone
from unittest.mock import patch
from imperium import native_setup
from imperium.local_user_memory import LocalUserMemory
from imperium.planning_preferences import PlanningPreferences
from imperium.runtime import RuntimeFault
from tools.owned_runtime import OwnedRuntime
from tools.owned_state import inspect_state
from tests import test_empty_adoption as empty_fixtures

class MemoryAdoptionTests(unittest.TestCase):
    setUp=empty_fixtures.EmptyAdoptionTests.setUp
    data=empty_fixtures.EmptyAdoptionTests.data
    store_rows=empty_fixtures.EmptyAdoptionTests.store_rows
    @classmethod
    def setUpClass(cls):cls.public=native_setup.new_public_key()
    def populate(self):
        from imperium.broker import Broker
        b=Broker(self.state);memory=LocalUserMemory(b);saved=memory.save('preference','SYNTHETIC_NFD e\u0301 ');note=saved['records'][0]
        PlanningPreferences(b).save(note['id'],saved['store_epoch'],note['kind'],note['text'],'2030-12-03T10:00:00Z','2030-12-03T11:00:00Z',now=lambda:datetime(2030,12,3,9,tzinfo=timezone.utc),current=lambda:None)
        memory.replace(note['id'],saved['store_epoch'],note['kind'],note['text'],'SYNTHETIC_REPLACEMENT')
    def ack(self):return dict(profile='owned-memory-state-adoption-v1',inspection=self.c.inspect_existing(),acknowledge_memory_reopen=True,acknowledge_no_consent=True)
    def mutate(self,name,sql):
        db=sqlite3.connect(self.state/name)
        try:db.execute(sql);db.commit()
        finally:db.close()
    def test_actual_child_preserves_history_epochs_and_real_wait_clean(self):
        self.populate();a=self.ack();before=self.store_rows();r=self.c.adopt_memory(a);child=self.c._child
        self.assertEqual(r['phase'],'running-reported');self.assertEqual(self.c._lease._record['phase'],'active')
        self.c.stop();self.assertIsNotNone(child.returncode);self.assertTrue(child.stdout.closed);self.assertTrue(child.stdin.closed);self.assertEqual(self.c._lease._record['phase'],'clean')
        after=self.store_rows()
        for name,tables in before.items():
            for table,rows in tables.items():self.assertEqual(after[name][table],rows)
        self.assertFalse((self.config/'connection.json').exists())
    def test_old_empty_route_still_refuses_populated_notes(self):
        self.populate();a=empty_fixtures.EmptyAdoptionTests.ack(self);before=self.data()
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(a)
            spawn.assert_not_called()
        self.assertEqual(before,self.data())
    def test_profiles_flags_and_exact_inspection_are_separate(self):
        self.populate();a=self.ack();before=self.data()
        for bad in [dict(a,acknowledge_memory_reopen=1),dict(a,acknowledge_no_consent=False),dict(a,profile='owned-empty-state-adoption-v1'),dict(a,inspection=dict(a['inspection'],ready_to_start=0)),empty_fixtures.EmptyAdoptionTests.ack(self)]:
            with self.subTest(bad=bad),patch('tools.owned_runtime.subprocess.Popen') as spawn:
                with self.assertRaises(RuntimeFault):self.c.adopt_memory(bad)
                spawn.assert_not_called()
        self.assertEqual(before,self.data())
    def test_nonmemory_outcomes_preserved_and_refused(self):
        self.populate()
        for name,sql in [('tasks.sqlite3',"INSERT INTO tasks VALUES('op','{}','h','g',NULL,1,'revoked','unknown-commit',1,NULL,'epoch')"),('simulated-provider.sqlite3',"INSERT INTO effects VALUES('op','hash','historic-receipt')")]:self.mutate(name,sql)
        a=self.ack();before=self.data()
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
            spawn.assert_not_called()
        self.assertEqual(before,self.data())
    def test_invalid_preference_and_recovery_refuse(self):
        self.populate();self.mutate('tasks.sqlite3',"UPDATE local_planning_preferences SET note_sha256='bad'");a=self.ack();before=self.data()
        with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
        self.assertEqual(before,self.data())
        self.mutate('tasks.sqlite3',"UPDATE meta SET value='1' WHERE key='recovery_required'");a=self.ack()
        with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
        self.assertTrue(self.c.inspect_existing()['recovery_required'])
    def test_payload_gate_runs_before_state_access(self):
        with patch('tools.owned_runtime.verified_retained_launcher',side_effect=ValueError()),patch('tools.owned_state.inspect_state') as read:
            with self.assertRaises(RuntimeFault):self.c.adopt_memory(dict(profile='owned-memory-state-adoption-v1',inspection={},acknowledge_memory_reopen=True,acknowledge_no_consent=True))
            read.assert_not_called()
    def test_semantics_and_spawn_are_under_broker_flock(self):
        from tools.state_memory_only import require_memory_only_pair
        self.populate();a=self.ack();spawn=self.c._spawn
        def busy():
            with (self.state/'broker.lock').open('rb') as handle:
                with self.assertRaises(BlockingIOError):fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def semantics(*args):busy();return require_memory_only_pair(*args)
        def held(*args):busy();return spawn(*args)
        with patch('tools.state_memory_only.require_memory_only_pair',side_effect=semantics),patch.object(self.c,'_spawn',side_effect=held):self.c.adopt_memory(a)
        self.c.stop()
    def test_pre_spawn_failure_stays_active_and_rejected_adopt_keeps_running_child(self):
        self.populate();a=self.ack()
        with patch('tools.owned_runtime.subprocess.Popen',side_effect=OSError('synthetic')):
            with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
        self.assertIsNone(self.c._child);self.assertEqual(self.c._lease._record['phase'],'active');self.assertEqual(self.c.status()['phase'],'cleanup-uncertain')
    def test_second_adoption_refusal_does_not_stop_current_child(self):
        self.populate();a=self.ack();self.c.adopt_memory(a);child=self.c._child
        with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
        self.assertIs(self.c._child,child);self.assertIsNone(child.poll());self.c.stop()
    def test_sidecar_created_during_semantics_refuses_before_spawn(self):
        from tools.state_memory_only import require_memory_only_pair
        self.populate();a=self.ack();before=self.data();sidecar=self.state/'tasks.sqlite3-wal'
        def changed(*args):
            result=require_memory_only_pair(*args);sidecar.write_bytes(b'synthetic-sidecar');return result
        try:
            with patch('tools.state_memory_only.require_memory_only_pair',side_effect=changed),patch('tools.owned_runtime.subprocess.Popen') as spawn:
                with self.assertRaises(RuntimeFault):self.c.adopt_memory(a)
                spawn.assert_not_called()
        finally:sidecar.unlink(missing_ok=True)
        self.assertEqual(before,self.data());self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
    def test_stop_during_semantics_prevents_journal_mutation_or_spawn(self):
        from tools.state_memory_only import require_memory_only_pair
        self.populate();a=self.ack();before=self.data();entered=threading.Event();release=threading.Event();errors=[]
        def blocked(*args):
            entered.set()
            if not release.wait(2):raise AssertionError('fixture timeout')
            return require_memory_only_pair(*args)
        def run():
            try:self.c.adopt_memory(a)
            except RuntimeFault as error:errors.append(error)
        with patch('tools.state_memory_only.require_memory_only_pair',side_effect=blocked),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            worker=threading.Thread(target=run);worker.start()
            try:
                self.assertTrue(entered.wait(2));stop=threading.Thread(target=self.c.stop);stop.start()
                self.assertTrue(self.c._cancel.wait(2));release.set();worker.join(3);stop.join(3)
                self.assertFalse(worker.is_alive());self.assertFalse(stop.is_alive());spawn.assert_not_called();self.assertEqual(len(errors),1)
            finally:release.set();worker.join(3)
        self.assertEqual(before,self.data());self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
    def test_stale_prelaunch_ticket_refuses_new_owner_after_real_cycle(self):
        self.populate();a=self.ack();self.c.adopt_memory(a);self.c.close()
        c=OwnedRuntime(self.release,self.sha,self.state)
        try:
            with self.assertRaises(RuntimeFault):c.adopt_memory(a)
            self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
        finally:c.close()

if __name__=='__main__':unittest.main()
