"""Fixed-payload gate only; disposable releases, never retained state or spawn."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from imperium import source_release,native_setup
from tools.owned_runtime import verified_launcher,verified_retained_launcher
from tools import state_preflight

ROOT=Path(__file__).resolve().parents[1]

class RetainedReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.public=native_setup.new_public_key()
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix='imperium-retained-policy-');self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve();self.release=self.root/'release';self.config=self.root/'config'
        source_release.build_source_release(self.release,self.config,'https://utdallas.instructure.com',self.public)
        self.historical_policy = (state_preflight.PAYLOAD_POLICY_FILE, state_preflight.PAYLOAD_POLICY_SHA)
        from tests.retained_fixture import activate
        activate(self,self.root)
    def digest(self):return hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
    def rereview(self,changed=None,remove=None):
        # Simulates a NEW externally reviewed record; policy must still refuse it.
        record=json.loads((self.release/'release.json').read_text())
        if changed:
            path=self.release/'payload'/changed;path.write_bytes(path.read_bytes()+b'\n')
            h=hashlib.sha256(path.read_bytes()).hexdigest();record['payload_sha256'][changed]=h;record['files_sha256']['payload/'+changed]=h
        if remove:
            (self.release/'payload'/remove).unlink();del record['payload_sha256'][remove];del record['files_sha256']['payload/'+remove]
        (self.release/'release.json').write_text(json.dumps(record));return self.digest()
    def test_current_full_payload_verifies_without_state_or_spawn(self):
        before={str(p.relative_to(self.release)):p.read_bytes() for p in self.release.rglob('*') if p.is_file()}
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            self.assertEqual(verified_retained_launcher(self.release,self.digest()),self.release/'bundle/start-imperium')
            spawn.assert_not_called()
        self.assertEqual(before,{str(p.relative_to(self.release)):p.read_bytes() for p in self.release.rglob('*') if p.is_file()})
        self.assertFalse(self.config.exists());self.assertEqual(set(p.name for p in self.root.iterdir()),{'release','synthetic-retained-policy.json'})
    def test_product_policy_still_refuses_current_release_before_state_access(self):
        policy_file, policy_sha = self.historical_policy
        with patch.multiple(state_preflight, PAYLOAD_POLICY_FILE=policy_file, PAYLOAD_POLICY_SHA=policy_sha):
            with self.assertRaises(ValueError):
                verified_retained_launcher(self.release,self.digest())
        self.assertFalse(self.config.exists())

    def test_reviewed_mixed_old_web_refuses_but_ordinary_contract_preserved(self):
        digest=self.rereview(changed='imperium/web.py')
        self.assertEqual(verified_launcher(self.release,digest),self.release/'bundle/start-imperium')
        with self.assertRaises(ValueError):verified_retained_launcher(self.release,digest)
    def test_reviewed_mixed_ui_refuses(self):
        digest=self.rereview(changed='ui/app.js')
        self.assertEqual(verified_launcher(self.release,digest),self.release/'bundle/start-imperium')
        with self.assertRaises(ValueError):verified_retained_launcher(self.release,digest)
    def test_other_payload_change_and_missing_payload_refuse(self):
        for changed,remove in [('fixtures/day.json',None),(None,'ui/pcm-capture.js')]:
            with self.subTest(changed=changed,remove=remove):
                digest=self.rereview(changed,remove)
                self.assertEqual(verified_launcher(self.release,digest),self.release/'bundle/start-imperium')
                with self.assertRaises(ValueError):verified_retained_launcher(self.release,digest)
    def test_extra_reviewed_payload_file_refuses(self):
        target=self.release/'payload/fixtures/unknown.txt';target.write_bytes(b'synthetic');target.chmod(0o600)
        record=json.loads((self.release/'release.json').read_text());h=hashlib.sha256(target.read_bytes()).hexdigest()
        record['payload_sha256']['fixtures/unknown.txt']=h;record['files_sha256']['payload/fixtures/unknown.txt']=h
        (self.release/'release.json').write_text(json.dumps(record));digest=self.digest()
        self.assertEqual(verified_launcher(self.release,digest),self.release/'bundle/start-imperium')
        with self.assertRaises(ValueError):verified_retained_launcher(self.release,digest)
    def test_policy_hash_refuses_before_candidate_release_open(self):
        with patch.object(state_preflight,'PAYLOAD_POLICY_SHA','0'*64),patch('tools.owned_runtime._verified_launcher') as verify:
            with self.assertRaises(ValueError):verified_retained_launcher(self.root/'nonexistent','0'*64)
            verify.assert_not_called()
    def test_external_record_and_actual_file_checks_still_required(self):
        with self.assertRaises(ValueError):verified_retained_launcher(self.release,'0'*64)
        digest=self.digest();p=self.release/'payload/ui/app.js';p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaises(ValueError):verified_retained_launcher(self.release,digest)
    def test_policy_full_set_includes_api_ui_and_all_payload_groups(self):
        raw=(ROOT/state_preflight.PAYLOAD_POLICY_FILE).read_bytes();policy=json.loads(raw)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),state_preflight.PAYLOAD_POLICY_SHA)
        expected={d+'/'+n:hashlib.sha256((ROOT/d/n).read_bytes()).hexdigest() for d,names in [('imperium',source_release.PYTHON_FILES),('ui',source_release.UI_FILES),('fixtures',source_release.FIXTURE_FILES),('chrome_extension',source_release.EXTENSION_FILES)] for n in names}
        self.assertEqual(policy['payload_sha256'],expected);self.assertEqual(len(expected),107)
        self.assertIn('imperium/web.py',expected);self.assertIn('ui/app.js',expected)

if __name__=='__main__':unittest.main()
