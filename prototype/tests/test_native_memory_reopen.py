"""Separate memory transport/headless validators; actual GUI requires later review."""
import io,json,select,subprocess,tempfile,threading,unittest
from pathlib import Path
from tools.build_native_shell import ROOT
from tools.runtime_control import serve
from imperium.runtime import RuntimeFault

PATH='/synthetic/é/😀'
def value():return dict(profile='owned-state-inspection-v1',state_path=PATH,release_record_sha256='a'*64,state_id='11111111-1111-4111-8111-111111111111',revision_id='22222222-2222-4222-8222-222222222222',phase='clean',marker_sha256='b'*64,inspection_sha256='c'*64,recovery_required=False,ready_to_start=False,semantic_rows_validated=False,consent_renewed=False)
def ack():return dict(profile='owned-memory-state-adoption-v1',inspection=value(),acknowledge_memory_reopen=True,acknowledge_no_consent=True)
def status():return dict(profile='owned-reviewed-runtime-v1',phase='stopped',url=None,owned_handle=False,child_alive=False,exit_code=None,closed=False,automatic_restart=False,browser_connection='not-observed',read_permission='not-observed')
def frame(number,command='adopt-memory',a=None):return b'@memory '+json.dumps(dict(id=number,command=command,acknowledgement=ack() if a is None else a),ensure_ascii=False,separators=(',',':')).encode()+b'\n'

class NativeMemoryReopenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t=tempfile.TemporaryDirectory(prefix='imperium-reopen-validator-');cls.addClassCleanup(t.cleanup);p=Path(t.name);cls.driver=p/'probe'
        source=p/'probe.m';source.write_text('#define main imperium_app_main\n#include '+json.dumps(str(ROOT/'native_app/ImperiumShell.m'))+r'''
#undef main
int main(int argc,const char **argv){@autoreleasepool{
 NSData *raw=[NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];NSDictionary *packet=[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil];
 NSDictionary *setup=@{@"state":@"/synthetic/é/😀",@"record_sha256":@"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};NSString *mode=argc>1?[NSString stringWithUTF8String:argv[1]]:@"valid";
 if([mode isEqual:@"valid"])return validMemoryReopen(packet)?0:1;
 if([mode isEqual:@"big"]){NSMutableString *path=[NSMutableString stringWithString:@"/"];for(int i=0;i<4095;i++)[path appendFormat:@"%C",(unichar)34];NSMutableDictionary *v=[packet mutableCopy];v[@"state_path"]=path;packet=v;setup=@{@"state":path,@"record_sha256":setup[@"record_sha256"]};mode=@"send";}

 if([mode isEqual:@"ack"] || [mode isEqual:@"send"]){NSDictionary *ack=memoryAcknowledgement(packet,setup);if(!ack)return 1;
  if([mode isEqual:@"ack"]){[[NSFileHandle fileHandleWithStandardOutput] writeData:[NSJSONSerialization dataWithJSONObject:ack options:0 error:nil]];return 0;}
  Shell *shell=[Shell new];shell.sequence=0;shell.setup=setup;NSPipe *pipe=[NSPipe pipe];shell.input=pipe.fileHandleForWriting;[shell sendMemoryReopen:ack];[shell.input closeFile];[[NSFileHandle fileHandleWithStandardOutput] writeData:[pipe.fileHandleForReading readDataToEndOfFile]];[pipe.fileHandleForReading closeFile];return shell.failed?1:0;
 }
 Shell *shell=[Shell new];shell.setup=setup;shell.latest=1;shell.sequence=1;shell.reopenRequest=1;shell.latestCommand=@"adopt-memory";shell.awaiting=YES;shell.buffer=[NSMutableData data];
 if([mode isEqual:@"stop"])[shell stop:nil];else if([mode isEqual:@"close"])[shell applicationShouldTerminate:(NSApplication *)(id)shell];else if([mode isEqual:@"status"])[shell refresh:nil];
 NSMutableData *line=[raw mutableCopy];[line appendBytes:"\n" length:1];[shell receive:line];
 if([mode isEqual:@"duplicate"])[shell receive:line];
 if([mode isEqual:@"replace"]){NSMutableDictionary *other=[packet mutableCopy];[other removeObjectForKey:@"profile"];NSMutableData *next=[[NSJSONSerialization dataWithJSONObject:other options:0 error:nil] mutableCopy];[next appendBytes:"\n" length:1];[shell receive:next];}
 [[NSFileHandle fileHandleWithStandardOutput] writeData:[NSJSONSerialization dataWithJSONObject:@{@"failed":@(shell.failed),@"reviewed":@(shell.reviewed),@"latest":@(shell.latest),@"pending":@(shell.reopenRequest),@"awaiting":@(shell.awaiting),@"state_owner":@(shell.hasStateOwner)} options:0 error:nil]];return 0;
}}
''')
        r=subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-DREVIEW_SHA="synthetic"','-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="synthetic"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',str(source),'-o',str(cls.driver)],capture_output=True)
        if r.returncode:raise AssertionError(r.stderr.decode())
    def run_packet(self,p,mode='valid'):
        r=subprocess.run([str(self.driver),mode],input=json.dumps(p,ensure_ascii=False).encode(),capture_output=True,timeout=3);self.assertEqual(r.stderr,b'');self.assertIn(r.returncode,(0,1));return r
    def packet(self,ok=True,reason=None):return dict(profile='owned-memory-reopen-response-v1',id=1,ok=ok,status=status(),reason=reason)
    def test_closed_reopen_decoder_and_reason_correlation(self):
        for p in [self.packet(),self.packet(False,'busy'),self.packet(False,'memory-reopen-unavailable')]:self.assertEqual(self.run_packet(p).returncode,0)
        for p in [dict(self.packet(),extra=True),dict(self.packet(),id=0),dict(self.packet(),id=True),dict(self.packet(),id=1.0),dict(self.packet(),profile='unknown'),self.packet(True,'busy'),self.packet(False),self.packet(False,'cleanup-uncertain')]:
            with self.subTest(packet=p):self.assertEqual(self.run_packet(p).returncode,1)
    def test_ack_binds_exact_unicode_path_metadata_and_false_authority(self):
        r=self.run_packet(value(),'ack');self.assertEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout),ack())
        for field,new in [('state_path','/other'),('recovery_required',True),('ready_to_start',0),('semantic_rows_validated',True),('inspection_sha256','C'*64)]:
            v=value();v[field]=new
            with self.subTest(field=field):self.assertEqual(self.run_packet(v,'ack').returncode,1)
    def test_compiled_sender_separate_magic_utf8_frame(self):
        r=self.run_packet(value(),'send');self.assertEqual(r.returncode,0);self.assertTrue(r.stdout.startswith(b'@memory '));self.assertTrue(r.stdout.endswith(b'\n'));self.assertLessEqual(len(r.stdout),8192)
        self.assertEqual(json.loads(r.stdout[8:]),dict(id=1,command='adopt-memory',acknowledgement=ack()));self.assertIn('😀',r.stdout.decode())
        too_big=self.run_packet(value(),'big');self.assertEqual(too_big.returncode,1);self.assertEqual(too_big.stdout,b'')
    def test_current_reply_settles_but_duplicates_and_command_substitution_refuse(self):
        r=json.loads(self.run_packet(self.packet(),'receive').stdout);self.assertFalse(r['failed']);self.assertTrue(r['reviewed']);self.assertEqual(r['pending'],0);self.assertFalse(r['awaiting']);self.assertTrue(r['state_owner'])
        failed=json.loads(self.run_packet(self.packet(False,'busy'),'receive').stdout);self.assertFalse(failed['failed']);self.assertFalse(failed['reviewed']);self.assertFalse(failed['awaiting'])
        for mode in ['duplicate','replace']:self.assertTrue(json.loads(self.run_packet(self.packet(),mode).stdout)['failed'])
    def test_stop_close_status_drop_late_reopen_without_reviewed_continuity(self):
        for mode in ['stop','close','status']:
            r=json.loads(self.run_packet(self.packet(),mode).stdout);self.assertFalse(r['failed']);self.assertFalse(r['reviewed']);self.assertEqual(r['latest'],2);self.assertEqual(r['pending'],0)
            p=self.packet();p['id']=2;self.assertTrue(json.loads(self.run_packet(p,mode).stdout)['failed'])
    def test_empty_mode_profile_and_reason_cannot_impersonate_memory(self):
        for change in [dict(profile='owned-empty-reopen-response-v1'),dict(ok=False,reason='empty-reopen-unavailable')]:
            packet=dict(self.packet(),**change)
            self.assertEqual(self.run_packet(packet).returncode,1)
            self.assertTrue(json.loads(self.run_packet(packet,'receive').stdout)['failed'])
    def test_plain_status_cannot_impersonate_reopen_command(self):
        p=self.packet();del p['profile'];self.assertTrue(json.loads(self.run_packet(p,'receive').stdout)['failed'])

