"""Private actual socket/descriptor exchanges; no provider or user PDF access."""
import array,errno,hashlib,json,socket,struct,tempfile,threading,time,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from imperium.native_web import CanvasPDFLeaseReceiver,CanvasControlFault,_control_exact,owned_start_arguments
from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.source_release import build_source_release
from tools.owned_runtime import OwnedRuntime,_release_pdf_channel
CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
EPOCH='a'*32

def approval(sequence=1):return dict(profile='canvas-native-pdf-lease-v1',epoch=EPOCH,ticket=format(sequence,'032x'),sequence=sequence,origin=CLIENT.origin,connection_id='c'*32,user_id='42',generation=1,course_id='3',file_id='4',metadata_sha256='b'*64,purpose='local-syllabus-pdf-text')
def document(raw):return dict(profile='canvas-pdf-native-text-candidate-v1',content_sha256=hashlib.sha256(raw).hexdigest(),mode='PDFKit native text; no OCR',page_count=1,pages=[dict(page=1,text='Professor Sample',native_text_present=True)],has_text_gaps=False,reading_order_verified=False,recipient_verified=False)
class PDFChannelTests(unittest.TestCase):
 def setUp(self):
  self.offered_copies={}
  self.owner,self.mail=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM);self.receiver=CanvasPDFLeaseReceiver(self.mail,EPOCH,CLIENT);self.addCleanup(self.receiver.close);self.addCleanup(self.owner.close)
 def offer(self,value=None,descriptor_count=1):
  left,right=socket.socketpair();self.addCleanup(left.close);self.addCleanup(right.close)
  rights=array.array('i',[left.fileno()]*descriptor_count)
  self.owner.sendmsg([json.dumps(value or approval()).encode()],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,rights)])
  self.offered_copies[right]=left
  return right
 def peer(self,sock,transform=None,extra=b'',raw_reply=None,finish=True,expected=None,allow_refusal=False):
  stop=threading.Event();deadline=time.monotonic()+3;sock.setblocking(False)
  size=struct.unpack('>I',_control_exact(sock,4,stop,deadline))[0]
  offered=self.offered_copies.pop(sock,None)
  if offered is not None:offered.close()
  header=json.loads(_control_exact(sock,size,stop,deadline))
  size=struct.unpack('>I',_control_exact(sock,4,stop,deadline))[0];raw=_control_exact(sock,size,stop,deadline)
  self.assertEqual(header['content_length'],len(raw));self.assertEqual(header['content_sha256'],hashlib.sha256(raw).hexdigest())
  self.assertEqual(header['approval'],expected or approval())
  value=document(raw)
  if transform:transform(value)
  reply=raw_reply if raw_reply is not None else json.dumps(value).encode()
  sock.setblocking(True)
  try:
   sock.sendall(struct.pack('>I',len(reply))+reply+extra)
  except OSError as error:
   if not allow_refusal or error.errno not in (errno.ENOTCONN,errno.EPIPE):raise
   return len(raw)
  if finish:
   try:sock.shutdown(socket.SHUT_WR)
   except OSError as error:
    if not allow_refusal or error.errno not in (errno.ENOTCONN,errno.EPIPE):raise
  return len(raw)
 def test_actual_rights_transfer_and_maximum_body_keeps_source_off_status_channel(self):
  sock=self.offer();raw=b'%PDF-'+b'X'*(1048576-5)
  with ThreadPoolExecutor(max_workers=1) as pool:
   task=pool.submit(self.peer,sock)
   with self.receiver.acquire(approval(),lambda *args:True) as channel:
    self.assertEqual(channel.extract(raw)['content_sha256'],hashlib.sha256(raw).hexdigest())
    with self.assertRaises(CanvasControlFault):channel.extract(raw)
   self.assertEqual(task.result(timeout=4),1048576)
 def test_foreign_scope_and_multiple_rights_fail_closed(self):
  for sequence,changes in enumerate((dict(origin='https://other.example.test'),dict(user_id='43'),dict(course_id='99'),dict(metadata_sha256='d'*64),dict(purpose='gmail-send')),1):
   # Separate mailbox per case to avoid interpreting deliberately stale messages as fresh approvals.
   with self.subTest(changes=changes):
    self.offer(dict(approval(sequence),**changes))
    with self.assertRaises(CanvasControlFault):
     with self.receiver.acquire(approval(sequence),lambda *args:True):pass
    # The failed sequence cannot be replayed.
    with self.assertRaises(CanvasControlFault):
     with self.receiver.acquire(approval(sequence),lambda *args:True):pass
  self.offer(approval(6),2)
  with self.assertRaises(CanvasControlFault):
   with self.receiver.acquire(approval(6),lambda *args:True):pass
 def test_cancelled_attempt_consumes_sequence_without_payload(self):
  sock=self.offer()
  with self.assertRaises(CanvasControlFault):
   with self.receiver.acquire(approval(),lambda *args:False):pass
  with self.assertRaises(CanvasControlFault):
   with self.receiver.acquire(approval(),lambda *args:True):pass
 def test_reply_hash_authority_and_structure_refuse(self):
  transforms=[lambda d:d.update(content_sha256='0'*64),lambda d:d.update(recipient_verified=True),lambda d:d.update(page_count=True),lambda d:d['pages'][0].update(text='x'*16385),lambda d:d.update(extra=True)]
  for index,transform in enumerate(transforms):
   # Fresh native sequences and matching independent receiver contexts.
   owner,mail=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM);receiver=CanvasPDFLeaseReceiver(mail,EPOCH,CLIENT);self.addCleanup(owner.close);self.addCleanup(receiver.close)
   left,right=socket.socketpair();self.addCleanup(right.close);self.addCleanup(left.close)
   owner.sendmsg([json.dumps(approval()).encode()],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[left.fileno()]))])
   self.offered_copies[right]=left
   with self.subTest(index=index),ThreadPoolExecutor(max_workers=1) as pool:
    task=pool.submit(self.peer,right,transform,allow_refusal=True)
    with receiver.acquire(approval(),lambda *args:True) as channel:
     with self.assertRaises(CanvasControlFault):channel.extract(b'%PDF-test')
    task.result(timeout=4)
 def test_close_retires_active_wait_and_does_not_publish_late_result(self):
  sock=self.offer();entered=threading.Event()
  def work():
   with self.receiver.acquire(approval(),lambda *args:True) as channel:
    entered.set()
    with self.assertRaises(CanvasControlFault):channel.extract(b'%PDF-test')
  with ThreadPoolExecutor(max_workers=1) as pool:
   task=pool.submit(work);self.assertTrue(entered.wait(1));self.receiver.close();task.result(timeout=2)
 def test_cancelled_queued_descriptor_does_not_poison_next_native_operation(self):
  stale=self.offer()
  with self.assertRaises(CanvasControlFault):
   with self.receiver.acquire(approval(),lambda *args:False):pass
  self.offered_copies.pop(stale).close()  # Native job retired before the fresh offer.
  fresh=self.offer(approval(2))
  with ThreadPoolExecutor(max_workers=1) as pool:
   task=pool.submit(self.peer,fresh,expected=approval(2))
   with self.receiver.acquire(approval(2),lambda *args:True) as channel:
    self.assertFalse(channel.extract(b'%PDF-test')['recipient_verified'])
   task.result(timeout=4)
  stale.settimeout(1);self.assertEqual(stale.recv(1),b'')
 def test_trailing_reply_bytes_and_no_eof_are_refused(self):
  for sequence,finish,extra in [(1,True,b'x'),(2,False,b'')]:
   sock=self.offer(approval(sequence))
   with self.subTest(sequence=sequence),ThreadPoolExecutor(max_workers=1) as pool:
    task=pool.submit(self.peer,sock,extra=extra,finish=finish,expected=approval(sequence),allow_refusal=True)
    with self.receiver.acquire(approval(sequence),lambda *args:True) as channel:
     with self.assertRaises(CanvasControlFault):channel.extract(b'%PDF-test',timeout=.2)
    task.result(timeout=4)
 def test_result_after_source_retirement_is_not_published(self):
  still_current=threading.Event();still_current.set();sock=self.offer()
  with ThreadPoolExecutor(max_workers=1) as pool:
   task=pool.submit(self.peer,sock,lambda _:still_current.clear(),allow_refusal=True)
   with self.receiver.acquire(approval(),lambda *_:still_current.is_set()) as channel:
    with self.assertRaises(CanvasControlFault):channel.extract(b'%PDF-test')
   task.result(timeout=4)
 def test_descriptor_arguments_are_explicit_and_distinct(self):
  base=['launcher','state','--owned-readiness','--owned-auth-fd','5']
  self.assertEqual(owned_start_arguments(base+['--owned-pdf-fd','7'],True,pdf_enabled=True),base[2:]+['--owned-pdf-fd','7'])
  for tail in (['--owned-pdf-fd','5'],['--owned-pdf-fd','2'],['--owned-pdf-fd','7','--owned-storage-fd','8']):
   with self.subTest(tail=tail),self.assertRaises(ValueError):owned_start_arguments(base+tail,True,pdf_enabled=True,protected_enabled=True)
  with self.assertRaises(ValueError):owned_start_arguments(base+['--owned-pdf-fd','7'],True)

