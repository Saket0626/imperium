"""Native package identity gate; synthetic Security seam and real unsigned refusal."""
import json,plistlib,subprocess,tempfile,unittest
from pathlib import Path
from tools.build_pdf_service import publisher_requirement,worker_requirement
ROOT=Path(__file__).resolve().parents[1]
class PDFPackageTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory(prefix='imperium-pdf-package-');cls.root=Path(cls.temp.name).resolve();cls.binary=cls.root/'probe'
  p=subprocess.run(['/usr/bin/clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-deprecated-declarations','-I',str(ROOT/'native_app'),'-framework','Foundation','-framework','Security',str(ROOT/'evidence/PDFPackageProbe.m'),str(ROOT/'native_app/PDFTextClient.m'),'-o',str(cls.binary)],capture_output=True,text=True,timeout=15)
  if p.returncode:cls.temp.cleanup();raise AssertionError(p.stderr)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def run_case(self,mode):
  with tempfile.TemporaryDirectory(dir=self.root) as directory:
   app=Path(directory)/'Owner.app';bundle=app/'Contents/XPCServices/org.example.assistant.pdf-text.xpc';helper=bundle/'Contents/Helpers';helper.mkdir(parents=True);(helper/'PDFTextWorker').write_bytes(b'x')
   info=dict(CFBundleIdentifier='org.example.assistant.pdf-text',ImperiumClientRequirement=publisher_requirement('org.example.assistant','ABCDEFGHIJ'),ImperiumWorkerRequirement=worker_requirement('org.example.assistant','ABCDEFGHIJ','b'*40))
   if mode=='wrong_info':info['ImperiumWorkerRequirement']=worker_requirement('org.example.assistant','ABCDEFGHIJ','c'*40)
   (bundle/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
   if mode=='incomplete':
    resources=bundle/'Contents/Resources';resources.mkdir();(resources/'SEAL-INCOMPLETE.txt').write_text('incomplete')
   if mode=='symlink':
    link=app.parent/'alias.app';link.symlink_to(app,target_is_directory=True);app=link
   p=subprocess.run([str(self.binary),mode,str(app)],capture_output=True,text=True,timeout=3)
   self.assertEqual(p.returncode,0,(mode,p.stderr,p.stdout));return json.loads(p.stdout)
 def test_reviewed_owner_helper_and_worker_produce_only_connection_description(self):
  value=self.run_case('success');self.assertTrue(value['accepted']);self.assertEqual(value['checks'],3)
 def test_wrong_owner_peer_hash_entitlement_or_seal_refuses(self):
  for mode in ('bad_owner','bad_helper','bad_worker','helper_hash','worker_hash','service_network','worker_files','worker_inherit_number','wrong_info','incomplete','zero_hash','symlink'):
   with self.subTest(mode=mode):self.assertFalse(self.run_case(mode)['accepted'])
 def test_actual_unsigned_owner_refuses_without_launch_or_grant(self):
  with tempfile.TemporaryDirectory(dir=self.root) as directory:
   binary=Path(directory)/'actual';source=Path(directory)/'main.m'
   app=Path(directory)/'Unsigned.app';nested=app/'Contents/XPCServices/org.example.assistant.pdf-text.xpc/Contents/Helpers';nested.mkdir(parents=True);(nested/'PDFTextWorker').write_bytes(b'x')
   source.write_text('#import "PDFTextPackage.h"\nint main(int argc,const char *argv[]){if(argc!=2)return 2;@autoreleasepool{return [ImperiumPDFTextPackage verifyOwnerBundle:[NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[1]]] identifier:@"org.example.assistant" team:@"ABCDEFGHIJ" helperCDHash:@"'+'a'*40+'" workerCDHash:@"'+'b'*40+'"]?1:0;}}')
   p=subprocess.run(['/usr/bin/clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-deprecated-declarations','-I',str(ROOT/'native_app'),'-framework','Foundation','-framework','Security',str(ROOT/'native_app/PDFTextPackage.m'),str(ROOT/'native_app/PDFTextClient.m'),str(source),'-o',str(binary)],capture_output=True,text=True,timeout=15)
   self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(subprocess.run([str(binary),str(app)],timeout=3).returncode,0)
 def test_actual_owned_worker_limits_prevent_regular_write_and_core_dump(self):
  with tempfile.TemporaryDirectory(dir=self.root) as directory:
   binary=Path(directory)/'limits'
   p=subprocess.run(['/usr/bin/clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-deprecated-declarations','-I',str(ROOT/'native_app'),'-framework','Foundation','-framework','Security',str(ROOT/'evidence/PDFWorkerLimitsProbe.m'),'-o',str(binary)],capture_output=True,text=True,timeout=15)
   self.assertEqual(p.returncode,0,p.stderr)
   p=subprocess.run([str(binary)],capture_output=True,text=True,timeout=3);self.assertEqual(p.returncode,0,p.stderr)
   self.assertTrue(json.loads(p.stdout)['regular_write_refused'])
