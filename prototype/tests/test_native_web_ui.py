"""Actual compiled native UI-delegate ownership/cancellation; no displayed panels."""
import json,subprocess,tempfile,unittest
from pathlib import Path
from tools.build_native_shell import ROOT

DRIVER=r'''
#define main imperium_app_main
#include NATIVE_SOURCE
#undef main
#define CHECK(test) if(!(test)){fprintf(stderr,"fixture check failed line %d\n",__LINE__);return 1;}
@interface FakeOrigin:NSObject
@property NSString *protocol,*host;
@property NSInteger port;
@end
@implementation FakeOrigin @end
@interface FakeFrame:NSObject
@property FakeOrigin *securityOrigin;
@property(getter=isMainFrame) BOOL mainFrame;
@end
@implementation FakeFrame @end
@interface FakeView:NSObject
@property id navigationDelegate,UIDelegate;
@property BOOL stopped,removed;
@property NSInteger loads;
@end
@implementation FakeView
- (void)stopLoading {self.stopped=YES;}
- (void)removeFromSuperview {self.removed=YES;}
- (void)loadRequest:(NSURLRequest *)request {self.loads++;}
@end
@interface FakeAction:NSObject
@property NSInteger navigationType;
@property FakeFrame *sourceFrame;
@property NSURLRequest *request;
@end
@implementation FakeAction @end
int main(int argc,const char **argv){@autoreleasepool{
    Shell *shell=[Shell new];FakeView *fake=[FakeView new];WKWebView *view=(WKWebView *)fake;shell.chat=view;shell.runtimeURL=@"http://127.0.0.1:12345/";
    FakeOrigin *origin=[FakeOrigin new];origin.protocol=@"http";origin.host=@"127.0.0.1";origin.port=12345;
    FakeFrame *f=[FakeFrame new];f.securityOrigin=origin;f.mainFrame=YES;WKFrameInfo *frame=(WKFrameInfo *)f;
    NSString *mode=argc>1?[NSString stringWithUTF8String:argv[1]]:@"";
    __block NSInteger calls=0;__block id observed=@"not-called";
    if([mode isEqual:@"origin"]){
        CHECK([shell currentPage:view frame:frame]);origin.host=@"example.com";CHECK(![shell currentPage:view frame:frame]);origin.host=@"127.0.0.1";
        CHECK(![shell currentPage:(WKWebView *)[FakeView new] frame:frame]);shell.failed=YES;CHECK(![shell currentPage:view frame:frame]);shell.failed=NO;
        shell.quitting=YES;CHECK(![shell currentPage:view frame:frame]);shell.quitting=NO;shell.runtimeURL=@"https://example.com/";CHECK(![shell currentPage:view frame:frame]);return 0;
    }
    if([mode isEqual:@"denials"]){
        origin.host=@"example.com";__block NSInteger alerts=0,confirms=0,prompts=0,files=0;
        [shell webView:view runJavaScriptAlertPanelWithMessage:@"synthetic" initiatedByFrame:frame completionHandler:^{alerts++;}];
        [shell webView:view runJavaScriptConfirmPanelWithMessage:@"synthetic" initiatedByFrame:frame completionHandler:^(BOOL result){if(!result)confirms++;}];
        [shell webView:view runJavaScriptTextInputPanelWithPrompt:@"synthetic" defaultText:@"PRIVATE_CANARY" initiatedByFrame:frame completionHandler:^(NSString *result){if(!result)prompts++;}];
        [shell webView:view runOpenPanelWithParameters:(WKOpenPanelParameters *)[NSObject new] initiatedByFrame:frame completionHandler:^(NSArray *result){if(!result)files++;}];
        CHECK(alerts==1 && confirms==1 && prompts==1 && files==1 && !shell.pageReply);return 0;
    }
    if([mode isEqual:@"windows"]){
        FakeAction *action=[FakeAction new];action.navigationType=WKNavigationTypeLinkActivated;action.sourceFrame=f;action.request=[NSURLRequest requestWithURL:[NSURL URLWithString:@"http://127.0.0.1:12345/second"]];
        CHECK(![shell webView:view createWebViewWithConfiguration:(WKWebViewConfiguration *)[NSObject new] forNavigationAction:(WKNavigationAction *)action windowFeatures:(WKWindowFeatures *)[NSObject new]]);CHECK(fake.loads==1);
        action.navigationType=WKNavigationTypeOther;[shell webView:view createWebViewWithConfiguration:(WKWebViewConfiguration *)[NSObject new] forNavigationAction:(WKNavigationAction *)action windowFeatures:(WKWindowFeatures *)[NSObject new]];CHECK(fake.loads==1);
        action.navigationType=WKNavigationTypeLinkActivated;action.request=[NSURLRequest requestWithURL:[NSURL URLWithString:@"https://example.com/"]];[shell webView:view createWebViewWithConfiguration:(WKWebViewConfiguration *)[NSObject new] forNavigationAction:(WKNavigationAction *)action windowFeatures:(WKWindowFeatures *)[NSObject new]];CHECK(fake.loads==1);return 0;
    }
    PageReply *reply=[shell beginPage:view frame:frame reply:^(id value){calls++;observed=value;}];CHECK(reply && shell.pageReply==reply && calls==0);
    if([mode isEqual:@"once"]){[shell finishPage:reply view:view frame:frame value:@"synthetic exact reply"];[reply resolve:@"LATE_CANARY"];CHECK(calls==1 && [observed isEqual:@"synthetic exact reply"] && !shell.pageReply);return 0;}
    if([mode isEqual:@"stop"] || [mode isEqual:@"quit"]){fake.navigationDelegate=shell;fake.UIDelegate=shell;if([mode isEqual:@"quit"])[shell quit:nil];else[shell discardChat];[reply resolve:@"LATE_CANARY"];CHECK(calls==1 && !observed && !shell.chat && !shell.pageReply && !fake.navigationDelegate && !fake.UIDelegate && fake.stopped && fake.removed);return 0;}
    if([mode isEqual:@"navigate"]){[shell webView:view didStartProvisionalNavigation:(WKNavigation *)[NSObject new]];[shell finishPage:reply view:view frame:frame value:@"LATE_CANARY"];CHECK(calls==1 && !observed && !shell.pageReply && shell.chat==view && !fake.removed);return 0;}
    if([mode isEqual:@"changed"]){shell.runtimeURL=@"http://127.0.0.1:23456/";[shell finishPage:reply view:view frame:frame value:@"LATE_CANARY"];CHECK(calls==1 && !observed && !shell.pageReply);return 0;}
    if([mode isEqual:@"busy"]){__block NSInteger second=0;PageReply *other=[shell beginPage:view frame:frame reply:^(id value){if(!value)second++;}];CHECK(!other && second==1 && shell.pageReply==reply);[shell finishPage:reply view:view frame:frame value:@YES];CHECK(calls==1 && [observed boolValue] && !shell.pageReply);return 0;}
    return 2;
}}
'''

class NativeWebUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='imperium-native-web-ui-');cls.addClassCleanup(cls.temp.cleanup)
        root=Path(cls.temp.name);cls.driver=root/'driver';source=root/'driver.m'
        source.write_text(DRIVER.replace('NATIVE_SOURCE',json.dumps(str(ROOT/'native_app/ImperiumShell.m'))))
        subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Werror','-DREVIEW_SHA="synthetic"','-DBOOT_SHA="synthetic"','-DCOMPLETE_SHA="synthetic"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',str(source),'-o',str(cls.driver)],check=True,capture_output=True,timeout=30)
    def run_case(self,name):
        result=subprocess.run([str(self.driver),name],capture_output=True,timeout=3)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_owned_origin_and_current_view_are_required(self):self.run_case('origin')
    def test_all_foreign_dialog_callbacks_return_default_once(self):self.run_case('denials')
    def test_reply_is_exact_and_one_shot(self):self.run_case('once')
    def test_stop_cancels_pending_reply_and_clears_both_delegates(self):self.run_case('stop')
    def test_quit_cancels_pending_page_reply_before_termination(self):self.run_case('quit')
    def test_navigation_cancels_pending_page_reply(self):self.run_case('navigate')
    def test_changed_runtime_origin_discards_late_reply(self):self.run_case('changed')
    def test_second_page_request_does_not_replace_pending_owner(self):self.run_case('busy')
    def test_only_user_link_to_same_origin_loads_in_existing_view(self):self.run_case('windows')

if __name__=='__main__':unittest.main()
