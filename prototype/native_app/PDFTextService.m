#import "PDFTextXPC.h"
#import "PDFTextSupervisor.h"
#import <sys/resource.h>
#import <Security/Security.h>
#import <unistd.h>

@interface PDFSession : NSObject <ImperiumPDFTextProtocol>
@property NSData *nonce;
@property BOOL prepared;
@property BOOL used;
@property BOOL running;
@property BOOL cancelled;
@property NSXPCConnection *connection;
- (void)retire;
@end
@implementation PDFSession
- (void)retire {
    BOOL active;@synchronized(self){self.cancelled=YES;active=self.running;}
    if(!active)_exit(0);
}
- (void)prepare:(NSData *)nonce reply:(void (^)(NSData *))reply {
    @synchronized(self) {
        if (self.prepared || self.used || ![nonce isKindOfClass:NSData.class] || nonce.length != 32) { reply([NSData data]); return; }
        self.nonce = [nonce copy]; self.prepared = YES;
        reply(self.nonce);
    }
}
- (void)extract:(NSData *)content nonce:(NSData *)nonce reply:(void (^)(NSData *))reply {
    @synchronized(self) {
        if (!self.prepared || self.used || ![self.nonce isEqual:nonce]) { reply([NSData data]); return; }
        self.used = YES; self.nonce = nil; self.running = YES;
    }
    NSData *snapshot = [content copy];NSData *ticket=[nonce copy];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
        NSURL *worker=[NSBundle.mainBundle.bundleURL URLByAppendingPathComponent:@"Contents/Helpers/PDFTextWorker"];
        NSString *rule=NSBundle.mainBundle.infoDictionary[@"ImperiumWorkerRequirement"];
        PDFSupervisionLimits limits={1.25,256*1024*1024};
        id<ImperiumPDFOwnerMonitor> owner=[self.connection remoteObjectProxyWithErrorHandler:^(NSError *error){}];
        PDFSupervisionReason reason;uint64_t peak=0;
        NSData *result=ImperiumSupervisePDFWithMeter(snapshot,worker,rule,limits,^BOOL{
            @synchronized(self){return self.cancelled;}
        },^BOOL(pid_t process,uint64_t *bytes){
            __block BOOL ok=NO;__block uint64_t observed=0;dispatch_semaphore_t ready=dispatch_semaphore_create(0);
            [owner footprint:process nonce:ticket reply:^(BOOL valid,uint64_t value){ok=valid;observed=value;dispatch_semaphore_signal(ready);}];
            if(dispatch_semaphore_wait(ready,dispatch_time(DISPATCH_TIME_NOW,50*NSEC_PER_MSEC)) || !ok)return NO;
            *bytes=observed;return YES;
        },&reason,&peak);
        BOOL closing;@synchronized(self){self.running=NO;closing=self.cancelled;}
        if(closing)_exit(0);
        dispatch_semaphore_t recorded=dispatch_semaphore_create(0);
        [owner finished:reason peak:peak nonce:ticket reply:^(BOOL ok){dispatch_semaphore_signal(recorded);}];
        if(dispatch_semaphore_wait(recorded,dispatch_time(DISPATCH_TIME_NOW,50*NSEC_PER_MSEC)))result=nil;
        reply(result ?: [NSData data]);
    });
}
@end
@interface PDFListener : NSObject <NSXPCListenerDelegate>
@property BOOL accepted;
@end
@implementation PDFListener
- (BOOL)listener:(NSXPCListener *)listener shouldAcceptNewConnection:(NSXPCConnection *)connection {
    NSString *requirement = NSBundle.mainBundle.infoDictionary[@"ImperiumClientRequirement"];
    if (![requirement isKindOfClass:NSString.class] || !requirement.length) return NO;
    if (@available(macOS 13.0,*)) {
        @try { [connection setCodeSigningRequirement:requirement]; }
        @catch (NSException *exception) { return NO; }
    } else return NO;
    @synchronized(self) { if (self.accepted) return NO; self.accepted = YES; }
    // One accepted connection owns this process. Parse work runs off its event
    // queue so invalidation can retire the whole worker, including an active parse.
    PDFSession *session=[PDFSession new];
    connection.invalidationHandler = ^{ [session retire]; };
    connection.interruptionHandler = ^{ [session retire]; };
    connection.remoteObjectInterface = ImperiumPDFMonitorInterface();
    session.connection=connection;
    connection.exportedInterface = ImperiumPDFInterface();
    connection.exportedObject = session;
    [connection resume]; return YES;
}
@end
static BOOL restrictedEntitlements(NSDictionary *entitlements) {
    if (![entitlements isKindOfClass:NSDictionary.class] ||
        !entitlements[@"com.apple.security.app-sandbox"] ||
        CFGetTypeID((__bridge CFTypeRef)entitlements[@"com.apple.security.app-sandbox"]) != CFBooleanGetTypeID() ||
        ![entitlements[@"com.apple.security.app-sandbox"] boolValue]) return NO;
    NSSet *allowed = [NSSet setWithArray:@[@"com.apple.security.app-sandbox",@"com.apple.application-identifier",@"com.apple.developer.team-identifier"]];
    for (NSString *key in entitlements) if (![allowed containsObject:key]) return NO;
    return YES;
}
static BOOL restrictedSignature(void) {
    SecCodeRef code = NULL; CFDictionaryRef info = NULL;
    BOOL valid = SecCodeCopySelf(kSecCSDefaultFlags,&code) == errSecSuccess &&
        SecCodeCheckValidity(code,kSecCSStrictValidate,NULL) == errSecSuccess &&
        SecCodeCopySigningInformation(code,kSecCSSigningInformation,&info) == errSecSuccess;
    NSDictionary *details = CFBridgingRelease(info);
    if (code) CFRelease(code);
    return valid && restrictedEntitlements(details[(__bridge NSString *)kSecCodeInfoEntitlementsDict]);
}
int main(int argc,const char *argv[]) {
    @autoreleasepool {
        if (argc != 1 || !restrictedSignature()) return 1;
        // Narrow coordinator also holds source bytes: prohibit regular file/core writes.
        struct rlimit limit={30,30},none={0,0};
        if(setrlimit(RLIMIT_CPU,&limit) || setrlimit(RLIMIT_FSIZE,&none) || setrlimit(RLIMIT_CORE,&none))return 1;
        PDFListener *delegate = [PDFListener new];
        NSXPCListener *listener = [NSXPCListener serviceListener];
        listener.delegate = delegate;
        [listener resume];
        return 1;
    }
}
