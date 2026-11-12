"""Owned synthetic token pipes/fake HTTPS only; no provider or private grant."""
import base64
import io
import json
import os
from pathlib import Path
import signal
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from imperium import canvas_read_process as w
from imperium.canvas_connection_setup import CanvasPublicClient, CanvasPublicAuthorization, CanvasAuthFault

CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
FIELDS=dict(grant_type='authorization_code',client_id='1234',redirect_uri=CLIENT.callback,code='CODE_CANARY',code_verifier='V'*43)
BODY=json.dumps(dict(access_token='ACCESS_CANARY',refresh_token='REFRESH_CANARY',token_type='Bearer',expires_in=60,user={'id':42})).encode()
def reply(body=BODY):return w._frame(dict(profile='canvas-public-token-response-v1',body=base64.b64encode(body).decode()),w.TOKEN_REPLY_CAP)

class SchemaTests(unittest.TestCase):
    def worker(self,packet,post=None):
        out=io.BytesIO();seen=[]
        def invoke(*args):seen.append(args);return BODY
        with patch.object(sys,'stdin',types.SimpleNamespace(buffer=io.BytesIO(packet))),patch.object(sys,'stdout',types.SimpleNamespace(buffer=out)):
            result=w.token_worker_main(_post=invoke if post is None else post)
        return result,out.getvalue(),seen
    def test_closed_token_request_and_exact_secret_frame_roundtrip(self):
        packet=w._frame(w._token_request(CLIENT,FIELDS,1),w.TOKEN_REQUEST_CAP)
        code,out,seen=self.worker(packet)
        self.assertEqual(code,0);self.assertEqual(w._token_reply(out),BODY);self.assertEqual(len(seen),1)
        self.assertEqual(seen[0][0],CLIENT);self.assertEqual(seen[0][1],FIELDS)
        refresh=dict(grant_type='refresh_token',client_id='1234',redirect_uri=CLIENT.callback,refresh_token='REFRESH_CANARY')
        self.assertEqual(w._token_request(CLIENT,refresh,30)['fields'],refresh)
    def test_unknown_fields_secrets_endpoint_scope_and_config_injection_refuse(self):
        bad=[dict(FIELDS,client_secret='NO_SECRET'),dict(FIELDS,path='/api/v1/users'),dict(FIELDS,grant_type='client_credentials'),dict(FIELDS,client_id='5678'),dict(FIELDS,redirect_uri='https://evil.example/cb'),dict(FIELDS,code='x\n'),dict(FIELDS,code_verifier='short'),dict(FIELDS,code_verifier='V'*129),dict(FIELDS,code_verifier=True),dict(FIELDS,client_id=True)]
        for fields in bad:
            with self.subTest(fields=fields),self.assertRaises(ValueError):w._token_request(CLIENT,fields,1)
        for timeout in (True,0,-1,31,float('nan'),float('inf')):
            with self.assertRaises(ValueError):w._token_request(CLIENT,FIELDS,timeout)
    def test_worker_rejects_duplicate_trailing_truncated_and_wrong_profiles_before_post(self):
        value=w._token_request(CLIENT,FIELDS,1);valid=w._frame(value,w.TOKEN_REQUEST_CAP)
        duplicate=json.dumps(value)[:-1]+',"profile":"canvas-public-token-request-v1"}'
        bad=[b'',valid[:3],valid[:-1],valid+b'x',struct.pack('>I',w.TOKEN_REQUEST_CAP+1),struct.pack('>I',len(duplicate))+duplicate.encode()]
        for change in ({'profile':'wrong'},{'scopes':['url:POST|/api/v1/courses']},{'fields':dict(FIELDS,client_secret='CANARY')},{'extra':True}):
            bad.append(w._frame(dict(value,**change),w.TOKEN_REQUEST_CAP))
        for packet in bad:
            code,out,seen=self.worker(packet);self.assertEqual((code,out,seen),(1,b'',[]))
    def test_worker_failure_and_invalid_response_emit_nothing(self):
        packet=w._frame(w._token_request(CLIENT,FIELDS,1),w.TOKEN_REQUEST_CAP)
        def failed(*args):raise RuntimeError('REFRESH_CANARY')
        for post in (failed,lambda *args:b'',lambda *args:b'x'*16385,lambda *args:True):
            code,out,_=self.worker(packet,post);self.assertEqual((code,out),(1,b''))
    def test_reply_bounds_shape_duplicate_profile_and_encoding(self):
        duplicate=b'{"profile":"canvas-public-token-response-v1","profile":"canvas-public-token-response-v1","body":"eA=="}'
        bad=[b'',reply()+b'x',reply()[:-1],struct.pack('>I',0),struct.pack('>I',w.TOKEN_REPLY_CAP+1),struct.pack('>I',len(duplicate))+duplicate]
        for value in ({'profile':'wrong','body':'eA=='},{'profile':'canvas-public-token-response-v1','body':'%%%'} ,{'profile':'canvas-public-token-response-v1','body':''},{'profile':'canvas-public-token-response-v1','body':True},{'profile':'canvas-public-token-response-v1','body':'eA==','extra':True}):bad.append(w._frame(value,w.TOKEN_REPLY_CAP))
        for raw in bad:
            with self.assertRaises((ValueError,TypeError)):w._token_reply(raw)

