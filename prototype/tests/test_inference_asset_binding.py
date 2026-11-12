"""Explicit local launch configuration; synthetic files never execute."""
import json,os,tempfile,unittest,http.client,re,select,signal,subprocess
from pathlib import Path
from unittest.mock import patch
from imperium import runtime,source_setup,source_release,native_setup

BASE=Path(__file__).resolve().parents[1]
MANIFEST=(BASE/'evidence/runtime-files.json').read_bytes()

class InferenceAssetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.assets=self.root/'assets';self.assets.mkdir(mode=0o700)
        self.manifest=self.root/'inference-files.json';self.manifest.write_bytes(MANIFEST);self.manifest.chmod(0o600)
    def fake_assets(self):
        pins=json.loads(MANIFEST)
        for name in pins:
            p=self.assets/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'SYNTHETIC NOT EXECUTABLE')
        model=self.assets/'models'/runtime.MODEL_NAME;model.parent.mkdir()
        with model.open('wb') as f:f.truncate(2497280736) # sparse synthetic extent, never a real model
        return lambda p:runtime.MODEL_DIGEST if p==model else pins[str(p.relative_to(self.assets))]
    def test_configuration_starts_nothing_and_paths_are_canonical_owned_and_pinned(self):
        with patch('imperium.runtime.subprocess.Popen') as spawn:
            r=runtime.LocalRuntime(self.assets,self.manifest);self.assertEqual(r.status()['state'],'stopped');spawn.assert_not_called();r.close()
        link=self.root/'alias';link.symlink_to(self.assets,target_is_directory=True)
        for args in [(self.assets,None),(None,self.manifest),('relative',self.manifest),(link,self.manifest)]:
            with self.subTest(args=args):
                with self.assertRaises(runtime.RuntimeFault) as caught:runtime.LocalRuntime(*args)
                self.assertIsNone(caught.exception.__context__)
        self.assets.chmod(0o777)
        with self.assertRaises(runtime.RuntimeFault):runtime.LocalRuntime(self.assets,self.manifest)
        self.assets.chmod(0o700)
        linked=self.root/'manifest-link';linked.symlink_to(self.manifest)
        with self.assertRaises(runtime.RuntimeFault):runtime.LocalRuntime(self.assets,linked)
        self.manifest.write_bytes(MANIFEST+b' ')
        with self.assertRaises(runtime.RuntimeFault):runtime.LocalRuntime(self.assets,self.manifest)
    def test_every_start_rechecks_manifest_binary_and_fixed_model_before_spawn(self):
        digest=self.fake_assets();r=runtime.LocalRuntime(self.assets,self.manifest)
        with patch.object(runtime,'_sha256',side_effect=digest),patch('imperium.runtime.subprocess.Popen') as spawn:
            binary,model=r._verify();self.assertEqual(binary,self.assets/'llama-b11669/llama-server');self.assertEqual(model.name,runtime.MODEL_NAME);spawn.assert_not_called()
            self.manifest.write_bytes(MANIFEST+b' ')
            with self.assertRaises(runtime.RuntimeFault):r._verify()
            self.manifest.write_bytes(MANIFEST)
            target=self.assets/'llama-b11669/llama-server';target.unlink();target.symlink_to(self.manifest)
            with self.assertRaisesRegex(runtime.RuntimeFault,'runtime-path'):r._verify()
        target.unlink();target.write_bytes(b'NOT THE BINARY')
        with self.assertRaisesRegex(runtime.RuntimeFault,'runtime-digest'):r._verify()
        with patch.object(runtime,'_sha256',side_effect=digest):
            model.write_bytes(b'NOT THE MODEL')
            with self.assertRaisesRegex(runtime.RuntimeFault,'model-digest'):r._verify()
        r.close()
    def test_untrusted_manifest_and_invalid_root_refuse_before_staging(self):
        for raw in [b'{}',MANIFEST+b' ',b'\xff',None]:
            with self.assertRaises(runtime.RuntimeFault):runtime.verify_inference_assets(self.assets,raw)
        output=self.root/'uncreated';config=self.root/'config'
        with self.assertRaises(runtime.RuntimeFault):source_setup.build_source_bundle(output,config,'https://canvas.example.test',inference_assets=self.assets,inference_manifest=b'{}')
        self.assertFalse(output.exists());self.assertFalse(config.exists())
    def test_model_directory_alias_cannot_escape_the_declared_asset_root(self):
        digest=self.fake_assets();outside=self.root/'outside'
        (self.assets/'models').rename(outside);(self.assets/'models').symlink_to(outside,target_is_directory=True)
        with patch.object(runtime,'_sha256',side_effect=digest) as hashes:
            with self.assertRaisesRegex(runtime.RuntimeFault,'model-path'):
                runtime.LocalRuntime(self.assets,self.manifest)._verify()
            self.assertEqual(hashes.call_count,42) # Never hash/read the escaped model.
    def test_source_release_binds_manifest_and_root_without_copying_or_starting_model(self):
        digest=self.fake_assets();release=self.root/'release';config=self.root/'config'
        key=native_setup.new_public_key()
        actual=subprocess.Popen
        def only_public_key_validation(args,*a,**kw):
            self.assertEqual(args[0],native_setup.OPENSSL)
            return actual(args,*a,**kw)
        with patch.object(runtime,'_sha256',side_effect=digest),patch('imperium.runtime.subprocess.Popen',side_effect=only_public_key_validation) as spawn:
            value=source_release.build_source_release(release,config,'https://canvas.example.test',key,inference_assets=self.assets)
            self.assertEqual(spawn.call_count,1)
        self.assertEqual((release/'bundle/inference-files.json').read_bytes(),MANIFEST)
        meta=json.loads((release/'bundle/inference.json').read_text());self.assertEqual(meta['asset_root'],str(self.assets));self.assertFalse(meta['automatic_start'])
        self.assertEqual(meta['manifest_sha256'],runtime.RUNTIME_MANIFEST_SHA);self.assertFalse(config.exists())
        self.assertIn('bundle/inference-files.json',value['files_sha256']);self.assertEqual(len(value['payload_sha256']),107)
        self.assertFalse(any(p.suffix=='.gguf' for p in release.rglob('*')))
        self.assertFalse(value['installation_performed']);self.assertFalse(value['permission_issued'])
    def test_generated_isolated_launcher_wires_assets_but_api_cannot_select_paths(self):
        digest=self.fake_assets();release=self.root/'release';config=self.root/'config';state=self.root/'state'
        key=native_setup.new_public_key()
        with patch.object(runtime,'_sha256',side_effect=digest):
            source_release.build_source_release(release,config,'https://canvas.example.test',key,inference_assets=self.assets)
        process=subprocess.Popen([str(release/'bundle/start-imperium'),str(state)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([process.stdout],[],[],8)[0]);url=process.stdout.readline().decode().strip();self.assertRegex(url,r'^http://127\.0\.0\.1:[0-9]+/$')
            port=int(url.rsplit(':',1)[1].rstrip('/'));conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
            try:
                conn.request('GET','/');r=conn.getresponse();html=r.read().decode();self.assertEqual(r.status,200)
                token=re.search(r'name="imperium-session" content="([^"]+)"',html)[1]
                def post(body):
                    conn.request('POST','/api',json.dumps(body),{'Content-Type':'application/json','Origin':url.rstrip('/'),'Sec-Fetch-Site':'same-origin','X-Imperium-Session':token});r=conn.getresponse();return r.status,json.loads(r.read())
                self.assertEqual(post(dict(cmd='model-status'))[1]['state'],'stopped')
                for extra in [dict(inference_assets=str(self.assets)),dict(inference_manifest=str(self.manifest)),dict(destination='https://example.test')]:
                    self.assertEqual(post(dict(cmd='model-start',**extra))[0],400)
                # Fake binary bytes fail verification BEFORE process execution.
                self.assertEqual(post(dict(cmd='model-start'))[1]['state'],'loading')
                for _ in range(30):
                    status=post(dict(cmd='model-status'))[1]
                    if status['state']!='loading':break
                self.assertEqual(status['state'],'error');self.assertEqual(status['reason'],'runtime-digest')
                self.assertEqual(post(dict(cmd='browser-read-status'))[1]['phase'],'disabled')
            finally:conn.close()
            process.send_signal(signal.SIGTERM);out,err=process.communicate(timeout=8);self.assertEqual((process.returncode,out,err),(0,b'',b''));self.assertFalse((config/'connection.json').exists())
        finally:
            if process.poll() is None:process.kill();process.communicate(timeout=3)

if __name__=='__main__':unittest.main()
