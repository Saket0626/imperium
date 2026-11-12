"""Disposable expanded profile; no Chrome, private account or live grant."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import tempfile
import traceback
import unittest
from unittest import mock
from imperium import native_setup, source_setup
from imperium.browser_bridge import encode_frame
from imperium.runtime import RuntimeFault
ORIGIN='https://canvas.example.test'

class SourceSetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.public=native_setup.new_public_key()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-source-stage-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.bundle=self.root/"stage ' $ space";self.config=self.root/'private-runtime'
    def build(self,destination=None):return source_setup.build_source_bundle(str(destination or self.bundle),str(self.config),ORIGIN,self.public)
    def test_closed_profile_exact_checksums_public_identity_and_no_config(self):
        value=self.build();manifest=json.loads((self.bundle/'extension/manifest.json').read_text())
        self.assertEqual(manifest['permissions'],['nativeMessaging','activeTab','scripting','contextMenus'])
        self.assertEqual(manifest['background'],{'service_worker':'source_entry.mjs','type':'module'})
        self.assertEqual(manifest['minimum_chrome_version'],'155')
        self.assertFalse(set(manifest)&{'host_permissions','content_scripts','externally_connectable','optional_permissions'})
        self.assertEqual(value['source_origin'],ORIGIN);self.assertIn('disabled',value['local_consent']);self.assertIn('source_setup.py',value['source_sha256'])
        self.assertIn(json.dumps(ORIGIN),(self.bundle/'extension/source_config.mjs').read_text());self.assertFalse(self.config.exists())
        hashes=json.loads((self.bundle/'CHECKSUMS.json').read_text());files={str(p.relative_to(self.bundle)) for p in self.bundle.rglob('*') if p.is_file()}
        self.assertEqual(set(hashes),files-{'CHECKSUMS.json'})
        for name,digest in hashes.items():
            data=(self.bundle/name).read_bytes();self.assertEqual(hashlib.sha256(data).hexdigest(),digest);self.assertNotIn(b'PRIVATE KEY',data)
        for name in ['native-host','start-imperium']:self.assertEqual((self.bundle/name).stat().st_mode&0o777,0o700)
    def test_bad_origins_refuse_before_staging(self):
        for origin in [None,'','http://canvas.example.test',ORIGIN+'/',ORIGIN+':443',ORIGIN+':8443','https://user@canvas.example.test','https://Canvas.example.test',ORIGIN+'?x',ORIGIN+'\n']:
            with self.assertRaises(RuntimeFault):source_setup.build_source_bundle(str(self.bundle),str(self.config),origin,self.public)
            self.assertFalse(self.bundle.exists())
    def test_existing_destination_preserved_missing_assets_no_stage(self):
        self.bundle.mkdir();sentinel=self.bundle/'sentinel';sentinel.write_text('preserve')
        with self.assertRaises(FileExistsError):self.build()
        self.assertEqual(sentinel.read_text(),'preserve')
        with mock.patch.object(native_setup,'PROTOTYPE',self.root/'missing'):
            with self.assertRaises(RuntimeFault):self.build(self.root/'other')
        self.assertFalse((self.root/'other').exists())
    def test_failed_transform_removes_success_marker_and_sanitizes_context(self):
        original=source_setup._replace
        def refuse(path,data,mode=0o600):
            if path.name=='manifest.json':raise RuntimeError('PRIVATE injected canary')
            return original(path,data,mode)
        with mock.patch.object(source_setup,'_replace',side_effect=refuse):
            try:self.build()
            except RuntimeFault as e:
                self.assertIsNone(e.__context__);self.assertNotIn('PRIVATE injected canary',''.join(traceback.format_exception(type(e),e,e.__traceback__)))
            else:self.fail('unexpected success')
        self.assertFalse((self.bundle/'CHECKSUMS.json').exists());self.assertFalse(self.config.exists())
    def test_partial_failure_discloses_incomplete_after_expanded_manifest(self):
        original=source_setup._replace
        def refuse(path,data,mode=0o600):
            if path.name=='selection_worker.mjs':raise OSError('synthetic asset failure')
            return original(path,data,mode)
        with mock.patch.object(source_setup,'_replace',side_effect=refuse):
            with self.assertRaises(RuntimeFault):self.build()
        self.assertIn('activeTab',json.loads((self.bundle/'extension/manifest.json').read_text())['permissions'])
        self.assertTrue((self.bundle/'README.md').read_text().startswith('# INCOMPLETE'))
        self.assertFalse((self.bundle/'CHECKSUMS.json').exists())
    def test_returned_permissions_mutation_does_not_expand_future_profile(self):
        value=self.build();value['browser_permissions'].append('tabs');other=self.root/'second';fresh=self.build(other)
        self.assertEqual(fresh['browser_permissions'],['nativeMessaging','activeTab','scripting','contextMenus'])
        self.assertEqual(json.loads((other/'extension/manifest.json').read_text())['permissions'],fresh['browser_permissions'])
    def test_generated_entry_registers_both_listeners_and_reads_only_after_context_click(self):
        self.build()
        script=r'''
const assert=require('node:assert/strict');const{pathToFileURL}=require('node:url');
const event=()=>{const s=new Set();return{addListener:f=>s.add(f),removeListener:f=>s.delete(f),fire(...a){for(const f of [...s])f(...a);},s};};
let connections=0,reads=0;const origin='https://canvas.example.test',url=origin+'/course',id='00000000-0000-4000-8000-000000000001';
globalThis.chrome={action:{onClicked:event(),setBadgeText:async()=>{}},contextMenus:{onClicked:event(),update(i,p,cb){assert.equal(this,chrome.contextMenus);cb();},create(p,cb){cb();}},runtime:{onInstalled:event(),connectNative(){connections++;const p={onMessage:event(),onDisconnect:event(),disconnect(){},postMessage(m){p.onMessage.fire(m.type==='selection-hello'?{type:'selection-hello',version:1,session:id,source_origin:origin,lifetime_seconds:300,authority:'preview-only'}:{type:'selection-receipt',session:id,id:m.id,status:'preview-pending',preview_id:id,authority:'preview-only'});}};return p;}},tabs:{query(){throw Error('no query');},get:async n=>({id:n,url})},scripting:{executeScript:async()=>{reads++;return[{frameId:0,documentId:'doc',result:{text:'Synthetic generated bundle',href:url}}];}}};
(async()=>{await import(pathToFileURL(process.argv[1]).href);assert.equal(chrome.action.onClicked.s.size,1);assert.equal(chrome.contextMenus.onClicked.s.size,1);assert.equal(connections+reads,0);chrome.contextMenus.onClicked.fire({menuItemId:'imperium-selected-text-preview',editable:false,frameId:0,pageUrl:url},{id:7,url,incognito:false});for(let n=0;n<50;n++)await Promise.resolve();assert.equal(connections,1);assert.equal(reads,1);process.stdout.write('generated-entry-ok');})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        r=subprocess.run(['node','-e',script,str(self.bundle/'extension/source_entry.mjs')],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(r.stdout,'generated-entry-ok')
    def test_actual_isolated_startup_disabled_source_and_signal_cleanup(self):
        value=self.build();env=dict(os.environ,PYTHONPATH=str(self.root/'poison'),ANTHROPIC_API_KEY='SYNTHETIC-NOT-A-CREDENTIAL')
        p=subprocess.Popen([str(self.bundle/'start-imperium'),str(self.root/'state')],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
        try:
            self.assertTrue(select.select([p.stdout],[],[],5)[0]);url=p.stdout.readline().decode().strip();self.assertRegex(url,r'^http://127\.0\.0\.1:[0-9]+/$')
            port=int(url.rsplit(':',1)[1].rstrip('/'));c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
            try:
                c.request('GET','/');r=c.getresponse();body=r.read().decode();self.assertEqual(r.status,200)
                token=re.search(r'name="imperium-session" content="([^"]+)"',body).group(1)
                c.request('POST','/api',json.dumps({'cmd':'browser-read-status'}),{'Content-Type':'application/json','Origin':url.rstrip('/'),'Sec-Fetch-Site':'same-origin','X-Imperium-Session':token});r=c.getresponse();status=json.loads(r.read())
                self.assertEqual(status['phase'],'disabled');self.assertEqual(status['origin'],ORIGIN)
            finally:c.close()
            native=subprocess.run([str(self.bundle/'native-host'),value['origin']],input=encode_frame({'type':'selection-hello','version':1}),capture_output=True,timeout=5)
            self.assertEqual((native.returncode,native.stdout,native.stderr),(1,b'',b''))
            config=json.loads((self.config/'connection.json').read_text());self.assertNotIn(config['token'],body);self.assertNotIn(config['socket'],body)
            p.send_signal(signal.SIGTERM);out,error=p.communicate(timeout=5);self.assertEqual((p.returncode,out,error),(0,b'',b''));self.assertFalse((self.config/'connection.json').exists());self.assertFalse(Path(config['socket']).exists())
        finally:
            if p.poll() is None:p.kill();p.communicate(timeout=3)
