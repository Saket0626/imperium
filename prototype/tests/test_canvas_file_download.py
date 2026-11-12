"""Synthetic binary worker and HTTP boundaries; no actual downloads/accounts."""
import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from imperium.canvas_file_download import (BODY_CAP, RESPONSE_CAP, CanvasFileProcessTransport,
    _request, _reply, _https_pdf, download_path)
from imperium.canvas_read_process import CanvasWorkerFault, _frame, _request as json_request

ROOT=Path(__file__).resolve().parents[1]
ORIGIN='https://school.example.test'
PATH='/courses/82/files/91/download'
TOKEN='SYNTHETIC_FILE_TOKEN'

class FileWorkerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='imperium-file-worker-');self.addCleanup(temp.cleanup)
        self.script=Path(temp.name)/'worker.py';self.children=[];self.commands=[];self.options=[]
        self.cancel=threading.Event()
    def driver(self,code):
        self.script.write_text(code)
        def spawn(command,**options):
            self.commands.append(command);self.options.append(options.copy())
            child=subprocess.Popen([sys.executable,'-I','-S','-B',str(self.script)],**options)
            self.children.append(child);return child
        return CanvasFileProcessTransport(_popen=spawn)
    def script_for(self,size):
        return f'''import sys
sys.path.insert(0,{str(ROOT)!r})
from imperium.canvas_file_download import worker_main
def get(origin,path,token,timeout):
 assert origin=={ORIGIN!r} and path=={PATH!r} and token=={TOKEN!r}
 return 200,'application/pdf',None,b'%PDF-'+b'x'*({size}-5)
raise SystemExit(worker_main(_get=get))
'''
    def read(self,driver,timeout=1):return driver.read(ORIGIN,PATH,TOKEN,timeout,cancel=self.cancel)
    def reaped(self):
        self.assertTrue(self.children)
        for child in self.children:
            self.assertIsNotNone(child.poll());self.assertTrue(child.stdin.closed and child.stdout.closed)
    def test_real_child_full_pdf_boundary_and_oversize_refusal(self):
        for size in (BODY_CAP,BODY_CAP+1):
            driver=self.driver(self.script_for(size))
            if size==BODY_CAP:self.assertEqual(len(self.read(driver,2)[3]),size)
            else:
                with self.assertRaises(CanvasWorkerFault):self.read(driver,2)
            self.reaped()
        self.assertNotIn(TOKEN,repr(self.commands));self.assertNotIn(TOKEN,repr(self.options))
        self.assertEqual(self.options[0]['env'],{});self.assertEqual(self.options[0]['cwd'],'/')
        self.assertTrue(self.options[0]['close_fds']);self.assertEqual(self.options[0]['stderr'],subprocess.DEVNULL)
    def test_stall_is_killed_and_reaped_without_publishing(self):
        driver=self.driver('import time;time.sleep(30)')
        start=time.monotonic()
        with self.assertRaises(CanvasWorkerFault):self.read(driver,.1)
        self.assertLess(time.monotonic()-start,2);self.reaped()
    def test_cancel_and_close_abort_pending_response(self):
        for close in (False,True):
            self.cancel=threading.Event();driver=self.driver('import time;time.sleep(30)')
            timer=threading.Timer(.06,driver.close if close else self.cancel.set);timer.start()
            try:
                with self.assertRaises(CanvasWorkerFault):self.read(driver,1)
            finally:timer.join()
            self.reaped()
    def test_reply_then_stall_and_trailing_bytes_are_not_accepted(self):
        reply=dict(status=200,content_type='application/pdf',encoding=None,body=base64.b64encode(b'%PDF-fixture').decode())
        packet=_frame(reply,RESPONSE_CAP)
        for tail in ('import time;time.sleep(30)',"os.write(1,b'extra')"):
            driver=self.driver(f'import os;os.write(1,{packet!r});'+tail)
            with self.assertRaises(CanvasWorkerFault):self.read(driver,.1)
            self.reaped()
    def test_invalid_route_refuses_before_child_and_json_worker_stays_closed(self):
        driver=self.driver(self.script_for(20))
        for path in ('/api/v1'+PATH,PATH+'?verifier=x',PATH.replace('/91/','/092/'),
                     PATH.replace('/82/','/0/'),'/files/91/download',PATH.replace('/82/','/9223372036854775808/')):
            with self.subTest(path=path),self.assertRaises(CanvasWorkerFault):
                driver.read(ORIGIN,path,TOKEN,1,cancel=self.cancel)
        self.assertEqual(self.children,[])
        with self.assertRaises(ValueError):json_request(ORIGIN,PATH,TOKEN,1)
    def test_child_command_targets_only_packaged_module(self):
        driver=CanvasFileProcessTransport()
        self.assertEqual(driver._command()[1:4],['-I','-S','-B'])
        self.assertEqual(Path(driver._command()[-1]),ROOT/'imperium/canvas_file_download.py')
    def test_default_worker_imports_under_isolated_flags_without_network(self):
        result=subprocess.run([sys.executable,'-I','-S','-B',str(ROOT/'imperium/canvas_file_download.py')],
            input=b'bad',capture_output=True,timeout=2,env={},cwd='/')
        self.assertEqual(result.returncode,1);self.assertEqual(result.stdout,b'');self.assertEqual(result.stderr,b'')
    def test_frame_decoder_rejects_authority_expansion_and_malformed_bytes(self):
        good=dict(status=200,content_type='application/pdf',encoding=None,body=base64.b64encode(b'%PDF-fixture').decode())
        for change in (dict(status=302),dict(content_type='text/html'),dict(encoding='gzip'),
                       dict(body='@@'),dict(body=base64.b64encode(b'html').decode()),dict(url=ORIGIN)):
            with self.subTest(change=change),self.assertRaises(ValueError):_reply(_frame(dict(good,**change),RESPONSE_CAP))
        duplicate=b'{"status":200,"status":200,"content_type":"application/pdf","encoding":null,"body":"JVBERi0="}'
        with self.assertRaises(ValueError):_reply(struct.pack('>I',len(duplicate))+duplicate)

