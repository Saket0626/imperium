"""Peer probes for the UNINSTALLED selected-text stage. Disposable copies only.

No Chrome, registration, real Application Support, account, grant or model.
Generated wrappers are run only from disposable stages; loopback/Unix are local.
"""
import ast
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from imperium import native_setup, source_setup
from imperium.runtime import RuntimeFault

ORIGIN = 'https://canvas.example.test'
PROTOTYPE = native_setup.PROTOTYPE
EXEC = ('exec /usr/bin/env -i PATH=/usr/bin:/bin LANG=en_US.UTF-8 /usr/bin/python3 -I -B -c ')
NODE = next((p for p in ('/opt/homebrew/bin/node', '/usr/local/bin/node', shutil.which('node') or '') if p and os.path.exists(p)), None)


class StageBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = native_setup.new_public_key()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='imperium-source-peer-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def build(self, destination, config, origin=ORIGIN):
        return source_setup.build_source_bundle(str(destination), str(config), origin, self.public)


class FailureStageTests(StageBase):
    def test_every_transform_stage_failure_leaves_no_success_marker_or_temporary(self):
        original = source_setup._replace
        calls = []
        def counting(path, data, mode=0o600):
            calls.append(path.name)
            return original(path, data, mode)
        with mock.patch.object(source_setup, '_replace', side_effect=counting):
            self.build(self.root / 'reference', self.root / 'cfg')
        self.assertEqual(len(calls), 17)
        self.assertEqual((calls[0], calls[-1]), ('README.md', 'CHECKSUMS.json'))
        misleading = []
        for stage in range(1, 18):
            destination = self.root / ('stage-%02d' % stage)
            seen = []
            def failing(path, data, mode=0o600, seen=seen, stage=stage):
                seen.append(path.name)
                if len(seen) == stage:
                    raise OSError('PRIVATE synthetic disk failure')
                return original(path, data, mode)
            with mock.patch.object(source_setup, '_replace', side_effect=failing):
                with self.assertRaises(RuntimeFault) as caught:
                    self.build(destination, self.root / 'cfg')
            self.assertIn('source-setup-incomplete', str(caught.exception), stage)
            self.assertFalse((destination / 'CHECKSUMS.json').exists(), stage)
            leftovers = [p.name for p in destination.rglob('*') if p.name.endswith('-source-stage')]
            self.assertEqual(leftovers, [], stage)
            self.assertFalse((self.root / 'cfg').exists(), stage)
            manifest = json.loads((destination / 'extension' / 'manifest.json').read_text())
            readme = (destination / 'README.md').read_text()
            if 'activeTab' in manifest['permissions'] and readme.startswith('# Imperium navigation setup'):
                misleading.append(stage)
            self.assertTrue(readme.startswith('# INCOMPLETE'), stage)
        self.assertEqual(misleading, [])


