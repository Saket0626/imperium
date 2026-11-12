"""Interrupted metadata operations must release incomplete ownership or poison writes."""
import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools import owned_state as st
from imperium.runtime import RuntimeFault

SHA='1'*64
class InterruptTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-state-interrupt-');self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name).resolve()/'state'
    def lease(self):
        owner=st.StateLease(self.path,SHA);self.addCleanup(owner.close);return owner
    def assert_closed(self,owner,held):
        self.assertIsNone(owner._directory);self.assertIsNone(owner._lock)
        for fd in held:
            with self.assertRaises(OSError):os.fstat(fd)
    def test_interrupted_adoption_releases_lock_without_success_or_explicit_close(self):
        original=self.lease();ticket=original.create();original.close();owner=self.lease();held=[];real=owner._acquire
        def acquire():real();held.extend([owner._lock,owner._directory])
        with patch.object(owner,'_acquire',side_effect=acquire),patch.object(owner,'_read',side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):owner.adopt(ticket)
        self.assert_closed(owner,held)
        self.assertEqual(st.inspect_state(self.path,SHA),ticket)
    def test_interrupt_after_creation_commit_releases_lock_and_poison_prevents_reuse(self):
        owner=self.lease();real=owner._write;held=[]
        def write(*args,**kwargs):
            real(*args,**kwargs);held.extend([owner._lock,owner._directory]);raise KeyboardInterrupt()
        with patch.object(owner,'_write',side_effect=write):
            with self.assertRaises(KeyboardInterrupt):owner.create()
        self.assert_closed(owner,held);self.assertTrue(owner._poisoned)
        ticket=st.inspect_state(self.path,SHA);self.assertEqual(ticket['phase'],'clean')
        with self.assertRaises(RuntimeFault):owner.adopt(ticket)
    def test_interrupt_after_replace_is_sticky_and_does_not_retry_or_claim_clean(self):
        owner=self.lease();owner.create();real=st.os.replace
        def replaced(*args,**kwargs):real(*args,**kwargs);raise KeyboardInterrupt()
        with patch.object(st.os,'replace',side_effect=replaced):
            with self.assertRaises(KeyboardInterrupt):owner.mark_active()
        self.assertTrue(owner._poisoned)
        with patch.object(owner,'_write') as write:
            with self.assertRaises(RuntimeFault):owner.mark_active()
            write.assert_not_called()
        # The successful owner keeps its lease until explicit close; no process is implied.
        self.assertIsNotNone(owner._lock);owner.close()
        dirty=st.inspect_state(self.path,SHA);self.assertEqual(dirty['phase'],'active')
        with self.assertRaises(RuntimeFault):self.lease().adopt(dirty)
    def test_system_exit_during_adoption_also_releases_incomplete_ownership(self):
        original=self.lease();ticket=original.create();original.close();owner=self.lease()
        with patch.object(owner,'_read',side_effect=SystemExit(7)):
            with self.assertRaises(SystemExit) as caught:owner.adopt(ticket)
        self.assertEqual(caught.exception.code,7);self.assertIsNone(owner._lock);self.assertIsNone(owner._directory)
        self.assertEqual(st.inspect_state(self.path,SHA),ticket)
    def test_postclose_interrupt_still_attempts_other_owned_descriptor_once(self):
        owner=self.lease();ticket=owner.create();held=(owner._lock,owner._directory);calls=[];real=st.os.close
        def close(fd):
            calls.append(fd);real(fd)
            if len(calls)==1:raise KeyboardInterrupt()
        # Ensure a failing pre-fix test also closes the otherwise leaked disposable fd.
        def finish():
            if held[1] not in calls:real(held[1])
        self.addCleanup(finish)
        with patch.object(st.os,'close',side_effect=close):
            with self.assertRaises(KeyboardInterrupt):owner.close()
        self.assertEqual(calls,list(held));self.assertTrue(owner._poisoned);self.assert_closed(owner,held)
        with patch.object(st.os,'close') as close:owner.close();close.assert_not_called()
        with self.assertRaises(RuntimeFault):owner.adopt(ticket)

if __name__=='__main__':unittest.main()