class Stub:
    def __init__(self):self.calls=[];self.closed=False
    def status(self):s=status();s['closed']=self.closed;return s
    def adopt_memory(self,a,cancel):self.calls.append(a)
    def start(self,cancel):raise AssertionError('no ordinary start')
    def stop(self):return self.status()
    def close(self):self.closed=True

class MemoryFramingTests(unittest.TestCase):
    def run_frame(self,raw):
        r=Stub();sink=io.BytesIO();serve(r,io.BytesIO(raw),sink);return r,[json.loads(line) for line in sink.getvalue().splitlines()]
    def test_valid_extended_request_preserves_exact_tuple(self):
        r,out=self.run_frame(frame(1));self.assertEqual(r.calls,[ack()]);self.assertEqual(out[-1]['profile'],'owned-memory-reopen-response-v1');self.assertIs(out[-1]['ok'],True);self.assertTrue(r.closed)
    def test_legacy_bound_and_extended_closed_shape_reject_without_call(self):
        bad=ack();bad['inspection']=dict(value(),extra='canary')
        for raw in [b'x'*257,frame(1)[8:],frame(1,'status'),frame(True),frame(1,'adopt-memory',bad),b'@memory '+b'x'*8185,b'@wrong  '+b'{}\n',b'@memory {"id":1,"id":2,"command":"adopt-memory"}\n',b'@memory \xff\n']:
            with self.subTest(raw=raw[:50]):r,out=self.run_frame(raw);self.assertEqual(r.calls,[]);self.assertEqual(len(out),1);self.assertTrue(r.closed)
    def test_cross_prefix_ack_and_legacy_memory_commands_refuse(self):
        wrong=ack();wrong['profile']='owned-empty-state-adoption-v1'
        for raw in [frame(1).replace(b'@memory ',b'@reopen ',1),frame(1,a=wrong),b'{"id":1,"command":"adopt-memory"}\n']:
            runtime,out=self.run_frame(raw);self.assertEqual(runtime.calls,[]);self.assertEqual(len(out),1)
    def test_busy_status_and_stop_join_cancelled_adoption(self):
        class Blocking(Stub):
            def adopt_memory(self,a,cancel):
                self.calls.append(a)
                if not cancel.wait(2):raise AssertionError('fixture cancellation timeout')
                raise RuntimeFault('cancelled')
        runtime=Blocking();sink=io.BytesIO();source=io.BytesIO(frame(1)+b'{"id":2,"command":"status"}\n'+frame(3)+b'{"id":4,"command":"stop"}\n{"id":5,"command":"close"}\n')
        serve(runtime,source,sink);out=[json.loads(line) for line in sink.getvalue().splitlines()];byid={p['id']:p for p in out}
        self.assertEqual(len(runtime.calls),1);self.assertEqual(byid[3]['reason'],'busy');self.assertEqual(byid[1]['reason'],'memory-reopen-unavailable');self.assertIs(byid[4]['ok'],True);self.assertTrue(byid[5]['status']['closed'])
        self.assertLess([p['id'] for p in out].index(1),[p['id'] for p in out].index(4))

class MemoryBootstrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from imperium import native_setup
        cls.public=native_setup.new_public_key()
    def test_real_compiled_bootstrap_unicode_ack_start_stop_and_eof_cleanup(self):
        import hashlib
        from urllib.request import urlopen
        from imperium import source_release
        from imperium.broker import Broker
        from tests.retained_fixture import build_fixture_app, fixture_source_pins
        from tools.owned_state import StateLease,inspect_state
        for stop in (False,True):
            with self.subTest(stop=stop),tempfile.TemporaryDirectory(prefix='imperium-reopen-pipe-') as name:
                root=Path(name).resolve();release=root/'release';state=root/'é-😀';config=root/'config'
                source_pins=fixture_source_pins()
                source_release.build_source_release(release,config,'https://utdallas.instructure.com',self.public)
                digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
                record=build_fixture_app(root/'Reopen.app',release,digest,state,source_pins)
                lease=StateLease(state,digest);lease.create();broker=Broker(state)
                from imperium.local_user_memory import LocalUserMemory
                broker.set_chat_appearance('light')
                LocalUserMemory(broker).save('goal','SYNTHETIC_NATIVE_RETAINED_NOTE')
                lease.close()
                resources=root/'Reopen.app/Contents/Resources'
                process=subprocess.Popen(['/usr/bin/python3','-I','-S','-B',str(resources/'bootstrap.py'),record['review_sha256'],record['completion_sha256']],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={},cwd='/')
                def read():
                    self.assertTrue(select.select([process.stdout],[],[],8)[0]);raw=process.stdout.readline(8193);self.assertLessEqual(len(raw),8192);return json.loads(raw)
                def send(raw):process.stdin.write(raw);process.stdin.flush()
                try:
                    self.assertEqual(read()['status']['phase'],'stopped')
                    send(b'{"id":1,"command":"inspect"}\n');inspection=read();self.assertIs(inspection['ok'],True);self.assertEqual(inspection['inspection']['state_path'],str(state))
                    a=dict(ack(),inspection=inspection['inspection']);raw=frame(2,a=a);self.assertGreater(len(raw),256);send(raw)
                    reply=read();self.assertEqual(set(reply),{'profile','id','ok','status','reason'});self.assertEqual(reply['profile'],'owned-memory-reopen-response-v1');self.assertIs(reply['ok'],True);self.assertEqual(reply['status']['phase'],'running-reported');self.assertTrue(reply['status']['owned_handle'])
                    with urlopen(reply['status']['url'], timeout=5) as page:
                        self.assertIn(b'data-chat-theme="light"', page.read())
                    if stop:
                        send(b'{"id":3,"command":"stop"}\n');reply=read();self.assertEqual(reply['id'],3);self.assertEqual(reply['status']['phase'],'stopped');self.assertFalse(reply['status']['owned_handle'])
                    process.stdin.close();process.wait(timeout=10);self.assertEqual(process.returncode,0);self.assertEqual(process.stdout.read(),b'');self.assertEqual(process.stderr.read(),b'')
                    self.assertEqual(inspect_state(state,digest)['phase'],'clean');self.assertFalse((config/'connection.json').exists())
                    import sqlite3
                    db=sqlite3.connect('file:'+str(state/'tasks.sqlite3')+'?mode=ro&immutable=1',uri=True)
                    try:self.assertEqual(db.execute('SELECT text FROM local_user_statements').fetchall(),[('SYNTHETIC_NATIVE_RETAINED_NOTE',)])
                    finally:db.close()
                finally:
                    if not process.stdin.closed:process.stdin.close()
                    if process.poll() is None:process.wait(timeout=10)
                    for stream in (process.stdin,process.stdout,process.stderr):stream.close()

if __name__=='__main__':unittest.main()
