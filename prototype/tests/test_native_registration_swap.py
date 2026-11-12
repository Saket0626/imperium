"""Disposable registry directories only; no actual Chrome registration access."""
import fcntl,hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools import native_registration_swap as swap

class RegistrationSwapTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-registry-fixture-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.registry=self.root/'registry';self.registry.mkdir(mode=0o700)
        self.path=self.registry/swap.NAME;self.backup=self.root/'backup'
        def manifest(letter):
            return (json.dumps(dict(name='com.imperium.companion',description='Synthetic only',path='/synthetic/'+letter+'/native-host',type='stdio',allowed_origins=['chrome-extension://'+letter*32+'/']),indent=2)+'\n').encode()
        self.old=manifest('a');self.new=manifest('b');self.write(self.old)
        self.oldhash=hashlib.sha256(self.old).hexdigest();self.newhash=hashlib.sha256(self.new).hexdigest()
    def write(self,data):self.path.write_bytes(data);self.path.chmod(0o600)
    def activate(self):return swap.activate(self.path,self.old,self.new,self.backup)
    def restore(self):return swap.rollback(self.path,self.backup,self.oldhash,self.newhash)
    def test_roundtrip_private_exact_backups(self):
        self.assertEqual(self.activate()['status'],'registration-replaced');self.assertEqual(self.path.read_bytes(),self.new)
        self.assertEqual((self.backup/'original.json').read_bytes(),self.old)
        self.assertEqual((self.backup/'replacement.json').read_bytes(),self.new)
        self.assertEqual(self.backup.stat().st_mode&0o777,0o700)
        for p in [self.path,*self.backup.iterdir()]:self.assertEqual(p.stat().st_mode&0o777,0o600)
        self.assertEqual(self.restore()['status'],'registration-restored');self.assertEqual(self.path.read_bytes(),self.old)
        self.assertEqual({p.name for p in self.registry.iterdir()},{swap.NAME})
        with self.assertRaises(swap.SwapRefused):self.restore()
    def test_missing_unrelated_current(self):
        for data in [None,self.new,self.old+b' ']:
            with self.subTest(data=data):
                self.path.unlink()
                if data is not None:self.write(data)
                with self.assertRaises(swap.SwapRefused):self.activate()
                self.assertFalse(self.backup.exists());self.assertEqual(self.path.read_bytes() if self.path.exists() else None,data)
                if not self.path.exists():self.write(self.old)
    def test_special_files_and_permissions(self):
        target=self.root/'target';target.write_bytes(self.old);target.chmod(0o600)
        for kind in ['symlink','fifo','hardlink','public']:
            with self.subTest(kind=kind):
                self.path.unlink()
                if kind=='symlink':self.path.symlink_to(target)
                elif kind=='fifo':os.mkfifo(self.path,0o600)
                elif kind=='hardlink':os.link(target,self.path)
                else:self.write(self.old);self.path.chmod(0o644)
                with self.assertRaises(swap.SwapRefused):self.activate()
                self.assertFalse(self.backup.exists())
        self.assertEqual(target.read_bytes(),self.old)
    def test_closed_manifest_refusals(self):
        bad=[b'{}',self.new.replace(b'"stdio"',b'"socket"'),self.new.replace(b'"path":',b'"token":"canary","path":'),self.new.replace(b'"name":',b'"name":"duplicate","name":'),self.new.replace(b'/synthetic/',b'/synthetic/../'),self.new.replace(b'b'*32,b'z'*32),b' '*8193,self.old,'not bytes']
        for data in bad:
            with self.subTest(data=data):
                with self.assertRaises(swap.SwapRefused) as caught:swap.activate(self.path,self.old,data,self.backup)
                self.assertEqual(str(caught.exception),'registration-swap-not-attempted');self.assertIsNone(caught.exception.__context__)
                self.assertEqual(self.path.read_bytes(),self.old);self.assertFalse(self.backup.exists())
    def test_existing_backup_preserved(self):
        self.backup.mkdir();canary=self.backup/'original.json';canary.write_bytes(b'prior backup')
        with self.assertRaises(swap.SwapRefused):self.activate()
        self.assertEqual(canary.read_bytes(),b'prior backup');self.assertEqual(self.path.read_bytes(),self.old)
    def test_symlink_registry_and_nested_backup_refused(self):
        alias=self.root/'alias';alias.symlink_to(self.registry,target_is_directory=True)
        for path,backup in [(alias/swap.NAME,self.backup),(self.path,self.registry/'backup'),(self.path,self.root/'missing'/'backup')]:
            with self.subTest(path=path,backup=backup):
                with self.assertRaises(swap.SwapRefused):swap.activate(path,self.old,self.new,backup)
                self.assertEqual(self.path.read_bytes(),self.old)
    def test_cooperating_directory_lock(self):
        fd=os.open(str(self.registry),os.O_RDONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(swap.SwapRefused):self.activate()
            self.assertFalse(self.backup.exists())
        finally:os.close(fd)
    def test_intervening_unrelated_change_preserved(self):
        original=swap._write
        def interleave(fd,name,data):
            original(fd,name,data)
            if name.startswith('.imperium-swap-'):self.write(b'Unrelated current registration')
        with patch.object(swap,'_write',interleave):
            with self.assertRaises(swap.SwapRefused):self.activate()
        self.assertEqual(self.path.read_bytes(),b'Unrelated current registration')
        self.assertEqual((self.backup/'original.json').read_bytes(),self.old)
        self.assertEqual({p.name for p in self.registry.iterdir()},{swap.NAME})
    def test_same_bytes_changed_inode_refused(self):
        original=swap._write
        def interleave(fd,name,data):
            original(fd,name,data)
            if name.startswith('.imperium-swap-'):self.path.unlink();self.write(self.old)
        with patch.object(swap,'_write',interleave):
            with self.assertRaises(swap.SwapRefused):self.activate()
        self.assertEqual(self.path.read_bytes(),self.old)
    def test_partial_backup_failure_never_publishes(self):
        original=swap._write
        def fail(fd,name,data):
            if name=='replacement.json':raise OSError('private canary')
            original(fd,name,data)
        with patch.object(swap,'_write',fail):
            with self.assertRaises(swap.SwapRefused) as caught:self.activate()
        self.assertIsNone(caught.exception.__context__);self.assertEqual(self.path.read_bytes(),self.old)
        self.assertEqual((self.backup/'original.json').read_bytes(),self.old)
        with self.assertRaises(swap.SwapRefused):self.activate()
    def test_postcommit_unknown_then_guarded_restore(self):
        original=os.replace
        def committed_error(*args,**kwargs):original(*args,**kwargs);raise OSError('postcommit synthetic')
        with patch.object(swap.os,'replace',committed_error):
            with self.assertRaisesRegex(swap.SwapRefused,'^registration-swap-outcome-unknown$'):self.activate()
        self.assertEqual(self.path.read_bytes(),self.new);self.assertEqual(self.restore()['status'],'registration-restored')
    def test_restore_external_pins_and_backup_tamper(self):
        self.activate()
        for old,new in [('0'*64,self.newhash),(self.oldhash,'0'*64),('bad',self.newhash)]:
            with self.assertRaises(swap.SwapRefused):swap.rollback(self.path,self.backup,old,new)
            self.assertEqual(self.path.read_bytes(),self.new)
        (self.backup/'original.json').write_bytes(self.old+b' ')
        with self.assertRaises(swap.SwapRefused):self.restore()
        self.assertEqual(self.path.read_bytes(),self.new)
    def test_restore_preserves_later_registration(self):
        self.activate();self.write(self.new+b' ')
        with self.assertRaises(swap.SwapRefused):self.restore()
        self.assertEqual(self.path.read_bytes(),self.new+b' ')

    def test_backup_parent_barriers_precede_replace(self):
        synced=[];real_sync=swap._sync;real_replace=os.replace
        parent=self.backup.parent.stat();key=(parent.st_dev,parent.st_ino)
        def sync(fd):
            info=os.fstat(fd);synced.append((info.st_dev,info.st_ino));real_sync(fd)
        def replace(*args,**kwargs):
            self.assertGreaterEqual(synced.count(key),2)
            self.assertTrue((self.backup/'original.json').exists())
            self.assertTrue((self.backup/'replacement.json').exists())
            return real_replace(*args,**kwargs)
        with patch.object(swap,'_sync',sync),patch.object(swap.os,'replace',replace):self.activate()
        self.assertEqual(self.path.read_bytes(),self.new)
    def test_backup_parent_sync_failure_never_attempts_replace(self):
        real_sync=swap._sync;parent=self.backup.parent.stat();key=(parent.st_dev,parent.st_ino)
        def fail(fd):
            info=os.fstat(fd)
            if (info.st_dev,info.st_ino)==key:raise OSError('synthetic barrier failure')
            real_sync(fd)
        with patch.object(swap,'_sync',fail),patch.object(swap.os,'replace') as replace:
            with self.assertRaisesRegex(swap.SwapRefused,'^registration-swap-not-attempted$'):self.activate()
            replace.assert_not_called()
        self.assertEqual(self.path.read_bytes(),self.old)
    def test_darwin_fullsync_failure_is_closed_no_fallback(self):
        with patch.object(swap.sys,'platform','darwin'),patch.object(swap.fcntl,'fcntl',side_effect=OSError('synthetic fullsync failure')),patch.object(swap.os,'replace') as replace:
            with self.assertRaisesRegex(swap.SwapRefused,'^registration-swap-not-attempted$'):self.activate()
            replace.assert_not_called()
        self.assertEqual(self.path.read_bytes(),self.old)
    def test_rollback_postreplace_sync_failure_is_unknown(self):
        self.activate();real_sync=swap._sync;registry=self.registry.stat();key=(registry.st_dev,registry.st_ino)
        def fail(fd):
            info=os.fstat(fd)
            if (info.st_dev,info.st_ino)==key:raise OSError('synthetic postreplace barrier')
            real_sync(fd)
        with patch.object(swap,'_sync',fail):
            with self.assertRaisesRegex(swap.SwapRefused,'^registration-rollback-outcome-unknown$'):self.restore()
        self.assertEqual(self.path.read_bytes(),self.old)

if __name__=='__main__':unittest.main()