class FileHTTPTests(unittest.TestCase):
    def setUp(self):
        self.status=200;self.headers={'Content-Type':'application/pdf','Content-Length':'12'}
        self.body=b'%PDF-fixture';self.requests=[];self.reads=[];self.closed=False
    def request(self,*args,**kw):self.requests.append((args,kw))
    def getresponse(self):return self
    def getheader(self,name):self.assertNotEqual(name,'Location');return self.headers.get(name)
    def read(self,size):self.reads.append(size);return self.body
    def close(self):self.closed=True
    def call(self):
        with patch('imperium.canvas_file_download.http.client.HTTPSConnection',return_value=self) as connection,patch('imperium.canvas_read._verified_tls_context',return_value=object()):
            view=_https_pdf(ORIGIN,PATH,TOKEN,1)
            self.assertEqual(connection.call_args.args,('school.example.test',))
            self.assertEqual(connection.call_args.kwargs['port'],443)
            return view
    def test_fixed_origin_header_and_identity_body(self):
        self.assertEqual(self.call()[3],self.body);self.assertTrue(self.closed)
        self.assertEqual(self.requests[0][0],('GET',PATH));self.assertEqual(self.reads,[BODY_CAP+1])
        self.assertEqual(set(self.requests[0][1]['headers']),{'Authorization','Accept','Accept-Encoding'})
    def test_redirects_and_errors_never_read_body_or_location(self):
        for status in (301,302,303,307,308,401,403,404,429,500):
            self.status=status
            with self.subTest(status=status),self.assertRaises(ValueError):self.call()
        self.assertTrue(self.closed);self.assertEqual(self.reads,[])
    def test_declaration_and_length_mismatch_refuse(self):
        for fields in (dict(**{'Content-Type':'text/html'}),dict(**{'Content-Encoding':'gzip'}),
                       dict(**{'Content-Length':str(BODY_CAP+1)}),dict(**{'Content-Length':'12,12'}),
                       dict(**{'Content-Length':'13'})):
            old=dict(self.headers);self.headers.update(fields)
            with self.subTest(fields=fields),self.assertRaises(ValueError):self.call()
            self.headers=old
        self.assertTrue(self.closed)

class FileReleaseBoundaryTests(unittest.TestCase):
    def test_unadopted_binary_worker_is_recognized_but_not_copied_or_enabled(self):
        from imperium.source_release import build_source_release
        with tempfile.TemporaryDirectory(prefix='imperium-file-unadopted-') as directory:
            root=Path(directory).resolve()
            result=build_source_release(root/'release',root/'config',ORIGIN)
            self.assertEqual(len(result['payload_sha256']),107)
            self.assertNotIn('imperium/canvas_file_download.py',result['payload_sha256'])
            self.assertFalse((root/'release/payload/imperium/canvas_file_download.py').exists())

