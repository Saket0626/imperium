"""Actual TLS/HTTP on loopback with disposable test CA and synthetic bearer.

No OS trust install or production protocol overrides. Child bootstrap routes
the TCP socket to this fixture and adds its CA to a test-only verified context.
"""
import contextlib
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from imperium.canvas_read import CanvasReadClient, CanvasReadFault
from imperium.canvas_read_process import CanvasProcessTransport, CanvasWorkerFault

ROOT=Path(__file__).resolve().parents[1]
ORIGIN='https://school.example.edu'
TOKEN='SYNTHETIC_TLS_88_TOKEN'
PATH='/api/v1/courses/71'


class CanvasTLSLoopbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder=Path(cls.temp.name)
        (cls.folder/'extensions.cnf').write_text('''[req]
distinguished_name=dn
prompt=no
[dn]
CN=Imperium Test CA
[ca_ext]
basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid:always
[server_ext]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
subjectAltName=DNS:school.example.edu
''')
        commands=[['req','-x509','-newkey','rsa:2048','-nodes','-sha256','-days','1',
            '-keyout','ca.key','-out','ca.pem','-config','extensions.cnf','-extensions','ca_ext'],
            ['req','-new','-newkey','rsa:2048','-nodes','-sha256','-keyout','server.key',
             '-out','server.csr','-subj','/CN=school.example.edu'],
            ['x509','-req','-sha256','-in','server.csr','-CA','ca.pem','-CAkey','ca.key',
             '-CAcreateserial','-out','server.pem','-days','1','-extfile','extensions.cnf',
             '-extensions','server_ext']]
        for args in commands:
            result=subprocess.run(['/usr/bin/openssl']+args,cwd=cls.folder,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
            if result.returncode:
                raise AssertionError('test certificate generation failed: '+result.stderr.decode('utf-8','replace'))
        cls.server_context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.server_context.minimum_version=ssl.TLSVersion.TLSv1_2
        cls.server_context.load_cert_chain(str(cls.folder/'server.pem'),str(cls.folder/'server.key'))

    def setUp(self):
        self.children=[]
        self.cancel=threading.Event()

    @contextlib.contextmanager
    def server(self,mode='body',body=b'{"ok":true}',status=200,encoding=None):
        listener=socket.socket()
        listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(.2)
        port=listener.getsockname()[1]
        stop=threading.Event()
        record=dict(requests=[],accepted=threading.Event(),headers=threading.Event(),
                    sent=0,tls=False,errors=[])
        def serve():
            raw=None
            try:
                while not stop.is_set():
                    try:raw,_=listener.accept();break
                    except socket.timeout:continue
                if raw is None:return
                record['accepted'].set();raw.settimeout(.8)
                if mode=='handshake-stall':
                    stop.wait(3);return
                with self.server_context.wrap_socket(raw,server_side=True) as connection:
                    record['tls']=True
                    data=bytearray()
                    while b'\r\n\r\n' not in data and len(data)<=8192:
                        block=connection.recv(1024)
                        if not block:return
                        data.extend(block)
                    record['requests'].append(bytes(data))
                    header=(f'HTTP/1.1 {status} Fixture\r\nContent-Type: application/json\r\n'
                            f'Content-Length: {len(body)}\r\nConnection: close\r\n')
                    if status==302:header+='Location: https://not-followed.example.edu/\r\n'
                    if encoding:header+='Content-Encoding: '+encoding+'\r\n'
                    header=(header+'\r\n').encode('ascii')
                    if mode=='header-trickle':
                        record['headers'].set()
                        for byte in header:
                            if stop.is_set():break
                            connection.sendall(bytes([byte]));record['sent']+=1
                            stop.wait(.02)
                    else:
                        connection.sendall(header);record['headers'].set()
                        if mode=='body-trickle':
                            for byte in body:
                                if stop.is_set():break
                                connection.sendall(bytes([byte]));record['sent']+=1
                                stop.wait(.02)
                        else:
                            connection.sendall(body);record['sent']=len(body)
            except (ssl.SSLError,OSError) as error:
                record['errors'].append(type(error).__name__)
            finally:
                if raw is not None:raw.close()
        thread=threading.Thread(target=serve);thread.start()
        try:yield port,record
        finally:
            stop.set();listener.close();thread.join(2)
            self.assertFalse(thread.is_alive(),'owned TLS fixture must stop')

    def driver(self,port,trust=True):
        script=self.folder/('child-'+str(port)+'.py')
        script.write_text(f'''import sys,socket,http.client
sys.path.insert(0,{str(ROOT)!r})
import imperium.canvas_read as module
from imperium.canvas_read_process import worker_main
original_context=module._verified_tls_context
def context():
 value=original_context()
 if {trust!r}: value.load_verify_locations(cafile={str(self.folder/'ca.pem')!r})
 assert value.check_hostname and value.verify_mode==module.ssl.CERT_REQUIRED
 return value
def loopback_connect(self):
 raw=socket.create_connection(('127.0.0.1',{port}),timeout=self.timeout)
 self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
module._verified_tls_context=context
module.http.client.HTTPSConnection.connect=loopback_connect
raise SystemExit(worker_main())
''')
        def factory(command,**kw):
            self.assertNotIn(TOKEN,repr(command));self.assertEqual(kw['env'],{})
            child=subprocess.Popen([sys.executable,'-I','-S',str(script)],**kw)
            self.children.append(child);return child
        return CanvasProcessTransport(_popen=factory)

    def client(self,driver,origin=ORIGIN):
        with patch('imperium.canvas_read_process.CanvasProcessTransport',return_value=driver):
            return CanvasReadClient(origin,lambda *args:True,lambda origin:TOKEN)

    def reaped(self):
        self.assertTrue(self.children)
        self.assertTrue(all(p.poll() is not None and p.stdin.closed and p.stdout.closed for p in self.children))

    def test_actual_verified_tls_http_client_worker_roundtrip(self):
        body=b'{\r\n"name":"caf\xc3\xa9 e\xcc\x81"\r\n}'
        with self.server(body=body) as (port,record):
            client=self.client(self.driver(port))
            page=client.read('course',71,cancel=self.cancel)
            self.assertEqual(page.content,body)
            self.assertTrue(record['tls']);self.assertEqual(len(record['requests']),1)
            request=record['requests'][0]
            self.assertIn(b'GET /api/v1/courses/71 HTTP/1.1\r\n',request)
            self.assertNotIn(TOKEN.encode(),request.split(b'\r\n',1)[0])
            self.assertIn(b'Authorization: Bearer '+TOKEN.encode()+b'\r\n',request)
            self.assertNotIn(b'Cookie:',request)
            self.assertEqual(self.children[-1].returncode,0);self.reaped()

    def test_wrong_hostname_and_untrusted_ca_refuse_before_http_bearer(self):
        for origin,trust in [('https://wrong.example.edu',True),(ORIGIN,False)]:
            with self.subTest(origin=origin,trust=trust),self.server() as (port,record):
                client=self.client(self.driver(port,trust),origin)
                with self.assertRaises(CanvasReadFault):client.read('course',71,cancel=self.cancel)
                self.assertTrue(record['accepted'].is_set())
                self.assertFalse(record['tls']);self.assertEqual(record['requests'],[])
                self.assertEqual(self.children[-1].returncode,1);self.reaped()

    def test_real_http_redirect_error_and_encoding_do_not_publish_or_retry(self):
        for status,encoding in [(302,None),(401,None),(200,'gzip')]:
            with self.subTest(status=status),self.server(status=status,encoding=encoding) as (port,record):
                client=self.client(self.driver(port))
                with self.assertRaises(CanvasReadFault):client.read('course',71,cancel=self.cancel)
                self.assertTrue(record['tls']);self.assertEqual(len(record['requests']),1)
                self.reaped()

    def test_real_tls_body_byte_boundary(self):
        for size in [65536,65537]:
            body=b'{"x":"'+b'a'*(size-8)+b'"}'
            self.assertEqual(len(body),size)
            with self.subTest(size=size),self.server(body=body) as (port,record):
                client=self.client(self.driver(port))
                if size==65536:self.assertEqual(client.read('course',71,cancel=self.cancel).content,body)
                else:
                    with self.assertRaises(CanvasReadFault):client.read('course',71,cancel=self.cancel)
                self.assertEqual(len(record['requests']),1);self.reaped()

    def test_parent_deadline_interrupts_real_tls_handshake_header_and_body_stalls(self):
        for mode in ['handshake-stall','header-trickle','body-trickle']:
            with self.subTest(mode=mode),self.server(mode=mode,body=b'x'*1000) as (port,record):
                driver=self.driver(port)
                start=time.monotonic()
                with self.assertRaises(CanvasWorkerFault):
                    driver.read(ORIGIN,PATH,TOKEN,.35,cancel=self.cancel)
                self.assertLess(time.monotonic()-start,2)
                self.assertTrue(record['accepted'].is_set())
                if mode!='handshake-stall':
                    self.assertTrue(record['tls']);self.assertEqual(len(record['requests']),1)
                    self.assertGreater(record['sent'],0)
                else:self.assertEqual(record['requests'],[])
                self.assertLess(self.children[-1].returncode,0);self.reaped()

    def test_client_close_after_actual_tls_request_discards_and_reaps(self):
        with self.server(mode='body-trickle',body=b'x'*1000) as (port,record):
            client=self.client(self.driver(port));outcomes=[]
            def run():
                try:outcomes.append(client.read('course',71,cancel=self.cancel))
                except CanvasReadFault:outcomes.append('refused')
            thread=threading.Thread(target=run);thread.start()
            self.assertTrue(record['headers'].wait(2))
            client.close();thread.join(2)
            self.assertFalse(thread.is_alive());self.assertEqual(outcomes,['refused'])
            self.assertEqual(len(record['requests']),1)
            self.assertLess(self.children[-1].returncode,0);self.reaped()


if __name__=='__main__':unittest.main()
