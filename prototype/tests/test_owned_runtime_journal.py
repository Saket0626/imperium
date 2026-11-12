"""Fresh disposable journal/runtime integration; no retained state adoption."""
import json,subprocess,threading,time,unittest
from unittest.mock import patch
from tools.owned_state import MARKER,StateLease,inspect_state
from imperium.runtime import RuntimeFault
from tests.test_owned_runtime import RuntimeTests as _Fixtures

class FreshJournalTests(unittest.TestCase):
    setUp=_Fixtures.setUp
    fake=_Fixtures.fake
    controller=_Fixtures.controller
    def prepare(self):
        digest=self.fake("import time;print('http://127.0.0.1:12345/',flush=True);time.sleep(30)")
        return digest,self.controller(digest)
    def record(self):return json.loads((self.state/MARKER).read_text())
    def test_active_before_spawn_held_until_close_and_clean_only_after_reap(self):
        digest,c=self.prepare();real=subprocess.Popen;seen=[]
        def spawn(*args,**kw):
            seen.append(self.record()['phase'])
            with self.assertRaises(RuntimeFault):inspect_state(self.state,digest)
            return real(*args,**kw)
        with patch('tools.owned_runtime.subprocess.Popen',side_effect=spawn):c.start()
        child=c._child;self.assertEqual(seen,['active']);self.assertEqual(self.record()['phase'],'active')
        c.stop();self.assertIsNotNone(child.returncode);self.assertEqual(self.record()['phase'],'clean')
        with self.assertRaises(RuntimeFault):inspect_state(self.state,digest)
        c.start();self.assertEqual(self.record()['phase'],'active');c.close()
        self.assertEqual(inspect_state(self.state,digest)['phase'],'clean')
    def test_failed_popen_leaves_active_and_never_claims_reaped(self):
        digest,c=self.prepare()
        with patch('tools.owned_runtime.subprocess.Popen',side_effect=OSError('synthetic')):
            with self.assertRaises(RuntimeFault):c.start()
        self.assertEqual(self.record()['phase'],'active')
        self.assertEqual(c.status()['phase'],'cleanup-uncertain')
        with self.assertRaises(RuntimeFault):c.start()
        c.close();self.assertEqual(inspect_state(self.state,digest)['phase'],'active')
    def test_active_transition_interrupt_refuses_spawn_and_poison_is_sticky(self):
        digest,c=self.prepare();real=StateLease.mark_active
        def interrupt(lease):real(lease);raise KeyboardInterrupt()
        with patch.object(StateLease,'mark_active',side_effect=interrupt,autospec=True),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(KeyboardInterrupt):c.start()
            spawn.assert_not_called()
        with self.assertRaises(RuntimeFault):c.start()
        with self.assertRaises(RuntimeFault):inspect_state(self.state,digest)
        c.close();self.assertEqual(inspect_state(self.state,digest)['phase'],'active')
    def test_cleanup_uncertainty_keeps_active_until_actual_recovery_reap(self):
        digest,c=self.prepare();c.start();child=c._child
        with patch.object(child,'terminate',side_effect=OSError('synthetic')):
            with self.assertRaises(RuntimeFault):c.stop()
        self.assertEqual(self.record()['phase'],'active')
        with self.assertRaises(RuntimeFault):inspect_state(self.state,digest)
        c.stop();self.assertIsNotNone(child.returncode);self.assertEqual(self.record()['phase'],'clean')
        with self.assertRaises(RuntimeFault):c.start()
        c.close();self.assertEqual(inspect_state(self.state,digest)['phase'],'clean')

    def test_closed_fresh_state_is_not_implicitly_adopted_by_new_runtime(self):
        digest,c=self.prepare();c.start();c.close();before=(self.state/MARKER).read_bytes()
        other=self.controller(digest)
        with self.assertRaises(RuntimeFault):other.start()
        self.assertEqual((self.state/MARKER).read_bytes(),before)
    def test_clean_transition_interrupt_preserves_owned_reap_and_closes_lease(self):
        digest,c=self.prepare();c.start();child=c._child;real=StateLease.mark_clean
        def interrupt(lease,**kw):real(lease,**kw);raise KeyboardInterrupt()
        with patch.object(StateLease,'mark_clean',side_effect=interrupt,autospec=True):
            with self.assertRaises(KeyboardInterrupt):c.stop()
        self.assertIsNotNone(child.returncode)
        with self.assertRaises(RuntimeFault):c.start()
        c.close();self.assertEqual(inspect_state(self.state,digest)['phase'],'clean')

    def test_explicit_close_interrupt_detaches_lease_and_never_retries_it(self):
        digest,c=self.prepare();c.start();real=StateLease.close;calls=[]
        def interrupt(lease):calls.append(lease);real(lease);raise KeyboardInterrupt()
        with patch.object(StateLease,'close',side_effect=interrupt,autospec=True):
            with self.assertRaises(KeyboardInterrupt):c.close()
            c.close();self.assertEqual(len(calls),1)
        self.assertTrue(c.status()['closed']);self.assertEqual(c.status()['phase'],'cleanup-uncertain')
        self.assertEqual(inspect_state(self.state,digest)['phase'],'clean')

    def test_stop_during_active_transition_refuses_spawn_and_leaves_active(self):
        digest,c=self.prepare();entered=threading.Event();release=threading.Event();errors=[];real=StateLease.mark_active
        def delayed(lease):
            result=real(lease);entered.set();release.wait(3);return result
        def run():
            try:c.start()
            except RuntimeFault as error:errors.append(str(error))
        with patch.object(StateLease,'mark_active',side_effect=delayed,autospec=True),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            worker=threading.Thread(target=run);worker.start();self.assertTrue(entered.wait(2))
            stopper=threading.Thread(target=c.stop);stopper.start()
            try:
                limit=time.monotonic()+2
                while not c._cancel.is_set() and time.monotonic()<limit:time.sleep(.01)
                self.assertTrue(c._cancel.is_set())
            finally:release.set();worker.join(3);stopper.join(3)
            self.assertFalse(worker.is_alive());self.assertFalse(stopper.is_alive());spawn.assert_not_called()
        self.assertEqual(errors,['owned-runtime-start-unavailable']);c.close()
        self.assertEqual(inspect_state(self.state,digest)['phase'],'active')

del _Fixtures