class QuotingTests(StageBase):
    def test_hostile_paths_survive_shell_and_python_quoting_in_both_wrappers(self):
        hostile = "x ' \" $(touch PWNED) `touch PWNED2` \\ * \n end"
        destination = self.root / ('stage ' + hostile)
        config = self.root / ('cfg ' + hostile)
        value = self.build(destination, config)
        host = json.loads((destination / 'com.imperium.companion.json').read_text())
        self.assertEqual(host['path'], str(destination / 'native-host'))
        self.assertEqual(host['allowed_origins'], [value['origin']])
        expected = {'start-imperium':[str(config), ORIGIN, value['extension_id']],
                    'native-host':[str(config / 'connection.json')]}
        argument = "ARG ' $(touch PWNED3) \n"
        for name, constants in expected.items():
            text = (destination / name).read_text()
            arity=('[ "$#" -eq 1 ] || { [ "$#" -eq 2 ] && [ "$2" = "--owned-readiness" ]; } || exit 2'
                   if name=='start-imperium' else '[ "$#" -eq 1 ] || exit 2')
            self.assertTrue(text.startswith('#!/bin/sh\n'+arity+'\n'+EXEC),name)
            probe = self.root / ('probe-' + name)
            probe.write_text(text.replace(EXEC, "exec /usr/bin/printf '%s\\0' ", 1))
            result = subprocess.run(['/bin/sh', str(probe), argument], cwd=str(self.root),
                                    capture_output=True, timeout=10, env={'PATH':'/usr/bin:/bin'})
            self.assertEqual(result.returncode, 0, result.stderr)
            code, received, tail = result.stdout.decode().split('\0')
            self.assertEqual((received, tail), (argument, ''), name)
            if name=='start-imperium':
                owned=subprocess.run(['/bin/sh',str(probe),argument,'--owned-readiness'],cwd=str(self.root),capture_output=True,timeout=10,env={'PATH':'/usr/bin:/bin'})
                self.assertEqual(owned.returncode,0,owned.stderr)
                self.assertEqual(owned.stdout.decode().split('\0')[1:],[argument,'--owned-readiness',''])
            tree = ast.parse(code)
            strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            for constant in constants:
                self.assertIn(constant, strings, name)
            pinned = [n for n in ast.walk(tree) if isinstance(n, ast.Dict)]
            self.assertEqual(ast.literal_eval(pinned[0]), value['source_sha256'], name)
            for count in ([], ['a', 'b']):
                real = subprocess.run([str(destination / name)] + count, capture_output=True, timeout=5, cwd=str(self.root))
                self.assertEqual((real.returncode, real.stdout, real.stderr), (2, b'', b''), name)
        self.assertEqual(sorted(p.name for p in self.root.glob('PWNED*')), [])
        self.assertFalse(config.exists())


class ProfileTests(StageBase):
    def test_staged_extension_is_closed_byte_identical_and_import_complete(self):
        default = (PROTOTYPE / 'chrome_extension' / 'source_config.mjs').read_bytes()
        destination = self.root / 'stage'
        value = self.build(destination, self.root / 'cfg')
        extension = destination / 'extension'
        staged = {p.name for p in extension.iterdir()}
        self.assertEqual(staged, {'manifest.json', 'worker.mjs', 'controller.mjs', 'source_config.mjs', *source_setup.FILES})
        self.assertFalse(any(name.startswith('test_') for name in staged))
        for name in staged - {'manifest.json', 'source_config.mjs'}:
            self.assertEqual((extension / name).read_bytes(), (PROTOTYPE / 'chrome_extension' / name).read_bytes(), name)
        self.assertEqual((extension / 'source_config.mjs').read_text(),
                         '// Public fixed-origin configuration, not a grant.\nexport const SOURCE_ORIGIN = "https://canvas.example.test";\n')
        self.assertEqual((PROTOTYPE / 'chrome_extension' / 'source_config.mjs').read_bytes(), default)
        self.assertIn(b'SOURCE_ORIGIN = null', default)
        pattern = re.compile(r'''(?:\bfrom\s*|\bimport\s*\(?\s*)['"](\.[^'"]+)['"]''')
        for name in staged:
            if name.endswith('.mjs'):
                for target in pattern.findall((extension / name).read_text()):
                    self.assertIn(Path(target).name, staged, name + ' -> ' + target)
                    self.assertEqual(str(Path(target).parent), '.', name)
        manifest = json.loads((extension / 'manifest.json').read_text())
        self.assertEqual(set(manifest), {'manifest_version', 'name', 'version', 'description', 'minimum_chrome_version',
                                         'permissions', 'action', 'background', 'key'})
        self.assertEqual(manifest['key'], base64.b64encode(self.public).decode('ascii'))
        self.assertEqual(native_setup.extension_id(base64.b64decode(manifest['key'])), value['extension_id'])
        self.assertEqual(manifest['action'], json.loads((PROTOTYPE / 'chrome_extension' / 'manifest.json').read_text())['action'])
        self.assertEqual((manifest['manifest_version'], manifest['version']), (3, '0.0.2'))
        bundle = json.loads((destination / 'bundle.json').read_text())
        self.assertEqual(bundle['browser_permissions'], manifest['permissions'])
        self.assertEqual(bundle['private_key_persisted'], False)
        self.assertNotIn('hasGrant', (extension / 'source_config.mjs').read_text())


