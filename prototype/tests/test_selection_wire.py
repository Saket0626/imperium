"""Source-only native profile: synthetic packets and private local IPC."""
import tempfile,unittest,uuid
from unittest import mock
from imperium.broker import Broker
from imperium.browser_selection import BrowserSelectionFault
from imperium.browser_selection_inbox import BrowserSelectionInbox
from imperium.selection_wire import SelectionConnection,SelectionReceiver
from imperium.native_bridge_service import NativeService,NativeClient
from imperium.runtime import RuntimeFault
from tests.test_browser_selection import packet
ORIGIN='chrome-extension://'+'a'*32+'/'
class SelectionWireTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='imperium-selection-wire-');self.broker=Broker(self.tmp.name);self.allowed=True;self.clock=10
  self.inbox=BrowserSelectionInbox(self.broker,'https://canvas.example.test',lambda origin:self.allowed)
  self.receiver=SelectionReceiver(ORIGIN,self.inbox,lambda:self.clock)
 def tearDown(self):self.receiver.close();self.inbox.close();self.tmp.cleanup()
 def connect(self):
  c=SelectionConnection(self.receiver,ORIGIN);h=c.handle({'type':'selection-hello','version':1});return c,h
 def send(self,c,h,p=None,identity=None):return c.handle({'type':'selection','session':h['session'],'id':identity or str(uuid.uuid4()),'packet':p or packet()})
 def test_source_receipt_and_normal_eof_preserves_host_confirmation(self):
  c,h=self.connect();self.assertEqual(h['source_origin'],'https://canvas.example.test');self.assertEqual(h['authority'],'preview-only')
  receipt=self.send(c,h);self.assertEqual(receipt['status'],'preview-pending');self.assertNotIn(packet()['text'],str(receipt));c.close()
  pending=self.inbox.pending();self.assertEqual(pending['id'],receipt['preview_id']);self.assertEqual(self.broker.inspect_state()['sources'],[])
  self.assertTrue(self.inbox.confirm(pending['id'],True,True)['eligible']);self.assertEqual(self.broker.effects(),[])
 def test_bad_hello_origin_fields_and_navigation_refuse(self):
  for first in [{'type':'selection-hello','version':True},{'type':'hello','version':1},{'type':'selection-hello','version':1,'token':'PRIVATE'}]:
   c=SelectionConnection(self.receiver,ORIGIN)
   with self.assertRaises(RuntimeFault):c.handle(first)
   with self.assertRaises(RuntimeFault):c.handle({'type':'selection-hello','version':1})
  with self.assertRaises(RuntimeFault):SelectionConnection(self.receiver,'chrome-extension://'+'b'*32+'/').handle({'type':'selection-hello','version':1})
  c,h=self.connect()
  with self.assertRaises(RuntimeFault):c.handle({'type':'poll','session':h['session']})
  self.assertEqual(self.inbox.pending()['status'],'browser-selection-none')
 def test_replay_across_connections_and_lifetime_limit(self):
  identity=str(uuid.uuid4());c,h=self.connect();self.send(c,h,identity=identity);c.close();c,h=self.connect()
  with self.assertRaisesRegex(RuntimeFault,'replay-or-limit'):self.send(c,h,identity=identity)
  c,h=self.connect()
  for _ in range(63):self.send(c,h)
  with self.assertRaisesRegex(RuntimeFault,'replay-or-limit'):self.send(c,h)
  self.assertEqual(len(self.receiver._seen),64);self.assertEqual(self.broker.inspect_state()['sources'],[])
 def test_expiry_grant_loss_and_wrong_source_origin(self):
  for elapsed,ok in [(299.999,True),(300,False),(301,False)]:
   c,h=self.connect();self.clock+=elapsed
   if ok:self.assertEqual(self.send(c,h)['status'],'preview-pending')
   else:
    with self.assertRaises(RuntimeFault):self.send(c,h)
   c.close();self.clock+=1000
  c,h=self.connect();self.allowed=False
  with self.assertRaises(RuntimeFault):self.send(c,h)
  self.assertEqual(self.inbox.pending()['status'],'browser-selection-unavailable')
  self.allowed=True;c,h=self.connect();p=packet();p['source']['url']='https://other.example.test/'
  with self.assertRaises(BrowserSelectionFault):self.send(c,h,p)
 def test_disconnect_during_offer_discards_own_late_preview(self):
  c,h=self.connect();offer=self.inbox.offer
  def interrupted(p):result=offer(p);c.close();return result
  with mock.patch.object(self.inbox,'offer',interrupted):
   with self.assertRaises(RuntimeFault):self.send(c,h)
  self.assertEqual(self.inbox.pending()['status'],'browser-selection-none')
 def test_reentrant_clock_disconnect_is_bounded(self):
  c,h=self.connect()
  def clock():c.close();return self.clock
  self.receiver._clock=clock
  with self.assertRaisesRegex(RuntimeFault,'selection-wire-session'):self.send(c,h)
  self.assertEqual(self.inbox.pending()['status'],'browser-selection-none')
 def test_real_unix_pair_to_inbox_and_service_close_cancel(self):
  service=NativeService('a'*32,selection_receiver=self.receiver)
  try:
   client=NativeClient(service.configuration(),ORIGIN);h=client.exchange({'type':'selection-hello','version':1})
   ack=client.exchange({'type':'selection','session':h['session'],'id':str(uuid.uuid4()),'packet':packet()})
   self.assertEqual(ack['preview_id'],self.inbox.pending()['id']);client.close();self.assertEqual(self.inbox.pending()['status'],'browser-selection-preview')
  finally:service.close()
  self.assertEqual(self.inbox.pending()['status'],'browser-selection-none');self.assertEqual(self.broker.effects(),[])
 def test_default_navigation_service_refuses_selection_profile(self):
  service=NativeService('a'*32)
  try:
   client=NativeClient(service.configuration(),ORIGIN)
   with self.assertRaises(RuntimeFault):client.exchange({'type':'selection-hello','version':1})
   client.close();self.assertEqual(self.inbox.pending()['status'],'browser-selection-none')
  finally:service.close()
 def test_late_disconnect_never_cancels_a_newer_unrelated_preview(self):
  c,h=self.connect();offer=self.inbox.offer;newer=[]
  def replace(p):
   old=offer(p);fresh=packet();fresh['text']='Newer synthetic selection';newer.append(offer(fresh)['id']);c.close();return old
  with mock.patch.object(self.inbox,'offer',replace):
   with self.assertRaises(RuntimeFault):self.send(c,h)
  self.assertEqual(self.inbox.pending()['id'],newer[0]);self.assertEqual(self.inbox.pending()['packet']['text'],'Newer synthetic selection')
 def test_actual_private_transport_profiles_cannot_cross_or_submit_navigation(self):
  service=NativeService('a'*32,selection_receiver=self.receiver);clients=[]
  try:
   nav=NativeClient(service.configuration(),ORIGIN);clients.append(nav);hello=nav.exchange({'type':'hello','version':1})
   source=NativeClient(service.configuration(),ORIGIN);clients.append(source);sh=source.exchange({'type':'selection-hello','version':1})
   with self.assertRaises(RuntimeFault):nav.exchange({'type':'selection','session':hello['session'],'id':str(uuid.uuid4()),'packet':packet()})
   with self.assertRaises(RuntimeFault):source.exchange({'type':'poll','session':sh['session']})
   self.assertEqual(self.inbox.pending()['status'],'browser-selection-none');self.assertEqual(self.broker.effects(),[])
  finally:
   for client in clients:client.close()
   service.close()
 def test_close_during_hello_cannot_leave_an_active_receiver_session(self):
  c=SelectionConnection(self.receiver,ORIGIN);permission=self.inbox.permission
  def interrupted():c.close();return permission()
  with mock.patch.object(self.inbox,'permission',interrupted):
   with self.assertRaises(RuntimeFault):c.handle({'type':'selection-hello','version':1})
  self.assertEqual(self.receiver._sessions,{})
 def test_paired_unix_source_reaches_closed_http_preview_and_confirm(self):
  import http.client,json,threading
  from imperium.web import create_server
  server=create_server(self.tmp.name);server.browser_selections=self.inbox
  service=NativeService('a'*32,selection_receiver=self.receiver);server.native_service=service
  thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();client=None
  def post(body):
   port=server.bound_port;request=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
   try:
    request.request('POST','/api',json.dumps(body),{'Content-Type':'application/json','Origin':'http://127.0.0.1:'+str(port),'Sec-Fetch-Site':'same-origin','X-Imperium-Session':server.token})
    reply=request.getresponse();self.assertEqual(reply.status,200);return json.loads(reply.read())
   finally:request.close()
  try:
   client=NativeClient(service.configuration(),ORIGIN);hello=client.exchange({'type':'selection-hello','version':1})
   receipt=client.exchange({'type':'selection','session':hello['session'],'id':str(uuid.uuid4()),'packet':packet()})
   p=post({'cmd':'browser-selection-pending'});self.assertEqual(p['id'],receipt['preview_id']);self.assertEqual(p['packet'],packet())
   result=post({'cmd':'browser-selection-confirm','id':p['id'],'human_confirmed':True,'acknowledged':True})
   self.assertTrue(result['eligible']);self.assertEqual(server.broker.source_snapshot(result['source_id']).content,packet()['text'].encode())
   self.assertEqual(server.broker.effects(),[])
  finally:
   if client:client.close()
   server.shutdown();thread.join(3);server.server_close();self.assertFalse(thread.is_alive())
 def test_trusted_native_host_stdio_forwards_source_profile_without_diagnostics(self):
  import json,subprocess
  from pathlib import Path
  from imperium.browser_bridge import encode_frame,read_frame
  service=NativeService('a'*32,selection_receiver=self.receiver)
  try:
   config=Path(self.tmp.name)/'connection.json';config.write_text(json.dumps(service.configuration()));config.chmod(0o600)
   for interpreter in ['/usr/bin/python3','/usr/local/bin/python3.14']:
    process=subprocess.Popen([interpreter,'-m','imperium.native_bridge_host','--config',str(config),ORIGIN],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8'})
    try:
     process.stdin.write(encode_frame({'type':'selection-hello','version':1}));process.stdin.flush();hello=read_frame(process.stdout)
     process.stdin.write(encode_frame({'type':'selection','session':hello['session'],'id':str(uuid.uuid4()),'packet':packet()}));process.stdin.flush()
     reply=read_frame(process.stdout);self.assertEqual(reply['status'],'preview-pending');self.assertNotIn(packet()['text'],str(reply))
     tail,errors=process.communicate(timeout=3);self.assertEqual(process.returncode,0);self.assertEqual((tail,errors),(b'',b''))
     self.assertEqual(self.inbox.pending()['id'],reply['preview_id']);self.assertEqual(self.broker.inspect_state()['sources'],[])
    finally:
     if process.poll() is None:process.kill();process.communicate(timeout=3)
  finally:service.close()
