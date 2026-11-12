import json
import os
from pathlib import Path
import tempfile
import select
import signal
import subprocess
import unittest
from unittest import mock
import io
import contextlib

from imperium.native_configuration import PublishedConfiguration
from imperium.native_bridge_host import load_configuration
from imperium.native_web import PairedApplication
from imperium import native_web
from imperium.native_bridge_service import NativeClient
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers


CONFIG = {'socket': '/tmp/synthetic-socket', 'token': '1' * 64, 'origin': 'chrome-extension://' + 'a' * 32 + '/'}


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.directory = self.root / 'private'

    def publisher(self):
        publisher = PublishedConfiguration(str(self.directory))
        self.addCleanup(publisher.close)
        return publisher

    def test_private_atomic_closed_config_and_clean_shutdown(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(publisher.path).stat().st_mode & 0o777, 0o600)
        self.assertEqual(load_configuration(publisher.path, CONFIG['origin']), CONFIG)
        replacement = dict(CONFIG, token='2' * 64)
        publisher.publish(replacement)
        self.assertEqual(json.loads(Path(publisher.path).read_text()), replacement)
        publisher.close()
        publisher.close()
        self.assertFalse(Path(publisher.path).exists())
        self.assertEqual({p.name for p in self.directory.iterdir()}, {'publisher.lock'})

    def test_competing_publisher_refused_then_restart_reuses_path(self):
        first = self.publisher()
        first.publish(CONFIG)
        with self.assertRaises((OSError, RuntimeFault)): self.publisher()
        self.assertEqual(json.loads(Path(first.path).read_text()), CONFIG)
        first.close()
        second = self.publisher()
        second.publish(dict(CONFIG, token='3' * 64))
        self.assertEqual(second.path, first.path)

    def test_insecure_directory_symlink_parent_and_final_refused_without_chmod(self):
        self.directory.mkdir(mode=0o755)
        with self.assertRaises(RuntimeFault): self.publisher()
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o755)
        self.directory.rmdir()
        target = self.root / 'target'
        target.mkdir(mode=0o700)
        self.directory.symlink_to(target, target_is_directory=True)
        with self.assertRaises(OSError): self.publisher()
        with self.assertRaises(OSError): PublishedConfiguration(str(self.directory / 'nested'))
        self.assertFalse((target / 'nested').exists())

    def test_existing_config_symlink_hardlink_fifo_and_insecure_regular_refused(self):
        publisher = self.publisher()
        path = Path(publisher.path)
        target = self.root / 'target'
        target.write_text('preserve')
        target.chmod(0o600)
        for kind in ('symlink', 'hardlink', 'fifo', 'insecure'):
            if kind == 'symlink': path.symlink_to(target)
            elif kind == 'hardlink': os.link(str(target), str(path))
            elif kind == 'fifo': os.mkfifo(str(path), 0o600)
            else: path.write_text('preserve'); path.chmod(0o644)
            with self.assertRaises(RuntimeFault): publisher.publish(CONFIG)
            path.unlink()
        self.assertEqual(target.read_text(), 'preserve')

    def test_invalid_config_does_not_publish_and_failure_cleans_temp(self):
        publisher = self.publisher()
        for config in (dict(CONFIG, token='secret-canary'), dict(CONFIG, extra='x'), dict(CONFIG, socket='relative'), dict(CONFIG, socket='/' + 'x' * 4096)):
            with self.assertRaises(RuntimeFault): publisher.publish(config)
        with mock.patch('imperium.native_configuration.os.replace', side_effect=OSError('synthetic')):
            with self.assertRaises(OSError): publisher.publish(CONFIG)
        self.assertEqual({p.name for p in self.directory.iterdir()}, {'publisher.lock'})

    def test_cleanup_does_not_remove_a_replaced_inode(self):
        publisher = self.publisher()
        publisher.publish(CONFIG)
        replacement = self.directory / 'replacement'
        replacement.write_text('unowned replacement')
        replacement.chmod(0o600)
        os.replace(str(replacement), publisher.path)
        publisher.close()
        self.assertEqual(Path(publisher.path).read_text(), 'unowned replacement')

    def test_temp_name_collision_never_deletes_an_existing_file(self):
        publisher = self.publisher()
        collision = self.directory / ('.connection-' + '0' * 32)
        collision.write_text('preserve existing temporary file')
        collision.chmod(0o600)
        with mock.patch('imperium.native_configuration.secrets.token_hex', return_value='0' * 32):
            with self.assertRaises(FileExistsError): publisher.publish(CONFIG)
        self.assertEqual(collision.read_text(), 'preserve existing temporary file')


