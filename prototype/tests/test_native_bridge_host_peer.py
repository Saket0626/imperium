"""Peer probes of the unregistered native-host runner.

Disposable config files, pipes and Unix sockets; `main` runs only in reviewed
Python subprocesses, never on this process's real stdin/stdout. No Chrome,
registration, launcher, account or OS grant.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from imperium.browser_bridge import encode_frame, read_frame
from imperium.native_bridge_host import DeadlinePipe, load_configuration
from imperium.native_bridge_service import NativeService
from imperium.runtime import RuntimeFault

ROOT = Path(__file__).resolve().parents[1]
INTERPRETERS = ('/usr/bin/python3', '/usr/local/bin/python3.14')
ORIGIN = 'chrome-extension://' + 'a' * 32 + '/'
TOKEN = 'c' * 64
RUNNER = ('import sys; sys.path.insert(0, sys.argv[1]); '
          'from imperium.native_bridge_host import main; raise SystemExit(main(sys.argv[2:]))')


class HostPeerBase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='imperium-host-peer-')
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)

    def write_config(self, body, name='config.json', mode=0o600):
        path = self.dir / name
        path.write_bytes(body if type(body) is bytes else json.dumps(body).encode())
        path.chmod(mode)
        return path

    def valid(self, **change):
        return dict({'socket': str(self.dir / 'missing.sock'), 'token': TOKEN, 'origin': ORIGIN}, **change)

    def host(self, interpreter, config_path, origin=ORIGIN, **kwargs):
        args = [interpreter, '-I', '-c', RUNNER, str(ROOT), '--config', str(config_path), origin]
        return subprocess.Popen(args, cwd=str(self.dir), env={'PATH': '/usr/bin:/bin'}, **kwargs)


class ConfigurationPeerTests(HostPeerBase):
    def refused(self, path, origin=ORIGIN):
        with self.assertRaises(Exception) as caught:
            load_configuration(str(path), origin)
        return type(caught.exception)

    def test_file_type_owner_mode_and_size(self):
        good = self.write_config(self.valid())
        self.assertEqual(load_configuration(str(good), ORIGIN)['token'], TOKEN)
        for mode in (0o644, 0o640, 0o400, 0o700, 0o611):
            good.chmod(mode)
            self.assertIs(self.refused(good), RuntimeFault, oct(mode))
        good.chmod(0o600)
        big = self.write_config(json.dumps(self.valid(socket='/' + 'x' * 4100)).encode(), 'big.json')
        self.assertIs(self.refused(big), RuntimeFault)
        directory = self.dir / 'dir.json'
        directory.mkdir(mode=0o700)
        self.refused(directory)
        fifo = self.dir / 'pipe.json'
        os.mkfifo(fifo, 0o600)
        started = time.monotonic()
        self.assertIs(self.refused(fifo), RuntimeFault)
        self.assertLess(time.monotonic() - started, 1)
        self.refused('relative/config.json')

    def test_closed_content_schema(self):
        bodies = [
            self.valid(extra='x'), {'socket': '/tmp/x', 'token': TOKEN}, self.valid(token=TOKEN.upper()),
            self.valid(token=TOKEN[:-1]), self.valid(token=1), self.valid(socket='relative.sock'),
            self.valid(origin=ORIGIN[:-1]), self.valid(origin=ORIGIN.upper()), self.valid(origin=ORIGIN + 'x/'),
            self.valid(origin='chrome-extension://' + 'q' * 32 + '/'), [self.valid()],
        ]
        for index, body in enumerate(bodies):
            self.assertIs(self.refused(self.write_config(body, f'c{index}.json')), RuntimeFault, body)
        raw = [b'', b'\xff\xfe', b'{"socket":"/tmp/x","socket":"/tmp/y","token":"' + TOKEN.encode() + b'","origin":"' + ORIGIN.encode() + b'"}']
        for index, body in enumerate(raw):
            self.refused(self.write_config(body, f'r{index}.json'))

    def test_argv_origin_is_exact(self):
        path = self.write_config(self.valid())
        for origin in (ORIGIN, ORIGIN[:-1]):
            self.assertEqual(load_configuration(str(path), origin)['origin'], ORIGIN)
        for origin in (ORIGIN + '/', ' ' + ORIGIN, ORIGIN.upper(), 'chrome-extension://' + 'b' * 32 + '/',
                       ORIGIN.encode(), None, ''):
            self.assertIs(self.refused(path, origin), RuntimeFault, origin)

    def test_symlinked_final_component_refused_and_parent_link_behaviour_recorded(self):
        real = self.write_config(self.valid())
        link = self.dir / 'link.json'
        link.symlink_to(real)
        self.assertTrue(issubclass(self.refused(link), OSError))
        linked_dir = self.dir / 'linked-dir'
        linked_dir.symlink_to(self.dir, target_is_directory=True)
        # O_NOFOLLOW covers the final component only; a symlinked parent is followed.
        self.assertEqual(load_configuration(str(linked_dir / 'config.json'), ORIGIN)['token'], TOKEN)

    def test_library_refusals_are_not_all_normalized(self):
        # Recorded behaviour: OSError/ValueError escape load_configuration; main maps all to 1.
        self.assertTrue(issubclass(self.refused(self.dir / 'absent.json'), OSError))
        self.assertTrue(issubclass(self.refused(self.write_config(b'{', 'bad.json')), ValueError))


class MainPeerTests(HostPeerBase):
    def run_main(self, interpreter, config, origin=ORIGIN, stdin=b'', args=None):
        if args is not None:
            command = [interpreter, '-I', '-c', RUNNER, str(ROOT), *args]
            return subprocess.run(command, input=stdin, capture_output=True, timeout=10, cwd=str(self.dir),
                                  env={'PATH': '/usr/bin:/bin'})
        process = self.host(interpreter, config, origin, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
        out, err = process.communicate(stdin, timeout=10)
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    def test_bad_arguments_and_bad_configs_exit_silently_without_secrets(self):
        canary = 'f' * 64
        bad = self.write_config(dict(self.valid(token=canary), extra='SECRET-CANARY'))
        for interpreter in INTERPRETERS:
            for args in ([], ['--config'], ['--config', str(bad)], ['--cfg', str(bad), ORIGIN], ['--config', str(bad), ORIGIN, 'x']):
                result = self.run_main(interpreter, None, args=args)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (2, b'', b''), args)
            for config, origin in ((bad, ORIGIN), (self.write_config(self.valid()), ORIGIN), (self.dir / 'none.json', ORIGIN),
                                   (self.write_config(self.valid(), 'ok2.json'), 'chrome-extension://' + 'b' * 32)):
                result = self.run_main(interpreter, config, origin, stdin=encode_frame({'type': 'hello', 'version': 1}))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''), str(config))
                self.assertNotIn(b'SECRET-CANARY', result.stdout + result.stderr)

    def test_live_service_malformed_partial_and_oversized_frames_are_silent(self):
        service = NativeService('a' * 32)
        self.addCleanup(service.close)
        path = self.write_config(service.configuration())
        hello = encode_frame({'type': 'hello', 'version': 1})
        cases = [hello + b'\x05\x00\x00\x00{"a"', hello + (1 << 20).to_bytes(4, sys.byteorder),
                 hello + encode_frame({'type': 'poll', 'session': 'forged'}), b'\x01\x00']
        for interpreter in INTERPRETERS:
            for body in cases:
                result = self.run_main(interpreter, path, stdin=body)
                self.assertEqual(result.returncode, 1, body[:12])
                self.assertEqual(result.stderr, b'')
                self.assertNotIn(service.configuration()['token'].encode(), result.stdout)
                if body.startswith(hello):
                    frames = __import__('io').BytesIO(result.stdout)
                    self.assertEqual(read_frame(frames)['type'], 'hello')
                    self.assertIsNone(read_frame(frames))   # nothing after the hello reply
            self.assertEqual(service.bridge._operations, {})

    def test_stall_after_partial_header_exits_by_deadline(self):
        service = NativeService('a' * 32)
        self.addCleanup(service.close)
        path = self.write_config(service.configuration())
        process = self.host(INTERPRETERS[0], path, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        process.stdin.write(b'\x05\x00')
        process.stdin.flush()
        started = time.monotonic()
        try:
            code = process.wait(timeout=9)
        finally:
            if process.poll() is None:
                process.kill()
            out, err = process.stdout.read(), process.stderr.read()
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
        self.assertEqual((code, out, err), (1, b'', b''))
        self.assertLess(time.monotonic() - started, 7)


class DescriptorSideEffectTests(HostPeerBase):
    def test_host_does_not_leave_shared_stdio_descriptions_non_blocking(self):
        # The runner sets O_NONBLOCK on fds 0/1. That flag lives on the open file
        # description, which a launcher or terminal sharing the descriptor also sees.
        config = self.write_config(self.valid())          # valid, but no service: exits 1 after setup
        read_end, write_end = os.pipe()
        out_read, out_write = os.pipe()
        for fd in (read_end, write_end, out_read, out_write):
            self.addCleanup(os.close, fd)
        self.assertTrue(os.get_blocking(read_end) and os.get_blocking(out_write))
        process = self.host(INTERPRETERS[0], config, stdin=read_end, stdout=out_write, stderr=subprocess.DEVNULL)
        self.assertEqual(process.wait(timeout=10), 1)
        self.assertEqual((os.get_blocking(read_end), os.get_blocking(out_write)), (True, True))


class RestorationPeerTests(HostPeerBase):
    """Post-fix probes: flags return to their ORIGINAL state on every exit path."""

    def pipes(self):
        fds = {}
        fds['in_r'], fds['in_w'] = os.pipe()
        fds['out_r'], fds['out_w'] = os.pipe()
        self.addCleanup(lambda: [os.close(fd) for fd in fds.values() if fd is not None and self._open(fd)])
        return fds

    @staticmethod
    def _open(fd):
        try:
            os.fstat(fd)
            return True
        except OSError:
            return False

    def run_shared(self, config, fds, payload=b''):
        process = self.host(INTERPRETERS[0], config, stdin=fds['in_r'], stdout=fds['out_w'], stderr=subprocess.PIPE)
        if payload:
            os.write(fds['in_w'], payload)
        os.close(fds['in_w'])
        fds['in_w'] = None
        code = process.wait(timeout=10)
        err = process.stderr.read()
        process.stderr.close()
        return code, err

    def flags(self, fds):
        return os.get_blocking(fds['in_r']), os.get_blocking(fds['out_w'])

    def test_clean_eof_after_hello_exits_zero_and_restores(self):
        service = NativeService('a' * 32)
        self.addCleanup(service.close)
        fds = self.pipes()
        code, err = self.run_shared(self.write_config(service.configuration()), fds,
                                    encode_frame({'type': 'hello', 'version': 1}))
        self.assertEqual((code, err, self.flags(fds)), (0, b'', (True, True)))
        os.set_blocking(fds['out_r'], False)
        reply = os.read(fds['out_r'], 65536)
        self.assertEqual(read_frame(__import__('io').BytesIO(reply))['type'], 'hello')
        self.assertEqual(service.bridge._operations, {})

    def test_malformed_frame_error_exit_restores(self):
        service = NativeService('a' * 32)
        self.addCleanup(service.close)
        fds = self.pipes()
        code, err = self.run_shared(self.write_config(service.configuration()), fds,
                                    encode_frame({'type': 'hello', 'version': 1}) + b'\x03\x00\x00\x00{x}')
        self.assertEqual((code, err, self.flags(fds)), (1, b'', (True, True)))

    def test_initially_nonblocking_descriptors_are_restored_to_nonblocking(self):
        for config in (self.write_config(self.valid()), None):
            fds = self.pipes()
            os.set_blocking(fds['in_r'], False)
            os.set_blocking(fds['out_w'], False)
            if config is None:
                service = NativeService('a' * 32)
                self.addCleanup(service.close)
                config = self.write_config(service.configuration(), 'live.json')
                payload = encode_frame({'type': 'hello', 'version': 1})
            else:
                payload = b''
            code, _ = self.run_shared(config, fds, payload)
            self.assertIn(code, (0, 1))
            self.assertEqual(self.flags(fds), (False, False), str(config))

    def test_partial_init_failure_restores_and_close_is_idempotent_without_closing(self):
        from unittest import mock
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        self.addCleanup(os.close, write_fd)
        real = os.set_blocking
        calls = []
        def flaky(fd, blocking):
            calls.append((fd, blocking))
            if len(calls) == 2:
                raise OSError('injected')
            real(fd, blocking)
        with mock.patch('os.set_blocking', side_effect=flaky):
            with self.assertRaises(OSError):
                DeadlinePipe(read_fd, write_fd, seconds=0.1)
        self.assertEqual((os.get_blocking(read_fd), os.get_blocking(write_fd)), (True, True))
        with self.assertRaises(OSError):
            DeadlinePipe(read_fd, 987654, seconds=0.1)        # invalid fd: refused before any mutation
        self.assertTrue(os.get_blocking(read_fd))
        frames = DeadlinePipe(read_fd, read_fd, seconds=0.1)   # same fd for both ends
        self.assertFalse(os.get_blocking(read_fd))
        frames.close()
        frames.close()
        self.assertTrue(os.get_blocking(read_fd))
        os.fstat(read_fd)                                      # still open: close() does not own fds


class DeadlinePipePeerTests(unittest.TestCase):
    def setUp(self):
        self.input_read, self.input_write = os.pipe()
        self.output_read, self.output_write = os.pipe()
        for fd in (self.input_read, self.input_write, self.output_read, self.output_write):
            self.addCleanup(os.close, fd)
        self.frames = DeadlinePipe(self.input_read, self.output_write, seconds=0.2)

    def test_trickled_frame_inside_deadline_and_absolute_deadline_beyond(self):
        frame = encode_frame({'type': 'hello', 'version': 1})
        for chunk in (frame[:2], frame[2:9], frame[9:]):
            os.write(self.input_write, chunk)
        self.assertEqual(self.frames.receive(), {'type': 'hello', 'version': 1})
        os.write(self.input_write, frame[:5])
        started = time.monotonic()
        with self.assertRaisesRegex(RuntimeFault, 'native-stdio-timeout'):
            self.frames.receive()
        self.assertLess(time.monotonic() - started, 1)

    def test_clean_eof_and_truncated_eof(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        os.close(writer)
        self.assertIsNone(DeadlinePipe(reader, self.output_write, seconds=0.2).receive())
        reader2, writer2 = os.pipe()
        self.addCleanup(os.close, reader2)
        os.write(writer2, b'\x05\x00')
        os.close(writer2)
        with self.assertRaisesRegex(RuntimeFault, 'bridge-frame-truncated'):
            DeadlinePipe(reader2, self.output_write, seconds=0.2).receive()

    def test_send_writes_one_complete_frame(self):
        self.frames.send({'type': 'idle', 'session': 's'})
        data = os.read(self.output_read, 4096)
        self.assertEqual(data, encode_frame({'type': 'idle', 'session': 's'}))


if __name__ == '__main__':
    unittest.main()