class OwnedFileByteAuthorityTests(unittest.TestCase):
    def setUp(self):
        from urllib.parse import parse_qs,urlsplit,urlencode
        from imperium.canvas_connection_setup import CanvasPublicAuthorization,CanvasPublicClient
        from imperium.source_release import SYLLABUS_FILE_SCOPE,DOWNLOAD_SCOPE
        self.client=CanvasPublicClient(ORIGIN,'42','https://publisher.example.test/oauth/canvas',(SYLLABUS_FILE_SCOPE,DOWNLOAD_SCOPE))
        token=json.dumps(dict(access_token='synthetic-access',refresh_token='synthetic-refresh',
            token_type='Bearer',expires_in=60,user=dict(id=125,name='Fixture'))).encode()
        self.auth=CanvasPublicAuthorization(self.client,lambda *_,**__:token);self.addCleanup(self.auth.close)
        pending=self.auth.begin(expected_generation=0,human_confirmed=True)
        state=parse_qs(urlsplit(pending['authorization_url']).query)['state'][0]
        account=self.auth.complete(self.client.callback+'?'+urlencode(dict(code='fixture',state=state)))
        self.binding={k:account[k] for k in ('connection_id','generation','user_id')}
        self.body=b'%PDF-fixture'
        self.metadata=dict(profile='canvas-syllabus-file-metadata-v1',origin=ORIGIN,course_id='82',file_id='91',
            source_sha256='b'*64,display_name='Syllabus.pdf',declared_mime='application/pdf',declared_size=len(self.body),
            access='reported-available',destination=dict(kind='same-origin',host='school.example.test'),
            bytes_admitted=False,pdf_bytes_verified=False,recipient_verified=False)
        self.calls=[];self.grants=[];self.closed=0;self.allowed=True;self.clean=True;self.on_read=lambda:None

    def read(self,**changes):
        def admitted(*binding):
            self.grants.append(binding)
            return self.allowed
        owner=self
        class Transport:
            def read(self,origin,path,token,timeout,*,cancel):
                owner.calls.append((origin,path,timeout,cancel.is_set()))
                owner.on_read()
                return 200,'application/pdf',None,owner.body
            def close(self):owner.closed+=1
            def cleanup_confirmed(self):return owner.clean
        values=dict(self.binding,metadata=self.metadata,metadata_sha256='b'*64,admitted=admitted,_transport=Transport())
        values.update(changes)
        return self.auth.read_course_file_bytes('82','91',**values)

    def test_exact_account_scope_path_and_reviewed_size(self):
        self.assertEqual(self.read(),self.body)
        self.assertEqual(self.calls,[(ORIGIN,'/courses/82/files/91/download',5,False)])
        self.assertEqual(self.closed,1)
        self.assertEqual(self.grants[0],(ORIGIN,self.binding['user_id'],self.binding['connection_id'],
            self.binding['generation'],'url:GET|/courses/:course_id/files/:file_id/download',
            '/courses/82/files/91/download','local-syllabus-file-bytes','b'*64,len(self.body)))

    def test_stale_source_account_and_denied_admission_do_not_read(self):
        from imperium.canvas_connection_setup import CanvasAuthFault
        for change in (dict(metadata_sha256='a'*64),dict(user_id='126'),dict(generation=0),
                       dict(metadata=dict(self.metadata,access='unknown')),dict(metadata=dict(self.metadata,file_id='92'))):
            with self.subTest(change=change),self.assertRaises(CanvasAuthFault):self.read(**change)
        self.allowed=False
        with self.assertRaises(CanvasAuthFault):self.read()
        self.assertEqual(self.calls,[])
        self.assertEqual(self.closed,0)

    def test_size_change_revocation_and_disconnect_discard_bytes(self):
        from imperium.canvas_connection_setup import CanvasAuthFault
        original=self.body;self.body+=b'x'
        with self.assertRaises(CanvasAuthFault):self.read()
        self.body=original;self.on_read=lambda:setattr(self,'allowed',False)
        with self.assertRaises(CanvasAuthFault):self.read()
        self.allowed=True
        self.on_read=lambda:self.auth.disconnect(expected_generation=self.binding['generation'])
        with self.assertRaises(CanvasAuthFault):self.read()
        self.assertEqual(self.closed,3)

    def test_unconfirmed_owned_worker_cleanup_refuses_publication_and_second_read(self):
        from imperium.canvas_connection_setup import CanvasAuthFault
        self.clean=False
        with self.assertRaises(CanvasAuthFault):self.read()
        self.assertFalse(self.auth.file_cleanup_confirmed())
        with self.assertRaises(CanvasAuthFault):self.read()
        self.assertEqual(len(self.calls),1)
        self.clean=True
        self.assertTrue(self.auth.file_cleanup_confirmed())

    def test_byte_worker_is_packaged_only_with_both_scopes_and_explicit_channel(self):
        from imperium.source_release import build_source_release,DOWNLOAD_SCOPE,SYLLABUS_FILE_SCOPE
        from imperium.canvas_connection_setup import CanvasPublicClient
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            from imperium.canvas_connection_setup import CanvasAuthFault
            from imperium.runtime import RuntimeFault
            with self.assertRaises(CanvasAuthFault):
                CanvasPublicClient(self.client.origin,self.client.client_id,self.client.callback,(DOWNLOAD_SCOPE,))
            with self.assertRaises(RuntimeFault):
                build_source_release(root/'unreviewed',root/'config-x',ORIGIN,canvas_client=self.client)
            self.assertFalse((root/'unreviewed').exists())
            for i,(scopes,expected) in enumerate((((SYLLABUS_FILE_SCOPE,),False),(self.client.scopes,True))):
                client=CanvasPublicClient(self.client.origin,self.client.client_id,self.client.callback,scopes)
                release=build_source_release(root/f'release-{i}',root/f'config-{i}',ORIGIN,canvas_client=client,pdf_channel=True)
                self.assertEqual('imperium/canvas_file_download.py' in release['payload_sha256'],expected)