class PinnedSourceTests(StageBase):
    def copy(self):
        base = self.root / 'copy-parent' / 'prototype'
        for name in ('imperium', 'chrome_extension'):
            shutil.copytree(str(PROTOTYPE / name), str(base / name), ignore=shutil.ignore_patterns('__pycache__'))
        return base

    def test_copied_source_drift_makes_generated_launchers_fail_closed_silently(self):
        base = self.copy()
        destination, config = self.root / 'stage', self.root / 'config-home' / 'imperium'
        config.parent.mkdir()
        public = base64.b64encode(self.public).decode('ascii')
        build = ('import base64,json,sys\nsys.path.insert(0,sys.argv[1])\nfrom imperium import source_setup\n'
                 'v=source_setup.build_source_bundle(sys.argv[2],sys.argv[3],sys.argv[4],base64.b64decode(sys.argv[5]))\n'
                 'print(json.dumps(v["source_sha256"]))')
        result = subprocess.run([sys.executable, '-I', '-B', '-c', build, str(base), str(destination), str(config), ORIGIN, public],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        pinned = json.loads(result.stdout)
        self.assertEqual(set(pinned), {p.name for p in (base / 'imperium').glob('*.py')})
        package = base / 'imperium'
        web = package / 'web.py'
        original = web.read_bytes()
        mutations = {
            'changed byte': (lambda: web.write_bytes(original + b'\n'), lambda: web.write_bytes(original)),
            'extra module': (lambda: (package / 'extra.py').write_text(''), lambda: (package / 'extra.py').unlink()),
            'non-python entry': (lambda: (package / 'notes.txt').write_text('x'), lambda: (package / 'notes.txt').unlink()),
            'removed module': (lambda: (package / 'source_setup.py').rename(base / 'held.py'),
                               lambda: (base / 'held.py').rename(package / 'source_setup.py')),
        }
        for label, (mutate, restore) in mutations.items():
            mutate()
            try:
                for name, args in (('start-imperium', [str(self.root / ('state-' + label.replace(' ', '-')))]), ('native-host', ['chrome-extension://x/'])):
                    run = subprocess.run([str(destination / name)] + args, capture_output=True, timeout=15, input=b'')
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (1, b'', b''), label + ' ' + name)
                self.assertFalse(config.exists(), label)
                self.assertFalse((self.root / ('state-' + label.replace(' ', '-'))).exists(), label)
            finally:
                restore()
        # Control: the restored, exactly pinned copy starts, serves loopback and cleans up on SIGTERM.
        process = subprocess.Popen([str(destination / 'start-imperium'), str(self.root / 'state-control')],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([process.stdout], [], [], 10)[0], 'control did not start')
            self.assertRegex(process.stdout.readline().decode().strip(), r'^http://127\.0\.0\.1:[0-9]+/$')
            self.assertTrue((config / 'connection.json').exists())
            process.send_signal(signal.SIGTERM)
            out, error = process.communicate(timeout=10)
            self.assertEqual((process.returncode, out, error), (0, b'', b''))
            self.assertFalse((config / 'connection.json').exists())
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)


