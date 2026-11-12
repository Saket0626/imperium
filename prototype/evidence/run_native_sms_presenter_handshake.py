"""Exercise the uninstalled presenter with a disposable synthetic SMS relay."""
import hashlib
import json
import socket
import select
import subprocess
import sys
import tempfile
import threading
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from imperium.native_web import serve_sms_pilot_mailbox_once
from imperium.source_release import build_source_release
from imperium.text_channel import SmsPilotBinding
from tools.build_native_shell import build
from tests.test_native_build import pins
raw=json.dumps(dict(format="imperium-twilio-pilot-v1",profile="synthetic",account="AC"+"a"*32,
 user_number="+12025550101",service_number="+12025550102",
 inbound_url="https://pilot.example.test/inbound",delivery_url="https://pilot.example.test/delivery"),sort_keys=True).encode()
pin=hashlib.sha256(raw).hexdigest()
options = sys.argv[1:]
current_test_inputs = "--current-test-inputs" in options
if current_test_inputs:
    options = [option for option in options if option != "--current-test-inputs"]
approve = options == ["--approve-synthetic"]
opt_out = options == ["--opt-out-during-review"]
stop_during_setup = options == ["--stop-during-setup"]
assert approve or opt_out or stop_during_setup or not options, "unknown probe option"
binding = SmsPilotBinding.read(raw, pin)
outbound = "SM" + "d" * 32

