"""Exercise the real native decoder and reply routing without GUI or provider I/O."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = dict(origin='https://school.example.test', client_id='1234',
                 callback='https://publisher.example.test/oauth/canvas',
                 scopes=['url:GET|/api/v1/courses', 'url:GET|/api/v1/courses/:id'])


def begin(**overrides):
    fields = dict(client_id='1234', response_type='code', redirect_uri=PUBLISHER['callback'],
                  state='s'*43, scope=' '.join(PUBLISHER['scopes']),
                  code_challenge='p'*43, code_challenge_method='S256')
    fields.update(overrides)
    return dict(profile='owned-canvas-auth-response-v1', id=1, op='begin', owner_generation=7,
                ok=True, reason=None, result=dict(generation=3,
                authorization_url=PUBLISHER['origin']+'/login/oauth2/auth?'+urlencode(fields)))


class NativeCanvasPresenterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        source = Path(temp.name)/'driver.m'
        cls.driver = Path(temp.name)/'driver'
        source.write_text('#define main shell_main\n#include '+json.dumps(str(ROOT/'native_app/ImperiumShell.m'))+r'''
#undef main
@interface Probe : Shell
@property BOOL presented, storageMenu, openedGoogle, started;
@property NSArray<NSString *> *listedAccounts;
@property NSUInteger sent;
@property NSString *lastOperation, *settledMessage;
@property NSDictionary *lastFields;
@end
@implementation Probe
- (void)confirmCanvas:(NSDictionary *)status {self.storageMenu=YES;}
- (void)canvasSettled:(NSString *)message {
    self.settledMessage=message;
    [super canvasSettled:message];
}
- (void)chooseSavedCanvasAccount:(NSArray<NSString *> *)accounts status:(NSDictionary *)status {
    self.listedAccounts=accounts;
}
- (void)startReviewed {self.started=YES;}
- (BOOL)openGmailAuthorization:(NSURL *)url {self.openedGoogle=YES;return YES;}
- (void)presentCanvasURL:(NSURL *)url {self.presented=YES;}
- (void)sendCanvas:(NSString *)op fields:(NSDictionary *)fields {self.sent++;self.lastOperation=op;self.lastFields=fields;}
@end
@interface LookupWindow : NSObject
- (NSWindow *)attachedSheet;
@end
@implementation LookupWindow
- (NSWindow *)attachedSheet { return nil; }
@end
@interface CanvasNoticeProbe : NSObject
@property NSMutableArray<NSString *> *notices;
@end
@implementation CanvasNoticeProbe
- (void)evaluateJavaScript:(NSString *)script completionHandler:(void (^)(id, NSError *))completion {
    if ([script containsString:@"imperium-canvas-connection-changed"]) [self.notices addObject:script];
}
@end
int main(int argc,const char **argv){@autoreleasepool{
    NSData *raw=[NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
    NSDictionary *v=[NSJSONSerialization JSONObjectWithData:raw options:0 error:nil];
    Probe *p=[Probe new];p.canvasPublisher=v[@"publisher"];p.canvasOwner=@7;p.canvasGeneration=@2;
    p.canvasRequest=1;p.canvasOperation=@"begin";p.sequence=2;p.latest=2;
    if([v[@"retired"] boolValue])[p invalidateCanvas];
    if (v[@"messagesClaim"]) {
        p.canvasOperation=@"messages-professor-claim";
        p.messagesProfessorClaimPending=YES;
        __block NSDictionary *published=nil;
        PageReply *page=[PageReply new];
        page.reply=^(id result){published=result;};
        p.canvasPageReply=page;
        [p receiveCanvas:v[@"messagesClaim"]];
        if(p.failed)return 2;
        return !p.sent && !p.messagesProfessorClaimPending &&
            [published isEqual:v[@"messagesClaim"][@"result"]] ? 0 : 1;
    }
    if (v[@"messagesCheck"]) {
        p.canvasOperation=@"messages-professor-check";
        p.messagesProfessorCheckToken=@"ffffffffffffffffffffffffffffffff";
        NSDictionary *binding=@{@"owner":@7,@"origin":p.canvasPublisher[@"origin"]};
        p.canvasDraftEvidence=@{@"binding":binding,@"ticket":@"draft"};
        p.canvasDiscoveryChoice=@{@"binding":binding,@"messages_origin":p.messagesProfessorCheckToken};
        __block NSDictionary *published=nil;
        PageReply *page=[PageReply new];
        page.reply=^(id result){published=result;};
        p.canvasPageReply=page;
        [p receiveCanvas:v[@"messagesCheck"]];
        if(p.failed)return 2;
        BOOL current=[published[@"current"] boolValue];
        return [published isEqual:v[@"messagesCheck"][@"result"]] && !p.messagesProfessorCheckToken &&
            ((p.canvasDraftEvidence!=nil)==current) && ((p.canvasDiscoveryChoice!=nil)==current) ? 0 : 1;
    }
    if (v[@"connectionNotice"]) {
        CanvasNoticeProbe *chat=[CanvasNoticeProbe new];
        chat.notices=[NSMutableArray array];
        p.chat=(WKWebView *)chat;
        p.canvasGeneration=v[@"previousGeneration"]==NSNull.null ? nil : v[@"previousGeneration"];
        p.canvasPhase=v[@"previousPhase"];
        p.canvasOperation=@"status";
        p.canvasStatusOnly=YES;
        [p receiveCanvas:v[@"connectionNotice"]];
        return !p.failed && !p.sent && [chat.notices isEqual:v[@"notices"]] ? 0 : 1;
    }
    if (v[@"schoolSignInContext"]) {
        p.canvasOperation=@"context";
        p.canvasSignInOrigin=v[@"expectedOrigin"];
        PageReply *reply=[PageReply new];reply.reply=^(id result){};
        p.canvasConnectReply=reply;
        [p receiveCanvas:v[@"schoolSignInContext"]];
        if (p.failed || p.storageMenu || p.presented) return 2;
        NSString *feedback=v[@"expectedFeedback"];
        return feedback ? (!p.sent && [p.settledMessage isEqual:feedback] ? 0 : 1) :
            (p.sent == 1 && [p.lastOperation isEqual:@"status"] ? 0 : 1);
    }
    if (v[@"connectedStatus"]) {
        p.canvasOperation=@"status";
        p.canvasSignInOrigin=v[@"signInOrigin"];
        p.canvasStatusOnly=[v[@"statusOnly"] boolValue];
        PageReply *reply=[PageReply new];
        reply.reply=^(id result){};
        p.canvasConnectReply=reply;
        if ([v[@"storageReady"] boolValue]) {
            // Routing only. The override never calls a real storage method.
            p.canvasStorageOwner=(CanvasKeychainItems *)[NSObject new];
            p.canvasStorageChannel=NSFileHandle.fileHandleWithNullDevice;
        }
        [p receiveCanvas:v[@"connectedStatus"]];
        if (v[@"expectedFeedback"])
            return !p.failed && !p.storageMenu && !p.sent &&
                [p.settledMessage isEqual:v[@"expectedFeedback"]] ? 0 : 1;
        return p.failed ? 2 : (p.storageMenu ? 0 : 1);
    }
    if (v[@"storageFailure"]) {
        NSDictionary *failure=v[@"storageFailure"];
        p.canvasOperation=failure[@"op"];
        NSPipe *pipe=[NSPipe pipe];
        p.canvasStorageLease=pipe.fileHandleForReading;
        if ([v[@"cancelled"] boolValue]) [p cancelCanvasPage];
        [p receiveCanvas:failure];
        return !p.failed && !p.canvasStorageLease &&
            [p.settledMessage isEqual:CanvasStorageOutcomeUnconfirmed] ? 0 : 1;
    }
    if (v[@"lookup"]) {
        NSObject *oldLookup=[NSObject new];
        p.canvasRequest=0;
        p.runtimeURL=@"http://127.0.0.1:1234/";
        p.window=(NSWindow *)[LookupWindow new];
        p.canvasSavedLookup=oldLookup;
        [p cancelCanvasPage];
        if (p.canvasSavedLookup) return 1;
        NSObject *currentLookup=[NSObject new];
        p.canvasSavedLookup=currentLookup;
        [p finishSavedCanvasLookup:oldLookup accounts:@[@"99"] status:@{}];
        if (p.listedAccounts || p.canvasSavedLookup!=currentLookup) return 2;
        [p finishSavedCanvasLookup:currentLookup accounts:@[@"8"] status:@{}];
        return !p.canvasSavedLookup && [p.listedAccounts isEqual:@[@"8"]] ? 0 : 3;
    }
    if (v[@"pdfJoin"]) {
        NSDictionary *spec=v[@"pdfJoin"], *before=spec[@"evidence"];
        NSDictionary *joined=canvasDraftJoiningPDF(before,spec[@"source"],spec[@"pdf"]);
        if([spec[@"retired"] boolValue]) joined=canvasDraftWithoutPDF(joined);
        NSDictionary *proof=canvasDraftPDFSupport(joined,spec[@"binding"],spec[@"ticket"],spec[@"index"]);
        NSDictionary *original=canvasDraftRecipient(before,spec[@"binding"],spec[@"ticket"],spec[@"index"]);
        NSDictionary *after=canvasDraftRecipient(joined,spec[@"binding"],spec[@"ticket"],spec[@"index"]);
        if(original!=after || ![canvasDraftWithoutPDF(joined) isEqual:canvasDraftWithoutPDF(before)]) return 2;
        id expected=spec[@"expected"];
        return expected==NSNull.null ? (proof ? 1 : 0) : ([proof isEqual:expected] ? 0 : 1);
    }
    if (v[@"draft"]) {
        NSDictionary *draft = v[@"draft"];
        NSDictionary *teacher = canvasDraftRecipient(draft[@"evidence"], draft[@"binding"],
            draft[@"ticket"], draft[@"index"]);
        return [teacher[@"address"] isEqual:@"a@example.test"] ? 0 : 1;
    }
    if(v[@"cancelPendingReview"]) {
        p.runtimeURL=@"http://127.0.0.1:1234/";
        p.canvasOperation=@"gmail-review";
        p.gmailDraftForReview=@{@"recipient":@"professor@example.test"};
        PageReply *page=[PageReply new];
        __block BOOL resolved=NO;
        page.reply=^(id result){resolved=(result==nil);};
        p.canvasPageReply=page;
        [p cancelCanvasPage];
        [p cancelCanvasPage];
        if(!resolved || p.sent || p.canvasRequest!=1 || p.canvasPageReply) return 1;
        [p receiveCanvas:v[@"cancelPendingReview"]];
        return !p.failed && p.sent==1 && [p.lastOperation isEqual:@"gmail-cancel"] &&
            [p.lastFields isEqual:@{@"review_id":v[@"cancelPendingReview"][@"result"][@"review_id"]}] ? 0 : 1;
    }
    if(v[@"gmailPacket"]) {
        p.canvasOperation=@"gmail-send";
        p.gmailDraftForReview=@{@"recipient":@"professor@example.test"};
        PageReply *page=[PageReply new];
        __block id published=nil;
        page.reply=^(id result){published=result;};
        p.canvasPageReply=page;
        if([v[@"retired"] boolValue])[p invalidateCanvas];
        [p receiveCanvas:v[@"gmailPacket"]];
        if(p.failed || p.sent)return 2;
        if([v[@"retired"] boolValue])return published?1:0;
        return [published[@"profile"] isEqual:@"canvas-gmail-send-result-v1"] &&
            [published[@"status"] isEqual:v[@"expectedStatus"]] &&
            (v[@"expectedReceipt"] ? [published[@"receipt"] isEqual:v[@"expectedReceipt"]] :
                !published[@"receipt"]) ? 0 : 1;
    }
    if (v[@"calendarReply"]) {
        p.canvasOperation=@"discover-calendar";
        p.canvasAssignment=@{@"calendar_day":@"2030-02-06"};
        if (v[@"calendarSection"]) p.canvasDiscoveryPending=@{@"section_id":v[@"calendarSection"]};
        NSDictionary *binding=@{@"owner":@7,@"generation":@3,@"connection":@"fixture",
            @"origin":v[@"publisher"][@"origin"],@"user":@"42"};
        p.canvasDraftEvidence=@{@"course":@"82",@"ticket":@"fixture-ticket",@"binding":binding};
        NSDictionary *fileBinding=[v[@"calendarFile"] isEqual:@"foreign-binding"] ?
            @{@"owner":@7,@"generation":@3,@"connection":@"other",@"origin":binding[@"origin"],@"user":@"42"} : binding;
        if (v[@"calendarFile"]) p.canvasFileEvidence=@{@"binding":fileBinding,
            @"course":[v[@"calendarFile"] isEqual:@"foreign-course"]?@"83":@"82",@"ticket":@"file-ticket",@"files":@[@"91"]};
        __block id published=nil;
        PageReply *page=[PageReply new];
        page.reply=^(id result){published=result;};
        p.canvasPageReply=page;
        [p receiveCanvas:v[@"calendarReply"]];
        if (p.failed) return 2;
        return [published[@"profile"] isEqual:@"canvas-course-calendar-candidates-v1"] &&
            [p.canvasDraftEvidence[@"ticket"] isEqual:@"fixture-ticket"] &&
            ([v[@"calendarFile"] isEqual:@"current"] ?
                canvasFileSelection(p.canvasFileEvidence,binding,@"file-ticket",@"91") : !p.canvasFileEvidence) ? 0 : 1;
    }
    if (v[@"calendarChangeFailure"]) {
        NSDictionary *packet=v[@"calendarChangeFailure"];
        p.canvasOperation=packet[@"op"];
        p.googleCalendarAction=@"change-restore-saved";
        p.googleCalendarChangeWorkspace=[p.canvasOperation hasPrefix:@"workspace-"];
        NSDictionary *binding=@{@"owner":v[@"foreignDraft"] ? @8 : @7, @"origin":p.canvasPublisher[@"origin"]};
        p.canvasDraftEvidence=@{@"ticket":@"fixture-draft", @"binding":binding};
        __block NSDictionary *published=nil;
        PageReply *page=[PageReply new];
        page.reply=^(id result){published=result;};
        p.canvasConnectReply=page;
        [p receiveCanvas:packet];
        if (p.failed || p.sent || p.canvasConnectReply) return 2;
        return [published isEqual:@{@"phase":@"change-review-unavailable"}] &&
            (p.canvasDraftEvidence!=nil)==!v[@"foreignDraft"] ? 0 : 1;
    }
    if (v[@"googleCalendarControl"])
        return canvasResult(v[@"googleCalendarControl"], v[@"calendarOp"], nil) ? 0 : 1;
    if (v[@"googleCalendarStatus"]) {
        __block NSDictionary *published = nil;
        PageReply *reply = [PageReply new];
        reply.reply = ^(id result){published = result;};
        p.canvasConnectReply = reply;
        p.canvasOperation = @"calendar-status";
        p.googleCalendarAction = @"status";
        [p receiveCanvas:v[@"googleCalendarStatus"]];
        return !p.failed && [published[@"profile"] isEqual:@"calendar-connection-status-v1"] &&
            [published[@"phase"] isEqual:@"connected"] &&
            [published[@"message"] hasSuffix:@"calendar@example.test"] ? 0 : 1;
    }
    if (v[@"calendarCivilDay"]) {
        NSDictionary *spec=v[@"calendarCivilDay"];
        NSDate *now=[[NSISO8601DateFormatter new] dateFromString:spec[@"now"]];
        NSDictionary *window=googleCalendarCivilDay(spec[@"day"],[NSTimeZone timeZoneWithName:spec[@"zone"]],now);
        return (spec[@"expected"]==NSNull.null ? !window : [window isEqual:spec[@"expected"]]) ? 0 : 1;
    }
    if (v[@"googleCalendarRead"]) {
        __block NSDictionary *published = nil;
        PageReply *reply = [PageReply new];
        reply.reply = ^(id result){published = result;};
        p.canvasConnectReply = reply;
        BOOL workspace = [v[@"workspaceCalendar"] boolValue];
        BOOL workspacePlan = [v[@"workspacePlan"] boolValue];
        p.canvasOperation = workspace ? @"workspace-calendar-read" : @"calendar-read-primary";
        NSMutableDictionary *window=[@{@"start":@"2030-03-10T06:00:00Z", @"end":@"2030-03-11T06:00:00Z"} mutableCopy];
        if ([v[@"datedCalendar"] boolValue]) [window addEntriesFromDictionary:
            @{@"requested_day":@"2030-03-10",@"day_zone":@"America/Chicago"}];
        if (workspace) {
            p.workspaceAction = workspacePlan ? @"read-calendar-day-for-plan" : @"read-calendar-day";
            p.workspaceCalendarWindow = window;
            p.workspaceGeneration = @3;
            p.workspaceReadEmail = @"calendar@example.test";
        } else {
            p.googleCalendarWindow = window;
            p.googleCalendarGeneration = @3;
            p.googleCalendarEmail = @"calendar@example.test";
        }
        [p receiveCanvas:v[@"googleCalendarRead"]];
        if (p.failed) return 2;
        if (workspace && [published[@"rows"] count]) {
            NSArray *rowKeys = workspacePlan ? @[@"title", @"timing", @"status", @"blocks_time"] :
                @[@"title", @"timing", @"status"];
            if (!keys([published[@"rows"] firstObject], rowKeys)) return 1;
            if (workspacePlan ? ![published[@"start"] isEqual:window[@"start"]] ||
                ![published[@"end"] isEqual:window[@"end"]] : published[@"start"] || published[@"end"]) return 1;
        }
        NSString *profile = workspace ? @"workspace-calendar-preview-v1" : @"calendar-primary-window-v1";
        return [published[@"profile"] isEqual:profile] &&
            [published[@"account_label"] isEqual:@"calendar@example.test"] &&
            (v[@"expectedCalendarReceipt"] ? [published[@"calendar_receipt"] isEqual:v[@"expectedCalendarReceipt"]] :
             !published[@"calendar_receipt"]) &&
            ([v[@"datedCalendar"] boolValue] ?
             [published[@"requested_day"] isEqual:@"2030-03-10"] && [published[@"day_zone"] isEqual:@"America/Chicago"] :
             !published[@"requested_day"] && !published[@"day_zone"]) ? 0 : 1;
    }
    if (v[@"gmailLabelChoice"])
        return canvasResult(v[@"gmailLabelChoice"],@"inbox-list-labels",nil)?0:1;
    if (v[@"gmailLabelPreview"]) {
        p.canvasOperation=@"inbox-read-label";p.gmailInboxGeneration=@3;
        p.gmailInboxEmail=@"reader@example.test";p.gmailLabelReview=@"fixture";
        p.gmailLabelName=@"Course work";
        __block NSDictionary *published=nil;
        PageReply *reply=[PageReply new];reply.reply=^(id result){published=result;};
        p.canvasConnectReply=reply;
        if ([v[@"retired"] boolValue]) [p invalidateCanvas];
        [p receiveCanvas:v[@"gmailLabelPreview"]];
        if (p.failed) return 2;
        if ([v[@"retired"] boolValue]) return published?1:0;
        return keys(published,@[@"profile",@"rows",@"usable_complete",@"account_label",@"label_name"]) &&
            [published[@"label_name"] isEqual:@"Course work"] &&
            [published[@"account_label"] isEqual:@"reader@example.test"] &&
            [published[@"rows"] count]==1 && !published[@"rows"][0][@"message_id"] ? 0:1;
    }
    if (v[@"fileBinding"]) {
        NSDictionary *check = v[@"fileBinding"];
        return canvasFileSelection(check[@"evidence"], check[@"binding"], check[@"ticket"], check[@"file"]) ? 0 : 1;
    }
    if (v[@"fileMetadataReply"]) {
        NSDictionary *binding = @{@"owner":@7, @"generation":@3, @"connection":@"fixture",
                                  @"origin":v[@"publisher"][@"origin"], @"user":@"42"};
        p.canvasOperation = @"inspect-syllabus-file";
        p.canvasGeneration = @3;
        p.canvasFileEvidence = @{@"binding":binding, @"ticket":@"fixture-ticket", @"files":@[@"91"], @"course":@"82"};
        p.canvasDiscoveryPending = binding;
        p.canvasDraftEvidence = @{@"fixture":@YES,@"course":@"82",
            @"binding":[v[@"fileForeignDraft"] boolValue]?@{@"owner":@8}:binding};
        p.canvasAssignment = @{@"file_ticket":@"fixture-ticket", @"file_id":@"91"};
        __block id published = nil;
        PageReply *page = [PageReply new];
        page.reply = ^(id result){published=result;};
        p.canvasPageReply = page;
        [p receiveCanvas:v[@"fileMetadataReply"]];
        if (p.failed) return 2;
        BOOL ready=[v[@"fileMetadataReply"][@"ok"] boolValue];
        return (ready ? [published[@"file_id"] isEqual:@"91"] : !published) && !p.canvasFileEvidence &&
            ([v[@"fileForeignDraft"] boolValue] ? !p.canvasDraftEvidence : [p.canvasDraftEvidence[@"fixture"] boolValue]) ? 0 : 1;
    }
    if (v[@"fileMetadata"]) return canvasResult(v[@"fileMetadata"], @"inspect-syllabus-file", v[@"publisher"]) ? 0 : 1;
    if ([v[@"retireFileTicket"] boolValue]) {
        p.canvasRequest = 0;
        p.canvasFileEvidence = @{@"ticket":@"fixture"};
        [p cancelCanvasPage];
        return p.canvasFileEvidence ? 1 : 0;
    }
    if (v[@"institutionList"])
        return canvasResult(v[@"institutionList"], @"institutions", nil) ? 0 : 1;
    if (v[@"institutionChoice"]) {
        p.canvasOperation = @"choose-institution";
        p.pendingInstitutionKey = v[@"expectedKey"];
        if ([v[@"retired"] boolValue]) [p invalidateCanvas];
        [p receiveCanvas:v[@"institutionChoice"]];
        return p.failed ? 2 : (p.started ? 0 : 1);
    }
    if (v[@"cancelInboxBegin"]) {
        PageReply *reply = [PageReply new];
        __block BOOL cleared = NO;
        reply.reply = ^(id result){cleared = result == nil;};
        p.canvasConnectReply = reply;
        p.canvasOperation = @"inbox-begin";
        p.gmailInboxGeneration = @2;
        p.gmailInboxAction = @"connect";
        [p cancelCanvasPage];
        [p cancelCanvasPage];
        [p receiveCanvas:v[@"cancelInboxBegin"]];
        return cleared && !p.openedGoogle && p.sent == 1 &&
            [p.lastOperation isEqual:@"inbox-cancel-sign-in"] &&
            [p.lastFields isEqual:@{@"generation":v[@"cancelInboxBegin"][@"result"][@"generation"],
                                    @"human_confirmed":@YES}] ? 0 : 1;
    }
    if (v[@"inboxControl"])
        return canvasResult(v[@"inboxControl"], @"inbox-begin", nil) ? 0 : 1;
    if (v[@"inboxReply"]) {
        __block NSDictionary *published = nil;
        PageReply *reply = [PageReply new];
        reply.reply = ^(id result){published = result;};
        p.canvasConnectReply = reply;
        p.canvasOperation = @"inbox-read-headers";
        p.gmailInboxGeneration = @3;
        p.gmailInboxEmail = @"inbox@example.test";
        [p receiveCanvas:v[@"inboxReply"]];
        if (p.failed) return 2;
        NSArray *rows = published[@"rows"];
        NSDictionary *row = rows.firstObject;
        return [published[@"profile"] isEqual:@"gmail-inbox-header-preview-v1"] &&
            [published[@"account_label"] isEqual:@"inbox@example.test"] && rows.count == 1 &&
            [row[@"subject_header"] isEqual:@"Inbox fixture"] && !row[@"message_id"] ? 0 : 1;
    }
    if(v[@"gmailReview"]) {
        return canvasResult(v[@"gmailReview"],v[@"gmailOp"],nil)?0:1;
    }
    if (v[@"gmailStorageFailure"]) {
        p.canvasOperation=@"gmail-resume-sender";
        NSPipe *pipe=[NSPipe pipe];
        p.canvasStorageLease=pipe.fileHandleForReading;
        if ([v[@"cancelled"] boolValue]) [p cancelCanvasPage];
        [p receiveCanvas:v[@"gmailStorageFailure"]];
        return !p.failed && !p.canvasStorageLease &&
            [p.settledMessage hasPrefix:@"Saved Gmail sign-in outcome is unconfirmed."] ? 0 : 1;
    }
    if (v[@"gmailStorageReconnect"]) {
        p.canvasOperation=@"gmail-resume-sender";
        p.gmailExpectedGeneration=@2;
        [p receiveCanvas:v[@"gmailStorageReconnect"]];
        return !p.failed && !p.sent && [p.settledMessage containsString:@"needs a new Google sign-in"] ? 0 : 1;
    }
    if (v[@"gmailStatus"]) {
        p.gmailAction=@"status";
        p.canvasOperation=@"gmail-status";
        [p receiveCanvas:v[@"gmailStatus"]];
        if (p.failed) return 2;
        return p.sent == 0 && [p.settledMessage hasPrefix:@"Google sign-in was declined."] ? 0 : 1;
    }
    if(v[@"gmail"])return gmailResult(v[@"gmail"],@"gmail-begin")?0:1;
    if(v[@"context"])return canvasResult(v[@"context"],@"context",nil)?0:1;
    if(v[@"callback"]){
        id session=[NSObject new];id other=[NSObject new];p.canvasSession=session;
        p.runtimeURL=@"http://127.0.0.1:1234/";
        if([v[@"retired"] boolValue])p.canvasSession=nil;
        NSURL *url=[NSURL URLWithString:v[@"callback"]];
        [p completeCanvasSession:[v[@"wrongSession"] boolValue]?other:session result:url error:nil];
        if([v[@"wrongSession"] boolValue] && p.sent)return 1;
        [p completeCanvasSession:session result:url error:nil];
        if([v[@"retired"] boolValue])return p.sent==0?0:1;
        if([v[@"wrongSession"] boolValue])return p.sent==1?0:1;
        return p.sent==1 && [p.lastOperation isEqual:v[@"expectedOperation"]]?0:1;
    }
    if(v[@"tutor"]){
        p.canvasOperation=@"tutor";
        p.canvasAssignment=@{@"course_id":@"82",@"assignment_id":@"11"};
        PageReply *page=[PageReply new];
        __block id published=nil;
        page.reply=^(id result){published=result;};
        p.canvasPageReply=page;
        if([v[@"cancelTutor"] boolValue])[p invalidateCanvas];
        [p receiveCanvas:v[@"tutor"]];
        if(p.failed)return 2;
        return published?0:1;
    }
    NSMutableData *batch=[NSMutableData data];
    for(NSDictionary *packet in v[@"packets"]){
        [batch appendData:[NSJSONSerialization dataWithJSONObject:packet options:0 error:nil]];
        [batch appendBytes:"\n" length:1];
    }
    if([v[@"oversized"] boolValue])[batch appendData:[NSMutableData dataWithLength:8192]];
    NSUInteger first=[v[@"fragment"] boolValue]?1:batch.length;
    [p receive:[batch subdataWithRange:NSMakeRange(0,first)]];
    [p receive:[batch subdataWithRange:NSMakeRange(first,batch.length-first)]];
    if(p.failed)return 2;
    return p.presented?0:1;
}}
''')
        result = subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra',
                                 '-Werror','-Wno-unused-parameter','-DREVIEW_SHA="synthetic"',
                                 '-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="synthetic"',
                                 '-framework','Cocoa','-framework','WebKit','-framework',
                                 'AuthenticationServices','-framework','Security','-framework','LocalAuthentication',
                                 '-DCANVAS_SIGNING_IDENTIFIER="org.imperium.test"',
                                 '-DCANVAS_SIGNING_TEAM="ABCD123456"',
                                 str(ROOT/'native_app/CanvasKeychainItems.m'),str(source),'-o',str(cls.driver)],
                                capture_output=True, timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr.decode())

    def probe(self, packets=(), **options):
        result = subprocess.run([str(self.driver)], input=json.dumps(
            dict(publisher=PUBLISHER, packets=list(packets), **options)).encode(),
            capture_output=True, timeout=3)
        self.assertEqual(result.stderr, b'')
        return result.returncode

    def test_canvas_generation_notice_distinguishes_initial_status_from_a_transition(self):
        status = dict(profile='canvas-public-auth-state-v1', origin=PUBLISHER['origin'],
                      generation=2, phase='connected', connection_id='c'*32, user_id='8',
                      authority='technical OAuth lifecycle only; no local processing grant',
                      identity='provider token-response user ID; real-world person unverified',
                      credential_retention='process memory only; no secure-erasure claim',
                      requested_scopes=PUBLISHER['scopes'],
                      scope_evidence='requested scopes only; provider-effective scope unverified',
                      account_read=False, processing=False, learning=False, action_authority=False)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='status',
                      owner_generation=7, ok=True, reason=None, result=status)
        template = "window.dispatchEvent(new CustomEvent('imperium-canvas-connection-changed',{detail:{initial:%s}}))"
        for before, notices in ((None, [template % "true"]), (2, []), (1, [template % "false"])):
            with self.subTest(before=before):
                self.assertEqual(self.probe(connectionNotice=packet, previousGeneration=before, notices=notices), 0)
        for phase in ("refresh-required", "refreshing"):
            with self.subTest(phase=phase):
                expired = dict(packet, result=dict(status, phase=phase))
                self.assertEqual(self.probe(connectionNotice=expired, previousGeneration=2,
                                            previousPhase="connected", notices=[template % "false"]), 0)

    def test_connected_canvas_chat_can_open_protected_storage_menu(self):
        status = dict(profile='canvas-public-auth-state-v1', origin=PUBLISHER['origin'],
                      generation=2, phase='connected', connection_id='c'*32, user_id='8',
                      authority='technical OAuth lifecycle only; no local processing grant',
                      identity='provider token-response user ID; real-world person unverified',
                      credential_retention='process memory only; no secure-erasure claim',
                      requested_scopes=PUBLISHER['scopes'],
                      scope_evidence='requested scopes only; provider-effective scope unverified',
                      account_read=False, processing=False, learning=False, action_authority=False)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='status',
                      owner_generation=7, ok=True, reason=None, result=status)
        self.assertEqual(self.probe(connectedStatus=packet, storageReady=True), 0)
        self.assertEqual(self.probe(connectedStatus=packet, storageReady=False), 1)
        self.assertEqual(self.probe(
            connectedStatus=packet, storageReady=False,
            expectedFeedback='Canvas is already connected. Use Canvas… in the native toolbar to disconnect locally.',
        ), 0)
        expired = dict(packet, result=dict(status, phase='refresh-required'))
        self.assertEqual(self.probe(connectedStatus=expired, storageReady=True), 0)
        self.assertEqual(self.probe(connectedStatus=expired, storageReady=False), 0)
        self.assertEqual(self.probe(
            connectedStatus=packet, statusOnly=True,
            expectedFeedback='Canvas is connected at school.example.test (account ID 8).',
        ), 0)
        self.assertEqual(self.probe(
            connectedStatus=packet, signInOrigin=PUBLISHER['origin'], storageReady=True,
            expectedFeedback='Canvas is connected at school.example.test (account ID 8).',
        ), 0)
        self.assertEqual(self.probe(
            connectedStatus=expired, signInOrigin=PUBLISHER['origin'], storageReady=True,
            expectedFeedback='Canvas access expired at school.example.test (account ID 8). Choose Connect Canvas to review recovery.',
        ), 0)
        self.assertEqual(self.probe(
            connectedStatus=dict(packet, result=dict(status, phase='disconnected', connection_id=None, user_id=None)),
            statusOnly=True, expectedFeedback='Canvas is disconnected.',
        ), 0)
        self.assertEqual(self.probe(
            connectedStatus=expired, statusOnly=True,
            expectedFeedback='Canvas access expired at school.example.test (account ID 8). Choose Connect Canvas to review recovery.',
        ), 0)

    def test_cancelled_account_lookup_cannot_replace_current_selection(self):
        self.assertEqual(self.probe(lookup=True), 0)

    def test_interrupted_storage_tells_user_to_check_before_retrying(self):
        for operation in ('retain-refresh', 'resume-refresh', 'forget-refresh'):
            packet = dict(profile='owned-canvas-auth-response-v1', id=1, op=operation,
                          owner_generation=7, ok=False, reason='auth-unavailable', result=None)
            with self.subTest(operation=operation):
                self.assertEqual(self.probe(storageFailure=packet), 0)
                self.assertEqual(self.probe(storageFailure=packet, cancelled=True), 0)

    def test_calendar_reply_must_match_the_draft_course_and_requested_day(self):
        day = '2030-02-06'
        result = dict(profile='canvas-course-calendar-candidates-v1', origin=PUBLISHER['origin'],
                      course_id='82', day=day, omitted_count=0, resource_sha256='a'*64,
                      coverage_complete=False, candidates=[dict(event_id='1', title='Course meeting',
                          start_at=day+'T10:00:00Z', end_at=day+'T11:00:00Z', locator='/0')])
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='discover-calendar',
                      owner_generation=7, ok=True, reason=None, result=result)
        for file in (None, 'current', 'foreign-binding', 'foreign-course'):
            with self.subTest(file=file):
                self.assertEqual(self.probe(calendarReply=packet, **({'calendarFile':file} if file else {})), 0)
        section = dict(packet, result=dict(result, section_id='3'))
        self.assertEqual(self.probe(calendarReply=section, calendarSection='3'), 0)
        self.assertEqual(self.probe(calendarReply=section, calendarSection='4'), 2)
        for fields in (dict(course_id='83'), dict(day='2030-02-07', candidates=[]),
                       dict(coverage_complete=True)):
            self.assertEqual(self.probe(calendarReply=dict(packet, result=dict(result, **fields))), 2)

    def test_calendar_authorization_url_requires_its_own_callback_and_read_only_scope(self):
        from urllib.parse import urlencode
        from imperium.google_calendar import OWNED_EVENT_SCOPE
        fields = dict(client_id='calendar-test.apps.googleusercontent.com',
                      redirect_uri='http://127.0.0.1:43123/calendar/oauth/callback',
                      response_type='code', scope='openid https://www.googleapis.com/auth/userinfo.email '+OWNED_EVENT_SCOPE,
                      state='a'*43, code_challenge='b'*43, code_challenge_method='S256',
                      prompt='select_account consent')
        def probe(**overrides):
            return self.probe(googleCalendarControl=dict(profile='calendar-desktop-control-v1',
                generation=3, phase='awaiting-consent', email=None,
                authorization_url='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(dict(fields,**overrides))),
                calendarOp='calendar-begin')
        self.assertEqual(probe(), 0)
        self.assertEqual(probe(scope=fields['scope'].replace(OWNED_EVENT_SCOPE,
                         'https://www.googleapis.com/auth/gmail.send')), 1)
        self.assertEqual(probe(redirect_uri=fields['redirect_uri'].replace('/calendar/', '/gmail/')), 1)
        self.assertEqual(probe(access_type='offline'), 1)

    def test_calendar_status_settles_the_native_page_with_verified_account(self):
        result = dict(profile='calendar-desktop-control-v1', generation=3, phase='connected',
                      email='calendar@example.test')
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='calendar-status',
                      owner_generation=7, ok=True, reason=None, result=result)
        self.assertEqual(self.probe(googleCalendarStatus=packet), 0)

    def test_calendar_change_failure_preserves_only_current_native_canvas_draft(self):
        for operation in ('calendar-change-restore', 'workspace-calendar-change-restore',
                          'calendar-status', 'workspace-status'):
            with self.subTest(operation=operation):
                packet = dict(profile='owned-canvas-auth-response-v1', id=1, op=operation,
                              owner_generation=7, ok=False, result=None, reason='auth-unavailable')
                self.assertEqual(self.probe(calendarChangeFailure=packet), 0)
                self.assertEqual(self.probe(calendarChangeFailure=packet, foreignDraft=True), 0)

    def test_google_calendar_day_has_dst_exact_utc_bounds_and_no_invalid_or_past_dates(self):
        zone='America/Chicago'
        cases=(
            ('2030-03-10','2030-03-09T12:00:00Z','2030-03-10T06:00:00Z','2030-03-11T05:00:00Z'),
            ('2030-11-03','2030-11-02T12:00:00Z','2030-11-03T05:00:00Z','2030-11-04T06:00:00Z'),
            ('2030-03-08','2030-03-09T12:00:00Z',None,None),
            ('2030-03-16','2030-03-09T12:00:00Z',None,None),
            ('2030-02-30','2030-02-28T12:00:00Z',None,None),
        )
        for day,now,start,end in cases:
            with self.subTest(day=day):
                expected=dict(start=start,end=end,day_zone=zone,requested_day=day) if start else None
                self.assertEqual(self.probe(calendarCivilDay=dict(day=day,now=now,zone=zone,expected=expected)),0)

    def test_calendar_read_reply_requires_current_generation_and_exact_window(self):
        value = dict(profile='calendar-primary-window-v1', generation=3, start='2030-03-10T06:00:00Z',
                     end='2030-03-11T06:00:00Z', calendar='primary', calendar_zone='UTC',
                     requested_event_types=['default','focusTime','outOfOffice'], candidates=[],
                     omitted_count=0, page_complete=True, usable_complete=True, covers_other_calendars=False)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='calendar-read-primary',
                      owner_generation=7, ok=True, reason=None, result=value)
        self.assertEqual(self.probe(googleCalendarRead=packet), 0)
        self.assertEqual(self.probe(googleCalendarRead=packet,datedCalendar=True), 0)
        for override in (dict(generation=2), dict(end='2030-03-12T06:00:00Z')):
            self.assertEqual(self.probe(googleCalendarRead=dict(packet, result=dict(value,**override))), 2)
        candidate = dict(event_id='fixture', title='Synthetic hold', status='confirmed', blocks_time=True,
                         timing=dict(kind='instant', start='2030-03-10T14:00:00Z', end='2030-03-10T15:00:00Z'))
        receipt = 'e'*32
        workspace = dict(packet, op='workspace-calendar-read', result=dict(value, candidates=[candidate]))
        self.assertEqual(self.probe(googleCalendarRead=workspace, workspaceCalendar=True), 0)
        self.assertEqual(self.probe(googleCalendarRead=workspace, workspaceCalendar=True, datedCalendar=True), 0)
        self.assertEqual(self.probe(googleCalendarRead=workspace, workspaceCalendar=True,
                                    workspacePlan=True, datedCalendar=True), 0)
        for override in (dict(generation=2), dict(end='2030-03-12T06:00:00Z'), dict(calendar_receipt=receipt)):
            self.assertEqual(self.probe(googleCalendarRead=dict(workspace, result=dict(workspace['result'], **override)),
                                        workspaceCalendar=True, datedCalendar=True), 2)
        reviewed = dict(value, candidates=[candidate], calendar_receipt=receipt)
        self.assertEqual(self.probe(googleCalendarRead=dict(packet, result=reviewed),
                                    expectedCalendarReceipt=receipt), 0)
        for change in (dict(calendar_receipt='E'*32), dict(usable_complete=False), dict(candidates=[])):
            self.assertEqual(self.probe(googleCalendarRead=dict(packet, result=dict(reviewed, **change))), 2)


    def test_inbox_native_consent_url_cannot_substitute_sending_scope(self):
        from imperium.gmail_inbox import METADATA_SCOPE
        fields = dict(client_id='inbox-test.apps.googleusercontent.com',
                      redirect_uri='http://127.0.0.1:43123/gmail-metadata/oauth/callback',
                      response_type='code', scope='openid https://www.googleapis.com/auth/userinfo.email '+METADATA_SCOPE,
                      state='a'*43, code_challenge='b'*43, code_challenge_method='S256',
                      prompt='select_account consent')

        def probe(**overrides):
            return self.probe(inboxControl=dict(profile='inbox-desktop-control-v1',
                generation=3, phase='awaiting-consent', email=None,
                authorization_url='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(dict(fields, **overrides))))

        self.assertEqual(probe(), 0)
        self.assertEqual(probe(scope=fields['scope'].replace('gmail.metadata', 'gmail.send')), 1)
        self.assertEqual(probe(redirect_uri=fields['redirect_uri'].replace('/gmail-metadata/', '/gmail/')), 1)
        self.assertEqual(probe(access_type='offline'), 1)

    def test_selected_gmail_label_native_result_is_bound_and_minimized(self):
        choices = dict(profile='gmail-label-choices-v1',generation=3,ticket='c'*32,
                       names=['Course work'],limited=False)
        self.assertEqual(self.probe(gmailLabelChoice=choices),0)
        for changes in (dict(ticket='bad'),dict(names=['Course work','Course work']),
                        dict(names=['a'*121]),dict(label_ids=['hidden'])):
            self.assertEqual(self.probe(gmailLabelChoice=dict(choices,**changes)),1)
        result = dict(profile='gmail-label-header-preview-v1',generation=3,label_name='Course work',
                      rows=[dict(message_id='hidden-id',internal_date='2030-01-01T00:00:00+00:00',
                                 from_header=None,subject_header='Project fixture')],
                      listed_count=1,omitted_count=0,page_complete=True,usable_complete=True,
                      scope='selected-label-header-preview')
        packet = dict(profile='owned-canvas-auth-response-v1',id=1,op='inbox-read-label',
                      owner_generation=7,ok=True,reason=None,result=result)
        self.assertEqual(self.probe(gmailLabelPreview=packet),0)
        self.assertEqual(self.probe(gmailLabelPreview=packet,retired=True),0)
        for changes in (dict(label_name='Other label'),dict(generation=4),dict(label_id='hidden'),
                        dict(profile='gmail-inbox-header-preview-v1')):
            self.assertEqual(self.probe(gmailLabelPreview=dict(packet,result=dict(result,**changes))),2)

    def test_file_selection_binds_owner_account_generation_source_ticket_and_id(self):
        binding = dict(owner=7, generation=3, connection='c'*32, origin=PUBLISHER['origin'], user='42')
        value = dict(evidence=dict(binding=binding, ticket='b'*32, files=['91']),
                     binding=binding, ticket='b'*32, file='91')
        self.assertEqual(self.probe(fileBinding=value), 0)
        for change in (dict(owner=8),dict(generation=4),dict(connection='d'*32),dict(user='43'),
                       dict(origin='https://other.example.test')):
            self.assertEqual(self.probe(fileBinding=dict(value,binding=dict(binding,**change))),1)
        self.assertEqual(self.probe(fileBinding=dict(value,ticket='e'*32)),1)
        self.assertEqual(self.probe(fileBinding=dict(value,file='92')),1)

    def test_file_metadata_decoder_has_no_bytes_or_recipient_authority(self):
        value = dict(profile='canvas-syllabus-file-metadata-v1', origin=PUBLISHER['origin'], course_id='82',
            file_id='91', source_sha256='a'*64, display_name='Syllabus.pdf', declared_mime='application/pdf',
            declared_size=1024, access='reported-available', destination=dict(kind='other-host',host='storage.example.test'),
            bytes_admitted=False, pdf_bytes_verified=False, recipient_verified=False)
        self.assertEqual(self.probe(fileMetadata=value), 0)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='inspect-syllabus-file',
                      owner_generation=7, ok=True, reason=None, result=value)
        self.assertEqual(self.probe(fileMetadataReply=packet),0)
        self.assertEqual(self.probe(fileMetadataReply=packet,fileForeignDraft=True),0)
        refused = dict(packet,ok=False,reason='auth-unavailable',result=None)
        self.assertEqual(self.probe(fileMetadataReply=refused),0)
        self.assertEqual(self.probe(fileMetadataReply=refused,fileForeignDraft=True),0)
        self.assertEqual(self.probe(fileMetadataReply=dict(packet,result=dict(value,file_id='92'))),2)
        for field in ('bytes_admitted','pdf_bytes_verified','recipient_verified'):
            self.assertEqual(self.probe(fileMetadata=dict(value, **{field:True})), 1)
        self.assertEqual(self.probe(fileMetadata=dict(value, url='https://other.test/secret')), 1)
        self.assertEqual(self.probe(retireFileTicket=True), 0)

    def test_native_institution_list_requires_unique_visible_domains(self):
        rows = [dict(key='north', label='Same College', domain='north.example.test'),
                dict(key='south', label='Same College', domain='south.example.test')]
        result = dict(profile='owned-canvas-institutions-v1', owner_generation=0, institutions=rows)
        self.assertEqual(self.probe(institutionList=result), 0)
        for changed in (dict(rows[1], domain=rows[0]['domain']), dict(rows[1], key=rows[0]['key']),
                        dict(rows[1], label='Hidden\u202e'), dict(rows[1], client_id='42')):
            self.assertEqual(self.probe(institutionList=dict(result, institutions=[rows[0], changed])), 1)

    def test_native_choice_receipt_matches_exact_selection_and_retirement(self):
        result = dict(profile='owned-canvas-institution-choice-v1', institution_key='north')
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='choose-institution',
                      owner_generation=7, ok=True, reason=None, result=result)
        self.assertEqual(self.probe(institutionChoice=packet, expectedKey='north'), 0)
        self.assertEqual(self.probe(institutionChoice=packet, expectedKey='south'), 2)
        self.assertEqual(self.probe(institutionChoice=packet, expectedKey='north', retired=True), 1)
        skip = dict(packet, result=dict(result, institution_key=None))
        self.assertEqual(self.probe(institutionChoice=skip, expectedKey=None), 0)

    def test_cancel_during_inbox_begin_retires_listener_without_opening_browser(self):
        from imperium.gmail_inbox import METADATA_SCOPE
        fields = dict(client_id='inbox-test.apps.googleusercontent.com',
                      redirect_uri='http://127.0.0.1:43123/gmail-metadata/oauth/callback',
                      response_type='code', scope='openid https://www.googleapis.com/auth/userinfo.email '+METADATA_SCOPE,
                      state='a'*43, code_challenge='b'*43, code_challenge_method='S256',
                      prompt='select_account consent')
        result = dict(profile='inbox-desktop-control-v1', generation=3, phase='awaiting-consent',
                      email=None, authorization_url='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(fields))
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='inbox-begin',
                      owner_generation=7, ok=True, reason=None, result=result)
        self.assertEqual(self.probe(cancelInboxBegin=packet), 0)

    def test_native_inbox_preview_checks_generation_and_drops_message_identity(self):
        row = dict(message_id='metadata-id', internal_date='2030-03-11T06:00:00.001000+00:00',
                   from_header='fixture@example.test', subject_header='Inbox fixture')
        value = dict(profile='gmail-inbox-header-preview-v1', generation=3, rows=[row],
                     listed_count=1, omitted_count=0, page_complete=True,
                     usable_complete=True, scope='inbox-header-preview')
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='inbox-read-headers',
                      owner_generation=7, ok=True, reason=None, result=value)
        self.assertEqual(self.probe(inboxReply=packet), 0)
        for override in (dict(generation=2), dict(listed_count=6), dict(rows=[dict(row, body='synthetic')])):
            self.assertEqual(self.probe(inboxReply=dict(packet, result=dict(value, **override))), 2)

    def test_messages_claim_returns_only_exact_wording_and_origin(self):
        result = dict(profile='messages-professor-review-v1', messages_origin='f'*32,
                      text='Email my professor that I cannot attend.')
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='messages-professor-claim',
                      owner_generation=7, ok=True, reason=None, result=result)
        self.assertEqual(self.probe(messagesClaim=packet), 0)
        for changed in (dict(messages_origin='bad'), dict(text=''), dict(route='private-route')):
            self.assertEqual(self.probe(messagesClaim=dict(packet, result=dict(result, **changed))), 2)

    def test_messages_origin_check_preserves_only_current_native_review_evidence(self):
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='messages-professor-check',
                      owner_generation=7, ok=True, reason=None)
        for current in (True, False):
            self.assertEqual(self.probe(messagesCheck=dict(packet, result={'current': current})), 0)
        self.assertEqual(self.probe(messagesCheck=dict(packet, result={'current': 1})), 2)

    def test_gmail_review_and_send_result_require_closed_shapes(self):
        review = dict(review_id='c'*32, sender='student@example.test',
                      recipient='professor@example.test', subject='ACCT', body='Question')
        self.assertEqual(self.probe(gmailReview=review, gmailOp='gmail-review'), 0)
        for changed in (dict(review_id='unknown'), dict(sender='missing-domain'),
                        dict(subject='Injected\nheader'), dict(extra='hidden')):
            self.assertEqual(self.probe(gmailReview=dict(review, **changed), gmailOp='gmail-review'), 1)
        for result in (dict(status='gmail-accepted', receipt='message-id'), dict(status='outcome-unknown')):
            self.assertEqual(self.probe(gmailReview=result, gmailOp='gmail-send'), 0)
        for result in (dict(status='gmail-accepted'), dict(status='gmail-accepted', receipt='<unsafe>'),
                       dict(status='outcome-unknown', receipt='message-id')):
            self.assertEqual(self.probe(gmailReview=result, gmailOp='gmail-send'), 1)
        self.assertEqual(self.probe(gmailReview=dict(status='delivered'), gmailOp='gmail-send'), 1)
        self.assertEqual(self.probe(gmailReview=dict(status='review-cleared'), gmailOp='gmail-cancel'), 0)

    def test_saved_gmail_private_result_does_not_admit_extra_fields_and_cancel_is_uncertain(self):
        status = dict(profile='gmail-storage-status-v1', generation=2, phase='connected',
                      email='student@example.test', subject='synthetic-subject',
                      client_id='test-client.apps.googleusercontent.com')
        self.assertEqual(self.probe(gmailReview=status, gmailOp='gmail-storage-status'), 0)
        for change in (dict(refresh='canary'), dict(subject=None), dict(client_id='arbitrary')):
            self.assertEqual(self.probe(gmailReview=dict(status, **change), gmailOp='gmail-storage-status'), 1)
        failure = dict(profile='owned-canvas-auth-response-v1', id=1, op='gmail-resume-sender',
                       owner_generation=7, ok=False, reason='auth-unavailable', result=None)
        self.assertEqual(self.probe(gmailStorageFailure=failure), 0)
        self.assertEqual(self.probe(gmailStorageFailure=failure, cancelled=True), 0)
        reconnect = dict(failure, ok=True, reason=None,
                         result=dict(profile='gmail-saved-reconnect-v1', generation=2))
        self.assertEqual(self.probe(gmailStorageReconnect=reconnect), 0)
        self.assertNotEqual(self.probe(gmailStorageReconnect=dict(reconnect,
            result=dict(profile='gmail-saved-reconnect-v1', generation=3))), 0)

    def test_cancel_waits_for_pending_review_then_clears_it_without_sending(self):
        review = dict(review_id='c'*32, sender='student@example.test',
                      recipient='professor@example.test', subject='ACCT', body='Question')
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='gmail-review',
                      owner_generation=7, ok=True, reason=None, result=review)
        self.assertEqual(self.probe(cancelPendingReview=packet), 0)

    def test_native_send_reply_reports_uncertainty_and_ignores_retired_requests(self):
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='gmail-send',
                      owner_generation=7, ok=True, reason=None,
                      result=dict(status='gmail-accepted', receipt='message-id'))
        self.assertEqual(self.probe(gmailPacket=packet, expectedStatus='gmail-accepted',
                                    expectedReceipt='message-id'), 0)
        self.assertEqual(self.probe(gmailPacket=packet, retired=True), 0)
        failed = dict(packet, ok=False, reason='auth-unavailable', result=None)
        self.assertEqual(self.probe(gmailPacket=failed, expectedStatus='outcome-unknown'), 0)

    def test_draft_recipient_requires_the_review_ticket_and_current_binding(self):
        binding = dict(owner=7, generation=2, origin=PUBLISHER['origin'], connection='owner-a', user='42')
        draft = dict(evidence=dict(binding=binding, ticket='a'*32,
                                   teachers=[dict(address='a@example.test'), dict(address=None)]),
                     binding=binding, ticket='a'*32, index=0)
        self.assertEqual(self.probe(draft=draft), 0)
        for changed in (dict(binding=dict(binding, generation=3)), dict(binding=dict(binding, user='43')),
                        dict(binding=dict(binding, connection='owner-b')), dict(ticket='b'*32),
                        dict(index=1), dict(index=-1), dict(index=9)):
            with self.subTest(changed=changed):
                self.assertEqual(self.probe(draft=dict(draft, **changed)), 1)

    def test_pdf_corroborates_only_exact_current_roster_address_and_returned_section(self):
        binding = dict(owner=7,generation=2,origin=PUBLISHER['origin'],connection='c'*32,user='42')
        roster = [dict(name='Fixture teacher',section_id='11',address='a@example.test'),
                  dict(name='Other teacher',section_id='12',address='b@example.test')]
        evidence = dict(binding=binding,ticket='a'*32,course='82',teachers=roster,student_sections=['11'])
        pdf = dict(profile='canvas-pdf-contact-candidates-v1',origin=PUBLISHER['origin'],
                   course_id='82',file_id='91',metadata_sha256='b'*64,content_sha256='c'*64,
                   recipient_verified=False,contacts=[dict(address='a@example.test',page=2,line=6),
                                                       dict(address='a@example.test',page=1,line=8),
                                                       dict(address='b@example.test',page=2,line=1)])
        proof = dict(file_id='91',metadata_sha256='b'*64,content_sha256='c'*64,section_id='11',page=1,line=8)
        fixture = dict(evidence=evidence,source=binding,pdf=pdf,binding=binding,ticket='a'*32,index=0,expected=proof)
        self.assertEqual(self.probe(pdfJoin=fixture),0)
        for fields in (dict(index=1),dict(retired=True),dict(ticket='9'*32),
                       dict(binding=dict(binding,generation=3)),dict(binding=dict(binding,user='43')),
                       dict(source=dict(binding,owner=8)),dict(source=dict(binding,connection='d'*32)),
                       dict(pdf=dict(pdf,course_id='83')),dict(pdf=dict(pdf,origin='https://other.example.test')),
                       dict(pdf=dict(pdf,recipient_verified=True)),dict(pdf=dict(pdf,metadata_sha256='wrong')),
                       dict(pdf=dict(pdf,contacts=[dict(address='unlisted@example.test',page=1,line=1)])),
                       dict(pdf=dict(pdf,contacts=[dict(address='a@example.test',page=True,line=1)])),
                       dict(evidence=dict(evidence,student_sections=[])),
                       dict(evidence=dict(evidence,teachers=roster+[dict(roster[0],name='Duplicate')]))):
            with self.subTest(fields=fields):
                self.assertEqual(self.probe(pdfJoin=dict(fixture,**fields,expected=None)),0)

    def test_bound_gmail_decline_is_visible_without_reopening_authorization(self):
        result = dict(profile='gmail-desktop-control-v1', generation=1, phase='consent-declined', email=None)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='gmail-status',
                      owner_generation=7, ok=True, reason=None, result=result)
        self.assertEqual(self.probe(gmailStatus=packet), 0)
        self.assertEqual(self.probe(gmailStatus=dict(packet, result=dict(result, email='a@example.test'))), 2)

    def test_gmail_browser_url_is_closed_to_google_send_and_exact_loopback(self):
        from imperium.gmail_authorization import SCOPES

        params = dict(client_id='synthetic.apps.googleusercontent.com',
            redirect_uri='http://127.0.0.1:43210/gmail/oauth/callback',
            response_type='code', scope=' '.join(SCOPES), state='s'*43, code_challenge='p'*43,
            code_challenge_method='S256', access_type='offline', prompt='select_account consent')

        def result(**changes):
            return dict(profile='gmail-desktop-control-v1', generation=1, phase='awaiting-consent',
                        email=None, authorization_url='https://accounts.google.com/o/oauth2/v2/auth?'
                        + urlencode(dict(params, **changes)))

        self.assertEqual(self.probe(gmail=result()), 0)
        for value in (result(redirect_uri='https://elsewhere.example/gmail/oauth/callback'),
                      result(scope=' '.join(SCOPES) + ' profile'),
                      dict(result(), authorization_url=result()['authorization_url'].replace(
                          'accounts.google.com', 'elsewhere.example'))):
            self.assertEqual(self.probe(gmail=value), 1)

    def test_valid_begin_survives_newer_lifecycle_id_and_fragmented_coalesced_input(self):
        self.assertEqual(self.probe([begin()]*25, fragment=True), 0)

    def test_retired_begin_cannot_present_after_invalidation(self):
        self.assertEqual(self.probe([begin()], retired=True), 1)

    def test_wrong_owner_operation_or_generation_fails_closed(self):
        for packet in (dict(begin(),owner_generation=8), dict(begin(),op='status'),
                       dict(begin(),result=dict(begin()['result'],generation=2))):
            with self.subTest(packet=packet):
                self.assertEqual(self.probe([packet]), 2)

    def test_unreviewed_redirect_scope_and_duplicate_query_are_refused(self):
        duplicate = begin()
        duplicate['result']['authorization_url'] += '&client_id=1234'
        for packet in (begin(redirect_uri='https://other.example.test/oauth/canvas'),
                       begin(scope='write'), duplicate):
            self.assertEqual(self.probe([packet]), 2)

    def test_school_sign_in_review_checks_the_owned_context_before_status(self):
        context = dict(profile='owned-canvas-auth-context-v1', owner_generation=7, publisher=PUBLISHER)
        packet = dict(profile='owned-canvas-auth-response-v1', id=1, op='context',
                      owner_generation=None, ok=True, reason=None, result=context)
        self.assertEqual(self.probe(schoolSignInContext=packet, expectedOrigin=PUBLISHER['origin']), 0)
        self.assertEqual(self.probe(
            schoolSignInContext=packet, expectedOrigin='https://other.example.test',
            expectedFeedback='The selected Canvas school changed. Open Account Setup to review the current school.',
        ), 0)

    def test_context_rejects_unexpected_fields_and_non_https_publisher(self):
        context = dict(profile='owned-canvas-auth-context-v1',owner_generation=7,publisher=PUBLISHER)
        self.assertEqual(self.probe(context=context),0)
        gmail = dict(profile='owned-gmail-auth-context-v1', owner_generation=7)
        self.assertEqual(self.probe(context=gmail),0)
        self.assertEqual(self.probe(context=dict(gmail, publisher=PUBLISHER)),1)
        self.assertEqual(self.probe(context=dict(context,access_token='synthetic')),1)
        self.assertEqual(self.probe(context=dict(context,publisher=dict(PUBLISHER,callback='http://other.example.test/x'))),1)

    def test_oversized_partial_line_fails_closed(self):
        self.assertEqual(self.probe(oversized=True),2)

    def test_callback_requires_current_exact_session_and_is_consumed_once(self):
        url=PUBLISHER['callback']+'?code=synthetic&state=synthetic'
        self.assertEqual(self.probe(callback=url,expectedOperation='callback'),0)
        self.assertEqual(self.probe(callback=url,wrongSession=True),0)
        self.assertEqual(self.probe(callback=url,retired=True),0)

    def test_callback_destination_mismatch_cancels_without_forwarding(self):
        self.assertEqual(self.probe(callback='https://other.example.test/oauth/canvas?code=synthetic',
                                    expectedOperation='cancel'),0)

    def test_tutor_result_matches_native_review_and_retires_on_cancel(self):
        result=dict(profile='canvas-tutoring-text-v1',origin=PUBLISHER['origin'],course_id='82',
                    assignment_id='11',resource_sha256='a'*64,locator='/description',
                    text='Show your work.',omitted_link_destinations=0)
        packet=dict(profile='owned-canvas-auth-response-v1',id=1,op='tutor',
                    owner_generation=7,ok=True,reason=None,result=result)
        self.assertEqual(self.probe(tutor=packet),0)
        self.assertEqual(self.probe(tutor=packet,cancelTutor=True),1)
        self.assertEqual(self.probe(tutor=dict(packet,result=dict(result,assignment_id='12'))),2)
        self.assertEqual(self.probe(tutor=dict(packet,result=dict(result,access_token='synthetic'))),2)
