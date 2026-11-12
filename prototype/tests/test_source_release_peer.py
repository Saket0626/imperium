"""Peer adversarial probes: independent UNINSTALLED source release + payload launcher guard.

Disposable temp releases, copies, state and OWNED local processes only. No install,
registration, Chrome, account, external network, settings or model. Launchers that pass
the guard are started against a temp state dir, read only to their first URL line, then
terminated. Hashes are checks, not OS containment; same-user mutation stays possible.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import tempfile
import types
import unittest
from unittest import mock

from imperium import native_setup, source_release
from imperium.runtime import RuntimeFault

ORIGIN = 'https://utdallas.instructure.com'
BASE = Path(__file__).resolve().parents[1]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = native_setup.new_public_key()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='imperium-release-peer-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / 'runtime-config'

    def build(self, name='release', config=None):
        return source_release.build_source_release(self.root / name, config or self.config, ORIGIN, self.key)

    def launch(self, release):
        """('started', url) if the guard passed, else (returncode, stdout, stderr)."""
        state = self.root / ('state-' + os.urandom(4).hex())
        p = subprocess.Popen([str(release / 'bundle/start-imperium'), str(state)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ready = select.select([p.stdout], [], [], 8)[0]
            line = p.stdout.readline().decode().strip() if ready else ''
            if line.startswith('http://127.0.0.1:'):
                p.send_signal(signal.SIGTERM)
                p.communicate(timeout=8)
                return ('started', line)
            out, err = p.communicate(timeout=8)
            return (p.returncode, line.encode() + out, err)
        finally:
            if p.poll() is None:
                p.kill(); p.communicate(timeout=3)

    def copied_source(self):
        source = self.root / 'project/prototype'
        groups = (('imperium', source_release.PYTHON_FILES), ('ui', source_release.UI_FILES),
                  ('fixtures', source_release.FIXTURE_FILES), ('chrome_extension', source_release.EXTENSION_FILES))
        for directory, names in groups:
            (source / directory).mkdir(parents=True)
            for n in names:
                shutil.copyfile(BASE / directory / n, source / directory / n)
        return source

    def embedded_payload(self, release, wrapper='start-imperium'):
        text = (release / 'bundle' / wrapper).read_text().replace("'\"'\"'", "'")
        return ast.literal_eval(re.search(r"payload=(\{[^}]*\})", text).group(1)), text


class GeneratorTests(Base):
    def test_default_navigation_boot_is_byte_identical_to_baseline_and_guard_precedes_hash_reads(self):
        head = subprocess.run(['git', 'show', '6fc6359:prototype/imperium/native_setup.py'], cwd=BASE,
                              capture_output=True, text=True, check=True).stdout
        old = types.ModuleType('imperium._head_native_setup'); old.__package__ = 'imperium'
        old.__file__ = native_setup.__file__
        exec(compile(head, 'head_native_setup', 'exec'), old.__dict__)
        hashes = {'web.py': 'a' * 64, '__init__.py': 'b' * 64}
        invocation = ' from imperium.native_web import main\n result=main([])'
        self.assertEqual(native_setup._boot(hashes, invocation), old._boot(hashes, invocation))
        self.assertEqual(native_setup._wrapper(native_setup._boot(hashes, invocation)),
                         old._wrapper(old._boot(hashes, invocation)))
        code = native_setup._boot(hashes, invocation, self.root, {'imperium/web.py': 'c' * 64})
        order = [code.index(s) for s in ("base.is_symlink()", "p.is_symlink() or not (p.is_file() or p.is_dir())",
                                         "!= dirs", "!= set(payload)", "(base/n).read_bytes()",
                                         "(base/'imperium'/n).read_bytes()", "sys.path.insert")]
        self.assertEqual(order, sorted(order))                                   # structure -> payload hash -> pins -> import

    def test_release_record_bundle_and_both_launchers_agree_exactly(self):
        v = self.build()
        release = self.root / 'release'
        self.assertFalse(self.config.exists())
        self.assertEqual(len(v['payload_sha256']), len(source_release.PYTHON_FILES) + len(source_release.UI_FILES)
                         + len(source_release.FIXTURE_FILES) + len(source_release.EXTENSION_FILES))
        for name, digest in v['payload_sha256'].items():
            self.assertEqual(hashlib.sha256((BASE / name).read_bytes()).hexdigest(), digest, name)   # copied == source now
        for wrapper in ('start-imperium', 'native-host'):
            payload, text = self.embedded_payload(release, wrapper)
            self.assertEqual(payload, v['payload_sha256'], wrapper)
            self.assertIn(repr(str(release / 'payload')), text)
            self.assertNotIn(str(BASE), text)                                    # never pins the dev tree
        bundle = json.loads((release / 'bundle/bundle.json').read_text())
        self.assertEqual(bundle['source_sha256'], {k[len('imperium/'):]: h for k, h in v['payload_sha256'].items()
                                                   if k.startswith('imperium/')})
        self.assertEqual(v['bundle_checksums_sha256'], hashlib.sha256((release / 'bundle/CHECKSUMS.json').read_bytes()).hexdigest())
        for name, digest in json.loads((release / 'bundle/CHECKSUMS.json').read_text()).items():
            self.assertEqual(hashlib.sha256((release / 'bundle' / name).read_bytes()).hexdigest(), digest, name)
        self.assertEqual(v['extension_id'], bundle['extension_id'])
        self.assertEqual(json.loads((release / 'release.json').read_text()), v)


class LauncherGuardTests(Base):
    def test_payload_structure_tampers_refuse_before_runtime(self):
        self.build()
        release, payload = self.root / 'release', self.root / 'release/payload'
        refused = (1, b'', b'')
        cases = {
            'dotfile': (lambda: (payload / 'ui/.DS_Store').write_bytes(b'x'), lambda: (payload / 'ui/.DS_Store').unlink()),
            'pycache': (lambda: ((payload / 'imperium/__pycache__').mkdir(), (payload / 'imperium/__pycache__/web.cpython-39.pyc').write_bytes(b'x')),
                        lambda: shutil.rmtree(payload / 'imperium/__pycache__')),
            'nested empty dir': (lambda: (payload / 'fixtures/sub').mkdir(), lambda: (payload / 'fixtures/sub').rmdir()),
        }
        for label, (apply, undo) in cases.items():
            apply()
            try:
                self.assertEqual(self.launch(release), refused, label)
            finally:
                undo()
        target = payload / 'fixtures/day.json'; data = target.read_bytes()
        target.unlink(); target.mkdir()                                          # file swapped for a directory
        try:
            self.assertEqual(self.launch(release), refused, 'file->dir')
        finally:
            target.rmdir(); target.write_bytes(data)
        os.chmod(target, 0o600)
        moved = self.root / 'payload-copy'
        payload.rename(moved); payload.symlink_to(moved, target_is_directory=True)  # identical bytes via symlinked base
        try:
            self.assertEqual(self.launch(release), refused, 'symlinked base')
        finally:
            payload.unlink(); moved.rename(payload)
        self.assertFalse(self.config.exists())                                  # no refusal touched private config
        self.assertEqual(self.launch(release)[0], 'started')                     # control: restored release starts
        self.assertFalse((self.config / 'connection.json').exists())

    def test_recorded_accepted_mutations_hardlink_mode_and_extension_bytes(self):
        self.build()
        release, payload = self.root / 'release', self.root / 'release/payload'
        # RECORDED (§64 R1): the guard checks set/type/bytes only. A same-bytes hardlink (shared inode
        # with an outside path), a mode change and edits to bundle/extension/ all still launch.
        outside = self.root / 'outside-alias'
        os.link(payload / 'ui/app.js', outside)
        os.chmod(payload / 'fixtures/syllabus.txt', 0o666)
        manifest = release / 'bundle/extension/manifest.json'
        manifest.write_text(manifest.read_text().replace('"activeTab"', '"activeTab", "tabs"'))
        self.assertEqual(self.launch(release)[0], 'started')
        checks = json.loads((release / 'bundle/CHECKSUMS.json').read_text())
        self.assertNotEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), checks['extension/manifest.json'])  # only review detects it
        with open(outside, 'ab') as alias:
            alias.write(b'//changed through outside alias\n')                   # now payload bytes differ
        self.assertEqual(self.launch(release), (1, b'', b''))


class SnapshotAndPathTests(Base):
    def test_source_read_bounds_symlinked_group_and_cross_file_atomicity(self):
        source = self.copied_source()
        with mock.patch.object(native_setup, 'PROTOTYPE', source):
            big = source / 'fixtures/day.json'; original = big.read_bytes()
            big.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
            with self.assertRaisesRegex(RuntimeFault, '^source-release-assets$'):
                self.build('r1')
            big.write_bytes(original)
            (source / 'ui').rename(source / 'ui-real'); (source / 'ui').symlink_to(source / 'ui-real', target_is_directory=True)
            with self.assertRaisesRegex(RuntimeFault, '^source-release-assets$'):
                self.build('r2')
            (source / 'ui').unlink(); (source / 'ui-real').rename(source / 'ui')
            self.assertFalse((self.root / 'r1').exists() or (self.root / 'r2').exists())
            # RECORDED (§64 R2): files are read one by one; an edit landing mid-snapshot is captured
            # consistently in pins, but the release is not an atomic cut of the tree.
            real, edited = source_release._read, []
            def read(path):
                data = real(path)
                if path.name == '__init__.py' and not edited:
                    edited.append(1); (source / 'ui/app.js').write_bytes(b'// edited during snapshot\n')
                return data
            with mock.patch.object(source_release, '_read', side_effect=read):
                v = self.build('r3')
        self.assertEqual((self.root / 'r3/payload/ui/app.js').read_bytes(), b'// edited during snapshot\n')
        self.assertEqual(v['payload_sha256']['ui/app.js'], hashlib.sha256(b'// edited during snapshot\n').hexdigest())

    def test_destination_and_config_path_relations(self):
        (self.root / 'real-parent').mkdir()
        link = self.root / 'linked-parent'
        link.symlink_to(self.root / 'real-parent', target_is_directory=True)
        cases = [(link / 'release', self.config, 'symlinked parent'),
                 (self.root / 'a', BASE.parent, 'config == source parent'),
                 (self.root / 'b', BASE.parent / 'elsewhere', 'config under source parent'),
                 (self.root / 'c', self.root / 'c/payload', 'config inside release'),
                 (BASE / 'chrome_extension/stage', self.config, 'release inside source group')]
        for dest, config, label in cases:
            with self.assertRaisesRegex(RuntimeFault, '^source-release-path$', msg=label):
                source_release.build_source_release(dest, config, ORIGIN, self.key)
            self.assertFalse(Path(dest).exists(), label)
        # RECORDED (§64 R3): a release nested INSIDE an existing config directory is accepted.
        self.config.mkdir()
        v = self.build('runtime-config/release-inside-config')
        self.assertTrue((self.config / 'release-inside-config/release.json').exists())
        self.assertFalse((self.config / 'connection.json').exists())
        self.assertEqual(v['installation_performed'], False)

    def test_partial_release_without_success_marker_refuses_launcher(self):
        real = source_release._write
        def fail(path, data):
            if path.name == 'release.json':
                raise OSError('PRIVATE_CANARY')
            return real(path, data)
        with mock.patch.object(source_release, '_write', side_effect=fail):
            with self.assertRaises(RuntimeFault) as caught:
                self.build()
        self.assertEqual(str(caught.exception), 'source-release-incomplete')
        self.assertIsNone(caught.exception.__context__)
        release = self.root / 'release'
        self.assertFalse((release / 'release.json').exists())
        self.assertTrue((release / 'README.md').read_text().startswith('# INCOMPLETE'))
        self.assertTrue((release / 'bundle/CHECKSUMS.json').exists())
        # PRIMARY R4 repair: completion record is mandatory, even with a fully pinned child bundle.
        self.assertFalse(self.config.exists())
        self.assertEqual(self.launch(release), (1, b'', b''))
        self.assertFalse(self.config.exists())
        with self.assertRaises(FileExistsError):                                 # exclusive root: no silent retry
            self.build()


if __name__ == '__main__':
    unittest.main()
