"""Operator-owned processes and disposable releases only; no actual installed state."""
from contextlib import closing
import hashlib,http.client,json,os,shlex,signal,stat,subprocess,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from tools.owned_runtime import OwnedRuntime,verified_launcher
from imperium import source_release,native_setup
from imperium.runtime import RuntimeFault

class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.public=native_setup.new_public_key()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-owned-runtime-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.release=self.root/'release';self.state=self.root/'state';self.config=self.root/'config'
    def build(self):
        source_release.build_source_release(self.release,self.config,'https://utdallas.instructure.com',self.public)
        return hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
    def controller(self,digest):
        c=OwnedRuntime(self.release,digest,self.state);self.addCleanup(c.close);return c
    def fake(self,code):
        # Synthetic reviewed launcher, not a product command override or installation.
        self.release.mkdir(mode=0o700);(self.release/'bundle').mkdir(mode=0o700);(self.release/'payload').mkdir(mode=0o700)
        fixture="""import hashlib,hmac,json,sys,threading
from http.server import BaseHTTPRequestHandler,HTTPServer
key=sys.stdin.buffer.read(33)
class Handler(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def log_message(self,*args):pass
 def do_GET(self):
  nonce=self.headers.get('X-Imperium-Launch-Nonce','')
  message=b'imperium-owned-ready-v1\\0'+str(self.server.server_port).encode()+b'\\0'+nonce.encode()
  body=json.dumps(dict(profile='imperium-owned-ready-v1',nonce=nonce,port=self.server.server_port,proof=hmac.new(key,message,hashlib.sha256).hexdigest())).encode()
  self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close');self.end_headers();self.wfile.write(body)
server=HTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
"""
        fixture+='exec('+repr(code)+".replace('http://127.0.0.1:12345/','http://127.0.0.1:'+str(server.server_port)+'/'))\n"
        code=fixture
        raw='#!/bin/sh\nexec /usr/bin/python3 -I -S -u -c '+shlex.quote(code)+'\n'
        files={'bundle/start-imperium':raw.encode(),'bundle/CHECKSUMS.json':b'{}','payload/stub':b'synthetic'}
        for n,data in files.items():(self.release/n).write_bytes(data);(self.release/n).chmod(0o700 if n.endswith('start-imperium') else 0o600)
        h={n:hashlib.sha256(data).hexdigest() for n,data in files.items()}
        record=dict(status='UNINSTALLED independent selected-text release',extension_id='a'*32,source_origin='https://example.com',payload_sha256={'stub':h['payload/stub']},files_sha256=h,bundle_checksums_sha256=h['bundle/CHECKSUMS.json'],installation_performed=False,permission_issued=False,effects=[])
        p=self.release/'release.json';p.write_text(json.dumps(record));p.chmod(0o600)
        return hashlib.sha256(p.read_bytes()).hexdigest()
    def test_inert_constructor_real_launch_stop_restart_preserves_owned_state(self):
        digest=self.build();c=self.controller(digest)
        self.assertEqual(c.status()['phase'],'stopped');self.assertFalse(self.state.exists());self.assertFalse(self.config.exists())
        first=c.start();self.assertEqual(first['phase'],'running-reported');self.assertTrue(first['child_alive']);self.assertFalse(first['automatic_restart'])
        child=c._child;self.assertEqual(c.start(),first);self.assertIs(c._child,child)
        url=first['url'];port=int(url.rsplit(':',1)[1].strip('/'));connection=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
        try:
            connection.request('GET','/');response=connection.getresponse();self.assertEqual(response.status,200);self.assertIn(b'<h1>VANCE</h1>',response.read())
        finally:connection.close()
        marker=self.state/'owned-marker';marker.write_text('preserve-on-restart')
        self.assertEqual(c.stop()['phase'],'stopped');self.assertIsNotNone(child.returncode);self.assertFalse((self.config/'connection.json').exists())
        self.assertEqual(c.start()['phase'],'running-reported');self.assertEqual(marker.read_text(),'preserve-on-restart')
        c.close();self.assertTrue(c.status()['closed'])
        with self.assertRaises(RuntimeFault):c.start()
    def test_full_set_hash_modes_symlink_hardlink_and_fifo_refuse_without_spawn(self):
        digest=self.build();self.assertEqual(verified_launcher(self.release,digest),self.release/'bundle/start-imperium')
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            extra=self.release/'extra';extra.write_text('extra');extra.chmod(0o600)
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            extra.unlink();p=self.release/'payload/imperium/web.py';original=p.read_bytes();p.write_bytes(original+b'\n')
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            p.write_bytes(original);p.chmod(0o644)
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            p.chmod(0o600);p.unlink();os.mkfifo(p,0o600)
            before=time.monotonic()
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            self.assertLess(time.monotonic()-before,1)
            p.unlink();p.symlink_to(self.release/'README.md')
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            p.unlink();p.write_bytes(original);p.chmod(0o600);os.link(p,self.root/'hardlink')
            with self.assertRaises(RuntimeFault):self.controller(digest).start()
            spawn.assert_not_called();self.assertFalse(self.state.exists());self.assertFalse(self.config.exists())
    def test_wrong_external_record_and_existing_or_replaced_state_refuse(self):
        digest=self.build();c=self.controller('0'*64)
        with self.assertRaises(RuntimeFault):c.start()
        self.state.mkdir(mode=0o700);(self.state/'unrelated').write_text('preserve')
        c=self.controller(digest)
        with self.assertRaises(RuntimeFault):c.start()
        self.assertEqual((self.state/'unrelated').read_text(),'preserve');self.assertFalse(self.config.exists())
    def test_strict_startup_line_failure_closes_and_reaps_only_owned_child(self):
        for line in ['https://example.com/\n','http://127.0.0.1:00080/\n','http://127.0.0.1:70000/\n','http://localhost:80/\n','http://127.0.0.1:80/\nPRIVATE_CANARY']:
            with tempfile.TemporaryDirectory(dir=self.root) as case:
                self.release=Path(case)/'release';self.state=Path(case)/'state'
                digest=self.fake('import sys,time;sys.stdout.write('+repr(line)+');sys.stdout.flush();time.sleep(30)')
                c=self.controller(digest);owned=[];real=subprocess.Popen
                def popen(*args,**kwargs):p=real(*args,**kwargs);owned.append(p);return p
                with patch('tools.owned_runtime.subprocess.Popen',side_effect=popen):
                    with self.assertRaises(RuntimeFault) as caught:c.start()
                self.assertEqual(str(caught.exception),'owned-runtime-start-unavailable');self.assertIsNone(caught.exception.__context__)
                self.assertEqual(len(owned),1);self.assertIsNotNone(owned[0].poll());self.assertTrue(owned[0].stdout.closed)
                self.assertFalse(c.status()['owned_handle'])
    def test_stop_interrupts_waiting_start_and_no_auto_restart_after_child_exit(self):
        digest=self.fake('import time;time.sleep(30)');c=self.controller(digest);errors=[]
        def run():
            try:c.start()
            except RuntimeFault as error:errors.append(str(error))
        worker=threading.Thread(target=run);worker.start()
        limit=time.monotonic()+3
        while c._child is None and time.monotonic()<limit:time.sleep(.01)
        self.assertIsNotNone(c._child);child=c._child
        c.stop();worker.join(3);self.assertFalse(worker.is_alive());self.assertEqual(errors,['owned-runtime-start-unavailable'])
        self.assertIsNotNone(child.returncode);self.assertFalse(c.status()['child_alive'])
    def test_ignored_terminate_kills_reaps_and_cleanup_failure_poison_does_not_retry_on_start(self):
        digest=self.fake("import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);print('http://127.0.0.1:12345/',flush=True);time.sleep(30)")
        c=self.controller(digest);c.start();child=c._child;start=time.monotonic();c.stop()
        self.assertEqual(child.returncode,-signal.SIGKILL);self.assertLess(time.monotonic()-start,2)
        c.start();child=c._child
        with patch.object(child,'terminate',side_effect=OSError('PRIVATE_CANARY')) as terminate:
            with self.assertRaisesRegex(RuntimeFault,'cleanup-uncertain'):c.stop()
            self.assertEqual(c.status()['phase'],'cleanup-uncertain');self.assertIs(c._child,child)
            with self.assertRaises(RuntimeFault):c.start()
            self.assertEqual(terminate.call_count,1)
        c.stop();self.assertFalse(c.status()['owned_handle'])
        with self.assertRaises(RuntimeFault):c.start()  # Sticky poison even after explicit recovery cleanup.

    def test_real_deadline_never_publishes_and_reaps_stalled_child(self):
        digest=self.fake('import time;time.sleep(30)');c=self.controller(digest);owned=[];real=subprocess.Popen
        def popen(*args,**kwargs):p=real(*args,**kwargs);owned.append(p);return p
        with patch('tools.owned_runtime.subprocess.Popen',side_effect=popen):
            with self.assertRaises(RuntimeFault):c.start()
        self.assertIsNotNone(owned[0].returncode);self.assertTrue(owned[0].stdout.closed)
        self.assertIsNone(c.status()['url']);self.assertEqual(c.status()['phase'],'stopped')
    def test_stop_during_validation_refuses_spawn_and_exited_child_never_restarts_itself(self):
        digest=self.fake("import time;print('http://127.0.0.1:12345/',flush=True);time.sleep(30)")
        c=self.controller(digest);entered=threading.Event();release=threading.Event();errors=[]
        def verify(*unused):entered.set();release.wait(3);return self.release/'bundle/start-imperium'
        def run():
            try:c.start()
            except RuntimeFault as error:errors.append(str(error))
        with patch('tools.owned_runtime.verified_launcher',side_effect=verify),patch('tools.owned_runtime.subprocess.Popen') as spawn:
            worker=threading.Thread(target=run);worker.start();self.assertTrue(entered.wait(2))
            stopper=threading.Thread(target=c.stop);stopper.start()
            limit=time.monotonic()+2
            while not c._cancel.is_set() and time.monotonic()<limit:time.sleep(.01)
            self.assertTrue(c._cancel.is_set());release.set();worker.join(3);stopper.join(3)
            self.assertFalse(worker.is_alive());self.assertFalse(stopper.is_alive());spawn.assert_not_called()
        self.assertEqual(errors,['owned-runtime-start-unavailable'])
        c.start();child=c._child;child.kill();child.wait(timeout=2)
        for _ in range(3):
            status=c.status();self.assertEqual(status['phase'],'exited');self.assertIsNone(status['url']);self.assertFalse(status['automatic_restart'])
        self.assertIs(c._child,child)

    def test_pre_cancelled_start_does_not_change_existing_running_status(self):
        digest=self.fake("import time;print('http://127.0.0.1:12345/',flush=True);time.sleep(30)")
        c=self.controller(digest);before=c.start();child=c._child;cancel=threading.Event();cancel.set()
        with self.assertRaises(RuntimeFault):c.start(cancel)
        self.assertEqual(c.status(),before);self.assertIs(c._child,child)
        with self.assertRaises(RuntimeFault):c.start(object())
        self.assertEqual(c.status(),before)

    def test_writable_nonsticky_ancestor_refuses_release_and_state_before_spawn(self):
        for target in ('release','state'):
            with self.subTest(target=target):
                base=self.root/target;base.mkdir(mode=0o700)
                untrusted=base/'writable';untrusted.mkdir(mode=0o777);untrusted.chmod(0o777)
                self.release=(untrusted if target=='release' else base)/'release'
                self.state=(untrusted if target=='state' else base)/'state'
                digest=self.build();c=self.controller(digest)
                with patch('tools.owned_runtime.subprocess.Popen',side_effect=AssertionError('must not spawn')) as spawn:
                    with self.assertRaises(RuntimeFault):c.start()
                    spawn.assert_not_called()
                self.assertFalse(self.state.exists());self.assertFalse(self.config.exists())

if __name__=='__main__':unittest.main()
