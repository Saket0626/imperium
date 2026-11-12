"""Peer probes of the UNINSTALLED setup bundle generator.

Disposable resolved temp directories only. Fresh ephemeral keys come from the
installed /usr/bin/openssl through pipes; only public bytes are kept. Mutations
use a scoped copy of the package, never shared source. Nothing is registered,
loaded, installed or connected; wrappers run only against a disposable broker.
"""
import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

from imperium import native_setup
from imperium.browser_bridge import encode_frame, read_frame
from imperium.native_bridge_service import NativeService
from imperium.native_configuration import PublishedConfiguration
from imperium.runtime import RuntimeFault

PROTOTYPE = Path(__file__).resolve().parents[1]
OPENSSL = '/usr/bin/openssl'
ENV = {'PATH': '/usr/bin:/bin'}
FILES = {'extension/manifest.json', 'extension/worker.mjs', 'extension/controller.mjs', 'native-host',
         'start-imperium', 'com.imperium.companion.json', 'bundle.json', 'README.md', 'CHECKSUMS.json'}
HELLO = encode_frame({'type': 'hello', 'version': 1})


def openssl(args, data=None):
    return subprocess.run([OPENSSL, *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=20, env=ENV, check=True).stdout


def chromium_id(der):
    # Independent restatement of Chromium id_util: SHA-256, first 16 bytes, nibble -> a..p.
    return ''.join(chr(ord('a') + (byte >> 4)) + chr(ord('a') + (byte & 15)) for byte in hashlib.sha256(der).digest()[:16])


class SetupPeerBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = native_setup.new_public_key()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='imperium-setup-peer-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(os.path.realpath(temporary.name))
        self.config = self.root / "cfg dir 'q' $x `y`"

    def bundle(self, name='bundle', **kwargs):
        destination = self.root / name
        return destination, native_setup.build_bundle(str(destination), str(self.config), **kwargs)

    def live(self, extension_id):
        service = NativeService(extension_id)
        self.addCleanup(service.close)
        publication = PublishedConfiguration(str(self.config))
        self.addCleanup(publication.close)
        publication.publish(service.configuration())
        return service

    def host(self, wrapper, *args, data=HELLO):
        return subprocess.run([str(wrapper), *args], input=data, capture_output=True, timeout=20, env=ENV)


class BundleContentTests(SetupPeerBase):
    def test_fresh_identity_minimal_manifest_exact_files_modes_and_checksums(self):
        destination, metadata = self.bundle()
        other, second = self.bundle('second')
        self.assertNotEqual(metadata['extension_id'], second['extension_id'])     # fresh key per bundle
        files = {str(p.relative_to(destination)) for p in destination.rglob('*') if p.is_file()}
        self.assertEqual(files, FILES)
        manifest = json.loads((destination / 'extension/manifest.json').read_text())
        der = base64.b64decode(manifest['key'], validate=True)
        self.assertEqual(chromium_id(der), metadata['extension_id'])
        self.assertEqual(set(manifest), {'manifest_version', 'name', 'version', 'description',
                                         'minimum_chrome_version', 'permissions', 'action', 'background', 'key'})
        self.assertEqual(manifest['permissions'], ['nativeMessaging'])
        self.assertEqual(manifest['background'], {'service_worker': 'worker.mjs', 'type': 'module'})
        for name in ('worker.mjs', 'controller.mjs'):
            self.assertEqual((destination / 'extension' / name).read_bytes(),
                             (PROTOTYPE / 'chrome_extension' / name).read_bytes())
        host = json.loads((destination / 'com.imperium.companion.json').read_text())
        self.assertEqual(host, {'name': 'com.imperium.companion', 'description': host['description'],
                                'path': str(destination / 'native-host'), 'type': 'stdio',
                                'allowed_origins': ['chrome-extension://' + metadata['extension_id'] + '/']})
        checksums = json.loads((destination / 'CHECKSUMS.json').read_text())
        self.assertEqual(set(checksums), FILES - {'CHECKSUMS.json'})
        for name, digest in checksums.items():
            self.assertEqual(hashlib.sha256((destination / name).read_bytes()).hexdigest(), digest, name)
        modes = {name: stat.S_IMODE(os.lstat(destination / name).st_mode) for name in FILES}
        self.assertEqual(stat.S_IMODE(os.lstat(destination).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.lstat(destination / 'extension').st_mode), 0o700)
        self.assertEqual({n for n, m in modes.items() if m == 0o700}, {'native-host', 'start-imperium'})
        self.assertTrue(all(m in (0o600, 0o700) for m in modes.values()))

    def test_no_private_key_or_credential_material_in_any_artifact(self):
        destination, metadata = self.bundle()
        self.assertIs(metadata['private_key_persisted'], False)
        der = base64.b64decode(json.loads((destination / 'extension/manifest.json').read_text())['key'])
        openssl(['pkey', '-pubin', '-inform', 'DER', '-noout'], der)               # parses as a public key
        with self.assertRaises(subprocess.CalledProcessError):
            openssl(['pkey', '-inform', 'DER', '-noout'], der)                     # not a private key
        for path in destination.rglob('*'):
            if path.is_file():
                data = path.read_bytes()
                for marker in (b'PRIVATE', b'BEGIN', b'"token"', b'"socket"'):
                    self.assertNotIn(marker, data, (str(path), marker))
                # No 64-hex transport token value anywhere (README may mention the word "token").
                self.assertIsNone(re.search(rb'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])', data.replace(b'"', b' '))
                                  if path.name not in ('CHECKSUMS.json', 'bundle.json', 'native-host', 'start-imperium')
                                  else None, str(path))
        self.assertEqual(sorted(os.listdir(self.root)), ['bundle'])               # nothing else written beside it


class InputRefusalTests(SetupPeerBase):
    def test_corrupt_wrong_type_and_private_der_refused_before_any_write(self):
        private_der = openssl(['pkey', '-outform', 'DER'], openssl(['genrsa', '2048']))
        candidates = [os.urandom(300), self.public[:-10], self.public + b'\x00', private_der, b'\x30' * 100,
                      self.public * 20, 'not-bytes', bytearray(self.public)]
        for index, candidate in enumerate(candidates):
            destination = self.root / f'bad{index}'
            with self.assertRaises(RuntimeFault):
                native_setup.build_bundle(str(destination), str(self.config), public_der=candidate)
            self.assertFalse(destination.exists(), index)
        del private_der

    def test_never_overwrites_and_refuses_unsafe_destination_or_config(self):
        existing = self.root / 'existing'
        existing.mkdir(mode=0o700)
        (existing / 'keep').write_text('keep')
        with self.assertRaises(FileExistsError):
            native_setup.build_bundle(str(existing), str(self.config), public_der=self.public)
        self.assertEqual(os.listdir(existing), ['keep'])
        linked = self.root / 'linked'
        linked.symlink_to(self.root, target_is_directory=True)
        for destination, config in ((linked / 'b', self.config), ('relative/b', self.config),
                                    (self.root / 'x' / '..' / 'b', self.config),
                                    (self.root / 'b1', 'relative'), (self.root / 'b2', '/'),
                                    (self.root / 'b3', str(PROTOTYPE / 'private')),
                                    (self.root / 'b4', str(PROTOTYPE.parent))):
            with self.assertRaises(RuntimeFault):
                native_setup.build_bundle(str(destination), str(config), public_der=self.public)
        self.assertFalse(any((self.root / n).exists() for n in ('b', 'b1', 'b2', 'b3', 'b4')))

    def test_failure_mid_write_leaves_no_checksummed_bundle(self):
        real = os.open
        def failing(path, *args, **kwargs):
            if str(path).endswith('README.md'):
                raise OSError('injected')
            return real(path, *args, **kwargs)
        destination = self.root / 'partial'
        with mock.patch('os.open', side_effect=failing):
            with self.assertRaises(OSError):
                native_setup.build_bundle(str(destination), str(self.config), public_der=self.public)
        # Recorded behaviour: an incomplete directory may remain, but never with CHECKSUMS.json.
        self.assertFalse((destination / 'CHECKSUMS.json').exists())


class WrapperTests(SetupPeerBase):
    def test_host_wrapper_arguments_origin_and_quoted_paths(self):
        destination, metadata = self.bundle(public_der=self.public)
        service = self.live(metadata['extension_id'])
        origin = metadata['origin']
        for argument in (origin, origin[:-1]):
            result = self.host(destination / 'native-host', argument)
            self.assertEqual((result.returncode, result.stderr), (0, b''), argument)
            self.assertEqual(read_frame(io.BytesIO(result.stdout))['type'], 'hello')
        for args, code in (((), 2), ((origin, 'extra'), 2), (('chrome-extension://' + 'a' * 32 + '/',), 1)):
            result = self.host(destination / 'native-host', *args)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (code, b'', b''), args)
        self.assertEqual(service.bridge._operations, {})
        server = (destination / 'start-imperium').read_text()
        self.assertTrue(server.startswith('#!/bin/sh\n[ "$#" -eq 1 ] || exit 2\nexec /usr/bin/env -i PATH=/usr/bin:/bin'))
        self.assertIn(metadata['extension_id'], server)
        self.assertIn('/usr/bin/python3 -I -B -c', server)

    def test_source_hash_guard_in_scoped_copy_rejects_changed_or_added_modules(self):
        copy = self.root / 'copy' / 'prototype'
        shutil.copytree(PROTOTYPE / 'imperium', copy / 'imperium', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(PROTOTYPE / 'chrome_extension', copy / 'chrome_extension')
        destination = self.root / 'copybundle'
        build = ('import sys; sys.path.insert(0, sys.argv[1]); from imperium.native_setup import build_bundle; '
                 'print(build_bundle(sys.argv[2], sys.argv[3])["extension_id"])')
        made = subprocess.run(['/usr/bin/python3', '-I', '-c', build, str(copy), str(destination), str(self.config)],
                              capture_output=True, text=True, timeout=60, env=ENV)
        self.assertEqual((made.returncode, made.stderr), (0, ''))
        identity = made.stdout.strip()
        self.assertIn(str(copy), (destination / 'native-host').read_text())
        self.live(identity)
        origin = 'chrome-extension://' + identity + '/'
        self.assertEqual(self.host(destination / 'native-host', origin).returncode, 0)
        package = copy / 'imperium'
        target = package / 'runtime.py'
        original = target.read_bytes()
        def changed():
            target.write_bytes(original + b'\n# scoped mutation\n')
            return lambda: target.write_bytes(original)
        def added_module():
            (package / 'zz_added.py').write_text('')
            return lambda: (package / 'zz_added.py').unlink()
        def empty_extension():
            # Empty, never compiled or executed: presence alone must fail closed.
            (package / 'zz_unused.so').write_bytes(b'')
            return lambda: (package / 'zz_unused.so').unlink()
        def subpackage():
            (package / 'unusedpkg').mkdir()
            (package / 'unusedpkg' / '__init__.py').write_text('')
            return lambda: shutil.rmtree(package / 'unusedpkg')
        for mutate in (changed, added_module, empty_extension, subpackage):
            restore = mutate()
            try:
                result = self.host(destination / 'native-host', origin)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''), mutate.__name__)
            finally:
                restore()
            restored = self.host(destination / 'native-host', origin)
            self.assertEqual(restored.returncode, 0, 'restored after ' + mutate.__name__)


if __name__ == '__main__':
    unittest.main()