harness=r'''
static BOOL containsText(NSView *view, NSString *text) {
    if ([view isKindOfClass:NSTextField.class] && [[(NSTextField *)view stringValue] isEqual:text]) return YES;
    for (NSView *child in view.subviews) if (containsText(child,text)) return YES;
    return NO;
}
static NSString *const replyBody = @"Synthetic reply, line one.\nLine two.";
static NSString *const revisedReply = @"Revised synthetic reply.\nNew second line.";

@interface SMSProbeShell : Shell
@property NSInteger probePhase, setupStep;
@property BOOL reviewingRevision, setupRecovered;
@end
@implementation SMSProbeShell
- (void)presentSMSSetup:(NSDictionary *)result operation:(NSString *)op {
    NSString *status=result[@"status"];
    if (STOP_DURING_SETUP && [op isEqual:@"sms-link-enable"] && self.setupStep==5 &&
        !self.setupRecovered && [status isEqual:@"texting-refused"]) {
        self.setupRecovered=YES;
        self.setupStep=1;
        [super presentSMSSetup:result operation:op];
        return;
    }
    if ([op isEqual:@"sms-link-enable"] && self.setupStep==5 && [status isEqual:@"texting-enabled"]) {
        [super presentSMSSetup:result operation:op];
        return;
    }
    NSArray *expected=@[@"texting-link-unavailable",@"texting-link-unavailable",@"texting-link-pending",
                        @"texting-link-proved",@"texting-link-proved"];
    if (self.setupStep>=expected.count || ![status isEqual:expected[self.setupStep]]) {
        fprintf(stdout,"Unexpected setup response at step %ld: %s %s\n",
            (long)self.setupStep,op.UTF8String,status.UTF8String);
        fflush(stdout);
        exit(4);
    }
    NSInteger step=self.setupStep++;
    [super presentSMSSetup:result operation:op];
    if (!self.canvasSheet || self.window.attachedSheet != self.canvasSheet) exit(5);
    if (STOP_DURING_SETUP && step==4 && !self.setupRecovered) {
        NSWindow *sheet=self.canvasSheet;
        self.probePhase=7;
        puts("Native consent approval is open"); fflush(stdout);
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
            if (getchar()!='y') exit(27);
            dispatch_async(dispatch_get_main_queue(),^{
                if (self.window.attachedSheet!=sheet) exit(28);
                self.probePhase=3;
                [self.window endSheet:sheet returnCode:NSAlertSecondButtonReturn];
            });
        });
        return;
    }
    if (step==2) {
        self.probePhase=7;
        puts([result[@"message"] UTF8String]); fflush(stdout);
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
            if (getchar()!='y') exit(9);
            dispatch_async(dispatch_get_main_queue(),^{self.probePhase=3;});
        });
    }
    [self.window endSheet:self.canvasSheet returnCode:(step==1 || step==4) ?
        NSAlertSecondButtonReturn : NSAlertFirstButtonReturn];
}
- (void)confirmSMSReply:(NSDictionary *)review {
    NSString *expectedBody=self.reviewingRevision ? revisedReply : replyBody;
    if (self.probePhase!=10 || ![review[@"body"] isEqual:expectedBody]) exit(10);
    [super confirmSMSReply:review];
    NSWindow *sheet=self.canvasSheet;
    NSString *preview=[@"From: +12025550102\nTo: +12025550101\n\n" stringByAppendingString:expectedBody];
    if (!sheet || self.window.attachedSheet!=sheet ||
        !containsText(sheet.contentView,@"Send this exact SMS?") ||
        !containsText(sheet.contentView,preview)) exit(11);
    self.probePhase=OPT_OUT_DURING_REVIEW ? 7 : 11;
    if (OPT_OUT_DURING_REVIEW) {
        puts("Native review is open"); fflush(stdout);
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
            if (getchar()!='y') exit(18);
            dispatch_async(dispatch_get_main_queue(),^{
                if (self.window.attachedSheet!=sheet) exit(19);
                self.probePhase=11;
                [self.window endSheet:sheet returnCode:NSAlertSecondButtonReturn];
            });
        });
        return;
    }
    [self.window endSheet:sheet returnCode:self.reviewingRevision ? NSAlertSecondButtonReturn : NSAlertFirstButtonReturn];
}
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [super applicationDidFinishLaunching:notification];
    [self.window orderOut:nil];
    [NSTimer scheduledTimerWithTimeInterval:0.05 repeats:YES block:^(NSTimer *timer){
        if (self.failed) exit(2);
        if (self.probePhase==0 && self.startButton.enabled && !self.awaiting) {
            self.probePhase=1;
            [self startReviewed];
        } else if (self.probePhase==1 && self.runtimeURL && !self.awaiting) {
            self.probePhase=2;
            puts(self.runtimeURL.UTF8String); fflush(stdout);
            [self open:nil];
        } else if (self.probePhase==2 && self.chat && !self.chat.loading) {
            self.probePhase=3;
            [self.chat evaluateJavaScript:@"document.querySelector('#setup-sms').click()" completionHandler:^(id result, NSError *error){
                if (error) exit(6);
            }];
        } else if (self.probePhase==3 && self.chat) {
            self.probePhase=4;
            [self.chat evaluateJavaScript:@"document.querySelector('#setup-sms-feedback').textContent" completionHandler:^(id result, NSError *error){
                if (error) exit(7);
                BOOL enabled=self.setupStep==5;
                NSString *expected=enabled ? @"Texting is enabled" :
                    self.setupStep==3 ? @"After texting the code" :
                    self.setupRecovered && self.setupStep==1 ?
                        @"SMS setup could not be completed. Reopen Manage SMS to check the current status. If verification is no longer current, choose Show code for a new one." :
                        @"SMS setup closed.";
                if (![result isKindOfClass:NSString.class] || ![result hasPrefix:expected]) {self.probePhase=3;return;}
                NSString *check=@"const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Imperium-Session':document.querySelector('meta[name=imperium-session]').content},body:JSON.stringify({cmd:'texting-status'})});return (await response.json()).status;";
                [self.chat callAsyncJavaScript:check arguments:@{} inFrame:nil inContentWorld:WKContentWorld.pageWorld
                              completionHandler:^(id status, NSError *failure){
                    if (failure || ![status isEqual:enabled ? @"texting-enabled" : @"texting-disabled"]) exit(8);
                    if (enabled) {
                        puts("SMS enabled after separate confirmation"); fflush(stdout);
                        self.probePhase=7;
                        dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
                            if (getchar()!='y') exit(12);
                            dispatch_async(dispatch_get_main_queue(),^{
                                self.probePhase=8;
                                NSString *openInbox=@"const button=document.querySelector('#setup-open-sms-inbox');"
                                    "if (button.hidden || document.body.textContent.includes('Synthetic question for review.')) return false;"
                                    "button.click(); return true;";
                                [self.chat callAsyncJavaScript:openInbox arguments:@{} inFrame:nil inContentWorld:WKContentWorld.pageWorld
                                              completionHandler:^(id opened, NSError *failure){
                                    if (failure || ![opened boolValue]) exit(22);
                                }];
                            });
                        });
                    } else {
                        if (self.setupStep==4) puts("Verification alone left consent off");
                        if (self.setupRecovered && self.setupStep==1) puts("Retired consent approval refused");
                        self.probePhase=3;
                        [self.chat evaluateJavaScript:@"document.querySelector('#setup-sms').click()" completionHandler:nil];
                    }
                }];
            }];
        } else if (self.probePhase==8) {
            self.probePhase=10;
            NSString *script=@"const field=document.querySelector('textarea[aria-label=\"SMS reply\"]');"
                "if (!field || !field.closest('.chat-assistant')?.textContent.includes('Synthetic question for review.')) return false;"
                "field.value=body; field.form.requestSubmit(); return true;";
            [self.chat callAsyncJavaScript:script arguments:@{@"body":self.reviewingRevision ? revisedReply : replyBody} inFrame:nil inContentWorld:WKContentWorld.pageWorld
                          completionHandler:^(id found, NSError *failure){
                if (failure) exit(13);
                if (![found boolValue]) self.probePhase=8;
            }];
        } else if (self.probePhase==11) {
            self.probePhase=12;
            NSString *script=@"const notice=optedOut ? 'Texting is off for this phone.' : approved ? 'The SMS provider accepted the reply. Delivery is unconfirmed.' : 'SMS reply canceled.';"
                "if (!document.body.textContent.includes(notice)) return false;"
                "const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json',"
                "'X-Imperium-Session':document.querySelector('meta[name=imperium-session]').content},"
                "body:JSON.stringify({cmd:'texting-inbox'})});"
                "const data=await response.json();"
                "if (optedOut) return data.status==='texting-disabled' && !document.body.textContent.includes('Synthetic question for review.') && !document.querySelector('textarea[aria-label=\"SMS reply\"]');"
                "if (data.messages?.length!==1 || (approved ? data.messages[0].reply_status!=='texting-provider-accepted' : Boolean(data.messages[0].reply_status))) throw new Error('unexpected reply status');"
                "if (approved) return true;"
                "const field=document.querySelector('textarea[aria-label=\"SMS reply\"]');"
                "return Boolean(field && !field.disabled && field.value===body && !field.form.querySelector('button').disabled);";
            [self.chat callAsyncJavaScript:script arguments:@{@"approved":@(self.reviewingRevision), @"optedOut":@(OPT_OUT_DURING_REVIEW), @"body":replyBody} inFrame:nil inContentWorld:WKContentWorld.pageWorld
                          completionHandler:^(id settled, NSError *failure){
                if (failure) exit(14);
                if (![settled boolValue]) {self.probePhase=11;return;}
                if (APPROVE_SYNTHETIC && !self.reviewingRevision) {
                    if (self.window.attachedSheet) exit(20);
                    puts("First review canceled and editor restored"); fflush(stdout);
                    dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
                        if (getchar()!='y') exit(21);
                        dispatch_async(dispatch_get_main_queue(),^{
                            self.reviewingRevision=YES;
                            self.probePhase=8;
                        });
                    });
                    return;
                }
                if (self.reviewingRevision) {
                    puts("Provider accepted; delivery unconfirmed"); fflush(stdout);
                    dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT,0),^{
                        if (getchar()!='y') exit(15);
                        dispatch_async(dispatch_get_main_queue(),^{self.probePhase=13;});
                    });
                    return;
                }
                puts(OPT_OUT_DURING_REVIEW ? "Opt-out refused pending approval and cleared chat context" : "Exact native reply reviewed and canceled"); fflush(stdout);
                self.probePhase=5;
                [self stop:nil];
            }];
        } else if (self.probePhase==13) {
            self.probePhase=14;
            [self.chat evaluateJavaScript:@"[...document.querySelectorAll('button')].find(button=>button.textContent==='Check SMS delivery status').click()" completionHandler:^(id value, NSError *error){
                if (error) exit(16);
                self.probePhase=15;
            }];
        } else if (self.probePhase==15) {
            self.probePhase=16;
            [self.chat evaluateJavaScript:@"document.body.textContent.includes('The SMS provider reported delivery.') && ![...document.querySelectorAll('button')].some(button=>button.textContent==='Check SMS delivery status')" completionHandler:^(id value, NSError *error){
                if (error) exit(17);
                if (![value boolValue]) {self.probePhase=15;return;}
                puts("Delivery displayed after separate reconciliation"); fflush(stdout);
                self.probePhase=5;
                [self stop:nil];
            }];
        } else if (self.probePhase==5 && !self.runtimeURL && !self.awaiting && self.startButton.enabled) {
            self.probePhase=6;
            [timer invalidate];
            [NSApp terminate:nil];
        }
    }];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,12*NSEC_PER_SEC),dispatch_get_main_queue(),^{exit(3);});
}
@end
int main(void) {
 @autoreleasepool {
    NSApplication *app=NSApplication.sharedApplication;
    SMSProbeShell *delegate=[SMSProbeShell new];
    app.delegate=delegate;
    [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [app run];
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory() as td:
    root=Path(td).resolve()
    release=root/"release"
    build_source_release(release,root/"config","https://canvas.example.test",sms_pilot_sha256=pin)
    record_sha=hashlib.sha256((release/"release.json").read_bytes()).hexdigest()
    app=root/"Preview.app"
    if current_test_inputs:
        from tools.build_native_shell import SOURCE_FILES
        # Current-byte hashes for this disposable probe only. Historical pins remain intact.
        test_pins = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE_FILES}
        print("Using current-byte inputs for a disposable synthetic test")
    else:
        test_pins = pins()
    record=build(app,release,record_sha,root/"state",test_pins)
    resources=app/"Contents/Resources"
    boot_sha=hashlib.sha256((resources/"bootstrap.py").read_bytes()).hexdigest()
    source=(ROOT / "native_app/ImperiumShell.m").read_text().split("int main(int argc,const char **argv)",1)[0]
    probe=root/"probe.m";probe.write_text(source+harness)
    binary=app/"Contents/MacOS/ImperiumShell"
    subprocess.run(["/usr/bin/xcrun","clang","-fobjc-arc","-fblocks",
        f'-DREVIEW_SHA="{record["review_sha256"]}"',f'-DBOOT_SHA="{boot_sha}"',
        f'-DCOMPLETE_SHA="{record["completion_sha256"]}"',
        *[x for framework in ("Cocoa","WebKit","AuthenticationServices","Security","LocalAuthentication") for x in ("-framework",framework)],
        f"-DAPPROVE_SYNTHETIC={int(approve)}",f"-DOPT_OUT_DURING_REVIEW={int(opt_out)}",
        f"-DSTOP_DURING_SETUP={int(stop_during_setup)}",str(probe),"-o",str(binary)],check=True,timeout=30)
    refused = subprocess.run([str(binary), "--reviewed-sms-mailbox"], stderr=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, timeout=8)
    assert refused.returncode == 2 and not refused.stdout and not (root / "state").exists()
    owner, child=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
    owner.settimeout(10)
    attempts=[]
    def submit(**fields):
        attempts.append(fields)
        assert approve, "unexpected submission"
        return SimpleNamespace(account_sid=binding.account, from_=binding.service_number, to=binding.user_number,
                               direction="outbound-api", sid=outbound)
    mailbox_errors = []
    def serve_mailbox():
        try:
            serve_sms_pilot_mailbox_once(owner, raw, pin, create=submit)
        except Exception as error:
            mailbox_errors.append(error)

    with owner,child,subprocess.Popen([str(binary),"--reviewed-sms-mailbox"],stderr=child,stdout=subprocess.PIPE,stdin=subprocess.PIPE,bufsize=0) as process:
        worker=None
        try:
            worker=threading.Thread(target=serve_mailbox,daemon=True)
            worker.start()
            def line():
                assert select.select([process.stdout], [], [], 10)[0], "presenter output timed out"
                return process.stdout.readline().strip()

            assert line().startswith(b"http://127.0.0.1:")
            challenge = line().decode()
            inbound, webhook = binding.connect(root / "state", validate=lambda url, fields, sig: sig == "synthetic",
                                         create=submit, fetch=lambda sid: None, authorize=lambda **fields: False)
            assert inbound.receive((binding.inbound_url, {
                "AccountSid": binding.account, "From": binding.user_number, "To": binding.service_number,
                "MessageSid": "SM" + "b" * 32, "NumMedia": "0", "Body": challenge,
            }, "synthetic")) == "link-proved"
            process.stdin.write(b"y")
            assert line() == b"Verification alone left consent off"
            if stop_during_setup:
                assert line() == b"Native consent approval is open"
                base = {"AccountSid": binding.account, "From": binding.user_number,
                        "To": binding.service_number, "NumMedia": "0"}
                assert inbound.receive((binding.inbound_url, {
                    **base, "MessageSid": "SM" + "e" * 32, "OptOutType": "STOP",
                }, "synthetic")) == "opted-out"
                process.stdin.write(b"y")
                assert line() == b"Retired consent approval refused"
                assert inbound.consent_status() == "texting-disabled"
                fresh_challenge = line().decode()
                assert fresh_challenge.startswith("IMPERIUM LINK ") and fresh_challenge != challenge
                assert inbound.receive((binding.inbound_url, {
                    **base, "MessageSid": "SM" + "f" * 32, "Body": fresh_challenge,
                }, "synthetic")) == "link-proved"
                process.stdin.write(b"y")
                assert line() == b"Verification alone left consent off"
            assert line() == b"SMS enabled after separate confirmation"
            assert inbound.receive((binding.inbound_url, {
                "AccountSid": binding.account, "From": binding.user_number, "To": binding.service_number,
                "MessageSid": "SM" + "c" * 32, "NumMedia": "0", "Body": "Synthetic question for review.",
            }, "synthetic")) == "accepted"
            process.stdin.write(b"y")
            if opt_out:
                assert line() == b"Native review is open"
                assert not attempts
                assert inbound.receive((binding.inbound_url, {
                    "AccountSid": binding.account, "From": binding.user_number, "To": binding.service_number,
                    "MessageSid": "SM" + "e" * 32, "NumMedia": "0", "Body": "STOP",
                }, "synthetic")) == "opted-out"
                process.stdin.write(b"y")
            if approve:
                assert line() == b"First review canceled and editor restored"
                assert not attempts
                process.stdin.write(b"y")
                assert line() == b"Provider accepted; delivery unconfirmed"
                submission, = attempts
                assert (submission["from_"], submission["to"], submission["body"]) == (
                    binding.service_number, binding.user_number, "Revised synthetic reply.\nNew second line.")
                callback = urlsplit(submission["status_callback"])

                def delivery(status, signature="synthetic"):
                    body = urlencode({"AccountSid": binding.account, "From": binding.service_number,
                                      "To": binding.user_number, "MessageSid": outbound,
                                      "MessageStatus": status}).encode("ascii")
                    statuses = []
                    response = webhook({"PATH_INFO": callback.path, "QUERY_STRING": callback.query,
                                        "REQUEST_METHOD": "POST",
                                        "CONTENT_TYPE": "application/x-www-form-urlencoded",
                                        "CONTENT_LENGTH": str(len(body)), "HTTP_X_TWILIO_SIGNATURE": signature,
                                        "wsgi.input": BytesIO(body)},
                                       lambda code, headers: statuses.append(code))
                    assert b"".join(response) == b""
                    return statuses[0]

                assert delivery("delivered", "wrong") == "403 Forbidden"
                assert delivery("sent") == "204 No Content"
                assert inbound.inbox()["messages"][0]["reply_status"] == "texting-provider-accepted"
                assert delivery("delivered") == "204 No Content"
                assert delivery("delivered") == "204 No Content"
                assert delivery("undelivered") == "403 Forbidden"
                assert inbound.inbox()["messages"][0]["reply_status"] == "texting-delivered"
                process.stdin.write(b"y")
            stdout,_=process.communicate(timeout=15)
            assert process.returncode==0,(process.returncode,stdout)
            expected = b"Delivery displayed after separate reconciliation" if approve else b"Exact native reply reviewed and canceled"
            if opt_out:
                expected = b"Opt-out refused pending approval and cleared chat context"
            assert expected in stdout,stdout
            assert len(attempts) == int(approve)
            worker.join(3)
            assert not worker.is_alive()
            assert not mailbox_errors, mailbox_errors
            print("PASS: missing mailbox refused, presenter ready, synthetic verification and separate consent, clean stop")
            if stop_during_setup:
                print("PASS: STOP invalidated the open approval and fresh verification recovered")
            print("PASS:", expected.decode(), f"({len(attempts)} synthetic submissions)")
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
