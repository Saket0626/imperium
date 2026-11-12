"""Peer probes for the private config publisher and paired-application lifecycle.

Disposable resolved temp directories; competing publishers in trusted local
subprocesses. No Chrome, registration, HTTP serving, network or account. The
flock orders cooperating publishers only; nothing here claims same-user containment.
"""
import glob
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from imperium import native_web
from imperium.native_bridge_host import load_configuration
from imperium.native_bridge_service import NativeService as REAL_SERVICE
from imperium.native_configuration import PublishedConfiguration
from imperium.runtime import RuntimeFault

ROOT = Path(__file__).resolve().parents[1]
CONFIG = {'socket': '/private/tmp/peer-synthetic.sock', 'token': 'd' * 64, 'origin': 'chrome-extension://' + 'b' * 32 + '/'}
HOLDER = ('import sys; sys.path.insert(0, sys.argv[1]); '
          'from imperium.native_configuration import PublishedConfiguration; '
          'p = PublishedConfiguration(sys.argv[2]); p.publish({"socket": "/private/tmp/holder.sock", '
          '"token": "e" * 64, "origin": "chrome-extension://" + "c" * 32 + "/"}); '
          'print("held", flush=True); sys.stdin.read()')


class PeerBase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='imperium-config-peer-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(os.path.realpath(temporary.name))
        self.directory = self.root / 'private'

    def publisher(self, directory=None):
        publisher = PublishedConfiguration(str(directory or self.directory))
        self.addCleanup(publisher.close)
        return publisher

    def mode(self, path):
        info = os.lstat(path)
        return stat.S_IMODE(info.st_mode), info.st_nlink

    def temps(self):
        return glob.glob(str(self.directory / '.connection-*'))


