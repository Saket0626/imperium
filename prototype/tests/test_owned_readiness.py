"""Disposable launch-proof endpoints and synthetic returned children only."""
import contextlib,hashlib,hmac,http.client,json,socket,subprocess,tempfile,threading,time,unittest
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from imperium.web import create_server
from imperium.runtime import RuntimeFault
from tools.owned_runtime import _prove_ready
from tests.test_owned_runtime import RuntimeTests as _Fixtures

class ReadinessTests(unittest.TestCase):
    def test_real_endpoint_proof_and_no_session_or_broker_authority(self):
        with tempfile.TemporaryDirectory() as root:
            server=create_server(root,readiness_key=b'k'*32)
            thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                _prove_ready(server.bound_port,b'k'*32,threading.Event(),time.monotonic()+1)
                connection=http.client.HTTPConnection('127.0.0.1',server.bound_port,timeout=1)
                try:
                    connection.request('GET','/_imperium/ready',headers={'X-Imperium-Launch-Nonce':'1'*64})
                    response=connection.getresponse();data=json.loads(response.read())
                    self.assertEqual(response.status,200);self.assertEqual(set(data),{'profile','nonce','port','proof'})
                    self.assertNotIn(server.token,json.dumps(data));self.assertEqual(response.getheader('Cache-Control'),'no-store')
                finally:connection.close()
            finally:server.shutdown();thread.join(2);server.server_close()
    def test_bad_key_is_refused_before_state_creation(self):
        with tempfile.TemporaryDirectory() as root:
            state=Path(root)/'not-created'
            for key in [b'x',bytearray(b'x'*32),'x'*32]:
                with self.assertRaises(ValueError):create_server(state,readiness_key=key)
                self.assertFalse(state.exists())
    def test_default_disabled_missing_duplicate_and_malformed_nonce_refuse(self):
        with tempfile.TemporaryDirectory() as root:
            server=create_server(root,readiness_key=b'k'*32);thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                for headers in [[],[('X-Imperium-Launch-Nonce','z'*64)],[('X-Imperium-Launch-Nonce','1'*64)]*2]:
                    c=http.client.HTTPConnection('127.0.0.1',server.bound_port,timeout=1)
                    try:
                        c.putrequest('GET','/_imperium/ready')
                        for k,v in headers:c.putheader(k,v)
                        c.endheaders();response=c.getresponse();self.assertEqual(response.status,403);response.read()
                    finally:c.close()
            finally:server.shutdown();thread.join(2);server.server_close()
        with tempfile.TemporaryDirectory() as root:
            server=create_server(root);thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                with self.assertRaises(ValueError):_prove_ready(server.bound_port,b'k'*32,threading.Event(),time.monotonic()+1)
            finally:server.shutdown();thread.join(2);server.server_close()
    @contextlib.contextmanager
    def endpoint(self,transform,extra_headers=()):
        key=b'k'*32;seen=[]
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*args):pass
            def do_GET(self):
                nonce=self.headers['X-Imperium-Launch-Nonce'];seen.append(nonce);port=self.server.server_port
                proof=hmac.new(key,b'imperium-owned-ready-v1\0'+str(port).encode()+b'\0'+nonce.encode(),hashlib.sha256).hexdigest()
                result=dict(profile='imperium-owned-ready-v1',nonce=nonce,port=port,proof=proof)
                status,body=transform(result)
                self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close')
                for name,value in extra_headers:self.send_header(name,value)
                self.end_headers()
                try:self.wfile.write(body)
                except (BrokenPipeError,ConnectionResetError):pass
        server=HTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever);thread.start()
        try:yield server.server_port,key,seen
        finally:server.shutdown();thread.join(2);server.server_close()
    def test_wrong_proof_nonce_port_profile_redirect_and_duplicate_json_refuse(self):
        cases=[lambda d:dict(d,proof='0'*64),lambda d:dict(d,nonce='0'*64),lambda d:dict(d,port=d['port']+1),lambda d:dict(d,profile='other')]
        transforms=[lambda d,f=f:(200,json.dumps(f(d)).encode()) for f in cases]
        transforms += [lambda d:(302,json.dumps(d).encode()),lambda d:(200,(json.dumps(d)[:-1]+',"nonce":"duplicate"}').encode()),lambda d:(200,b'x'*4097)]
        for transform in transforms:
            with self.endpoint(transform) as (port,key,seen):
                with self.assertRaises(ValueError):_prove_ready(port,key,threading.Event(),time.monotonic()+1)
    def test_fresh_nonce_each_probe_and_wrong_key_cannot_authenticate(self):
        with self.endpoint(lambda d:(200,json.dumps(d).encode())) as (port,key,seen):
            for unused in range(2):_prove_ready(port,key,threading.Event(),time.monotonic()+1)
            self.assertNotEqual(seen[0],seen[1])
            with self.assertRaises(ValueError):_prove_ready(port,b'z'*32,threading.Event(),time.monotonic()+1)
    def test_duplicate_content_length_or_transfer_encoding_refused(self):
        for headers in [[('Content-Length','1')],[('Transfer-Encoding','chunked')]]:
            with self.endpoint(lambda d:(200,json.dumps(d).encode()),headers) as (port,key,seen):
                with self.assertRaises(ValueError):_prove_ready(port,key,threading.Event(),time.monotonic()+1)
    def test_trickle_obeys_absolute_deadline_and_cancel_event(self):
        for cancel in [False,True]:
            with socket.socket() as listener:
                listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(1);done=threading.Event();event=threading.Event()
                def serve():
                    try:
                        conn,_=listener.accept()
                        with conn:
                            conn.settimeout(1);conn.recv(1024)
                            while not done.wait(.025):
                                try:conn.sendall(b'H')
                                except OSError:break
                    except OSError:pass
                worker=threading.Thread(target=serve);worker.start();timer=None
                try:
                    if cancel:timer=threading.Timer(.06,event.set);timer.start()
                    start=time.monotonic()
                    with self.assertRaises(ValueError):_prove_ready(listener.getsockname()[1],b'k'*32,event,start+.15)
                    self.assertLess(time.monotonic()-start,.5)
                finally:
                    done.set();worker.join(2)
                    if timer is not None:timer.cancel();timer.join()

class RuntimeProofTests(unittest.TestCase):
    setUpClass=classmethod(_Fixtures.setUpClass.__func__)
    setUp=_Fixtures.setUp
    fake=_Fixtures.fake
    controller=_Fixtures.controller
    build=_Fixtures.build
    def test_wrong_launch_key_never_publishes_and_reaps_owned_child(self):
        digest=self.fake("key=b'z'*32;import time;print('http://127.0.0.1:12345/',flush=True);time.sleep(30)")
        c=self.controller(digest)
        with self.assertRaises(RuntimeFault):c.start()
        self.assertIsNone(c.status()['url']);self.assertFalse(c.status()['owned_handle'])
    def test_source_wrapper_closed_selector_and_short_key_refuse_before_state(self):
        self.build();launcher=self.release/'bundle/start-imperium'
        for arguments,data in [(['--other'],b'x'*32),(['--owned-readiness','extra'],b'x'*32),(['--owned-readiness'],b'x'*31),(['--owned-readiness'],b'x'*33)]:
            result=subprocess.run([str(launcher),str(self.state)]+arguments,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd='/',env={},timeout=3)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,b'');self.assertFalse(self.state.exists());self.assertFalse(self.config.exists())

del _Fixtures
