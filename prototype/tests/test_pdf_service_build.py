"""Exact unsigned XPC packaging. No service launch, key lookup or account access."""
import hashlib,json,plistlib,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools import build_pdf_service as builder
ROOT=Path(__file__).resolve().parents[1]
PINS=ROOT/'evidence/pdf-xpc-source-inputs.json'
class PDFServiceBuildTests(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory(prefix='imperium-pdf-build-');self.addCleanup(temp.cleanup)
  self.root=Path(temp.name).resolve();self.destination=self.root/'Parser.xpc'
  self.pins=json.loads(PINS.read_text())
 def build(self,**fields):return builder.build(fields.get('destination',self.destination),fields.get('identifier','org.example.assistant'),fields.get('team','ABCDEFGHIJ'),fields.get('pins',self.pins))
 def test_actual_unsigned_build_has_exact_sandbox_and_publisher_without_activation(self):
  result=self.build();self.assertFalse(result['signing_performed']);self.assertFalse(result['installation_performed']);self.assertFalse(result['runtime_activation'])
  self.assertEqual(result['entitlements'],{'com.apple.security.app-sandbox':True})
  info=plistlib.loads((self.destination/'Contents/Info.plist').read_bytes())
  self.assertEqual(info['CFBundleIdentifier'],'org.example.assistant.pdf-text')
  self.assertIn('anchor apple generic',info['ImperiumClientRequirement']);self.assertIn('ABCDEFGHIJ',info['ImperiumClientRequirement'])
  self.assertTrue((self.destination/'Contents/Resources/complete.json').is_file())
  self.assertFalse((self.destination/'Contents/Resources/INCOMPLETE.txt').exists())
  self.assertTrue((self.destination/'Contents/MacOS/PDFTextService').is_file())
  self.assertFalse((self.destination/'Contents/_CodeSignature').exists())
  self.assertTrue((self.destination/'Contents/Helpers/PDFTextWorker').is_file())
  worker=plistlib.loads((self.destination/'Contents/Resources/worker-entitlements.plist').read_bytes())
  self.assertEqual(worker,{'com.apple.security.app-sandbox':True,'com.apple.security.inherit':True})
 def test_changed_or_incomplete_pins_refuse_before_output_or_compiler(self):
  for pins in ({},dict(self.pins,extra='0'*64),dict(self.pins,**{'native_app/PDFTextCore.m':'0'*64})):
   with self.subTest(pins=len(pins)),patch.object(builder.subprocess,'run') as run:
    with self.assertRaises(ValueError):self.build(pins=pins)
    run.assert_not_called();self.assertFalse(self.destination.exists())
 def test_parent_identifier_and_team_are_explicit_closed_values(self):
  for fields in (dict(identifier=''),dict(identifier='org.example" or true'),dict(team=''),dict(team='personal'),dict(team='A'*11)):
   with self.subTest(fields=fields),self.assertRaises(ValueError):self.build(**fields)
  self.assertFalse(self.destination.exists())
 def test_existing_destination_is_preserved(self):
  self.destination.mkdir();canary=self.destination/'keep';canary.write_text('keep')
  with self.assertRaises(ValueError):self.build()
  self.assertEqual(canary.read_text(),'keep')
 def test_symlinked_destination_parent_refuses(self):
  target=self.root/'target';target.mkdir();link=self.root/'link';link.symlink_to(target,target_is_directory=True)
  with self.assertRaises((ValueError,OSError)):self.build(destination=link/'Parser.xpc')
  self.assertFalse((target/'Parser.xpc').exists())
 def test_compile_failure_has_no_completion_marker(self):
  with patch.object(builder.subprocess,'run',side_effect=subprocess.CalledProcessError(1,['clang'])):
   with self.assertRaises(subprocess.CalledProcessError):self.build()
  self.assertTrue((self.destination/'Contents/Resources/INCOMPLETE.txt').exists())
  self.assertFalse((self.destination/'Contents/Resources/complete.json').exists())
 def test_helper_requirement_pins_signature_identifier_team_and_entitlement(self):
  requirement=builder.helper_requirement('org.example.assistant','ABCDEFGHIJ','a'*40)
  self.assertIn('org.example.assistant.pdf-text',requirement);self.assertIn('cdhash H"'+'a'*40+'"',requirement)
  self.assertIn('app-sandbox',requirement)
  with self.assertRaises(ValueError):builder.helper_requirement('org.example.assistant','ABCDEFGHIJ','A'*40)
 def test_pdf_sources_remain_outside_ordinary_native_build_inputs(self):
  from tools.build_native_shell import SOURCE_FILES
  self.assertTrue(set(builder.SOURCE_FILES).isdisjoint(SOURCE_FILES))

class PDFWorkerSealTests(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory(prefix='imperium-pdf-seal-');self.addCleanup(temp.cleanup)
  self.root=Path(temp.name).resolve();self.destination=self.root/'Parser.xpc'
  pins=json.loads(PINS.read_text())
  # Compile once per test: exercise real file inventory and post-build checks.
  self.build=builder.build(self.destination,'org.example.assistant','ABCDEFGHIJ',pins)
  self.receipt=self.destination/'Contents/Resources/complete.json'
  self.review=hashlib.sha256(self.receipt.read_bytes()).hexdigest()
  self.worker=self.destination/'Contents/Helpers/PDFTextWorker'
  self.worker_hash=hashlib.sha256(self.worker.read_bytes()).hexdigest()
  self.info=self.destination/'Contents/Info.plist'
  self.original=self.info.read_bytes()
 def seal(self,**kw):
  return builder.seal_worker(kw.get('destination',self.destination),kw.get('identifier','org.example.assistant'),kw.get('team','ABCDEFGHIJ'),kw.get('review',self.review),kw.get('worker_hash',self.worker_hash))
 def test_unsealed_requirement_is_inert_and_reviewed_seal_has_exact_worker_hash(self):
  self.assertIn('cdhash H"'+'0'*40+'"',plistlib.loads(self.original)['ImperiumWorkerRequirement'])
  with patch.object(builder,'_signed_worker',return_value='a'*40) as verify:
   result=self.seal()
  verify.assert_called_once_with(self.worker,'org.example.assistant','ABCDEFGHIJ')
  self.assertIn('anchor apple generic',result['worker_requirement']);self.assertIn('cdhash H"'+'a'*40+'"',result['worker_requirement'])
  self.assertEqual(plistlib.loads(self.info.read_bytes())['ImperiumWorkerRequirement'],result['worker_requirement'])
  self.assertEqual(self.worker.read_bytes(),(self.destination/'Contents/Helpers/PDFTextWorker').read_bytes())
  self.assertEqual(hashlib.sha256(self.worker.read_bytes()).hexdigest(),self.worker_hash)
  for name,digest in result['files_sha256'].items():self.assertEqual(hashlib.sha256((self.destination/name).read_bytes()).hexdigest(),digest)
  self.assertFalse(result['signing_performed']);self.assertFalse(result['runtime_activation'])
  with self.assertRaises(ValueError):self.seal()
 def test_refusals_do_not_mutate_info_or_call_signer(self):
  for fields in (dict(review='0'*64),dict(worker_hash='0'*64),dict(identifier='org.other.owner'),dict(team='KLMNOPQRST')):
   with self.subTest(fields=fields),patch.object(builder,'_signed_worker') as verifier:
    with self.assertRaises(ValueError):self.seal(**fields)
    verifier.assert_not_called();self.assertEqual(self.info.read_bytes(),self.original)
 def test_extra_file_changed_source_and_enclosing_signature_refuse(self):
  extra=self.destination/'Contents/unreviewed';extra.write_text('x')
  with self.assertRaises(ValueError):self.seal()
  extra.unlink()
  signed=self.destination/'Contents/_CodeSignature';signed.mkdir()
  with self.assertRaises(ValueError):self.seal()
  signed.rmdir()
  source=self.destination/'Contents/Resources/source/PDFTextCore.m';source.write_text('changed')
  with self.assertRaises(ValueError):self.seal()
  self.assertEqual(self.info.read_bytes(),self.original)
 def test_real_unprovisioned_worker_cannot_be_sealed_as_publisher(self):
  with self.assertRaises(subprocess.CalledProcessError):self.seal()
  self.assertEqual(self.info.read_bytes(),self.original)
  self.assertFalse((self.destination/'Contents/Resources/worker-seal.json').exists())
 def test_worker_or_other_file_change_during_verification_refuses(self):
  def change(*args):self.worker.write_bytes(b'changed');return 'a'*40
  with patch.object(builder,'_signed_worker',side_effect=change):
   with self.assertRaises(ValueError):self.seal()
  self.assertEqual(self.info.read_bytes(),self.original)
 def test_entitlement_inspection_rejects_network_and_wrong_publisher_metadata(self):
  def result(out=b'',err=b''):return subprocess.CompletedProcess([],0,out,err)
  variants=[dict(builder.WORKER_ENTITLEMENTS,**{'com.apple.security.network.client':True}),
   dict(builder.WORKER_ENTITLEMENTS,**{'com.apple.developer.team-identifier':'KLMNOPQRST'}),
   dict(builder.WORKER_ENTITLEMENTS,**{'com.apple.security.inherit':1}),{}]
  for ent in variants:
   with self.subTest(ent=ent),patch.object(builder.subprocess,'run',side_effect=[result(),result(err=b'CDHash='+b'a'*40+b'\n'),result(plistlib.dumps(ent))]):
    with self.assertRaises(ValueError):builder._signed_worker(self.worker,'org.example.assistant','ABCDEFGHIJ')
 def test_inspector_is_read_only_and_requires_unambiguous_cdhash(self):
  good=subprocess.CompletedProcess([],0,b'',b'CDHash='+b'a'*40+b'\n')
  ent=subprocess.CompletedProcess([],0,plistlib.dumps(builder.WORKER_ENTITLEMENTS),b'')
  with patch.object(builder.subprocess,'run',side_effect=[good,good,ent]) as run:
   self.assertEqual(builder._signed_worker(self.worker,'org.example.assistant','ABCDEFGHIJ'),'a'*40)
  self.assertTrue(all('--sign' not in c.args[0] for c in run.call_args_list))
  for raw in (b'',b'CDHash='+b'a'*40+b'\nCDHash='+b'b'*40+b'\n'):
   with patch.object(builder.subprocess,'run',side_effect=[good,subprocess.CompletedProcess([],0,b'',raw)]):
    with self.assertRaises(ValueError):builder._signed_worker(self.worker,'org.example.assistant','ABCDEFGHIJ')
 def test_interrupted_seal_stays_marked_and_refuses_retry(self):
  original_write=builder._write
  def interrupt(path,raw,*args,**kwargs):
   if path.name=='worker-seal.json':raise OSError('synthetic receipt write failure')
   return original_write(path,raw,*args,**kwargs)
  with patch.object(builder,'_signed_worker',return_value='a'*40),patch.object(builder,'_write',side_effect=interrupt):
   with self.assertRaises(OSError):self.seal()
  self.assertTrue((self.destination/'Contents/Resources/SEAL-INCOMPLETE.txt').is_file())
  self.assertFalse((self.destination/'Contents/Resources/worker-seal.json').exists())
  with patch.object(builder,'_signed_worker') as verifier:
   with self.assertRaises(ValueError):self.seal()
   verifier.assert_not_called()
 def test_other_input_mutation_during_verification_refuses_before_info_change(self):
  def change(*args):
   (self.destination/'Contents/Resources/source/PDFTextClient.m').write_bytes(b'changed')
   return 'a'*40
  with patch.object(builder,'_signed_worker',side_effect=change):
   with self.assertRaises(ValueError):self.seal()
  self.assertEqual(self.info.read_bytes(),self.original)
  self.assertFalse((self.destination/'Contents/Resources/SEAL-INCOMPLETE.txt').exists())
 def test_wrong_worker_signature_failure_is_preserved_without_mutation(self):
  for error in (subprocess.TimeoutExpired(['codesign'],5),subprocess.CalledProcessError(1,['codesign']),ValueError('bad entitlement')):
   with self.subTest(error=type(error).__name__),patch.object(builder,'_signed_worker',side_effect=error):
    with self.assertRaises(type(error)):self.seal()
    self.assertEqual(self.info.read_bytes(),self.original)
