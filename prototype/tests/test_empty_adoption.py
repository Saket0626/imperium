"""Backend empty-state reopen on disposable current releases; no installed state."""
import fcntl,hashlib,json,os,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from imperium import source_release,native_setup
from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from tools.owned_runtime import OwnedRuntime
from tools.owned_state import StateLease,inspect_state

class EmptyAdoptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.public=native_setup.new_public_key()
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix='imperium-empty-adopt-');self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve();self.release=self.root/'release';self.state=self.root/'state';self.config=self.root/'config'
        source_release.build_source_release(self.release,self.config,'https://utdallas.instructure.com',self.public)
        from tests.retained_fixture import activate
        activate(self,self.root)
        self.sha=hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
        lease=StateLease(self.state,self.sha);lease.create();Broker(self.state);lease.close()
        self.c=OwnedRuntime(self.release,self.sha,self.state);self.addCleanup(self.c.close)
    def ack(self):
        return dict(profile='owned-empty-state-adoption-v1',inspection=self.c.inspect_existing(),acknowledge_empty_reopen=True,acknowledge_no_consent=True)
    def data(self):return {p.name:p.read_bytes() for p in self.state.iterdir() if p.suffix=='.sqlite3'}
    def store_rows(self):
        import sqlite3
        result={}
        for name in ('tasks.sqlite3','simulated-provider.sqlite3'):
            db=sqlite3.connect(self.state/name)
            try:
                result[name]={table:db.execute('SELECT * FROM "'+table+'"').fetchall() for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            finally:db.close()
        return result
    def test_actual_current_child_launch_wait_and_clean_journal(self):
        ack=self.ack();before=self.store_rows();stateid=ack['inspection']['state_id']
        result=self.c.adopt_empty(ack);child=self.c._child
        self.assertEqual(result['phase'],'running-reported');self.assertTrue(result['owned_handle']);self.assertTrue(result['child_alive'])
        self.assertEqual(self.c._lease._record['phase'],'active');self.assertEqual(self.c._lease._record['state_id'],stateid)
        self.assertEqual(self.c.stop()['phase'],'stopped');self.assertIsNotNone(child.returncode)
        self.assertEqual(self.c._lease._record['phase'],'clean')
        after=self.store_rows()
        for name,tables in before.items():
            for table,rows in tables.items():self.assertEqual(after[name][table],rows)
        for name,tables in after.items():
            for table,rows in tables.items():
                if table!='meta':self.assertEqual(rows,[])
        self.assertFalse(self.c.inspect_existing()['recovery_required'])
        self.assertFalse((self.config/'connection.json').exists())
    def test_rejected_adoption_never_stops_an_already_running_owned_child(self):
        ack=self.ack();self.c.adopt_empty(ack);child=self.c._child
        with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
        self.assertIs(self.c._child,child);self.assertIsNone(child.poll())
        self.assertEqual(self.c.status()['phase'],'running-reported')
    def test_ack_flags_exact_types_and_changed_inspection_refuse(self):
        original=self.ack();before=self.data()
        for field,value in [('acknowledge_empty_reopen',1),('acknowledge_no_consent',False),('profile','wrong')]:
            ack=dict(original);ack[field]=value
            with self.subTest(field=field),patch('tools.owned_runtime.subprocess.Popen') as spawn:
                with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
                spawn.assert_not_called()
        ack=dict(original,inspection=dict(original['inspection'],ready_to_start=0))
        with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
        self.assertEqual(before,self.data());self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
    def test_populated_grants_and_provider_outcomes_refuse_without_mutation(self):
        import sqlite3
        for name,sql in [('tasks.sqlite3',"INSERT INTO grants VALUES('g',1,1,'synthetic')"),('simulated-provider.sqlite3',"INSERT INTO effects VALUES('op','hash','receipt')")]:
            db=sqlite3.connect(self.state/name)
            try:db.execute(sql);db.commit()
            finally:db.close()
        ack=self.ack();before=self.data()
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
            spawn.assert_not_called()
        self.assertEqual(before,self.data());self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
    def test_recovery_required_refuses_and_is_not_cleared(self):
        Broker(self.state).quarantine_restore();ack=self.ack();before=self.data()
        with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
        self.assertEqual(before,self.data());self.assertTrue(self.c.inspect_existing()['recovery_required'])
    def test_old_inspection_after_distinct_lock_inode_refuses(self):
        ack=self.ack();lock=self.state/'broker.lock';lock.rename(self.state/'old-lock');lock.write_bytes(b'');lock.chmod(0o600)
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
            spawn.assert_not_called()
    def test_fixed_release_gate_precedes_any_state_access(self):
        with patch('tools.owned_runtime.verified_retained_launcher',side_effect=ValueError()),patch('tools.owned_state.inspect_state') as inspect:
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(dict(profile='owned-empty-state-adoption-v1',inspection={},acknowledge_empty_reopen=True,acknowledge_no_consent=True))
            inspect.assert_not_called()
    def test_broker_lock_held_through_spawn_released_before_signal(self):
        ack=self.ack();spawn=self.c._spawn;finish=self.c._finish_start
        def busy():
            with (self.state/'broker.lock').open('rb') as handle:
                with self.assertRaises(BlockingIOError):fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def held(launcher):busy();return spawn(launcher)
        def released(*args):
            with (self.state/'broker.lock').open('rb') as handle:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(handle,fcntl.LOCK_UN)
            return finish(*args)
        with patch.object(self.c,'_spawn',side_effect=held),patch.object(self.c,'_finish_start',side_effect=released):self.c.adopt_empty(ack)
        self.c.stop()
    def test_spawn_failure_never_fakes_owned_child_reap(self):
        ack=self.ack()
        with patch('tools.owned_runtime.subprocess.Popen',side_effect=OSError('synthetic')):
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
        self.assertEqual(self.c.status()['phase'],'cleanup-uncertain');self.assertEqual(self.c._lease._record['phase'],'active');self.assertIsNone(self.c._child)
        self.c.close()
        ticket=inspect_state(self.state,self.sha);self.assertEqual(ticket['phase'],'active')
        lease=StateLease(self.state,self.sha)
        try:
            with self.assertRaises(RuntimeFault):lease.adopt(ticket)
        finally:lease.close()
    def test_failure_after_actual_spawn_reaps_owned_child_then_cleans(self):
        ack=self.ack();children=[];spawn=self.c._spawn
        def remember(launcher):
            result=spawn(launcher);children.append(result[0]);return result
        with patch.object(self.c,'_spawn',side_effect=remember),patch.object(self.c,'_finish_start',side_effect=ValueError()):
            with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack)
        self.assertEqual(len(children),1);self.assertIsNotNone(children[0].returncode)
        self.assertTrue(children[0].stdout.closed);self.assertTrue(children[0].stdin.closed)
        self.assertEqual(self.c._lease._record['phase'],'clean')
    def test_stop_after_spawn_reaps_actual_waiting_child_without_publishing(self):
        ack=self.ack();entered=threading.Event();release=threading.Event();errors=[];children=[];finish=self.c._finish_start
        def blocked(*args):
            children.append(args[0]);entered.set()
            if not release.wait(2):raise AssertionError('fixture timeout')
            return finish(*args)
        def run():
            try:self.c.adopt_empty(ack)
            except RuntimeFault as error:errors.append(error)
        with patch.object(self.c,'_finish_start',side_effect=blocked):
            worker=threading.Thread(target=run);worker.start()
            try:
                self.assertTrue(entered.wait(2));stop=threading.Thread(target=self.c.stop);stop.start()
                self.assertTrue(self.c._cancel.wait(2));release.set();worker.join(3);stop.join(3)
                self.assertFalse(worker.is_alive());self.assertFalse(stop.is_alive());self.assertEqual(len(errors),1)
            finally:release.set();worker.join(3)
        self.assertEqual(len(children),1);self.assertIsNotNone(children[0].returncode)
        self.assertIsNone(self.c.status()['url']);self.assertEqual(self.c._lease._record['phase'],'clean')
    def test_stop_during_blocked_gate_cancels_before_mutation_or_spawn(self):
        from tools.owned_runtime import verified_retained_launcher
        ack=self.ack();before=self.data();entered=threading.Event();release=threading.Event();errors=[]
        def gate(*args):
            entered.set()
            if not release.wait(2):raise AssertionError('fixture timeout')
            return verified_retained_launcher(*args)
        def run():
            try:self.c.adopt_empty(ack)
            except RuntimeFault as error:errors.append(error)
        with patch('tools.owned_runtime.verified_retained_launcher',side_effect=gate),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            worker=threading.Thread(target=run);worker.start()
            try:
                self.assertTrue(entered.wait(2));stop=threading.Thread(target=self.c.stop);stop.start()
                self.assertTrue(self.c._cancel.wait(2));release.set();worker.join(3);stop.join(3)
                self.assertFalse(worker.is_alive());self.assertFalse(stop.is_alive());self.assertEqual(len(errors),1);spawn.assert_not_called()
            finally:release.set();worker.join(3)
        self.assertEqual(self.data(),before);self.assertEqual(inspect_state(self.state,self.sha)['phase'],'clean')
    def test_cancelled_request_leaves_clean_state_lease_reacquirable(self):
        ack=self.ack();event=threading.Event();event.set();before=self.data()
        with self.assertRaises(RuntimeFault):self.c.adopt_empty(ack,event)
        self.assertEqual(self.data(),before)
        lease=StateLease(self.state,self.sha)
        try:lease.adopt(inspect_state(self.state,self.sha))
        finally:lease.close()

if __name__=='__main__':unittest.main()
