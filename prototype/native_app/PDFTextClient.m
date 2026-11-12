#import "PDFTextClient.h"
#import "PDFTextXPC.h"
#import <Security/Security.h>
#import <CommonCrypto/CommonDigest.h>
#import <libproc.h>
#import <sys/proc_info.h>
#import <sys/resource.h>
#import <unistd.h>

static BOOL pdfBoolean(id value) {
    return value && CFGetTypeID((__bridge CFTypeRef)value) == CFBooleanGetTypeID();
}
static BOOL pdfInteger(id value) {
    return [value isKindOfClass:NSNumber.class] && !pdfBoolean(value) &&
        strchr("cCsSiIlLqQ",[value objCType][0]) != NULL;
}
static BOOL pdfKeys(NSDictionary *value,NSArray *keys) {
    return [value isKindOfClass:NSDictionary.class] && value.count == keys.count &&
        [[NSSet setWithArray:value.allKeys] isEqual:[NSSet setWithArray:keys]];
}
static BOOL pdfReply(NSData *result,NSString *digest) {
    NSDictionary *value = [NSJSONSerialization JSONObjectWithData:result options:0 error:nil];
    if (!pdfKeys(value,@[@"profile",@"content_sha256",@"mode",@"page_count",@"pages",@"has_text_gaps",@"reading_order_verified",@"recipient_verified"]) ||
        ![value[@"content_sha256"] isEqual:digest] ||
        ![value[@"profile"] isEqual:@"canvas-pdf-native-text-candidate-v1"] ||
        ![value[@"mode"] isEqual:@"PDFKit native text; no OCR"] ||
        !pdfInteger(value[@"page_count"]) || [value[@"page_count"] longLongValue]<1 || [value[@"page_count"] longLongValue]>20 ||
        ![value[@"pages"] isKindOfClass:NSArray.class] || [value[@"pages"] count] != [value[@"page_count"] unsignedIntegerValue] ||
        !pdfBoolean(value[@"has_text_gaps"]) || !pdfBoolean(value[@"reading_order_verified"]) || [value[@"reading_order_verified"] boolValue] ||
        !pdfBoolean(value[@"recipient_verified"]) || [value[@"recipient_verified"] boolValue]) return NO;
    NSUInteger total=0,index=0; BOOL gaps=NO;
    for (NSDictionary *page in value[@"pages"]) {
        if (!pdfKeys(page,@[@"page",@"text",@"native_text_present"]) || !pdfInteger(page[@"page"]) ||
            [page[@"page"] unsignedIntegerValue] != ++index || ![page[@"text"] isKindOfClass:NSString.class] || !pdfBoolean(page[@"native_text_present"])) return NO;
        NSString *text=page[@"text"];NSUInteger size=[text lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
        if (size>16384 || total+size>32768) return NO;total+=size;
        BOOL empty=[text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet].length==0;
        if ([page[@"native_text_present"] boolValue] == empty) return NO;gaps|=empty;
    }
    if ([value[@"has_text_gaps"] boolValue] != gaps) return NO;
    NSData *canonical=[NSJSONSerialization dataWithJSONObject:value options:NSJSONWritingSortedKeys error:nil];
    return [canonical isEqual:result]; // Also refuses duplicate keys and non-canonical ambiguity.
}

@interface PDFJob : NSObject <ImperiumPDFOwnerMonitor>
@property NSXPCConnection *connection;
@property NSData *content;
@property NSData *nonce;
@property NSString *digest;
@property BOOL completed;
@property BOOL dispatched;
@property BOOL (^current)(NSString *,NSString *);
@property void (^reply)(NSData *);
@property void (^diagnostic)(NSInteger,uint64_t);
- (void)finish:(NSData *)result;
@end
@implementation PDFJob
- (void)footprint:(int)process nonce:(NSData *)nonce reply:(void (^)(BOOL,uint64_t))reply {
    @synchronized(self) {
        if(self.completed || !self.dispatched || ![nonce isEqual:self.nonce] || process<=0 ||
           !self.current(self.digest,@"local-syllabus-pdf-text") || self.completed){reply(NO,0);return;}
        pid_t helper=self.connection.processIdentifier;
        struct proc_bsdinfo identity={0};struct rusage_info_v4 usage={0};
        BOOL valid=helper>0 && proc_pidinfo(process,PROC_PIDTBSDINFO,0,&identity,sizeof(identity))==sizeof(identity) &&
            identity.pbi_ppid==(uint32_t)helper && identity.pbi_uid==getuid() &&
            proc_pid_rusage(process,RUSAGE_INFO_V4,(rusage_info_t *)&usage)==0;
        valid=valid && !self.completed;
        reply(valid,valid ? usage.ri_phys_footprint : 0);
    }
}
- (void)finished:(NSInteger)reason peak:(uint64_t)peak nonce:(NSData *)nonce reply:(void (^)(BOOL))reply {
    @synchronized(self) {
        BOOL valid=!self.completed && self.dispatched && [nonce isEqual:self.nonce] && reason>=0 && reason<=10;
        if(valid && self.diagnostic)self.diagnostic(reason,peak);reply(valid);
    }
}
- (void)finish:(NSData *)result {
    void (^reply)(NSData *);
    NSXPCConnection *connection;
    @synchronized(self) {
        if (self.completed) return;
        self.completed = YES; reply = self.reply; connection = self.connection;
        self.reply = nil; self.diagnostic = nil; self.current = nil; self.content = nil; self.nonce = nil; self.connection = nil;
    }
    [connection invalidate]; if (reply) reply(result);
}
@end
@interface ImperiumPDFTextClient ()
@property NSString *service;
@property NSString *requirement;
@property PDFJob *job;
@property NSInteger lastSupervisionReason;
@property uint64_t lastSupervisionPeak;
@end
@implementation ImperiumPDFTextClient
- (NSXPCConnection *)makeConnection { return [[NSXPCConnection alloc] initWithServiceName:self.service]; }
- (instancetype)initWithService:(NSString *)service requirement:(NSString *)requirement {
    self = [super init]; if (!self) return nil;
    if (![service isKindOfClass:NSString.class] || service.length > 160 ||
        [service rangeOfString:@"\\A[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+\\z" options:NSRegularExpressionSearch].location == NSNotFound ||
        ![requirement isKindOfClass:NSString.class] || !requirement.length || requirement.length > 1024) return nil;
    SecRequirementRef parsed = NULL;
    OSStatus status = SecRequirementCreateWithString((__bridge CFStringRef)requirement,kSecCSDefaultFlags,&parsed);
    if (parsed) CFRelease(parsed); if (status != errSecSuccess) return nil;
    self.service = [service copy]; self.requirement = [requirement copy]; return self;
}
- (void)dealloc { [self cancel]; }
- (void)cancel { PDFJob *job; @synchronized(self) { job = self.job; } [job finish:nil]; }
- (void)extract:(NSData *)content current:(BOOL (^)(NSString *,NSString *))current reply:(void (^)(NSData *))reply {
    if (!reply) return;
    if (![content isKindOfClass:NSData.class] || content.length < 5 || content.length > 1048576 ||
        memcmp(content.bytes,"%PDF-",5) || !current) { reply(nil); return; }
    PDFJob *job = [PDFJob new]; job.content = [content copy]; job.current = current;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH]; CC_SHA256(job.content.bytes,(CC_LONG)job.content.length,digest);
    NSMutableString *hash = [NSMutableString string];
    for (NSUInteger i=0; i<sizeof(digest); ++i) [hash appendFormat:@"%02x",digest[i]];
    job.digest = hash;
    unsigned char nonce[32];
    if (SecRandomCopyBytes(kSecRandomDefault,sizeof(nonce),nonce) != errSecSuccess) { reply(nil); return; }
    job.nonce = [NSData dataWithBytes:nonce length:sizeof(nonce)];
    __weak ImperiumPDFTextClient *weak = self;
    self.lastSupervisionReason=-1;self.lastSupervisionPeak=0;
    job.diagnostic=^(NSInteger reason,uint64_t peak){ImperiumPDFTextClient *owner=weak;owner.lastSupervisionReason=reason;owner.lastSupervisionPeak=peak;};
    job.reply = ^(NSData *result) {
        ImperiumPDFTextClient *owner = weak;
        @synchronized(owner) { if (owner.job == job) owner.job = nil; }
        reply(result);
    };
    BOOL busy = NO;
    @synchronized(self) { busy = self.job != nil; if (!busy) self.job = job; }
    if (busy) { [job finish:nil]; return; }
    // A verified nonce reply is required before any source bytes leave this process.
    if (!current(job.digest,@"local-syllabus-pdf-text")) { [job finish:nil]; return; }
    @synchronized(job) { if (job.completed) return; }
    NSXPCConnection *connection = [self makeConnection];
    connection.remoteObjectInterface = ImperiumPDFInterface();
    connection.exportedInterface = ImperiumPDFMonitorInterface();
    connection.exportedObject = job;
    if (@available(macOS 13.0,*)) {
        @try { [connection setCodeSigningRequirement:self.requirement]; }
        @catch (NSException *exception) { [job finish:nil]; return; }
    } else { [job finish:nil]; return; }
    connection.invalidationHandler = ^{ [job finish:nil]; };
    connection.interruptionHandler = ^{ [job finish:nil]; };
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,2*NSEC_PER_SEC),dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{ [job finish:nil]; });
    @synchronized(job) {
    if (job.completed) { [connection invalidate]; return; }
    job.connection = connection;
    [connection resume];
    id<ImperiumPDFTextProtocol> proxy = [connection remoteObjectProxyWithErrorHandler:^(NSError *error) { (void)error; [job finish:nil]; }];
    [proxy prepare:job.nonce reply:^(NSData *echo) {
        @synchronized(job) {
            if (job.completed || job.dispatched) return;
            if (![echo isKindOfClass:NSData.class] || ![echo isEqual:job.nonce] ||
                !job.current(job.digest,@"local-syllabus-pdf-text") || job.completed) { [job finish:nil]; return; }
            job.dispatched = YES;
            // NSXPC's peer requirement checked this received reply. Keep the same connection.
            [proxy extract:job.content nonce:job.nonce reply:^(NSData *result) {
                @synchronized(job) {
                    if (job.completed) return;
                    if (![result isKindOfClass:NSData.class] || !result.length || result.length > 262144 ||
                        !job.current(job.digest,@"local-syllabus-pdf-text") || job.completed) { [job finish:nil]; return; }
                    if (!pdfReply(result,job.digest)) { [job finish:nil]; return; }
                    [job finish:result];
                }
            }];
        }
    }];
    }
}
@end
