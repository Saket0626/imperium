"""Compiled native decoder/display formatting and obsolete-response fences; no GUI launch."""
import json,subprocess,tempfile,unittest
from pathlib import Path
from tools.build_native_shell import ROOT


class NativeInspectionUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='imperium-native-inspection-validator-');cls.addClassCleanup(cls.temp.cleanup)
        root=Path(cls.temp.name);cls.driver=root/'validator'
        source=root/'probe.m'
        source.write_text('#define main imperium_app_main\n#include '+json.dumps(str(ROOT/'native_app/ImperiumShell.m'))+r'''
#undef main
@interface ProbeShell : Shell
@property BOOL shown;
@end
@implementation ProbeShell
- (void)showInspection:(NSDictionary *)value {self.shown=YES;}
@end
int main(int argc,const char **argv){@autoreleasepool{
 NSData *raw=[NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
 NSDictionary *packet=[NSJSONSerialization JSONObjectWithData:raw options:NSJSONReadingFragmentsAllowed error:nil];
 NSDictionary *setup=@{@"state":@"/synthetic/state",@"record_sha256":@"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};
 NSString *mode=argc>1?[NSString stringWithUTF8String:argv[1]]:@"valid";
 if([mode isEqual:@"planning-ack"])return reviewedPlanningAcknowledgement(packet[@"inspection"],setup)?0:1;
 if([mode isEqual:@"planning-valid"])return validReviewedPlanningInspection(packet,setup)?0:1;
 if([mode isEqual:@"valid"])return validInspection(packet,setup)?0:1;
 if([mode isEqual:@"description"]){if(!validInspection(packet,setup) && !validReviewedPlanningInspection(packet,setup))return 1;NSData *text=[inspectionDescription(packet[@"inspection"]) dataUsingEncoding:NSUTF8StringEncoding];[[NSFileHandle fileHandleWithStandardOutput] writeData:text];return 0;}
 ProbeShell *shell=[ProbeShell new];shell.setup=setup;shell.latest=1;shell.sequence=1;shell.inspectionRequest=1;shell.latestCommand=@"inspect";shell.awaiting=YES;shell.buffer=[NSMutableData data];
 if([mode isEqual:@"planning-receive"])shell.latestCommand=@"inspect-reviewed-planning";
 if([mode isEqual:@"initial"]){shell.latest=0;shell.sequence=0;shell.inspectionRequest=0;shell.latestCommand=@"status";}
 else if([mode isEqual:@"stop"])[shell stop:nil];
 else if([mode isEqual:@"close"])[shell applicationShouldTerminate:(NSApplication *)(id)shell];
 else if([mode isEqual:@"status"])[shell refresh:nil];
 NSMutableData *line=[raw mutableCopy];[line appendBytes:"\n" length:1];[shell receive:line];
 if([mode isEqual:@"replace"]){NSDictionary *status=@{@"profile":@"owned-reviewed-runtime-v1",@"phase":@"stopped",@"url":NSNull.null,@"owned_handle":@NO,@"child_alive":@NO,@"exit_code":NSNull.null,@"closed":@NO,@"automatic_restart":@NO,@"browser_connection":@"not-observed",@"read_permission":@"not-observed"};NSMutableData *other=[[NSJSONSerialization dataWithJSONObject:@{@"id":@1,@"ok":@YES,@"status":status,@"reason":NSNull.null} options:0 error:nil] mutableCopy];[other appendBytes:"\n" length:1];[shell receive:other];}

 NSData *output=[NSJSONSerialization dataWithJSONObject:@{@"failed":@(shell.failed),@"shown":@(shell.shown),@"adoptionTicket":@(shell.lastInspection!=nil),@"awaiting":@(shell.awaiting),@"request":@(shell.inspectionRequest),@"latest":@(shell.latest)} options:0 error:nil];[[NSFileHandle fileHandleWithStandardOutput] writeData:output];return 0;
}}
''')
        compiled=subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-DREVIEW_SHA="synthetic"','-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="synthetic"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',str(source),'-o',str(cls.driver)],check=False,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if compiled.returncode:raise AssertionError(compiled.stderr.decode())
    def packet(self):
        value=dict(profile='owned-state-inspection-v1',state_path='/synthetic/state',release_record_sha256='a'*64,state_id='11111111-1111-4111-8111-111111111111',revision_id='22222222-2222-4222-8222-222222222222',phase='clean',marker_sha256='b'*64,inspection_sha256='c'*64,recovery_required=True,ready_to_start=False,semantic_rows_validated=False,consent_renewed=False)
        return dict(profile='owned-state-inspection-response-v1',id=1,ok=True,inspection=value,reason=None)
    def run_packet(self,packet,mode='valid'):
        p=subprocess.run([str(self.driver),mode],input=json.dumps(packet).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertEqual(p.stderr,b'');self.assertIn(p.returncode,[0,1]);return p
    def test_closed_success_and_failure_profiles(self):
        self.assertEqual(self.run_packet(self.packet()).returncode,0)
        for reason in ['busy','inspection-unavailable']:
            p=self.packet();p.update(ok=False,inspection=None,reason=reason)
            self.assertEqual(self.run_packet(p).returncode,0)
        for p in [dict(self.packet(),extra=True),dict(self.packet(),ok=False),dict(self.packet(),id=True),dict(self.packet(),id=0),dict(self.packet(),id=2147483648),dict(self.packet(),reason='busy'),dict(self.packet(),profile='unknown')]:
            with self.subTest(packet=p):self.assertEqual(self.run_packet(p).returncode,1)
    def test_closed_inner_fields_fixed_config_and_false_authority(self):
        for key,value in [('state_path','/different/state'),('release_record_sha256','d'*64),('state_id','11111111-1111-4111-8111-11111111111X'),('revision_id','bad'),('phase','active'),('marker_sha256','B'*64),('inspection_sha256',None),('recovery_required',1),('ready_to_start',True),('semantic_rows_validated',True),('consent_renewed',0),('extra','PRIVATE_CANARY')]:
            p=self.packet();p['inspection'][key]=value
            with self.subTest(key=key):self.assertEqual(self.run_packet(p).returncode,1)
    def test_current_success_settles_and_exact_metadata_text(self):
        p=self.packet();result=json.loads(self.run_packet(p,'receive').stdout)
        self.assertFalse(result['failed']);self.assertTrue(result['shown']);self.assertFalse(result['awaiting']);self.assertEqual(result['request'],0)
        text=self.run_packet(p,'description').stdout.decode()
        for key in ['state_path','release_record_sha256','state_id','revision_id','marker_sha256','inspection_sha256']:self.assertIn(p['inspection'][key],text)
        self.assertIn('Recovery required: Yes',text);self.assertIn('permits no start or adoption',text)
    def test_stop_close_status_drop_obsolete_inspection_without_display(self):
        for mode in ['stop','close','status']:
            result=json.loads(self.run_packet(self.packet(),mode).stdout)
            with self.subTest(mode=mode):
                self.assertFalse(result['failed']);self.assertFalse(result['shown']);self.assertEqual(result['latest'],2);self.assertEqual(result['request'],0)
    def test_current_inspection_cannot_impersonate_another_command(self):
        p=self.packet();p['id']=2
        for mode in ['stop','close','status']:
            with self.subTest(mode=mode):self.assertTrue(json.loads(self.run_packet(p,mode).stdout)['failed'])
        status=dict(id=1,ok=True,status={},reason=None)
        self.assertTrue(json.loads(self.run_packet(status,'receive').stdout)['failed'])

    def test_initial_zero_id_status_is_not_an_inspection_reply(self):
        status=dict(profile='owned-reviewed-runtime-v1',phase='stopped',url=None,owned_handle=False,child_alive=False,exit_code=None,closed=False,automatic_restart=False,browser_connection='not-observed',read_permission='not-observed')
        result=json.loads(self.run_packet(dict(id=0,ok=True,status=status,reason=None),'initial').stdout)
        self.assertFalse(result['failed']);self.assertFalse(result['shown']);self.assertEqual(result['request'],0)

    def test_status_cannot_replace_already_settled_inspection_command(self):
        result=json.loads(self.run_packet(self.packet(),'replace').stdout)
        self.assertTrue(result['shown']);self.assertTrue(result['failed'])

    def planning_packet(self):
        packet = self.packet()
        packet['profile'] = 'owned-reviewed-planning-inspection-response-v1'
        packet['inspection'].update(profile='owned-reviewed-planning-inspection-v1', recovery_required=False,
            reviewed_planning_policy=dict(profile='imperium-reviewed-planning-retained-policy-v1',
                reviewed_count=2, selected_source_count=2, preference_count=0, decision_count=1,
                resolution_count=0, reminder_count=1, consent_renewed=False, ready_to_start=False))
        return packet

    def test_reviewed_planning_display_stores_inspection_for_separate_confirmation(self):
        packet = self.planning_packet()
        result = json.loads(self.run_packet(packet, 'planning-receive').stdout)
        self.assertTrue(result['shown'])
        self.assertFalse(result['failed'])
        self.assertTrue(result['adoptionTicket'])
        self.assertEqual(self.run_packet(packet, 'planning-ack').returncode, 0)
        text = self.run_packet(packet, 'description').stdout.decode()
        self.assertIn('Reviews: 2\nSelected sources: 2\nDecisions: 1\nResponse resolutions: 0\nReminders: 1', text)
        self.assertIn('permits no start or adoption', text)
        self.assertTrue(json.loads(self.run_packet(packet, 'receive').stdout)['failed'])
        self.assertTrue(json.loads(self.run_packet(self.packet(), 'planning-receive').stdout)['failed'])

    def test_reviewed_planning_rejects_authority_and_invalid_counts(self):
        for field, value in (('consent_renewed', True), ('ready_to_start', 0), ('reminder_count', -1),
                             ('reviewed_count', True), ('decision_count', 1001)):
            with self.subTest(field=field):
                packet = self.planning_packet()
                packet['inspection']['reviewed_planning_policy'][field] = value
                self.assertEqual(self.run_packet(packet, 'planning-valid').returncode, 1)