class HTTPTests(unittest.TestCase):
    def post(self,status=200,kind='application/json; charset=utf-8',encoding=None,body=BODY,read_error=False):
        seen={}
        class Response:
            def __init__(self):self.status=status
            def getheader(self,key):return kind if key=='Content-Type' else encoding
            def read(self,cap):
                seen['cap']=cap
                if read_error:raise RuntimeError('ACCESS_CANARY')
                return body
        class Connection:
            def __init__(self,host,**options):seen['host']=host;seen['options']=options
            def request(self,*args,**kwargs):seen['request']=(args,kwargs)
            def getresponse(self):return Response()
            def close(self):seen['closed']=True
        with patch('http.client.HTTPSConnection',Connection):
            try:result=w._token_https_post(CLIENT,FIELDS,1)
            except Exception as exc:result=exc
        return result,seen
    def test_fixed_post_verified_tls_form_and_no_ambient_cookie_auth_headers(self):
        result,seen=self.post();self.assertEqual(result,BODY);self.assertTrue(seen['closed'])
        self.assertEqual((seen['host'],seen['options']['port']),('school.example.test',443))
        ctx=seen['options']['context'];self.assertTrue(ctx.check_hostname);self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)
        self.assertIsNone(getattr(ctx,'keylog_filename',None))
        args,kw=seen['request'];self.assertEqual(args,('POST','/login/oauth2/token'))
        self.assertEqual(parse_qs(kw['body'].decode()),{k:[v] for k,v in FIELDS.items()})
        self.assertEqual(set(kw['headers']),{'Content-Type','Accept','Accept-Encoding'});self.assertEqual(seen['cap'],16385)
    def test_redirect_error_type_encoding_and_body_boundaries_close_without_follow(self):
        for options in (dict(status=301),dict(status=401),dict(status=True),dict(kind='text/html'),dict(kind='x'*257),dict(encoding='gzip'),dict(body=b''),dict(body=b'x'*16385),dict(read_error=True)):
            result,seen=self.post(**options);self.assertIsInstance(result,Exception);self.assertTrue(seen['closed'])
            if any(k in options for k in ('status','kind','encoding')):self.assertNotIn('cap',seen)
    def test_default_sslkeylog_environment_is_not_used(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'keys'
            with patch.dict(os.environ,{'SSLKEYLOGFILE':str(target)}):result,seen=self.post()
            self.assertEqual(result,BODY);self.assertFalse(target.exists());self.assertIsNone(getattr(seen['options']['context'],'keylog_filename',None))

class ProcessTests(unittest.TestCase):
    def setUp(self):self.processes=[];self.commands=[]
    def tearDown(self):
        for p in self.processes:
            if p.poll() is None:p.kill()
            p.wait(timeout=2)
            for pipe in (p.stdin,p.stdout):
                if not pipe.closed:pipe.close()
    def spawn(self,script):
        def invoke(command,**options):
            self.commands.append((command,dict(options)))
            p=subprocess.Popen([sys.executable,'-I','-S','-B','-c',script],**options);self.processes.append(p);return p
        return invoke
    def transport(self,script):
        obj=w.CanvasTokenProcessTransport(CLIENT,_popen=self.spawn(script));self.addCleanup(obj.close);return obj
    def test_actual_child_pipe_and_secret_free_argv_environment(self):
        script='import sys,struct,json,base64; h=sys.stdin.buffer.read(4); n=struct.unpack(">I",h)[0]; v=json.loads(sys.stdin.buffer.read(n)); assert not sys.stdin.buffer.read(1); assert v["fields"]["code"]=="CODE_CANARY"; body='+repr(BODY)+'; o=json.dumps({"profile":"canvas-public-token-response-v1","body":base64.b64encode(body).decode()}).encode();sys.stdout.buffer.write(struct.pack(">I",len(o))+o);sys.stdout.buffer.flush()'
        obj=self.transport(script);self.assertEqual(obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2),BODY)
        command,options=self.commands[0];self.assertNotIn('CANARY',repr(command));self.assertEqual(command[1:4],['-I','-S','-B']);self.assertEqual(command[-1],'--canvas-token-exchange-v1')
        self.assertEqual(options['env'],{});self.assertEqual(options['cwd'],'/');self.assertTrue(options['close_fds']);self.assertEqual(options['stderr'],subprocess.DEVNULL)
        self.assertEqual(self.processes[0].returncode,0);self.assertTrue(self.processes[0].stdin.closed);self.assertTrue(self.processes[0].stdout.closed)
    def test_invalid_input_pre_cancel_and_closed_do_not_spawn(self):
        def never(*args,**kw):self.fail('spawned')
        obj=w.CanvasTokenProcessTransport(CLIENT,_popen=never);event=threading.Event();event.set()
        for origin,fields,cancel,timeout in [(CLIENT.origin,FIELDS,event,1),('https://evil.example',FIELDS,threading.Event(),1),(CLIENT.origin,dict(FIELDS,extra=True),threading.Event(),1),(CLIENT.origin,FIELDS,threading.Event(),31)]:
            with self.assertRaises(w.CanvasWorkerFault):obj(origin,fields,cancel=cancel,timeout=timeout)
        obj.close()
        with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=1)
    def test_timeout_kills_reaps_and_closes_stalled_owned_child(self):
        obj=self.transport('import signal;signal.pause()')
        with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=.1)
        self.assertIsNotNone(self.processes[0].returncode);self.assertTrue(self.processes[0].stdin.closed);self.assertTrue(self.processes[0].stdout.closed)
    def test_cancel_and_close_signal_owned_child_and_refuse_overlap(self):
        entered=threading.Event();out=[]
        real=self.spawn('import signal;signal.pause()')
        def start(*args,**kw):p=real(*args,**kw);entered.set();return p
        obj=w.CanvasTokenProcessTransport(CLIENT,_popen=start);event=threading.Event()
        def run():
            try:out.append(obj(CLIENT.origin,FIELDS,cancel=event,timeout=2))
            except w.CanvasWorkerFault as exc:out.append(str(exc))
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2))
            with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=1)
            obj.close();self.assertTrue(event.is_set())
        finally:thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(out,['canvas-token-worker-unavailable']);self.assertIsNotNone(self.processes[0].returncode)
    def test_oversize_trailing_and_failed_child_output_refuse(self):
        for script in ('import sys;sys.stdout.buffer.write(b"x"*30000)', 'import sys;sys.stdout.buffer.write('+repr(reply()+b'x')+')', 'import sys;sys.exit(7)'):
            obj=self.transport(script)
            with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2)
    def test_valid_reply_before_exit_and_partial_header_stall_never_publish(self):
        for prefix in (reply(), b'\x00\x00'):
            script='import sys,signal;sys.stdout.buffer.write('+repr(prefix)+');sys.stdout.buffer.flush();signal.pause()'
            obj=self.transport(script)
            with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=.1)
            self.assertIsNotNone(self.processes[-1].returncode)
    def test_spawn_failure_is_secret_free_and_does_not_retain_active_slot(self):
        def failed(*args,**kw):raise RuntimeError('REFRESH_CANARY')
        obj=w.CanvasTokenProcessTransport(CLIENT,_popen=failed)
        with self.assertRaises(w.CanvasWorkerFault) as caught:obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=1)
        self.assertIsNone(caught.exception.__context__);self.assertNotIn('CANARY',str(caught.exception));self.assertIsNone(obj._event);obj.close()
    def test_maximum_body_drains_pipe_and_one_byte_over_refuses(self):
        for size in (w.TOKEN_BODY_CAP,w.TOKEN_BODY_CAP+1):
            packet=reply(b'x'*size)
            script='import sys;sys.stdin.buffer.read();sys.stdout.buffer.write('+repr(packet)+');sys.stdout.buffer.flush()'
            obj=self.transport(script)
            if size==w.TOKEN_BODY_CAP:self.assertEqual(obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2),b'x'*size)
            else:
                with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2)
    def test_actual_product_cli_token_mode_and_unknown_mode_fail_silently_before_network(self):
        command=[sys.executable,'-I','-S','-B',str(Path(w.__file__).resolve())]
        invalid=w._frame({'profile':'not-the-token-profile'},w.TOKEN_REQUEST_CAP)
        for args in (['--canvas-token-exchange-v1'],['--unknown-mode']):
            result=subprocess.run(command+args,input=invalid,capture_output=True,timeout=3,cwd='/',env={})
            self.assertEqual((result.returncode,result.stdout,result.stderr),(1,b'',b''))
    def test_child_self_deadline_terminates_blocked_post_without_parent_kill(self):
        packet=w._frame(w._token_request(CLIENT,FIELDS,.1),w.TOKEN_REQUEST_CAP)
        script='import sys,signal;sys.path.insert(0,'+repr(str(Path(w.__file__).resolve().parents[1]))+');from imperium import canvas_read_process as w;raise SystemExit(w.token_worker_main(_post=lambda *args:signal.pause()))'
        result=subprocess.run([sys.executable,'-I','-S','-B','-c',script],input=packet,capture_output=True,timeout=3,cwd='/',env={})
        self.assertEqual((result.returncode,result.stdout,result.stderr),(1,b'',b''))
    def test_success_cancels_child_watchdog_instead_of_killing_later_work(self):
        packet=w._frame(w._token_request(CLIENT,FIELDS,.05),w.TOKEN_REQUEST_CAP)
        script='import sys,signal,threading,os;sys.path.insert(0,'+repr(str(Path(w.__file__).resolve().parents[1]))+');from imperium import canvas_read_process as w;assert w.token_worker_main(_post=lambda *args:'+repr(BODY)+')==0;threading.Timer(.15,lambda:os._exit(7)).start();signal.pause()'
        result=subprocess.run([sys.executable,'-I','-S','-B','-c',script],input=packet,capture_output=True,timeout=3,cwd='/',env={})
        self.assertEqual(result.returncode,7);self.assertEqual(w._token_reply(result.stdout),BODY);self.assertEqual(result.stderr,b'')
    def test_uncertain_reap_poisons_reuse_and_retains_owned_handle(self):
        script='import sys;sys.exit(1)'
        spawn=self.spawn(script)
        class Uncertain:
            def __init__(self,process):self.process=process
            def __getattr__(self,key):return getattr(self.process,key)
            def wait(self,timeout=None):raise subprocess.TimeoutExpired('synthetic-owned-worker',timeout)
        obj=w.CanvasTokenProcessTransport(CLIENT,_popen=lambda *args,**kw:Uncertain(spawn(*args,**kw)))
        self.addCleanup(obj.close)
        with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2)
        self.assertIsNotNone(obj._unreaped)
        with self.assertRaises(w.CanvasWorkerFault):obj(CLIENT.origin,FIELDS,cancel=threading.Event(),timeout=2)
        self.assertEqual(len(self.processes),1)
    def test_default_owner_constructs_without_io_and_closes_owned_adapter(self):
        real=w.CanvasTokenProcessTransport;made=[]
        def factory(client):
            def never(*args,**kw):self.fail('unexpected child')
            made.append(real(client,_popen=never));return made[-1]
        with patch.object(w,'CanvasTokenProcessTransport',side_effect=factory):auth=CanvasPublicAuthorization(CLIENT)
        self.assertEqual(auth.snapshot()['phase'],'disconnected');auth.begin(expected_generation=0,human_confirmed=True);self.assertEqual(auth.snapshot()['phase'],'authorizing');auth.close();self.assertTrue(made[0]._closed)
    def test_protocol_and_real_owned_pipe_complete_synthetic_callback_only(self):
        script='import sys,struct,json,base64;h=sys.stdin.buffer.read(4);n=struct.unpack(">I",h)[0];v=json.loads(sys.stdin.buffer.read(n));assert v["fields"]["grant_type"]=="authorization_code";assert not sys.stdin.buffer.read(1);body='+repr(BODY)+';o=json.dumps({"profile":"canvas-public-token-response-v1","body":base64.b64encode(body).decode()}).encode();sys.stdout.buffer.write(struct.pack(">I",len(o))+o);sys.stdout.buffer.flush()'
        obj=self.transport(script);auth=CanvasPublicAuthorization(CLIENT,obj);self.addCleanup(auth.close)
        url=auth.begin(expected_generation=0,human_confirmed=True)['authorization_url'];state=parse_qs(urlsplit(url).query)['state'][0]
        status=auth.complete(CLIENT.callback+'?'+urlencode(dict(state=state,code='CODE_CANARY')))
        self.assertEqual((status['phase'],status['user_id']),('connected','42'));self.assertFalse(status['processing']);self.assertNotIn('CANARY',repr(status))

if __name__=='__main__':unittest.main()