class PDFOwnedLaunchTests(unittest.TestCase):
 def test_actual_reviewed_launcher_inherits_mailbox_and_quiesce_closes_duplicate(self):
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary).resolve();release=root/'release';config=root/'config';state=root/'state'
   build_source_release(release,config,CLIENT.origin,canvas_client=CLIENT,pdf_channel=True)
   digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest();self.assertTrue(_release_pdf_channel(release,digest))
   owner,mail=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
   with owner,mail:
    runtime=OwnedRuntime(release,digest,state,pdf_socket=mail)
    try:
     self.assertEqual(runtime.start()['phase'],'running-reported')
     self.assertEqual(runtime.canvas_auth_request('status')['phase'],'disconnected')
     from tools.runtime_control import canvas_context
     context=runtime.canvas_auth_context()
     self.assertRegex(context['pdf_epoch'],r'^[a-f0-9]{32}$')
     self.assertEqual(canvas_context(context),CLIENT)

     self.assertTrue(runtime.canvas_auth_request('quiesce')['auth_closed'])
     self.assertEqual(runtime.stop()['phase'],'stopped')
     self.assertGreaterEqual(mail.fileno(),3) # Borrowed controller endpoint is not consumed by the child.
    finally:runtime.close()
 def test_unconfigured_release_refuses_private_descriptor_without_child(self):
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary).resolve();release=root/'release';build_source_release(release,root/'config',CLIENT.origin,canvas_client=CLIENT)
   digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest();self.assertFalse(_release_pdf_channel(release,digest))
   owner,mail=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
   with owner,mail:
    runtime=OwnedRuntime(release,digest,root/'state',pdf_socket=mail)
    try:
     with self.assertRaises(Exception):runtime.start()
     self.assertFalse(runtime.status()['owned_handle'])
    finally:runtime.close()

