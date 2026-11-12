"""Distinct transport and locked confirmation/cancellation contracts."""
import hashlib,io,json,threading,unittest
from unittest.mock import patch
from imperium.runtime import RuntimeFault
from tools.runtime_control import serve
from tools.owned_state import StateLease,inspect_state
from tools.state_preflight import _hold_maintenance_pair
from tools.state_quarantine_closed import maintain_quarantine_pair
from tests import test_state_maintenance as fixtures
from tests import test_native_memory_reopen as transport

def packet():return dict(transport.value(),profile='owned-state-maintenance-inspection-v1',phase='active')
def ack():return dict(profile='owned-state-maintenance-v1',inspection=packet(),acknowledge_quarantine=True,acknowledge_no_consent=True,acknowledge_child_unknown=True)
def frame(value=None):return b'@quaran '+json.dumps(dict(id=1,command='maintain',acknowledgement=ack() if value is None else value),ensure_ascii=False,separators=(',',':')).encode()+b'\n'

class Stub(transport.Stub):
    error=None
    def inspect_maintenance(self,cancel):self.calls.append('inspect');return packet()
    def maintain_existing(self,a,cancel):
        self.calls.append(a)
        if self.error:raise self.error
        return dict(journal_phase='quarantined',recovery_required=True,history_reconciled=False,consent_renewed=False,ready_to_start=False,child_absence_known=False)

class MaintenanceTransportTests(unittest.TestCase):
    def run_frame(self,raw,r=None):
        r=Stub() if r is None else r;sink=io.BytesIO();serve(r,io.BytesIO(raw),sink)
        return r,[json.loads(line) for line in sink.getvalue().splitlines()]
    def test_separate_profiles_and_exact_ack(self):
        r,out=self.run_frame(frame());self.assertEqual(r.calls,[ack()]);self.assertEqual(out[-1]['profile'],'owned-state-maintenance-response-v1');self.assertFalse(out[-1]['result']['child_absence_known'])
        r,out=self.run_frame(b'{"id":1,"command":"inspect-maintenance"}\n');self.assertEqual(r.calls,['inspect']);self.assertEqual(out[-1]['inspection'],packet());self.assertEqual(out[-1]['profile'],'owned-state-maintenance-inspection-response-v1')
    def test_bad_framing_closed_shapes_and_cross_profile_never_dispatch(self):
        bad=[]
        for k in ('acknowledge_quarantine','acknowledge_no_consent','acknowledge_child_unknown'):
            for value in (False,1,None):bad.append(frame(dict(ack(),**{k:value})))
        for altered in (dict(packet(),phase='clean'),dict(packet(),recovery_required=1),dict(packet(),extra=False),dict(packet(),state_id='not-uuid'),dict(packet(),inspection_sha256='x'*64)):
            bad.append(frame(dict(ack(),inspection=altered)))
        bad += [frame()[8:],frame().replace(b'@quaran ',b'@memory ',1),frame(transport.ack()),b'@quaran '+b'x'*8185,b'@quaran {"id":1,"id":2,"command":"maintain"}\n',b'@quaran {"id":NaN,"command":"maintain"}\n',b'@quaran \xff\n']
        for raw in bad:
            with self.subTest(raw=raw[:65]):r,out=self.run_frame(raw);self.assertEqual(r.calls,[]);self.assertEqual(len(out),1)
    def test_only_known_pretransition_fault_is_unavailable(self):
        for error,reason in ((RuntimeFault('owned-runtime-maintenance-unavailable'),'maintenance-unavailable'),(RuntimeFault('owned-runtime-busy'),'busy'),(RuntimeFault('owned-runtime-maintenance-outcome-unknown'),'maintenance-outcome-unknown'),(ValueError('owned-runtime-maintenance-unavailable'),'maintenance-outcome-unknown')):
            r=Stub();r.error=error;_,out=self.run_frame(frame(),r);self.assertFalse(out[-1]['ok']);self.assertIsNone(out[-1]['result']);self.assertEqual(out[-1]['reason'],reason)
    def test_stop_close_and_eof_cancel_pending_and_join(self):
        for ending in (b'',b'{"id":2,"command":"stop"}\n',b'{"id":2,"command":"close"}\n'):
            class Block(Stub):
                def maintain_existing(self,a,cancel):
                    self.calls.append(a)
                    if not cancel.wait(2):raise AssertionError('cancel missing')
                    raise RuntimeFault('owned-runtime-maintenance-unavailable')
            r,out=self.run_frame(frame()+ending,Block());byid={p['id']:p for p in out};self.assertEqual(r.calls,[ack()]);self.assertEqual(byid[1]['reason'],'maintenance-unavailable')
            if ending:self.assertLess([p['id'] for p in out].index(1),[p['id'] for p in out].index(2))