class PairedStartupTests(unittest.TestCase):
    def test_cli_cleanup_error_is_bounded_and_restores_signal_handler(self):
        server = mock.Mock(bound_port=12345)
        server.serve_forever.side_effect = KeyboardInterrupt()
        app = mock.Mock(server=server)
        handlers = []
        def close():
            handlers.extend([signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)])
            raise OSError('PRIVATE_CLEANUP_CANARY')
        app.close.side_effect = close
        output, error = io.StringIO(), io.StringIO()
        previous = signal.getsignal(signal.SIGTERM)
        with mock.patch.object(native_web, 'PairedApplication', return_value=app):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                result = native_web.main(['--state', '/synthetic', '--config-directory', '/synthetic-native', '--extension-id', 'a' * 32])
        self.assertEqual(result, 1)
        self.assertEqual(error.getvalue(), 'Imperium paired startup unavailable.\n')
        self.assertNotIn('CANARY', output.getvalue() + error.getvalue())
        self.assertIs(signal.getsignal(signal.SIGTERM), previous)
        self.assertEqual(handlers, [signal.SIG_IGN, signal.SIG_IGN])

    def test_cli_sigterm_cleans_config_socket_and_prints_no_transport_secret(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            directory = root / 'native'
            process = subprocess.Popen(['/usr/bin/python3', '-B', '-m', 'imperium.native_web',
                '--state', str(root / 'state'), '--config-directory', str(directory),
                '--extension-id', 'a' * 32], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={'PATH': '/usr/bin:/bin', 'LANG': 'en_US.UTF-8'})
            try:
                self.assertTrue(select.select([process.stdout], [], [], 5)[0])
                url = process.stdout.readline()
                self.assertRegex(url.decode(), r'^http://127\.0\.0\.1:[0-9]+/\n$')
                config = json.loads((directory / 'connection.json').read_text())
                process.send_signal(signal.SIGTERM)
                output, error = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0)
                self.assertEqual(output, b'')
                self.assertEqual(error, b'')
                self.assertNotIn(config['token'].encode(), url)
                self.assertFalse((directory / 'connection.json').exists())
                self.assertFalse(Path(config['socket']).exists())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=3)

    def test_actual_pairing_reads_published_config_restart_rotates_token_and_cleans(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            config_directory = str(root / 'native')
            tokens = []
            for _ in range(2):
                with mock.patch('imperium.web.LocalRuntime', return_value=helpers.Predictor()):
                    app = PairedApplication(str(root / 'state'), 0, 'a' * 32, config_directory)
                try:
                    path = app.publication.path
                    config = load_configuration(path, 'chrome-extension://' + 'a' * 32 + '/')
                    tokens.append(config['token'])
                    client = NativeClient(config, config['origin'])
                    try:
                        session = client.exchange({'type': 'hello', 'version': 1})['session']
                        self.assertEqual(client.exchange({'type': 'poll', 'session': session}), {'type': 'idle', 'session': session})
                    finally: client.close()
                    socket_path = app.service.path
                finally: app.close()
                app.close()
                self.assertFalse(Path(path).exists())
                self.assertFalse(Path(socket_path).exists())
            self.assertNotEqual(tokens[0], tokens[1])

    def test_constructor_failure_closes_service_and_releases_publication(self):
        from imperium.native_bridge_service import NativeService
        services = []
        def service(identity):
            result = NativeService(identity)
            services.append(result)
            return result
        with tempfile.TemporaryDirectory() as temporary:
            directory = str(Path(temporary).resolve() / 'native')
            with mock.patch('imperium.native_web.NativeService', side_effect=service):
                with mock.patch('imperium.native_web.create_server', side_effect=OSError('synthetic bind failure')):
                    with self.assertRaises(OSError): PairedApplication(temporary, 0, 'a' * 32, directory)
            self.assertEqual(len(services), 1)
            self.assertFalse(Path(services[0].path).exists())
            publication = PublishedConfiguration(directory)
            publication.close()
