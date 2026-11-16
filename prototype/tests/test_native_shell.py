"""Uninstalled shell, inherited pipes, disposable runtimes and native packet validator."""
from contextlib import closing
import hashlib,io,json,os,select,subprocess,tempfile,threading,time,unittest
from unittest.mock import patch
from tools.runtime_control import serve
from tools.owned_runtime import OwnedRuntime
from pathlib import Path
from tools.build_native_shell import build,ROOT
from tests import test_owned_runtime as owned_tests
from tests import test_native_build as build_tests

class NativeShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        owned_tests.RuntimeTests.setUpClass()
        cls.temp=tempfile.TemporaryDirectory(prefix='imperium-native-shell-tests-');cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name).resolve();case=owned_tests.RuntimeTests();case.setUp()
        try:
            digest=case.build()
            cls.release=cls.root/'release'
            from imperium.source_release import build_source_release
            build_source_release(cls.release,cls.root/'config','https://utdallas.instructure.com',case.public)
            cls.digest=hashlib.sha256((cls.release/'release.json').read_bytes()).hexdigest()
        finally:case.doCleanups()
        cls.app=cls.root/'Preview.app';cls.state=cls.root/'state'
        cls.record=build(cls.app,cls.release,cls.digest,cls.state,build_tests.pins())
        cls.resources=cls.app/'Contents/Resources'
        cls.driver=cls.root/'validator'
        source=cls.root/'validator.m';source.write_text('#define main imperium_app_main\n#include '+json.dumps(str(ROOT/'native_app/ImperiumShell.m'))+'\n#undef main\n@interface FakeView:NSObject @property id navigationDelegate; @property id UIDelegate; @property BOOL stopped,removed,hidden; @end\n@implementation FakeView -(void)stopLoading{self.stopped=YES;} -(void)removeFromSuperview{self.removed=YES;} @end\nint main(int argc,const char **argv){@autoreleasepool{NSData *raw=[NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];if(argc==7)return completeBuild([NSString stringWithUTF8String:argv[1]])?0:1;if(argc==6){Shell *shell=[Shell new];shell.latest=1;shell.quitting=YES;shell.buffer=[NSMutableData data];[shell receive:raw];return shell.failed && !shell.quitting && !shell.approvedQuit?0:1;}if(argc==5){Shell *shell=[Shell new];FakeView *view=[FakeView new];view.navigationDelegate=[NSObject new];view.UIDelegate=[NSObject new];shell.chat=(WKWebView *)view;[shell stop:nil];return !shell.chat && !view.navigationDelegate && !view.UIDelegate && view.stopped && view.removed?0:1;}if(argc==3){Shell *shell=[Shell new];shell.quitting=YES;[shell unavailable];return shell.failed && !shell.quitting?0:1;}if(argc==2 && strcmp(argv[1],"gmail-thread-result")==0){id result=[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil];return gmailThreadReadResult(result)?0:1;}if(argc==2){Shell *shell=[Shell new];shell.latest=2;shell.buffer=[NSMutableData data];[shell receive:raw];return shell.failed?1:0;}id packet=[NSJSONSerialization JSONObjectWithData:raw options:NSJSONReadingFragmentsAllowed error:nil];if(argc==4)return validSetup(packet)?0:1;return validPacket(packet)?0:1;}}\n')
        subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Werror','-DREVIEW_SHA="synthetic"','-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="'+cls.record['completion_sha256']+'"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',str(source),'-o',str(cls.driver)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    def controller(self):
        p=subprocess.Popen(['/usr/bin/python3','-I','-S','-B',str(self.resources/'bootstrap.py'),self.record['review_sha256'],self.record['completion_sha256']],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={},cwd='/')
        self.addCleanup(self.cleanup,p);return p
    def cleanup(self,p):
        if p.poll() is None:
            p.stdin.close()
            try:p.wait(timeout=8)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=2)
        for stream in [p.stdin,p.stdout,p.stderr]:
            if not stream.closed:stream.close()
    def read(self,p):
        self.assertTrue(select.select([p.stdout],[],[],8)[0]);line=p.stdout.readline(8193)
        self.assertLessEqual(len(line),8192);return json.loads(line)
    def send(self,p,number,command):p.stdin.write(json.dumps(dict(id=number,command=command)).encode()+b'\n');p.stdin.flush()
    def native(self,packet):
        result=subprocess.run([str(self.driver)],input=json.dumps(packet).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertIn(result.returncode,[0,1]);return result.returncode==0
    def test_inert_bundle_bytes_and_real_controller_start_stop_eof(self):
        self.assertFalse(self.state.exists());self.assertFalse((self.root/'config').exists())
        for name,digest in self.record['files_sha256'].items():self.assertEqual(hashlib.sha256((self.app/name).read_bytes()).hexdigest(),digest)
        p=self.controller();ready=self.read(p);self.assertEqual(ready['id'],0);self.assertEqual(ready['status']['phase'],'stopped');self.assertTrue(self.native(ready));self.assertFalse(self.state.exists())
        self.send(p,1,'start');running=self.read(p);self.assertTrue(running['ok']);self.assertTrue(self.native(running));self.assertEqual(running['status']['phase'],'running-reported')
        self.send(p,2,'stop');stopped=self.read(p);self.assertTrue(stopped['ok']);self.assertFalse(stopped['status']['owned_handle'])
        marker=self.state/'note';marker.write_text('synthetic retained state')
        self.send(p,3,'start');self.assertEqual(self.read(p)['status']['phase'],'running-reported')
        p.stdin.close();p.wait(timeout=8);self.assertEqual(p.returncode,0);self.assertEqual(marker.read_text(),'synthetic retained state');self.assertFalse((self.root/'config/connection.json').exists())
    def test_native_validator_rejects_poison_before_prose_or_url(self):
        status=dict(profile='owned-reviewed-runtime-v1',phase='running-reported',url='http://127.0.0.1:12345/',owned_handle=True,child_alive=True,exit_code=None,closed=False,automatic_restart=False,browser_connection='not-observed',read_permission='not-observed')
        packet=dict(id=1,ok=True,status=status,reason=None);self.assertTrue(self.native(packet))
        for key,value in [('url','https://example.com/'),('url','http://127.0.0.1:00080/'),('url','http://127.0.0.1:65536/'),('url',None),('child_alive',1),('owned_handle',False),('exit_code',0),('closed',True),('automatic_restart',True),('browser_connection','connected'),('phase','healthy')]:
            with self.subTest(key=key,value=value):self.assertFalse(self.native(dict(packet,status=dict(status,**{key:value}))))
        for key,value in [('id',True),('id',1.5),('id',-1),('id',2147483648),('ok',1),('reason','PRIVATE_CANARY'),('extra',True)]:
            with self.subTest(key=key,value=value):self.assertFalse(self.native(dict(packet,**{key:value})))
        self.assertFalse(self.native(['wrong-type']))
    def test_native_gmail_source_receipt_requires_selected_sent_header(self):
        def valid(value):
            result = subprocess.run([str(self.driver), 'gmail-thread-result'],
                                    input=json.dumps(value).encode(), capture_output=True, timeout=3)
            self.assertIn(result.returncode, (0, 1), result.stderr)
            return result.returncode == 0

        selected = dict(message_id='selected', internal_date='2030-01-01T12:00:00+00:00',
                        from_header=None, subject_header='Synthetic Sent message', mailbox_state='sent')
        other = dict(selected, message_id='other', mailbox_state='inbox')
        thread = dict(profile='gmail-thread-header-preview-v1', generation=1, selected_message_id='selected',
                      scope='selected-thread-headers', rows=[selected, other])
        self.assertTrue(valid(thread))
        self.assertTrue(valid(dict(thread, followup_source_receipt='a' * 32)))
        for receipt in (None, 'a' * 31, 'z' * 32):
            with self.subTest(receipt=receipt):
                self.assertFalse(valid(dict(thread, followup_source_receipt=receipt)))
        for state in ('sent-and-inbox', 'inbox', 'other'):
            with self.subTest(state=state):
                self.assertFalse(valid(dict(thread, followup_source_receipt='a' * 32,
                                            rows=[dict(selected, mailbox_state=state), other])))
        self.assertFalse(valid(dict(thread, followup_source_receipt='a' * 32, selected_message_id='other')))

    def test_native_setup_review_uses_only_closed_literal_paths_and_hash(self):
        config=json.loads((self.resources/'review.json').read_text())
        def valid(value):
            result=subprocess.run([str(self.driver),'setup','review','test'],input=json.dumps(value).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
            self.assertIn(result.returncode,[0,1]);return result.returncode==0
        self.assertTrue(valid(config))
        for key,value in [('release','relative'),('state','/line\nbreak'),('state',config['release']),('state',None),('record_sha256','0'*63),('controller_sha256',{}),('extra',True)]:
            with self.subTest(key=key,value=value):self.assertFalse(valid(dict(config,**{key:value})))

    def test_native_stop_drops_owned_view_before_controller_reply(self):
        result=subprocess.run([str(self.driver),'drop','owned','view','now'],input=b'',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_completion_gate_requires_exact_regular_private_marker(self):
        marker=self.resources/'complete.json';raw=marker.read_bytes()
        def check():
            result=subprocess.run([str(self.driver),str(self.resources),'gate','before','controller','launch','now'],input=b'',capture_output=True,timeout=3)
            return result.returncode
        try:
            self.assertEqual(check(),0)
            marker.unlink();self.assertEqual(check(),1)
            os.mkfifo(str(marker),0o600);self.assertEqual(check(),1);marker.unlink()
            marker.symlink_to(self.resources/'review.json');self.assertEqual(check(),1);marker.unlink()
            marker.write_bytes(raw+b' ');marker.chmod(0o600);self.assertEqual(check(),1)
            marker.write_bytes(raw);marker.chmod(0o644);self.assertEqual(check(),1)
        finally:
            marker.unlink(missing_ok=True);marker.write_bytes(raw);marker.chmod(0o600)

    def test_native_failed_close_cancels_pending_quit_without_claiming_cleanup(self):
        status=dict(profile='owned-reviewed-runtime-v1',phase='cleanup-uncertain',url=None,owned_handle=True,child_alive=True,exit_code=None,closed=True,automatic_restart=False,browser_connection='not-observed',read_permission='not-observed')
        packet=dict(id=1,ok=False,status=status,reason='cleanup-uncertain')
        self.assertTrue(self.native(packet))
        result=subprocess.run([str(self.driver),'close','cleanup','unknown','controller','alive'],input=json.dumps(packet).encode()+b'\n',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_native_late_invalid_status_cannot_replace_stop_owner(self):
        result=subprocess.run([str(self.driver),'quit','failed'],input=b'',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertEqual(result.returncode,0)
        for number,code in [(1,0),(2,1),(3,1),(True,1),(-1,1)]:
            raw=json.dumps(dict(id=number,ok=True,status={'phase':'malformed'},reason=None)).encode()+b'\n'
            result=subprocess.run([str(self.driver),'dispatch'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
            self.assertEqual(result.returncode,code)

    def test_protocol_extra_duplicate_overlong_and_replay_close_without_start(self):
        for raw in [b'{"id":1,"id":2,"command":"start"}\n',b'{"id":1,"command":"start","path":"PRIVATE_CANARY"}\n',b'x'*257,b'{"id":true,"command":"start"}\n']:
            p=self.controller();self.read(p);p.stdin.write(raw);p.stdin.flush();p.wait(timeout=3);self.assertEqual(p.returncode,0);self.assertEqual(p.stdout.read(),b'');self.assertEqual(p.stderr.read(),b'')
        p=self.controller();self.read(p);self.send(p,1,'status');self.read(p);self.send(p,1,'start');p.wait(timeout=3);self.assertEqual(p.returncode,0)
    def test_controller_payload_change_refuses_before_import_and_ready(self):
        path=self.resources/'controller/tools/runtime_control.py';raw=path.read_bytes()
        try:
            path.write_bytes(raw+b'\nraise Exception("PRIVATE_CANARY")\n')
            p=self.controller();p.wait(timeout=3);self.assertEqual(p.returncode,1);self.assertEqual(p.stdout.read(),b'');self.assertEqual(p.stderr.read(),b'')
        finally:path.write_bytes(raw)
    def test_stop_before_worker_entry_cannot_start_after_stop_ack(self):
        state=self.root/'race-state';runtime=OwnedRuntime(self.release,self.digest,state)
        entered=threading.Event();release=threading.Event();stopped=threading.Event();errors=[]
        original_start,original_stop=runtime.start,runtime.stop
        def delayed(*args):
            entered.set()
            if not release.wait(4):raise AssertionError('fixture release timeout')
            return original_start(*args)
        def stop():
            result=original_stop();stopped.set();return result
        sink=io.BytesIO();source=io.BytesIO(b'{"id":1,"command":"start"}\n{"id":2,"command":"stop"}\n{"id":3,"command":"close"}\n')
        def run():
            try:serve(runtime,source,sink)
            except BaseException as error:errors.append(type(error).__name__)
        with patch.object(runtime,'start',side_effect=delayed),patch.object(runtime,'stop',side_effect=stop):
            worker=threading.Thread(target=run);worker.start()
            try:self.assertTrue(entered.wait(3));self.assertTrue(stopped.wait(3))
            finally:release.set();worker.join(8)
        self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
        packets=[json.loads(line) for line in sink.getvalue().splitlines()];reply=next(p for p in packets if p['id']==2)
        self.assertFalse(reply['status']['child_alive']);self.assertFalse(reply['status']['owned_handle']);self.assertFalse(state.exists())
        self.assertTrue(runtime.status()['closed'])

    def test_existing_state_refuses_new_app_owner_without_adoption(self):
        existing=self.root/'unrelated-state';existing.mkdir(mode=0o700);(existing/'preserve').write_text('synthetic')
        with self.assertRaises(ValueError):build(self.root/'Other.app',self.release,self.digest,existing,build_tests.pins())
        self.assertEqual((existing/'preserve').read_text(),'synthetic')
        alias=self.root/'Alias.app'
        with self.assertRaises(ValueError):build(alias,self.release,self.digest,alias,build_tests.pins())
        self.assertFalse(alias.exists())

if __name__=='__main__':unittest.main()
