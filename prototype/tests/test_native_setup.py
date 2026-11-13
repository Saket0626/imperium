import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import select
import signal
import http.client
import unittest
from unittest import mock

from imperium import native_setup
from imperium.browser_bridge import encode_frame, read_frame
from imperium.native_bridge_service import NativeService
from imperium.native_configuration import PublishedConfiguration
from imperium.runtime import RuntimeFault
import io


class SetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = native_setup.new_public_key()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.bundle = self.root / "bundle ' space $"
        self.configuration = self.root / 'private'

    def build(self):
        return native_setup.build_bundle(str(self.bundle), str(self.configuration), self.public)

    def test_closed_minimal_package_public_identity_and_checksums(self):
        result = self.build()
        manifest = json.loads((self.bundle / 'extension/manifest.json').read_text())
        key = base64.b64decode(manifest['key'], validate=True)
        expected = hashlib.sha256(key).hexdigest()[:32].translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
        self.assertEqual(key, self.public)
        self.assertEqual(result['extension_id'], expected)
        self.assertEqual(manifest['permissions'], ['nativeMessaging'])
        host = json.loads((self.bundle / 'com.imperium.companion.json').read_text())
        self.assertEqual(set(host), {'name', 'description', 'path', 'type', 'allowed_origins'})
        self.assertEqual(host['allowed_origins'], [result['origin']])
        self.assertEqual(host['path'], str(self.bundle / 'native-host'))
        checksums = json.loads((self.bundle / 'CHECKSUMS.json').read_text())
        self.assertEqual(set(checksums), {str(p.relative_to(self.bundle)) for p in self.bundle.rglob('*') if p.is_file()} - {'CHECKSUMS.json'})
        for name, checksum in checksums.items():
            raw = (self.bundle / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), checksum)
            self.assertNotIn(b'PRIVATE KEY', raw)
            self.assertFalse(name.startswith('tests/'))
        self.assertFalse(self.configuration.exists())
        self.assertFalse((self.bundle / 'connection.json').exists())

    def test_exclusive_destination_invalid_key_and_project_config_refused(self):
        self.bundle.mkdir()
        sentinel = self.bundle / 'sentinel'
        sentinel.write_text('preserve')
        with self.assertRaises(FileExistsError): self.build()
        self.assertEqual(sentinel.read_text(), 'preserve')
        with self.assertRaises(RuntimeFault): native_setup.extension_id(b'x' * 294)
        with self.assertRaises(RuntimeFault):
            native_setup.build_bundle(str(self.root / 'other'), str(native_setup.PROTOTYPE / '.native'), self.public)
        self.assertFalse((self.root / 'other').exists())

    def test_actual_host_wrapper_exact_args_sanitized_environment_and_idle_eof(self):
        result = self.build()
        wrapper = str(self.bundle / 'native-host')
        for arguments in ([], [result['origin'], 'extra']):
            output = subprocess.run([wrapper] + arguments, capture_output=True, timeout=5)
            self.assertEqual((output.returncode, output.stdout, output.stderr), (2, b'', b''))
        service = NativeService(result['extension_id'])
        self.addCleanup(service.close)
        publisher = PublishedConfiguration(str(self.configuration))
        self.addCleanup(publisher.close)
        publisher.publish(service.configuration())
        output = subprocess.run([wrapper, result['origin']], input=encode_frame({'type': 'hello', 'version': 1}),
            capture_output=True, timeout=5,
            env={'PATH': '/evil', 'PYTHONPATH': '/evil', 'PYTHONOPTIMIZE': '2', 'OPENAI_API_KEY': 'SYNTHETIC_CANARY'})
        self.assertEqual((output.returncode, output.stderr), (0, b''))
        hello = read_frame(io.BytesIO(output.stdout))
        self.assertEqual(hello['type'], 'hello')
        self.assertEqual(hello['capabilities'], ['navigate.doordash-home'])
        self.assertFalse(hello['reads'])
        self.assertEqual(service.bridge._operations, {})
        self.assertNotIn(b'SYNTHETIC_CANARY', output.stdout)

    def test_modified_package_source_refuses_silently_before_import(self):
        copied = self.root / 'source' / 'prototype'
        (copied / 'imperium').mkdir(parents=True)
        (copied / 'chrome_extension').mkdir()
        for path in (native_setup.PROTOTYPE / 'imperium').glob('*.py'):
            shutil.copyfile(str(path), str(copied / 'imperium' / path.name))
        for name in ('manifest.json', 'controller.mjs', 'worker.mjs'):
            shutil.copyfile(str(native_setup.PROTOTYPE / 'chrome_extension' / name), str(copied / 'chrome_extension' / name))
        with mock.patch.object(native_setup, 'PROTOTYPE', copied): self.build()
        (copied / 'imperium/native_bridge_host.py').write_text('raise Exception("MUST_NOT_EXECUTE")')
        output = subprocess.run([str(self.bundle / 'native-host'), 'chrome-extension://' + 'a' * 32 + '/'], capture_output=True, timeout=5)
        self.assertEqual((output.returncode, output.stdout, output.stderr), (1, b'', b''))

    def test_actual_start_wrapper_binds_loopback_pairs_and_sigterm_cleans(self):
        result = self.build()
        process = subprocess.Popen([str(self.bundle / 'start-imperium'), str(self.root / 'state')],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={'PATH': '/evil', 'PYTHONPATH': '/evil'})
        try:
            self.assertTrue(select.select([process.stdout], [], [], 5)[0], 'startup URL missing')
            url = process.stdout.readline().decode().strip()
            self.assertRegex(url, r'^http://127\.0\.0\.1:[0-9]+/$')
            config = json.loads((self.configuration / 'connection.json').read_text())
            port = int(url.rsplit(':', 1)[1].rstrip('/'))
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
            try:
                connection.request('GET', '/')
                response = connection.getresponse()
                body = response.read().decode()
                self.assertEqual(response.status, 200)
                self.assertIn('<h1>VANCE</h1>', body)
                self.assertTrue(config['token'] not in body, 'private transport token leaked')
                self.assertTrue(config['socket'] not in body, 'private socket path leaked')
            finally: connection.close()
            hello = subprocess.run([str(self.bundle / 'native-host'), result['origin']],
                input=encode_frame({'type': 'hello', 'version': 1}), capture_output=True, timeout=5)
            self.assertEqual((hello.returncode, hello.stderr), (0, b''))
            self.assertEqual(read_frame(io.BytesIO(hello.stdout))['type'], 'hello')
            process.send_signal(signal.SIGTERM)
            output, error = process.communicate(timeout=5)
            self.assertEqual((process.returncode, output, error), (0, b'', b''))
            self.assertFalse((self.configuration / 'connection.json').exists())
            self.assertFalse(Path(config['socket']).exists())
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=3)