class LockedMaintenanceConfirmationTests(unittest.TestCase):
    def fixture(self):
        parent=fixtures.MaintenanceTests('runTest');self.addCleanup(parent.doCleanups);f=parent.fixture()
        for name,value in (('CATALOG_SHA',f.sha),('COMPONENT_INPUTS_SHA',f.inputs)):
            context=patch('tools.state_preflight.'+name,value);context.start();self.addCleanup(context.stop)
        return f
    def inspect(self,f):
        with StateLease(f.path,f.release) as lease:
            lease.adopt_for_maintenance(inspect_state(f.path,f.release))
            with _hold_maintenance_pair(lease,f.raw) as value:return {k:v for k,v in value.items() if k!='compatibility'}
    def maintain(self,f,offered,event):return maintain_quarantine_pair(f.path,f.release,inspect_state(f.path,f.release),f.raw,f.sha,f.inputs,human_confirmed=True,expected_inspection=offered,cancel_event=event)
    def test_unchanged_inspection_commits_and_old_confirmation_refuses(self):
        f=self.fixture();offered=self.inspect(f);before=hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest();self.maintain(f,offered,threading.Event());self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined');self.assertEqual(hashlib.sha256(f.b.provider_path.read_bytes()).hexdigest(),before);snapshot=f.snapshot()
        with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):self.maintain(f,offered,threading.Event())
        self.assertEqual(snapshot,f.snapshot())
    def test_surviving_broker_write_changes_fingerprint_without_marker_change(self):
        f=self.fixture();offered=self.inspect(f);ticket=inspect_state(f.path,f.release);f.b.prepare(dict(venue='new synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200);self.assertEqual(ticket,inspect_state(f.path,f.release));snapshot=f.snapshot()
        with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):self.maintain(f,offered,threading.Event())
        self.assertEqual(snapshot,f.snapshot())
    def test_cancel_at_entry_and_immediately_before_begin_preserves_all_bytes(self):
        f=self.fixture();offered=self.inspect(f);snapshot=f.snapshot();event=threading.Event();event.set()
        with self.assertRaises(RuntimeFault):self.maintain(f,offered,event)
        self.assertEqual(snapshot,f.snapshot());event.clear()
        from tools.state_quarantine_closed import _verify
        def cancel(*args,**kwargs):event.set();return _verify(*args,**kwargs)
        with patch('tools.state_quarantine_closed._verify',side_effect=cancel):
            with self.assertRaisesRegex(RuntimeFault,'^state-quarantine-unavailable$'):self.maintain(f,offered,event)
        self.assertEqual(snapshot,f.snapshot())
    def test_cancel_after_begin_does_not_abandon_commit(self):
        f=self.fixture();offered=self.inspect(f);event=threading.Event();original=StateLease.begin_maintenance
        def begin(lease):result=original(lease);event.set();return result
        with patch.object(StateLease,'begin_maintenance',new=begin):self.maintain(f,offered,event)
        self.assertEqual(inspect_state(f.path,f.release)['phase'],'quarantined');self.assertEqual(f.rows(f.b.task_path,"SELECT value FROM meta WHERE key='recovery_required'"),[('1',)])

class NativeMaintenanceDecoderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile,subprocess
        from pathlib import Path
        from tools.build_native_shell import ROOT
        temp=tempfile.TemporaryDirectory(prefix='imperium-maintenance-decoder-');cls.addClassCleanup(temp.cleanup);path=Path(temp.name);cls.driver=path/'probe';source=path/'probe.m'
        source.write_text('#define main imperium_app_main\n#include '+json.dumps(str(ROOT/'native_app/ImperiumShell.m'))+r'''
#undef main
@interface StatusProbe : NSObject
@property(copy) NSString *stringValue;
@end
@implementation StatusProbe
@end
@interface MaintenanceProbe : Shell
@end
@implementation MaintenanceProbe
- (void)confirmMaintenance:(NSDictionary *)value {self.lastMaintenanceInspection=value;}
@end
int main(int argc,const char **argv){@autoreleasepool{
 NSData *raw=[NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];NSDictionary *p=[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil];
 NSDictionary *setup=@{@"state":@"/synthetic/é/😀",@"record_sha256":@"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};
 if(argc>1 && !strcmp(argv[1],"inspection"))return validMaintenanceInspection(p,setup)?0:1;
 if(argc>1 && !strcmp(argv[1],"send")){NSDictionary *a=maintenanceAcknowledgement(p,setup);if(!a)return 1;Shell *s=[Shell new];NSPipe *pipe=[NSPipe pipe];s.input=pipe.fileHandleForWriting;[s sendMaintenance:a];[s.input closeFile];[[NSFileHandle fileHandleWithStandardOutput] writeData:[pipe.fileHandleForReading readDataToEndOfFile]];[pipe.fileHandleForReading closeFile];return s.failed?1:0;}
 if(argc>1 && !strcmp(argv[1],"result"))return validMaintenance(p)?0:1;
 MaintenanceProbe *shell=[MaintenanceProbe new];shell.setup=setup;shell.latest=1;shell.sequence=1;shell.maintenanceRequest=1;shell.awaiting=YES;shell.buffer=[NSMutableData data];shell.statusLabel=(NSTextField *)(id)[StatusProbe new];
 shell.latestCommand=[p[@"profile"] isEqual:@"owned-state-maintenance-inspection-response-v1"]?@"inspect-maintenance":@"maintain";
 NSString *mode=argc>1?[NSString stringWithUTF8String:argv[1]]:@"receive";
 if([mode isEqual:@"owner"])shell.hasStateOwner=YES;
 if([mode hasPrefix:@"stop"])[shell stop:nil];else if([mode hasPrefix:@"refresh"])[shell refresh:nil];else if([mode isEqual:@"close"]){shell.quitting=YES;[shell send:@"close"];}
 NSMutableData *line=[raw mutableCopy];[line appendBytes:"\n" length:1];if(![mode hasSuffix:@"-first"])[shell receive:line];if([mode isEqual:@"duplicate"])[shell receive:line];
 if([mode containsString:@"-status"]){
  NSDictionary *status=@{@"profile":@"owned-reviewed-runtime-v1",@"phase":@"stopped",@"url":NSNull.null,@"owned_handle":@NO,@"child_alive":@NO,@"exit_code":NSNull.null,@"closed":@NO,@"automatic_restart":@NO,@"browser_connection":@"not-observed",@"read_permission":@"not-observed"};
  for(int i=0;i<2;i++){
   if(i || [mode hasPrefix:@"keep"])[shell refresh:nil];
   NSData *json=[NSJSONSerialization dataWithJSONObject:@{@"id":@(shell.latest),@"ok":@YES,@"status":status,@"reason":NSNull.null} options:0 error:nil];
   NSMutableData *reply=[json mutableCopy];[reply appendBytes:"\n" length:1];[shell receive:reply];
  }
 }
 if([mode hasSuffix:@"-first"])[shell receive:line];
 if([mode hasSuffix:@"-resolve"]){
  shell.awaiting=NO;[shell sendMaintenance:@{}];
  NSMutableDictionary *current=[p mutableCopy];current[@"id"]=@(shell.latest);
  NSMutableData *reply=[[NSJSONSerialization dataWithJSONObject:current options:0 error:nil] mutableCopy];[reply appendBytes:"\n" length:1];[shell receive:reply];
 }
 if([mode hasSuffix:@"-step"]){
  NSString *command=[mode isEqual:@"refresh-clean-step"]?@"inspect":@"inspect-maintenance";
  BOOL action=[mode isEqual:@"refresh-action-unavailable-step"];
  if([mode isEqual:@"refresh-progress-step"])[shell startReviewed];
  else{
   if(action)[shell sendMaintenance:@{}];else[shell send:command];
   NSString *profile=action?@"owned-state-maintenance-response-v1":([command isEqual:@"inspect"]?@"owned-state-inspection-response-v1":@"owned-state-maintenance-inspection-response-v1");
   NSString *reason=action?@"maintenance-unavailable":([command isEqual:@"inspect"]?@"inspection-unavailable":@"maintenance-inspection-unavailable");
   NSString *key=action?@"result":@"inspection";
   NSData *json=[NSJSONSerialization dataWithJSONObject:@{@"profile":profile,@"id":@(shell.latest),@"ok":@NO,key:NSNull.null,@"reason":reason} options:0 error:nil];
   NSMutableData *reply=[json mutableCopy];[reply appendBytes:"\n" length:1];[shell receive:reply];
  }
 }
 [[NSFileHandle fileHandleWithStandardOutput] writeData:[NSJSONSerialization dataWithJSONObject:@{@"failed":@(shell.failed),@"owner":@(shell.hasStateOwner),@"awaiting":@(shell.awaiting),@"pending":@(shell.maintenanceRequest),@"inspection":@(shell.lastMaintenanceInspection!=nil),@"message":shell.statusLabel.stringValue?:@""} options:0 error:nil]];return 0;
}}
''')
        r=subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-DREVIEW_SHA="synthetic"','-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="synthetic"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',str(source),'-o',str(cls.driver)],capture_output=True)
        if r.returncode:raise AssertionError(r.stderr.decode())
    def run_packet(self,p,mode='result'):
        import subprocess
        r=subprocess.run([str(self.driver),mode],input=json.dumps(p,ensure_ascii=False).encode(),capture_output=True,timeout=3);self.assertEqual(r.stderr,b'');return r
    def test_closed_success_never_claims_clean_or_child_absence(self):
        r=dict(profile='owned-state-maintenance-response-v1',id=1,ok=True,result=Stub().maintain_existing(ack(),None),reason=None)
        self.assertEqual(self.run_packet(r).returncode,0)
        for altered in (dict(r['result'],child_absence_known=True),dict(r['result'],journal_phase='clean'),dict(r['result'],ready_to_start=True),dict(r['result'],recovery_required=1),dict(r['result'],extra=False)):
            self.assertEqual(self.run_packet(dict(r,result=altered)).returncode,1)
        for reason in ('busy','maintenance-unavailable','maintenance-outcome-unknown'):
            self.assertEqual(self.run_packet(dict(r,ok=False,result=None,reason=reason)).returncode,0)
    def test_inspection_cannot_substitute_clean_and_sender_is_separate_utf8(self):
        p=dict(profile='owned-state-maintenance-inspection-response-v1',id=1,ok=True,inspection=packet(),reason=None)
        self.assertEqual(self.run_packet(p,'inspection').returncode,0)
        for value in (dict(packet(),phase='clean'),dict(packet(),profile='owned-state-inspection-v1'),dict(packet(),state_path='/other'),dict(packet(),consent_renewed=True)):
            self.assertEqual(self.run_packet(dict(p,inspection=value),'inspection').returncode,1)
        raw=self.run_packet(packet(),'send');self.assertEqual(raw.returncode,0);self.assertTrue(raw.stdout.startswith(b'@quaran '));self.assertTrue(raw.stdout.endswith(b'\n'));self.assertLessEqual(len(raw.stdout),8192);self.assertEqual(json.loads(raw.stdout[8:]),json.loads(frame()[8:]))

    def test_current_reply_and_owner_lifecycle_fences(self):
        p=dict(profile='owned-state-maintenance-inspection-response-v1',id=1,ok=True,inspection=packet(),reason=None)
        good=json.loads(self.run_packet(p,'receive').stdout);self.assertFalse(good['failed']);self.assertTrue(good['inspection']);self.assertFalse(good['owner']);self.assertFalse(good['awaiting'])
        owner=json.loads(self.run_packet(p,'owner').stdout);self.assertTrue(owner['failed']);self.assertTrue(owner['owner']);self.assertFalse(owner['inspection'])
        for mode in ('stop','refresh','close','stop-status','refresh-status'):
            r=json.loads(self.run_packet(p,mode).stdout);self.assertFalse(r['inspection']);self.assertEqual(r['pending'],0);self.assertFalse(r['owner']);self.assertNotIn('Recovery action outcome unknown',r['message'])
        r=json.loads(self.run_packet(dict(p,id=2),'receive').stdout);self.assertTrue(r['failed']);self.assertFalse(r['inspection'])
    def test_superseded_maintenance_reports_unknown(self):
        p=dict(profile='owned-state-maintenance-response-v1',id=1,ok=True,result=Stub().maintain_existing(ack(),None),reason=None)
        for mode in ('stop','refresh','close','stop-status','refresh-status','stop-status-first','refresh-status-first'):
            with self.subTest(mode=mode):
                result=json.loads(self.run_packet(p,mode).stdout)
                self.assertFalse(result['failed']);self.assertFalse(result['owner'])
                self.assertIn('Recovery action outcome unknown',result['message'])
                self.assertIn('saved state may have changed',result['message'])
                self.assertIn('Review recovery again',result['message'])
        # A later exact current success resolves the notice; old success never does.
        result=json.loads(self.run_packet(p,'refresh-status-resolve').stdout)
        self.assertFalse(result['failed']);self.assertFalse(result['owner'])
        self.assertIn('Retained permissions disabled',result['message'])
        self.assertNotIn('Recovery action outcome unknown',result['message'])

    def test_action_result_survives_two_normal_status_replies(self):
        success=dict(profile='owned-state-maintenance-response-v1',id=1,ok=True,result=Stub().maintain_existing(ack(),None),reason=None)
        for value,text in ((success,'Retained permissions disabled'),(dict(success,ok=False,result=None,reason='maintenance-unavailable'),'Recovery action unavailable'),(dict(success,ok=False,result=None,reason='maintenance-outcome-unknown'),'Recovery action outcome unknown')):
            with self.subTest(text=text):
                result=json.loads(self.run_packet(value,'keep-status').stdout)
                self.assertFalse(result['failed']);self.assertFalse(result['owner'])
                self.assertIn(text,result['message'])

    def test_unknown_notice_survives_inspection_action_and_start_messages(self):
        p=dict(profile='owned-state-maintenance-response-v1',id=1,ok=True,result=Stub().maintain_existing(ack(),None),reason=None)
        for mode in ('refresh-clean-step','refresh-recovery-step','refresh-action-unavailable-step','refresh-progress-step'):
            with self.subTest(mode=mode):
                result=json.loads(self.run_packet(p,mode).stdout)
                self.assertFalse(result['failed']);self.assertFalse(result['owner'])
                self.assertIn('Recovery action outcome unknown',result['message'])
                self.assertIn('saved state may have changed',result['message'])

    def test_success_unknown_and_duplicate_never_adopt_state_owner(self):
        p=dict(profile='owned-state-maintenance-response-v1',id=1,ok=True,result=Stub().maintain_existing(ack(),None),reason=None)
        for value in (p,dict(p,ok=False,result=None,reason='maintenance-outcome-unknown')):
            r=json.loads(self.run_packet(value,'receive').stdout);self.assertFalse(r['failed']);self.assertFalse(r['owner']);self.assertFalse(r['awaiting']);self.assertEqual(r['pending'],0)
        r=json.loads(self.run_packet(p,'duplicate').stdout);self.assertTrue(r['failed']);self.assertFalse(r['owner'])

class OwnedMaintenanceRouteTests(unittest.TestCase):
    """Actual full source payload verifier and SQLite stores, no verifier doubles."""
    def setUp(self):
        import tempfile
        from pathlib import Path
        from imperium import source_release,native_setup
        from imperium.broker import Broker
        from tools.owned_runtime import OwnedRuntime
        temp=tempfile.TemporaryDirectory(prefix='imperium-visible-maintenance-');self.addCleanup(temp.cleanup)
        root=Path(temp.name).resolve();release=root/'release';self.state=root/'state'
        source_release.build_source_release(release,root/'config','https://utdallas.instructure.com',native_setup.new_public_key())
        from tests.retained_fixture import activate
        activate(self,root)
        self.digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        with StateLease(self.state,self.digest) as lease:
            lease.create();self.b=Broker(self.state,clock=lambda:100);self.b.grant('booking','booking-fixture')
            self.b.prepare(dict(venue='synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200)
            lease.mark_active()
        self.owner=OwnedRuntime(release,self.digest,self.state);self.addCleanup(self.owner.close)
    def acknowledgement(self,value):return dict(ack(),inspection=value)
    def snapshot(self):return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.state.iterdir() if p.is_file()}
    def recovery(self):
        import sqlite3
        db=sqlite3.connect(self.b.task_path)
        try:
            cursor=db.execute("SELECT value FROM meta WHERE key='recovery_required'")
            try:return cursor.fetchone()[0]=='1'
            finally:cursor.close()
        finally:db.close()
    def assert_unowned(self):
        self.assertIsNone(self.owner._child);self.assertIsNone(self.owner._lease);self.assertIsNone(self.owner._state_identity);self.assertFalse(self.owner._journal_active);self.assertFalse(self.owner.status()['owned_handle'])
    def test_real_payload_inspection_action_repeat_preserve_provider_never_spawn_or_clean(self):
        provider=self.b.provider_path.read_bytes()
        with patch('tools.owned_runtime.subprocess.Popen') as spawn,patch.object(StateLease,'mark_clean',side_effect=AssertionError('no fake reap')):
            for _ in range(2):
                value=self.owner.inspect_maintenance();self.assert_unowned()
                self.assertEqual(value['state_path'],str(self.state));self.assertFalse(value['consent_renewed'])
                result=self.owner.maintain_existing(self.acknowledgement(value));self.assert_unowned()
                self.assertEqual(result,Stub().maintain_existing(ack(),None));self.assertEqual(inspect_state(self.state,self.digest)['phase'],'quarantined')
                self.assertEqual(provider,self.b.provider_path.read_bytes())
            spawn.assert_not_called()
        self.assertEqual(self.recovery(),True)
    def test_stale_marker_and_same_marker_changed_file_refuse_without_mutation(self):
        value=self.owner.inspect_maintenance();ticket=inspect_state(self.state,self.digest)
        self.b.prepare(dict(venue='new synthetic',date='2030-06-12',time='18:00',timezone='America/Chicago',party_size=2),'booking',200)
        self.assertEqual(ticket,inspect_state(self.state,self.digest));snapshot=self.snapshot()
        with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-unavailable$'):self.owner.maintain_existing(self.acknowledgement(value))
        self.assertEqual(snapshot,self.snapshot());self.assert_unowned()
        current=self.owner.inspect_maintenance();self.owner.maintain_existing(self.acknowledgement(current));snapshot=self.snapshot()
        with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-unavailable$'):self.owner.maintain_existing(self.acknowledgement(current))
        self.assertEqual(snapshot,self.snapshot())
    def test_busy_state_broker_and_cancel_before_action_refuse_without_change(self):
        value=self.owner.inspect_maintenance();snapshot=self.snapshot()
        with self.b.ownership():
            with self.assertRaises(RuntimeFault):self.owner.inspect_maintenance()
            with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-unavailable$'):self.owner.maintain_existing(self.acknowledgement(value))
        ticket=inspect_state(self.state,self.digest)
        with StateLease(self.state,self.digest) as held:
            held.adopt_for_maintenance(ticket)
            with self.assertRaises(RuntimeFault):self.owner.inspect_maintenance()
        event=threading.Event();event.set()
        with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-unavailable$'):self.owner.maintain_existing(self.acknowledgement(value),event)
        self.assertEqual(snapshot,self.snapshot());self.assert_unowned()
    def test_stop_and_close_after_begin_wait_and_return_unknown_without_abandoning(self):
        import time
        for close in (False,True):
            if close and self.owner._closed:break
            value=self.owner.inspect_maintenance();entered=threading.Event();release=threading.Event();errors=[];original=StateLease.begin_maintenance
            def begin(lease):
                result=original(lease);entered.set()
                if not release.wait(3):raise AssertionError('fixture release missing')
                return result
            def action():
                try:self.owner.maintain_existing(self.acknowledgement(value))
                except Exception as e:errors.append(str(e))
            def stop():
                try:(self.owner.close if close else self.owner.stop)()
                except Exception as e:errors.append('stop:'+str(e))
            with patch.object(StateLease,'begin_maintenance',new=begin),patch('tools.owned_runtime.subprocess.Popen') as spawn:
                worker=threading.Thread(target=action);worker.start();self.assertTrue(entered.wait(2))
                stopper=threading.Thread(target=stop);stopper.start()
                try:
                    limit=time.monotonic()+2
                    while not self.owner._cancel.is_set() and time.monotonic()<limit:time.sleep(.005)
                    self.assertTrue(self.owner._cancel.is_set());self.assertTrue(stopper.is_alive())
                finally:release.set();worker.join(3);stopper.join(3)
                self.assertFalse(worker.is_alive());self.assertFalse(stopper.is_alive());spawn.assert_not_called()
            self.assertEqual(errors,['owned-runtime-maintenance-outcome-unknown']);self.assert_unowned()
            self.assertEqual(inspect_state(self.state,self.digest)['phase'],'quarantined');self.assertTrue(self.recovery())
    def test_postbegin_write_fault_is_unknown_and_retains_active_fence(self):
        value=self.owner.inspect_maintenance();before=self.b.provider_path.read_bytes()
        with patch('tools.state_quarantine_closed._require_write_policy',side_effect=ValueError('injected')):
            with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-outcome-unknown$'):self.owner.maintain_existing(self.acknowledgement(value))
        self.assertEqual(inspect_state(self.state,self.digest)['phase'],'active');self.assertEqual(before,self.b.provider_path.read_bytes());self.assert_unowned()
    def test_payload_tamper_refuses_before_state_access(self):
        target=self.owner.release/'payload/imperium/broker.py';target.write_bytes(target.read_bytes()+b'\n');snapshot=self.snapshot()
        with patch('tools.owned_state.inspect_state',side_effect=AssertionError('must not read state')) as inspect:
            with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-inspection-unavailable$'):self.owner.inspect_maintenance()
            inspect.assert_not_called()
        self.assertEqual(snapshot,self.snapshot());self.assert_unowned()
    def test_existing_owned_child_refuses_without_cleanup_or_replacing_handle(self):
        from tools.owned_runtime import OwnedRuntime
        fresh=self.state.parent/'fresh-child-state';owner=OwnedRuntime(self.owner.release,self.digest,fresh);self.addCleanup(owner.close)
        owner.start();child=owner._child;self.assertIsNotNone(child);self.assertIsNone(child.poll())
        with patch('tools.owned_state.inspect_state',side_effect=AssertionError('no state read')) as inspect:
            with self.assertRaises(RuntimeFault):owner.inspect_maintenance()
            value=dict(packet(),state_path=str(fresh),release_record_sha256=self.digest)
            with self.assertRaisesRegex(RuntimeFault,'^owned-runtime-maintenance-unavailable$'):owner.maintain_existing(self.acknowledgement(value))
            inspect.assert_not_called()
        self.assertIs(owner._child,child);self.assertIsNone(child.poll());owner.stop();self.assertIsNotNone(child.returncode)
    def test_stop_immediately_prebegin_cancels_without_any_mutation(self):
        import time
        from tools.state_quarantine_closed import _verify
        value=self.owner.inspect_maintenance();snapshot=self.snapshot();entered=threading.Event();release=threading.Event();errors=[]
        def verify(*args,**kwargs):
            result=_verify(*args,**kwargs);entered.set()
            if not release.wait(3):raise AssertionError('fixture release missing')
            return result
        def action():
            try:self.owner.maintain_existing(self.acknowledgement(value))
            except Exception as e:errors.append(str(e))
        with patch('tools.state_quarantine_closed._verify',side_effect=verify):
            worker=threading.Thread(target=action);worker.start();self.assertTrue(entered.wait(2));stopper=threading.Thread(target=self.owner.stop);stopper.start()
            try:
                limit=time.monotonic()+2
                while not self.owner._cancel.is_set() and time.monotonic()<limit:time.sleep(.005)
                self.assertTrue(self.owner._cancel.is_set());self.assertTrue(stopper.is_alive())
            finally:release.set();worker.join(3);stopper.join(3)
            self.assertFalse(worker.is_alive());self.assertFalse(stopper.is_alive())
        self.assertEqual(errors,['owned-runtime-maintenance-unavailable']);self.assertEqual(snapshot,self.snapshot());self.assert_unowned()
    def test_real_controller_eof_before_and_after_begin_cancels_and_joins(self):
        import os,time
        from tools.state_quarantine_closed import _verify
        for after in (False,True):
            # Each EOF permanently closes its owner; create a fresh one next iteration.
            if self.owner._closed:
                from tools.owned_runtime import OwnedRuntime
                self.owner=OwnedRuntime(self.owner.release,self.digest,self.state);self.addCleanup(self.owner.close)
            value=self.owner.inspect_maintenance();snapshot=self.snapshot();entered=threading.Event();release=threading.Event();sink=io.BytesIO();failures=[]
            original=StateLease.begin_maintenance if after else _verify
            def pause(*args,**kwargs):
                result=original(*args,**kwargs);entered.set()
                if not release.wait(3):raise AssertionError('fixture release missing')
                return result
            readfd,writefd=os.pipe();source=os.fdopen(readfd,'rb',buffering=0)
            def control():
                try:serve(self.owner,source,sink)
                except Exception as error:failures.append(str(error))
            target=patch.object(StateLease,'begin_maintenance',new=pause) if after else patch('tools.state_quarantine_closed._verify',side_effect=pause)
            with source,target:
                worker=threading.Thread(target=control);worker.start()
                os.write(writefd,frame(self.acknowledgement(value)));self.assertTrue(entered.wait(2));os.close(writefd)
                try:
                    limit=time.monotonic()+2
                    while not self.owner._cancel.is_set() and time.monotonic()<limit:time.sleep(.005)
                    self.assertTrue(self.owner._cancel.is_set());self.assertTrue(worker.is_alive())
                finally:release.set();worker.join(3)
                self.assertFalse(worker.is_alive())
            self.assertEqual(failures,[]);out=[json.loads(line) for line in sink.getvalue().splitlines()];result=next(p for p in out if p['id']==1)
            self.assertEqual(result['reason'],'maintenance-outcome-unknown' if after else 'maintenance-unavailable');self.assertIsNone(result['result']);self.assertTrue(self.owner._closed);self.assert_unowned()
            if after:self.assertEqual(inspect_state(self.state,self.digest)['phase'],'quarantined');self.assertTrue(self.recovery())
            else:self.assertEqual(snapshot,self.snapshot())
