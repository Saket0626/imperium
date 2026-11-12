"""Compiled client state machine with a synthetic peer; separate from actual XPC pilot."""
import json,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class PDFClientTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory(prefix='imperium-pdf-client-');cls.binary=Path(cls.temp.name)/'probe'
  result=subprocess.run(['/usr/bin/clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-deprecated-declarations',
   '-I',str(ROOT/'native_app'),'-framework','Foundation','-framework','Security',str(ROOT/'evidence/PDFTextClientProbe.m'),'-o',str(cls.binary)],capture_output=True,text=True,timeout=10)
  if result.returncode:cls.temp.cleanup();raise AssertionError(result.stderr)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def run_case(self,name):
  result=subprocess.run([str(self.binary),name],capture_output=True,text=True,timeout=4)
  self.assertEqual(result.returncode,0,(name,result.returncode,result.stderr,result.stdout))
  return json.loads(result.stdout)
 def test_source_bytes_wait_for_verified_nonce_and_dispatch_once(self):
  for name in ('success','repeat_ready'):
   with self.subTest(name=name):
    result=self.run_case(name);self.assertTrue(result['success']);self.assertEqual(result['extractions'],1)
    self.assertEqual(result['events'],['requirement','resume','prepare','extract'])
 def test_no_grant_bad_peer_bad_nonce_cancel_and_revocation_prevent_payload(self):
  for name in ('no_grant','peer_rejected','wrong_nonce','cancel','revoke_before_extract'):
   with self.subTest(name=name):self.assertEqual(self.run_case(name)['extractions'],0)
 def test_reply_source_schema_authority_and_late_grant_checks_refuse(self):
  for name in ('bad_result','authority','extra','numeric_flag','bad_page','duplicate','revoke_reply'):
   with self.subTest(name=name):self.assertFalse(self.run_case(name)['success'])
 def test_resource_monitor_requires_ready_source_and_actual_child_relationship(self):
  for name in ('early_metric','foreign_metric'):
   with self.subTest(name=name):self.assertFalse(self.run_case(name)['success'])
 def test_owner_release_cancels_before_any_delayed_payload(self):
  result=self.run_case('deallocate');self.assertFalse(result['success']);self.assertEqual(result['extractions'],0)
 def test_no_handshake_reply_times_out_without_payload(self):
  result=self.run_case('timeout');self.assertFalse(result['success']);self.assertEqual(result['extractions'],0)

class PDFEntitlementTests(unittest.TestCase):
 def test_closed_entitlements_and_unentitled_self_refusal_without_grant_changes(self):
  with tempfile.TemporaryDirectory(prefix='imperium-pdf-entitlements-') as directory:
   binary=Path(directory)/'probe'
   result=subprocess.run(['/usr/bin/clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-deprecated-declarations',
    '-I',str(ROOT/'native_app'),'-framework','Foundation','-framework','Security','-framework','PDFKit',
    str(ROOT/'native_app/PDFTextSupervisor.m'),str(ROOT/'evidence/PDFTextEntitlementProbe.m'),'-o',str(binary)],capture_output=True,text=True,timeout=10)
   self.assertEqual(result.returncode,0,result.stderr)
   result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=3)
   self.assertEqual(result.returncode,0,(result.stdout,result.stderr))