@unittest.skipIf(NODE is None, 'installed Node not found')
class GeneratedEntryTests(StageBase):
    def test_generated_entry_degrades_safely_and_its_predicate_is_dispatch_lifetime_only(self):
        destination = self.root / 'stage'
        self.build(destination, self.root / 'cfg')
        script = r'''
const assert=require('node:assert/strict');const{pathToFileURL}=require('node:url');
const unhandled=[];process.on('unhandledRejection',r=>unhandled.push(r));
const event=()=>{const s=new Set();return{s,addListener:f=>s.add(f),removeListener:f=>s.delete(f),fire(...a){for(const f of [...s])f(...a);}};};
const origin='https://canvas.example.test',url=origin+'/course',uuid='00000000-0000-4000-8000-000000000001';
const counts={connect:0,read:0,selection:0};
function fake(){
  let release=null;const f={hold:false,release:()=>release?.()};
  f.contextMenus={onClicked:event(),
    update(id,p,cb){if(this!==f.contextMenus)throw Error('detached receiver');cb();},
    create(p,cb){if(this!==f.contextMenus)throw Error('detached receiver');cb();}};
  f.action={onClicked:event(),setBadgeText:async()=>{}};
  f.runtime={onInstalled:event(),get lastError(){return undefined;},connectNative(){counts.connect++;const p={onMessage:event(),onDisconnect:event(),disconnect(){},
    postMessage(m){if(m.type==='selection')counts.selection++;
      p.onMessage.fire(m.type==='selection-hello'?{type:'selection-hello',version:1,session:uuid,source_origin:origin,lifetime_seconds:300,authority:'preview-only'}
        :{type:'selection-receipt',session:uuid,id:m.id,status:'preview-pending',preview_id:uuid,authority:'preview-only'});}};return p;}};
  f.tabs={query(){throw Error('no query');},get:async n=>({id:n,url})};
  f.scripting={executeScript:async()=>{counts.read++;if(f.hold)await new Promise(r=>{release=r;});return[{frameId:0,documentId:'doc',result:{text:'Synthetic',href:url}}];}};
  return f;
}
const flush=async()=>{for(let n=0;n<60;n++)await Promise.resolve();};
const click=f=>f.contextMenus.onClicked.fire({menuItemId:'imperium-selected-text-preview',editable:false,frameId:0,pageUrl:url},{id:7,url,incognito:false});
(async()=>{
  // Ambient chrome WITHOUT contextMenus/onInstalled: import must not throw; navigation still installs.
  globalThis.chrome={action:{onClicked:event(),setBadgeText:async()=>{}},runtime:{connectNative(){counts.connect++;return{};}}};
  const entry=await import(pathToFileURL(process.argv[1]).href);
  assert.equal(chrome.action.onClicked.s.size,1);assert.equal(counts.connect,0);
  for(const sourceOrigin of [null,origin+':8443','http://canvas.example.test',origin+'/',origin+':443']){
    const f=fake();assert.equal(entry.installSourceProfile({chrome:f,sourceOrigin}),null,String(sourceOrigin));
    assert.equal(f.contextMenus.onClicked.s.size+f.runtime.onInstalled.s.size,0,String(sourceOrigin));
  }
  // Strict-receiver fake: setup works; the entry never registers the toolbar for source.
  const f=fake();const worker=entry.installSourceProfile({chrome:f,sourceOrigin:origin,newId:()=>uuid});
  assert.ok(worker);assert.equal(worker.status().menu,'ready');assert.equal(f.action.onClicked.s.size,0);
  // The internal predicate holds only while this gesture dispatch is active.
  f.hold=true;click(f);await flush();assert.equal(counts.read,1);
  assert.equal(worker.status().gesture,'active');
  worker.cancel();f.release();await flush();
  assert.equal(counts.selection,0);assert.equal(worker.status().gesture,'idle');
  f.hold=false;click(f);await flush();                      // uuid reused by the injected newId
  assert.equal(counts.read,1);assert.equal(counts.selection,0);
  worker.close();click(f);await flush();assert.equal(counts.read,1);
  await new Promise(r=>setImmediate(r));assert.deepEqual(unhandled,[]);
  process.stdout.write('peer-entry-ok');
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''
        result = subprocess.run([NODE, '-e', script, str(destination / 'extension' / 'source_entry.mjs')],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'peer-entry-ok')


if __name__ == '__main__':
    unittest.main()
