"""Synthetic browser claims, disposable stores; no real page/account."""
import copy,json,sqlite3,subprocess,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,Rejected,database
from imperium.browser_selection import validate_browser_selection,BrowserSelectionFault,BrowserSelectionStore,BrowserSelectionSession
from imperium.selected_uploads import SelectedUploads

def packet():
 return {'version':1,'kind':'browser-selection','text':'Synthetic professor: contact@example.test\nHomework11: synthetic question.',
 'source':{'url':'https://canvas.example.test/courses/12','tab_id':7,'document_id':'doc','received_at_ms':123},'authority':'read-only-source','page':'unverified'}

class BrowserSelectionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='imperium-browser-selection-');self.broker=Broker(self.tmp.name);self.clock=100
  self.session=BrowserSelectionSession(self.broker,clock=lambda:self.clock)
 def tearDown(self):self.session.close();self.tmp.cleanup()
 def test_validated_copy_and_node_interop(self):
  p=packet();r=validate_browser_selection(p);p['source']['url']='https://other.example.test/'
  self.assertEqual(r.claims(),packet());r.claims()['text']='changed';self.assertEqual(r.content,packet()['text'].encode())
  module=(Path(__file__).resolve().parents[1]/'chrome_extension/selected_text.mjs').as_uri()
  code="import {normalizeSelection} from "+json.dumps(module)+";console.log(JSON.stringify(normalizeSelection({text:'é😀\\nSynthetic'},{tabId:7,documentId:'doc',url:'https://canvas.example.test/x?token=CANARY#secret',receivedAtMs:100})));"
  raw=subprocess.run(['node','--input-type=module','-e',code],capture_output=True,text=True,check=True)
  value=json.loads(raw.stdout);self.assertEqual(validate_browser_selection(value).content,'é😀\nSynthetic'.encode());self.assertNotIn('CANARY',str(value))
 def test_closed_schema_and_bounds(self):
  mutations=[lambda p:p.update(extra=True),lambda p:p.update(version=True),lambda p:p.update(page='verified'),lambda p:p.update(authority='send'),lambda p:p.update(text='\ud800'),lambda p:p.update(text='\0'),lambda p:p.update(text=' '),lambda p:p.update(text='é'*4097),lambda p:p['source'].update(tab_id=True),lambda p:p['source'].update(received_at_ms=2**53),lambda p:p['source'].update(document_id='d\n'),lambda p:p['source'].update(extra='authority')]
  for url in ['http://canvas.example.test/','https://user@canvas.example.test/','https://canvas.example.test/x?CANARY','https://canvas.example.test/x#CANARY','https://canvas.example.test:443/','https://canvas.example.test:bad/','https://canvas.example.test/\nCANARY','https://canvas.example.test/é','https://canvas.example.test','https://evil\\@canvas.example.test/']:
   mutations.append(lambda p,url=url:p['source'].update(url=url))
  for mutate in mutations:
   p=packet();mutate(p)
   with self.assertRaises(BrowserSelectionFault) as caught:validate_browser_selection(p)
   self.assertEqual(str(caught.exception),'browser-selection-refused');self.assertIsNone(caught.exception.__cause__)
  p=packet();p['text']='é'*4096;self.assertEqual(len(validate_browser_selection(p).content),8192)
 def test_preview_inert_then_exact_source_receipt_and_provenance(self):
  p=self.session.prepare(packet())
  with database(self.broker.task_path) as db:
   for t in ('grants','sources','source_acquisitions','selected_uploads'):self.assertEqual(db.execute('SELECT count(*) FROM '+t).fetchone()[0],0)
  p['packet']['text']='MUTATED';result=self.session.confirm(p['id'],True,True);self.assertTrue(result['eligible'])
  self.assertEqual(self.broker.source_snapshot(result['source_id']).content,packet()['text'].encode())
  self.assertTrue(SelectedUploads(self.broker).receipt(p['id'])['eligible']);self.assertEqual(self.broker.effects(),[])
  with database(self.broker.task_path) as db:metadata=json.loads(db.execute('SELECT metadata FROM source_acquisitions').fetchone()[0])
  self.assertEqual(metadata['browser_claims'],packet()['source']);self.assertEqual(metadata['page'],'unverified')
  self.assertNotIn(packet()['text'],str(SelectedUploads(self.broker).inspect()))
  with self.assertRaises(BrowserSelectionFault):self.session.confirm(p['id'],True,True)
 def test_atomic_write_rollback(self):
  p=self.session.prepare(packet())
  with database(self.broker.task_path) as db:db.execute("CREATE TRIGGER browser_fail BEFORE INSERT ON selected_uploads BEGIN SELECT RAISE(ABORT,'synthetic-fault'); END")
  with self.assertRaises(sqlite3.IntegrityError):self.session.confirm(p['id'],True,True)
  with database(self.broker.task_path) as db:
   for t in ('grants','sources','source_acquisitions','selected_uploads'):self.assertEqual(db.execute('SELECT count(*) FROM '+t).fetchone()[0],0)
 def test_replay_provenance_and_forget_no_resurrection(self):
  store=BrowserSelectionStore(self.broker);identity=str(uuid.uuid4());p=packet();result=store.admit(identity,p,True,True)
  self.assertTrue(store.admit(identity,p,True,True)['idempotent'])
  for field,value in [('url','https://canvas.example.test/different'),('document_id','doc2'),('received_at_ms',124)]:
   changed=copy.deepcopy(p);changed['source'][field]=value
   with self.assertRaises(BrowserSelectionFault):store.admit(identity,changed,True,True)
  store.selected.forget(identity);self.assertFalse(store.admit(identity,p,True,True)['eligible'])
  with self.assertRaises(Rejected):self.broker.source_snapshot(result['source_id'])
 def test_host_expiry_rollback_cancel_and_preview_replacement(self):
  for delta,ok in [(59.999,True),(60,False),(60.001,False),(-1,False)]:
   p=self.session.prepare(packet());self.clock+=delta
   if ok:self.assertTrue(self.session.confirm(p['id'],True,True)['eligible'])
   else:
    with self.assertRaises(BrowserSelectionFault):self.session.confirm(p['id'],True,True)
   self.clock+=1000;self.session.cancel()
  old=self.session.prepare(packet());new=self.session.prepare(packet())
  with self.assertRaises(BrowserSelectionFault):self.session.confirm(old['id'],True,True)
  self.assertTrue(self.session.confirm(new['id'],True,True)['eligible'])
  p=self.session.prepare(packet());self.session.cancel()
  with self.assertRaises(BrowserSelectionFault):self.session.confirm(p['id'],True,True)
  self.session.close()
  with self.assertRaises(BrowserSelectionFault):self.session.prepare(packet())
 def test_consent_not_coerced(self):
  for flags in [(1,True),(True,1),(False,True),(True,False)]:
   p=self.session.prepare(packet())
   with self.assertRaises(BrowserSelectionFault):self.session.confirm(p['id'],*flags)
 def test_reentrant_clock_cancel_and_store_recovery(self):
  box={};active=[False]
  def clock():
   if active[0]:box['session'].cancel()
   return 100
  box['session']=BrowserSelectionSession(self.broker,clock);p=box['session'].prepare(packet());active[0]=True
  with self.assertRaises(BrowserSelectionFault):box['session'].confirm(p['id'],True,True)
  box['session'].close();p=self.session.prepare(packet());self.broker.quarantine_restore()
  with self.assertRaises(Rejected):self.session.confirm(p['id'],True,True)
 def test_guard_cannot_approve_preview_that_expires_during_confirmation(self):
  def guard():
   self.clock=160
   return True
  session=BrowserSelectionSession(self.broker,clock=lambda:self.clock,admission_guard=guard)
  preview=session.prepare(packet())
  with self.assertRaises(BrowserSelectionFault):
   session.confirm(preview['id'],True,True)
  self.assertIsNone(session.pending())
  self.assertEqual(self.broker.inspect_state()['sources'],[])
 def test_clock_failure_is_opaque_and_consumes_pending_confirmation(self):
  active=[False]
  def clock():
   if active[0]:raise RuntimeError('PRIVATE_CLOCK_CANARY')
   return 100
  session=BrowserSelectionSession(self.broker,clock);p=session.prepare(packet());active[0]=True
  with self.assertRaises(BrowserSelectionFault) as caught:session.confirm(p['id'],True,True)
  self.assertIsNone(caught.exception.__cause__);self.assertNotIn('CANARY',str(caught.exception))
  active[0]=False
  with self.assertRaises(BrowserSelectionFault):session.confirm(p['id'],True,True)
  session.close()
 def test_metadata_tampering_and_existing_identity_do_not_change_content(self):
  store=BrowserSelectionStore(self.broker);identity=str(uuid.uuid4());p=packet();result=store.admit(identity,p,True,True)
  with database(self.broker.task_path) as db:
   row=db.execute('SELECT metadata FROM source_acquisitions').fetchone();meta=json.loads(row[0]);meta['browser_claims']['document_id']='tampered'
   db.execute('UPDATE source_acquisitions SET metadata=?',(json.dumps(meta),))
  with self.assertRaises(BrowserSelectionFault):store.admit(identity,p,True,True)
  self.assertEqual(self.broker.source_snapshot(result['source_id']).content,p['text'].encode())
  other=str(uuid.uuid4());store.selected.admit(other,'browser-selection.txt',[p['text']],True,True)
  with self.assertRaises(BrowserSelectionFault):store.admit(other,p,True,True)
 def test_two_confirming_threads_create_exactly_one_source(self):
  import threading
  preview=self.session.prepare(packet());barrier=threading.Barrier(3);results=[]
  def confirm():
   barrier.wait()
   try:results.append(self.session.confirm(preview['id'],True,True)['eligible'])
   except BrowserSelectionFault:results.append(False)
  threads=[threading.Thread(target=confirm) for _ in range(2)]
  for t in threads:t.start()
  barrier.wait()
  for t in threads:t.join(3);self.assertFalse(t.is_alive())
  self.assertEqual(sorted(results),[False,True])
  with database(self.broker.task_path) as db:self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0],1)
 def test_packet_and_content_stay_consistent_if_caller_mutates_during_validation(self):
  from unittest import mock
  from imperium import browser_selection as module
  original=module._utf8;p=packet();initial=p['text']
  def mutate(value,*args,**kwargs):
   result=original(value,*args,**kwargs)
   if value==initial:p['text']='MUTATED_WHILE_VALIDATING'
   return result
  with mock.patch.object(module,'_utf8',mutate):record=validate_browser_selection(p)
  self.assertEqual(record.content.decode(),record.claims()['text'])
if __name__=='__main__':unittest.main()
