"""Private native controller framing and actual owned synthetic source launcher.

No native auth session, provider callback, account data or external effects.
"""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import unittest
from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.source_release import build_source_release
from tools.runtime_control import canvas_request,canvas_context,serve

ROOT=Path(__file__).resolve().parents[1]
CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
def request(number=1,op='context',**fields):
    return dict(profile='owned-canvas-auth-request-v1',id=number,command='canvas-auth',op=op,**fields)
def frame(value):return b'@cvauth '+json.dumps(value,separators=(',',':')).encode('ascii')+b'\n'

class FakeRuntime:
    def __init__(self):self.closed=False;self.calls=[];self.entered=threading.Event();self.release=threading.Event();self.count=0;self.lock=threading.Lock()
    def status(self):return dict(phase='stopped',closed=self.closed)
    def canvas_auth_context(self):return dict(profile='owned-canvas-auth-context-v1',owner_generation=0,
        publisher=dict(origin=CLIENT.origin,client_id=CLIENT.client_id,callback=CLIENT.callback,scopes=list(CLIENT.scopes)))
    def canvas_auth_request(self,op,**fields):
        with self.lock:
            self.calls.append((op,fields));self.count+=1
            if self.count==4:self.entered.set()
        self.release.wait(3)
        raise ValueError('PRIVATE_CALLBACK_CANARY')
    def stop(self):self.release.set()
    def close(self):self.closed=True;self.release.set()