class PDFBootstrapTests(unittest.TestCase):
 def test_packaged_bootstrap_passes_two_separate_roles_through_actual_start_and_stop(self):
  import select,subprocess,sys
  from tools.build_native_shell import build
  from tests.test_native_build import pins
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary).resolve();release=root/'release';app=root/'Owner.app';state=root/'state'
   build_source_release(release,root/'config',CLIENT.origin,canvas_client=CLIENT,protected_canvas=True,pdf_channel=True)
   digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest();review=build(app,release,digest,state,pins())
   bootstrap=app/'Contents/Resources/bootstrap.py'
   owner,transport=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
   storage_owner,storage=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
   pdf_owner,pdf=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
   with owner,transport,storage_owner,storage,pdf_owner,pdf:
    cmd=[sys.executable,'-I','-S','-B',str(bootstrap),review['review_sha256'],review['completion_sha256'],'--owned-storage-pdf-channels']
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=transport,env={},cwd='/') as child:
     try:
      transport.close();owner.sendmsg([b'imperium-owned-storage-pdf-v1'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[storage.fileno(),pdf.fileno()]))]);storage.close();pdf.close()
      def reply():
       self.assertTrue(select.select([child.stdout],[],[],8)[0]);return json.loads(child.stdout.readline())
      self.assertEqual(reply()['status']['phase'],'stopped');self.assertFalse(state.exists())
      for request,phase in [('start','running-reported'),('stop','stopped'),('close','stopped')]:
       number={'start':1,'stop':2,'close':3}[request];child.stdin.write((json.dumps(dict(id=number,command=request))+'\n').encode());child.stdin.flush()
       got=reply();self.assertEqual(got['id'],number);self.assertTrue(got['ok']);self.assertEqual(got['status']['phase'],phase)
      self.assertEqual(child.wait(timeout=5),0)
     finally:
      if child.poll() is None:
       child.stdin.close()
       try:child.wait(timeout=5)
       except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
 def test_bootstrap_role_bundle_refuses_stream_and_closes_transferred_duplicates(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('imperium_pdf_bootstrap_probe',Path(__file__).resolve().parents[1]/'native_app/bootstrap.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  left,right=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
  storage_owner,storage=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
  stream_owner,stream=socket.socketpair()
  with left,right,storage_owner,storage,stream_owner,stream:
   left.sendmsg([b'imperium-owned-storage-pdf-v1'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[storage.fileno(),stream.fileno()]))]);stream.close()
   with self.assertRaises(ValueError):module.adopt_owner_channels(right)
   stream_owner.settimeout(1);self.assertEqual(stream_owner.recv(1),b'')
