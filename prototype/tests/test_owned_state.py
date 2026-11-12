"""Reserved metadata only; disposable dirs/real advisory locks/owned crash child."""
import hashlib,json,os,select,subprocess,sys,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from tools import owned_state as st
from imperium.runtime import RuntimeFault

SHA='1'*64
class OwnedStateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-owned-state-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.path=self.root/'state'
    def lease(self):
        lease=st.StateLease(self.path,SHA);self.addCleanup(lease.close);return lease
    def fresh(self):
        lease=self.lease();ticket=lease.create();return lease,ticket
    def fail(self,call):
        with self.assertRaises(RuntimeFault) as error:call()
        return str(error.exception)
    def test_inert_constructor_and_existing_unmarked_state_are_not_adopted(self):
        lease=self.lease();self.assertFalse(self.path.exists())
        self.path.mkdir(mode=0o700);private=self.path/'synthetic-user-data';private.write_bytes(b'SYNTHETIC_CANARY')
        opened=[];real=st.os.open
        def opening(name,*args,**kw):opened.append(str(name));return real(name,*args,**kw)
        with patch.object(st.os,'open',side_effect=opening):self.fail(lambda:st.inspect_state(self.path,SHA))
        self.assertNotIn(str(private),opened);self.assertFalse((self.path/st.MARKER).exists());self.assertFalse((self.path/st.LOCK).exists());self.assertEqual(private.read_bytes(),b'SYNTHETIC_CANARY')
        self.assertEqual(self.fail(lease.create),'owned-state-unavailable')
    def test_fresh_review_and_explicit_adoption_reuse_only_exact_metadata(self):
        lease,ticket=self.fresh();self.assertEqual(set(ticket),st.FIELDS|{'marker_sha256'});self.assertEqual(ticket['phase'],'clean');self.assertEqual(ticket['generation'],0)
        for fd in (lease._lock,lease._directory):self.assertGreaterEqual(os.fstat(fd).st_ino,1)
        held=(lease._lock,lease._directory);lease.close()
        for fd in held:
            with self.assertRaises(OSError):os.fstat(fd)
        before={p.name:p.read_bytes() for p in self.path.iterdir()}
        self.assertEqual(st.inspect_state(self.path,SHA),ticket)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.path.iterdir()})
        adopted=self.lease();self.assertEqual(adopted.adopt(ticket),ticket)
    def test_typed_closed_ticket_wrong_release_and_stale_generation_refuse(self):
        lease,ticket=self.fresh();lease.close()
        for bad in [dict(ticket,extra=True),dict(ticket,generation=False),dict(ticket,marker_sha256='0'*64),dict(ticket,state_path=str(self.root/'other'))]:
            with self.subTest(kind=str(bad.get('generation'))):self.fail(lambda:self.lease().adopt(bad))
        with self.assertRaises(RuntimeFault):st.inspect_state(self.path,'2'*64)
        owner=self.lease();owner.adopt(ticket);active=owner.mark_active();self.assertEqual(active['phase'],'active');clean=owner.mark_clean(owned_child_reaped=True);owner.close()
        self.assertEqual(clean['generation'],2);self.assertNotEqual(clean['revision_id'],ticket['revision_id']);self.fail(lambda:self.lease().adopt(ticket));self.assertEqual(self.lease().adopt(clean),clean)
    def test_reentrant_create_or_adopt_does_not_release_current_lease(self):
        lease,ticket=self.fresh();held=(lease._lock,lease._directory)
        self.fail(lease.create);self.fail(lambda:lease.adopt(ticket));self.assertEqual(held,(lease._lock,lease._directory))
        self.fail(lambda:st.inspect_state(self.path,SHA));lease.mark_active();self.fail(lambda:lease.mark_clean(owned_child_reaped=1));self.fail(lambda:lease.mark_clean(owned_child_reaped=False))
    def test_active_marker_survives_close_and_requires_manual_recovery(self):
        lease,ticket=self.fresh();active=lease.mark_active();lease.close()
        self.assertEqual(st.inspect_state(self.path,SHA),active);self.fail(lambda:self.lease().adopt(active))
    def test_lock_exclusion_is_real_cross_process_and_releases_on_close(self):
        lease,ticket=self.fresh();lease.close()
        code="from tools.owned_state import StateLease,inspect_state;import sys;l=StateLease(sys.argv[1],sys.argv[2]);l.adopt(inspect_state(sys.argv[1],sys.argv[2]));print('held',flush=True);sys.stdin.buffer.read();l.close()"
        child=subprocess.Popen([sys.executable,'-c',code,str(self.path),SHA],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([child.stdout],[],[],3)[0]);self.assertEqual(child.stdout.readline(),b'held\n');self.fail(lambda:st.inspect_state(self.path,SHA))
            child.stdin.close();self.assertEqual(child.wait(timeout=3),0);self.assertEqual(st.inspect_state(self.path,SHA),ticket)
        finally:
            if child.poll() is None:child.kill();child.wait(timeout=3)
            for stream in (child.stdin,child.stdout,child.stderr):stream.close()
    def test_sigkill_after_active_does_not_turn_lock_release_into_clean_proof(self):
        lease,ticket=self.fresh();lease.close()
        code="from tools.owned_state import StateLease,inspect_state;import sys;l=StateLease(sys.argv[1],sys.argv[2]);l.adopt(inspect_state(sys.argv[1],sys.argv[2]));l.mark_active();print('active',flush=True);sys.stdin.buffer.read()"
        child=subprocess.Popen([sys.executable,'-c',code,str(self.path),SHA],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([child.stdout],[],[],3)[0]);self.assertEqual(child.stdout.readline(),b'active\n');child.kill();self.assertEqual(child.wait(timeout=3),-9)
            dirty=st.inspect_state(self.path,SHA);self.assertEqual(dirty['phase'],'active');self.fail(lambda:self.lease().adopt(dirty))
        finally:
            if child.poll() is None:child.kill();child.wait(timeout=3)
            for stream in (child.stdin,child.stdout,child.stderr):stream.close()
    def test_marker_fifo_symlink_hardlink_duplicate_key_and_modes_refuse(self):
        lease,ticket=self.fresh();lease.close();marker=self.path/st.MARKER;raw=marker.read_bytes();marker.unlink()
        os.mkfifo(str(marker),0o600);self.fail(lambda:st.inspect_state(self.path,SHA));marker.unlink()
        target=self.root/'metadata';target.write_bytes(raw);target.chmod(0o600);marker.symlink_to(target);self.fail(lambda:st.inspect_state(self.path,SHA));marker.unlink()
        os.link(str(target),str(marker));self.fail(lambda:st.inspect_state(self.path,SHA));marker.unlink()
        for poison in [b'{"profile":"a","profile":"b"}',raw+b'x'*8193,raw]:
            marker.write_bytes(poison);marker.chmod(0o644 if poison==raw else 0o600);self.fail(lambda:st.inspect_state(self.path,SHA));marker.unlink()
    def test_symlink_directory_and_replaced_directory_refuse(self):
        lease,ticket=self.fresh();renamed=self.root/'old';self.path.rename(renamed);self.path.mkdir(mode=0o700)
        self.assertEqual(self.fail(lease.mark_active),'owned-state-outcome-unknown');lease.close();self.path.rmdir();self.path.symlink_to(renamed,target_is_directory=True);self.fail(lambda:st.inspect_state(self.path,SHA))
    def test_marker_or_lock_substitution_poison_current_owner(self):
        lease,ticket=self.fresh();marker=self.path/st.MARKER;record=json.loads(marker.read_bytes());record['revision_id']=str(uuid.uuid4());marker.write_text(json.dumps(record))
        self.assertEqual(self.fail(lease.mark_active),'owned-state-outcome-unknown');self.fail(lease.mark_active);lease.close()
        other=self.lease();other.adopt(st.inspect_state(self.path,SHA));lock=self.path/st.LOCK;lock.unlink();lock.touch(mode=0o600)
        self.assertEqual(self.fail(other.mark_active),'owned-state-outcome-unknown')
    def test_sync_failure_is_unknown_sticky_and_not_automatically_retried(self):
        lease,ticket=self.fresh()
        with patch.object(st,'_sync',side_effect=OSError('SYNTHETIC_PRIVATE_CANARY')) as sync:
            self.assertEqual(self.fail(lease.mark_active),'owned-state-outcome-unknown');self.assertEqual(sync.call_count,1)
        with patch.object(st,'_sync') as sync:self.fail(lease.mark_active);sync.assert_not_called()
        lease.close();self.assertEqual(st.inspect_state(self.path,SHA),ticket)
    def test_replace_after_success_error_is_unknown_and_active_stays_unadoptable(self):
        lease,ticket=self.fresh();real=st.os.replace
        def replaced(*args,**kwargs):real(*args,**kwargs);raise OSError('synthetic postreplace error')
        with patch.object(st.os,'replace',side_effect=replaced):self.assertEqual(self.fail(lease.mark_active),'owned-state-outcome-unknown')
        lease.close();dirty=st.inspect_state(self.path,SHA);self.assertEqual(dirty['phase'],'active');self.fail(lambda:self.lease().adopt(dirty))
    def test_mkdir_after_success_error_is_unknown_without_claiming_no_mutation(self):
        lease=self.lease();real=Path.mkdir
        def made(path,*args,**kwargs):real(path,*args,**kwargs);raise OSError('synthetic postmkdir error')
        with patch.object(Path,'mkdir',new=made):self.assertEqual(self.fail(lease.create),'owned-state-outcome-unknown')
        self.assertTrue(self.path.exists());self.assertFalse((self.path/st.MARKER).exists())
    def test_close_error_does_not_blindly_retry_potentially_reused_descriptor(self):
        lease,ticket=self.fresh();real=st.os.close;calls=[]
        def closed(fd):calls.append(fd);real(fd);raise OSError('synthetic postclose error')
        with patch.object(st.os,'close',side_effect=closed):self.assertEqual(self.fail(lease.close),'owned-state-outcome-unknown')
        self.assertEqual(len(calls),2)
        with patch.object(st.os,'close') as close:lease.close();close.assert_not_called()
        self.fail(lambda:lease.adopt(ticket))

    def test_explicit_context_closes_on_interrupt_but_preserves_active_journal(self):
        lease=self.lease();held=[]
        with self.assertRaises(KeyboardInterrupt):
            with lease:
                lease.create();lease.mark_active();held.extend([lease._lock,lease._directory]);raise KeyboardInterrupt()
        for fd in held:
            with self.assertRaises(OSError):os.fstat(fd)
        dirty=st.inspect_state(self.path,SHA);self.assertEqual(dirty['phase'],'active');self.fail(lambda:self.lease().adopt(dirty))
    def test_inspection_interrupt_still_releases_its_reserved_descriptors(self):
        lease,ticket=self.fresh();lease.close();held=[];real=st.StateLease._acquire
        def acquired(owner,*args,**kwargs):
            real(owner,*args,**kwargs);held.extend([owner._lock,owner._directory])
        with patch.object(st.StateLease,'_acquire',new=acquired),patch.object(st.StateLease,'_read',side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):st.inspect_state(self.path,SHA)
        for fd in held:
            with self.assertRaises(OSError):os.fstat(fd)
        self.assertEqual(st.inspect_state(self.path,SHA),ticket)

if __name__=='__main__':unittest.main()