class PrivateFilesTests(PeerBase):
    def test_created_directory_lock_and_config_are_private_single_link(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        self.assertEqual(self.mode(self.directory)[0], 0o700)
        self.assertEqual(self.mode(self.directory / 'publisher.lock'), (0o600, 1))
        self.assertEqual(self.mode(publisher.path), (0o600, 1))
        self.assertEqual(Path(publisher.path).read_bytes(), json.dumps(CONFIG, separators=(',', ':')).encode())
        self.assertEqual(load_configuration(publisher.path, CONFIG['origin']), CONFIG)
        self.assertEqual(self.temps(), [])

    def test_umask_does_not_weaken_or_break_modes(self):
        for umask in ('0o022', '0o077', '0o002'):
            directory = self.root / ('u' + umask[-3:])
            code = ('import os, sys; os.umask(%s); sys.path.insert(0, sys.argv[1]); '
                    'from imperium.native_configuration import PublishedConfiguration; '
                    'p = PublishedConfiguration(sys.argv[2]); p.publish(%r); print(oct(os.stat(p.path).st_mode & 0o777), '
                    'oct(os.stat(sys.argv[2]).st_mode & 0o777)); p.close()' % (umask, CONFIG))
            out = subprocess.run(['/usr/bin/python3', '-I', '-c', code, str(ROOT), str(directory)],
                                 capture_output=True, text=True, timeout=20, env={'PATH': '/usr/bin:/bin'})
            self.assertEqual((out.returncode, out.stderr), (0, ''), umask)
            self.assertEqual(out.stdout.split(), ['0o600', '0o700'], umask)

    def test_existing_directory_with_wrong_mode_is_refused_before_lock(self):
        for mode in (0o755, 0o750, 0o711, 0o500):
            directory = self.root / ('m%o' % mode)
            directory.mkdir()
            directory.chmod(mode)
            with self.assertRaises(Exception):
                PublishedConfiguration(str(directory))
            directory.chmod(0o700)
            self.assertFalse((directory / 'publisher.lock').exists(), oct(mode))

    def test_relative_dotdot_root_and_missing_parent_refused(self):
        for path in ('relative/dir', str(self.root) + '/../x', '/', str(self.root / 'missing' / 'child')):
            with self.assertRaises(Exception):
                PublishedConfiguration(path)
        self.assertFalse((self.root / 'missing').exists())


class SymlinkTests(PeerBase):
    def test_symlinked_final_ancestor_and_unresolved_temp_paths_are_refused(self):
        real = self.root / 'real'
        real.mkdir(mode=0o700)
        (self.root / 'final-link').symlink_to(real, target_is_directory=True)
        parent = self.root / 'parent'
        parent.mkdir(mode=0o700)
        (self.root / 'ancestor-link').symlink_to(parent, target_is_directory=True)
        cases = [self.root / 'final-link', self.root / 'ancestor-link' / 'child']
        unresolved = tempfile.mkdtemp(prefix='imperium-config-unresolved-')
        self.addCleanup(os.rmdir, unresolved)
        if os.path.realpath(unresolved) != unresolved:
            cases.append(Path(unresolved) / 'child')
        for path in cases:
            with self.assertRaises(Exception):
                PublishedConfiguration(str(path))
        self.assertEqual(os.listdir(real), [])
        self.assertEqual(os.listdir(parent), [])

    def test_lockfile_symlink_hardlink_mode_and_fifo_refused(self):
        self.directory.mkdir(mode=0o700)
        lock = self.directory / 'publisher.lock'
        target = self.root / 'elsewhere'
        target.write_bytes(b'')
        target.chmod(0o600)
        variants = [lambda: lock.symlink_to(target), lambda: os.link(target, lock),
                    lambda: (lock.write_bytes(b''), lock.chmod(0o644)), lambda: os.mkfifo(lock, 0o600)]
        for make in variants:
            make()
            started = time.monotonic()
            with self.assertRaises(Exception):
                PublishedConfiguration(str(self.directory))
            self.assertLess(time.monotonic() - started, 2)
            lock.unlink()
        self.assertEqual(target.read_bytes(), b'')

    def test_existing_config_symlink_hardlink_mode_or_directory_refuses_publish(self):
        publisher = self.publisher()
        config = Path(publisher.path)
        outside = self.root / 'outside.json'
        outside.write_bytes(b'{}')
        outside.chmod(0o600)
        for make in (lambda: config.symlink_to(outside), lambda: os.link(outside, config),
                     lambda: (config.write_bytes(b'{}'), config.chmod(0o644)), lambda: config.mkdir(0o700)):
            make()
            with self.assertRaises(RuntimeFault):
                publisher.publish(CONFIG)
            self.assertEqual(outside.read_bytes(), b'{}')
            config.rmdir() if config.is_dir() and not config.is_symlink() else config.unlink()
        self.assertEqual(self.temps(), [])


class ContentAndAtomicityTests(PeerBase):
    def test_closed_bounded_schema_never_touches_existing_config(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        before = Path(publisher.path).read_bytes()
        bad = [dict(CONFIG, extra='x'), {'socket': CONFIG['socket'], 'token': CONFIG['token']},
               dict(CONFIG, token='D' * 64), dict(CONFIG, token='d' * 63), dict(CONFIG, token=1),
               dict(CONFIG, origin=CONFIG['origin'][:-1]), dict(CONFIG, origin='chrome-extension://' + 'q' * 32 + '/'),
               dict(CONFIG, socket='relative.sock'), dict(CONFIG, socket='/tmp/a\x00b'),
               dict(CONFIG, socket='/' + 'x' * 4096), [CONFIG], None]
        for config in bad:
            with self.assertRaises(RuntimeFault):
                publisher.publish(config)
        self.assertEqual(Path(publisher.path).read_bytes(), before)
        self.assertEqual(self.temps(), [])

    def test_injected_failures_leave_previous_config_and_no_temp(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        before = Path(publisher.path).read_bytes()
        replacement = dict(CONFIG, token='f' * 64)
        for target, error in (('os.write', OSError('w')), ('os.fsync', OSError('s')), ('os.replace', OSError('r'))):
            with mock.patch(target, side_effect=error):
                with self.assertRaises(OSError):
                    publisher.publish(replacement)
            self.assertEqual(Path(publisher.path).read_bytes(), before, target)
            self.assertEqual(self.temps(), [], target)
        with mock.patch('os.write', return_value=0):
            with self.assertRaises(RuntimeFault):
                publisher.publish(replacement)
        self.assertEqual(Path(publisher.path).read_bytes(), before)
        self.assertEqual(self.temps(), [])

    def test_file_and_directory_are_fsynced_before_success(self):
        publisher = self.publisher()
        calls = []
        real = os.fsync
        with mock.patch('os.fsync', side_effect=lambda fd: (calls.append(stat.S_ISDIR(os.fstat(fd).st_mode)), real(fd))):
            publisher.publish(CONFIG)
        self.assertEqual(calls, [False, True])


class LockAndCleanupTests(PeerBase):
    def holder(self):
        process = subprocess.Popen(['/usr/bin/python3', '-I', '-c', HOLDER, str(ROOT), str(self.directory)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env={'PATH': '/usr/bin:/bin'})
        self.addCleanup(lambda: (process.poll() is None and process.kill(), process.wait(5),
                                 [s.close() for s in (process.stdin, process.stdout, process.stderr)]))
        self.assertEqual(process.stdout.readline(), b'held\n')
        return process

    def test_single_publisher_in_process_and_release_on_close(self):
        first = self.publisher()
        with self.assertRaises(Exception):
            PublishedConfiguration(str(self.directory))
        first.close()
        second = self.publisher()
        second.publish(CONFIG)
        self.assertEqual(load_configuration(second.path, CONFIG['origin']), CONFIG)

    def test_competing_subprocess_publisher_and_kill_release(self):
        process = self.holder()
        with self.assertRaises(Exception):
            PublishedConfiguration(str(self.directory))
        stale = json.loads(Path(self.directory / 'connection.json').read_text())
        self.assertEqual(stale['token'], 'e' * 64)
        process.send_signal(signal.SIGKILL)
        process.wait(5)
        successor = self.publisher()                      # kernel released the flock
        self.assertEqual(json.loads(Path(successor.path).read_text())['token'], 'e' * 64)  # stale left until replaced
        successor.publish(CONFIG)
        successor.close()
        self.assertFalse(Path(successor.path).exists())
        self.assertTrue((self.directory / 'publisher.lock').exists())   # lockfile is never unlinked

    def test_cleanup_is_inode_scoped(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        foreign = self.directory / 'foreign'
        foreign.write_bytes(b'{"foreign":true}')
        foreign.chmod(0o600)
        os.replace(foreign, publisher.path)
        publisher.close()
        self.assertEqual(Path(publisher.path).read_bytes(), b'{"foreign":true}')
        Path(publisher.path).unlink()
        other = self.publisher()
        other.publish(CONFIG)
        Path(other.path).unlink()
        other.close()                                     # already gone: no error

    def test_close_is_idempotent_and_publish_after_close_refused(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        publisher.close()
        publisher.close()
        with self.assertRaises(RuntimeFault) as caught:
            publisher.publish(CONFIG)
        self.assertEqual(str(caught.exception), 'native-publish-closed')

    def test_restart_reuses_path_with_new_content(self):
        first = self.publisher()
        first.publish(CONFIG)
        path = first.path
        first.close()
        second = self.publisher()
        second.publish(dict(CONFIG, token='a' * 64))
        self.assertEqual(second.path, path)
        self.assertEqual(json.loads(Path(path).read_text())['token'], 'a' * 64)


class FakeServer:
    def __init__(self, log):
        self.log = log

    def server_close(self):
        self.log.append('server_close')


class PairedLifecycleTests(PeerBase):
    def build(self, fail=None):
        log = []
        self.owned_sockets = []
        real_service = REAL_SERVICE   # never a mock left active by an earlier build()
        def service(extension_id):
            if fail == 'service':
                raise RuntimeFault('injected-service')
            made = real_service(extension_id)
            self.owned_sockets.append(made.path)   # only sockets this build() created
            original = made.close
            made.close = lambda: (log.append('service_close'), original())
            log.append('service')
            self.addCleanup(original)
            return made
        self.received_readiness = []
        def server(state, port, native_service=None, readiness_key=None):
            self.received_readiness.append(readiness_key)
            if fail == 'server':
                raise RuntimeFault('injected-server')
            log.append('server')
            return FakeServer(log)
        patches = [mock.patch.object(native_web, 'NativeService', side_effect=service),
                   mock.patch.object(native_web, 'create_server', side_effect=server)]
        if fail == 'publish':
            patches.append(mock.patch.object(PublishedConfiguration, 'publish', side_effect=RuntimeFault('injected-publish')))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return log

    def test_success_publishes_pairable_config_and_close_tears_down_in_order(self):
        log = self.build()
        readiness_key = b'r' * 32
        app = native_web.PairedApplication(str(self.root / 'state'), 0, 'b' * 32, str(self.directory),
                                          readiness_key=readiness_key)
        self.assertEqual(self.received_readiness, [readiness_key])
        config = load_configuration(app.publication.path, CONFIG['origin'])
        self.assertTrue(os.path.exists(config['socket']))
        socket_path = config['socket']
        app.close()
        app.close()
        self.assertEqual(log, ['service', 'server', 'server_close', 'service_close'])
        self.assertFalse(os.path.exists(str(self.directory / 'connection.json')))
        self.assertFalse(os.path.exists(socket_path))
        self.publisher()                                   # lock released

    def test_each_constructor_failure_releases_prior_stages(self):
        for stage in ('service', 'server', 'publish'):
            self.setUp()
            log = self.build(stage)
            with self.assertRaises(RuntimeFault):
                native_web.PairedApplication(str(self.root / 'state'), 0, 'b' * 32, str(self.directory))
            self.assertFalse((self.directory / 'connection.json').exists(), stage)
            self.publisher()                               # lock released after failure
            if stage in ('server', 'publish'):
                self.assertIn('service_close', log, stage)
            if stage == 'publish':
                self.assertIn('server_close', log, stage)
            # Owned sockets only: unrelated concurrent services may exist under /tmp.
            self.assertEqual([path for path in self.owned_sockets if os.path.exists(path)], [], stage)
            if stage != 'service':
                self.assertEqual(len(self.owned_sockets), 1, stage)

    def test_invalid_extension_id_fails_closed(self):
        self.build()
        with self.assertRaises(Exception):
            native_web.PairedApplication(str(self.root / 'state'), 0, 'B' * 32, str(self.directory))
        self.assertFalse((self.directory / 'connection.json').exists())
        self.publisher()


if __name__ == '__main__':
    unittest.main()