class ControllerTests(unittest.TestCase):
    def test_context_is_closed_public_configuration_with_no_grant_or_dynamic_path(self):
        good=FakeRuntime().canvas_auth_context();self.assertEqual(canvas_context(good),CLIENT)
        for value in (dict(good,token='PRIVATE'),dict(good,owner_generation=True),dict(good,owner_generation=-1),dict(good,publisher=dict(good['publisher'],path='/tmp/config')),dict(good,publisher=dict(good['publisher'],scopes='all'))):
            with self.subTest(value=value),self.assertRaises(ValueError):canvas_context(value)
    def test_result_schema_refuses_secret_fields_and_wrong_publisher_before_native_output(self):
        class BadRuntime(FakeRuntime):
            def canvas_auth_request(self,op,**fields):return dict(access_token='PRIVATE_CALLBACK_CANARY',authorization_url='https://evil.example/')
        runtime=BadRuntime();sink=io.BytesIO()
        serve(runtime,io.BytesIO(frame(request(1,'begin',owner_generation=0,generation=0,human_confirmed=True))),sink)
        packets=[json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual(len(packets),2);self.assertEqual(packets[1]['reason'],'auth-unavailable');self.assertIsNone(packets[1]['result']);self.assertNotIn('PRIVATE_CALLBACK_CANARY',sink.getvalue().decode())
    def test_closed_envelope_rejects_extra_fields_wrong_owner_and_quiesce(self):
        good=request(2,'begin',owner_generation=0,generation=0,human_confirmed=True)
        canvas_request(good);canvas_request(request());canvas_request(request(3,'callback',owner_generation=0,callback_url=CLIENT.callback+'?state=x&code=y'))
        bad=[]
        for key,value in [('profile','wrong'),('owner_generation',True),('owner_generation',-1),('owner_generation',2**63),('human_confirmed',False),('generation',True),('op','quiesce')]:
            v=copy.deepcopy(good);v[key]=value;bad.append(v)
        bad += [dict(good,client_secret='PRIVATE'),dict(good,path='/tmp/user-config'),request(2,'status'),dict(request(),owner_generation=0)]
        for value in bad:
            with self.subTest(value=value),self.assertRaises(ValueError):canvas_request(value)
    def test_auth_cannot_use_old_short_frame_or_other_extended_prefix(self):
        for raw in (json.dumps(request()).encode()+b'\n',b'@reopen '+json.dumps(request()).encode()+b'\n',b'@cvauth {"id":1,"id":2,"command":"canvas-auth"}\n',b'@cvauth '+b'x'*16377+b'\n'):
            runtime=FakeRuntime();sink=io.BytesIO();serve(runtime,io.BytesIO(raw),sink)
            self.assertTrue(runtime.closed);self.assertEqual(runtime.calls,[]);self.assertEqual(len(sink.getvalue().splitlines()),1)
    def test_four_auth_calls_do_not_block_status_stop_or_final_cleanup_and_errors_are_fixed(self):
        runtime=FakeRuntime();a,b=os.pipe();c,d=os.pipe()
        source=os.fdopen(a,'rb',buffering=0);writer=os.fdopen(b,'wb',buffering=0)
        reader=os.fdopen(c,'rb',buffering=0);sink=os.fdopen(d,'wb',buffering=0)
        thread=threading.Thread(target=serve,args=(runtime,source,sink));thread.start()
        try:
            self.assertEqual(json.loads(reader.readline())['id'],0)
            for n in range(1,5):writer.write(frame(request(n,'callback',owner_generation=0,callback_url=CLIENT.callback+'?code=PRIVATE_CALLBACK_CANARY&state=x')))
            self.assertTrue(runtime.entered.wait(2))
            writer.write(frame(request(5,'status',owner_generation=0)))
            busy=json.loads(reader.readline());self.assertEqual((busy['id'],busy['reason']),(5,'busy'))
            writer.write(b'{"id":6,"command":"status"}\n');status=json.loads(reader.readline());self.assertEqual(status['id'],6)
            writer.write(b'{"id":7,"command":"stop"}\n')
            packets=[json.loads(reader.readline()) for _ in range(5)]
            self.assertEqual({p['id'] for p in packets},{1,2,3,4,7})
            for p in packets:
                if p['id']!=7:self.assertEqual((p['ok'],p['result'],p['reason']),(False,None,'auth-unavailable'));self.assertNotIn('PRIVATE_CALLBACK_CANARY',json.dumps(p))
            writer.close();thread.join(3);self.assertFalse(thread.is_alive());self.assertTrue(runtime.closed)
        finally:
            writer.close();runtime.release.set();thread.join(4)
            for stream in (source,reader,sink):stream.close()
    def test_actual_reviewed_source_controller_context_begin_cancel_and_owner_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();release=root/'release';state=root/'state'
            build_source_release(release,root/'config',CLIENT.origin,canvas_client=CLIENT)
            digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
            script='import sys;sys.path.insert(0,'+repr(str(ROOT))+');from tools.runtime_control import run;run(dict(release=sys.argv[1],record_sha256=sys.argv[2],state=sys.argv[3]))'
            p=subprocess.Popen([sys.executable,'-I','-S','-B','-c',script,str(release),digest,str(state)],cwd='/',env={},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,close_fds=True)
            def read():
                self.assertTrue(select.select([p.stdout],[],[],8)[0]);line=p.stdout.readline(16385);self.assertLessEqual(len(line),16384);return json.loads(line)
            def send(value,auth=True):p.stdin.write(frame(value) if auth else json.dumps(value).encode()+b'\n');p.stdin.flush();return read()
            try:
                self.assertEqual(read()['id'],0)
                self.assertTrue(send(dict(id=1,command='start'),False)['ok'])
                context=send(request(2));self.assertTrue(context['ok']);owner=context['result']['owner_generation'];self.assertEqual(context['result']['publisher']['callback'],CLIENT.callback)
                start=send(request(3,'begin',owner_generation=owner,generation=0,human_confirmed=True));self.assertTrue(start['ok']);self.assertEqual(start['owner_generation'],owner)
                generation=start['result']['generation'];self.assertIn('/login/oauth2/auth?',start['result']['authorization_url'])
                cancel=send(request(4,'cancel',owner_generation=owner,generation=generation));self.assertEqual(cancel['result']['phase'],'disconnected');self.assertFalse(cancel['result']['processing'])
                self.assertTrue(send(dict(id=5,command='stop'),False)['ok'])
                self.assertTrue(send(dict(id=6,command='start'),False)['ok'])
                stale=send(request(7,'begin',owner_generation=owner,generation=0,human_confirmed=True));self.assertEqual((stale['ok'],stale['result'],stale['reason']),(False,None,'auth-unavailable'))
                context=send(request(8));new_owner=context['result']['owner_generation'];self.assertNotEqual(owner,new_owner)
                status=send(request(9,'status',owner_generation=new_owner));self.assertEqual(status['result']['phase'],'disconnected');self.assertEqual(status['result']['generation'],0)
                self.assertTrue(send(dict(id=10,command='close'),False)['ok']);p.wait(timeout=8);self.assertEqual(p.returncode,0);self.assertEqual(p.stderr.read(),b'')
            finally:
                if p.poll() is None:p.kill();p.wait(timeout=3)
                for stream in (p.stdin,p.stdout,p.stderr):stream.close()

if __name__=='__main__':unittest.main()
