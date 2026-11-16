#include <math.h>
#import <Cocoa/Cocoa.h>
#import <AuthenticationServices/AuthenticationServices.h>
#include <limits.h>
#import <WebKit/WebKit.h>
#import <CommonCrypto/CommonDigest.h>
#include <sys/stat.h>
#include <sys/socket.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#if defined(CANVAS_SIGNING_IDENTIFIER) && defined(CANVAS_SIGNING_TEAM)
#import "CanvasKeychainItems.h"
#include <sys/socket.h>
#define CANVAS_SIGNED_STORAGE 1
#endif
#if defined(CANVAS_PDF_IDENTIFIER) && defined(CANVAS_PDF_TEAM) && defined(CANVAS_PDF_HELPER_HASH) && defined(CANVAS_PDF_WORKER_HASH)
#import "PDFTextPackage.h"
#import "PDFTextTransfer.h"
#include <sys/socket.h>
#define CANVAS_REVIEWED_PDF 1
@interface CanvasPDFReviewJob : NSObject
@property(atomic) BOOL current;
@property(copy) NSDictionary *binding;
@property(atomic,copy) NSString *contentDigest;
@end
@implementation CanvasPDFReviewJob
@end

static BOOL canvasPDFDatagramPair(NSFileHandle **owner,NSFileHandle **peer) {
    int pair[2]; if(socketpair(AF_UNIX,SOCK_DGRAM,0,pair)!=0)return NO;
    if(pair[0]<3 || pair[1]<3 || fcntl(pair[0],F_SETFD,FD_CLOEXEC)!=0 || fcntl(pair[1],F_SETFD,FD_CLOEXEC)!=0) {
        close(pair[0]);close(pair[1]);return NO;
    }
    *owner=[[NSFileHandle alloc] initWithFileDescriptor:pair[0] closeOnDealloc:YES];
    *peer=[[NSFileHandle alloc] initWithFileDescriptor:pair[1] closeOnDealloc:YES];
    return YES;
}
#endif
static BOOL smsConnectedDatagram(int fd) {
    int type=0;
    socklen_t length=sizeof(type);
    struct sockaddr_storage peer={0};
    socklen_t peerLength=sizeof(peer);
    return fd>=0 && getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&length)==0 && type==SOCK_DGRAM &&
        getpeername(fd,(struct sockaddr *)&peer,&peerLength)==0 && peer.ss_family==AF_UNIX;
}

static BOOL smsOfferChannels(int mailbox, NSString *tag, NSArray<NSFileHandle *> *handles) {
    if (!smsConnectedDatagram(mailbox) || handles.count<2 || handles.count>3) return NO;
    int descriptors[3]={0};
    for (NSUInteger index=0; index<handles.count; index++) {
        int fd=handles[index].fileDescriptor;
        if (fd==mailbox || !smsConnectedDatagram(fd)) return NO;
        for (NSUInteger earlier=0; earlier<index; earlier++) if (descriptors[earlier]==fd) return NO;
        descriptors[index]=fd;
    }
    NSData *data=[tag dataUsingEncoding:NSASCIIStringEncoding];
    struct iovec payload={(void *)data.bytes,data.length};
    union {struct cmsghdr alignment; unsigned char bytes[CMSG_SPACE(3*sizeof(int))];} control={0};
    struct msghdr message={0};
    message.msg_iov=&payload; message.msg_iovlen=1;
    message.msg_control=control.bytes; message.msg_controllen=CMSG_SPACE(handles.count*sizeof(int));
    struct cmsghdr *header=CMSG_FIRSTHDR(&message);
    header->cmsg_level=SOL_SOCKET; header->cmsg_type=SCM_RIGHTS;
    header->cmsg_len=CMSG_LEN(handles.count*sizeof(int));
    memcpy(CMSG_DATA(header),descriptors,handles.count*sizeof(int));
    int noSignal=1;
    return setsockopt(mailbox,SOL_SOCKET,SO_NOSIGPIPE,&noSignal,sizeof(noSignal))==0 &&
        sendmsg(mailbox,&message,MSG_DONTWAIT)==(ssize_t)data.length;
}

static NSFileHandle *adoptSMSPresenterMailbox(void) {
    if (!smsConnectedDatagram(STDERR_FILENO)) return nil;
    int fd=fcntl(STDERR_FILENO,F_DUPFD_CLOEXEC,3);
    if (fd<0) return nil;
    int diagnostics=open("/dev/null",O_WRONLY|O_CLOEXEC);
    BOOL redirected=diagnostics>=0 && dup2(diagnostics,STDERR_FILENO)>=0;
    if (diagnostics>=0) close(diagnostics);
    if (!redirected) {close(fd);return nil;}
    return [[NSFileHandle alloc] initWithFileDescriptor:fd closeOnDealloc:YES];
}
#ifndef REVIEW_SHA
#error REVIEW_SHA is required
#endif
#ifndef BOOT_SHA
#error BOOT_SHA is required
#endif
#ifndef COMPLETE_SHA
#error COMPLETE_SHA is required
#endif
static NSString *sha(NSData *data);
static NSData *boundedFile(NSString *path) {
    int fd=open(path.fileSystemRepresentation,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);if(fd<0)return nil;
    struct stat before,after;NSMutableData *data=[NSMutableData data];BOOL good=fstat(fd,&before)==0;
    if(good)good=S_ISREG(before.st_mode) && before.st_nlink==1 && before.st_uid==getuid() && !(before.st_mode&0077) && before.st_size>=0 && before.st_size<=1048576;
    if(good){unsigned char buffer[8192];ssize_t count;while((count=read(fd,buffer,sizeof(buffer)))>0){[data appendBytes:buffer length:(NSUInteger)count];if(data.length>1048576){good=NO;break;}}if(count<0)good=NO;}
    if(good)good=fstat(fd,&after)==0 && before.st_dev==after.st_dev && before.st_ino==after.st_ino && before.st_size==after.st_size && before.st_mtimespec.tv_sec==after.st_mtimespec.tv_sec && before.st_mtimespec.tv_nsec==after.st_mtimespec.tv_nsec && before.st_ctimespec.tv_sec==after.st_ctimespec.tv_sec && before.st_ctimespec.tv_nsec==after.st_ctimespec.tv_nsec && data.length==(NSUInteger)before.st_size;
    if(close(fd)!=0)good=NO;return good?data:nil;
}
static BOOL completeBuild(NSString *root) {NSData *raw=boundedFile([root stringByAppendingPathComponent:@"complete.json"]);return raw && [sha(raw) isEqualToString:@COMPLETE_SHA];}
static NSString *sha(NSData *data) {
    unsigned char bytes[CC_SHA256_DIGEST_LENGTH];CC_SHA256(data.bytes,(CC_LONG)data.length,bytes);
    NSMutableString *result=[NSMutableString string];for(int i=0;i<CC_SHA256_DIGEST_LENGTH;i++)[result appendFormat:@"%02x",bytes[i]];return result;
}
static BOOL keys(NSDictionary *d, NSArray *wanted) {return [d isKindOfClass:NSDictionary.class] && [[NSSet setWithArray:d.allKeys] isEqualToSet:[NSSet setWithArray:wanted]];}
static BOOL boolean(id value) {return value && CFGetTypeID((__bridge CFTypeRef)value)==CFBooleanGetTypeID();}
static BOOL integer(id value) {return [value isKindOfClass:NSNumber.class] && !boolean(value) && !CFNumberIsFloatType((__bridge CFNumberRef)value);}
static BOOL validPacket(NSDictionary *packet) {
    if(!keys(packet,@[@"id",@"ok",@"status",@"reason"]) || !boolean(packet[@"ok"]) || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<0 || [packet[@"id"] longLongValue]>2147483647)return NO;
    id reason=packet[@"reason"];
    if(reason!=NSNull.null && ![@[@"busy",@"start-unavailable",@"cleanup-uncertain"] containsObject:reason])return NO;
    NSDictionary *s=packet[@"status"];
    if(!keys(s,@[@"profile",@"phase",@"url",@"owned_handle",@"child_alive",@"exit_code",@"closed",@"automatic_restart",@"browser_connection",@"read_permission"]) || ![s[@"profile"] isEqual:@"owned-reviewed-runtime-v1"] || ![@[@"stopped",@"starting",@"running-reported",@"exited",@"cleanup-uncertain"] containsObject:s[@"phase"]] || !boolean(s[@"child_alive"]) || !boolean(s[@"owned_handle"]) || !boolean(s[@"closed"]) || !boolean(s[@"automatic_restart"]) || [s[@"automatic_restart"] boolValue] || ![s[@"browser_connection"] isEqual:@"not-observed"] || ![s[@"read_permission"] isEqual:@"not-observed"])return NO;
    if(s[@"exit_code"]!=NSNull.null && !integer(s[@"exit_code"]))return NO;
    BOOL alive=[s[@"child_alive"] boolValue],owned=[s[@"owned_handle"] boolValue],running=[s[@"phase"] isEqual:@"running-reported"];
    if(alive && (!owned || s[@"exit_code"]!=NSNull.null))return NO;
    if(running && (!alive || [s[@"closed"] boolValue]))return NO;
    if(!running)return s[@"url"]==NSNull.null;
    NSString *url=s[@"url"];if(![url isKindOfClass:NSString.class])return NO;
    NSRegularExpression *pattern=[NSRegularExpression regularExpressionWithPattern:@"\\Ahttp://127\\.0\\.0\\.1:([1-9][0-9]{0,4})/\\z" options:0 error:nil];
    return [pattern numberOfMatchesInString:url options:0 range:NSMakeRange(0,url.length)]==1 && [NSURL URLWithString:url].port.integerValue<=65535;
}
static BOOL validSetup(NSDictionary *record) {
    if(!keys(record,@[@"profile",@"release",@"record_sha256",@"state",@"controller_sha256"]) || ![record[@"profile"] isEqual:@"uninstalled-native-shell-v1"] || ![record[@"controller_sha256"] isKindOfClass:NSDictionary.class] || ![record[@"controller_sha256"] count] || [record[@"controller_sha256"] count]>128)return NO;
    NSRegularExpression *digest=[NSRegularExpression regularExpressionWithPattern:@"\\A[0-9a-f]{64}\\z" options:0 error:nil];
    NSString *hash=record[@"record_sha256"];if(![hash isKindOfClass:NSString.class] || [digest numberOfMatchesInString:hash options:0 range:NSMakeRange(0,hash.length)]!=1)return NO;
    for(NSString *key in @[@"release",@"state"]){NSString *path=record[key];if(![path isKindOfClass:NSString.class] || ![path hasPrefix:@"/"] || ![path dataUsingEncoding:NSUTF8StringEncoding] || [path lengthOfBytesUsingEncoding:NSUTF8StringEncoding]>4096 || [path rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location!=NSNotFound)return NO;}
    return ![record[@"release"] isEqual:record[@"state"]];
}
static BOOL digestString(id value) {
    if(![value isKindOfClass:NSString.class])return NO;
    NSRegularExpression *r=[NSRegularExpression regularExpressionWithPattern:@"\\A[0-9a-f]{64}\\z" options:0 error:nil];
    return [r numberOfMatchesInString:value options:0 range:NSMakeRange(0,[value length])]==1;
}
static BOOL uuidString(id value) {
    if(![value isKindOfClass:NSString.class])return NO;
    NSUUID *uuid=[[NSUUID alloc] initWithUUIDString:value];return uuid && [uuid.UUIDString.lowercaseString isEqual:value];
}
static BOOL validInspection(NSDictionary *packet,NSDictionary *setup) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"inspection",@"reason"]) || ![packet[@"profile"] isEqual:@"owned-state-inspection-response-v1"] || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<1 || [packet[@"id"] longLongValue]>2147483647 || !boolean(packet[@"ok"]))return NO;
    if(![packet[@"ok"] boolValue])return packet[@"inspection"]==NSNull.null && [@[@"busy",@"inspection-unavailable"] containsObject:packet[@"reason"]];
    if(packet[@"reason"]!=NSNull.null)return NO;
    NSDictionary *v=packet[@"inspection"];
    if(!keys(v,@[@"profile",@"state_path",@"release_record_sha256",@"state_id",@"revision_id",@"phase",@"marker_sha256",@"inspection_sha256",@"recovery_required",@"ready_to_start",@"semantic_rows_validated",@"consent_renewed"]) || ![v[@"profile"] isEqual:@"owned-state-inspection-v1"] || ![v[@"phase"] isEqual:@"clean"])return NO;
    NSString *path=v[@"state_path"];
    if(![path isKindOfClass:NSString.class] || ![path hasPrefix:@"/"] || ![path dataUsingEncoding:NSUTF8StringEncoding] || [path lengthOfBytesUsingEncoding:NSUTF8StringEncoding]>4096 || [path rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location!=NSNotFound || ![path isEqual:setup[@"state"]] || ![v[@"release_record_sha256"] isEqual:setup[@"record_sha256"]])return NO;
    for(NSString *name in @[@"release_record_sha256",@"marker_sha256",@"inspection_sha256"])if(!digestString(v[name]))return NO;
    if(!uuidString(v[@"state_id"]) || !uuidString(v[@"revision_id"]) || !boolean(v[@"recovery_required"]))return NO;
    for(NSString *name in @[@"ready_to_start",@"semantic_rows_validated",@"consent_renewed"])if(!boolean(v[name]) || [v[name] boolValue])return NO;
    return YES;
}
static BOOL validCanvasRetentionInspection(NSDictionary *packet, NSDictionary *setup) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"inspection",@"reason"]) ||
       ![packet[@"profile"] isEqual:@"owned-canvas-retention-inspection-response-v1"] ||
       !boolean(packet[@"ok"])) return NO;
    NSMutableDictionary *normal=[packet mutableCopy];
    normal[@"profile"]=@"owned-state-inspection-response-v1";
    if(![packet[@"ok"] boolValue]) return validInspection(normal,setup);
    NSDictionary *value=packet[@"inspection"];
    if(![value isKindOfClass:NSDictionary.class] ||
       ![value[@"profile"] isEqual:@"owned-canvas-retention-inspection-v1"]) return NO;
    NSDictionary *policy=value[@"canvas_retention_policy"];
    if(!keys(policy,@[@"profile",@"retained_count",@"local_note_count",@"preference_count",@"selected_source_count",
                      @"account_verified",@"consent_renewed",@"ready_to_start"]) ||
       ![policy[@"profile"] isEqual:@"imperium-canvas-retention-reopen-prerequisite-v1"]) return NO;
    for(NSString *name in @[@"retained_count",@"local_note_count",@"preference_count",@"selected_source_count"])
        if(!integer(policy[name]) || [policy[name] longLongValue]<0 || [policy[name] longLongValue]>1000) return NO;
    for(NSString *name in @[@"account_verified",@"consent_renewed",@"ready_to_start"])
        if(!boolean(policy[name]) || [policy[name] boolValue]) return NO;
    NSMutableDictionary *body=[value mutableCopy];
    [body removeObjectForKey:@"canvas_retention_policy"];
    body[@"profile"]=@"owned-state-inspection-v1";
    normal[@"inspection"]=body;
    return validInspection(normal,setup);
}
static BOOL validReviewedPlanningInspection(NSDictionary *packet, NSDictionary *setup) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"inspection",@"reason"]) ||
       ![packet[@"profile"] isEqual:@"owned-reviewed-planning-inspection-response-v1"] ||
       !boolean(packet[@"ok"])) return NO;
    NSMutableDictionary *normal=[packet mutableCopy];
    normal[@"profile"]=@"owned-state-inspection-response-v1";
    if(![packet[@"ok"] boolValue]) return validInspection(normal,setup);
    NSDictionary *value=packet[@"inspection"];
    if(![value isKindOfClass:NSDictionary.class] ||
       ![value[@"profile"] isEqual:@"owned-reviewed-planning-inspection-v1"] ||
       !boolean(value[@"recovery_required"]) || [value[@"recovery_required"] boolValue]) return NO;
    NSArray *counts=@[@"reviewed_count",@"selected_source_count",@"preference_count",
                      @"decision_count",@"resolution_count",@"reminder_count"];
    NSDictionary *policy=value[@"reviewed_planning_policy"];
    if(!keys(policy,[counts arrayByAddingObjectsFromArray:@[@"profile",@"consent_renewed",@"ready_to_start"]]) ||
       ![policy[@"profile"] isEqual:@"imperium-reviewed-planning-retained-policy-v1"]) return NO;
    for(NSString *name in counts)
        if(!integer(policy[name]) || [policy[name] longLongValue]<0 || [policy[name] longLongValue]>1000) return NO;
    for(NSString *name in @[@"consent_renewed",@"ready_to_start"])
        if(!boolean(policy[name]) || [policy[name] boolValue]) return NO;
    NSMutableDictionary *body=[value mutableCopy];
    [body removeObjectForKey:@"reviewed_planning_policy"];
    body[@"profile"]=@"owned-state-inspection-v1";
    normal[@"inspection"]=body;
    return validInspection(normal,setup);
}
static BOOL inspectionCommand(NSString *command) {
    return [command isEqual:@"inspect"] || [command isEqual:@"inspect-canvas-retention"] ||
           [command isEqual:@"inspect-reviewed-planning"];
}
static NSDictionary *canvasRetentionAcknowledgement(NSDictionary *value, NSDictionary *setup) {
    if(!validCanvasRetentionInspection(@{@"profile":@"owned-canvas-retention-inspection-response-v1",
        @"id":@1,@"ok":@YES,@"inspection":value?:@{},@"reason":NSNull.null},setup) ||
       [value[@"recovery_required"] boolValue]) return nil;
    return @{@"profile":@"owned-canvas-retention-adoption-v1",@"inspection":value,
        @"acknowledge_canvas_retention_reopen":@YES,@"acknowledge_no_consent":@YES};
}
static BOOL validMaintenanceInspection(NSDictionary *packet,NSDictionary *setup) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"inspection",@"reason"]) || ![packet[@"profile"] isEqual:@"owned-state-maintenance-inspection-response-v1"] || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<1 || [packet[@"id"] longLongValue]>2147483647 || !boolean(packet[@"ok"]))return NO;
    if(![packet[@"ok"] boolValue])return packet[@"inspection"]==NSNull.null && [@[@"busy",@"maintenance-inspection-unavailable"] containsObject:packet[@"reason"]];
    NSDictionary *value=packet[@"inspection"];
    if(![value isKindOfClass:NSDictionary.class] || ![value[@"profile"] isEqual:@"owned-state-maintenance-inspection-v1"] || ![@[@"active",@"quarantined"] containsObject:value[@"phase"]])return NO;
    NSMutableDictionary *normal=[packet mutableCopy],*v=[value mutableCopy];normal[@"profile"]=@"owned-state-inspection-response-v1";v[@"profile"]=@"owned-state-inspection-v1";v[@"phase"]=@"clean";normal[@"inspection"]=v;
    return validInspection(normal,setup);
}
static BOOL validMaintenance(NSDictionary *packet) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"result",@"reason"]) || ![packet[@"profile"] isEqual:@"owned-state-maintenance-response-v1"] || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<1 || [packet[@"id"] longLongValue]>2147483647 || !boolean(packet[@"ok"]))return NO;
    if(![packet[@"ok"] boolValue])return packet[@"result"]==NSNull.null && [@[@"busy",@"maintenance-unavailable",@"maintenance-outcome-unknown"] containsObject:packet[@"reason"]];
    NSDictionary *r=packet[@"result"];
    if(packet[@"reason"]!=NSNull.null || !keys(r,@[@"journal_phase",@"recovery_required",@"history_reconciled",@"consent_renewed",@"ready_to_start",@"child_absence_known"]) || ![r[@"journal_phase"] isEqual:@"quarantined"] || !boolean(r[@"recovery_required"]) || ![r[@"recovery_required"] boolValue])return NO;
    for(NSString *key in @[@"history_reconciled",@"consent_renewed",@"ready_to_start",@"child_absence_known"])if(!boolean(r[key]) || [r[key] boolValue])return NO;
    return YES;
}
static NSDictionary *maintenanceAcknowledgement(NSDictionary *value,NSDictionary *setup) {
    if(!validMaintenanceInspection(@{@"profile":@"owned-state-maintenance-inspection-response-v1",@"id":@1,@"ok":@YES,@"inspection":value?:@{},@"reason":NSNull.null},setup))return nil;
    return @{@"profile":@"owned-state-maintenance-v1",@"inspection":value,@"acknowledge_quarantine":@YES,@"acknowledge_no_consent":@YES,@"acknowledge_child_unknown":@YES};
}
static BOOL validReopen(NSDictionary *packet) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"status",@"reason"]) || ![packet[@"profile"] isEqual:@"owned-empty-reopen-response-v1"] || !boolean(packet[@"ok"]) || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<1)return NO;
    id reason=packet[@"reason"];BOOL ok=[packet[@"ok"] boolValue];
    if(ok ? reason!=NSNull.null : ![@[@"busy",@"empty-reopen-unavailable"] containsObject:reason])return NO;
    NSMutableDictionary *normal=[packet mutableCopy];[normal removeObjectForKey:@"profile"];
    if([reason isEqual:@"empty-reopen-unavailable"])normal[@"reason"]=@"start-unavailable";
    return validPacket(normal);
}
static BOOL validMemoryReopen(NSDictionary *packet) {
    if(!keys(packet,@[@"profile",@"id",@"ok",@"status",@"reason"]) || ![packet[@"profile"] isEqual:@"owned-memory-reopen-response-v1"] || !boolean(packet[@"ok"]))return NO;
    id reason=packet[@"reason"];BOOL ok=[packet[@"ok"] boolValue];
    if(ok ? reason!=NSNull.null : ![@[@"busy",@"memory-reopen-unavailable"] containsObject:reason])return NO;
    NSMutableDictionary *normal=[packet mutableCopy];normal[@"profile"]=@"owned-empty-reopen-response-v1";
    if([reason isEqual:@"memory-reopen-unavailable"])normal[@"reason"]=@"empty-reopen-unavailable";
    return validReopen(normal);
}
static BOOL validCanvasRetentionReopen(NSDictionary *packet) {
    if(![packet[@"profile"] isEqual:@"owned-canvas-retention-reopen-response-v1"]) return NO;
    NSMutableDictionary *normal=[packet mutableCopy];
    normal[@"profile"]=@"owned-empty-reopen-response-v1";
    if([packet[@"reason"] isEqual:@"canvas-retention-reopen-unavailable"])
        normal[@"reason"]=@"empty-reopen-unavailable";
    else if([packet[@"reason"] isEqual:@"empty-reopen-unavailable"]) return NO;
    return validReopen(normal);
}
static BOOL validReviewedPlanningReopen(NSDictionary *packet) {
    if(![packet[@"profile"] isEqual:@"owned-reviewed-planning-reopen-response-v1"]) return NO;
    NSMutableDictionary *normal=[packet mutableCopy];
    normal[@"profile"]=@"owned-empty-reopen-response-v1";
    if([packet[@"reason"] isEqual:@"reviewed-planning-reopen-unavailable"])
        normal[@"reason"]=@"empty-reopen-unavailable";
    else if([packet[@"reason"] isEqual:@"empty-reopen-unavailable"]) return NO;
    return validReopen(normal);
}
static NSDictionary *reviewedPlanningAcknowledgement(NSDictionary *value, NSDictionary *setup) {
    if(!validReviewedPlanningInspection(@{@"profile":@"owned-reviewed-planning-inspection-response-v1",
        @"id":@1,@"ok":@YES,@"inspection":value?:@{},@"reason":NSNull.null},setup)) return nil;
    return @{@"profile":@"owned-reviewed-planning-adoption-v1",@"inspection":value,
             @"acknowledge_reviewed_planning_reopen":@YES,@"acknowledge_no_consent":@YES};
}
static NSDictionary *reopenAcknowledgement(NSDictionary *value,NSDictionary *setup) {
    NSDictionary *packet=@{@"profile":@"owned-state-inspection-response-v1",@"id":@1,@"ok":@YES,@"inspection":value?:@{},@"reason":NSNull.null};
    if(!validInspection(packet,setup) || [value[@"recovery_required"] boolValue])return nil;
    return @{@"profile":@"owned-empty-state-adoption-v1",@"inspection":value,@"acknowledge_empty_reopen":@YES,@"acknowledge_no_consent":@YES};
}
static NSDictionary *memoryAcknowledgement(NSDictionary *value,NSDictionary *setup) {
    if(!reopenAcknowledgement(value,setup))return nil;
    return @{@"profile":@"owned-memory-state-adoption-v1",@"inspection":value,@"acknowledge_memory_reopen":@YES,@"acknowledge_no_consent":@YES};
}
static NSString *inspectionDescription(NSDictionary *v) {
    NSString *details=[NSString stringWithFormat:@"Local state:\n%@\n\nRelease record SHA-256:\n%@\n\nState UUID:\n%@\nRevision UUID:\n%@\nPhase: %@\nRecovery required: %@\n\nMarker SHA-256:\n%@\nInspection SHA-256:\n%@\n\nThis describes one inspection. Stored rows were checked for format and bounds, not meaning or truth. It permits no start or adoption. Recovery is unchanged. AI, browser and account permissions were not renewed.",v[@"state_path"],v[@"release_record_sha256"],v[@"state_id"],v[@"revision_id"],v[@"phase"],[v[@"recovery_required"] boolValue]?@"Yes":@"No",v[@"marker_sha256"],v[@"inspection_sha256"]];
    NSDictionary *planning=v[@"reviewed_planning_policy"];
    if(planning) details=[details stringByAppendingFormat:
        @"\n\nReviewed planning\nReviews: %@\nSelected sources: %@\nDecisions: %@\nResponse resolutions: %@\nReminders: %@\nPreferences: %@",
        planning[@"reviewed_count"],planning[@"selected_source_count"],planning[@"decision_count"],
        planning[@"resolution_count"],planning[@"reminder_count"],planning[@"preference_count"]];
    return details;
}
static NSScrollView *readOnlyDetails(NSString *text) {
    NSScrollView *scroll=[[NSScrollView alloc] initWithFrame:NSMakeRect(0,0,640,300)];scroll.hasVerticalScroller=YES;scroll.hasHorizontalScroller=NO;
    NSTextView *view=[[NSTextView alloc] initWithFrame:NSMakeRect(0,0,620,300)];view.editable=NO;view.selectable=YES;view.richText=NO;view.verticallyResizable=YES;view.horizontallyResizable=NO;view.autoresizingMask=NSViewWidthSizable;
    view.textContainer.widthTracksTextView=YES;view.textContainer.containerSize=NSMakeSize(620,CGFLOAT_MAX);view.string=text;scroll.documentView=view;return scroll;
}
// A WebKit reply must resolve once, including Stop/exit/Quit cancellation.
@interface PageReply : NSObject
@property BOOL settled;
@property(copy) void (^reply)(id value);
- (void)resolve:(id)value;
@end
@implementation PageReply
- (void)resolve:(id)value {if(self.settled)return;self.settled=YES;void (^reply)(id)=self.reply;self.reply=nil;if(reply)reply(value);}
@end
static BOOL samePageOrigin(NSURL *wanted,NSURL *base) {
    return wanted && base && [base.scheme isEqual:@"http"] && [base.host isEqual:@"127.0.0.1"] && base.port.integerValue>0 && base.port.integerValue<=65535 && [wanted.scheme isEqual:base.scheme] && [wanted.host isEqual:base.host] && [wanted.port isEqual:base.port] && !wanted.user && !wanted.password;
}
static NSString *pageMessage(NSString *message) {return message.length<=2048?message:[[message substringToIndex:2048] stringByAppendingString:@"… [page message truncated]"];}
static BOOL canvasPattern(id value, NSString *pattern, NSUInteger cap) {
    if (![value isKindOfClass:NSString.class] || [value length]>cap)return NO;
    NSRegularExpression *re=[NSRegularExpression regularExpressionWithPattern:pattern options:0 error:nil];
    return [re numberOfMatchesInString:value options:0 range:NSMakeRange(0,[value length])]==1;
}
static BOOL canvasGeneration(id value) {
    return integer(value) && [value compare:@0]!=NSOrderedAscending && [value compare:@(LLONG_MAX)]!=NSOrderedDescending;
}
static NSString *canvasURLBase(NSURLComponents *parts) {
    if(![parts.scheme isEqual:@"https"] || !parts.host || parts.user || parts.password || parts.port || parts.fragment)return nil;
    return [NSString stringWithFormat:@"https://%@%@",parts.host,parts.percentEncodedPath?:@""];
}
static BOOL canvasInstitutionOrigin(id value) {
    return canvasPattern(value,@"\\Ahttps://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}\\z",261);
}
static BOOL canvasPublisher(NSDictionary *p) {
    if(!keys(p,@[@"origin",@"client_id",@"callback",@"scopes"]) ||
       !canvasInstitutionOrigin(p[@"origin"]) ||
       !canvasPattern(p[@"client_id"],@"\\A[1-9][0-9]{0,18}\\z",19) ||
       !canvasPattern(p[@"callback"],@"\\Ahttps://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}/[A-Za-z0-9/_-]+\\z",512))return NO;
    NSURLComponents *callback=[NSURLComponents componentsWithString:p[@"callback"]];
    if(![canvasURLBase(callback) isEqual:p[@"callback"]] || [callback.path containsString:@"//"])return NO;
    NSArray *scopes=p[@"scopes"], *allowed=@[@"url:GET|/courses/:course_id/files/:file_id/download",@"url:GET|/api/v1/courses/:course_id/files/:id",@"url:GET|/api/v1/courses",@"url:GET|/api/v1/courses/:id",@"url:GET|/api/v1/courses/:course_id/enrollments",@"url:GET|/api/v1/courses/:course_id/users",@"url:GET|/api/v1/courses/:course_id/assignments",@"url:GET|/api/v1/courses/:course_id/assignments/:id",@"url:GET|/api/v1/calendar_events"];
    if(![scopes isKindOfClass:NSArray.class] || !scopes.count || scopes.count>allowed.count)return NO;
    for(id scope in scopes)if(![allowed containsObject:scope])return NO;
    return [NSSet setWithArray:scopes].count==scopes.count;
}
static BOOL canvasID(id value) {
    return canvasPattern(value,@"\\A[1-9][0-9]{0,18}\\z",19) &&
        ([value length]<19 || [value compare:@"9223372036854775807"]!=NSOrderedDescending);
}
static BOOL canvasDraftText(id value, NSUInteger cap, BOOL multiline) {
    if (![value isKindOfClass:NSString.class]) return NO;
    NSUInteger bytes = [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
    if (!bytes || bytes > cap ||
        ![[value stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] length]) return NO;
    NSMutableCharacterSet *controls = [NSCharacterSet.controlCharacterSet mutableCopy];
    if (multiline) [controls removeCharactersInString:@"\n\t"];
    return [value rangeOfCharacterFromSet:controls].location == NSNotFound;
}
static BOOL canvasFocusedSourceLines(id value) {
    if (![value isKindOfClass:NSArray.class] || [value count] != 2 || !integer(value[0]) || !integer(value[1])) return NO;
    long long first=[value[0] longLongValue], last=[value[1] longLongValue];
    return first >= 1 && first <= last && last <= 100 && last-first < 40;
}
static BOOL canvasCurrentAssignmentProfessorReview(NSNumber *observed) {
    NSTimeInterval age = NSProcessInfo.processInfo.systemUptime - observed.doubleValue;
    return observed && age >= 0 && age < 120;
}
static NSDictionary *canvasDraftRecipient(NSDictionary *evidence, NSDictionary *binding,
                                            NSString *ticket, NSNumber *index) {
    if (!binding || !ticket || !integer(index) ||
        ![binding isEqual:evidence[@"binding"]] || ![ticket isEqual:evidence[@"ticket"]]) return nil;
    NSArray *teachers = evidence[@"teachers"];
    NSUInteger selected = index.unsignedIntegerValue;
    if (selected >= teachers.count) return nil;
    NSDictionary *teacher = teachers[selected];
    return [teacher[@"address"] isKindOfClass:NSString.class] ? teacher : nil;
}
static NSDictionary *canvasDraftSyllabusSummary(NSDictionary *result) {
    NSMutableSet *rosterAddresses = [NSMutableSet set];
    for (NSDictionary *teacher in result[@"teachers"]) {
        if ([teacher[@"address"] isKindOfClass:NSString.class]) [rosterAddresses addObject:teacher[@"address"]];
    }
    NSMutableDictionary *lines = [NSMutableDictionary dictionary];
    NSArray *contacts = result[@"contacts"];
    for (NSDictionary *contact in contacts) {
        NSString *address = contact[@"address"];
        NSNumber *line = contact[@"line"];
        if ([rosterAddresses containsObject:address] &&
            (!lines[address] || [line compare:lines[address]] == NSOrderedAscending)) lines[address] = line;
    }
    return @{@"lines":[lines copy], @"has_addresses":@(contacts.count > 0),
             @"unavailable":@([result[@"syllabus_unavailable"] boolValue])};
}

static NSString *canvasDraftSourceDescription(NSDictionary *evidence, NSDictionary *teacher) {
    NSString *section = teacher[@"section_id"] == NSNull.null ? nil : teacher[@"section_id"];
    NSString *sectionText = @"The instructor record has no section.";
    if (section) {
        sectionText = [NSString stringWithFormat:[evidence[@"student_sections"] containsObject:section] ?
            @"Section %@ matches your returned enrollment." :
            @"Section %@ has no matching enrollment in the returned records.", section];
    }
    NSDictionary *syllabus = evidence[@"syllabus_summary"];
    NSNumber *line = syllabus[@"lines"][teacher[@"address"]];
    NSString *syllabusText = @"No email address was found in the reviewed Canvas syllabus.";
    if (line) syllabusText = [NSString stringWithFormat:@"The address appears in the Canvas syllabus at line %@.", line];
    else if ([syllabus[@"unavailable"] boolValue]) syllabusText = @"Canvas supplied no syllabus text.";
    else if ([syllabus[@"has_addresses"] boolValue])
        syllabusText = @"The reviewed Canvas syllabus lists other addresses. This address was not found.";
    else if (!syllabus) syllabusText = @"Syllabus address evidence is unavailable.";
    return [NSString stringWithFormat:@"%@\n%@", sectionText, syllabusText];
}

// Corroboration is optional display evidence. It must never create a recipient.
static BOOL canvasRosterSectionAddress(NSArray *teachers, NSArray *sections, NSDictionary *teacher) {
    if (![teachers isKindOfClass:NSArray.class] || teachers.count>16 ||
        ![sections isKindOfClass:NSArray.class] || sections.count>128 || ![teacher isKindOfClass:NSDictionary.class]) return NO;
    NSString *address=teacher[@"address"];
    id section=teacher[@"section_id"];
    if (!canvasPattern(address,@"\\A[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\\z",254) ||
        !canvasID(section) || ![sections containsObject:section]) return NO;
    NSUInteger matches=0;
    for (id row in teachers) {
        if (![row isKindOfClass:NSDictionary.class]) return NO;
        if ([row[@"address"] isEqual:address]) matches++;
    }
    return matches==1;
}
static BOOL canvasPDFLocation(NSDictionary *row) {
    return canvasGeneration(row[@"page"]) && canvasGeneration(row[@"line"]) &&
        [row[@"page"] compare:@1]!=NSOrderedAscending && [row[@"page"] compare:@20]!=NSOrderedDescending &&
        [row[@"line"] compare:@1]!=NSOrderedAscending && [row[@"line"] compare:@16385]!=NSOrderedDescending;
}
static NSDictionary *canvasDraftWithoutPDF(NSDictionary *draft) {
    if (!draft[@"pdf_support"]) return draft;
    NSMutableDictionary *clean=[draft mutableCopy];[clean removeObjectForKey:@"pdf_support"];
    return [clean copy];
}
static NSDictionary *canvasDraftJoiningPDF(NSDictionary *draft, NSDictionary *source, NSDictionary *pdf) {
    draft=canvasDraftWithoutPDF(draft);
    if (!draft || !source || ![source isEqual:draft[@"binding"]] ||
        ![pdf[@"profile"] isEqual:@"canvas-pdf-contact-candidates-v1"] ||
        !boolean(pdf[@"recipient_verified"]) || [pdf[@"recipient_verified"] boolValue] ||
        ![pdf[@"origin"] isEqual:source[@"origin"]] || ![pdf[@"course_id"] isEqual:draft[@"course"]] ||
        !canvasID(pdf[@"course_id"]) || !canvasID(pdf[@"file_id"]) ||
        !canvasPattern(pdf[@"metadata_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        !canvasPattern(pdf[@"content_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        !canvasPattern(draft[@"ticket"],@"\\A[a-f0-9]{32}\\z",32)) return draft;
    NSArray *teachers=draft[@"teachers"], *sections=draft[@"student_sections"], *contacts=pdf[@"contacts"];
    if (![teachers isKindOfClass:NSArray.class] || teachers.count>16 ||
        ![contacts isKindOfClass:NSArray.class] || contacts.count>16) return draft;
    for (id row in contacts) if (!keys(row,@[@"address",@"page",@"line"]) ||
        ![row[@"address"] isKindOfClass:NSString.class] || !canvasPDFLocation(row)) return draft;
    NSMutableArray *matches=[NSMutableArray array];
    for (NSUInteger index=0;index<teachers.count;index++) {
        NSDictionary *teacher=teachers[index];
        if (!canvasRosterSectionAddress(teachers,sections,teacher)) continue;
        NSDictionary *earliest=nil;
        for (NSDictionary *row in contacts) {
            if (![row[@"address"] isEqual:teacher[@"address"]]) continue;
            if (!earliest || [row[@"page"] compare:earliest[@"page"]]==NSOrderedAscending ||
                ([row[@"page"] isEqual:earliest[@"page"]] && [row[@"line"] compare:earliest[@"line"]]==NSOrderedAscending))
                earliest=row;
        }
        if (earliest) [matches addObject:@{@"teacher_index":@(index),@"address":teacher[@"address"],
            @"section_id":teacher[@"section_id"],@"page":earliest[@"page"],@"line":earliest[@"line"]}];
    }
    if (!matches.count) return draft;
    NSMutableDictionary *joined=[draft mutableCopy];
    joined[@"pdf_support"]=@{@"binding":[source copy],@"ticket":draft[@"ticket"],@"course_id":pdf[@"course_id"],
        @"file_id":pdf[@"file_id"],@"metadata_sha256":pdf[@"metadata_sha256"],@"content_sha256":pdf[@"content_sha256"],
        @"matches":[matches copy]};
    return [joined copy];
}
static NSDictionary *canvasDraftPDFSupport(NSDictionary *draft, NSDictionary *binding, NSString *ticket, NSNumber *index) {
    NSDictionary *teacher=canvasDraftRecipient(draft,binding,ticket,index), *proof=draft[@"pdf_support"];
    if (!teacher || !canvasRosterSectionAddress(draft[@"teachers"],draft[@"student_sections"],teacher) ||
        !keys(proof,@[@"binding",@"ticket",@"course_id",@"file_id",@"metadata_sha256",@"content_sha256",@"matches"]) ||
        ![proof[@"binding"] isEqual:binding] || ![proof[@"ticket"] isEqual:ticket] ||
        ![proof[@"course_id"] isEqual:draft[@"course"]] || !canvasID(proof[@"course_id"]) || !canvasID(proof[@"file_id"]) ||
        !canvasPattern(proof[@"metadata_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        !canvasPattern(proof[@"content_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        ![proof[@"matches"] isKindOfClass:NSArray.class] || [proof[@"matches"] count]>16) return nil;
    NSDictionary *match=nil;
    for (id row in proof[@"matches"]) {
        if (!keys(row,@[@"teacher_index",@"address",@"section_id",@"page",@"line"]) || !integer(row[@"teacher_index"]) ||
            !canvasPDFLocation(row)) return nil;
        if (![row[@"teacher_index"] isEqual:index]) continue;
        if (match || ![row[@"address"] isEqual:teacher[@"address"]] || ![row[@"section_id"] isEqual:teacher[@"section_id"]]) return nil;
        match=row;
    }
    if (!match) return nil;
    return @{@"file_id":proof[@"file_id"],@"metadata_sha256":proof[@"metadata_sha256"],@"content_sha256":proof[@"content_sha256"],
        @"section_id":match[@"section_id"],@"page":match[@"page"],@"line":match[@"line"]};
}
static BOOL canvasFileSelection(NSDictionary *evidence, NSDictionary *binding, id ticket, id file) {
    return evidence && binding && [evidence[@"binding"] isEqual:binding] &&
        [evidence[@"ticket"] isEqual:ticket] && [evidence[@"files"] containsObject:file];
}

static BOOL canvasAssignmentSearch(id value) {
    if (!canvasDraftText(value, 48, NO) ||
        !canvasPattern(value, @"\\A[^\\p{C}\\p{Zl}\\p{Zp}]+\\z", 48)) return NO;
    return [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding] >= 2 &&
        [value isEqual:[value stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]];
}

static BOOL canvasAssignmentDiscoveryResult(NSDictionary *value, NSDictionary *publisher) {
    if (![value isKindOfClass:NSDictionary.class]) return NO;
    NSArray *fields = @[@"profile",@"origin",@"course_id",@"matches",@"coverage_complete"];
    if (value[@"assignment_continuation"]) {
        if (!canvasPattern(value[@"assignment_continuation"],@"\\A[a-f0-9]{32}\\z",32)) return NO;
        fields = [fields arrayByAddingObject:@"assignment_continuation"];
    }
    if (!keys(value,fields) ||
        ![value[@"profile"] isEqual:@"canvas-discover-assignments-v1"] || !canvasPublisher(publisher) ||
        ![value[@"origin"] isEqual:publisher[@"origin"]] || !canvasID(value[@"course_id"]) ||
        !boolean(value[@"coverage_complete"]) || [value[@"coverage_complete"] boolValue]) return NO;
    NSArray *matches=value[@"matches"];
    if (![matches isKindOfClass:NSArray.class] || matches.count>10) return NO;
    NSMutableSet *ids=[NSMutableSet set];
    for (id row in matches) {
        if (!keys(row,@[@"assignment_id",@"title"]) || !canvasID(row[@"assignment_id"]) ||
            [ids containsObject:row[@"assignment_id"]] || !canvasDraftText(row[@"title"],256,NO)) return NO;
        [ids addObject:row[@"assignment_id"]];
    }
    return YES;
}
static BOOL canvasAgendaWindow(id window) {
    if (!keys(window,@[@"start_day",@"end_day",@"zone"]) ||
        !canvasPattern(window[@"start_day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10) ||
        !canvasPattern(window[@"end_day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10) ||
        !canvasPattern(window[@"zone"],@"\\A[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*\\z",80)) return NO;
    NSTimeZone *zone = [NSTimeZone timeZoneWithName:window[@"zone"]];
    if (!zone) return NO;
    NSDateFormatter *formatter = [NSDateFormatter new];
    formatter.locale = [[NSLocale alloc] initWithLocaleIdentifier:@"en_US_POSIX"];
    formatter.calendar = [[NSCalendar alloc] initWithCalendarIdentifier:NSCalendarIdentifierGregorian];
    formatter.dateFormat = @"yyyy-MM-dd";
    formatter.timeZone = [NSTimeZone timeZoneForSecondsFromGMT:0];
    NSDate *start = [formatter dateFromString:window[@"start_day"]];
    NSDate *end = [formatter dateFromString:window[@"end_day"]];
    if (!start || !end || ![[formatter stringFromDate:start] isEqual:window[@"start_day"]] ||
        ![[formatter stringFromDate:end] isEqual:window[@"end_day"]]) return NO;
    NSTimeInterval days = [end timeIntervalSinceDate:start] / 86400;
    if (days < 1 || days > 7) return NO;
    formatter.timeZone = zone;
    formatter.dateFormat = @"yyyy-MM-dd HH:mm:ss";
    for (NSString *day in @[window[@"start_day"],window[@"end_day"]]) {
        NSString *midnight = [day stringByAppendingString:@" 00:00:00"];
        NSDate *boundary = [formatter dateFromString:midnight];
        if (!boundary || ![[formatter stringFromDate:boundary] isEqual:midnight]) return NO;
    }
    return YES;
}

static BOOL canvasAgendaResult(NSDictionary *value, NSDictionary *publisher) {
    if (![value isKindOfClass:NSDictionary.class]) return NO;
    NSArray *fields = @[@"profile",@"origin",@"course_id",@"deadline_window",@"in_window",@"unresolved",
                       @"outside_window_count",@"coverage_complete"];
    if (value[@"assignment_continuation"]) {
        if (!canvasPattern(value[@"assignment_continuation"],@"\\A[a-f0-9]{32}\\z",32)) return NO;
        fields = [fields arrayByAddingObject:@"assignment_continuation"];
    }
    if (!keys(value,fields) || ![value[@"profile"] isEqual:@"canvas-discover-assignment-deadlines-v1"] ||
        !canvasPublisher(publisher) || ![value[@"origin"] isEqual:publisher[@"origin"]] ||
        !canvasID(value[@"course_id"]) || !canvasAgendaWindow(value[@"deadline_window"]) ||
        !boolean(value[@"coverage_complete"]) || [value[@"coverage_complete"] boolValue]) return NO;
    NSArray *selected = value[@"in_window"], *unresolved = value[@"unresolved"];
    NSNumber *outside = value[@"outside_window_count"];
    if (![selected isKindOfClass:NSArray.class] || selected.count>10 ||
        ![unresolved isKindOfClass:NSArray.class] || unresolved.count>10 || !integer(outside) ||
        [outside compare:@0]==NSOrderedAscending || [outside compare:@10]==NSOrderedDescending ||
        selected.count + unresolved.count + outside.unsignedIntegerValue > 10) return NO;
    NSMutableSet *ids = [NSMutableSet set];
    for (id row in [selected arrayByAddingObjectsFromArray:unresolved]) {
        if (![row isKindOfClass:NSDictionary.class]) return NO;
        BOOL known = [selected indexOfObjectIdenticalTo:row] != NSNotFound;
        NSString *state = row[@"due_state"];
        BOOL unknown = [state isEqual:@"unknown-offset"];
        NSArray *shape = known || unknown ? @[@"assignment_id",@"title",@"due_state",@"due_at"] :
            @[@"assignment_id",@"title",@"due_state"];
        if (!keys(row,shape) || !canvasID(row[@"assignment_id"]) || [ids containsObject:row[@"assignment_id"]] ||
            !canvasDraftText(row[@"title"],256,NO)) return NO;
        if (known || unknown) {
            NSString *due = row[@"due_at"];
            if (!canvasPattern(due,@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})\\z",32) ||
                [due hasSuffix:@"-00:00"] != unknown || (known && ![state isEqual:@"value"])) return NO;
        } else if (![@[@"missing",@"null",@"invalid"] containsObject:state ?: NSNull.null]) return NO;
        [ids addObject:row[@"assignment_id"]];
    }
    return YES;
}

static BOOL canvasDiscovery(NSString *operation) {
    return [@[@"discover-courses", @"discover-syllabus", @"discover-assignments", @"discover-assignment-deadlines", @"discover-calendar", @"inspect-syllabus-file", @"read-syllabus-pdf"] containsObject:operation ?: @""];
}
static BOOL canvasClue(id value) {
    if (![value isKindOfClass:NSString.class] || [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding]>48) return NO;
    return canvasPattern(value, @"\\A(?:[A-Za-z]{2,8}[ -]?[0-9]{3,5}|\\p{L}[\\p{L}\\p{M}]{1,23}(?: \\p{L}[\\p{L}\\p{M}]{1,23}){0,3})\\z", 48);
}
static BOOL canvasDiscoveryResult(NSDictionary *value, NSString *operation, NSDictionary *publisher) {
    BOOL courses = [operation isEqual:@"discover-courses"];
    NSArray *fields = courses ? @[@"profile",@"origin",@"course_clue",@"matches",@"coverage_complete"] :
        @[@"profile",@"origin",@"course_id",@"resource_sha256",@"contacts",@"omitted_contacts"];
    if (!courses && [value isKindOfClass:NSDictionary.class] && value[@"file_references"]) {
        fields = [fields arrayByAddingObject:@"file_references"];
        NSArray *files = value[@"file_references"];
        if (![files isKindOfClass:NSArray.class] || files.count > 8 || [NSSet setWithArray:files].count != files.count) return NO;
        for (id file in files) if (!canvasID(file)) return NO;
    }
    if (!courses && [value isKindOfClass:NSDictionary.class] && value[@"course_time_zone"]) {
        fields = [fields arrayByAddingObject:@"course_time_zone"];
        if (!canvasPattern(value[@"course_time_zone"],@"\\A(UTC|[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)+)\\z",80))
            return NO;
    }
    if (!courses && [value isKindOfClass:NSDictionary.class] && value[@"syllabus_unavailable"]) {
        fields = [fields arrayByAddingObject:@"syllabus_unavailable"];
        if (!boolean(value[@"syllabus_unavailable"]) || ![value[@"syllabus_unavailable"] boolValue] ||
            ![value[@"contacts"] isEqual:@[]] || ![value[@"omitted_contacts"] isEqual:@0] ||
            ![value[@"teachers"] isKindOfClass:NSArray.class]) return NO;
    }
    if (!courses && [value isKindOfClass:NSDictionary.class] && value[@"teachers"]) {
        fields = [fields arrayByAddingObjectsFromArray:@[@"teachers", @"student_sections"]];
        NSArray *sections = value[@"student_sections"];
        if (![sections isKindOfClass:NSArray.class] || sections.count > 128) return NO;
        for (id section in sections) if (!canvasID(section)) return NO;
        NSArray *teachers = value[@"teachers"];
        if (![teachers isKindOfClass:NSArray.class] || teachers.count > 16) return NO;
        for (NSDictionary *row in teachers) {
            if (!keys(row,@[@"name",@"section_id",@"address"]) ||
                ![row[@"name"] isKindOfClass:NSString.class] ||
                [row[@"name"] lengthOfBytesUsingEncoding:NSUTF8StringEncoding] > 256 ||
                (row[@"section_id"] != NSNull.null && !canvasID(row[@"section_id"])) ||
                (row[@"address"] != NSNull.null && !canvasPattern(row[@"address"],@"\\A[!-~]+\\z",254))) return NO;
        }
    }
    if (!keys(value, fields) || !canvasPublisher(publisher) || ![value[@"origin"] isEqual:publisher[@"origin"]] ||
        ![value[@"profile"] isEqual:[NSString stringWithFormat:@"canvas-%@-v1", operation]]) return NO;
    NSArray *rows = value[courses ? @"matches" : @"contacts"];
    if (![rows isKindOfClass:NSArray.class] || rows.count > (courses ? 20 : 16)) return NO;
    if (courses) {
        if (!canvasClue(value[@"course_clue"]) || !boolean(value[@"coverage_complete"]) ||
            [value[@"coverage_complete"] boolValue]) return NO;
        NSMutableSet *seen=[NSMutableSet set];
        NSISO8601DateFormatter *utc=[NSISO8601DateFormatter new];
        utc.timeZone=[NSTimeZone timeZoneForSecondsFromGMT:0];
        for (NSDictionary *row in rows) {
            if ((!keys(row,@[@"course_id",@"code",@"name"]) && !keys(row,@[@"course_id",@"code",@"name",@"course_dates"])) ||
                !canvasID(row[@"course_id"]) || [seen containsObject:row[@"course_id"]] ||
                ![row[@"name"] isKindOfClass:NSString.class] || [row[@"name"] length] > 256 ||
                ![row[@"code"] isKindOfClass:NSString.class] || [row[@"code"] length] > 256) return NO;
            [seen addObject:row[@"course_id"]];
            id dates=row[@"course_dates"];
            if (dates) {
                if (!keys(dates,@[@"start",@"end"])) return NO;
                NSString *pattern=@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\\z";
                if (!canvasPattern(dates[@"start"],pattern,20) || !canvasPattern(dates[@"end"],pattern,20) ||
                    [dates[@"start"] compare:dates[@"end"]] != NSOrderedAscending) return NO;
                for (NSString *date in @[dates[@"start"],dates[@"end"]]) {
                    NSDate *instant=[utc dateFromString:date];
                    if (!instant || ![[utc stringFromDate:instant] isEqual:date]) return NO;
                }
            }
        }
    } else {
        if (!canvasID(value[@"course_id"]) || !canvasPattern(value[@"resource_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
            !integer(value[@"omitted_contacts"]) || [value[@"omitted_contacts"] longLongValue] < 0) return NO;
        for (NSDictionary *row in rows) {
            if (!keys(row,@[@"address",@"line",@"excerpt"]) || !canvasPattern(row[@"address"],@"\\A[!-~]+\\z",254) ||
                !integer(row[@"line"]) || [row[@"line"] longLongValue] < 1 ||
                [row[@"line"] longLongValue] > 16384) return NO;
            id excerpt = row[@"excerpt"];
            if (excerpt != NSNull.null && (![excerpt isKindOfClass:NSString.class] ||
                [excerpt lengthOfBytesUsingEncoding:NSUTF8StringEncoding] > 256 ||
                ![excerpt containsString:row[@"address"]])) return NO;
        }
    }
    return YES;
}
static BOOL gmailOperation(NSString *operation) {
    return [@[@"gmail-status", @"gmail-begin", @"gmail-disconnect", @"gmail-cancel-sign-in", @"gmail-activity"] containsObject:operation ?: @""];
}

static BOOL gmailStorageOperation(NSString *operation) {
    return [@[@"gmail-storage-status", @"gmail-retain-sender", @"gmail-resume-sender", @"gmail-forget-sender"]
        containsObject:operation ?: @""];
}

static BOOL googleResult(NSDictionary *result, NSString *operation, NSString *purpose, NSArray *workspaceScopes) {
    BOOL send = [purpose isEqual:@"gmail"];
    BOOL begins = [operation isEqual:[purpose stringByAppendingString:@"-begin"]];
    NSArray *fields = @[@"profile", @"generation", @"phase", @"email"];
    if (begins) fields = [fields arrayByAddingObject:@"authorization_url"];
    if (!keys(result, fields) || ![result[@"profile"] isEqual:[purpose stringByAppendingString:@"-desktop-control-v1"]] ||
        !canvasGeneration(result[@"generation"])) return NO;
    NSString *phase = result[@"phase"];
    if (![@[@"unconfigured",@"disconnected",@"awaiting-consent",@"exchanging",@"connected",@"expired",@"consent-declined"] containsObject:phase]) return NO;
    BOOL hasEmail = [@[@"connected",@"expired"] containsObject:phase];
    if (hasEmail ? !canvasPattern(result[@"email"], @"\\A[!-~]+@[!-~]+\\z", 254) : result[@"email"] != NSNull.null) return NO;
    BOOL ends = [operation isEqual:[purpose stringByAppendingString:@"-disconnect"]] ||
        [operation isEqual:[purpose stringByAppendingString:@"-cancel-sign-in"]];
    if (!begins) return !ends || [phase isEqual:@"disconnected"];

    NSString *url = result[@"authorization_url"];
    if (![phase isEqual:@"awaiting-consent"] || !canvasPattern(url, @"\\A[!-~]+\\z", 4096) ||
        ![url hasPrefix:@"https://accounts.google.com/o/oauth2/v2/auth?"]) return NO;
    NSURLComponents *parts = [NSURLComponents componentsWithString:url];
    if (!parts || parts.fragment || parts.queryItems.count != (send ? 9 : 8)) return NO;
    NSMutableDictionary *query = [NSMutableDictionary dictionary];
    for (NSURLQueryItem *item in parts.queryItems) {
        if (!item.value || query[item.name]) return NO;
        query[item.name] = [item.value stringByReplacingOccurrencesOfString:@"+" withString:@" "];
    }
    NSString *redirect = query[@"redirect_uri"];
    NSInteger port = [NSURLComponents componentsWithString:redirect ?: @""].port.integerValue;
    NSString *callback = send ? @"gmail" : ([purpose isEqual:@"inbox"] ? @"gmail-metadata" : workspaceScopes ? @"workspace" : @"calendar");
    NSString *scope = send ? @"gmail.send" : ([purpose isEqual:@"inbox"] ? @"gmail.metadata" : @"calendar.events.owned.readonly");
    return canvasPattern(query[@"client_id"], @"\\A[A-Za-z0-9_-]{1,180}[.]apps[.]googleusercontent[.]com\\z", 215) &&
        canvasPattern(redirect, @"\\Ahttp://127[.]0[.]0[.]1:[0-9]{4,5}/(gmail|gmail-metadata|calendar|workspace)/oauth/callback\\z", 64) &&
        [redirect hasSuffix:[NSString stringWithFormat:@"/%@/oauth/callback", callback]] && port >= 1024 && port <= 65535 &&
        [query[@"scope"] isEqual:workspaceScopes ? [workspaceScopes componentsJoinedByString:@" "] : [@"openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/" stringByAppendingString:scope]] &&
        [query[@"response_type"] isEqual:@"code"] && (send ? [query[@"access_type"] isEqual:@"offline"] : query[@"access_type"] == nil) &&
        [query[@"prompt"] isEqual:@"select_account consent"] && [query[@"code_challenge_method"] isEqual:@"S256"] &&
        canvasPattern(query[@"state"], @"\\A[A-Za-z0-9_-]{43}\\z", 43) &&
        canvasPattern(query[@"code_challenge"], @"\\A[A-Za-z0-9_-]{43}\\z", 43);
}

static NSDictionary *workspacePurposeScopes(void) {
    return @{@"gmail-inbox":@"https://www.googleapis.com/auth/gmail.metadata",
             @"gmail-send":@"https://www.googleapis.com/auth/gmail.send",
             @"calendar-read":@"https://www.googleapis.com/auth/calendar.events.owned.readonly"};
}

static BOOL gmailResult(NSDictionary *result, NSString *operation) {
    return googleResult(result, operation, @"gmail", nil);
}

static BOOL googleCalendarAvailabilityAction(NSString *action) {
    return [@[@"availability-start", @"availability-pause", @"availability-status", @"availability-suggest", @"availability-fit"] containsObject:action ?: @""];
}

static BOOL googleCalendarAvailabilityOperation(NSString *op) {
    if ([op hasPrefix:@"workspace-"]) op = [op substringFromIndex:10];
    return [op hasPrefix:@"calendar-"] && googleCalendarAvailabilityAction([op substringFromIndex:9]);
}

static BOOL googleCalendarChangeAction(NSString *action) {
    return [@[@"change-begin", @"change-refresh", @"change-pause", @"change-resume", @"change-clear", @"change-retain", @"change-restore", @"change-delete-retained", @"change-retained-status", @"change-delete-saved", @"change-restore-saved"]
        containsObject:action ?: @""];
}

static BOOL googleCalendarChangeUsesDay(NSString *action) {
    return [@[@"change-begin", @"change-restore", @"change-delete-retained"] containsObject:action ?: @""];
}

static BOOL googleCalendarChangeOperation(NSString *operation) {
    if ([operation hasPrefix:@"workspace-"]) operation = [operation substringFromIndex:10];
    return [operation hasPrefix:@"calendar-"] && ![operation isEqual:@"calendar-change-restore-saved"] &&
        googleCalendarChangeAction([operation substringFromIndex:9]);
}

static BOOL calendarSavedWindow(id start, id end) {
    NSISO8601DateFormatter *utc = [NSISO8601DateFormatter new];
    utc.timeZone = [NSTimeZone timeZoneForSecondsFromGMT:0];
    NSMutableArray<NSDate *> *dates = [NSMutableArray array];
    for (id value in @[start ?: NSNull.null,end ?: NSNull.null]) {
        if (!canvasPattern(value,@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+]00:00)\\z",25)) return NO;
        NSString *normalized = [value hasSuffix:@"Z"] ? value :
            [[value substringToIndex:19] stringByAppendingString:@"Z"];
        NSDate *date = [utc dateFromString:normalized];
        if (!date || ![[utc stringFromDate:date] isEqual:normalized]) return NO;
        [dates addObject:date];
    }
    NSTimeInterval span = [dates.lastObject timeIntervalSinceDate:dates.firstObject];
    return span > 0 && span <= 7*86400;
}

static BOOL calendarAvailabilityPlan(NSDictionary *plan) {
    if (!keys(plan,@[@"start",@"end",@"blocks"]) || !calendarSavedWindow(plan[@"start"],plan[@"end"]) ||
        ![plan[@"blocks"] isKindOfClass:NSArray.class] || [plan[@"blocks"] count] > 64) return NO;
    for (id block in plan[@"blocks"])
        if (!keys(block,@[@"start",@"end"]) || !calendarSavedWindow(block[@"start"],block[@"end"])) return NO;
    return YES;
}

static BOOL googleCalendarChangeResult(NSDictionary *result, NSString *operation) {
    if ([operation hasPrefix:@"workspace-"]) operation = [operation substringFromIndex:10];
    if (![result isKindOfClass:NSDictionary.class] || !canvasGeneration(result[@"generation"]) ||
        ![result[@"profile"] isEqual:@"calendar-change-review-v1"]) return NO;
    NSString *phase = result[@"status"];
    NSArray *counts = @[];
    if ([operation isEqual:@"calendar-change-begin"]) {
        if ([phase isEqual:@"reviewed"]) counts = @[@"count"];
        else if (![phase isEqual:@"incomplete"]) return NO;
    } else if ([operation isEqual:@"calendar-change-refresh"]) {
        if ([phase isEqual:@"compared"]) counts = @[@"added", @"removed", @"changed"];
        else if (![@[@"incomplete", @"busy"] containsObject:phase]) return NO;
    } else if ([operation isEqual:@"calendar-change-retain"] || [operation isEqual:@"calendar-change-restore"]) {
        BOOL restore = [operation isEqual:@"calendar-change-restore"];
        NSArray *fields = restore ? @[@"profile",@"generation",@"status",@"expires",@"start",@"end"] :
            @[@"profile",@"generation",@"status",@"expires"];
        return [phase isEqual:restore ? @"restored" : @"retained"] && keys(result,fields) &&
            canvasGeneration(result[@"expires"]) && [result[@"expires"] unsignedLongLongValue] < 9007199254740992ULL &&
            (!restore || ([result[@"start"] isKindOfClass:NSString.class] && [result[@"end"] isKindOfClass:NSString.class]));
    } else if ([operation isEqual:@"calendar-change-retained-status"]) {
        if ([phase isEqual:@"not-retained"]) return keys(result,@[@"profile",@"generation",@"status"]);
        return [phase isEqual:@"retained-status"] &&
            keys(result,@[@"profile",@"generation",@"status",@"expires",@"start",@"end",@"retained_version"]) &&
            canvasPattern(result[@"retained_version"],@"\\A[a-f0-9]{64}\\z",64) &&
            canvasGeneration(result[@"expires"]) && [result[@"expires"] unsignedLongLongValue] > 0 &&
            [result[@"expires"] unsignedLongLongValue] < 9007199254740992ULL &&
            calendarSavedWindow(result[@"start"],result[@"end"]);
    } else if ([@[@"calendar-change-delete-retained",@"calendar-change-delete-saved"] containsObject:operation]) {
        return [phase isEqual:@"deleted-retained"] && keys(result,@[@"profile",@"generation",@"status",@"existed"]) &&
            boolean(result[@"existed"]);
    } else {
        NSString *expected = [operation isEqual:@"calendar-change-pause"] ? @"paused" :
            [operation isEqual:@"calendar-change-resume"] ? @"resumed" : @"cleared";
        if (![phase isEqual:expected]) return NO;
    }
    if (!keys(result, [@[@"profile", @"generation", @"status"] arrayByAddingObjectsFromArray:counts])) return NO;
    for (NSString *key in counts)
        if (!canvasGeneration(result[key]) || [result[key] unsignedLongLongValue] > 50) return NO;
    return ![phase isEqual:@"compared"] ||
        MAX([result[@"added"] unsignedLongLongValue], [result[@"removed"] unsignedLongLongValue]) +
        [result[@"changed"] unsignedLongLongValue] <= 50;
}

static BOOL googleCalendarOperation(NSString *operation) {
    return googleCalendarChangeOperation(operation) || [@[@"calendar-status", @"calendar-begin", @"calendar-disconnect", @"calendar-cancel-sign-in", @"calendar-read-primary", @"calendar-plan-date-exclusion"]
        containsObject:operation ?: @""];
}

static BOOL workspaceLabelOperation(NSString *operation) {
    return [@[@"workspace-inbox-list-labels", @"workspace-inbox-read-label", @"workspace-inbox-cancel-label"]
        containsObject:operation ?: @""];
}

static NSString *gmailLabelOperation(NSString *operation, NSString *workspaceAction) {
    return [workspaceAction isEqual:@"preview-inbox-label"] ? [@"workspace-" stringByAppendingString:operation] : operation;
}

static BOOL workspaceThreadOperation(NSString *operation) {
    return [@[@"workspace-inbox-thread-sample",@"workspace-inbox-read-thread-headers"]
        containsObject:operation ?: @""];
}

static BOOL gmailInboxOperation(NSString *operation) {
    return workspaceThreadOperation(operation) || workspaceLabelOperation(operation) || [@[@"inbox-status", @"inbox-begin", @"inbox-disconnect", @"inbox-cancel-sign-in", @"inbox-read-headers",
              @"inbox-list-labels", @"inbox-read-label", @"inbox-cancel-label", @"inbox-read-thread-headers"]
        containsObject:operation ?: @""];
}

static BOOL gmailLabelChoices(NSDictionary *result) {
    if (!keys(result,@[@"profile",@"generation",@"ticket",@"names",@"limited"]) ||
        ![result[@"profile"] isEqual:@"gmail-label-choices-v1"] || !canvasGeneration(result[@"generation"]) ||
        !canvasPattern(result[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) || !boolean(result[@"limited"]) ||
        ![result[@"names"] isKindOfClass:NSArray.class] || [result[@"names"] count]>20) return NO;
    NSMutableSet *names=[NSMutableSet set];
    for (id name in result[@"names"]) {
        if (!canvasDraftText(name,120,NO) || [names containsObject:name]) return NO;
        [names addObject:name];
    }
    return YES;
}

static BOOL gmailMetadataRow(NSDictionary *row) {
    if (!keys(row, @[@"message_id", @"internal_date", @"from_header", @"subject_header"]) ||
        !canvasPattern(row[@"message_id"], @"\\A[A-Za-z0-9_-]{1,128}\\z", 128) ||
        !canvasPattern(row[@"internal_date"], @"\\A[0-9T:.+-]{25,32}\\z", 32)) return NO;
    for (NSString *field in @[@"from_header", @"subject_header"]) {
        if (row[field] != NSNull.null && !canvasDraftText(row[field], 400, NO)) return NO;
    }
    return YES;
}

static BOOL gmailInboxReadResult(NSDictionary *result, BOOL label) {
    NSArray *fields=@[@"profile", @"generation", @"rows", @"listed_count", @"omitted_count",
                      @"page_complete", @"usable_complete", @"scope"];
    if (label) fields=[fields arrayByAddingObject:@"label_name"];
    BOOL sent=!label && [result[@"profile"] isEqual:@"gmail-sent-header-preview-v1"];
    if (!keys(result,fields) ||
        ![result[@"profile"] isEqual:label?@"gmail-label-header-preview-v1":sent?@"gmail-sent-header-preview-v1":@"gmail-inbox-header-preview-v1"] ||
        ![result[@"scope"] isEqual:label?@"selected-label-header-preview":sent?@"sent-thread-header-preview":@"inbox-header-preview"] ||
        (label && !canvasDraftText(result[@"label_name"],120,NO)) || !canvasGeneration(result[@"generation"]) ||
        !canvasGeneration(result[@"listed_count"]) || !canvasGeneration(result[@"omitted_count"]) ||
        !boolean(result[@"page_complete"]) || !boolean(result[@"usable_complete"]) ||
        ![result[@"rows"] isKindOfClass:NSArray.class]) return NO;
    NSArray *rows = result[@"rows"];
    NSUInteger listed = [result[@"listed_count"] unsignedIntegerValue], omitted = [result[@"omitted_count"] unsignedIntegerValue];
    if (listed > 5 || omitted > listed || rows.count != listed - omitted ||
        [result[@"usable_complete"] boolValue] != ([result[@"page_complete"] boolValue] && omitted == 0)) return NO;
    for (NSDictionary *row in rows) if (!gmailMetadataRow(row)) return NO;
    return YES;
}

static BOOL gmailThreadReadResult(NSDictionary *result) {
    NSArray *fields = @[@"profile",@"generation",@"selected_message_id",@"scope",@"rows"];
    id receipt = result[@"followup_source_receipt"];
    if (receipt) fields = [fields arrayByAddingObject:@"followup_source_receipt"];
    if (!keys(result,fields) || (receipt && !canvasPattern(receipt,@"\\A[a-f0-9]{32}\\z",32)) ||
        ![result[@"profile"] isEqual:@"gmail-thread-header-preview-v1"] ||
        ![result[@"scope"] isEqual:@"selected-thread-headers"] || !canvasGeneration(result[@"generation"]) ||
        ![result[@"rows"] isKindOfClass:NSArray.class]) return NO;
    NSArray *rows=result[@"rows"];
    if (!rows.count || rows.count>8) return NO;
    NSMutableSet *seen=[NSMutableSet set];
    BOOL selectedSent = NO;
    for (NSDictionary *row in rows) {
        if (!keys(row, @[@"message_id", @"internal_date", @"from_header", @"subject_header", @"mailbox_state"]) ||
            ![@[@"sent", @"inbox", @"sent-and-inbox", @"draft", @"other"] containsObject:row[@"mailbox_state"]] ||
            [seen containsObject:row[@"message_id"]]) return NO;
        NSMutableDictionary *headers=[row mutableCopy];
        [headers removeObjectForKey:@"mailbox_state"];
        if (!gmailMetadataRow(headers)) return NO;
        [seen addObject:row[@"message_id"]];
        if ([row[@"message_id"] isEqual:result[@"selected_message_id"]])
            selectedSent = [row[@"mailbox_state"] isEqual:@"sent"];
    }
    return [seen containsObject:result[@"selected_message_id"]] && (!receipt || selectedSent);
}

static NSDictionary *googleCalendarCivilDay(NSString *day, NSTimeZone *zone, NSDate *now) {
    if (!zone || !now || !canvasPattern(day,@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10)) return nil;
    NSCalendar *calendar=[[NSCalendar alloc] initWithCalendarIdentifier:NSCalendarIdentifierGregorian];
    calendar.timeZone=zone;
    NSDateFormatter *civil=[NSDateFormatter new];
    civil.locale=[[NSLocale alloc] initWithLocaleIdentifier:@"en_US_POSIX"];
    civil.calendar=calendar; civil.timeZone=zone; civil.lenient=NO; civil.dateFormat=@"yyyy-MM-dd HH:mm";
    NSString *noon=[day stringByAppendingString:@" 12:00"];
    NSDate *parsed=[civil dateFromString:noon];
    if (!parsed || ![[civil stringFromDate:parsed] isEqual:noon]) return nil;
    NSDate *intervalStart=nil;
    NSTimeInterval duration=0;
    if (![calendar rangeOfUnit:NSCalendarUnitDay startDate:&intervalStart interval:&duration forDate:parsed]) return nil;
    NSDate *today=[calendar startOfDayForDate:now];
    NSDate *limit=[calendar dateByAddingUnit:NSCalendarUnitDay value:7 toDate:today options:0];
    if (!intervalStart || !limit || [intervalStart compare:today]==NSOrderedAscending ||
        [intervalStart compare:limit]!=NSOrderedAscending || duration<=0 || duration>172800) return nil;
    NSISO8601DateFormatter *utc=[NSISO8601DateFormatter new];
    utc.timeZone=[NSTimeZone timeZoneForSecondsFromGMT:0];
    return @{@"start":[utc stringFromDate:intervalStart],@"end":[utc stringFromDate:[intervalStart dateByAddingTimeInterval:duration]],
        @"requested_day":day,@"day_zone":zone.name};
}

static BOOL googleCalendarReadResult(NSDictionary *result) {
    if (![result isKindOfClass:NSDictionary.class]) return NO;
    NSArray *fields=@[@"profile", @"generation", @"start", @"end", @"calendar", @"calendar_zone",
        @"requested_event_types", @"candidates", @"omitted_count", @"page_complete",
        @"usable_complete", @"covers_other_calendars"];
    if (result[@"messages_reply_available"]) {
        if (!boolean(result[@"messages_reply_available"]) || ![result[@"messages_reply_available"] boolValue] ||
            ![result[@"usable_complete"] isEqual:@YES]) return NO;
        fields=[fields arrayByAddingObject:@"messages_reply_available"];
    }
    if (result[@"calendar_receipt"]) {
        if (!canvasPattern(result[@"calendar_receipt"],@"\\A[a-f0-9]{32}\\z",32) ||
            ![result[@"usable_complete"] isEqual:@YES]) return NO;
        fields=[fields arrayByAddingObject:@"calendar_receipt"];
    }
    if (!keys(result,fields) ||
        ![result[@"profile"] isEqual:@"calendar-primary-window-v1"] || !canvasGeneration(result[@"generation"]) ||
        ![result[@"calendar"] isEqual:@"primary"] || ![result[@"calendar_zone"] isKindOfClass:NSString.class] ||
        ![result[@"candidates"] isKindOfClass:NSArray.class] || [result[@"candidates"] count] > 50 ||
        !boolean(result[@"usable_complete"])) return NO;
    if (result[@"calendar_receipt"] && [result[@"candidates"] count] == 0) return NO;
    for (NSDictionary *row in result[@"candidates"]) {
        if (!keys(row, @[@"event_id", @"status", @"title", @"timing", @"blocks_time"]) ||
            (row[@"title"] != NSNull.null && ![row[@"title"] isKindOfClass:NSString.class]) ||
            ![row[@"timing"] isKindOfClass:NSDictionary.class] || !boolean(row[@"blocks_time"])) return NO;
    }
    return YES;
}

static BOOL gmailStorageResult(NSDictionary *result, NSString *operation) {
    if ([operation isEqual:@"gmail-resume-sender"] && [result isKindOfClass:NSDictionary.class] &&
        [result[@"profile"] isEqual:@"gmail-saved-reconnect-v1"])
        return keys(result, @[@"profile", @"generation"]) && canvasGeneration(result[@"generation"]);
    if ([operation isEqual:@"gmail-resume-sender"])
        return gmailResult(result, @"gmail-status") && [result[@"phase"] isEqual:@"connected"];
    if (![operation isEqual:@"gmail-storage-status"])
        return keys(result, @[@"profile", @"generation"]) && canvasGeneration(result[@"generation"]) &&
            [result[@"profile"] isEqual:[operation stringByAppendingString:@"-v1"]];
    if (!keys(result, @[@"profile", @"generation", @"phase", @"email", @"subject", @"client_id"]) ||
        ![result[@"profile"] isEqual:@"gmail-storage-status-v1"] ||
        !canvasGeneration(result[@"generation"]) ||
        !canvasPattern(result[@"client_id"], @"\\A[A-Za-z0-9_-]{1,180}[.]apps[.]googleusercontent[.]com\\z", 207)) return NO;
    NSString *phase = result[@"phase"];
    BOOL known = [@[@"connected", @"expired"] containsObject:phase];
    if ([phase isEqual:@"unconfigured"] || (known ?
        !canvasPattern(result[@"subject"], @"\\A[A-Za-z0-9_-]{1,255}\\z", 255) :
        result[@"subject"] != NSNull.null)) return NO;
    return gmailResult(@{@"profile":@"gmail-desktop-control-v1", @"phase":phase,
                         @"generation":result[@"generation"], @"email":result[@"email"]}, @"gmail-status");
}
static BOOL smsLinkOperation(NSString *op) {
    return [@[@"sms-link-begin", @"sms-link-status", @"sms-link-enable", @"sms-link-disable"] containsObject:op ?: @""];
}
static BOOL smsOperation(NSString *op) {
    return smsLinkOperation(op) || [@[@"sms-review", @"sms-send", @"sms-cancel"] containsObject:op ?: @""];
}

static NSDictionary *canvasProfessorOrigin(NSDictionary *value) {
    if (value[@"sms_origin"]) return @{@"sms_origin":value[@"sms_origin"]};
    if (value[@"messages_origin"]) return @{@"messages_origin":value[@"messages_origin"]};
    return @{};
}

static BOOL smsDraftFields(NSDictionary *value) {
    return keys(value, @[@"inbound", @"body"]) &&
        canvasPattern(value[@"inbound"], @"\\A[A-Za-z0-9_-]{1,128}\\z", 128) &&
        canvasDraftText(value[@"body"], 6400, YES);
}

static BOOL smsResult(NSDictionary *result, NSString *op) {
    if (![result isKindOfClass:NSDictionary.class] || ![result[@"status"] isKindOfClass:NSString.class]) return NO;
    NSString *status = result[@"status"];
    if (smsLinkOperation(op)) {
        BOOL challenge = [op isEqual:@"sms-link-begin"] && [status isEqual:@"texting-link-pending"];
        BOOL proved = [op isEqual:@"sms-link-status"] && [status isEqual:@"texting-link-proved"];
        if (challenge || proved) {
            NSArray *fields = challenge ? @[@"status", @"message", @"sender", @"destination", @"expires_in"]
                                        : @[@"status", @"sender", @"destination", @"proof"];
            return keys(result, fields) &&
                (!proved || canvasPattern(result[@"proof"], @"\\A[a-f0-9]{64}\\z", 64)) &&
                canvasPattern(result[@"sender"], @"\\A\\+[1-9][0-9]{7,14}\\z", 16) &&
                canvasPattern(result[@"destination"], @"\\A\\+[1-9][0-9]{7,14}\\z", 16) &&
                ![result[@"sender"] isEqual:result[@"destination"]] &&
                (!challenge || (canvasPattern(result[@"message"], @"\\AIMPERIUM LINK [A-Za-z0-9_-]{22}\\z", 36)
                                 && integer(result[@"expires_in"]) && [result[@"expires_in"] isEqual:@300]));
        }
        return keys(result, @[@"status"]) && [@[@"texting-refused", @"texting-link-unavailable",
            @"texting-link-wait", @"texting-link-pending", @"texting-link-expired",
            @"texting-enabled", @"texting-disabled"] containsObject:status];
    }
    if ([op isEqual:@"sms-review"] && [status isEqual:@"texting-review"]) {
        return keys(result, @[@"status", @"inbound", @"body", @"approval", @"recipient", @"sending_number"]) &&
            smsDraftFields(@{@"inbound":result[@"inbound"], @"body":result[@"body"]}) &&
            canvasPattern(result[@"approval"], @"\\A[A-Za-z0-9_-]{32}\\z", 32) &&
            canvasPattern(result[@"recipient"], @"\\A\\+[1-9][0-9]{7,14}\\z", 16) &&
            canvasPattern(result[@"sending_number"], @"\\A\\+[1-9][0-9]{7,14}\\z", 16) &&
            ![result[@"recipient"] isEqual:result[@"sending_number"]];
    }
    if ([op isEqual:@"sms-cancel"]) {
        return keys(result, @[@"status"]) && [@[@"texting-canceled", @"texting-refused"] containsObject:status];
    }
    if ([@[@"texting-provider-accepted", @"texting-delivered", @"texting-undelivered"] containsObject:status]) {
        return keys(result, @[@"status", @"provider_receipt"]) &&
            canvasPattern(result[@"provider_receipt"], @"\\A[A-Za-z0-9_-]{1,128}\\z", 128);
    }
    return keys(result, @[@"status"]) && [@[@"texting-disabled", @"texting-unavailable", @"texting-refused",
        @"texting-not-submitted", @"texting-outcome-unknown"] containsObject:status];
}

static BOOL gmailReviewOperation(NSString *op) {
    return [@[@"gmail-review", @"gmail-send", @"gmail-cancel", @"gmail-recorded-outcome"] containsObject:op ?: @""];
}

static BOOL gmailReviewResult(NSDictionary *result, NSString *op) {
    if ([op isEqual:@"gmail-review"]) {
        if (keys(result, @[@"status"])) return [result[@"status"] isEqual:@"workspace-send-unavailable"];
        return keys(result, @[@"review_id", @"sender", @"recipient", @"subject", @"body"]) &&
            canvasPattern(result[@"review_id"], @"\\A[a-f0-9]{32}\\z", 32) &&
            canvasPattern(result[@"sender"], @"\\A[!-~]+@[!-~]+\\z", 254) &&
            canvasPattern(result[@"recipient"], @"\\A[!-~]+@[!-~]+\\z", 254) &&
            canvasDraftText(result[@"subject"], 120, NO) && canvasDraftText(result[@"body"], 512, YES);
    }
    if ([op isEqual:@"gmail-cancel"])
        return keys(result, @[@"status"]) && [result[@"status"] isEqual:@"review-cleared"];
    if ([op isEqual:@"gmail-recorded-outcome"]) {
        if (keys(result, @[@"status", @"receipt"]))
            return [result[@"status"] isEqual:@"gmail-already-accepted"] &&
                canvasPattern(result[@"receipt"], @"\\A[A-Za-z0-9_-]{1,128}\\z", 128);
        return keys(result, @[@"status"]) &&
            [@[@"gmail-journal-missing", @"gmail-refused", @"outcome-unknown"] containsObject:result[@"status"]];
    }
    if (keys(result, @[@"status", @"receipt"]))
        return [@[@"gmail-accepted", @"gmail-already-accepted"] containsObject:result[@"status"]] &&
            canvasPattern(result[@"receipt"], @"\\A[A-Za-z0-9_-]{1,128}\\z", 128);
    return keys(result, @[@"status"]) &&
        [@[@"outcome-unknown", @"gmail-refused", @"gmail-not-submitted"] containsObject:result[@"status"]];
}

static BOOL canvasStorageOperation(NSString *operation) {
    return [@[@"retain-refresh", @"resume-refresh", @"forget-refresh"] containsObject:operation ?: @""];
}

static NSString *const CanvasStorageOutcomeUnconfirmed =
    @"Canvas storage could not be confirmed. Open Saved accounts to check before retrying.";

static BOOL institutionKey(id value) {
    return canvasPattern(value, @"\\A[a-z][a-z0-9-]{0,39}\\z", 40);
}

static BOOL institutionList(NSDictionary *result) {
    if (!keys(result, @[@"profile", @"owner_generation", @"institutions"]) ||
        ![result[@"profile"] isEqual:@"owned-canvas-institutions-v1"] ||
        !canvasGeneration(result[@"owner_generation"]) ||
        ![result[@"institutions"] isKindOfClass:NSArray.class] || [result[@"institutions"] count] > 32)
        return NO;
    NSMutableSet *ids = [NSMutableSet set], *domains = [NSMutableSet set];
    for (NSDictionary *row in result[@"institutions"]) {
        if (!keys(row, @[@"key", @"label", @"domain"]) || !institutionKey(row[@"key"]) ||
            !canvasDraftText(row[@"label"], 96, NO) ||
            !canvasPattern(row[@"domain"], @"\\A(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}\\z", 253) ||
            [ids containsObject:row[@"key"]] || [domains containsObject:row[@"domain"]]) return NO;
        [ids addObject:row[@"key"]];
        [domains addObject:row[@"domain"]];
    }
    return YES;
}

static BOOL syllabusFileMetadata(NSDictionary *value, NSDictionary *publisher) {
    if (!keys(value, @[@"profile",@"origin",@"course_id",@"file_id",@"source_sha256",@"display_name",
                      @"declared_mime",@"declared_size",@"access",@"destination",@"bytes_admitted",
                      @"pdf_bytes_verified",@"recipient_verified"]) ||
        ![value[@"profile"] isEqual:@"canvas-syllabus-file-metadata-v1"] ||
        ![value[@"origin"] isEqual:publisher[@"origin"]] || !canvasID(value[@"course_id"]) ||
        !canvasID(value[@"file_id"]) || !canvasPattern(value[@"source_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        !canvasDraftText(value[@"display_name"],256,NO) ||
        !canvasPattern(value[@"declared_mime"],@"\\A[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+\\z",128) ||
        !canvasGeneration(value[@"declared_size"]) ||
        ![@[@"blocked",@"reported-available",@"unknown"] containsObject:value[@"access"]]) return NO;
    for (NSString *field in @[@"bytes_admitted",@"pdf_bytes_verified",@"recipient_verified"])
        if (!boolean(value[field]) || [value[field] boolValue]) return NO;
    NSDictionary *destination = value[@"destination"];
    if (!keys(destination,@[@"kind",@"host"])) return NO;
    if ([destination[@"kind"] isEqual:@"unavailable"]) return destination[@"host"] == NSNull.null;
    if (![@[@"same-origin",@"other-host"] containsObject:destination[@"kind"]] ||
        !canvasPattern(destination[@"host"],@"\\A[a-z0-9.-]{1,253}\\z",253)) return NO;
    NSString *host = [NSURLComponents componentsWithString:publisher[@"origin"]].host;
    return [destination[@"kind"] isEqual:@"same-origin"] == [destination[@"host"] isEqual:host];
}

static BOOL canvasRetentionOperation(NSString *op) {
    return [@[@"assignment-retention-confirm",@"assignment-retention-receipt"] containsObject:op];
}
static BOOL canvasLocalAssignmentOperation(NSString *op) {
    return [@[@"assignment-local-list",@"assignment-local-plan",@"assignment-local-withdraw",
              @"assignment-local-forget",@"assignment-local-propose",@"assignment-local-day",@"assignment-local-reminder"] containsObject:op];
}

static BOOL canvasLocalUTC(id value) {
    return canvasPattern(value,@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\\z",20);
}

static NSDate *canvasLocalMinuteDate(id value) {
    if (!canvasLocalUTC(value) || ![value hasSuffix:@":00Z"]) return nil;
    NSISO8601DateFormatter *format=[NSISO8601DateFormatter new];
    format.formatOptions=NSISO8601DateFormatWithInternetDateTime;
    format.timeZone=[NSTimeZone timeZoneForSecondsFromGMT:0];
    NSDate *date=[format dateFromString:value];
    return date && [[format stringFromDate:date] isEqual:value] ? date : nil;
}

static BOOL canvasLocalWindow(id first, id last, NSTimeInterval limit) {
    NSDate *start=canvasLocalMinuteDate(first), *end=canvasLocalMinuteDate(last);
    if (!start || !end) return NO;
    NSTimeInterval span=[end timeIntervalSinceDate:start];
    return span>0 && (!limit || span<=limit);
}

static BOOL calendarDateExclusionResult(NSDictionary *result) {
    if (!keys(result,@[@"profile",@"generation",@"day",@"zone",@"calendar_window",@"work_exclusion",@"summary",@"work_windows",@"fixed_overlap_windows"]) ||
        ![result[@"profile"] isEqual:@"calendar-date-exclusion-v1"] || !canvasGeneration(result[@"generation"])) return NO;
    NSDictionary *summary=result[@"summary"];
    NSDictionary *limits=@{@"planned_work_minutes":@1560,@"unplaced_work_minutes":@288000,
        @"fixed_overlap_count":@100,@"work_block_count":@1560,@"standard_work_minutes":@1560,
        @"work_items_starting_later":@100,@"work_items_without_a_block":@100};
    if (!keys(summary,limits.allKeys)) return NO;
    for (NSString *key in limits)
        if (!integer(summary[key]) || [summary[key] compare:@0]==NSOrderedAscending ||
            [summary[key] compare:limits[key]]==NSOrderedDescending) return NO;
    NSArray *windows=result[@"work_windows"];
    if (![windows isKindOfClass:NSArray.class] || windows.count!=MIN(8,[summary[@"work_block_count"] unsignedIntegerValue]))
        return NO;
    NSDictionary *day=result[@"calendar_window"], *excluded=result[@"work_exclusion"];
    if (!keys(day,@[@"start",@"end"]) || !keys(excluded,@[@"start",@"end"]) ||
        !canvasLocalWindow(day[@"start"],day[@"end"],26*3600) ||
        !canvasLocalWindow(excluded[@"start"],excluded[@"end"],26*3600) ||
        [excluded[@"start"] compare:day[@"start"]]==NSOrderedAscending ||
        [excluded[@"end"] compare:day[@"end"]]==NSOrderedDescending) return NO;
    NSArray *fixed=result[@"fixed_overlap_windows"];
    if (![fixed isKindOfClass:NSArray.class] || fixed.count!=MIN(8,[summary[@"fixed_overlap_count"] unsignedIntegerValue]))
        return NO;
    NSString *previousFixedStart=excluded[@"start"], *previousFixedEnd=excluded[@"start"];
    for (NSDictionary *window in fixed) {
        if (!keys(window,@[@"start",@"end"]) || !canvasLocalWindow(window[@"start"],window[@"end"],26*3600))
            return NO;
        NSString *first=window[@"start"], *last=window[@"end"];
        NSComparisonResult startOrder=[first compare:previousFixedStart];
        if (startOrder==NSOrderedAscending ||
            (startOrder==NSOrderedSame && [last compare:previousFixedEnd]==NSOrderedAscending) ||
            [last compare:excluded[@"end"]]==NSOrderedDescending) return NO;
        previousFixedStart=first;
        previousFixedEnd=last;
    }
    NSISO8601DateFormatter *formatter=[NSISO8601DateFormatter new];
    formatter.formatOptions=NSISO8601DateFormatWithInternetDateTime;
    formatter.timeZone=[NSTimeZone timeZoneForSecondsFromGMT:0];
    NSString *previous=day[@"start"];
    NSUInteger visibleMinutes=0;
    for (NSDictionary *window in windows) {
        if (!keys(window,@[@"start",@"end"]) || !canvasLocalUTC(window[@"start"]) || !canvasLocalUTC(window[@"end"]))
            return NO;
        NSString *first=window[@"start"], *last=window[@"end"];
        NSDate *start=[formatter dateFromString:first], *end=[formatter dateFromString:last];
        if (!start || !end || ![[formatter stringFromDate:start] isEqual:first] ||
            ![[formatter stringFromDate:end] isEqual:last] || [first compare:previous]==NSOrderedAscending ||
            [last compare:day[@"end"]]==NSOrderedDescending ||
            ([first compare:excluded[@"end"]]==NSOrderedAscending &&
             [last compare:excluded[@"start"]]==NSOrderedDescending)) return NO;
        NSTimeInterval seconds=[end timeIntervalSinceDate:start];
        if (seconds<=0 || seconds>26*3600 || fmod(seconds,60)!=0) return NO;
        visibleMinutes+=(NSUInteger)(seconds/60);
        previous=last;
    }
    NSUInteger planned=[summary[@"planned_work_minutes"] unsignedIntegerValue];
    NSUInteger hidden=[summary[@"work_block_count"] unsignedIntegerValue]-windows.count;
    return visibleMinutes+hidden<=planned && (hidden || visibleMinutes==planned);
}

static NSArray *calendarExactIntervals(NSDictionary *result) {
    NSMutableArray *intervals=[NSMutableArray array];
    NSISO8601DateFormatter *formatter=[NSISO8601DateFormatter new];
    formatter.timeZone=[NSTimeZone timeZoneForSecondsFromGMT:0];
    for (NSDictionary *event in result[@"candidates"]) {
        NSDictionary *time=event[@"timing"];
        if (![event[@"status"] isEqual:@"confirmed"] || ![event[@"blocks_time"] boolValue] ||
            ![time[@"kind"] isEqual:@"instant"]) continue;
        NSMutableDictionary *interval=[NSMutableDictionary dictionary];
        for (NSString *key in @[@"start",@"end"]) {
            NSString *value=time[key];
            if (!canvasPattern(value,@"\\A[0-9-]{10}T[0-9:]{5}:00(?:\\.0{1,6})?(?:Z|[+-][0-9:]{5})\\z",32)) break;
            NSString *withoutFraction=[value stringByReplacingOccurrencesOfString:@"\\.0{1,6}" withString:@""
                options:NSRegularExpressionSearch range:NSMakeRange(0,value.length)];
            NSDate *instant=[formatter dateFromString:withoutFraction];
            if (!instant) break;
            interval[key]=[formatter stringFromDate:instant];
        }
        if (interval.count==2 && canvasLocalWindow(interval[@"start"],interval[@"end"],26*3600) &&
            [interval[@"start"] compare:result[@"start"]]!=NSOrderedAscending &&
            [interval[@"end"] compare:result[@"end"]]!=NSOrderedDescending) [intervals addObject:[interval copy]];
    }
    return [intervals copy];
}

static BOOL canvasLocalDayPlan(id plan) {
    if (![plan isKindOfClass:NSDictionary.class]) return NO;
    NSArray *fields=@[@"start",@"end",@"blocks",@"omitted_blocks",@"assignment_minutes",@"remaining_minutes",@"needs_review",
                     @"notices",@"omitted_notices",@"unavailable_inputs",@"assignment_room",@"other_notice_counts"];
    id exclusion=plan[@"work_exclusion"];
    if (exclusion) {
        fields=[fields arrayByAddingObject:@"work_exclusion"];
        if (!keys(exclusion,@[@"start",@"end"]) || !canvasLocalWindow(exclusion[@"start"],exclusion[@"end"],24*3600))
            return NO;
    }
    if (!keys(plan,fields) ||
        !canvasLocalUTC(plan[@"start"]) || !canvasLocalUTC(plan[@"end"]) ||
        [plan[@"start"] compare:plan[@"end"]]!=NSOrderedAscending ||
        !boolean(plan[@"needs_review"]) || ![plan[@"blocks"] isKindOfClass:NSArray.class] ||
        [plan[@"blocks"] count]>12) return NO;
    for (NSString *key in @[@"omitted_blocks",@"assignment_minutes",@"remaining_minutes",@"assignment_room"])
        if (!canvasGeneration(plan[key])) return NO;
    if ([plan[@"assignment_minutes"] compare:@1]==NSOrderedAscending ||
        [plan[@"assignment_minutes"] compare:@2880]==NSOrderedDescending ||
        [plan[@"remaining_minutes"] compare:plan[@"assignment_minutes"]]==NSOrderedDescending ||
        [plan[@"omitted_blocks"] compare:@300]==NSOrderedDescending) return NO;
    long long room=[plan[@"assignment_room"] longLongValue];
    long long required=[plan[@"assignment_minutes"] longLongValue];
    if (room>required || room<required-[plan[@"remaining_minutes"] longLongValue]) return NO;
    if (![plan[@"notices"] isKindOfClass:NSArray.class] || [plan[@"notices"] count]>6 ||
        !canvasGeneration(plan[@"omitted_notices"]) || [plan[@"omitted_notices"] compare:@1000]==NSOrderedDescending ||
        !canvasGeneration(plan[@"unavailable_inputs"]) || [plan[@"unavailable_inputs"] compare:@100]==NSOrderedDescending)
        return NO;
    NSArray *reasons=@[@"applicability-contingent",@"applicability-unknown",@"time-unresolved",@"time-date",
        @"signup-pending",@"exam-signup-unknown",@"event-signup-unknown",@"event-state-not-open",@"minutes-unknown",
        @"blocked",@"unknown-duration",@"unknown-deadline",@"capacity",@"deadline-passed",@"starts-after-window",
        @"different-human-times",@"different-human-dates",@"related-records-require-selection",@"fixed-overlap"];
    id counts=plan[@"other_notice_counts"];
    if (![counts isKindOfClass:NSDictionary.class] || [counts count]>reasons.count ||
        ([counts count] && [plan[@"notices"] count]!=6)) return NO;
    long long otherCount=0;
    for (id reason in counts) {
        id count=counts[reason];
        if (![reasons containsObject:reason] || !canvasGeneration(count) ||
            [count compare:@1]==NSOrderedAscending || [count compare:@1000]==NSOrderedDescending) return NO;
        otherCount+=[count longLongValue];
    }
    if (otherCount != [plan[@"omitted_notices"] longLongValue]) return NO;
    NSInteger selectedCount=0;
    for (id notice in plan[@"notices"]) {
        if (!keys(notice,@[@"title",@"reason",@"minutes",@"selected_canvas"]) ||
            !canvasDraftText(notice[@"title"],96,NO) || ![reasons containsObject:notice[@"reason"]] ||
            !boolean(notice[@"selected_canvas"]) ||
            (notice[@"minutes"]!=NSNull.null && (!canvasGeneration(notice[@"minutes"]) ||
               [notice[@"minutes"] compare:@1]==NSOrderedAscending || [notice[@"minutes"] compare:@2880]==NSOrderedDescending)))
            return NO;
        if ([notice[@"selected_canvas"] boolValue]) {
            selectedCount++;
            if (![@[@"capacity",@"deadline-passed",@"starts-after-window"] containsObject:notice[@"reason"]] ||
                ![notice[@"minutes"] isEqual:plan[@"remaining_minutes"]]) return NO;
        }
    }
    if (selectedCount != ([plan[@"remaining_minutes"] longLongValue]>0 ? 1 : 0) ||
        [plan[@"needs_review"] boolValue] != ([plan[@"notices"] count]>0 ||
         [plan[@"omitted_notices"] longLongValue]>0 || [plan[@"unavailable_inputs"] longLongValue]>0)) return NO;
    for (id block in plan[@"blocks"]) {
        if (!keys(block,@[@"title",@"start",@"end",@"kind",@"selected_canvas"]) ||
            !canvasDraftText(block[@"title"],256,NO) || !canvasLocalUTC(block[@"start"]) || !canvasLocalUTC(block[@"end"]) ||
            [block[@"start"] compare:block[@"end"]]!=NSOrderedAscending ||
            ![@[@"work",@"fixed"] containsObject:block[@"kind"]] || !boolean(block[@"selected_canvas"]) ||
            ([block[@"selected_canvas"] boolValue] && ![block[@"kind"] isEqual:@"work"])) return NO;
    }
    return YES;
}

static BOOL canvasLocalAssignmentResult(NSDictionary *result, NSString *op) {
    if (![result isKindOfClass:NSDictionary.class] ||
        ![result[@"profile"] isEqual:[NSString stringWithFormat:@"canvas-%@-v1",op]] ||
        !canvasGeneration(result[@"generation"]) || [result[@"generation"] compare:@0]!=NSOrderedDescending ||
        !canvasID(result[@"user_id"]) || !canvasPattern(result[@"connection_id"],@"\\A[A-Za-z0-9_-]{32}\\z",32)) return NO;
    NSArray *base=@[@"profile",@"generation",@"user_id",@"connection_id"];
    if ([op isEqual:@"assignment-local-list"]) {
        NSArray *listKeys=[base arrayByAddingObjectsFromArray:@[@"items",@"truncated",@"offset"]];
        BOOL scoped=result[@"course_id"] || result[@"assignment_id"];
        if (scoped) listKeys=[listKeys arrayByAddingObjectsFromArray:@[@"course_id",@"assignment_id"]];
        if (!keys(result,listKeys) || (scoped && (!canvasID(result[@"course_id"]) || !canvasID(result[@"assignment_id"]))) ||
            !boolean(result[@"truncated"]) || !canvasGeneration(result[@"offset"]) ||
            [result[@"offset"] compare:@1000]==NSOrderedDescending || ![result[@"items"] isKindOfClass:NSArray.class] ||
            [result[@"items"] count]>8) return NO;
        NSMutableSet *seen=[NSMutableSet set];
        for (id row in result[@"items"]) {
            if (!keys(row,@[@"ticket",@"course_id",@"assignment_id",@"resource_sha256",@"title",@"due_state",
                            @"due_at",@"planning_revision",@"planning_reviewed",@"planning_summary"])) return NO;
            NSDictionary *item=row;
            if (!canvasPattern(item[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) || [seen containsObject:item[@"ticket"]] ||
                !canvasID(item[@"course_id"]) || !canvasID(item[@"assignment_id"]) ||
                (scoped && (![item[@"course_id"] isEqual:result[@"course_id"]] ||
                            ![item[@"assignment_id"] isEqual:result[@"assignment_id"]])) ||
                !digestString(item[@"resource_sha256"]) || !canvasDraftText(item[@"title"],512,NO) ||
                !canvasGeneration(item[@"planning_revision"]) || !boolean(item[@"planning_reviewed"]) ||
                ([item[@"planning_reviewed"] boolValue] && [item[@"planning_revision"] compare:@0]!=NSOrderedDescending) ||
                ![@[@"missing",@"null",@"value"] containsObject:item[@"due_state"]] ||
                ([item[@"due_state"] isEqual:@"value"] ? !canvasDraftText(item[@"due_at"],80,NO) : item[@"due_at"]!=NSNull.null)) return NO;
            id summary=item[@"planning_summary"];
            if ([item[@"planning_reviewed"] boolValue]) {
                if (!keys(summary,@[@"earliest",@"deadline",@"minutes",@"schedule_eligible"]) ||
                    !boolean(summary[@"schedule_eligible"]) ||
                    (summary[@"minutes"]!=NSNull.null && (!canvasGeneration(summary[@"minutes"]) ||
                      [summary[@"minutes"] compare:@1]==NSOrderedAscending ||
                      [summary[@"minutes"] compare:@2880]==NSOrderedDescending))) return NO;
                for (NSString *key in @[@"earliest",@"deadline"])
                    if (summary[key]!=NSNull.null && !canvasDraftText(summary[key],35,NO)) return NO;
            } else if (summary!=NSNull.null) return NO;
            [seen addObject:item[@"ticket"]];
        }
        return YES;
    }
    NSArray *target=[base arrayByAddingObjectsFromArray:@[@"ticket",@"resource_sha256",@"revision"]];
    BOOL plan=[op isEqual:@"assignment-local-plan"];
    BOOL proposal=[op isEqual:@"assignment-local-propose"];
    if (plan) target=[target arrayByAddingObjectsFromArray:@[@"planning_review_id",@"schedule_eligible"]];
    if ([op isEqual:@"assignment-local-day"]) {
        target=[target arrayByAddingObject:@"day_plan"];
        if (!canvasLocalDayPlan(result[@"day_plan"])) return NO;
    }
    if ([op isEqual:@"assignment-local-reminder"]) {
        target=[target arrayByAddingObject:@"reminder"];
        id reminder=result[@"reminder"];
        if (reminder!=NSNull.null && (!keys(reminder,@[@"day",@"zone"]) ||
            !canvasPattern(reminder[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10) ||
            !canvasPattern(reminder[@"zone"],@"\\A[A-Za-z0-9_+/-]{1,80}\\z",80))) return NO;
    }
    if (proposal) {
        target=[target arrayByAddingObjectsFromArray:@[@"start",@"end",@"block",@"remaining_minutes"]];
        id block=result[@"block"];
        if (!canvasLocalUTC(result[@"start"]) || !canvasLocalUTC(result[@"end"]) ||
            [result[@"start"] compare:result[@"end"]]!=NSOrderedAscending ||
            !canvasGeneration(result[@"remaining_minutes"]) ||
            [result[@"remaining_minutes"] compare:@2880]==NSOrderedDescending ||
            (block==NSNull.null ? [result[@"remaining_minutes"] compare:@0]!=NSOrderedDescending :
             (!keys(block,@[@"start",@"end"]) || !canvasLocalUTC(block[@"start"]) || !canvasLocalUTC(block[@"end"]) ||
              [block[@"start"] compare:block[@"end"]]!=NSOrderedAscending ||
              [block[@"start"] compare:result[@"start"]]==NSOrderedAscending ||
              [block[@"end"] compare:result[@"end"]]==NSOrderedDescending))) return NO;
    }
    return keys(result,target) &&
        canvasPattern(result[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) && digestString(result[@"resource_sha256"]) &&
        canvasGeneration(result[@"revision"]) && (!plan ||
          (canvasPattern(result[@"planning_review_id"],@"\\A[a-f0-9]{32}\\z",32) && boolean(result[@"schedule_eligible"])));
}

static BOOL canvasCalendarReplyReceipt(NSDictionary *receipt) {
    return keys(receipt,@[@"submission",@"delivery"]) &&
        [@[@"accepted",@"refused",@"outcome-unknown"] containsObject:receipt[@"submission"] ?: @""] &&
        [@[@"unconfirmed",@"delivered",@"undelivered"] containsObject:receipt[@"delivery"] ?: @""] &&
        (![receipt[@"submission"] isEqual:@"refused"] || [receipt[@"delivery"] isEqual:@"unconfirmed"]);
}

static BOOL gmailFollowupSourceOperation(NSString *operation) {
    return [operation isEqual:@"inbox-followup-source-check"] ||
        [operation isEqual:@"workspace-inbox-followup-source-check"];
}

static BOOL canvasResult(NSDictionary *result, NSString *op, NSDictionary *publisher) {
    if (gmailFollowupSourceOperation(op))
        return keys(result,@[@"current"]) && boolean(result[@"current"]);
    if ([op isEqual:@"lead-review-status"]) {
        if (!keys(result,@[@"review"])) return NO;
        id review=result[@"review"];
        if (review==NSNull.null) return YES;
        if (!keys(review,@[@"ticket",@"change",@"reason"]) ||
            !canvasPattern(review[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) ||
            ![review[@"reason"] isEqual:@"This priority is outside the automatic grant."]) return NO;
        NSDictionary *change=review[@"change"];
        NSArray *fields=@[@"business",@"role",@"destination",@"lead",@"version",@"priority"];
        if (!keys(change,fields)) return NO;
        for (NSString *field in fields)
            if (!canvasPattern(change[field],@"\\A[A-Za-z0-9_.:-]{1,128}\\z",128)) return NO;
        return [@[@"normal",@"high",@"urgent"] containsObject:change[@"priority"]];
    }
    if ([op isEqual:@"lead-review-confirm"])
        return keys(result,@[@"status"]) && [@[@"applied",@"duplicate-applied",@"refused",@"stale-record",
            @"not-dispatched",@"outcome-unknown",@"duplicate-outcome-unknown",@"decision-conflict",
            @"receipt-unavailable"] containsObject:result[@"status"] ?: @""];
    if ([op isEqual:@"messages-voice-review"]) {
        if (!keys(result,@[@"assistant",@"conversation",@"participant",@"account",@"caller",@"profile",@"business",@"token",@"expires"]) ||
            !canvasPattern(result[@"token"],@"\\A[a-f0-9]{32}\\z",32) ||
            !canvasGeneration(result[@"expires"]) || [result[@"expires"] unsignedLongLongValue]==0 ||
            [result[@"expires"] unsignedLongLongValue]>=253402300800ULL) return NO;
        for (NSString *key in @[@"assistant",@"conversation",@"participant"])
            if (!canvasPattern(result[key],@"\\A[A-Za-z0-9_.:-]{1,160}\\z",160)) return NO;
        for (NSString *key in @[@"account",@"caller",@"profile"])
            if (!canvasPattern(result[key],@"\\A[A-Za-z0-9_.:+-]{1,128}\\z",128)) return NO;
        return result[@"business"]==NSNull.null || canvasPattern(result[@"business"],@"\\A[A-Za-z0-9_.:+-]{1,128}\\z",128);
    }
    if ([op isEqual:@"messages-voice-approve"] && keys(result,@[@"phase"]) &&
        [result[@"phase"] isEqual:@"canceled"]) return YES;
    if ([@[@"messages-voice-status",@"messages-voice-approve",@"messages-voice-revoke"] containsObject:op ?: @""]) {
        if ([result[@"phase"] isEqual:@"enabled"])
            return keys(result,@[@"phase",@"expires"]) && canvasGeneration(result[@"expires"]) &&
                [result[@"expires"] unsignedLongLongValue]>0 && [result[@"expires"] unsignedLongLongValue]<253402300800ULL;
        return keys(result,@[@"phase"]) && [@[@"disabled",@"expired",@"review-required",@"unavailable"]
            containsObject:result[@"phase"] ?: @""];
    }
    if ([op isEqual:@"messages-calendar-draft"]) {
        if (!keys(result,@[@"token",@"text",@"assistant",@"conversation",@"participant"]) ||
            !canvasPattern(result[@"token"],@"\\A[a-f0-9]{32}\\z",32) ||
            !canvasDraftText(result[@"text"],1024,YES)) return NO;
        for (NSString *key in @[@"assistant",@"conversation",@"participant"])
            if (!canvasPattern(result[key],@"\\A[A-Za-z0-9_.:-]{1,160}\\z",160)) return NO;
        return YES;
    }
    if ([op isEqual:@"messages-calendar-outcome"])
        return (keys(result,@[@"status"]) && [result[@"status"] isEqual:@"unavailable"]) ||
            canvasCalendarReplyReceipt(result);
    if ([op isEqual:@"messages-calendar-confirm"])
        return keys(result,@[@"status"]) && [@[@"accepted",@"canceled",@"refused",@"duplicate",
            @"receipt-unavailable",@"outcome-unknown"] containsObject:result[@"status"] ?: @""];
    if ([op isEqual:@"messages-calendar-request"])
        return (keys(result,@[@"status"]) && [result[@"status"] isEqual:@"unavailable"]) ||
            (keys(result,@[@"status",@"day",@"token"]) && [result[@"status"] isEqual:@"review-available"] &&
                canvasPattern(result[@"token"],@"\\A[a-f0-9]{32}\\z",32) &&
                (result[@"day"]==NSNull.null || canvasPattern(result[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10)));
    if ([@[@"messages-route-status",@"messages-route-resume",@"messages-route-pause"] containsObject:op ?: @""]) {
        NSMutableDictionary *route=[result mutableCopy];
        id reply=route[@"latest_reply"];
        [route removeObjectForKey:@"latest_reply"];
        id calendar=route[@"latest_calendar_reply"];
        [route removeObjectForKey:@"latest_calendar_reply"];
        if (calendar && (![route[@"phase"] isEqual:@"enabled"] || !canvasCalendarReplyReceipt(calendar))) return NO;
        if (reply && (![reply isKindOfClass:NSDictionary.class] ||
            [route[@"phase"] isEqual:@"unavailable"] ||
            !keys(reply,@[@"submission",@"delivery"]) ||
            ![@[@"accepted",@"outcome-unknown"] containsObject:reply[@"submission"] ?: @""] ||
            ![@[@"unconfirmed",@"delivered",@"undelivered"] containsObject:reply[@"delivery"] ?: @""])) return NO;
        return (keys(route,@[@"phase"]) &&
            [@[@"enabled",@"opted-out",@"unavailable"] containsObject:route[@"phase"] ?: @""]) ||
            (keys(route,@[@"phase",@"resume_ticket"]) && [route[@"phase"] isEqual:@"opted-out"] &&
             canvasPattern(route[@"resume_ticket"],@"\\A[a-f0-9]{64}\\z",64));
    }
    if ([op isEqual:@"messages-professor-release"])
        return keys(result,@[@"released"]) && boolean(result[@"released"]);
    if ([op isEqual:@"messages-professor-check"])
        return keys(result,@[@"current"]) && boolean(result[@"current"]);
    if ([op isEqual:@"messages-professor-claim"]) {
        if (keys(result,@[@"status"]) && [result[@"status"] isEqual:@"canvas-connection-required"]) return YES;
        return keys(result,@[@"profile",@"messages_origin",@"text"]) &&
            [result[@"profile"] isEqual:@"messages-professor-review-v1"] &&
            canvasPattern(result[@"messages_origin"],@"\\A[a-f0-9]{32}\\z",32) &&
            canvasDraftText(result[@"text"],1024,YES);
    }
    if(canvasLocalAssignmentOperation(op)) return canvasLocalAssignmentResult(result,op);
    if(canvasRetentionOperation(op)) return
        keys(result,@[@"profile",@"ticket",@"generation",@"course_id",@"assignment_id",@"resource_sha256"]) &&
        [result[@"profile"] isEqual:@"canvas-assignment-retained-v1"] && canvasGeneration(result[@"generation"]) &&
        canvasPattern(result[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) &&
        canvasID(result[@"course_id"]) && canvasID(result[@"assignment_id"]) && digestString(result[@"resource_sha256"]);

    if ([op isEqual:@"inspect-syllabus-file"]) return syllabusFileMetadata(result, publisher);
#ifdef CANVAS_REVIEWED_PDF
    if ([op isEqual:@"read-syllabus-pdf"]) {
        if(!keys(result,@[@"profile",@"origin",@"course_id",@"file_id",@"metadata_sha256",@"content_sha256",@"contacts",
                         @"omitted_contacts",@"has_text_gaps",@"recipient_verified"]) ||
           ![result[@"profile"] isEqual:@"canvas-pdf-contact-candidates-v1"] ||
           ![result[@"origin"] isEqual:publisher[@"origin"]] || !canvasID(result[@"course_id"]) || !canvasID(result[@"file_id"]) ||
           !canvasPattern(result[@"metadata_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
           !canvasPattern(result[@"content_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
           !canvasGeneration(result[@"omitted_contacts"]) || [result[@"omitted_contacts"] compare:@32768]==NSOrderedDescending ||
           !boolean(result[@"has_text_gaps"]) || !boolean(result[@"recipient_verified"]) || [result[@"recipient_verified"] boolValue] ||
           ![result[@"contacts"] isKindOfClass:NSArray.class] || [result[@"contacts"] count]>16)return NO;
        for(id row in result[@"contacts"])
            if(!keys(row,@[@"address",@"page",@"line"]) ||
               !canvasPattern(row[@"address"],@"\\A[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\\z",254) ||
               !canvasGeneration(row[@"page"]) || !canvasGeneration(row[@"line"]) ||
               [row[@"page"] compare:@1]==NSOrderedAscending || [row[@"page"] compare:@20]==NSOrderedDescending ||
               [row[@"line"] compare:@1]==NSOrderedAscending || [row[@"line"] compare:@16385]==NSOrderedDescending)return NO;
        return YES;
    }
#endif
    if ([op isEqual:@"institutions"]) return institutionList(result);
    if ([op isEqual:@"choose-institution"])
        return keys(result, @[@"profile", @"institution_key"]) &&
            [result[@"profile"] isEqual:@"owned-canvas-institution-choice-v1"] &&
            (result[@"institution_key"] == NSNull.null || institutionKey(result[@"institution_key"]));
    if ([op isEqual:@"forget-refresh"]) {
        return keys(result, @[@"profile", @"generation", @"user_id"]) &&
            [result[@"profile"] isEqual:@"canvas-protected-forgotten-v1"] &&
            canvasGeneration(result[@"generation"]) && canvasID(result[@"user_id"]);
    }
    if ([op isEqual:@"discover-calendar"]) {
        NSArray *fields = @[@"profile",@"origin",@"course_id",@"day",@"candidates",@"omitted_count",@"resource_sha256",@"coverage_complete"];
        id section = [result isKindOfClass:NSDictionary.class] ? result[@"section_id"] : nil;
        if (section) {
            if (!canvasID(section)) return NO;
            fields = [fields arrayByAddingObject:@"section_id"];
        }
        NSString *zone = [result isKindOfClass:NSDictionary.class] ? result[@"course_time_zone"] : nil;
        if (zone) {
            if (!canvasPattern(zone,@"\\A(UTC|[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)+)\\z",80)) return NO;
            fields = [fields arrayByAddingObject:@"course_time_zone"];
        }
        if (!keys(result,fields) ||
            ![result[@"profile"] isEqual:@"canvas-course-calendar-candidates-v1"] ||
            !canvasPublisher(publisher) || ![result[@"origin"] isEqual:publisher[@"origin"]] ||
            !canvasID(result[@"course_id"]) || !canvasPattern(result[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10) ||
            !canvasPattern(result[@"resource_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
            !boolean(result[@"coverage_complete"]) || [result[@"coverage_complete"] boolValue] ||
            !integer(result[@"omitted_count"]) || [result[@"omitted_count"] longLongValue] < 0 ||
            [result[@"omitted_count"] longLongValue] > 128 ||
            ![result[@"candidates"] isKindOfClass:NSArray.class] || [result[@"candidates"] count] > 20) return NO;
        for (NSDictionary *row in result[@"candidates"]) {
            if (!keys(row,@[@"event_id",@"title",@"start_at",@"end_at",@"locator"]) ||
                !canvasID(row[@"event_id"]) || !canvasDraftText(row[@"title"],256,NO) ||
                !canvasPattern(row[@"start_at"],@"\\A[0-9TZ:.+-]{20,29}\\z",29) ||
                !canvasPattern(row[@"end_at"],@"\\A[0-9TZ:.+-]{20,29}\\z",29) ||
                (!zone && ![row[@"start_at"] hasPrefix:result[@"day"]]) ||
                !canvasPattern(row[@"locator"],@"\\A/(0|[1-9][0-9]{0,2})\\z",4)) return NO;
        }
        return YES;
    }
    if ([op isEqual:@"discover-assignment-deadlines"]) return canvasAgendaResult(result,publisher);
    if ([op isEqual:@"discover-assignments"]) return canvasAssignmentDiscoveryResult(result,publisher);
    if (canvasDiscovery(op)) return canvasDiscoveryResult(result, op, publisher);
    if ([op isEqual:@"gmail-activity"]) {
        NSArray *counts = @[@"accepted",@"refused",@"unconfirmed"];
        if (!keys(result,[counts arrayByAddingObjectsFromArray:@[@"profile",@"generation"]]) ||
            ![result[@"profile"] isEqual:@"gmail-sender-activity-v1"] || !canvasGeneration(result[@"generation"])) return NO;
        for (NSString *key in counts) {
            if (!canvasGeneration(result[key]) || [result[key] compare:@9007199254740991LL] == NSOrderedDescending)
                return NO;
        }
        return YES;
    }
    if ([op isEqual:@"workspace-inbox-read-headers"]) return gmailInboxReadResult(result, NO);
    if ([op isEqual:@"workspace-calendar-read"])
        return !result[@"calendar_receipt"] && !result[@"messages_reply_available"] && googleCalendarReadResult(result);
    if ([@[@"workspace-status", @"workspace-begin", @"workspace-disconnect", @"workspace-cancel-sign-in"] containsObject:op]) {
        NSArray *purposes = result[@"granted_purposes"], *requested = result[@"requested_purposes"];
        NSDictionary *scopeByPurpose = workspacePurposeScopes();
        if (![requested isKindOfClass:NSArray.class] || !requested.count || requested.count > 3 ||
            [NSSet setWithArray:requested].count != requested.count ||
            ![purposes isKindOfClass:NSArray.class] || purposes.count > requested.count ||
            [NSSet setWithArray:purposes].count != purposes.count ||
            ([result[@"phase"] isEqual:@"connected"] != (purposes.count > 0))) return NO;
        NSMutableArray *scopes = [@[@"openid", @"https://www.googleapis.com/auth/userinfo.email"] mutableCopy];
        for (id purpose in requested) {
            if (![purpose isKindOfClass:NSString.class] || !scopeByPurpose[purpose]) return NO;
            [scopes addObject:scopeByPurpose[purpose]];
        }
        for (id purpose in purposes)
            if (![requested containsObject:purpose]) return NO;
        NSMutableDictionary *packet = [result mutableCopy];
        [packet removeObjectForKey:@"granted_purposes"];
        [packet removeObjectForKey:@"requested_purposes"];
        if ([op isEqual:@"workspace-begin"]) {
            if (![packet[@"requested_scopes"] isEqual:scopes]) return NO;
            [packet removeObjectForKey:@"requested_scopes"];
        }
        return googleResult(packet, op, @"workspace", scopes);
    }
    if (gmailOperation(op)) return gmailResult(result, op);
    if ([op isEqual:@"calendar-plan-date-exclusion"]) return calendarDateExclusionResult(result);
    if (googleCalendarAvailabilityOperation(op)) {
        if (![result[@"profile"] isEqual:@"calendar-availability-v1"]) return NO;
        NSString *phase = result[@"phase"];
        if (![phase isEqual:@"ready"])
            return keys(result,@[@"profile",@"phase"]) && [@[@"paused",@"waiting",@"partial",@"read-unavailable"] containsObject:phase ?: @""];
        NSArray *fields=@[@"profile",@"phase",@"start",@"end",@"count"];
        if ([op hasSuffix:@"-suggest"] || [op hasSuffix:@"-fit"]) {
            fields=[fields arrayByAddingObject:@"suggestion"];
            id interval=result[@"suggestion"];
            if (interval != NSNull.null && (!keys(interval,@[@"start",@"end"]) ||
                !calendarSavedWindow(interval[@"start"],interval[@"end"]))) return NO;
        }
        return keys(result,fields) && calendarSavedWindow(result[@"start"],result[@"end"]) && integer(result[@"count"]) &&
            [result[@"count"] compare:@0] != NSOrderedAscending && [result[@"count"] compare:@50] != NSOrderedDescending;
    }
    if (googleCalendarChangeOperation(op)) return googleCalendarChangeResult(result, op);
    if (googleCalendarOperation(op)) return [op isEqual:@"calendar-read-primary"] ?
        googleCalendarReadResult(result) : googleResult(result, op, @"calendar", nil);
    if (gmailInboxOperation(op)) {
        if ([op isEqual:@"workspace-inbox-thread-sample"]) op=@"inbox-read-headers";
        else if (workspaceLabelOperation(op) || workspaceThreadOperation(op)) op = [op substringFromIndex:10];
        if ([op isEqual:@"inbox-list-labels"]) return gmailLabelChoices(result);
        if ([op isEqual:@"inbox-read-thread-headers"]) return gmailThreadReadResult(result);
        if ([op isEqual:@"inbox-cancel-label"])
            return keys(result,@[@"profile",@"generation"]) && canvasGeneration(result[@"generation"]) &&
                [result[@"profile"] isEqual:@"gmail-label-review-canceled-v1"];
        if ([@[@"inbox-read-headers",@"inbox-read-label"] containsObject:op])
            return gmailInboxReadResult(result,[op isEqual:@"inbox-read-label"]);
        return googleResult(result, op, @"inbox", nil);
    }
    if (gmailStorageOperation(op)) return gmailStorageResult(result, op);
    if (gmailReviewOperation(op)) return gmailReviewResult(result, op);
    if (smsOperation(op)) return smsResult(result, op);
    if([op isEqual:@"tutor-cancel"])return keys(result,@[@"profile"]) &&
        [result[@"profile"] isEqual:@"canvas-tutoring-cancel-v1"];
    if([op isEqual:@"tutor"]){
        NSArray *fields=@[@"profile",@"origin",@"course_id",@"assignment_id",@"resource_sha256",
                           @"locator",@"text",@"omitted_link_destinations"];
        if ([result isKindOfClass:NSDictionary.class] && result[@"question_number"]) {
            if (!result[@"explanation"] ||
                !canvasPattern(result[@"question_number"],@"\\A[1-9][0-9]{0,2}\\z",3)) return NO;
            fields=[fields arrayByAddingObject:@"question_number"];
        }
        if ([result isKindOfClass:NSDictionary.class] && result[@"source_lines"]) {
            if (result[@"question_number"] || !result[@"explanation"] ||
                !canvasFocusedSourceLines(result[@"source_lines"])) return NO;
            fields=[fields arrayByAddingObject:@"source_lines"];
        }
        if ([result isKindOfClass:NSDictionary.class] && result[@"planning_claims"]) {
            NSDictionary *claims=result[@"planning_claims"];
            if (!keys(claims,@[@"title",@"due_state",@"due_at"]) || result[@"explanation"] ||
                !canvasDraftText(claims[@"title"],256,NO) ||
                ![@[@"missing",@"null",@"value"] containsObject:claims[@"due_state"]]) return NO;
            if ([claims[@"due_state"] isEqual:@"value"] ?
                !canvasPattern(claims[@"due_at"],@"\\A[0-9TZ:.+-]{20,35}\\z",35) :
                claims[@"due_at"]!=NSNull.null) return NO;
            fields=[fields arrayByAddingObject:@"planning_claims"];
            if(result[@"retention_available"]){
                if(!boolean(result[@"retention_available"]) || ![result[@"retention_available"] boolValue])return NO;
                fields=[fields arrayByAddingObject:@"retention_available"];
            }
        }
        if([result isKindOfClass:NSDictionary.class] && result[@"explanation"]){
            fields=[fields arrayByAddingObject:@"explanation"];
            NSDictionary *explanation=result[@"explanation"];
            if(!keys(explanation,@[@"answer",@"evidence_ids",@"limit_ids"]))return NO;
            id answer=explanation[@"answer"];
            if(answer!=NSNull.null && (![answer isKindOfClass:NSString.class] ||
               ![answer length] || [answer lengthOfBytesUsingEncoding:NSUTF8StringEncoding]>1024))return NO;
            for(NSString *key in @[@"evidence_ids",@"limit_ids"]){
                NSArray *ids=explanation[key];
                if(![ids isKindOfClass:NSArray.class] || ids.count>4)return NO;
                for(id item in ids)if(!canvasPattern(item,@"\\Au(?:0|[1-9][0-9]?)\\z",3))return NO;
            }
        }
        if(!keys(result,fields) ||
           ![result[@"profile"] isEqual:@"canvas-tutoring-text-v1"] ||
           ![result[@"origin"] isEqual:publisher[@"origin"]] || ![result[@"locator"] isEqual:@"/description"] ||
           !canvasID(result[@"course_id"]) || !canvasID(result[@"assignment_id"]) ||
           !canvasPattern(result[@"resource_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
           !canvasGeneration(result[@"omitted_link_destinations"]) ||
           [result[@"omitted_link_destinations"] compare:@1024]==NSOrderedDescending ||
           ![result[@"text"] isKindOfClass:NSString.class])return NO;
        NSUInteger length=[result[@"text"] lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
        return length>0 && length<=2048;
    }
    if ([op isEqual:@"context"] && keys(result, @[@"profile", @"owner_generation"]) &&
        [result[@"profile"] isEqual:@"owned-gmail-auth-context-v1"])
        return canvasGeneration(result[@"owner_generation"]);
#ifdef CANVAS_REVIEWED_PDF
    if([op isEqual:@"context"] && keys(result,@[@"profile",@"owner_generation",@"publisher",@"pdf_epoch"]))
        return [result[@"profile"] isEqual:@"owned-canvas-auth-context-v1"] &&
            canvasGeneration(result[@"owner_generation"]) && canvasPublisher(result[@"publisher"]) &&
            canvasPattern(result[@"pdf_epoch"],@"\\A[a-f0-9]{32}\\z",32);
#endif
    if([op isEqual:@"context"])return keys(result,@[@"profile",@"owner_generation",@"publisher"]) &&
        [result[@"profile"] isEqual:@"owned-canvas-auth-context-v1"] && canvasGeneration(result[@"owner_generation"]) && canvasPublisher(result[@"publisher"]);
    if(!canvasPublisher(publisher) || ![result isKindOfClass:NSDictionary.class] || !canvasGeneration(result[@"generation"]))return NO;
    if([op isEqual:@"begin"]){
        NSString *url=result[@"authorization_url"];
        if(!keys(result,@[@"generation",@"authorization_url"]) || !canvasPattern(url,@"\\A[!-~]+\\z",4096))return NO;
        NSURLComponents *parts=[NSURLComponents componentsWithString:url];
        NSString *base=[publisher[@"origin"] stringByAppendingString:@"/login/oauth2/auth"];
        if(![canvasURLBase(parts) isEqual:base] || ![url hasPrefix:[base stringByAppendingString:@"?"]] || parts.queryItems.count!=7)return NO;
        NSMutableDictionary *q=[NSMutableDictionary dictionary];
        for(NSURLQueryItem *item in parts.queryItems){
            if(!item.value || q[item.name])return NO;
            q[item.name]=item.value;
        }
        NSString *scopes=[publisher[@"scopes"] componentsJoinedByString:@" "];
        // Python urlencode represents a space as '+'. No allowed scope contains '+'.
        return [q[@"client_id"] isEqual:publisher[@"client_id"]] && [q[@"response_type"] isEqual:@"code"] &&
            [q[@"redirect_uri"] isEqual:publisher[@"callback"]] && [q[@"code_challenge_method"] isEqual:@"S256"] &&
            [[q[@"scope"] stringByReplacingOccurrencesOfString:@"+" withString:@" "] isEqual:scopes] &&
            canvasPattern(q[@"state"],@"\\A[A-Za-z0-9_-]{43}\\z",43) &&
            canvasPattern(q[@"code_challenge"],@"\\A[A-Za-z0-9_-]{43}\\z",43);
    }
    if(!keys(result,@[@"profile",@"origin",@"generation",@"phase",@"authority",@"connection_id",@"user_id",@"identity",@"credential_retention",@"requested_scopes",@"scope_evidence",@"account_read",@"processing",@"learning",@"action_authority"]) ||
       ![result[@"profile"] isEqual:@"canvas-public-auth-state-v1"] || ![result[@"origin"] isEqual:publisher[@"origin"]] ||
       ![result[@"authority"] isEqual:@"technical OAuth lifecycle only; no local processing grant"] ||
       ![result[@"identity"] isEqual:@"provider token-response user ID; real-world person unverified"] ||
       ![@[@"process memory only; no secure-erasure claim",@"access in process memory; protected refresh configured"] containsObject:result[@"credential_retention"]] ||
       ![result[@"scope_evidence"] isEqual:@"requested scopes only; provider-effective scope unverified"] ||
       ![result[@"requested_scopes"] isEqual:publisher[@"scopes"]])return NO;
    for(NSString *flag in @[@"account_read",@"processing",@"learning",@"action_authority"])
        if(!boolean(result[flag]) || [result[flag] boolValue])return NO;
    NSString *phase=result[@"phase"];
    if(![@[@"disconnected",@"authorizing",@"exchanging",@"connected",@"refresh-required",@"refreshing",@"expired",@"declined",@"clock-refused",@"reconnect-required",@"closed"] containsObject:phase])return NO;
    id connection=result[@"connection_id"], user=result[@"user_id"];
    if(connection!=NSNull.null && !canvasPattern(connection,@"\\A[A-Za-z0-9_-]{32}\\z",32))return NO;
    if(user!=NSNull.null && (!canvasPattern(user,@"\\A[1-9][0-9]{0,18}\\z",19) || ([user length]==19 && [user compare:@"9223372036854775807"]==NSOrderedDescending)))return NO;
    return ![@[@"connected",@"refresh-required"] containsObject:phase] || (connection!=NSNull.null && user!=NSNull.null);
}

@interface CanvasMessageRelay : NSObject<WKScriptMessageHandlerWithReply>
@property(nonatomic, weak) id<WKScriptMessageHandlerWithReply> target;
@end
@implementation CanvasMessageRelay
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message replyHandler:(void (^)(id, NSString *))replyHandler {
    id<WKScriptMessageHandlerWithReply> target=self.target;
    if(target)[target userContentController:controller didReceiveScriptMessage:message replyHandler:replyHandler];
    else replyHandler(nil,@"Canvas request unavailable");
}
@end

static const NSTimeInterval ForegroundContextLimit = 600;

static NSDictionary *foregroundApplications(void) {
    return @{
        @"chrome":@[@"Google Chrome",@"com.google.Chrome"],
        @"finder":@[@"Finder",@"com.apple.finder"],
        @"terminal":@[@"Terminal",@"com.apple.Terminal"],
        @"xcode":@[@"Xcode",@"com.apple.dt.Xcode"]
    };
}

@interface ForegroundContext : NSObject
@property NSString *sessionID;
@property NSString *app;
@property NSString *bundleIdentifier;
@property NSString *phase;
@property NSString *reason;
@property NSTimeInterval beganAt;
@property NSTimeInterval lastAt;
@property NSTimeInterval foregroundSeconds;
@property NSTimeInterval knownSeconds;
@property NSTimeInterval duration;
@property NSInteger currentMatch;
- (instancetype)initForApp:(NSString *)app at:(NSTimeInterval)now duration:(NSTimeInterval)duration;
- (void)observe:(NSString *)identifier at:(NSTimeInterval)now;
- (void)pause:(NSString *)reason at:(NSTimeInterval)now;
- (void)verify:(NSString *)identifier;
- (NSDictionary *)statusAt:(NSTimeInterval)now;
@end

@implementation ForegroundContext
- (instancetype)initForApp:(NSString *)app at:(NSTimeInterval)now duration:(NSTimeInterval)duration {
    if (!(self=[super init])) return nil;
    NSArray *configuration=foregroundApplications()[app];
    if (!configuration || !isfinite(now) || now<0 || !isfinite(duration) || duration<60 || duration>ForegroundContextLimit) return nil;
    self.sessionID=NSUUID.UUID.UUIDString.lowercaseString;
    self.duration=duration;
    self.app=configuration[0];
    self.bundleIdentifier=configuration[1];
    self.phase=@"active";
    self.currentMatch=-1;
    self.beganAt=self.lastAt=now;
    return self;
}
- (void)advance:(NSTimeInterval)now {
    if (![self.phase isEqual:@"active"]) return;
    if (!isfinite(now) || now<self.lastAt) {
        self.phase=@"paused";
        self.reason=@"clock-unavailable";
        self.currentMatch=-1;
        return;
    }
    NSTimeInterval end=self.beganAt+self.duration;
    NSTimeInterval current=MIN(now,end), elapsed=current-self.lastAt;
    if (self.currentMatch>=0) self.knownSeconds+=elapsed;
    if (self.currentMatch==1) self.foregroundSeconds+=elapsed;
    self.lastAt=current;
    if (current==end) {
        self.phase=@"expired";
        self.reason=@"time-limit";
        self.currentMatch=-1;
    }
}
- (void)observe:(NSString *)identifier at:(NSTimeInterval)now {
    [self advance:now];
    if ([self.phase isEqual:@"active"])
        self.currentMatch=identifier.length ? ([identifier isEqual:self.bundleIdentifier] ? 1 : 0) : -1;
}
- (void)pause:(NSString *)reason at:(NSTimeInterval)now {
    [self advance:now];
    if (![self.phase isEqual:@"active"]) return;
    self.phase=@"paused";
    self.reason=reason;
    self.currentMatch=-1;
}
- (void)verify:(NSString *)identifier {
    if (![self.phase isEqual:@"active"] || self.currentMatch<0) return;
    NSInteger current=identifier.length ? ([identifier isEqual:self.bundleIdentifier] ? 1 : 0) : -1;
    if (self.currentMatch!=current) {
        // A missed transition leaves its timing unknown. Drop the unconfirmed tail.
        self.phase=@"paused";
        self.reason=@"workspace-changed";
        self.currentMatch=-1;
    }
}
- (NSDictionary *)statusAt:(NSTimeInterval)now {
    NSTimeInterval end=self.beganAt+self.duration;
    if (!isfinite(now) || now<self.lastAt || now>=end) [self advance:now];
    BOOL active=[self.phase isEqual:@"active"];
    NSTimeInterval tail=active ? now-self.lastAt : 0;
    NSString *sample=self.currentMatch<0 ? @"unknown" : self.currentMatch==1 ? @"foreground" : @"other";
    return @{@"profile":@"foreground-context-v1", @"session_id":self.sessionID, @"phase":self.phase, @"app":self.app,
        @"sample":sample, @"reason":self.reason ?: NSNull.null,
        @"foreground_minutes":@((NSInteger)((self.foregroundSeconds+(self.currentMatch==1 ? tail : 0))/60)),
        @"observed_minutes":@((NSInteger)((self.knownSeconds+(self.currentMatch>=0 ? tail : 0))/60)),
        @"remaining_seconds":@(active ? (NSInteger)ceil(end-now) : 0)};
}
@end

@interface Shell : NSObject<NSApplicationDelegate,NSWindowDelegate,WKNavigationDelegate,WKUIDelegate,ASWebAuthenticationPresentationContextProviding,WKScriptMessageHandlerWithReply>
@property NSDictionary *canvasDiscoveryChoice;
@property BOOL canvasCourseNavigationApproved;
@property NSDictionary *canvasDiscoveryPending;
@property NSDictionary *canvasDraftEvidence;
@property NSDictionary *gmailDraftForReview;
@property NSString *gmailSendReviewID;
@property NSDictionary *smsDraftForReview;
@property BOOL smsSetupPending;
@property NSString *gmailAction;
@property NSDictionary *gmailConnectProfessorOrigin;
@property BOOL messagesProfessorClaimPending;
@property NSString *messagesProfessorCheckToken;
@property BOOL messagesProfessorRelease;
@property BOOL messagesProfessorReadDeclined;
@property NSDictionary *messagesProfessorDraftResult;
@property NSString *messagesProfessorDeclinedSendOrigin;
@property NSString *messagesRouteAction;
@property BOOL leadReviewPending;
@property NSString *gmailInboxAction;
@property NSNumber *gmailInboxGeneration;
@property NSString *gmailInboxEmail;
@property NSString *gmailThreadReview;
@property NSDictionary *gmailThreadOffer, *gmailThreadPending, *gmailFollowupThreadResult;
@property NSString *gmailLabelReview, *gmailLabelName, *gmailRequestedLabel;
@property NSString *googleCalendarAction, *googleCalendarDay, *googleCalendarChangeZone;
@property NSDictionary *googleCalendarChanges, *workspaceCalendarChanges, *googleCalendarAvailabilityPlan;
@property BOOL googleCalendarChangeWorkspace;
@property NSString *workspaceAction;
@property BOOL discordBrowserOpenFailed;
@property NSString *workspaceExpectedAccount, *workspaceCalendarDay;
@property NSNumber *workspaceExpectedGeneration;
@property NSString *workspaceReadEmail;
@property NSDictionary *workspaceCalendarWindow;
@property NSNumber *workspaceGeneration;
@property NSArray *workspacePurposes;
@property NSString *messagesCalendarToken;
@property NSNumber *googleCalendarGeneration;
@property NSDictionary *googleCalendarWindow;
@property NSDictionary *calendarDateReview, *calendarDatePending;
@property NSTimeInterval calendarDateReviewedAt;
- (NSTimeInterval)calendarDateClock;
@property NSString *googleCalendarEmail;
@property NSNumber *gmailExpectedGeneration;
@property NSWindow *window;
@property NSTextField *statusLabel;
@property NSButton *startButton,*stopButton,*openButton,*inspectButton,*reopenButton,*memoryButton,*maintenanceButton;
@property NSWindow *inspectionSheet;
@property WKWebView *chat;
@property(nonatomic, weak) WKUserContentController *canvasContentController;
@property PageReply *pageReply;
@property NSWindow *pageSheet;
@property NSTask *controller;
#ifdef CANVAS_SIGNED_STORAGE
@property CanvasKeychainItems *canvasStorageOwner;
@property NSFileHandle *canvasStorageChannel;
@property NSFileHandle *canvasStorageLease;
@property NSObject *canvasSavedLookup;
@property NSString *canvasStorageUser;
#endif
@property NSFileHandle *input;
@property NSMutableData *buffer;
@property NSInteger sequence,latest,openRequest,inspectionRequest,reopenRequest,maintenanceRequest;
@property NSString *runtimeURL;
@property(copy) NSString *latestCommand,*lastMaintenanceOutcome;
@property BOOL quitting,failed,approvedQuit,reviewed,awaiting,hasStateOwner,recoveryOutcomeUnknown,localPlanningOwner;
@property NSDictionary *setup,*lastInspection,*lastMaintenanceInspection,*pendingCanvasRetentionReopen;
@property NSTimer *monitor;
@property NSButton *canvasButton;
@property NSTextField *canvasLabel;
@property NSWindow *canvasSheet;
@property ASWebAuthenticationSession *canvasSession;
@property BOOL canvasLoginCanceled;
@property BOOL canvasBrowserStartFailed;
@property NSDictionary *canvasPublisher;
@property NSDictionary *canvasFileEvidence;
@property NSFileHandle *smsBootstrapSender;
@property NSArray<NSFileHandle *> *smsBootstrapOffers;
#ifdef CANVAS_REVIEWED_PDF
@property ImperiumPDFTextPackage *canvasPDFPackage;
@property NSFileHandle *canvasPDFMailbox,*canvasPDFBootstrapSender;
@property NSArray<NSFileHandle *> *canvasPDFBootstrapOffers;
@property NSString *canvasPDFEpoch;
@property CanvasPDFReviewJob *canvasPDFJob;
@property NSDictionary *canvasPDFMetadata;
@property unsigned long long canvasPDFSequence;
#endif
@property NSNumber *canvasOwner,*canvasGeneration;
@property NSString *canvasPhase;
@property id pendingInstitutionKey;
@property NSPopUpButton *institutionMenu;
@property NSButton *institutionStartButton;
@property NSInteger canvasRequest;
@property NSString *canvasOperation;
@property PageReply *canvasPageReply,*canvasConnectReply;
@property NSNumber *gmailFollowupPreviewID;
@property ForegroundContext *foregroundContext;
@property NSArray *foregroundObservers;
@property NSWindow *foregroundSheet;
@property PageReply *foregroundReply;
@property BOOL canvasStatusOnly;
@property NSString *canvasSignInOrigin;
@property NSString *canvasStatusDraftTicket;
@property NSDictionary *canvasTutorBinding, *canvasPlanningReceipt, *canvasRetentionOffer, *canvasRetentionRequest;
@property NSDictionary *canvasAssignmentProfessorReceipt, *canvasAssignmentNavigationReceipt;
@property NSDictionary *canvasWorkFitReceipt, *canvasWorkFitCalendarView, *canvasWorkFitPendingRead;
@property NSDictionary *canvasWorkFitReuse;
@property NSTimeInterval canvasWorkFitCalendarObserved;
@property NSDictionary *canvasLocalAssignments, *canvasLocalAssignmentRequest;
@property NSDictionary *canvasAssignment;
@property NSString *canvasTutorTicket;
- (void)cancelCanvasPage;

- (void)receiveCanvas:(NSDictionary *)packet;
- (void)invalidateCanvas;
- (void)clearForegroundContext;
- (void)pauseForegroundContext:(NSString *)reason;
@end
@implementation Shell
- (void)setStatusText:(NSString *)text {
    NSMutableString *message=[NSMutableString stringWithString:text?:@""];
    if(self.lastMaintenanceOutcome.length)[message appendFormat:@"\nLast recovery result: %@",self.lastMaintenanceOutcome];
    if(self.recoveryOutcomeUnknown && ![message containsString:@"Recovery action outcome unknown"])[message appendString:@"\nRecovery action outcome unknown — saved state may have changed. Nothing started here; a previous process may still exist. Review recovery again."];
    self.statusLabel.stringValue=message;
}
- (NSButton *)button:(NSString *)title action:(SEL)action x:(CGFloat)x {
    NSButton *button=[NSButton buttonWithTitle:title target:self action:action];button.frame=NSMakeRect(x,715,140,32);button.autoresizingMask=NSViewMinYMargin;[self.window.contentView addSubview:button];return button;
}
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    self.window=[[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,1080,820) styleMask:NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskResizable backing:NSBackingStoreBuffered defer:NO];
    self.window.minSize=NSMakeSize(900,650);self.window.title=@"VANCE — local lifecycle preview";self.window.delegate=self;[self.window center];
    NSTextField *intro=[NSTextField wrappingLabelWithString:@"Start opens one reviewed local runtime. Browser context stays separate; no automatic sign-in, capture, AI start or login item. Stop preserves saved data. Inspect saved state to see the available reopen options. Review recovery separately to disable retained permissions; recovery stays required."];
    intro.autoresizingMask=NSViewWidthSizable|NSViewMinYMargin;intro.frame=NSMakeRect(20,755,1040,52);[self.window.contentView addSubview:intro];
    self.startButton=[self button:@"Start local service" action:@selector(start:) x:20];
    self.canvasButton=[self button:@"Canvas…" action:@selector(canvasConnect:) x:20];
    self.canvasButton.frame=NSMakeRect(20,538,140,28);self.canvasButton.enabled=NO;
    self.canvasLabel=[NSTextField labelWithString:@""];
    self.canvasLabel.frame=NSMakeRect(170,541,650,24);self.canvasLabel.autoresizingMask=NSViewWidthSizable|NSViewMinYMargin;
    [self.window.contentView addSubview:self.canvasLabel];
    self.stopButton=[self button:@"Stop local service" action:@selector(stop:) x:165];
    self.openButton=[self button:@"Open chat" action:@selector(open:) x:310];self.openButton.enabled=NO;
    [self button:@"Refresh status" action:@selector(refresh:) x:455];
    self.inspectButton=[self button:@"Inspect saved state" action:@selector(inspect:) x:600];self.inspectButton.enabled=NO;
    [self button:@"Quit" action:@selector(quit:) x:745];
    self.reopenButton=[self button:@"Reopen empty state" action:@selector(reopen:) x:20];self.reopenButton.frame=NSMakeRect(20,675,200,32);self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    self.memoryButton=[self button:@"Reopen local memory" action:@selector(reopenMemory:) x:235];self.memoryButton.frame=NSMakeRect(235,675,220,32);self.memoryButton.enabled=NO;
    self.maintenanceButton=[self button:@"Review recovery…" action:@selector(reviewRecovery:) x:470];self.maintenanceButton.frame=NSMakeRect(470,675,200,32);self.maintenanceButton.enabled=NO;
    self.statusLabel=[NSTextField wrappingLabelWithString:@"Controller starting. Local service has not been started."];
    self.statusLabel.autoresizingMask=NSViewWidthSizable|NSViewMinYMargin;self.statusLabel.frame=NSMakeRect(20,570,1040,100);[self.window.contentView addSubview:self.statusLabel];
    self.buffer=[NSMutableData data];[self.window makeKeyAndOrderFront:nil];[NSApp activateIgnoringOtherApps:YES];
    NSMenu *menu=[NSMenu new];NSMenuItem *item=[NSMenuItem new];NSMenu *app=[NSMenu new];NSMenuItem *quit=[app addItemWithTitle:@"Quit VANCE" action:@selector(quit:) keyEquivalent:@"q"];quit.target=self;item.submenu=app;[menu addItem:item];NSApp.mainMenu=menu;
    NSString *root=NSBundle.mainBundle.resourcePath;
    if(!completeBuild(root)){[self unavailable];return;}
    NSData *review=boundedFile([root stringByAppendingPathComponent:@"review.json"]);
    NSData *boot=boundedFile([root stringByAppendingPathComponent:@"bootstrap.py"]);
    if (!review || !boot || ![sha(review) isEqualToString:@REVIEW_SHA] || ![sha(boot) isEqualToString:@BOOT_SHA]) {[self unavailable];return;}
    self.setup=[NSJSONSerialization JSONObjectWithData:review options:0 error:nil];
    if(!validSetup(self.setup)){[self unavailable];return;}
    BOOL smsRequested=[NSProcessInfo.processInfo.arguments containsObject:@"--reviewed-sms-mailbox"];
    NSFileHandle *smsPeer=smsRequested ? adoptSMSPresenterMailbox() : nil;
    if (smsRequested && !smsPeer) {[self unavailable];return;}
    NSFileHandle *smsBootstrapPeer=nil;

    NSPipe *to=[NSPipe pipe],*from=[NSPipe pipe];self.input=to.fileHandleForWriting;
    self.controller=[NSTask new];self.controller.executableURL=[NSURL fileURLWithPath:@"/usr/bin/python3"];
    self.controller.arguments=@[@"-I",@"-S",@"-B",[root stringByAppendingPathComponent:@"bootstrap.py"],@REVIEW_SHA,@COMPLETE_SHA];
    self.controller.environment=@{};self.controller.currentDirectoryURL=[NSURL fileURLWithPath:@"/"];
    self.controller.standardInput=to;self.controller.standardOutput=from;self.controller.standardError=NSFileHandle.fileHandleWithNullDevice;
#ifdef CANVAS_SIGNED_STORAGE
    self.canvasStorageOwner = [CanvasKeychainItems openForSigningIdentifier:@CANVAS_SIGNING_IDENTIFIER
                                                                     team:@CANVAS_SIGNING_TEAM];
    int storagePair[2];
    if (!self.canvasStorageOwner || socketpair(AF_UNIX, SOCK_DGRAM, 0, storagePair) != 0) {
        [self unavailable];
        return;
    }
    NSFileHandle *storagePeer = [[NSFileHandle alloc] initWithFileDescriptor:storagePair[1] closeOnDealloc:YES];
    self.canvasStorageChannel = [[NSFileHandle alloc] initWithFileDescriptor:storagePair[0] closeOnDealloc:YES];
    if (storagePair[0] < 3 || storagePair[1] < 3 ||
        fcntl(storagePair[0], F_SETFD, FD_CLOEXEC) != 0 ||
        fcntl(storagePair[1], F_SETFD, FD_CLOEXEC) != 0 ||
        fcntl(storagePair[0], F_SETFL, O_NONBLOCK) != 0) {
        [storagePeer closeFile];
        [self unavailable];
        return;
    }
    self.controller.standardError = storagePeer;
    self.controller.arguments = [self.controller.arguments arrayByAddingObject:@"--owned-storage-channel"];
#endif
#ifdef CANVAS_REVIEWED_PDF
    NSFileHandle *pdfPeer=nil,*pdfBootstrapPeer=nil;
    self.canvasPDFPackage=[ImperiumPDFTextPackage verifyOwnerBundle:NSBundle.mainBundle.bundleURL
        identifier:@CANVAS_PDF_IDENTIFIER team:@CANVAS_PDF_TEAM helperCDHash:@CANVAS_PDF_HELPER_HASH workerCDHash:@CANVAS_PDF_WORKER_HASH];
    if(self.canvasPDFPackage) {
        NSFileHandle *pdfOwner=nil;
        if(!canvasPDFDatagramPair(&pdfOwner,&pdfPeer)){[self unavailable];return;}
        self.canvasPDFMailbox=pdfOwner;
#ifdef CANVAS_SIGNED_STORAGE
        if (!smsPeer) {
            NSFileHandle *pdfBootstrapOwner=nil;
            if(!canvasPDFDatagramPair(&pdfBootstrapOwner,&pdfBootstrapPeer) ||
                !ImperiumPDFSendBootstrapChannels(pdfBootstrapOwner.fileDescriptor,storagePeer.fileDescriptor,pdfPeer.fileDescriptor)) {
                [self unavailable];return;
            }
            // Keep the sender and original forwarded descriptors alive until
            // the controller's first valid status confirms adoption of both roles.
            self.canvasPDFBootstrapSender=pdfBootstrapOwner;
            self.canvasPDFBootstrapOffers=@[storagePeer,pdfPeer];
            self.controller.standardError=pdfBootstrapPeer;
            self.controller.arguments=[[self.controller.arguments subarrayWithRange:NSMakeRange(0,self.controller.arguments.count-1)]
                arrayByAddingObject:@"--owned-storage-pdf-channels"];
        }
#else
        self.controller.standardError=pdfPeer;
        self.controller.arguments=[self.controller.arguments arrayByAddingObject:@"--owned-pdf-channel"];
#endif
    }
#endif
    if (smsPeer) {
        NSMutableArray<NSFileHandle *> *offers=[NSMutableArray new];
        NSMutableString *roles=[NSMutableString new];
#ifdef CANVAS_SIGNED_STORAGE
        [offers addObject:storagePeer];
        [roles appendString:@"storage-"];
#endif
#ifdef CANVAS_REVIEWED_PDF
        if (pdfPeer) {[offers addObject:pdfPeer];[roles appendString:@"pdf-"];}
#endif
        if (offers.count) {
            [offers addObject:smsPeer];
            int pair[2];
            if (socketpair(AF_UNIX,SOCK_DGRAM,0,pair)!=0) {[self unavailable];return;}
            NSFileHandle *sender=[[NSFileHandle alloc] initWithFileDescriptor:pair[0] closeOnDealloc:YES];
            smsBootstrapPeer=[[NSFileHandle alloc] initWithFileDescriptor:pair[1] closeOnDealloc:YES];
            NSString *tag=[NSString stringWithFormat:@"imperium-owned-%@sms-v1",roles];
            if (pair[0]<3 || pair[1]<3 || fcntl(pair[0],F_SETFD,FD_CLOEXEC)!=0 ||
                fcntl(pair[1],F_SETFD,FD_CLOEXEC)!=0 || !smsOfferChannels(pair[0],tag,offers)) {
                [self unavailable];return;
            }
            self.smsBootstrapSender=sender;
            self.smsBootstrapOffers=offers;
            self.controller.standardError=smsBootstrapPeer;
        } else {
            self.controller.standardError=smsPeer;
        }
        NSString *mode=offers.count ? [NSString stringWithFormat:@"--owned-%@sms-channels",roles] : @"--owned-sms-channel";
        self.controller.arguments=[@[ @"-I",@"-S",@"-B",[root stringByAppendingPathComponent:@"bootstrap.py"],@REVIEW_SHA,@COMPLETE_SHA ]
                                   arrayByAddingObject:mode];
    }
    __weak Shell *weak=self;
    from.fileHandleForReading.readabilityHandler=^(NSFileHandle *handle){NSData *data=handle.availableData;if(!data.length){handle.readabilityHandler=nil;dispatch_async(dispatch_get_main_queue(),^{if(!weak.approvedQuit)[weak unavailable];});return;}dispatch_async(dispatch_get_main_queue(),^{[weak receive:data];});};
    NSError *error = nil;
    BOOL launched = [self.controller launchAndReturnError:&error];
    [smsBootstrapPeer closeFile];
    if (!self.smsBootstrapOffers) [smsPeer closeFile];
#ifdef CANVAS_REVIEWED_PDF
    if (!self.canvasPDFBootstrapOffers && !self.smsBootstrapOffers) [pdfPeer closeFile];
    [pdfBootstrapPeer closeFile];
#endif
#ifdef CANVAS_SIGNED_STORAGE
#ifdef CANVAS_REVIEWED_PDF
    if (!self.canvasPDFBootstrapOffers)
#endif
        if (!self.smsBootstrapOffers) [storagePeer closeFile];
#endif
    if (!launched) {
        from.fileHandleForReading.readabilityHandler = nil;
        [self unavailable];
        return;
    }
#ifdef CANVAS_REVIEWED_PDF
    if (self.canvasPDFBootstrapOffers) {
        __weak NSFileHandle *sender=self.canvasPDFBootstrapSender;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,10*NSEC_PER_SEC),dispatch_get_main_queue(),^{
            Shell *owner=weak;
            if (sender && owner.canvasPDFBootstrapSender==sender) [owner unavailable];
        });
    }
#endif
    if (self.smsBootstrapOffers) {
        __weak NSFileHandle *sender=self.smsBootstrapSender;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,10*NSEC_PER_SEC),dispatch_get_main_queue(),^{
            Shell *owner=weak;
            if (sender && owner.smsBootstrapSender==sender) [owner unavailable];
        });
    }
    self.monitor=[NSTimer scheduledTimerWithTimeInterval:1.0 repeats:YES block:^(NSTimer *timer){if(!weak.awaiting && !weak.quitting && !weak.failed && !weak.pendingCanvasRetentionReopen &&
            !weak.window.attachedSheet)[weak send:@"status"]; }];
}
- (void)discardChat {
    [self clearForegroundContext];
    [self invalidateCanvas];
    [self.canvasContentController removeScriptMessageHandlerForName:@"canvasAssignment" contentWorld:WKContentWorld.pageWorld];
    self.canvasContentController=nil;
    WKWebView *old=self.chat;self.chat=nil;
    old.navigationDelegate=nil;old.UIDelegate=nil;[old stopLoading];[old removeFromSuperview];
    [self cancelPageUI];
}
- (void)cancelPageUI {
    PageReply *reply=self.pageReply;NSWindow *sheet=self.pageSheet;self.pageReply=nil;self.pageSheet=nil;[reply resolve:nil];
    if(sheet.sheetParent)[sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
}
- (void)webView:(WKWebView *)view didStartProvisionalNavigation:(WKNavigation *)navigation {if(view==self.chat){[self clearForegroundContext];[self cancelCanvasPage];[self cancelPageUI];}}
- (void)showChat {
    if(self.chat || !self.runtimeURL)return;
    WKWebViewConfiguration *web=[WKWebViewConfiguration new];web.websiteDataStore=WKWebsiteDataStore.nonPersistentDataStore;
    CanvasMessageRelay *relay=[CanvasMessageRelay new];relay.target=self;
    self.canvasContentController=web.userContentController;
    [web.userContentController addScriptMessageHandlerWithReply:relay contentWorld:WKContentWorld.pageWorld name:@"canvasAssignment"];
    NSSize size=self.window.contentView.bounds.size;
    self.chat=[[WKWebView alloc] initWithFrame:NSMakeRect(20,20,size.width-40,size.height-320) configuration:web];
    self.chat.navigationDelegate=self;self.chat.UIDelegate=self;self.chat.autoresizingMask=NSViewWidthSizable|NSViewHeightSizable;
    [self.window.contentView addSubview:self.chat];[self.chat loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:self.runtimeURL]]];
}
- (void)prepareReviewedStart {
    if (self.failed || self.quitting || self.awaiting || self.canvasRequest || self.runtimeURL ||
        self.window.attachedSheet) return;
    self.startButton.enabled = NO;
    [self sendCanvas:@"institutions" fields:@{}];
}

- (void)institutionChanged:(id)sender {
    if (sender == self.institutionMenu && self.canvasSheet)
        self.institutionStartButton.enabled = self.institutionMenu.indexOfSelectedItem > 0;
}
- (void)completeReviewedStart {
    NSDictionary *retention=self.pendingCanvasRetentionReopen;
    self.pendingCanvasRetentionReopen=nil;
    if(retention)[self sendCanvasRetentionReopen:retention];
    else [self startReviewed];
}
- (void)chooseStartingInstitution:(NSDictionary *)result {
    NSArray *rows = result[@"institutions"];
    if (!rows.count) { [self completeReviewedStart]; return; }
    if (!self.window || self.window.attachedSheet) {
        self.pendingCanvasRetentionReopen=nil;self.startButton.enabled=YES;return;
    }
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Choose your Canvas school";
    alert.informativeText = @"This selects which school VANCE offers in chat. Sign-in and course access are separate. To change schools later, stop the local service first.";
    NSPopUpButton *schools = [[NSPopUpButton alloc] initWithFrame:NSMakeRect(0,0,420,26) pullsDown:NO];
    [schools addItemWithTitle:@"Select a school"];
    for (NSDictionary *row in rows)
        [schools addItemWithTitle:[NSString stringWithFormat:@"%@ — %@", row[@"label"], row[@"domain"]]];
    alert.accessoryView = schools;
    [alert addButtonWithTitle:@"Start with this school"];
    [alert addButtonWithTitle:@"Continue without Canvas"];
    [alert addButtonWithTitle:@"Cancel"];
    self.institutionMenu = schools;
    self.institutionStartButton = alert.buttons.firstObject;
    self.institutionStartButton.enabled = NO;
    schools.target = self;
    schools.action = @selector(institutionChanged:);
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || owner.failed || owner.quitting) return;
        owner.canvasSheet = nil;
        owner.institutionMenu = nil;
        owner.institutionStartButton = nil;
        NSInteger index = schools.indexOfSelectedItem;
        if (response == NSAlertFirstButtonReturn && index <= 0) {
            [owner chooseStartingInstitution:result];
            return;
        }
        if (response != NSAlertFirstButtonReturn && response != NSAlertSecondButtonReturn) {
            owner.pendingCanvasRetentionReopen=nil;
            owner.startButton.enabled = YES;
            return;
        }
        owner.canvasOwner = result[@"owner_generation"];
        id key = response == NSAlertSecondButtonReturn ? NSNull.null : rows[(NSUInteger)index - 1][@"key"];
        owner.pendingInstitutionKey = key;
        [owner sendCanvas:@"choose-institution" fields:@{@"institution_key":key}];
    }];
}

- (void)startReviewed {
    self.startButton.enabled=NO;self.openButton.enabled=NO;[self setStatusText:(@"Starting reviewed local runtime… Stop remains available.")];[self send:@"start"];
}
- (void)cancelInspectionUI {
    NSWindow *sheet=self.inspectionSheet;self.inspectionSheet=nil;self.lastMaintenanceInspection=nil;self.maintenanceRequest=0;self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    if(sheet.sheetParent)[sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
}
- (void)showInspection:(NSDictionary *)value {
    if(self.failed || self.quitting || self.window.attachedSheet)return;
    NSAlert *alert=[NSAlert new];alert.messageText=@"Saved-state inspection — read only";
    alert.informativeText=@"Point-in-time local metadata only. No saved state was adopted, recovery cleared, service started or AI/account permission renewed.";
    alert.accessoryView=readOnlyDetails(inspectionDescription(value));[alert addButtonWithTitle:@"Close"];
    self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){if(self.inspectionSheet==alert.window)self.inspectionSheet=nil;}];
}
#ifdef CANVAS_REVIEWED_PDF
- (void)finishPDFBootstrapAdoption {
    for (NSFileHandle *offered in self.canvasPDFBootstrapOffers) [offered closeFile];
    self.canvasPDFBootstrapOffers=nil;
    [self.canvasPDFBootstrapSender closeFile];self.canvasPDFBootstrapSender=nil;
}
#endif
- (void)finishSMSBootstrapAdoption {
    for (NSFileHandle *offered in self.smsBootstrapOffers) [offered closeFile];
    self.smsBootstrapOffers=nil;
    [self.smsBootstrapSender closeFile];self.smsBootstrapSender=nil;
}
- (void)unavailable {
    [self finishSMSBootstrapAdoption];
#ifdef CANVAS_REVIEWED_PDF
    [self.canvasPDFMailbox closeFile];self.canvasPDFMailbox=nil;self.canvasPDFPackage=nil;
    [self finishPDFBootstrapAdoption];
#endif
#ifdef CANVAS_SIGNED_STORAGE
    [self.canvasStorageChannel closeFile];
    self.canvasStorageChannel = nil;
    self.canvasStorageOwner = nil;
#endif
    BOOL gmailSendPending = [self.canvasOperation isEqual:@"gmail-send"];
    if(self.awaiting && [self.latestCommand isEqual:@"maintain"])self.recoveryOutcomeUnknown=YES;
    [self cancelInspectionUI];self.inspectionRequest=0;self.reopenRequest=0;self.inspectButton.enabled=NO;self.maintenanceButton.enabled=NO;
    if(self.quitting){self.quitting=NO;[NSApp replyToApplicationShouldTerminate:NO];}
    self.failed=YES;self.awaiting=NO;[self.monitor invalidate];[self discardChat];self.startButton.enabled=NO;self.openButton.enabled=NO;self.runtimeURL=nil;
    [self setStatusText:gmailSendPending ?
        @"Runtime control unavailable. Gmail send could not be confirmed. Check Sent before trying again." :
        @"Runtime control or cleanup unavailable. Runtime cleanup is unknown. No automatic restart. Existing browser/account permissions were not checked."];
}
#ifdef CANVAS_SIGNED_STORAGE
- (void)retireCanvasStorageLease {
    if (!self.canvasStorageLease) return;
    shutdown(self.canvasStorageLease.fileDescriptor, SHUT_RDWR);
    [self.canvasStorageLease closeFile];
    self.canvasStorageLease = nil;
}

static NSArray *canvasPublisherBinding(NSDictionary *publisher) {
    return @[publisher[@"origin"], publisher[@"client_id"], publisher[@"callback"], publisher[@"scopes"]];
}

- (void)confirmCanvasStorage:(NSString *)operation status:(NSDictionary *)status user:(NSString *)user {
    BOOL retain = [operation isEqual:@"retain-refresh"];
    BOOL resume = [operation isEqual:@"resume-refresh"];
    NSString *intent = resume ? @"rotate-refresh" : operation;
    if (!self.canvasStorageOwner || !self.canvasStorageChannel || !self.window ||
        self.window.attachedSheet || (retain && ![status[@"phase"] isEqual:@"connected"])) {
        [self canvasSettled:@"Canvas storage is unavailable."];
        return;
    }
    NSDictionary *publisher = self.canvasPublisher;
    NSNumber *runtimeOwner = self.canvasOwner;
    NSNumber *generation = status[@"generation"];
    NSString *connection = status[@"connection_id"];
    if (!runtimeOwner || !canvasID(user) || !canvasGeneration(generation)) {
        [self canvasSettled:@"Canvas account is unavailable."];
        return;
    }
    NSArray *publisherBinding = canvasPublisherBinding(publisher);
    NSData *binding = [NSJSONSerialization dataWithJSONObject:[publisherBinding arrayByAddingObject:user]
        options:NSJSONWritingWithoutEscapingSlashes error:nil];
    if (!binding) { [self canvasSettled:@"Canvas storage is unavailable."]; return; }
    NSString *locator = [@"canvas-refresh-v1:" stringByAppendingString:sha(binding)];

    NSAlert *alert = [NSAlert new];
    alert.messageText = retain ? @"Save this Canvas connection on this Mac?" :
        (resume ? @"Resume this Canvas connection?" : @"Forget this saved Canvas connection?");
    alert.informativeText = [NSString stringWithFormat:
        @"%@ · Canvas account %@\n\nStore its sign-in renewal and list this account in Saved accounts after restarting. Saving does not give VANCE permission to read courses, learn from them, or take actions.",
        publisher[@"origin"], user];
    if (!retain) {
        NSString *details = resume ? @"Use the saved sign-in for this account. Course access requires separate approval." :
            @"Remove this account’s saved sign-in from this Mac. Any running session stays connected.";
        alert.informativeText = [NSString stringWithFormat:@"%@ · Canvas account %@\n\n%@", publisher[@"origin"], user, details];
    }
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:retain ? @"Save in Keychain" : (resume ? @"Resume" : @"Forget")];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window) return;
        owner.canvasSheet = nil;
        if (response != NSAlertSecondButtonReturn || owner.failed || owner.quitting ||
            !owner.runtimeURL || owner.canvasRequest || ![owner.canvasOwner isEqual:runtimeOwner] ||
            ![owner.canvasGeneration isEqual:generation]) {
            [owner canvasSettled:@"No change to saved Canvas connections." ];
            return;
        }
        NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        CanvasKeychainItems *storage = owner.canvasStorageOwner;
        if (retain || resume) {
            storage = [storage accountWorkerForPublisher:publisherBinding user:user locator:locator];
            if (!storage) { [owner canvasSettled:@"Canvas storage is unavailable."]; return; }
        }
        int descriptor = [storage sendLeaseOnSocket:owner.canvasStorageChannel.fileDescriptor epoch:ticket
                                            intent:intent locator:locator generation:generation.unsignedLongLongValue];
        if (descriptor < 3) { [owner canvasSettled:@"Canvas storage is unavailable."]; return; }
        int cancellation = fcntl(descriptor, F_DUPFD_CLOEXEC, 3);
        if (cancellation < 0) {
            close(descriptor);
            [owner canvasSettled:@"Canvas storage is unavailable."];
            return;
        }
        owner.canvasStorageLease = [[NSFileHandle alloc] initWithFileDescriptor:cancellation closeOnDealloc:YES];
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
            [storage serveOwnedLeaseOnSocket:descriptor epoch:ticket intent:intent locator:locator];
        });
        owner.canvasStorageUser = user;
        NSMutableDictionary *fields = [@{@"generation":generation, @"user_id":user,
            @"lease_ticket":ticket, @"human_confirmed":@YES} mutableCopy];
        if (retain) fields[@"connection_id"] = connection;
        [owner sendCanvas:operation fields:fields];
    }];
}

- (void)finishSavedCanvasLookup:(NSObject *)lookup accounts:(NSArray<NSString *> *)accounts
                          status:(NSDictionary *)status {
    if (self.canvasSavedLookup != lookup) return;
    self.canvasSavedLookup = nil;
    if (self.failed || self.quitting || !self.runtimeURL || !self.window ||
        self.window.attachedSheet || self.canvasRequest) {
        [self canvasSettled:@"Saved Canvas accounts are unavailable."];
        return;
    }
    [self chooseSavedCanvasAccount:accounts status:status];
}

- (void)loadSavedCanvasAccounts:(NSDictionary *)status {
    CanvasKeychainItems *storage = self.canvasStorageOwner;
    NSArray *publisher = canvasPublisherBinding(self.canvasPublisher);
    NSObject *lookup = [NSObject new];
    self.canvasSavedLookup = lookup;
    __weak Shell *weak = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSArray<NSString *> *accounts = [storage savedAccountsForPublisher:publisher];
        dispatch_async(dispatch_get_main_queue(), ^{
            [weak finishSavedCanvasLookup:lookup accounts:accounts status:status];
        });
    });
}

- (void)chooseSavedCanvasAccount:(NSArray<NSString *> *)accounts status:(NSDictionary *)status {
    if (!accounts) { [self canvasSettled:@"Saved Canvas accounts are unavailable."]; return; }
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Choose a saved Canvas account";
    NSString *instructions = accounts.count ? @"Select an account or enter its Canvas ID for an older save." :
        @"No accounts were listed. Enter a Canvas ID to find an older save.";
    alert.informativeText = [NSString stringWithFormat:@"%@\n\n%@", self.canvasPublisher[@"origin"], instructions];
    NSComboBox *picker = [[NSComboBox alloc] initWithFrame:NSMakeRect(0, 0, 220, 28)];
    picker.placeholderString = @"Canvas account ID";
    [picker addItemsWithObjectValues:accounts];
    if (accounts.count) {
        [picker selectItemAtIndex:0];
        picker.stringValue = accounts.firstObject;
    }
    alert.accessoryView = picker;
    [alert addButtonWithTitle:@"Cancel"];
    BOOL canResume = status[@"user_id"] == NSNull.null;
    if (canResume) [alert addButtonWithTitle:@"Resume…"];
    [alert addButtonWithTitle:@"Forget…"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window) return;
        owner.canvasSheet = nil;
        if (response < NSAlertSecondButtonReturn ||
            response > (canResume ? NSAlertThirdButtonReturn : NSAlertSecondButtonReturn)) {
            [owner canvasSettled:@"No change to saved Canvas connections."];
            return;
        }
        NSString *operation = canResume && response == NSAlertSecondButtonReturn ? @"resume-refresh" : @"forget-refresh";
        [owner confirmCanvasStorage:operation status:status user:picker.stringValue];
    }];
}

- (void)confirmGmailStorage:(NSString *)operation status:(NSDictionary *)status account:(NSDictionary *)savedAccount {
    NSString *subject = savedAccount[@"subject"];
    NSString *email = savedAccount[@"email"];
    NSString *client = status[@"client_id"];
    NSNumber *generation = status[@"generation"];
    NSNumber *runtimeOwner = self.canvasOwner;
    BOOL save = [operation isEqual:@"gmail-retain-sender"];
    BOOL resume = [operation isEqual:@"gmail-resume-sender"];
    NSString *locator = [self.canvasStorageOwner gmailLocatorForClient:client subject:subject];
    CanvasKeychainItems *storage = [self.canvasStorageOwner gmailAccountWorkerForClient:client
        subject:subject locator:locator ?: @"" displayEmail:save ? email : nil];
    if (!storage || !self.canvasStorageChannel || !self.window || self.window.attachedSheet || !runtimeOwner) {
        [self canvasSettled:@"Saved Gmail sign-in is unavailable."];return;
    }
    NSAlert *alert = [NSAlert new];
    alert.messageText = save ? @"Save this Gmail sign-in on this Mac?" :
        (resume ? @"Resume this saved Gmail sign-in?" : @"Forget this saved Gmail sign-in?");
    NSString *fingerprint = [locator substringFromIndex:locator.length - 12];
    NSString *label = email ? [NSString stringWithFormat:@"%@ · Saved sign-in ID %@", email, fingerprint] :
        [@"Saved sign-in ID " stringByAppendingString:fingerprint];
    alert.informativeText = save ? [NSString stringWithFormat:
        @"%@\n\nKeep its renewal credential and account label in the device-only Keychain. This does not grant inbox access or approve any email.", label] :
        [NSString stringWithFormat:@"%@\n\n%@", label, resume ?
            @"Verify the email address after reconnecting. Each email still needs separate approval." :
            @"Remove the saved sign-in from this Mac. This does not revoke Google consent or disconnect the current session."];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:save ? @"Save in Keychain" : (resume ? @"Resume Gmail" : @"Forget Gmail sign-in")];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window) return;
        owner.canvasSheet = nil;
        if (response != NSAlertSecondButtonReturn || owner.failed || owner.quitting || !owner.runtimeURL ||
            owner.canvasRequest || ![owner.canvasOwner isEqual:runtimeOwner] ||
            ![owner.gmailExpectedGeneration isEqual:generation]) {
            [owner canvasSettled:@"No change to saved Gmail sign-ins."];return;
        }
        NSString *intent = [operation substringFromIndex:[@"gmail-" length]];
        NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        int descriptor = [storage sendLeaseOnSocket:owner.canvasStorageChannel.fileDescriptor epoch:ticket
                                            intent:intent locator:locator generation:generation.unsignedLongLongValue];
        int cancellation = descriptor >= 3 ? fcntl(descriptor, F_DUPFD_CLOEXEC, 3) : -1;
        if (cancellation < 0) {
            if (descriptor >= 3) close(descriptor);
            [owner canvasSettled:@"Saved Gmail sign-in is unavailable."];return;
        }
        owner.canvasStorageLease = [[NSFileHandle alloc] initWithFileDescriptor:cancellation closeOnDealloc:YES];
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
            [storage serveOwnedLeaseOnSocket:descriptor epoch:ticket intent:intent locator:locator];
        });
        NSMutableDictionary *fields = [@{@"generation":generation, @"subject":subject,
            @"lease_ticket":ticket, @"human_confirmed":@YES} mutableCopy];
        if (email) fields[@"expected_email"] = email;
        [owner sendCanvas:operation fields:fields];
    }];
}

- (void)finishSavedGmailLookup:(NSObject *)lookup accounts:(NSArray<NSDictionary *> *)accounts status:(NSDictionary *)status {
    if (self.canvasSavedLookup != lookup) return;
    self.canvasSavedLookup = nil;
    if (!accounts || !self.window || self.window.attachedSheet || self.failed || self.quitting) {
        [self canvasSettled:@"Saved Gmail sign-ins are unavailable."];return;
    }
    NSString *phase = status[@"phase"];
    id current = status[@"subject"];
    BOOL active = [phase isEqual:@"connected"];
    BOOL expired = [phase isEqual:@"expired"];
    if (active || expired) {
        NSMutableArray *matching = [NSMutableArray array];
        for (NSDictionary *account in accounts) {
            if ([account[@"subject"] isEqual:current]) [matching addObject:account];
        }
        accounts = matching;
    }
    if (!accounts.count) {
        [self canvasSettled:(active || expired) ? @"No saved sign-in for this Gmail account. Disconnect to view other saved sign-ins." :
            @"No saved Gmail sign-ins for this release."];return;
    }
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Saved Gmail sign-ins on this Mac";
    alert.informativeText = @"Choose an account saved on this Mac. VANCE verifies the email address again before using a resumed sender.";
    NSPopUpButton *picker = [[NSPopUpButton alloc] initWithFrame:NSMakeRect(0,0,380,28) pullsDown:NO];
    [picker addItemWithTitle:@"Choose a saved sign-in"];
    NSMutableSet<NSString *> *labels = [NSMutableSet set];
    for (NSDictionary *account in accounts) {
        NSString *locator = [self.canvasStorageOwner gmailLocatorForClient:status[@"client_id"] subject:account[@"subject"]];
        if (!locator) { [self canvasSettled:@"Saved Gmail sign-ins are unavailable."];return; }
        NSString *fingerprint = [locator substringFromIndex:locator.length - 12];
        if ([labels containsObject:fingerprint]) { [self canvasSettled:@"Saved Gmail sign-ins are ambiguous."];return; }
        [labels addObject:fingerprint];
        [picker addItemWithTitle:account[@"email"] ? [NSString stringWithFormat:@"%@ · %@", account[@"email"], fingerprint] : fingerprint];
    }
    alert.accessoryView = picker;
    [alert addButtonWithTitle:@"Cancel"];
    if (!active) [alert addButtonWithTitle:@"Review resume"];
    [alert addButtonWithTitle:@"Review forget"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window) return;
        owner.canvasSheet = nil;
        NSInteger selected = picker.indexOfSelectedItem - 1;
        if ((response != NSAlertSecondButtonReturn && (active || response != NSAlertThirdButtonReturn)) ||
            selected < 0 || selected >= (NSInteger)accounts.count) {
            [owner canvasSettled:@"No change to saved Gmail sign-ins."];return;
        }
        NSString *op = !active && response == NSAlertSecondButtonReturn ? @"gmail-resume-sender" : @"gmail-forget-sender";
        [owner confirmGmailStorage:op status:status account:accounts[(NSUInteger)selected]];
    }];
}

- (void)receiveGmailStorageStatus:(NSDictionary *)status {
    self.gmailExpectedGeneration = status[@"generation"];
    NSString *phase = status[@"phase"];
    if ([self.gmailAction isEqual:@"save"]) {
        if (![phase isEqual:@"connected"]) { [self canvasSettled:@"Connect Gmail before saving its sign-in."];return; }
        [self confirmGmailStorage:@"gmail-retain-sender" status:status
            account:@{@"subject":status[@"subject"], @"email":status[@"email"]}];
        return;
    }
    if (![@[@"connected", @"expired", @"disconnected", @"consent-declined"] containsObject:phase]) {
        [self canvasSettled:@"Finish or disconnect the current Gmail sign-in before browsing saved sign-ins."];return;
    }
    CanvasKeychainItems *storage = self.canvasStorageOwner;
    NSObject *lookup = [NSObject new];
    self.canvasSavedLookup = lookup;
    __weak Shell *weak = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSArray *accounts = [storage savedGmailAccountsForClient:status[@"client_id"]];
        dispatch_async(dispatch_get_main_queue(), ^{ [weak finishSavedGmailLookup:lookup accounts:accounts status:status]; });
    });
}

#endif
- (void)invalidateCanvas {
#ifdef CANVAS_REVIEWED_PDF
    self.canvasPDFEpoch=nil;self.canvasPDFJob.current=NO;self.canvasPDFJob=nil;self.canvasPDFMetadata=nil;
#endif
#ifdef CANVAS_SIGNED_STORAGE
    [self retireCanvasStorageLease];
    self.canvasStorageUser = nil;
    self.canvasSavedLookup = nil;
#endif
    ASWebAuthenticationSession *session=self.canvasSession;
    NSWindow *sheet=self.canvasSheet;
    self.canvasSession=nil;self.canvasLoginCanceled=NO;self.canvasSheet=nil;self.canvasRequest=0;self.canvasOperation=nil;
    self.canvasBrowserStartFailed=NO;
    self.canvasPublisher=nil;self.canvasOwner=nil;self.canvasGeneration=nil;self.canvasPhase=nil;self.pendingInstitutionKey=nil;
    self.institutionMenu=nil;self.institutionStartButton=nil;
    self.canvasCourseNavigationApproved=NO;
    self.canvasDiscoveryChoice=nil;self.canvasDiscoveryPending=nil;self.canvasDraftEvidence=nil;self.canvasFileEvidence=nil;
    self.gmailInboxAction=nil;self.gmailInboxGeneration=nil;self.gmailInboxEmail=nil;
    self.gmailThreadReview=nil;self.gmailThreadOffer=nil;self.gmailThreadPending=nil;self.gmailFollowupThreadResult=nil;
    self.gmailLabelReview=nil;self.gmailLabelName=nil;self.gmailRequestedLabel=nil;
    self.calendarDateReview=nil;self.calendarDatePending=nil;
    self.workspaceAction=nil;self.workspaceExpectedAccount=nil;self.workspaceExpectedGeneration=nil;self.workspaceReadEmail=nil;self.workspaceCalendarDay=nil;self.workspaceCalendarWindow=nil;self.workspaceGeneration=nil;self.workspacePurposes=nil;
    self.googleCalendarChangeWorkspace=NO;self.googleCalendarChangeZone=nil;self.googleCalendarAvailabilityPlan=nil;
    self.googleCalendarAction=nil;self.googleCalendarDay=nil;self.messagesCalendarToken=nil;self.googleCalendarGeneration=nil;self.googleCalendarWindow=nil;self.googleCalendarEmail=nil;
    self.gmailAction=nil;self.gmailConnectProfessorOrigin=nil;self.gmailExpectedGeneration=nil;self.gmailDraftForReview=nil;self.gmailSendReviewID=nil;self.smsDraftForReview=nil;self.smsSetupPending=NO;
    self.messagesProfessorClaimPending=NO;self.messagesProfessorCheckToken=nil;self.messagesProfessorRelease=NO;self.messagesProfessorReadDeclined=NO;self.messagesProfessorDraftResult=nil;self.messagesProfessorDeclinedSendOrigin=nil;
    self.messagesRouteAction=nil;
    self.discordBrowserOpenFailed=NO;
    self.leadReviewPending=NO;
    self.canvasButton.enabled=NO;
    self.canvasLabel.stringValue=@"";
    PageReply *page=self.canvasPageReply,*connect=self.canvasConnectReply;
    self.canvasConnectReply=nil;self.canvasPageReply=nil;self.canvasAssignment=nil;self.canvasTutorTicket=nil;
    self.gmailFollowupPreviewID=nil;
    self.canvasStatusOnly=NO;self.canvasStatusDraftTicket=nil;self.canvasSignInOrigin=nil;
    self.canvasWorkFitCalendarView=nil;self.canvasWorkFitPendingRead=nil;
    self.canvasWorkFitCalendarObserved=0;
    self.pendingCanvasRetentionReopen=nil;
    self.canvasTutorBinding=nil;
    self.canvasAssignmentProfessorReceipt=nil;
    self.canvasAssignmentNavigationReceipt=nil;
    self.canvasPlanningReceipt=nil;
    self.canvasWorkFitReceipt=nil;
    self.canvasWorkFitReuse=nil;
    self.canvasRetentionOffer=nil;self.canvasRetentionRequest=nil;
    self.canvasLocalAssignments=nil;self.canvasLocalAssignmentRequest=nil;
    [page resolve:nil];
    [connect resolve:nil];
    [session cancel];
    if(sheet.sheetParent)[sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
}
- (void)canvasSettled:(NSString *)message {
    PageReply *connect=self.canvasConnectReply;
    self.canvasConnectReply=nil;
    [self invalidateCanvas];
    self.canvasLabel.stringValue=message;
    self.canvasButton.enabled=!self.localPlanningOwner && self.runtimeURL!=nil && !self.failed && !self.quitting;
    [connect resolve:message.length?@{@"profile":@"canvas-connection-message-v1",@"message":message}:nil];
}
// A verified status reply from another provider is not a Canvas account change.
- (void)settleIndependentAccountStatus:(NSString *)message result:(NSDictionary *)result {
    PageReply *pending=self.canvasConnectReply;
    self.canvasConnectReply=nil;
    NSDictionary *draft=self.canvasDraftEvidence, *file=self.canvasFileEvidence;
    NSDictionary *choice=self.canvasDiscoveryChoice;
    NSNumber *owner=self.canvasOwner;
    NSString *origin=self.canvasPublisher[@"origin"];
    BOOL (^sameCanvas)(NSDictionary *)=^BOOL(NSDictionary *evidence) {
        return [evidence[@"binding"][@"owner"] isEqual:owner] &&
            [evidence[@"binding"][@"origin"] isEqual:origin];
    };
    if (!sameCanvas(draft)) draft=nil;
    if (!draft || ![file[@"binding"] isEqual:draft[@"binding"]] ||
        ![file[@"course"] isEqual:draft[@"course"]]) file=nil;
    if ((!choice[@"navigation_ticket"] && !canvasProfessorOrigin(choice).count) || !sameCanvas(choice)) choice=nil;
    [self canvasSettled:message];
    self.canvasDraftEvidence=draft;
    self.canvasFileEvidence=file;
    self.canvasDiscoveryChoice=choice;
    [pending resolve:result];
}
- (void)settleGmailSenderPhase:(NSString *)phase message:(NSString *)message {
    NSDictionary *result = @{@"profile":@"canvas-connection-message-v1", @"phase":phase, @"message":message};
    if ([self.gmailAction isEqual:@"status"]) {
        [self settleIndependentAccountStatus:message result:result];
        return;
    }
    PageReply *pending = self.canvasConnectReply;
    self.canvasConnectReply = nil;
    [self canvasSettled:message];
    [pending resolve:result];
}
- (void)sendCanvas:(NSString *)operation fields:(NSDictionary *)fields {
    BOOL school=[@[@"institutions",@"choose-institution"] containsObject:operation];
    if(self.failed || self.quitting || (!self.runtimeURL && !school) || self.canvasRequest)return;
    if(self.sequence>=INT_MAX){[self unavailable];return;}
    NSMutableDictionary *packet=[@{@"id":@(++self.sequence),@"command":@"canvas-auth",
        @"profile":@"owned-canvas-auth-request-v1",@"op":operation} mutableCopy];
    if(![@[@"context", @"institutions", @"discord-begin", @"discord-check", @"discord-cancel", @"discord-install-begin", @"discord-install-check"] containsObject:operation]){
        if(!self.canvasOwner){[self unavailable];return;}
        packet[@"owner_generation"]=self.canvasOwner;
    }
    [packet addEntriesFromDictionary:fields];
    NSData *raw=[NSJSONSerialization dataWithJSONObject:packet options:0 error:nil];
    if(!raw || raw.length+9>16384){[self unavailable];return;}
    NSMutableData *line=[NSMutableData dataWithBytes:"@cvauth " length:8];
    [line appendData:raw];[line appendBytes:"\n" length:1];
    self.canvasRequest=self.sequence;self.canvasOperation=operation;self.canvasButton.enabled=NO;
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)canvasConnect:(id)sender {
    if(!self.canvasButton || sender!=self.canvasButton || !self.canvasButton.enabled || self.window.attachedSheet ||
       self.canvasRequest || self.canvasSession || self.failed || self.quitting || !self.runtimeURL)return;
    if(@available(macOS 14.4,*)){
        self.canvasLabel.stringValue=@"Checking Canvas configuration…";
        [self sendCanvas:@"context" fields:@{}];
    }else [self canvasSettled:@"Canvas sign-in requires macOS 14.4 or later."];
}
- (ASPresentationAnchor)presentationAnchorForWebAuthenticationSession:(ASWebAuthenticationSession *)session {
    return self.window;
}
- (void)completeCanvasSession:(ASWebAuthenticationSession *)session result:(NSURL *)result error:(NSError *)error {
    if(!session || self.canvasSession!=session || self.failed || self.quitting || !self.runtimeURL ||
       !self.canvasPublisher || !self.canvasOwner || !self.canvasGeneration)return;
    self.canvasSession=nil; // Consume the session before sending any result.
    self.canvasLoginCanceled=[error.domain isEqual:ASWebAuthenticationSessionErrorDomain] &&
        error.code==ASWebAuthenticationSessionErrorCodeCanceledLogin;
    NSString *returned=result.absoluteString;
    NSURLComponents *parts=result?[NSURLComponents componentsWithURL:result resolvingAgainstBaseURL:NO]:nil;
    NSString *base=self.canvasPublisher[@"callback"];
    if(error || !canvasPattern(returned,@"\\A[!-~]+\\z",8192) || ![canvasURLBase(parts) isEqual:base] ||
       ![returned hasPrefix:[base stringByAppendingString:@"?"]]){
        [self sendCanvas:@"cancel" fields:@{@"generation":self.canvasGeneration}];
        return;
    }
    self.canvasLabel.stringValue=@"Completing Canvas sign-in…";
    [self sendCanvas:@"callback" fields:@{@"callback_url":returned}];
}
- (BOOL)startCanvasBrowserSession:(ASWebAuthenticationSession *)session {
    return [session start];
}
- (void)presentCanvasURL:(NSURL *)url {
    if(@available(macOS 14.4,*)){
        NSURLComponents *callback=[NSURLComponents componentsWithString:self.canvasPublisher[@"callback"]];
        ASWebAuthenticationSessionCallback *target=[ASWebAuthenticationSessionCallback callbackWithHTTPSHost:callback.host path:callback.path];
        __weak Shell *weak=self;
        __block __weak ASWebAuthenticationSession *expected=nil;
        ASWebAuthenticationSession *session=[[ASWebAuthenticationSession alloc] initWithURL:url callback:target completionHandler:^(NSURL *result,NSError *error){
            dispatch_async(dispatch_get_main_queue(), ^{
                [weak completeCanvasSession:expected result:result error:error];
            });
        }];
        expected=session;self.canvasSession=session;session.presentationContextProvider=self;
        // Avoid relying on an existing browser session for identity or permission.
        session.prefersEphemeralWebBrowserSession=YES;
        if([self startCanvasBrowserSession:session])return;
        self.canvasSession=nil;
    }
    self.canvasBrowserStartFailed=YES;
    [self sendCanvas:@"cancel" fields:@{@"generation":self.canvasGeneration}];
}
- (void)confirmCanvas:(NSDictionary *)status {
    NSString *phase = status[@"phase"];
    if(!self.window || self.window.attachedSheet){[self canvasSettled:@"Canvas sign-in was not started."];return;}
    BOOL disconnect=[@[@"connected",@"refresh-required"] containsObject:phase];
    NSAlert *alert=[NSAlert new];
    alert.messageText=disconnect?@"Disconnect Canvas locally?":@"Sign in to Canvas?";
    alert.informativeText=disconnect?@"This clears this running connection. It does not revoke access at Canvas or delete previously retained data.":
        [NSString stringWithFormat:@"%@\n\nRequested access:\n%@\n\nSign-in keeps credentials in memory for this running session. It does not authorize VANCE to read course data, learn from it, or act on your behalf.",self.canvasPublisher[@"origin"],[self.canvasPublisher[@"scopes"] componentsJoinedByString:@"\n"]];
    if ([phase isEqual:@"refresh-required"]) {
        alert.messageText = @"Disconnect expired Canvas access?";
        alert.informativeText = [NSString stringWithFormat:
            @"School: %@\nCanvas account ID %@\n\nDisconnect locally, then choose Connect Canvas to sign in again. Saved connections and Canvas permissions are unchanged.",
            self.canvasPublisher[@"origin"], status[@"user_id"]];
    }
    if (!disconnect && ![self.canvasPublisher[@"scopes"] containsObject:@"url:GET|/api/v1/courses"]) {
        alert.informativeText = [alert.informativeText stringByAppendingString:
            @"\n\nThis school's configuration does not include permission to list courses."];
    }
    if (!disconnect) {
        NSSet *scopes = [NSSet setWithArray:self.canvasPublisher[@"scopes"]];
        NSSet *instructorScopes = [NSSet setWithArray:@[
            @"url:GET|/api/v1/courses", @"url:GET|/api/v1/courses/:id",
            @"url:GET|/api/v1/courses/:course_id/enrollments",
            @"url:GET|/api/v1/courses/:course_id/users"]];
        if (![instructorScopes isSubsetOfSet:scopes]) {
            alert.informativeText = [alert.informativeText stringByAppendingString:
                @"\n\nThis school's configuration does not include all permissions needed to find instructors."];
        }
    }
    [alert addButtonWithTitle:disconnect?@"Disconnect locally":@"Continue to Canvas"];
    [alert addButtonWithTitle:@"Cancel"];
#ifdef CANVAS_SIGNED_STORAGE
    BOOL canSave = self.canvasStorageOwner && [phase isEqual:@"connected"] &&
        [status[@"credential_retention"] isEqual:@"process memory only; no secure-erasure claim"];
    BOOL canBrowseSaved = self.canvasStorageOwner && self.canvasStorageChannel;
    if (canSave) [alert addButtonWithTitle:@"Save connection…"];
    if (canBrowseSaved) [alert addButtonWithTitle:@"Saved accounts…"];
#endif
    NSNumber *reviewedOwner = self.canvasOwner;
    NSNumber *reviewedGeneration = status[@"generation"];
    NSDictionary *reviewedPublisher = [self.canvasPublisher copy];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if(!owner || owner.canvasSheet!=alert.window)return;
        owner.canvasSheet=nil;
        if (response != NSAlertSecondButtonReturn &&
            (![reviewedOwner isEqual:owner.canvasOwner] ||
             ![reviewedGeneration isEqual:owner.canvasGeneration] ||
             ![reviewedPublisher isEqual:owner.canvasPublisher])) {
            [owner canvasSettled:@"The Canvas connection changed. Review the connection again."];
            return;
        }
#ifdef CANVAS_SIGNED_STORAGE
        if (canSave && response == NSAlertThirdButtonReturn) { [owner confirmCanvasStorage:@"retain-refresh" status:status user:status[@"user_id"]]; return; }
        if (canBrowseSaved && response == (canSave ? NSAlertThirdButtonReturn + 1 : NSAlertThirdButtonReturn)) {
            [owner loadSavedCanvasAccounts:status]; return;
        }
#endif
        if(response!=NSAlertFirstButtonReturn){[owner canvasSettled:@"No change to Canvas."];return;}
        [owner sendCanvas:disconnect?@"disconnect":@"begin" fields:disconnect?@{@"generation":reviewedGeneration}:
            @{@"generation":reviewedGeneration,@"human_confirmed":@YES}];
    }];
}
- (void)cancelCanvasPage {
    self.gmailThreadOffer=nil;self.gmailThreadPending=nil;self.gmailFollowupThreadResult=nil;
    self.calendarDateReview=nil;
    self.canvasTutorBinding=nil;
    self.canvasAssignmentProfessorReceipt=nil;
    self.canvasAssignmentNavigationReceipt=nil;
    self.canvasPlanningReceipt=nil;
    self.canvasWorkFitReceipt=nil;
    self.canvasWorkFitReuse=nil;
    self.canvasRetentionOffer=nil;self.canvasRetentionRequest=nil;
    self.canvasLocalAssignments=nil;self.canvasLocalAssignmentRequest=nil;
#ifdef CANVAS_REVIEWED_PDF
    self.canvasPDFJob.current=NO;
#endif
    self.canvasFileEvidence = nil;
    self.canvasDiscoveryChoice = nil;
    self.canvasDraftEvidence = nil;
#ifdef CANVAS_SIGNED_STORAGE
    if (self.canvasStorageLease && canvasStorageOperation(self.canvasOperation)) {
        [self canvasSettled:CanvasStorageOutcomeUnconfirmed];
        return;
    }
    if (self.canvasStorageLease && gmailStorageOperation(self.canvasOperation)) {
        [self canvasSettled:@"Saved Gmail sign-in outcome is unconfirmed. Check Saved Gmail before retrying."];
        return;
    }
#endif
    if(self.canvasConnectReply){
        PageReply *connect=self.canvasConnectReply;
        self.canvasConnectReply=nil;
        [connect resolve:nil];
        if (self.gmailLabelReview && self.gmailInboxGeneration) {
            [self cancelGmailLabelReview];
            return;
        }
        if ([self.canvasOperation isEqual:@"inbox-begin"]) {
            // The owned child may already have opened a listener. Retire it when the
            // begin reply supplies its generation, before showing any browser window.
            return;
        }
        ASWebAuthenticationSession *session=self.canvasSession;
        if((session || [self.canvasOperation isEqual:@"callback"]) && self.canvasGeneration &&
           self.runtimeURL && !self.failed && !self.quitting){
            self.canvasSession=nil;
            [session cancel];
            self.canvasRequest=0;
            [self sendCanvas:@"cancel" fields:@{@"generation":self.canvasGeneration}];
        }else [self canvasSettled:@""];
        return;
    }
#ifdef CANVAS_SIGNED_STORAGE
    if (self.canvasSavedLookup) { [self canvasSettled:@""]; return; }
#endif
    if(!self.canvasPageReply)return;
    NSString *ticket=self.canvasTutorTicket;
    NSNumber *generation=self.canvasGeneration;
    BOOL dispatched=([self.canvasOperation isEqual:@"tutor"] || canvasDiscovery(self.canvasOperation) ||
                     canvasRetentionOperation(self.canvasOperation)) && ticket && generation;
    PageReply *reply=self.canvasPageReply;
    self.canvasPageReply=nil;
    self.canvasTutorTicket=nil;
    [reply resolve:nil];
    if (self.smsSetupPending) {
        if (self.canvasRequest) return;
        NSWindow *sheet = self.canvasSheet;
        self.canvasSheet = nil;
        if (sheet.sheetParent) [sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
        [self settleSMSReply:@"texting-canceled"];
        return;
    }
    if (self.smsDraftForReview && self.runtimeURL && !self.failed && !self.quitting) {
        if ([@[@"context", @"sms-review", @"sms-send", @"sms-cancel"] containsObject:self.canvasOperation ?: @""]) return;
        NSWindow *sheet = self.canvasSheet;
        self.canvasSheet = nil;
        if (sheet.sheetParent) [sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
        [self sendCanvas:@"sms-cancel" fields:@{}];
        return;
    }
    if(self.gmailDraftForReview && self.runtimeURL && !self.failed && !self.quitting){
        // Let the outstanding prepare settle before canceling its service-side review.
        // Controller workers can otherwise process cancel before prepare.
        if ([self.canvasOperation isEqual:@"gmail-review"]) return;
        NSWindow *sheet=self.canvasSheet;
        self.canvasSheet=nil;self.gmailDraftForReview=nil;self.canvasRequest=0;
        if(sheet.sheetParent)[sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
        NSString *reviewID = self.gmailSendReviewID;
        if (reviewID) [self sendCanvas:@"gmail-cancel" fields:@{@"review_id":reviewID}];
        else [self canvasSettled:@""];
    }else if(dispatched && self.runtimeURL && !self.failed && !self.quitting){
        self.canvasRequest=0;
        [self sendCanvas:@"tutor-cancel" fields:@{@"ticket":ticket,@"generation":generation}];
    }else [self canvasSettled:@""];
}
- (NSTimeInterval)foregroundClock { return NSProcessInfo.processInfo.systemUptime; }
- (NSString *)currentForegroundBundle {
    return NSWorkspace.sharedWorkspace.frontmostApplication.bundleIdentifier;
}
- (NSNotificationCenter *)foregroundNotificationCenter {
    return NSWorkspace.sharedWorkspace.notificationCenter;
}
- (NSString *)foregroundBundleFromNotification:(NSNotification *)note {
    id app=note.userInfo[NSWorkspaceApplicationKey];
    return [app isKindOfClass:NSRunningApplication.class] ? [app bundleIdentifier] : nil;
}
- (void)removeForegroundObservers {
    if (!self.foregroundObservers) return;
    NSNotificationCenter *center=[self foregroundNotificationCenter];
    for (id observer in self.foregroundObservers) [center removeObserver:observer];
    self.foregroundObservers=nil;
}
- (void)clearForegroundContext {
    [self removeForegroundObservers];
    self.foregroundContext=nil;
    PageReply *reply=self.foregroundReply;
    NSWindow *sheet=self.foregroundSheet;
    self.foregroundReply=nil;
    self.foregroundSheet=nil;
    [reply resolve:nil];
    if (sheet.sheetParent) [sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
}
- (void)pauseForegroundContext:(NSString *)reason {
    [self.foregroundContext pause:reason at:[self foregroundClock]];
    [self removeForegroundObservers];
}
- (void)watchForegroundContext:(ForegroundContext *)session {
    NSNotificationCenter *center=[self foregroundNotificationCenter];
    NSOperationQueue *queue=NSOperationQueue.mainQueue;
    __weak Shell *weak=self;
    __weak ForegroundContext *expected=session;
    id activated=[center addObserverForName:NSWorkspaceDidActivateApplicationNotification object:nil queue:queue
        usingBlock:^(NSNotification *note) {
            Shell *owner=weak;
            ForegroundContext *current=expected;
            if (!current || owner.foregroundContext!=current) return;
            NSTimeInterval now=[owner foregroundClock];
            [current statusAt:now];
            if ([current.phase isEqual:@"active"])
                [current observe:[owner foregroundBundleFromNotification:note] at:now];
            if (![current.phase isEqual:@"active"]) [owner removeForegroundObservers];
        }];
    NSMutableArray *observers=[NSMutableArray arrayWithObject:activated];
    NSDictionary *pauseEvents=@{NSWorkspaceSessionDidResignActiveNotification:@"session-inactive",
        NSWorkspaceScreensDidSleepNotification:@"screen-sleep", NSWorkspaceWillSleepNotification:@"system-sleep",
        NSWorkspaceDidWakeNotification:@"system-wake", NSWorkspaceSessionDidBecomeActiveNotification:@"session-return"};
    for (NSNotificationName name in pauseEvents) {
        NSString *reason=pauseEvents[name];
        id token=[center addObserverForName:name object:nil queue:queue usingBlock:^(NSNotification *note) {
            Shell *owner=weak;
            ForegroundContext *current=expected;
            if (current && owner.foregroundContext==current) {
                if ([reason isEqual:@"system-wake"] || [reason isEqual:@"session-return"]) {
                    current.currentMatch=-1;
                }
                [owner pauseForegroundContext:reason];
            }
        }];
        [observers addObject:token];
    }
    self.foregroundObservers=[observers copy];
    [session observe:[self currentForegroundBundle] at:[self foregroundClock]];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)(session.duration*NSEC_PER_SEC)),
        dispatch_get_main_queue(), ^{
            Shell *owner=weak;
            if (expected && owner.foregroundContext==expected)
                [owner pauseForegroundContext:@"time-limit"];
        });
}
- (NSDictionary *)foregroundStatus {
    if (!self.foregroundContext) return @{@"profile":@"foreground-context-v1",@"phase":@"idle"};
    NSDictionary *status=[self.foregroundContext statusAt:[self foregroundClock]];
    if (![status[@"phase"] isEqual:@"active"]) [self removeForegroundObservers];
    return status;
}
- (void)handleForegroundContext:(NSDictionary *)body reply:(void (^)(id, NSString *))replyHandler {
    NSString *action=body[@"foreground_context"];
    if (keys(body,@[@"foreground_context"])) {
        if ([action isEqual:@"clear"]) [self clearForegroundContext];
        else if ([action isEqual:@"pause"]) [self pauseForegroundContext:@"user"];
        else if ([action isEqual:@"status"]) {
            ForegroundContext *session=self.foregroundContext;
            NSTimeInterval now=[self foregroundClock];
            if ([session.phase isEqual:@"active"] && isfinite(now) && now>=session.lastAt &&
                now<session.beganAt+session.duration) [session verify:[self currentForegroundBundle]];
        } else {
            replyHandler(nil,@"Foreground context request unavailable");return;
        }
        replyHandler([self foregroundStatus],nil);return;
    }
    NSString *app=body[@"app"];
    NSArray *configuration=[app isKindOfClass:NSString.class] ? foregroundApplications()[app] : nil;
    BOOL explicitDuration=keys(body,@[@"foreground_context",@"app",@"minutes"]);
    id requestedMinutes=body[@"minutes"];
    if ((!explicitDuration && !keys(body,@[@"foreground_context",@"app"])) ||
        (explicitDuration && (!integer(requestedMinutes) || [requestedMinutes longLongValue]<1 ||
                              [requestedMinutes longLongValue]>10)) ||
        ![action isEqual:@"start"] || !configuration ||
        self.foregroundReply || !self.window || self.window.attachedSheet || self.quitting || self.failed ||
        self.canvasRequest || self.canvasPageReply || self.canvasConnectReply || self.canvasSession || self.pageReply) {
        replyHandler(nil,@"Foreground context review unavailable");return;
    }
    NSInteger minutes=explicitDuration ? [requestedMinutes integerValue] : 10;
    PageReply *pending=[PageReply new];
    pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
    self.foregroundReply=pending;
    NSAlert *alert=[NSAlert new];
    alert.messageText=[NSString stringWithFormat:@"Observe when %@ is in front?",configuration[0]];
    NSString *window=explicitDuration ? [NSString stringWithFormat:@"%ld minute%@",(long)minutes,minutes==1 ? @"" : @"s"] : @"ten minutes";
    alert.informativeText=[NSString stringWithFormat:@"For up to %@, VANCE can keep a local count of foreground minutes for this app. It stays in this session. You can pause or clear it from chat.",window];
    [alert addButtonWithTitle:@"Observe app activity"];
    [alert addButtonWithTitle:@"Cancel"];
    self.foregroundSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.foregroundReply!=pending || owner.foregroundSheet!=alert.window) return;
        owner.foregroundReply=nil;
        owner.foregroundSheet=nil;
        if (response!=NSAlertFirstButtonReturn) { [pending resolve:nil];return; }
        [owner clearForegroundContext];
        ForegroundContext *session=[[ForegroundContext alloc] initForApp:app at:[owner foregroundClock]
                                                                    duration:minutes*60];
        if (session) {
            owner.foregroundContext=session;
            [owner watchForegroundContext:session];
        }
        [pending resolve:[owner foregroundStatus]];
    }];
}
- (void)previewLocalGmailFollowup:(NSDictionary *)draft identifier:(NSNumber *)identifier
                           reply:(void (^)(id, NSString *))replyHandler {
    NSCharacterSet *lineSeparators = [NSCharacterSet characterSetWithCharactersInString:@"\u2028\u2029"];
    if (!canvasGeneration(identifier) || identifier.longLongValue < 1 ||
        !keys(draft,@[@"to",@"subject",@"body"]) ||
        !canvasPattern(draft[@"to"],@"\\A(?=[^@]{1,64}@)[A-Za-z0-9!#$%&'*+/=?^_{|}~-]+(?:\\.[A-Za-z0-9!#$%&'*+/=?^_{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+\\z",254) ||
        !canvasDraftText(draft[@"subject"],120,NO) || !canvasDraftText(draft[@"body"],512,YES) ||
        [draft[@"subject"] rangeOfCharacterFromSet:lineSeparators].location != NSNotFound ||
        [draft[@"body"] rangeOfCharacterFromSet:lineSeparators].location != NSNotFound ||
        !self.runtimeURL || !self.window || self.window.attachedSheet || self.quitting || self.failed ||
        self.canvasRequest || self.canvasSession || self.canvasConnectReply || self.canvasPageReply || self.pageReply) {
        replyHandler(nil,@"Local draft preview unavailable.");return;
    }
    PageReply *pending=[PageReply new];
    pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
    self.canvasConnectReply=pending;
    self.gmailFollowupPreviewID=identifier;
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Local Gmail follow-up draft";
    alert.informativeText=[NSString stringWithFormat:
        @"To: %@\nSubject: %@\n\n%@\n\nThis is a local preview.",draft[@"to"],draft[@"subject"],draft[@"body"]];
    [alert addButtonWithTitle:@"Close preview"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasConnectReply!=pending || owner.canvasSheet!=alert.window) return;
        owner.canvasConnectReply=nil;
        owner.canvasSheet=nil;
        owner.gmailFollowupPreviewID=nil;
        [pending resolve:@{@"profile":@"gmail-followup-local-native-preview-v1",
            @"status":response==NSAlertFirstButtonReturn?@"viewed":@"closed"}];
    }];
}
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message replyHandler:(void (^)(id, NSString *))replyHandler {
    if(![message.name isEqual:@"canvasAssignment"] || !message.frameInfo.isMainFrame ||
       ![self currentPage:message.webView frame:message.frameInfo]){
        replyHandler(nil,@"Canvas request unavailable");return;
    }
    NSDictionary *body=message.body;
    if ([body isKindOfClass:NSDictionary.class] && body[@"foreground_context"]) {
        [self handleForegroundContext:body reply:replyHandler];return;
    }
    if(keys(body,@[@"cancel"]) && boolean(body[@"cancel"]) && [body[@"cancel"] boolValue]){
        [self cancelCanvasPage];replyHandler(NSNull.null,nil);return;
    }
#ifdef CANVAS_SIGNED_STORAGE
    if (self.canvasSavedLookup) {replyHandler(nil,@"Canvas storage review is in progress");return;}
#endif
#ifdef IMPERIUM_DISCORD_OAUTH
    if (keys(body,@[@"discord_action"]) && [@[@"begin",@"check",@"cancel",@"install-begin",@"install-check"] containsObject:body[@"discord_action"]]) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet || !self.runtimeURL) {
            replyHandler(nil,@"Discord setup is unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasConnectReply=pending;
        [self sendCanvas:[@"discord-" stringByAppendingString:body[@"discord_action"]] fields:@{}];
        return;
    }
#endif
    if (keys(body,@[@"gmail_followup_local_preview",@"preview_id"])) {
        [self previewLocalGmailFollowup:body[@"gmail_followup_local_preview"] identifier:body[@"preview_id"]
                                 reply:replyHandler];
        return;
    }
    if (keys(body,@[@"cancel_gmail_followup_local_preview"]) &&
        canvasGeneration(body[@"cancel_gmail_followup_local_preview"])) {
        if ([self.gmailFollowupPreviewID isEqual:body[@"cancel_gmail_followup_local_preview"]]) {
            PageReply *pending=self.canvasConnectReply;
            NSWindow *sheet=self.canvasSheet;
            self.canvasConnectReply=nil;
            self.canvasSheet=nil;
            self.gmailFollowupPreviewID=nil;
            if (sheet.sheetParent) [sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
            [pending resolve:nil];
        }
        replyHandler(NSNull.null,nil);
        return;
    }
    BOOL messagesClaim=keys(body,@[@"messages_professor"]) && [body[@"messages_professor"] isEqual:@"claim"];
    BOOL messagesCheck=keys(body,@[@"messages_professor",@"messages_origin"]) &&
        [@[@"check",@"release"] containsObject:body[@"messages_professor"] ?: @""] &&
        canvasPattern(body[@"messages_origin"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL messagesRoute=keys(body,@[@"messages_route"]) &&
        [@[@"status",@"manage",@"pause",@"calendar-review",@"voice-status",@"voice-review",@"voice-revoke"] containsObject:body[@"messages_route"] ?: @""];
    BOOL messagesCalendarReply=keys(body,@[@"messages_route",@"messages_calendar_token"]) &&
        [@[@"calendar-reply",@"calendar-outcome"] containsObject:body[@"messages_route"] ?: @""] &&
        canvasPattern(body[@"messages_calendar_token"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL leadReview=keys(body,@[@"lead_review"]) && [body[@"lead_review"] isEqual:@"open"];
    if (messagesClaim || messagesCheck || messagesRoute || messagesCalendarReply || leadReview) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet || !self.runtimeURL) {
            replyHandler(nil,@"Messages review is unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasPageReply=pending;
        self.messagesProfessorClaimPending=messagesClaim;
        self.messagesProfessorCheckToken=messagesCheck ? body[@"messages_origin"] : nil;
        self.messagesProfessorRelease=messagesCheck && [body[@"messages_professor"] isEqual:@"release"];
        self.messagesRouteAction=(messagesRoute || messagesCalendarReply) ? body[@"messages_route"] : nil;
        self.messagesCalendarToken=messagesCalendarReply ? body[@"messages_calendar_token"] : nil;
        self.leadReviewPending=leadReview;
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    if (keys(body, @[@"sms_setup"]) && boolean(body[@"sms_setup"]) && [body[@"sms_setup"] boolValue]) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet || !self.runtimeURL) {
            replyHandler(nil, @"SMS setup is unavailable"); return;
        }
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasPageReply = pending;
        self.smsSetupPending = YES;
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    if (keys(body, @[@"sms_draft"]) && smsDraftFields(body[@"sms_draft"])) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet || !self.runtimeURL) {
            replyHandler(nil, @"SMS review is unavailable"); return;
        }
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasPageReply = pending;
        self.smsDraftForReview = [body[@"sms_draft"] copy];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL namedLabel=keys(body,@[@"inbox_action",@"requested_label"]) &&
        [body[@"inbox_action"] isEqual:@"read-label"] && canvasDraftText(body[@"requested_label"],120,NO);
    BOOL threadRead=keys(body,@[@"inbox_action",@"thread_ticket",@"thread_index"]) &&
        [body[@"inbox_action"] isEqual:@"read-thread"] && integer(body[@"thread_index"]);
    if (threadRead || namedLabel || (keys(body, @[@"inbox_action"]) &&
        [@[@"connect", @"status", @"disconnect", @"cancel-sign-in", @"read", @"read-label", @"read-for-thread", @"read-sent-for-thread"] containsObject:body[@"inbox_action"]])) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {replyHandler(nil,@"Gmail inbox is unavailable");return;}
        NSDictionary *offer=self.gmailThreadOffer;
        self.gmailThreadOffer=nil;
        if (threadRead) {
            NSArray *rows=offer[@"rows"];
            NSInteger index=[body[@"thread_index"] integerValue];
            NSTimeInterval elapsed=NSProcessInfo.processInfo.systemUptime-[offer[@"observed"] doubleValue];
            if (![offer[@"ticket"] isEqual:body[@"thread_ticket"]] || index<0 || (NSUInteger)index>=rows.count ||
                elapsed<0 || elapsed>120) {
                replyHandler(nil,@"Review a current Gmail inbox preview first.");return;
            }
            NSDictionary *selected=rows[(NSUInteger)index];
            NSUInteger matches=0;
            for (NSDictionary *row in rows) {
                if ([row[@"internal_date"] isEqual:selected[@"internal_date"]] &&
                    [row[@"from_header"] isEqual:selected[@"from_header"]] &&
                    [row[@"subject_header"] isEqual:selected[@"subject_header"]]) matches++;
            }
            if (matches!=1) {
                replyHandler(nil,@"This Gmail header is indistinguishable from another result.");return;
            }
            self.gmailThreadPending=@{@"row":selected,@"review":offer[@"review"],
                @"generation":offer[@"generation"],@"email":offer[@"email"],@"owner":offer[@"owner"],
                @"observed":offer[@"observed"],@"workspace":offer[@"workspace"]};
            if ([offer[@"workspace"] boolValue]) self.workspaceAction=@"read-inbox-thread";
        }
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasConnectReply = pending;
        self.gmailInboxAction = body[@"inbox_action"];
        self.gmailRequestedLabel = namedLabel ? body[@"requested_label"] : nil;
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    if (keys(body,@[@"calendar_date_receipt",@"work_exclusion"])) {
        [self reviewCalendarDateExclusion:body reply:replyHandler];return;
    }
    if (keys(body, @[@"workspace_action", @"workspace_account", @"workspace_generation"]) &&
        [body[@"workspace_action"] isEqual:@"cancel-label-review"]) {
        if ([self.workspaceAction isEqual:@"preview-inbox-label"] && self.canvasConnectReply &&
            canvasGeneration(body[@"workspace_generation"]) &&
            [self.workspaceExpectedAccount isEqual:body[@"workspace_account"]] &&
            [self.workspaceExpectedGeneration isEqual:body[@"workspace_generation"]]) {
            if (self.gmailLabelReview) [self cancelGmailLabelReview];
            else [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];
        }
        replyHandler(NSNull.null,nil);
        return;
    }
    BOOL workspaceLabel = [body[@"workspace_action"] isEqual:@"preview-inbox-label"] &&
        (keys(body, @[@"workspace_action", @"workspace_account", @"workspace_generation"]) ||
         (keys(body, @[@"workspace_action", @"workspace_account", @"workspace_generation", @"requested_label"]) &&
          canvasDraftText(body[@"requested_label"],120,NO)));
    BOOL workspaceDay = keys(body, @[@"workspace_action", @"workspace_account", @"workspace_generation", @"day"]) &&
        [@[@"read-calendar-day", @"read-calendar-day-for-plan"] containsObject:body[@"workspace_action"]] &&
        canvasPattern(body[@"day"], @"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z", 10);
    BOOL workspaceBound = (workspaceDay || workspaceLabel ||
        (keys(body, @[@"workspace_action", @"workspace_account", @"workspace_generation"]) &&
         [@[@"preview-inbox", @"preview-inbox-thread", @"preview-sent-thread", @"read-calendar", @"read-calendar-for-plan", @"disconnect"] containsObject:body[@"workspace_action"]])) &&
        canvasGeneration(body[@"workspace_generation"]) &&
        canvasPattern(body[@"workspace_account"], @"\\A[!-~]+@[!-~]+\\z", 254);
    if (workspaceBound || (keys(body, @[@"workspace_action"]) &&
        [@[@"status", @"connect", @"disconnect", @"cancel-sign-in"] containsObject:body[@"workspace_action"]])) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {replyHandler(nil,@"Google Workspace is unavailable");return;}
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasConnectReply = pending;
        self.workspaceAction = body[@"workspace_action"];
        self.workspaceExpectedAccount = body[@"workspace_account"];
        self.workspaceExpectedGeneration = body[@"workspace_generation"];
        self.workspaceCalendarDay = workspaceDay ? body[@"day"] : nil;
        if (workspaceLabel) self.gmailRequestedLabel = body[@"requested_label"];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL calendarOrigin=canvasPattern(body[@"messages_calendar_token"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL calendarDay=(keys(body,@[@"calendar_action",@"day"]) ||
        (calendarOrigin && keys(body,@[@"calendar_action",@"day",@"messages_calendar_token"]))) &&
        [body[@"calendar_action"] isEqual:@"read-day"] &&
        canvasPattern(body[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10);
    NSString *calendarAction = body[@"calendar_action"];
    BOOL calendarWorkspace = boolean(body[@"calendar_change_workspace"]) && [body[@"calendar_change_workspace"] boolValue];
    BOOL namedChangeZone = [@[@"change-begin",@"change-restore",@"change-delete-retained"] containsObject:calendarAction ?: @""] &&
        canvasPattern(body[@"day_zone"],@"\\A[A-Za-z0-9_+/-]{1,80}\\z",80);
    NSMutableArray *dayFields = [@[@"calendar_action",@"day"] mutableCopy];
    if (calendarWorkspace) [dayFields addObject:@"calendar_change_workspace"];
    if (namedChangeZone) [dayFields addObject:@"day_zone"];
    BOOL calendarChangeStart = keys(body,dayFields) &&
        googleCalendarChangeUsesDay(calendarAction) &&
        canvasPattern(body[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10);
    BOOL calendarChangeControl = (keys(body,@[@"calendar_action"]) ||
        (calendarWorkspace && keys(body,@[@"calendar_action",@"calendar_change_workspace"]))) &&
        ((googleCalendarChangeAction(calendarAction) && !googleCalendarChangeUsesDay(calendarAction)) ||
         (googleCalendarAvailabilityAction(calendarAction) && ![calendarAction isEqual:@"availability-fit"]));
    BOOL calendarFit = [calendarAction isEqual:@"availability-fit"] &&
        (keys(body,@[@"calendar_action",@"calendar_plan"]) ||
         (calendarWorkspace && keys(body,@[@"calendar_action",@"calendar_change_workspace",@"calendar_plan"]))) &&
        calendarAvailabilityPlan(body[@"calendar_plan"]);
    BOOL calendarRolling=calendarOrigin && keys(body,@[@"calendar_action",@"messages_calendar_token"]) &&
        [body[@"calendar_action"] isEqual:@"read"];
    if (calendarDay || calendarRolling || calendarFit || calendarChangeStart || calendarChangeControl || (keys(body, @[@"calendar_action"]) &&
        [@[@"connect", @"status", @"disconnect", @"cancel-sign-in", @"read"] containsObject:body[@"calendar_action"]])) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {replyHandler(nil,@"Google Calendar is unavailable");return;}
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasConnectReply = pending;
        self.calendarDateReview = nil;
        self.googleCalendarAction = calendarAction;
        self.googleCalendarChangeWorkspace = calendarWorkspace && (calendarFit || calendarChangeStart || calendarChangeControl);
        self.googleCalendarAvailabilityPlan = calendarFit ? body[@"calendar_plan"] : nil;
        self.googleCalendarChangeZone = calendarChangeStart && namedChangeZone ? body[@"day_zone"] : nil;
        self.googleCalendarDay = (calendarDay || calendarChangeStart) ? body[@"day"] : nil;
        self.messagesCalendarToken = calendarOrigin ? body[@"messages_calendar_token"] : nil;
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    id smsOrigin = body[@"sms_origin"];
    BOOL validSMSOrigin = keys(smsOrigin,@[@"inbound",@"body"]) &&
        canvasPattern(smsOrigin[@"inbound"],@"\\A[A-Za-z0-9_-]{1,128}\\z",128) &&
        [smsOrigin[@"body"] isKindOfClass:NSString.class] &&
        [smsOrigin[@"body"] lengthOfBytesUsingEncoding:NSUTF8StringEncoding] > 0 &&
        [smsOrigin[@"body"] lengthOfBytesUsingEncoding:NSUTF8StringEncoding] <= 1024;
    id messagesOrigin = body[@"messages_origin"];
    BOOL validMessagesOrigin = !smsOrigin &&
        canvasPattern(messagesOrigin, @"\\A[a-f0-9]{32}\\z", 32);
    NSString *originKey = validMessagesOrigin ? @"messages_origin" :
        validSMSOrigin && !messagesOrigin ? @"sms_origin" : nil;
    if ((keys(body, @[@"gmail_action"]) ||
         (originKey && keys(body, @[@"gmail_action",originKey]) &&
          [body[@"gmail_action"] isEqual:@"connect"])) &&
        [@[@"connect", @"status", @"followup-sender-status", @"disconnect", @"cancel-sign-in", @"save", @"saved", @"activity"] containsObject:body[@"gmail_action"]]) {
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {replyHandler(nil,@"Gmail connection unavailable");return;}
        PageReply *pending = [PageReply new];
        pending.reply = ^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasConnectReply = pending;
        self.gmailAction = body[@"gmail_action"];
        self.gmailConnectProfessorOrigin = canvasProfessorOrigin(body);
        if ([@[@"save", @"saved"] containsObject:self.gmailAction]) {
#ifdef CANVAS_SIGNED_STORAGE
            if (!self.canvasStorageOwner || !self.canvasStorageChannel) {
                [self canvasSettled:@"Saving Gmail sign-ins is unavailable in this release."];return;
            }
#else
            [self canvasSettled:@"Saving Gmail sign-ins is unavailable in this release."];return;
#endif
        }
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL draftStatus = keys(body, @[@"canvas_action",@"draft_ticket"]) &&
        [body[@"canvas_action"] isEqual:@"status"] && canvasPattern(body[@"draft_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    if (draftStatus || (keys(body, @[@"canvas_action"]) && [body[@"canvas_action"] isEqual:@"status"])) {
        if (draftStatus && ![body[@"draft_ticket"] isEqual:self.canvasDraftEvidence[@"ticket"]]) {
            replyHandler(@{@"profile":@"canvas-draft-status-v1",@"message":@"The draft review is no longer available.",@"draft_current":@NO},nil);
            return;
        }
        if (self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {replyHandler(nil,@"Canvas status unavailable");return;}
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null, nil);};
        self.canvasConnectReply=pending;
        self.canvasStatusOnly=YES;
        self.canvasStatusDraftTicket=draftStatus ? body[@"draft_ticket"] : nil;
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL canvasSignInReview = keys(body, @[@"canvas_sign_in_origin"]) &&
        canvasInstitutionOrigin(body[@"canvas_sign_in_origin"]);
    if (canvasSignInReview || (keys(body,@[@"connect"]) && boolean(body[@"connect"]) && [body[@"connect"] boolValue])) {
        if(self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
           self.window.attachedSheet){replyHandler(nil,@"Canvas connection unavailable");return;}
        if(@available(macOS 14.4,*)){
            PageReply *pending=[PageReply new];
            pending.reply=^(id result){replyHandler(result?:NSNull.null,nil);};
            self.canvasConnectReply=pending;
            self.canvasSignInOrigin=canvasSignInReview ? body[@"canvas_sign_in_origin"] : nil;
            [self sendCanvas:@"context" fields:@{}];
        }else replyHandler(nil,@"Canvas sign-in requires macOS 14.4 or later");
        return;
    }
    BOOL savedLookup=keys(body,@[@"canvas_action",@"course_id",@"assignment_id"]) &&
        canvasID(body[@"course_id"]) && canvasID(body[@"assignment_id"]);
    BOOL savedList=[body[@"canvas_action"] isEqual:@"saved-assignments"] &&
        (keys(body,@[@"canvas_action"]) || savedLookup);
    BOOL savedNext=keys(body,@[@"saved_next_ticket"]) &&
        canvasPattern(body[@"saved_next_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL savedPlan=keys(body,@[@"saved_assignment_ticket",@"saved_action",@"earliest",@"deadline",@"minutes",
                               @"applicability",@"signup"]) &&
        [body[@"saved_action"] isEqual:@"plan"] &&
        [@[@"applicable",@"unknown",@"contingent"] containsObject:body[@"applicability"]] &&
        [@[@"not-required",@"pending",@"unknown"] containsObject:body[@"signup"]] &&
        canvasLocalWindow(body[@"earliest"],body[@"deadline"],0) &&
        integer(body[@"minutes"]) && [body[@"minutes"] compare:@5]!=NSOrderedAscending &&
        [body[@"minutes"] compare:@720]!=NSOrderedDescending;
    BOOL savedRemove=keys(body,@[@"saved_assignment_ticket",@"saved_action"]) &&
        [@[@"withdraw",@"forget"] containsObject:body[@"saved_action"]];
    BOOL savedProposal=keys(body,@[@"saved_assignment_ticket",@"saved_action",@"start",@"end"]) &&
        [body[@"saved_action"] isEqual:@"propose"] && canvasLocalWindow(body[@"start"],body[@"end"],48*3600);
    BOOL savedWorkWindow=keys(body,@[@"saved_assignment_ticket",@"saved_action",@"work_exclusion",@"window_ticket"]) &&
        canvasPattern(body[@"window_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL reviewedCalendarWindow=keys(body,@[@"saved_assignment_ticket",@"saved_action",@"work_exclusion",@"calendar_receipt"]) &&
        canvasPattern(body[@"calendar_receipt"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL dayWithExclusion=(keys(body,@[@"saved_assignment_ticket",@"saved_action",@"work_exclusion"]) ||
        savedWorkWindow || reviewedCalendarWindow) &&
        keys(body[@"work_exclusion"],@[@"start",@"end"]) &&
        canvasLocalWindow(body[@"work_exclusion"][@"start"],body[@"work_exclusion"][@"end"],24*3600);
    BOOL savedDay=(keys(body,@[@"saved_assignment_ticket",@"saved_action"]) || dayWithExclusion) &&
        [body[@"saved_action"] isEqual:@"day"];
    BOOL savedReminder=(keys(body,@[@"saved_assignment_ticket",@"saved_action"]) &&
        [@[@"reminder-read",@"reminder-remove"] containsObject:body[@"saved_action"]]) ||
        (keys(body,@[@"saved_assignment_ticket",@"saved_action",@"day",@"zone"]) &&
         [body[@"saved_action"] isEqual:@"reminder-save"] &&
         canvasPattern(body[@"day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10) &&
         canvasPattern(body[@"zone"],@"\\A[A-Za-z0-9_+/-]{1,80}\\z",80));
    if (savedList || savedNext || savedPlan || savedRemove || savedProposal || savedDay || savedReminder) {
        BOOL target=canvasPattern(body[@"saved_assignment_ticket"],@"\\A[a-f0-9]{32}\\z",32) &&
            self.canvasLocalAssignments[@"rows"][body[@"saved_assignment_ticket"]]!=nil;
        BOOL next=savedNext && [self.canvasLocalAssignments[@"next_ticket"] isEqual:body[@"saved_next_ticket"]];
        if ((!savedList && !target && !next) || self.canvasRequest || self.canvasSession || self.canvasPageReply ||
            self.canvasConnectReply || self.window.attachedSheet) {
            replyHandler(nil,@"Saved Canvas assignment review unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasPageReply=pending;self.canvasAssignment=[body copy];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL reuseWorkFit=keys(body,@[@"assignment_work_fit_reuse_ticket",@"deadline"]) &&
        canvasPattern(body[@"assignment_work_fit_reuse_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    if (reuseWorkFit) {
        NSDictionary *reuse=self.canvasWorkFitReuse;
        NSTimeInterval elapsed=NSProcessInfo.processInfo.systemUptime-[reuse[@"observed"] doubleValue];
        NSDate *deadline=canvasLocalMinuteDate(body[@"deadline"]);
        if (![reuse[@"ticket"] isEqual:body[@"assignment_work_fit_reuse_ticket"]] ||
            ![reuse[@"deadline"] isEqual:body[@"deadline"]] || !deadline || [deadline timeIntervalSinceNow]<=0 ||
            elapsed<0 || elapsed>120 || self.canvasRequest || self.canvasSession || self.canvasPageReply ||
            self.canvasConnectReply || self.window.attachedSheet) {
            replyHandler(nil,@"Reviewed Calendar window unavailable");return;
        }
        self.canvasWorkFitReuse=nil;
        self.canvasWorkFitReceipt=reuse[@"assignment"];
        self.canvasWorkFitCalendarView=reuse[@"calendar"];
        self.canvasWorkFitCalendarObserved=[reuse[@"observed"] doubleValue];
        self.googleCalendarGeneration=reuse[@"calendar_generation"];
        self.googleCalendarEmail=reuse[@"calendar_email"];
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasPageReply=pending;
        self.canvasAssignment=@{@"assignment_work_fit_ticket":self.canvasWorkFitReceipt[@"ticket"],@"deadline":body[@"deadline"]};
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL workFit = keys(body,@[@"assignment_work_fit_ticket",@"deadline"]) &&
        canvasPattern(body[@"assignment_work_fit_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    if (workFit) {
        NSDate *deadline=canvasLocalMinuteDate(body[@"deadline"]);
        NSTimeInterval horizon=[deadline timeIntervalSinceNow];
        if (!deadline || horizon<=0 || horizon>86400) {
            replyHandler(nil,@"Choose a deadline within the next 24 hours.");return;
        }
    }
    if (workFit) {
        NSDictionary *receipt=self.canvasWorkFitReceipt;
        NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[receipt[@"observed"] doubleValue];
        if (![receipt[@"ticket"] isEqual:body[@"assignment_work_fit_ticket"]] || age<0 || age>300 ||
            self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {
            replyHandler(nil,@"Canvas assignment work window unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result?:NSNull.null,nil);};
        self.canvasPageReply=pending;self.canvasAssignment=[body copy];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL navigateAssignment=keys(body,@[@"assignment_navigation_ticket"]) &&
        canvasPattern(body[@"assignment_navigation_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    if (navigateAssignment) {
        NSDictionary *receipt=self.canvasAssignmentNavigationReceipt;
        if (![receipt[@"ticket"] isEqual:body[@"assignment_navigation_ticket"]] ||
            !canvasCurrentAssignmentProfessorReview(receipt[@"observed"]) ||
            self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {
            replyHandler(nil,@"Canvas assignment navigation unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasPageReply=pending;
        self.canvasAssignment=[body copy];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL navigateCourse=keys(body,@[@"course_navigation_ticket",@"course_id"]) &&
        canvasPattern(body[@"course_navigation_ticket"],@"\\A[a-f0-9]{32}\\z",32) && canvasID(body[@"course_id"]);
    if (navigateCourse) {
        NSDictionary *choice=self.canvasDiscoveryChoice;
        if (![choice[@"navigation_ticket"] isEqual:body[@"course_navigation_ticket"]] ||
            ![choice[@"courses"] containsObject:body[@"course_id"]] ||
            !canvasCurrentAssignmentProfessorReview(choice[@"course_observed"]) ||
            self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply ||
            self.window.attachedSheet) {
            replyHandler(nil,@"Canvas course navigation unavailable");return;
        }
        PageReply *pending=[PageReply new];
        pending.reply=^(id result){replyHandler(result ?: NSNull.null,nil);};
        self.canvasPageReply=pending;
        self.canvasAssignment=[body copy];
        [self sendCanvas:@"context" fields:@{}];
        return;
    }
    BOOL planPreview = keys(body, @[@"assignment_plan_ticket"]) &&
        canvasPattern(body[@"assignment_plan_ticket"], @"\\A[a-f0-9]{32}\\z", 32);
    if (planPreview && ![self.canvasPlanningReceipt[@"ticket"] isEqual:body[@"assignment_plan_ticket"]]) {
        replyHandler(nil,@"Canvas planning preview unavailable");return;
    }
    BOOL retain=keys(body,@[@"assignment_save_ticket"]) &&
        canvasPattern(body[@"assignment_save_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    if(retain && ![self.canvasRetentionOffer[@"ticket"] isEqual:body[@"assignment_save_ticket"]]){
        replyHandler(nil,@"Canvas assignment save unavailable");return;
    }
    NSArray *draftFields=@[@"draft_ticket",@"teacher_index",@"message_subject",@"message_body"];
    NSArray *localDraftFields = [draftFields arrayByAddingObject:@"draft_local_only"];
    BOOL localDraft = boolean(body[@"draft_local_only"]) && [body[@"draft_local_only"] boolValue] &&
        (keys(body,localDraftFields) || (originKey && keys(body,[localDraftFields arrayByAddingObject:originKey])));
    BOOL boundDraft = originKey && keys(body,[draftFields arrayByAddingObject:originKey]);
    NSArray *outcomeFields = [draftFields arrayByAddingObject:@"draft_outcome_only"];
    BOOL outcomeDraft = boolean(body[@"draft_outcome_only"]) && [body[@"draft_outcome_only"] boolValue] &&
        (keys(body,outcomeFields) || (originKey && keys(body,[outcomeFields arrayByAddingObject:originKey])));
    id draftIndex = (localDraft || outcomeDraft || boundDraft || keys(body,draftFields)) ? body[@"teacher_index"] : nil;
    BOOL draft = integer(draftIndex) && [draftIndex compare:@0] != NSOrderedAscending &&
        [draftIndex compare:@15] != NSOrderedDescending &&
        canvasDraftText(body[@"message_subject"], 120, NO) && canvasDraftText(body[@"message_body"], 512, YES) &&
        canvasPattern(body[@"draft_ticket"], @"\\A[a-f0-9]{32}\\z", 32);
    BOOL fileMetadata = keys(body,@[@"file_ticket",@"file_id"]) &&
        canvasPattern(body[@"file_ticket"],@"\\A[a-f0-9]{32}\\z",32) && canvasID(body[@"file_id"]);
    id calendarIndex = keys(body,@[@"draft_ticket",@"calendar_day",@"teacher_index"]) ? body[@"teacher_index"] : nil;
    BOOL calendar = integer(calendarIndex) && [calendarIndex compare:@0] != NSOrderedAscending &&
        [calendarIndex compare:@15] != NSOrderedDescending &&
        canvasPattern(body[@"draft_ticket"],@"\\A[a-f0-9]{32}\\z",32) &&
        canvasPattern(body[@"calendar_day"],@"\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z",10);
    BOOL refreshProfessor = keys(body, @[@"refresh_professor_ticket"]) &&
        canvasPattern(body[@"refresh_professor_ticket"], @"\\A[a-f0-9]{32}\\z", 32);
    BOOL courseDiscovery = canvasClue(body[@"course_clue"]) &&
        (keys(body, @[@"course_clue"]) || (originKey && keys(body, @[@"course_clue",originKey])));
    BOOL assignmentProfessor = keys(body, @[@"assignment_professor_ticket"]) &&
        canvasPattern(body[@"assignment_professor_ticket"], @"\\A[a-f0-9]{32}\\z", 32);
    BOOL assignmentQuestion = canvasPattern(body[@"assignment_professor_ticket"], @"\\A[a-f0-9]{32}\\z", 32) &&
        ((keys(body, @[@"assignment_professor_ticket", @"question_number"]) &&
          canvasPattern(body[@"question_number"], @"\\A[1-9][0-9]{0,2}\\z", 3)) ||
         (keys(body, @[@"assignment_professor_ticket", @"source_lines"]) &&
          canvasFocusedSourceLines(body[@"source_lines"])));
    NSArray *syllabusFields = @[@"syllabus_course_id"];
    NSArray *instructorFields = [syllabusFields arrayByAddingObject:@"instructor_only"];
    BOOL instructorOnly = (keys(body,instructorFields) ||
        (originKey && keys(body,[instructorFields arrayByAddingObject:originKey]))) &&
        boolean(body[@"instructor_only"]) && [body[@"instructor_only"] boolValue];
    BOOL syllabusDiscovery = (instructorOnly || keys(body,syllabusFields) ||
        (originKey && keys(body,[syllabusFields arrayByAddingObject:originKey]))) &&
        canvasID(body[@"syllabus_course_id"]);
    BOOL filteredAssignments = keys(body,@[@"assignment_course_id",@"assignment_search"]) &&
        canvasAssignmentSearch(body[@"assignment_search"]);
    BOOL agendaAssignments = keys(body,@[@"assignment_course_id",@"deadline_window"]) && canvasAgendaWindow(body[@"deadline_window"]);
    BOOL listAssignments = (keys(body, @[@"assignment_course_id"]) || filteredAssignments || agendaAssignments) &&
        canvasID(body[@"assignment_course_id"]);
    BOOL agendaFromList = keys(body,@[@"assignment_list_ticket",@"deadline_window"]) &&
        canvasPattern(body[@"assignment_list_ticket"],@"\\A[a-f0-9]{32}\\z",32) && canvasAgendaWindow(body[@"deadline_window"]);
    BOOL agendaBriefing = keys(body,@[@"assignment_list_ticket",@"agenda_action"]) &&
        [body[@"agenda_action"] isEqual:@"briefing"] &&
        canvasPattern(body[@"assignment_list_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL nextAssignments = keys(body,@[@"assignment_list_ticket"]) &&
        canvasPattern(body[@"assignment_list_ticket"],@"\\A[a-f0-9]{32}\\z",32);
    BOOL discoveredPlanning = keys(body,@[@"assignment_list_ticket",@"assignment_id",@"planning_preview"]) &&
        boolean(body[@"planning_preview"]) && [body[@"planning_preview"] boolValue];
    BOOL discoveredAssignment = (discoveredPlanning || keys(body,@[@"assignment_list_ticket",@"assignment_id"])) &&
        canvasPattern(body[@"assignment_list_ticket"],@"\\A[a-f0-9]{32}\\z",32) && canvasID(body[@"assignment_id"]);
    BOOL localModel=keys(body,@[@"course_id",@"assignment_id",@"explain"]) &&
        boolean(body[@"explain"]) && [body[@"explain"] boolValue];
    BOOL planningMetadata=keys(body,@[@"course_id",@"assignment_id",@"planning_preview"]) &&
        boolean(body[@"planning_preview"]) && [body[@"planning_preview"] boolValue];
    BOOL assignment = (localModel || planningMetadata || keys(body,@[@"course_id",@"assignment_id"])) &&
        canvasID(body[@"course_id"]) && canvasID(body[@"assignment_id"]);
    if((!assignment && !courseDiscovery && !syllabusDiscovery && !refreshProfessor && !listAssignments && !nextAssignments && !agendaFromList && !agendaBriefing && !discoveredAssignment && !assignmentProfessor && !assignmentQuestion && !draft && !calendar && !fileMetadata && !planPreview && !retain) || self.canvasRequest || self.canvasSession ||
       self.canvasPageReply || self.canvasConnectReply || self.window.attachedSheet){
        replyHandler(nil,@"Canvas request unavailable");return;
    }
    if ((draft || calendar) && ![self.canvasDraftEvidence[@"ticket"] isEqual:body[@"draft_ticket"]]) {
        replyHandler(nil, @"Find the Canvas instructor again before continuing.");return;
    }
    if (fileMetadata && (![self.canvasFileEvidence[@"ticket"] isEqual:body[@"file_ticket"]] ||
                         ![self.canvasFileEvidence[@"files"] containsObject:body[@"file_id"]])) {
        replyHandler(nil, @"Review the syllabus again before reading file details.");return;
    }
    if (agendaBriefing && (![self.canvasDiscoveryChoice[@"ticket"] isEqual:body[@"assignment_list_ticket"]] ||
        !self.canvasDiscoveryChoice[@"deadline_window"] ||
        !canvasCurrentAssignmentProfessorReview(self.canvasDiscoveryChoice[@"observed"]))) {
        replyHandler(nil,@"Canvas deadline review unavailable");return;
    }
    if (discoveredAssignment || nextAssignments || agendaFromList) {
        NSDictionary *choice=self.canvasDiscoveryChoice;
        if (![choice[@"ticket"] isEqual:body[@"assignment_list_ticket"]] ||
            (nextAssignments ? !choice[@"assignment_continuation"] : agendaFromList ? choice[@"deadline_window"] != nil :
                ![choice[@"assignments"] containsObject:body[@"assignment_id"]]) ||
            !canvasCurrentAssignmentProfessorReview(choice[@"observed"])) {
            replyHandler(nil,@"The assignment list is no longer available.");return;
        }
        self.canvasDiscoveryChoice=nil;
        if (agendaFromList) {
            NSString *course = choice[@"course_id"];
            self.canvasDiscoveryChoice = @{@"binding":choice[@"binding"], @"courses":@[course],
                                           @"course_observed":choice[@"observed"]};
            body = @{@"assignment_course_id":course, @"deadline_window":body[@"deadline_window"]};
        } else if (nextAssignments) {
            self.canvasDiscoveryChoice = choice;
            NSMutableDictionary *next = [@{@"assignment_course_id":choice[@"course_id"], @"next_page":@YES} mutableCopy];
            if (choice[@"assignment_search"]) next[@"assignment_search"] = choice[@"assignment_search"];
            if (choice[@"deadline_window"]) next[@"deadline_window"] = choice[@"deadline_window"];
            body = next;
        } else {
            NSMutableDictionary *selected = [@{@"course_id":choice[@"course_id"],
                @"assignment_id":body[@"assignment_id"], @"question_binding":choice[@"binding"],
                @"observed":choice[@"observed"]} mutableCopy];
            if (discoveredPlanning) selected[@"planning_preview"] = @YES;
            body = selected;
        }
    }
    if (refreshProfessor) {
        NSDictionary *evidence = self.canvasDraftEvidence;
        NSString *course = evidence[@"course"];
        if (![body[@"refresh_professor_ticket"] isEqual:evidence[@"ticket"]] ||
            !canvasID(course) || !evidence[@"binding"]) {
            replyHandler(nil, @"The instructor review is no longer available.");return;
        }
        NSMutableDictionary *choice = [@{@"binding":evidence[@"binding"], @"courses":@[course]} mutableCopy];
        NSMutableDictionary *request = [@{@"syllabus_course_id":course, @"refresh_instructor":@YES} mutableCopy];
        NSDictionary *reviewOrigin = canvasProfessorOrigin(evidence);
        [choice addEntriesFromDictionary:reviewOrigin];
        [request addEntriesFromDictionary:reviewOrigin];
        self.canvasDiscoveryChoice = [choice copy];
        body = request;
    }
    NSDictionary *professorReceipt = self.canvasAssignmentProfessorReceipt;
    if (assignmentProfessor || assignmentQuestion) {
        if (![professorReceipt[@"ticket"] isEqual:body[@"assignment_professor_ticket"]] ||
            !canvasCurrentAssignmentProfessorReview(professorReceipt[@"observed"])) {
            replyHandler(nil,@"The assignment review is no longer available.");return;
        }
        NSString *course = professorReceipt[@"course_id"];
        if (assignmentQuestion) {
            NSString *key=body[@"question_number"] ? @"question_number" : @"source_lines";
            body = @{@"course_id":course, @"assignment_id":professorReceipt[@"assignment_id"],
                key:body[key], @"explain":@YES, @"expected_resource_sha256":professorReceipt[@"resource_sha256"],
                @"question_binding":professorReceipt[@"binding"], @"observed":professorReceipt[@"observed"]};
        } else {
            self.canvasDiscoveryChoice = @{@"binding":professorReceipt[@"binding"], @"courses":@[course],
                @"observed":professorReceipt[@"observed"]};
            body = @{@"syllabus_course_id":course};
        }
    }
    self.canvasAssignmentProfessorReceipt = nil;
    self.canvasAssignmentNavigationReceipt = nil;
    self.canvasWorkFitReceipt = nil;
    self.canvasWorkFitReuse = nil;
    PageReply *pending=[PageReply new];
    pending.reply=^(id result){replyHandler(result?:NSNull.null,nil);};
    self.canvasPageReply=pending;
    self.canvasLocalAssignments=nil;
    if (!planPreview && !retain) {
        self.canvasPlanningReceipt=nil;
        self.canvasRetentionOffer=nil;
    }
    if (!draft && !calendar && !fileMetadata) self.canvasDraftEvidence = nil;
    if (fileMetadata) self.canvasDraftEvidence=canvasDraftWithoutPDF(self.canvasDraftEvidence);
    if (!fileMetadata && !calendar) self.canvasFileEvidence = nil;
    self.canvasAssignment=[body copy];
    [self sendCanvas:@"context" fields:@{}];
}
- (void)settleSyllabusFile:(NSDictionary *)result {
    PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
    NSDictionary *binding=self.canvasDiscoveryPending;
    NSDictionary *draft=self.canvasDraftEvidence;
    if (!binding || ![binding isEqual:draft[@"binding"]] ||
        ![self.canvasFileEvidence[@"course"] isEqual:draft[@"course"]]) draft=nil;
    draft=canvasDraftJoiningPDF(draft,binding,result);
    [self canvasSettled:[result[@"profile"] isEqual:@"canvas-pdf-contact-candidates-v1"] ? @"Syllabus PDF reviewed." :
        result ? @"File details ready." : @"No syllabus file content was admitted."];
    self.canvasDraftEvidence=draft;
    if(draft[@"pdf_support"]) {
        NSMutableDictionary *view=[result mutableCopy];
        view[@"roster_matches"]=draft[@"pdf_support"][@"matches"];
        result=[view copy];
    }
    [pending resolve:result];
}
#ifdef CANVAS_REVIEWED_PDF
- (BOOL)canReviewSyllabusPDF {
    return self.canvasPDFPackage && self.canvasPDFMailbox && self.canvasPDFEpoch &&
        [self.canvasPublisher[@"scopes"] containsObject:@"url:GET|/courses/:course_id/files/:file_id/download"];
}
- (void)confirmSyllabusPDF:(NSDictionary *)metadata {
    NSDictionary *source=self.canvasDiscoveryPending;
    NSString *epoch=self.canvasPDFEpoch;
    PageReply *pending=self.canvasPageReply;
    if(![self canReviewSyllabusPDF] || !source || !pending || !self.window || self.window.attachedSheet ||
       ![metadata[@"access"] isEqual:@"reported-available"] || ![metadata[@"declared_mime"] isEqual:@"application/pdf"] ||
       [metadata[@"declared_size"] compare:@5]==NSOrderedAscending ||
       [metadata[@"declared_size"] compare:@1048576]==NSOrderedDescending) {
        [self settleSyllabusFile:metadata];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Read and examine this syllabus PDF locally?";
    alert.informativeText=[NSString stringWithFormat:@"%@ · Canvas user %@\nCourse %@ · File %@\n%@ · %@ bytes declared\nRead only this file for instructor contact candidates in this chat. No recipient is selected and no email is sent.",
        source[@"origin"],source[@"user"],metadata[@"course_id"],metadata[@"file_id"],metadata[@"display_name"],metadata[@"declared_size"]];
    [alert addButtonWithTitle:@"Read PDF locally"];[alert addButtonWithTitle:@"Keep file details only"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if(!owner || owner.canvasSheet!=alert.window || owner.canvasPageReply!=pending)return;
        owner.canvasSheet=nil;
        if(response!=NSAlertFirstButtonReturn || owner.canvasDiscoveryPending!=source ||
           ![owner.canvasPDFEpoch isEqual:epoch] || ![owner canReviewSyllabusPDF] ||
           ![owner.canvasGeneration isEqual:source[@"generation"]] || ![owner.canvasOwner isEqual:source[@"owner"]] ||
           owner.canvasPDFSequence>=LLONG_MAX || owner.failed || owner.quitting || !owner.runtimeURL){
            [owner settleSyllabusFile:metadata];return;
        }
        int mailbox=fcntl(owner.canvasPDFMailbox.fileDescriptor,F_DUPFD_CLOEXEC,3);
        if(mailbox<3){[owner settleSyllabusFile:metadata];return;}
        NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        NSDictionary *fields=@{@"ticket":ticket,@"sequence":@(++owner.canvasPDFSequence),@"course_id":metadata[@"course_id"],
            @"file_id":metadata[@"file_id"],@"metadata_sha256":metadata[@"source_sha256"],@"user_id":source[@"user"],
            @"connection_id":source[@"connection"],@"generation":source[@"generation"],@"confirm_file_bytes":@YES};
        NSMutableDictionary *approval=[fields mutableCopy];[approval removeObjectForKey:@"confirm_file_bytes"];
        [approval addEntriesFromDictionary:@{@"profile":@"canvas-native-pdf-lease-v1",@"epoch":epoch,@"origin":source[@"origin"],
            @"purpose":@"local-syllabus-pdf-text"}];
        CanvasPDFReviewJob *job=[CanvasPDFReviewJob new];job.binding=[approval copy];job.current=YES;
        ImperiumPDFTextPackage *package=owner.canvasPDFPackage;
        owner.canvasPDFJob=job;owner.canvasPDFMetadata=metadata;owner.canvasTutorTicket=ticket;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
            @autoreleasepool {
                ImperiumPDFRunReviewedTransfer(mailbox,job.binding,^BOOL(NSDictionary *binding,NSString *digest){
                    if(!job.current || ![binding isEqual:job.binding])return NO;
                    if(digest) {
                        @synchronized(job) {
                            if(job.contentDigest && ![job.contentDigest isEqual:digest])return NO;
                            job.contentDigest=digest;
                        }
                    }
                    return job.current;
                },package,10);
                close(mailbox);
            }
        });
        [owner sendCanvas:@"read-syllabus-pdf" fields:fields];
    }];
}
#endif
- (void)confirmSyllabusFile:(NSDictionary *)status {
    NSDictionary *evidence = self.canvasFileEvidence;
    NSDictionary *binding = @{@"owner":self.canvasOwner, @"generation":self.canvasGeneration,
        @"connection":status[@"connection_id"], @"origin":status[@"origin"], @"user":status[@"user_id"]};
    NSString *file = self.canvasAssignment[@"file_id"];
    if (![status[@"phase"] isEqual:@"connected"] || !self.window || self.window.attachedSheet ||
        !canvasFileSelection(evidence, binding, self.canvasAssignment[@"file_ticket"], file) ||
        ![status[@"requested_scopes"] containsObject:@"url:GET|/api/v1/courses/:course_id/files/:id"]) {
        [self canvasSettled:@"Review the syllabus again before reading file details."];return;
    }
    self.canvasDiscoveryPending = binding;
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Read this syllabus file's details?";
    NSString *contents=@"Reading file contents is not available in this build.";
#ifdef CANVAS_REVIEWED_PDF
    if([self canReviewSyllabusPDF])contents=@"Reading the PDF itself requires a separate approval.";
#endif
    alert.informativeText = [NSString stringWithFormat:
        @"%@ · Canvas user %@\nCourse %@ · File %@\nRead its name, declared type and size, access flags and destination host for this chat. %@",
        status[@"origin"], status[@"user_id"], evidence[@"course"], file, contents];
    [alert addButtonWithTitle:@"Read file details"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        if (response != NSAlertFirstButtonReturn) { [owner settleSyllabusFile:nil]; return; }
        NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        owner.canvasTutorTicket = ticket;
        NSMutableDictionary *fields = [@{@"course_id":evidence[@"course"], @"file_id":file,
            @"generation":owner.canvasGeneration, @"ticket":ticket, @"connection_id":status[@"connection_id"],
            @"user_id":status[@"user_id"], @"confirm_file_metadata":@YES} mutableCopy];
        [fields addEntriesFromDictionary:canvasProfessorOrigin(evidence)];
        [owner sendCanvas:@"inspect-syllabus-file" fields:fields];
    }];
}

- (void)openCanvasCourseInChrome:(NSURL *)url completion:(void (^)(BOOL))completion {
    NSWorkspace *workspace=NSWorkspace.sharedWorkspace;
    NSURL *chrome=[workspace URLForApplicationWithBundleIdentifier:@"com.google.Chrome"];
    if (!chrome) { completion(NO);return; }
    NSWorkspaceOpenConfiguration *configuration=NSWorkspaceOpenConfiguration.configuration;
    configuration.activates=YES;
    [workspace openURLs:@[url] withApplicationAtURL:chrome configuration:configuration
        completionHandler:^(NSRunningApplication *app, NSError *error) {
            dispatch_async(dispatch_get_main_queue(), ^{ completion(error==nil && [app.bundleIdentifier isEqual:@"com.google.Chrome"]); });
        }];
}

- (void)confirmCanvasCourseNavigation:(NSDictionary *)status {
    BOOL forAssignment=self.canvasAssignment[@"assignment_navigation_ticket"]!=nil;
    NSDictionary *choice=forAssignment ? self.canvasAssignmentNavigationReceipt : self.canvasDiscoveryChoice;
    NSDictionary *binding=choice[@"binding"];
    NSString *course=forAssignment ? choice[@"course_id"] : self.canvasAssignment[@"course_id"];
    NSString *assignment=choice[@"assignment_id"], *origin=binding[@"origin"];
    BOOL selected=forAssignment ? canvasID(course) && canvasID(assignment) &&
        [choice[@"ticket"] isEqual:self.canvasAssignment[@"assignment_navigation_ticket"]] :
        [choice[@"courses"] containsObject:course] &&
        [choice[@"navigation_ticket"] isEqual:self.canvasAssignment[@"course_navigation_ticket"]];
    BOOL current=selected && [status[@"phase"] isEqual:@"connected"] &&
        canvasCurrentAssignmentProfessorReview(choice[forAssignment?@"observed":@"course_observed"]) &&
        [binding[@"owner"] isEqual:self.canvasOwner] && [origin isEqual:status[@"origin"]] &&
        [binding[@"generation"] isEqual:status[@"generation"]] && [binding[@"user"] isEqual:status[@"user_id"]] &&
        [binding[@"connection"] isEqual:status[@"connection_id"]];
    if (!current) {
        [self canvasSettled:forAssignment ? @"Canvas assignment or account changed. Review the assignment again." :
                                            @"Canvas course or account changed. Find the course again."];
        return;
    }
    NSString *target=forAssignment ? [NSString stringWithFormat:@"%@/courses/%@/assignments/%@",origin,course,assignment] :
                                     [NSString stringWithFormat:@"%@/courses/%@",origin,course];
    NSURL *url=[NSURL URLWithString:target];
    if (![url.scheme isEqual:@"https"] || ![url.absoluteString isEqual:target]) {
        [self canvasSettled:@"The Canvas destination is unavailable."];return;
    }
    if (self.canvasCourseNavigationApproved) {
        PageReply *pending=self.canvasPageReply;
        self.canvasDiscoveryChoice=nil;
        self.canvasAssignmentNavigationReceipt=nil;
        __weak Shell *weak=self;
        [self openCanvasCourseInChrome:url completion:^(BOOL requested) {
            Shell *owner=weak;
            if (!owner || owner.canvasPageReply!=pending) return;
            owner.canvasPageReply=nil;
            [owner canvasSettled:requested ? @"" : @"Chrome could not be asked to open this Canvas page."];
            NSMutableDictionary *receipt=[@{@"profile":forAssignment ? @"canvas-assignment-navigation-v1" : @"canvas-course-navigation-v1",
                @"origin":origin, @"course_id":course, @"url":target,
                @"status":requested ? @"launch-requested" : @"launch-unavailable"} mutableCopy];
            if (forAssignment) receipt[@"assignment_id"]=assignment;
            [pending resolve:receipt];
        }];
        return;
    }
    if (!self.window || self.window.attachedSheet) {
        [self canvasSettled:@"Canvas navigation is unavailable."];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=forAssignment ? @"Open this Canvas assignment in Chrome?" : @"Open this Canvas course in Chrome?";
    NSString *item=forAssignment ? [NSString stringWithFormat:@"Course %@ · Assignment %@",course,assignment] :
                                   [NSString stringWithFormat:@"Course %@",course];
    alert.informativeText=[NSString stringWithFormat:@"%@\nCanvas lookup used user %@ · %@. Chrome uses its own profile and sign-in.",
        target,status[@"user_id"],item];
    [alert addButtonWithTitle:@"Open in Chrome"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        if (response!=NSAlertFirstButtonReturn) { [owner canvasSettled:forAssignment ? @"Canvas assignment opening canceled." : @"Canvas course opening canceled."];return; }
        owner.canvasCourseNavigationApproved=YES;
        [owner sendCanvas:@"status" fields:@{}];
    }];
}

- (void)confirmCanvasDiscovery:(NSDictionary *)status {
    NSString *clue = self.canvasAssignment[@"course_clue"];
    BOOL listing=self.canvasAssignment[@"assignment_course_id"]!=nil;
    BOOL next = [self.canvasAssignment[@"next_page"] boolValue];
    NSString *search = self.canvasAssignment[@"assignment_search"];
    NSDictionary *agenda = self.canvasAssignment[@"deadline_window"];
    NSString *course = self.canvasAssignment[listing ? @"assignment_course_id" : @"syllabus_course_id"];
    NSString *scope = clue ? @"url:GET|/api/v1/courses" :
        listing ? @"url:GET|/api/v1/courses/:course_id/assignments" : @"url:GET|/api/v1/courses/:id";
    NSString *phase = status[@"phase"];
    BOOL professorSyllabus = course && !listing && ![self.canvasAssignment[@"instructor_only"] boolValue] &&
                              ![self.canvasAssignment[@"refresh_instructor"] boolValue];
    if ((clue || professorSyllabus) && canvasProfessorOrigin(self.canvasAssignment).count == 0 &&
        [@[@"disconnected", @"expired", @"declined", @"reconnect-required"] containsObject:phase ?: @""]) {
        PageReply *pending = self.canvasPageReply;
        self.canvasPageReply = nil;
        self.canvasDiscoveryChoice = nil;
        [self canvasSettled:clue ? @"Connect Canvas for this school before reading courses." :
                                  @"Connect Canvas for this school before reviewing the syllabus."];
        [pending resolve:@{@"status":clue ? @"canvas-course-connection-required" : @"canvas-syllabus-connection-required"}];
        return;
    }
    if (!self.window || self.window.attachedSheet || ![phase isEqual:@"connected"]) {
        [self canvasSettled:@"Canvas discovery is unavailable."];return;
    }
    if (![status[@"requested_scopes"] containsObject:scope]) {
        BOOL instructor = [self.canvasAssignment[@"instructor_only"] boolValue] ||
                          [self.canvasAssignment[@"refresh_instructor"] boolValue];
        PageReply *pending = (clue || instructor) ? self.canvasPageReply : nil;
        if (pending) self.canvasPageReply = nil;
        [self canvasSettled:clue ? @"This Canvas connection does not include permission to list courses." :
                                   @"The Canvas connection does not include the requested access."];
        [pending resolve:@{@"status":clue ? @"canvas-course-scope-missing" : @"canvas-instructor-scope-missing"}];
        return;
    }
    NSDictionary *binding = @{@"owner":self.canvasOwner, @"generation":self.canvasGeneration,
        @"connection":status[@"connection_id"], @"origin":status[@"origin"], @"user":status[@"user_id"]};
    NSDictionary *choice = self.canvasDiscoveryChoice;
    self.canvasDiscoveryChoice = nil;
    NSNumber *observed = choice[listing && !next ? @"course_observed" : @"observed"];
    NSDictionary *reviewOrigin = canvasProfessorOrigin(self.canvasAssignment);
    if (course && (![binding isEqual:choice[@"binding"]] ||
                   ![reviewOrigin isEqual:canvasProfessorOrigin(choice)] ||
                   !(next ? [choice[@"course_id"] isEqual:course] && choice[@"assignment_continuation"] :
                             [choice[@"courses"] containsObject:course]) ||
                   ((listing || observed) && !canvasCurrentAssignmentProfessorReview(observed)))) {
        [self canvasSettled:@"Find the course again before reviewing it."];return;
    }
    NSArray *scopes = status[@"requested_scopes"];
    BOOL canReadTeachers = course && !listing && [scopes containsObject:@"url:GET|/api/v1/courses/:course_id/enrollments"] &&
        [scopes containsObject:@"url:GET|/api/v1/courses/:course_id/users"];
    BOOL instructorOnly = [self.canvasAssignment[@"instructor_only"] boolValue];
    BOOL refreshInstructor = [self.canvasAssignment[@"refresh_instructor"] boolValue];
    if ((instructorOnly || refreshInstructor) && !canReadTeachers) {
        PageReply *pending = self.canvasPageReply;
        self.canvasPageReply = nil;
        [self canvasSettled:@"The Canvas connection does not include instructor records."];
        [pending resolve:@{@"status":@"canvas-instructor-scope-missing"}];
        return;
    }
    self.canvasDiscoveryPending = binding;
    NSAlert *alert = [NSAlert new];
    alert.messageText = clue ? @"Find matching Canvas courses?" :
        agenda ? (next ? @"Read the next Canvas deadline page?" : @"Review Canvas assignment deadlines?") :
        next ? @"List the next page of Canvas assignments?" :
        listing ? @"List assignments for this Canvas course?" : @"Find addresses in this Canvas syllabus?";
    NSString *target = clue ? [NSString stringWithFormat:@"Course code %@", clue] :
        [NSString stringWithFormat:@"Course %@", course];
    alert.informativeText = [NSString stringWithFormat:
        @"%@ · Canvas user %@\n%@\nRead once for this chat. The result is evidence for your review.",
        status[@"origin"], status[@"user_id"], target];
    if (agenda) {
        alert.informativeText = [alert.informativeText stringByAppendingFormat:
            @"\nShow titles and reported deadlines from one page. From %@ through the start of %@ in %@. Dates and time zone are used locally.",
            agenda[@"start_day"], agenda[@"end_day"], agenda[@"zone"]];
    } else if (listing) {
        alert.informativeText=[alert.informativeText stringByAppendingString:
            @" Show assignment titles and IDs from one page in this chat."];
        if (search) {
            alert.informativeText = [alert.informativeText stringByAppendingFormat:
                @"\nCanvas will receive this assignment title search: %@", search];
        }
    }
    if (instructorOnly) {
        alert.messageText=@"Review Canvas instructor names and sections?";
        alert.informativeText=[alert.informativeText stringByAppendingString:
            @" This reads the syllabus, teacher records, and your active sections for the selected course. The chat shows names and sections, without addresses or a draft."];}
    else if (refreshInstructor) {
        alert.messageText = @"Refresh Canvas instructor records?";
        alert.informativeText = [alert.informativeText stringByAppendingString:
            @" This reads the syllabus, teacher records, and your active sections. Choose the recipient again before reviewing the draft."];
    } else if (canReadTeachers) {
        alert.informativeText = [alert.informativeText stringByAppendingString:
            @" The optional teacher records read also checks teacher enrollments, teacher user records and your own active enrollment sections."];
    }
    [alert addButtonWithTitle:refreshInstructor ? @"Refresh instructor records" : instructorOnly ? @"Read instructor records" : @"Read Canvas"];
    if (!instructorOnly && !refreshInstructor && canReadTeachers) [alert addButtonWithTitle:@"Read syllabus and teacher records"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        BOOL teachers = canReadTeachers && response == ((instructorOnly || refreshInstructor) ? NSAlertFirstButtonReturn : NSAlertSecondButtonReturn);
        if (response != NSAlertFirstButtonReturn && !teachers) {
            BOOL professorRead = clue || (course && !listing && !agenda && !instructorOnly && !refreshInstructor);
            NSString *origin = professorRead ? reviewOrigin[@"messages_origin"] : nil;
            if (origin) {
                owner.messagesProfessorReadDeclined = YES;
                [owner sendCanvas:@"messages-professor-release" fields:@{@"messages_origin":origin}];
            } else {
                [owner canvasSettled:@"Canvas read canceled."];
            }
            return;
        }
        if (observed && !canvasCurrentAssignmentProfessorReview(observed)) {
            [owner canvasSettled:@"The assignment review expired. Reopen the assignment to continue."];return;
        }
        NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        owner.canvasTutorTicket = ticket;
        NSString *field = clue ? @"course_clue" : @"course_id";
        NSMutableDictionary *fields = [@{field:clue ?: course, @"generation":owner.canvasGeneration, @"ticket":ticket,
            @"connection_id":status[@"connection_id"], @"user_id":status[@"user_id"],
            (agenda ? @"confirm_assignment_deadlines" : listing ? @"confirm_assignment_list" : @"confirm_instructor_discovery"):@YES} mutableCopy];
        if (teachers) fields[@"confirm_teacher_records"] = @YES;
        if (next) fields[@"assignment_continuation"] = choice[@"assignment_continuation"];
        if (search) fields[@"assignment_search"] = search;
        if (agenda) fields[@"deadline_window"] = agenda;
        [fields addEntriesFromDictionary:reviewOrigin];
        [owner sendCanvas:clue ? @"discover-courses" : agenda ? @"discover-assignment-deadlines" :
            listing ? @"discover-assignments" : @"discover-syllabus" fields:fields];
    }];
}
- (void)settleCalendar:(NSDictionary *)result preserveDraft:(BOOL)preserve {
    NSDictionary *evidence = preserve ? self.canvasDraftEvidence : nil;
    NSDictionary *file = self.canvasFileEvidence;
    // An optional date check does not consume the separate, still unreviewed file choice.
    if (!evidence || !evidence[@"binding"] || ![file[@"binding"] isEqual:evidence[@"binding"]] ||
        ![file[@"course"] isEqual:evidence[@"course"]]) file=nil;
    PageReply *pending = self.canvasPageReply;
    self.canvasPageReply = nil;
    [self canvasSettled:result ? @"Course calendar evidence ready." : @"Course calendar evidence unavailable."];
    self.canvasDraftEvidence = evidence;
    self.canvasFileEvidence = file;
    [pending resolve:result];
}
- (void)confirmCanvasCalendar:(NSDictionary *)status {
    NSDictionary *evidence = self.canvasDraftEvidence;
    NSDictionary *binding = @{@"owner":self.canvasOwner, @"generation":self.canvasGeneration,
        @"connection":status[@"connection_id"], @"origin":status[@"origin"], @"user":status[@"user_id"]};
    NSDictionary *teacher = canvasDraftRecipient(evidence, binding, self.canvasAssignment[@"draft_ticket"],
                                                  self.canvasAssignment[@"teacher_index"]);
    if (![status[@"phase"] isEqual:@"connected"] || !teacher) {
        [self settleCalendar:nil preserveDraft:NO];return;
    }
    if (!self.window || self.window.attachedSheet ||
        ![status[@"requested_scopes"] containsObject:@"url:GET|/api/v1/calendar_events"]) {
        [self settleCalendar:nil preserveDraft:YES];return;
    }
    NSString *day = self.canvasAssignment[@"calendar_day"];
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Check the Canvas course calendar?";
    NSString *zone = evidence[@"course_time_zone"];
    id teacherSection = teacher[@"section_id"];
    NSString *section = canvasID(teacherSection) && [evidence[@"student_sections"] containsObject:teacherSection]
        ? teacherSection : nil;
    self.canvasDiscoveryPending = @{@"section_id":section ?: NSNull.null};
    alert.informativeText = [NSString stringWithFormat:@"Read visible events for course %@ on %@ from %@.%@%@ A listed event may be unrelated to your class.",
        evidence[@"course"], day, status[@"origin"], zone ? [@" Course time zone: " stringByAppendingString:zone] : @"",
        section ? [NSString stringWithFormat:@" Include candidates for your returned section %@.",section] : @""];
    [alert addButtonWithTitle:@"Read course calendar"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        if (response != NSAlertFirstButtonReturn) { [owner settleCalendar:nil preserveDraft:YES];return; }
        NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        owner.canvasTutorTicket = ticket;
        NSMutableDictionary *fields = [@{@"course_id":evidence[@"course"], @"day":day,
            @"generation":owner.canvasGeneration, @"ticket":ticket, @"connection_id":status[@"connection_id"],
            @"user_id":status[@"user_id"], @"confirm_class_date":@YES} mutableCopy];
        if (zone) fields[@"course_time_zone"] = zone;
        if (section) fields[@"section_id"] = section;
        [fields addEntriesFromDictionary:canvasProfessorOrigin(evidence)];
        [owner sendCanvas:@"discover-calendar" fields:fields];
    }];
}
- (void)confirmCanvasDraft:(NSDictionary *)status {
    NSDictionary *evidence = self.canvasDraftEvidence;
    self.canvasDraftEvidence = nil;
    NSNumber *index = self.canvasAssignment[@"teacher_index"];
    NSDictionary *binding = @{@"owner":self.canvasOwner, @"generation":self.canvasGeneration,
        @"connection":status[@"connection_id"], @"origin":status[@"origin"], @"user":status[@"user_id"]};
    NSDictionary *teacher = canvasDraftRecipient(evidence, binding, self.canvasAssignment[@"draft_ticket"], index);
    if (!self.window || self.window.attachedSheet || ![status[@"phase"] isEqual:@"connected"] || !teacher) {
        [self canvasSettled:@"Find the Canvas instructor again before reviewing the draft."];return;
    }
    NSDictionary *reviewOrigin = canvasProfessorOrigin(evidence);
    if (![reviewOrigin isEqual:canvasProfessorOrigin(self.canvasAssignment)]) {
        [self canvasSettled:@"The originating message no longer matches this Canvas draft."];return;
    }
    NSString *address = teacher[@"address"];
    NSDictionary *pdf=canvasDraftPDFSupport(evidence,binding,self.canvasAssignment[@"draft_ticket"],index);
    NSString *provenance=pdf ? [NSString stringWithFormat:@"\nThis address also appears in reviewed syllabus file %@, page %@, line %@. Canvas lists the teacher in your returned section %@.",
        pdf[@"file_id"],pdf[@"page"],pdf[@"line"],pdf[@"section_id"]] : @"";

    NSString *sourceDescription = canvasDraftSourceDescription(evidence, teacher);
    NSString *body = self.canvasAssignment[@"message_body"];
    NSString *subject = self.canvasAssignment[@"message_subject"];
    NSAlert *alert = [NSAlert new];
    BOOL outcomeOnly=[self.canvasAssignment[@"draft_outcome_only"] boolValue];
    alert.messageText = outcomeOnly ? @"Check this exact email’s saved outcome?" : @"Review this local email draft";
    alert.informativeText = [NSString stringWithFormat:
        @"To: %@ <%@>\nCanvas course %@ · %@\n%@%@\nSubject: %@\n\n%@", teacher[@"name"], address,
        evidence[@"course"], status[@"origin"], sourceDescription, provenance, subject, body];
    if (outcomeOnly) alert.informativeText = [alert.informativeText stringByAppendingString:
        @"\n\nThis checks the local journal for the current Gmail sender. No email will be submitted."];
    [alert addButtonWithTitle:outcomeOnly ? @"Check saved Gmail outcome" : @"Keep draft in chat"];
    [alert addButtonWithTitle:@"Cancel"];
    BOOL draftOnly=[self.canvasAssignment[@"draft_local_only"] boolValue];
    if (!draftOnly && !outcomeOnly) {
        [alert addButtonWithTitle:@"Review Gmail send"];
        [alert addButtonWithTitle:@"Check saved Gmail outcome"];
    }
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        if ((outcomeOnly && response == NSAlertFirstButtonReturn) ||
            (!draftOnly && !outcomeOnly && response == NSAlertThirdButtonReturn + 1)) {
            NSDictionary *draft = @{@"recipient":address, @"subject":subject, @"body":body};
            NSMutableDictionary *fields = [@{@"generation":binding[@"generation"],
                @"user_id":binding[@"user"], @"connection_id":binding[@"connection"], @"draft":draft} mutableCopy];
            [fields addEntriesFromDictionary:reviewOrigin];
            [owner sendCanvas:@"gmail-recorded-outcome" fields:fields];
            return;
        }
        if (!draftOnly && !outcomeOnly && response == NSAlertThirdButtonReturn) {
            NSDictionary *draft = @{@"recipient":address, @"subject":subject, @"body":body};
            NSString *sourceNotice = [NSString stringWithFormat:@"Canvas course %@\n%@%@",
                evidence[@"course"], sourceDescription, provenance];
            NSMutableDictionary *reviewDraft = [@{@"recipient":address, @"subject":subject, @"body":body,
                @"source_notice":sourceNotice} mutableCopy];
            [reviewDraft addEntriesFromDictionary:reviewOrigin];
            owner.gmailDraftForReview = reviewDraft;
            NSMutableDictionary *fields = [@{@"generation":binding[@"generation"],
                @"user_id":binding[@"user"], @"connection_id":binding[@"connection"], @"draft":draft} mutableCopy];
            [fields addEntriesFromDictionary:reviewOrigin];
            [owner sendCanvas:@"gmail-review" fields:fields];
            return;
        }
        NSMutableDictionary *local=[@{@"profile":@"canvas-local-professor-draft-v1", @"to":address,
            @"subject":subject, @"body":body, @"course_id":evidence[@"course"]} mutableCopy];
        if (pdf) local[@"pdf_support"]=pdf;
        NSDictionary *cleared=@{@"profile":@"canvas-local-professor-draft-result-v1", @"status":@"review-cleared"};
        NSDictionary *result=!outcomeOnly && response == NSAlertFirstButtonReturn ? [local copy] : cleared;
        if (reviewOrigin[@"messages_origin"] && !outcomeOnly) {
            owner.messagesProfessorDraftResult=result;
            [owner sendCanvas:@"messages-professor-release" fields:@{@"messages_origin":reviewOrigin[@"messages_origin"]}];
            return;
        }
        PageReply *pending = owner.canvasPageReply;
        owner.canvasPageReply = nil;
        [owner canvasSettled:@""];
        [pending resolve:result];
    }];
}
- (void)settleGmailDraft:(NSString *)status message:(NSString *)message receipt:(NSString *)receipt {
    PageReply *pending = self.canvasPageReply;
    self.canvasPageReply = nil;
    self.gmailSendReviewID = nil;
    [self canvasSettled:message];
    NSMutableDictionary *result = [@{@"profile":@"canvas-gmail-send-result-v1", @"status":status} mutableCopy];
    if (receipt) result[@"receipt"] = receipt;
    [pending resolve:result];
}
- (void)settleSMSReply:(NSString *)status {
    PageReply *pending = self.canvasPageReply;
    self.canvasPageReply = nil;
    self.smsDraftForReview = nil;
    self.smsSetupPending = NO;
    self.canvasSheet = nil;
    self.canvasButton.enabled = !self.localPlanningOwner && self.runtimeURL != nil && !self.failed && !self.quitting;
    [pending resolve:@{@"status":status}];
}
- (void)settleLeadReview:(NSDictionary *)result {
    PageReply *pending=self.canvasPageReply;
    self.canvasPageReply=nil;
    [self settleIndependentAccountStatus:@"" result:nil];
    [pending resolve:result];
}
- (void)presentLeadReview:(NSDictionary *)result {
    id review=result[@"review"];
    if (review==NSNull.null || !self.leadReviewPending || !self.canvasPageReply ||
        !self.window || self.window.attachedSheet) {
        [self settleLeadReview:@{@"status":@"refused"}];return;
    }
    NSDictionary *change=review[@"change"];
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Approve this lead priority change?";
    alert.informativeText=[NSString stringWithFormat:
        @"Business: %@\nRole: %@\nDestination: %@\nLead: %@\nVersion: %@\nNew priority: %@\n\n%@",
        change[@"business"],change[@"role"],change[@"destination"],change[@"lead"],change[@"version"],
        change[@"priority"],review[@"reason"]];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Apply priority"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        [owner sendCanvas:@"lead-review-confirm" fields:@{@"review":review,
            @"human_confirmed":response==NSAlertSecondButtonReturn ? @YES : @NO}];
    }];
}
- (void)presentMessagesCalendarReply:(NSDictionary *)review {
    if (![self.messagesRouteAction isEqual:@"calendar-reply"] || !self.canvasPageReply ||
        !self.window || self.window.attachedSheet) {
        [self settleMessagesReview:@{@"status":@"refused"}];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Send this Calendar reply in Apple Messages?";
    alert.informativeText=[NSString stringWithFormat:
        @"Messages account: %@\nConversation: %@\nParticipant: %@\n\n%@",
        review[@"assistant"],review[@"conversation"],review[@"participant"],review[@"text"]];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Send exact reply"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        [owner sendCanvas:@"messages-calendar-confirm" fields:@{@"token":review[@"token"],
            @"human_confirmed":response==NSAlertSecondButtonReturn ? @YES : @NO}];
    }];
}
- (void)settleMessagesReview:(NSDictionary *)result {
    PageReply *pending=self.canvasPageReply;
    self.canvasPageReply=nil;
    [self settleIndependentAccountStatus:@"" result:nil];
    [pending resolve:result];
}
- (void)presentMessagesVoice:(NSDictionary *)review {
    if (![self.messagesRouteAction isEqual:@"voice-review"] || !self.canvasPageReply ||
        !self.window || self.window.attachedSheet) {
        [self settleMessagesReview:@{@"phase":@"unavailable"}];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Allow these Messages tasks on this voice route?";
    NSDate *expires=[NSDate dateWithTimeIntervalSince1970:[review[@"expires"] doubleValue]];
    NSString *scope=review[@"business"]==NSNull.null ? review[@"profile"] :
        [NSString stringWithFormat:@"%@ / %@",review[@"profile"],review[@"business"]];
    alert.informativeText=[NSString stringWithFormat:
        @"Messages account: %@\nConversation: %@\nParticipant: %@\nVoice account: %@\nCaller: %@\nProfile: %@\nExpires: %@\n\nShares the pending Calendar window or professor review status. Source access and sending require separate approval.",
        review[@"assistant"],review[@"conversation"],review[@"participant"],review[@"account"],review[@"caller"],
        scope,[NSDateFormatter localizedStringFromDate:expires dateStyle:NSDateFormatterMediumStyle timeStyle:NSDateFormatterLongStyle]];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Allow handoff"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        [owner sendCanvas:@"messages-voice-approve" fields:@{@"token":review[@"token"],
            @"human_confirmed":response==NSAlertSecondButtonReturn ? @YES : @NO}];
    }];
}
- (void)settleMessagesRoute:(NSDictionary *)result {
    PageReply *pending=self.canvasPageReply;
    self.canvasPageReply=nil;
    [self settleIndependentAccountStatus:@"" result:nil];
    NSMutableDictionary *status=[@{@"phase":result[@"phase"], @"can_resume":@(result[@"resume_ticket"]!=nil)} mutableCopy];
    if (result[@"resume_refused"]) status[@"resume_refused"]=result[@"resume_refused"];
    if (result[@"latest_reply"]) status[@"latest_reply"]=result[@"latest_reply"];
    if (result[@"latest_calendar_reply"]) status[@"latest_calendar_reply"]=result[@"latest_calendar_reply"];
    [pending resolve:status];
}
- (void)presentMessagesRoute:(NSDictionary *)result operation:(NSString *)op {
    if ([op isEqual:@"messages-route-resume"] && [result[@"phase"] isEqual:@"opted-out"]) {
        NSMutableDictionary *paused=[result mutableCopy];
        paused[@"resume_refused"]=@YES;
        [self settleMessagesRoute:paused];return;
    }
    NSString *ticket=result[@"resume_ticket"];
    if (![op isEqual:@"messages-route-status"] || ![self.messagesRouteAction isEqual:@"manage"] ||
        !ticket || !self.canvasPageReply || !self.window || self.window.attachedSheet) {
        [self settleMessagesRoute:result];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Resume this Apple Messages conversation?";
    alert.informativeText=@"This resumes VANCE replies in the configured Messages conversation.";
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Resume replies"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        if (response==NSAlertSecondButtonReturn)
            [owner sendCanvas:@"messages-route-resume" fields:@{@"resume_ticket":ticket,@"human_confirmed":@YES}];
        else [owner settleMessagesRoute:result];
    }];
}
- (void)presentSMSSetup:(NSDictionary *)result operation:(NSString *)op {
    NSString *status = result[@"status"];
    if (!self.smsSetupPending || !self.canvasPageReply || !self.window || self.window.attachedSheet) {
        [self settleSMSReply:@"texting-canceled"];return;
    }
    NSAlert *alert = [NSAlert new];
    NSString *action = nil;
    NSString *button = nil;
    if ([op isEqual:@"sms-link-begin"] && result[@"message"]) {
        alert.messageText = @"Verify your phone";
        alert.informativeText = [NSString stringWithFormat:@"From %@, text this code to %@ within 5 minutes.\n\n%@\n\nThen reopen Manage SMS.",
            result[@"sender"], result[@"destination"], result[@"message"]];
    } else if ([op isEqual:@"sms-link-status"] && [status isEqual:@"texting-link-proved"]) {
        alert.messageText = @"Enable texting for this phone?";
        alert.informativeText = [NSString stringWithFormat:@"Verified phone: %@\nVANCE number: %@\n\nVANCE can retain incoming texts locally. Every outbound reply requires approval. Check carrier delivery separately for each reply.",
            result[@"sender"], result[@"destination"]];
        action = @"sms-link-enable"; button = @"Enable SMS";
    } else if ([op isEqual:@"sms-link-status"] && [status isEqual:@"texting-enabled"]) {
        alert.messageText = @"Turn off texting?";
        alert.informativeText = @"This clears stored incoming message text. VANCE keeps receipt IDs and reply status records to prevent duplicates. These records have no automatic expiry. To enable texting again, verify the phone.";
        action = @"sms-link-disable"; button = @"Turn off SMS";
    } else if ([op isEqual:@"sms-link-status"] && [@[@"texting-link-unavailable", @"texting-link-pending", @"texting-link-expired"] containsObject:status]) {
        alert.messageText = @"Start phone verification?";
        alert.informativeText = @"VANCE will show a code for you to text from the configured phone.";
        action = @"sms-link-begin"; button = @"Show code";
    } else {
        [self settleSMSReply:status];return;
    }
    [alert addButtonWithTitle:action ? @"Cancel" : @"Done"];
    if (action) [alert addButtonWithTitle:button];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply || !owner.smsSetupPending) return;
        owner.canvasSheet = nil;
        if (action && response == NSAlertSecondButtonReturn) {
            NSDictionary *fields = [action isEqual:@"sms-link-enable"]
                ? @{@"human_confirmed":@YES, @"proof":result[@"proof"]}
                : @{@"human_confirmed":@YES};
            [owner sendCanvas:action fields:fields];
        } else [owner settleSMSReply:action ? @"texting-canceled" : status];
    }];
}
- (void)confirmSMSReply:(NSDictionary *)review {
    NSDictionary *draft = self.smsDraftForReview;
    if (!draft || !self.canvasPageReply || !self.window || self.window.attachedSheet ||
        ![review[@"inbound"] isEqual:draft[@"inbound"]] || ![review[@"body"] isEqual:draft[@"body"]]) {
        [self sendCanvas:@"sms-cancel" fields:@{}];
        return;
    }
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Send this exact SMS?";
    alert.informativeText = [NSString stringWithFormat:@"From: %@\nTo: %@\n\n%@",
        review[@"sending_number"], review[@"recipient"], review[@"body"]];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Send SMS"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        if (response == NSAlertSecondButtonReturn)
            [owner sendCanvas:@"sms-send" fields:@{@"review":review, @"human_confirmed":@YES}];
        else [owner sendCanvas:@"sms-cancel" fields:@{}];
    }];
}
- (void)confirmGmailSend:(NSDictionary *)review {
    NSDictionary *draft = self.gmailDraftForReview;
    NSString *reviewID = review[@"review_id"];
    if (!canvasPattern(reviewID, @"\\A[a-f0-9]{32}\\z", 32)) {
        [self settleGmailDraft:@"review-unavailable" message:@"Gmail review unavailable." receipt:nil];
        return;
    }
    self.gmailSendReviewID = reviewID;
    if (!draft || !self.canvasPageReply || !self.window || self.window.attachedSheet ||
        ![review[@"recipient"] isEqual:draft[@"recipient"]] ||
        ![review[@"subject"] isEqual:draft[@"subject"]] || ![review[@"body"] isEqual:draft[@"body"]]) {
        [self sendCanvas:@"gmail-cancel" fields:@{@"review_id":reviewID}];
        return;
    }
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Send this exact email through Gmail?";
    NSString *notice = draft[@"source_notice"];
    NSString *source = notice ? [NSString stringWithFormat:@"%@\n\n", notice] : @"";
    alert.informativeText = [NSString stringWithFormat:@"From: %@\nTo: %@\n%@Subject: %@\n\n%@",
        review[@"sender"], review[@"recipient"], source, review[@"subject"], review[@"body"]];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Send email"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet = nil;
        if (response == NSAlertSecondButtonReturn)
            [owner sendCanvas:@"gmail-send" fields:@{@"review":review, @"human_confirmed":@YES}];
        else {
            owner.messagesProfessorDeclinedSendOrigin=draft[@"messages_origin"];
            [owner sendCanvas:@"gmail-cancel" fields:@{@"review_id":reviewID}];
        }
    }];
}
- (void)confirmCanvasAgendaBriefing:(NSDictionary *)status {
    NSDictionary *choice = self.canvasDiscoveryChoice;
    NSDictionary *binding = choice[@"binding"];
    PageReply *pending = self.canvasPageReply;
    self.canvasPageReply = nil;
    BOOL current = choice[@"deadline_window"] && [status[@"phase"] isEqual:@"connected"] &&
        [choice[@"ticket"] isEqual:self.canvasAssignment[@"assignment_list_ticket"]] &&
        canvasCurrentAssignmentProfessorReview(choice[@"observed"]) &&
        [binding[@"owner"] isEqual:self.canvasOwner] && [binding[@"origin"] isEqual:status[@"origin"]] &&
        [binding[@"generation"] isEqual:status[@"generation"]] && [binding[@"user"] isEqual:status[@"user_id"]] &&
        [binding[@"connection"] isEqual:status[@"connection_id"]];
    [self canvasSettled:current ? @"Canvas deadline review is current." : @"Canvas deadline review expired or changed."];
    if (current) self.canvasDiscoveryChoice = choice;
    [pending resolve:current ? @{@"profile":@"canvas-deadline-briefing-review-v1",
        @"origin":binding[@"origin"], @"course_id":choice[@"course_id"],
        @"deadline_window":choice[@"deadline_window"]} : nil];
}
- (void)confirmCanvasPlanningPreview:(NSDictionary *)status {
    NSDictionary *receipt=self.canvasPlanningReceipt;
    self.canvasPlanningReceipt=nil;
    PageReply *pending=self.canvasPageReply;
    self.canvasPageReply=nil;
    NSDictionary *binding=receipt[@"binding"];
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[receipt[@"observed"] doubleValue];
    BOOL current=receipt && age>=0 && age<=300 && [status[@"phase"] isEqual:@"connected"] &&
        [receipt[@"ticket"] isEqual:self.canvasAssignment[@"assignment_plan_ticket"]] &&
        [binding[@"owner"] isEqual:self.canvasOwner] && [binding[@"origin"] isEqual:status[@"origin"]] &&
        [binding[@"generation"] isEqual:status[@"generation"]] && [binding[@"user"] isEqual:status[@"user_id"]] &&
        [binding[@"connection"] isEqual:status[@"connection_id"]];
    NSString *ticket=current ? [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""] : nil;
    NSDictionary *result=current ? @{@"profile":@"canvas-assignment-planning-preview-v1",
        @"assignment_work_fit_ticket":ticket,
        @"origin":binding[@"origin"], @"course_id":receipt[@"course_id"], @"assignment_id":receipt[@"assignment_id"],
        @"resource_sha256":receipt[@"resource_sha256"]} : nil;
    NSDictionary *retention=current?self.canvasRetentionOffer:nil;
    [self canvasSettled:current ? @"Canvas planning preview ready." : @"Canvas planning preview expired or changed."];
    self.canvasRetentionOffer=retention;
    if(current) {
        NSMutableDictionary *workFit=[receipt mutableCopy];
        workFit[@"ticket"]=ticket;
        self.canvasWorkFitReceipt=[workFit copy];
    }
    [pending resolve:result];
}
- (BOOL)currentCanvasWorkFit:(NSDictionary *)status {
    NSDictionary *receipt=self.canvasWorkFitReceipt, *binding=receipt[@"binding"];
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[receipt[@"observed"] doubleValue];
    return receipt && age>=0 && age<=300 && [status[@"phase"] isEqual:@"connected"] &&
        [receipt[@"ticket"] isEqual:self.canvasAssignment[@"assignment_work_fit_ticket"]] &&
        [binding[@"owner"] isEqual:self.canvasOwner] && [binding[@"origin"] isEqual:status[@"origin"]] &&
        [binding[@"generation"] isEqual:status[@"generation"]] && [binding[@"user"] isEqual:status[@"user_id"]] &&
        [binding[@"connection"] isEqual:status[@"connection_id"]];
}
- (void)confirmCanvasWorkFit:(NSDictionary *)status {
    PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
    if (![self currentCanvasWorkFit:status]) {
        [self canvasSettled:@"Canvas assignment review changed or expired."];
        [pending resolve:@{@"profile":@"canvas-assignment-work-fit-status-v1", @"status":@"canvas-review-required"}];
        return;
    }
    if (self.canvasWorkFitCalendarView) {
        self.canvasPageReply=pending;
    } else {
        self.canvasConnectReply=pending;
        self.googleCalendarAction=@"read";
    }
    [self sendCanvas:@"calendar-status" fields:@{}];
}
- (void)dispatchCanvasCalendarWorkFit:(NSDictionary *)status {
    NSDictionary *fields=self.canvasWorkFitPendingRead;
    self.canvasWorkFitPendingRead=nil;
    NSDate *deadline=canvasLocalMinuteDate(fields[@"end"]);
    if (![self currentCanvasWorkFit:status] || !deadline || [deadline timeIntervalSinceNow]<=0) {
        [self canvasSettled:@"The Canvas assignment or reviewed Calendar window changed or expired."];
        return;
    }
    [self sendCanvas:@"calendar-read-primary" fields:fields];
}
- (void)finishCanvasCalendarWorkFit:(NSDictionary *)status {
    NSDictionary *receipt=self.canvasWorkFitReceipt, *calendar=self.canvasWorkFitCalendarView;
    PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[receipt[@"observed"] doubleValue];
    BOOL current=receipt && calendar && age>=0 && age<=300 && [status[@"phase"] isEqual:@"connected"] &&
        [self.googleCalendarGeneration isEqual:status[@"generation"]] && [self.googleCalendarEmail isEqual:status[@"email"]];
    NSTimeInterval observed=self.canvasWorkFitCalendarObserved;
    NSTimeInterval calendarAge=NSProcessInfo.processInfo.systemUptime-observed;
    current=current && calendarAge>=0 && calendarAge<=120;
    NSMutableDictionary *result=current ? [@{@"profile":@"canvas-assignment-work-fit-v1",
        @"origin":receipt[@"binding"][@"origin"], @"course_id":receipt[@"course_id"],
        @"assignment_id":receipt[@"assignment_id"], @"resource_sha256":receipt[@"resource_sha256"],
        @"calendar":calendar} mutableCopy] : nil;
    NSDictionary *reuse=nil;
    if (current && [calendar[@"usable_complete"] isEqual:@YES] && [calendar[@"page_complete"] isEqual:@YES] &&
        [calendar[@"omitted_count"] isEqual:@0] && [calendar[@"covers_other_calendars"] isEqual:@NO]) {
        NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        reuse=@{@"ticket":ticket,@"deadline":self.canvasAssignment[@"deadline"],@"observed":@(observed),
            @"assignment":receipt,@"calendar":calendar,@"calendar_generation":self.googleCalendarGeneration,
            @"calendar_email":self.googleCalendarEmail};
        result[@"assignment_work_fit_reuse_ticket"]=ticket;
    }
    [self canvasSettled:current ? @"" : @"Google Calendar review changed or expired."];
    self.canvasWorkFitReuse=reuse;
    [pending resolve:result];
}
- (void)confirmCanvasRetention:(NSDictionary *)status {
    NSDictionary *offer=self.canvasRetentionOffer;
    self.canvasRetentionOffer=nil;
    NSDictionary *binding=offer[@"binding"];
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[offer[@"observed"] doubleValue];
    BOOL current=offer && age>=0 && age<=120 && [status[@"phase"] isEqual:@"connected"] &&
        [offer[@"ticket"] isEqual:self.canvasAssignment[@"assignment_save_ticket"]] &&
        [binding[@"owner"] isEqual:self.canvasOwner] && [binding[@"origin"] isEqual:status[@"origin"]] &&
        [binding[@"generation"] isEqual:status[@"generation"]] && [binding[@"user"] isEqual:status[@"user_id"]] &&
        [binding[@"connection"] isEqual:status[@"connection_id"]];
    if(!current || !self.window || self.window.attachedSheet){
        [self canvasSettled:@"Canvas assignment changed or expired. Read it again."];return;
    }
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Save this Canvas assignment on this Mac?";
    alert.informativeText=[NSString stringWithFormat:
        @"VANCE will check the assignment in Canvas again. If it is unchanged, it will keep the title, reported deadline, and source reference on this Mac. Adding it to your plan is a separate choice.\n\n%@\nCanvas user %@ · Course %@ · Assignment %@\nCanvas title: %@",
        binding[@"origin"],binding[@"user"],offer[@"course_id"],offer[@"assignment_id"],offer[@"title"]];
    [alert addButtonWithTitle:@"Save assignment"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if(!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply)return;
        owner.canvasSheet=nil;
        NSTimeInterval elapsed=NSProcessInfo.processInfo.systemUptime-[offer[@"observed"] doubleValue];
        if(response!=NSAlertFirstButtonReturn || elapsed<0 || elapsed>120){
            NSDictionary *preview=owner.canvasPlanningReceipt;
            [owner canvasSettled:@"Canvas assignment save canceled."];
            owner.canvasPlanningReceipt=preview;return;
        }
        NSDictionary *fields=@{@"generation":binding[@"generation"],@"connection_id":binding[@"connection"],
            @"user_id":binding[@"user"],@"ticket":offer[@"source_ticket"],@"course_id":offer[@"course_id"],
            @"assignment_id":offer[@"assignment_id"],@"resource_sha256":offer[@"resource_sha256"]};
        owner.canvasTutorTicket=fields[@"ticket"];
        owner.canvasRetentionRequest=fields;
        NSMutableDictionary *approved=[fields mutableCopy];approved[@"confirm_retention"]=@YES;
        [owner sendCanvas:@"assignment-retention-confirm" fields:approved];
    }];
}
- (void)confirmCanvasLocalAssignment:(NSDictionary *)status {
    NSDictionary *listing=self.canvasLocalAssignments;
    self.canvasLocalAssignments=nil;
    if (![status[@"phase"] isEqual:@"connected"] || !self.canvasOwner ||
        !canvasID(status[@"user_id"]) || !canvasGeneration(status[@"generation"]) ||
        !canvasPattern(status[@"connection_id"],@"\\A[A-Za-z0-9_-]{32}\\z",32)) {
        [self canvasSettled:@"Connect the matching Canvas account to review saved assignments."];return;
    }
    NSDictionary *account=@{@"generation":status[@"generation"],@"user_id":status[@"user_id"],
                            @"connection_id":status[@"connection_id"]};
    if ([self.canvasAssignment[@"canvas_action"] isEqual:@"saved-assignments"]) {
        NSMutableDictionary *fields=[account mutableCopy];fields[@"offset"]=@0;
        if (self.canvasAssignment[@"course_id"]) {
            fields[@"course_id"]=self.canvasAssignment[@"course_id"];
            fields[@"assignment_id"]=self.canvasAssignment[@"assignment_id"];
        }
        self.canvasLocalAssignmentRequest=fields;
        [self sendCanvas:@"assignment-local-list" fields:fields];return;
    }
    NSString *action=self.canvasAssignment[@"saved_action"];
    NSDictionary *item=listing[@"rows"][self.canvasAssignment[@"saved_assignment_ticket"]];
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[listing[@"observed"] doubleValue];
    BOOL next=[listing[@"next_ticket"] isEqual:self.canvasAssignment[@"saved_next_ticket"]];
    if ((!item && !next) || age<0 || age>120 || ![listing[@"account"] isEqual:account] ||
        ![listing[@"origin"] isEqual:status[@"origin"]] || ![listing[@"owner"] isEqual:self.canvasOwner] ||
        ([@[@"withdraw",@"propose",@"day"] containsObject:action] && ![item[@"planning_reviewed"] boolValue]) ||
        ([action isEqual:@"day"] && ![item[@"planning_summary"][@"schedule_eligible"] boolValue]) ||
        !self.window || self.window.attachedSheet) {
        [self canvasSettled:@"This saved assignment review changed. Open the list again."];return;
    }
    if (next) {
        NSMutableDictionary *fields=[account mutableCopy];fields[@"offset"]=listing[@"next_offset"];
        if (listing[@"scope"]) [fields addEntriesFromDictionary:listing[@"scope"]];
        self.canvasLocalAssignmentRequest=fields;
        [self sendCanvas:@"assignment-local-list" fields:fields];return;
    }
    BOOL plan=[action isEqual:@"plan"],withdraw=[action isEqual:@"withdraw"],day=[action isEqual:@"day"];
    NSMutableDictionary *fields=[account mutableCopy];
    [fields addEntriesFromDictionary:@{@"ticket":item[@"ticket"],@"resource_sha256":item[@"resource_sha256"],
                                       @"expected_revision":item[@"planning_revision"]}];
    if ([action isEqual:@"propose"]) {
        fields[@"start"]=self.canvasAssignment[@"start"];fields[@"end"]=self.canvasAssignment[@"end"];
        self.canvasLocalAssignmentRequest=[fields copy];
        [self sendCanvas:@"assignment-local-propose" fields:fields];return;
    }
    BOOL reminder=[action hasPrefix:@"reminder-"];
    BOOL saveReminder=[action isEqual:@"reminder-save"];
    if (reminder) {
        fields[@"action"]=[action substringFromIndex:9];
        if ([action isEqual:@"reminder-read"]) {
            self.canvasLocalAssignmentRequest=[fields copy];
            [self sendCanvas:@"assignment-local-reminder" fields:fields];return;
        }
        if (saveReminder) {
            fields[@"day"]=self.canvasAssignment[@"day"];
            fields[@"zone"]=self.canvasAssignment[@"zone"];
        }
    }
    fields[reminder?@"confirm_reminder":plan?@"confirm_planning":withdraw?@"confirm_withdrawal":day?@"confirm_day_plan":@"confirm_forget"]=@YES;
    NSAlert *alert=[NSAlert new];
    alert.messageText=reminder?(saveReminder?@"Save this local assignment reminder?":@"Remove this local assignment reminder?"):
        plan?@"Approve planning for this Canvas assignment?":
        withdraw?@"Remove this assignment from planning?":day?@"Include this assignment in one day proposal?":
        @"Forget this saved assignment?";
    NSString *detail;
    if (reminder) {
        detail=saveReminder ? [NSString stringWithFormat:@"Save %@ in %@ on this Mac. It can appear in your local briefing when due.",
            fields[@"day"],fields[@"zone"]] : @"Remove the saved reminder date from this Mac.";
    } else if (plan) {
        NSString *review=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        fields[@"planning_review_id"]=review;
        fields[@"human"]=@{@"title":item[@"title"],@"role":@"assignment-due",@"qualifier":NSNull.null,
            @"applicability":self.canvasAssignment[@"applicability"],@"signup":self.canvasAssignment[@"signup"],
            @"time_form":@"instant",@"date":NSNull.null,
            @"start":NSNull.null,@"end":NSNull.null,@"earliest":self.canvasAssignment[@"earliest"],
            @"deadline":self.canvasAssignment[@"deadline"],@"minutes":self.canvasAssignment[@"minutes"],
            @"priority":@10,@"state":@"open",@"work_key":NSNull.null};
        NSDictionary *applicability=@{@"applicable":@"Applies to me",@"unknown":@"Not sure it applies",@"contingent":@"Depends on a condition"};
        NSDictionary *signup=@{@"not-required":@"No signup required",@"pending":@"Signup still pending",@"unknown":@"Signup requirement unknown"};
        detail=[NSString stringWithFormat:@"Use these values for proposed plans only: %@ minutes, from %@, due %@. %@. %@. These are your values, separate from Canvas. No calendar event or message will be created.",
                self.canvasAssignment[@"minutes"],self.canvasAssignment[@"earliest"],self.canvasAssignment[@"deadline"],
                applicability[self.canvasAssignment[@"applicability"]],signup[self.canvasAssignment[@"signup"]]];
    } else if (day) {
        NSDictionary *summary=item[@"planning_summary"];
        detail=[NSString stringWithFormat:@"Use this assignment’s saved planning review with the current reviewed items for the next 24 hours. Work estimate %@ minutes, earliest %@, deadline %@. This choice applies to one proposal.",
                summary[@"minutes"],summary[@"earliest"],summary[@"deadline"]];
        NSDictionary *exclusion=self.canvasAssignment[@"work_exclusion"];
        if (exclusion) {
            fields[@"work_exclusion"]=exclusion;
            if (self.canvasAssignment[@"window_ticket"]) fields[@"window_ticket"]=self.canvasAssignment[@"window_ticket"];
            if (self.canvasAssignment[@"calendar_receipt"]) {
                fields[@"calendar_receipt"]=self.canvasAssignment[@"calendar_receipt"];
                detail=[detail stringByAppendingString:@"\n\nUse only the selected busy time from the reviewed Google Calendar window."];
            }
            detail=[detail stringByAppendingFormat:@"\n\nKeep flexible work out of %@ to %@. Fixed commitments stay in place.",
                    exclusion[@"start"],exclusion[@"end"]];
        }
    } else detail=withdraw?@"The planning input will be excluded. The saved Canvas assignment will remain.":
        @"VANCE will stop using the saved assignment and its planning input on this Mac. This does not change Canvas or erase old copies.";
    alert.informativeText=[NSString stringWithFormat:@"%@\n\n%@\nCanvas account %@ · Course %@ · Assignment %@\n%@",
        detail,status[@"origin"],status[@"user_id"],item[@"course_id"],item[@"assignment_id"],item[@"title"]];
    [alert addButtonWithTitle:reminder?(saveReminder?@"Save reminder":@"Remove reminder"):plan?@"Approve for planning":withdraw?@"Remove planning input":day?@"Propose my day":@"Forget assignment"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply) return;
        owner.canvasSheet=nil;
        NSTimeInterval elapsed=NSProcessInfo.processInfo.systemUptime-[listing[@"observed"] doubleValue];
        if (response!=NSAlertFirstButtonReturn || elapsed<0 || elapsed>120) {
            [owner canvasSettled:@"No change to the saved assignment."];return;
        }
        owner.canvasLocalAssignmentRequest=[fields copy];
        [owner sendCanvas:reminder?@"assignment-local-reminder":[@"assignment-local-" stringByAppendingString:action] fields:fields];
    }];
}

- (void)receiveCanvasLocalAssignment:(NSDictionary *)result operation:(NSString *)op {
    NSDictionary *request=self.canvasLocalAssignmentRequest;
    for (NSString *key in @[@"generation",@"connection_id",@"user_id"])
        if (![request[key] isEqual:result[key]]) { [self unavailable];return; }
    PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
    if ([op isEqual:@"assignment-local-list"]) {
        NSDictionary *scope=request[@"course_id"] ?
            @{@"course_id":request[@"course_id"],@"assignment_id":request[@"assignment_id"]} : nil;
        if ((scope && (![scope[@"course_id"] isEqual:result[@"course_id"]] ||
                      ![scope[@"assignment_id"] isEqual:result[@"assignment_id"]])) ||
            (!scope && (result[@"course_id"] || result[@"assignment_id"]))) {
            [self unavailable];[pending resolve:nil];return;
        }
        NSMutableDictionary *rows=[NSMutableDictionary dictionary];
        NSMutableArray *items=[NSMutableArray array];
        for (NSDictionary *row in result[@"items"]) {
            if (scope && (![scope[@"course_id"] isEqual:row[@"course_id"]] ||
                          ![scope[@"assignment_id"] isEqual:row[@"assignment_id"]])) {
                [self unavailable];[pending resolve:nil];return;
            }
            NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            rows[ticket]=row;
            NSMutableDictionary *page=[row mutableCopy];
            [page removeObjectForKey:@"resource_sha256"];
            [page removeObjectForKey:@"planning_revision"];
            page[@"ticket"]=ticket;
            [items addObject:page];
        }
        if (![request[@"offset"] isEqual:result[@"offset"]]) {
            [self unavailable];[pending resolve:nil];return;
        }
        NSDictionary *account=@{@"generation":request[@"generation"],@"user_id":request[@"user_id"],
                                 @"connection_id":request[@"connection_id"]};
        NSMutableDictionary *listing=[@{@"rows":rows,@"account":account,@"owner":self.canvasOwner,
            @"origin":self.canvasPublisher[@"origin"],@"observed":@(NSProcessInfo.processInfo.systemUptime)} mutableCopy];
        if (scope) listing[@"scope"]=scope;
        id next=NSNull.null;
        if ([result[@"truncated"] boolValue]) {
            next=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            listing[@"next_ticket"]=next;
            listing[@"next_offset"]=@([result[@"offset"] integerValue]+items.count);
        }
        NSDictionary *view=@{@"profile":@"canvas-saved-assignments-v1",@"items":items,
            @"next_ticket":next,@"origin":self.canvasPublisher[@"origin"]};
        [self canvasSettled:@""];
        self.canvasLocalAssignments=listing;
        [pending resolve:view];
        return;
    }
    BOOL plan=[op isEqual:@"assignment-local-plan"];
    BOOL proposal=[op isEqual:@"assignment-local-propose"];
    BOOL day=[op isEqual:@"assignment-local-day"];
    id exclusion=result[@"day_plan"][@"work_exclusion"];
    long long revision=[request[@"expected_revision"] longLongValue];
    if (![request[@"ticket"] isEqual:result[@"ticket"]] ||
        ![request[@"resource_sha256"] isEqual:result[@"resource_sha256"]] ||
        [result[@"revision"] longLongValue]!=revision+(plan || [op isEqual:@"assignment-local-withdraw"]) ||
        (plan && ![request[@"planning_review_id"] isEqual:result[@"planning_review_id"]]) ||
        (day && (request[@"work_exclusion"] || exclusion) && ![request[@"work_exclusion"] isEqual:exclusion]) ||
        (proposal && (![request[@"start"] isEqual:result[@"start"]] || ![request[@"end"] isEqual:result[@"end"]]))) {
        [self unavailable];[pending resolve:nil];return;
    }
    NSString *ticket=self.canvasAssignment[@"saved_assignment_ticket"];
    NSDictionary *view;
    if ([op isEqual:@"assignment-local-reminder"]) {
        id reminder=result[@"reminder"];
        if (([request[@"action"] isEqual:@"save"] &&
             (reminder==NSNull.null || ![reminder[@"day"] isEqual:request[@"day"]] ||
              ![reminder[@"zone"] isEqual:request[@"zone"]])) ||
            ([request[@"action"] isEqual:@"remove"] && reminder!=NSNull.null)) {
            [self unavailable];[pending resolve:nil];return;
        }
        view=@{@"profile":@"canvas-saved-assignment-reminder-v1",@"ticket":ticket,
               @"action":self.canvasAssignment[@"saved_action"],@"reminder":reminder};
    } else if (proposal) {
        view=@{@"profile":@"canvas-saved-assignment-proposal-v1",@"ticket":ticket,
            @"start":result[@"start"],@"end":result[@"end"],@"block":result[@"block"],
            @"remaining_minutes":result[@"remaining_minutes"]};
    } else if ([op isEqual:@"assignment-local-day"]) {
        view=@{@"profile":@"canvas-saved-assignment-day-v1",@"ticket":ticket,@"plan":result[@"day_plan"]};
    } else {
        view=@{@"profile":@"canvas-saved-assignment-change-v1",@"action":self.canvasAssignment[@"saved_action"],
            @"ticket":ticket,@"schedule_eligible":plan?result[@"schedule_eligible"]:NSNull.null};
    }
    [self canvasSettled:@""];
    [pending resolve:view];
}

- (void)confirmCanvasTutoring:(NSDictionary *)status {
    if(!self.window || self.window.attachedSheet || ![status[@"phase"] isEqual:@"connected"] ||
       ![status[@"requested_scopes"] containsObject:@"url:GET|/api/v1/courses/:course_id/assignments/:id"]){
        [self canvasSettled:@"Canvas assignment access is unavailable."];return;
    }
    NSString *question=self.canvasAssignment[@"question_number"];
    NSArray *lines=self.canvasAssignment[@"source_lines"];
    NSString *focus=question ? [@"question " stringByAppendingString:question] :
        lines ? [NSString stringWithFormat:@"lines %@ to %@",lines[0],lines[1]] : nil;
    NSNumber *observed=self.canvasAssignment[@"observed"];
    NSDictionary *binding=@{@"owner":self.canvasOwner, @"generation":status[@"generation"],
        @"origin":status[@"origin"], @"connection":status[@"connection_id"], @"user":status[@"user_id"]};
    if (self.canvasAssignment[@"question_binding"] && (![binding isEqual:self.canvasAssignment[@"question_binding"]] ||
                     !canvasCurrentAssignmentProfessorReview(observed))) {
        [self canvasSettled:@"The assignment review changed. Find the assignment again to continue."];return;
    }
    NSAlert *alert=[NSAlert new];
    BOOL localModel=[self.canvasAssignment[@"explain"] boolValue];
    BOOL planningMetadata=[self.canvasAssignment[@"planning_preview"] boolValue];
    alert.messageText=planningMetadata?@"Read this Canvas assignment for a planning preview?":
        localModel?@"Read and explain this Canvas assignment?":@"Read this Canvas assignment?";
    alert.informativeText=[NSString stringWithFormat:
        @"%@\nCanvas user %@ · Course %@ · Assignment %@\n\nVANCE will make one read and show the available instructions in this chat. The account, assignment identifiers and attempt record will be saved locally. %@",
        status[@"origin"],status[@"user_id"],self.canvasAssignment[@"course_id"],self.canvasAssignment[@"assignment_id"],
        planningMetadata?@"VANCE will also show the title and due date reported by Canvas. They stay in this chat session. No AI processing, submission or schedule change is authorized.":localModel?@"This also permits one explanation by the local AI on this Mac. The chat keeps the result for this session. The local AI can hold temporary context until stopped. No learning or submission is authorized.":@"The assignment text stays in this chat session. No AI processing or submission is authorized."];
    if (focus) {
        alert.messageText=[NSString stringWithFormat:@"Explain %@ on this Mac?",focus];
        alert.informativeText=[NSString stringWithFormat:
            @"%@ · Canvas user %@ · Course %@ · Assignment %@\n\nRead this assignment once to check that the reviewed source is unchanged. Use only %@ in the local AI. Save the account, assignment identifiers and attempt record on this Mac.",
            status[@"origin"],status[@"user_id"],self.canvasAssignment[@"course_id"],
            self.canvasAssignment[@"assignment_id"],focus];
    }
    [alert addButtonWithTitle:planningMetadata?@"Read for planning and save attempt record":
        localModel?@"Read and explain on this Mac":@"Read and save attempt record"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if(!owner || owner.canvasSheet!=alert.window || !owner.canvasPageReply)return;
        owner.canvasSheet=nil;
        if(response!=NSAlertFirstButtonReturn){[owner canvasSettled:@"Canvas read canceled."];return;}
        if (observed && !canvasCurrentAssignmentProfessorReview(observed)) {
            [owner canvasSettled:@"The assignment review expired. Read the assignment again."];return;
        }
        NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
        owner.canvasTutorTicket=ticket;
        owner.canvasTutorBinding=@{@"owner":owner.canvasOwner, @"generation":status[@"generation"],
            @"origin":status[@"origin"], @"connection":status[@"connection_id"], @"user":status[@"user_id"]};
        NSMutableDictionary *fields=[owner.canvasAssignment mutableCopy];
        [fields removeObjectForKey:@"explain"];
        [fields removeObjectForKey:@"planning_preview"];
        [fields removeObjectForKey:@"question_binding"];
        [fields removeObjectForKey:@"observed"];
        fields[planningMetadata?@"confirm_planning_preview":@"confirm_local_tutoring"]=@YES;
        if(localModel)fields[@"confirm_local_model"]=@YES;
        [fields addEntriesFromDictionary:@{@"generation":owner.canvasGeneration,@"ticket":ticket,
            @"connection_id":status[@"connection_id"],@"user_id":status[@"user_id"],
            @"confirm_admission_record":@YES}];
        [owner sendCanvas:@"tutor" fields:fields];
    }];
}
- (void)receiveGmailStatus:(NSDictionary *)result {
    NSString *phase = result[@"phase"];
    if ([self.gmailAction isEqual:@"followup-sender-status"]) {
        [self settleIndependentAccountStatus:@"" result:@{@"profile":@"gmail-followup-sender-status-v1",
            @"phase":phase,@"generation":result[@"generation"],
            @"email":[phase isEqual:@"connected"] ? result[@"email"] : NSNull.null}];
        return;
    }
    if ([phase isEqual:@"unconfigured"]) {
        [self settleGmailSenderPhase:phase message:@"Gmail sign-in has not been configured for this release."];return;
    }
    BOOL canConnect = [@[@"disconnected", @"consent-declined"] containsObject:phase];
    BOOL signInPending = [@[@"awaiting-consent", @"exchanging"] containsObject:phase];
    BOOL cancelSignIn = [self.gmailAction isEqual:@"cancel-sign-in"];
    if ([self.gmailAction isEqual:@"status"] || ([self.gmailAction isEqual:@"connect"] && !canConnect) ||
        (cancelSignIn && !signInPending)) {
        NSString *email = result[@"email"] == NSNull.null ? @"" : result[@"email"];
        BOOL savedPossible = NO;
#ifdef CANVAS_SIGNED_STORAGE
        savedPossible = self.canvasStorageOwner && self.canvasStorageChannel;
#endif
        if ([phase isEqual:@"expired"]) [self settleGmailSenderPhase:phase message:savedPossible ?
            @"Gmail connection expired. If it was saved, use Saved Gmail sign-ins to resume it. Otherwise disconnect locally and sign in again." :
            @"Gmail connection expired. Disconnect locally before signing in again."];
        else if ([phase isEqual:@"connected"]) [self settleGmailSenderPhase:phase message:[@"Gmail connected as " stringByAppendingString:email]];
        else if ([phase isEqual:@"disconnected"]) [self settleGmailSenderPhase:phase message:@"Gmail is disconnected."];
        else if ([phase isEqual:@"consent-declined"])
            [self settleGmailSenderPhase:phase message:@"Google sign-in was declined. Choose Connect Gmail to try again."];
        else [self settleGmailSenderPhase:phase message:@"Finish Gmail sign-in in your browser, then ask for Gmail status."];
        return;
    }
    BOOL disconnect = [self.gmailAction isEqual:@"disconnect"] || cancelSignIn;
    if (!self.window || self.window.attachedSheet) {
        [self canvasSettled:@"Gmail connection review is unavailable."];return;
    }
    if (disconnect && [phase isEqual:@"disconnected"]) {
        [self canvasSettled:@"Gmail is disconnected."];return;
    }
    NSNumber *reviewedOwner = self.canvasOwner;
    NSAlert *alert = [NSAlert new];
    BOOL pendingConsent = disconnect && signInPending;
    if (pendingConsent) {
        alert.messageText = @"Cancel Gmail sign-in?";
        alert.informativeText = @"VANCE will close the pending sign-in request.";
        [alert addButtonWithTitle:@"Cancel sign-in"];
    } else if (disconnect) {
        alert.messageText = @"Disconnect Gmail locally?";
        NSString *email = result[@"email"] == NSNull.null ? nil : result[@"email"];
        alert.informativeText = email ? [NSString stringWithFormat:@"VANCE will clear the Gmail session for %@ on this Mac.", email] :
            @"VANCE will clear its current Gmail session on this Mac.";
        [alert addButtonWithTitle:@"Disconnect Gmail"];
    } else {
        alert.messageText = @"Connect Gmail for sending?";
        alert.informativeText = @"Google sign-in opens in your browser. VANCE asks to identify the account and send messages you approve. The session stays in memory and can renew when you start a new email review.";
        [alert addButtonWithTitle:@"Open Google sign-in"];
    }
    [alert addButtonWithTitle:pendingConsent ? @"Keep signing in" : @"Cancel"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasConnectReply) return;
        owner.canvasSheet = nil;
        if (response != NSAlertFirstButtonReturn) { [owner canvasSettled:@"Gmail review canceled."];return; }
        if (![reviewedOwner isEqual:owner.canvasOwner]) {
            [owner canvasSettled:@"The Gmail session changed. Review the request again."];
            return;
        }
        owner.gmailExpectedGeneration = result[@"generation"];
        NSMutableDictionary *fields = [@{@"generation":result[@"generation"], @"human_confirmed":@YES} mutableCopy];
        if (!disconnect && owner.gmailConnectProfessorOrigin) [fields addEntriesFromDictionary:owner.gmailConnectProfessorOrigin];
        NSString *operation = pendingConsent ? @"gmail-cancel-sign-in" : (disconnect ? @"gmail-disconnect" : @"gmail-begin");
        [owner sendCanvas:operation fields:fields];
    }];
}

- (void)settleGoogleCalendarPhase:(NSString *)phase message:(NSString *)message {
    if ([self.googleCalendarAction isEqual:@"status"]) {
        [self settleIndependentAccountStatus:message result:@{@"profile":@"calendar-connection-status-v1",@"phase":phase,@"message":message}];
        return;
    }
    PageReply *reply = self.canvasConnectReply;
    self.canvasConnectReply = nil;
    [self canvasSettled:message];
    [reply resolve:@{@"profile":@"calendar-connection-status-v1", @"phase":phase, @"message":message}];
}

- (NSTimeInterval)calendarDateClock { return NSProcessInfo.processInfo.systemUptime; }

- (void)reviewCalendarDateExclusion:(NSDictionary *)body reply:(void (^)(id, NSString *))replyHandler {
    NSDictionary *review=self.calendarDateReview;
    NSDictionary *interval=body[@"work_exclusion"];
    NSTimeInterval age=[self calendarDateClock]-self.calendarDateReviewedAt;
    if (!review || ![review[@"calendar_receipt"] isEqual:body[@"calendar_date_receipt"]] ||
        !keys(interval,@[@"start",@"end"]) || ![review[@"intervals"] containsObject:interval] ||
        !(age>=0 && age<120) || !self.window || self.window.attachedSheet || self.failed || self.quitting ||
        self.canvasRequest || self.canvasSession || self.canvasPageReply || self.canvasConnectReply) {
        replyHandler(nil,@"The reviewed Calendar interval is unavailable.");return;
    }
    self.calendarDateReview=nil;
    NSTimeInterval reviewedAt=self.calendarDateReviewedAt;
    PageReply *pending=[PageReply new];
    pending.reply=^(id value){replyHandler(value ?: NSNull.null,nil);};
    self.canvasConnectReply=pending;
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Use this busy time in one local plan?";
    NSDateFormatter *local=[NSDateFormatter new];
    local.timeZone=[NSTimeZone timeZoneWithName:review[@"zone"]];
    local.dateFormat=@"HH:mm z";
    NSString *first=[local stringFromDate:canvasLocalMinuteDate(interval[@"start"])];
    NSString *last=[local stringFromDate:canvasLocalMinuteDate(interval[@"end"])];
    alert.informativeText=[NSString stringWithFormat:
        @"%@ · Primary calendar\n%@ · %@\n%@ to %@\n%@ to %@\nVANCE will keep flexible work outside these times for one proposal. Fixed commitments stay in place.",
        review[@"account"],review[@"day"],review[@"zone"],first,last,interval[@"start"],interval[@"end"]];
    [alert addButtonWithTitle:@"Preview plan"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || owner.canvasConnectReply!=pending) return;
        owner.canvasSheet=nil;
        NSTimeInterval current=[owner calendarDateClock]-reviewedAt;
        if (response!=NSAlertFirstButtonReturn || !(current>=0 && current<120)) {
            [owner canvasSettled:@"Calendar plan review canceled or expired."];return;
        }
        owner.canvasOwner=review[@"owner"];
        NSDictionary *fields=@{@"generation":review[@"generation"],@"calendar_receipt":review[@"calendar_receipt"],
            @"day":review[@"day"],@"zone":review[@"zone"],@"calendar_window":review[@"calendar_window"],
            @"work_exclusion":[interval copy],@"human_confirmed":@YES};
        owner.calendarDatePending=fields;
        [owner sendCanvas:@"calendar-plan-date-exclusion" fields:fields];
    }];
}

- (void)reviewGoogleCalendarChanges:(NSDictionary *)status savedWindow:(NSDictionary *)savedWindow {
    NSString *action = self.googleCalendarAction;
    NSString *email = savedWindow ? self.googleCalendarEmail : status[@"email"];
    NSNumber *generation = savedWindow ? self.googleCalendarGeneration : status[@"generation"];
    BOOL workspace = self.googleCalendarChangeWorkspace;
    BOOL begin = [action isEqual:@"change-begin"];
    BOOL retain = [action isEqual:@"change-retain"];
    BOOL restoreSaved = [action isEqual:@"change-restore-saved"];
    BOOL restore = restoreSaved || [action isEqual:@"change-restore"];
    BOOL removeSaved = [action isEqual:@"change-delete-saved"];
    BOOL remove = removeSaved || [action isEqual:@"change-delete-retained"];
    BOOL usesDay = googleCalendarChangeUsesDay(action);
    BOOL connected = savedWindow || ([status[@"phase"] isEqual:@"connected"] &&
        (!workspace || [status[@"granted_purposes"] containsObject:@"calendar-read"]));
    if ([action isEqual:@"change-retained-status"] || (restoreSaved && !savedWindow)) {
        if (!connected || !self.canvasOwner || !self.runtimeURL) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-unavailable"}];return;
        }
        self.googleCalendarGeneration = generation;
        self.googleCalendarEmail = email;
        [self sendCanvas:(workspace ? @"workspace-calendar-change-retained-status" : @"calendar-change-retained-status")
                  fields:@{@"generation":generation}];
        return;
    }
    NSDictionary *previous = workspace ? self.workspaceCalendarChanges : self.googleCalendarChanges;
    BOOL sameOwner = previous && [previous[@"owner"] isEqual:self.canvasOwner] &&
        [previous[@"account"] isEqual:email] && [previous[@"generation"] isEqual:generation] &&
        [previous[@"runtime"] isEqual:self.runtimeURL];
    if (!sameOwner) {
        if (workspace) self.workspaceCalendarChanges = nil; else self.googleCalendarChanges = nil;
    }
    if ((!connected && !remove) || !self.canvasOwner || (!usesDay && !sameOwner && !removeSaved && !restoreSaved) || !self.window || self.window.attachedSheet) {
        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-unavailable"}];return;
    }
    NSTimeZone *zone = self.googleCalendarChangeZone ?
        [NSTimeZone timeZoneWithName:self.googleCalendarChangeZone] : NSTimeZone.systemTimeZone;
    if (!zone || (self.googleCalendarChangeZone && ![zone.name isEqual:self.googleCalendarChangeZone])) {
        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"invalid-day"}];return;
    }
    NSDate *now = NSDate.date;
    NSDictionary *window = savedWindow ?: (usesDay ? googleCalendarCivilDay(self.googleCalendarDay, zone, now) :
        removeSaved ? @{} : previous[@"window"]);
    if (!window && (restore || remove)) {
        NSCalendar *calendar = [[NSCalendar alloc] initWithCalendarIdentifier:NSCalendarIdentifierGregorian];
        calendar.timeZone = zone;
        NSDate *previousDate = [calendar dateByAddingUnit:NSCalendarUnitDay value:-1 toDate:now options:0];
        window = googleCalendarCivilDay(self.googleCalendarDay, zone, previousDate);
    }
    if (!window) {
        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"invalid-day"}];return;
    }
    NSAlert *alert = [NSAlert new];
    if (begin) {
        alert.messageText = @"Keep a temporary baseline for this Calendar date?";
    } else if ([action isEqual:@"change-refresh"]) {
        alert.messageText = @"Read this Calendar date again and compare changes?";
    } else if ([action isEqual:@"change-pause"]) {
        alert.messageText = @"Pause this temporary Calendar review?";
    } else if ([action isEqual:@"change-resume"]) {
        alert.messageText = @"Resume this temporary Calendar review?";
    } else if (retain) alert.messageText = @"Keep this Calendar baseline on this Mac for 24 hours?";
    else if (restore) alert.messageText = @"Resume this saved Calendar baseline?";
    else if (removeSaved) alert.messageText = @"Delete saved Calendar review from this profile?";
    else if (remove) alert.messageText = @"Delete the retained Calendar baseline for this date?";
    else alert.messageText = @"Clear this temporary Calendar review?";
    NSString *purpose = retain ?
        @"Keep only event fingerprints in the app’s local state. No event text or credentials are stored. This action does not read Calendar. Any previous saved baseline for this account is replaced. Expired records are removed from active local storage while VANCE runs or the next time it opens. Existing backups are separate." :
        restore ? @"Use the saved baseline for this account and exact window. Any later Calendar read needs separate approval." :
        remove ? @"Remove the saved baseline for this connector and date from this local profile, even if its account is disconnected. Existing backups are separate." :
        @"Reads require approval. Only event fingerprints are kept in this session for up to five minutes. The comparison shows counts.";
    alert.informativeText = [NSString stringWithFormat:
        @"%@ · Primary calendar · %@ in %@\n%@ to %@\n%@",
        remove ? @"This local profile" : email,window[@"requested_day"],window[@"day_zone"],window[@"start"],window[@"end"],purpose];
    if (restoreSaved || (!removeSaved && !window[@"requested_day"])) alert.informativeText = [NSString stringWithFormat:
        @"%@ · %@ primary calendar\n%@ to %@\n%@", email,workspace ? @"Workspace" : @"Standalone",
        window[@"start"],window[@"end"],purpose];
    if (removeSaved) alert.informativeText = [NSString stringWithFormat:
        @"%@ Calendar · This local profile\nDelete its saved baseline and clear its temporary change review. Existing backups are separate.",
        workspace ? @"Workspace" : @"Standalone"];
    [alert addButtonWithTitle:removeSaved ? @"Delete saved review" : begin ? @"Read and remember briefly" :
        [action isEqual:@"change-refresh"] ? @"Read and compare" : @"Confirm"];
    [alert addButtonWithTitle:@"Cancel"];
    PageReply *pending = self.canvasConnectReply;
    NSNumber *reviewedOwner = self.canvasOwner;
    NSString *reviewedRuntime = self.runtimeURL;
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || owner.canvasConnectReply != pending) return;
        if (![owner.canvasOwner isEqual:reviewedOwner] || ![owner.runtimeURL isEqual:reviewedRuntime]) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-unavailable"}];return;
        }
        owner.canvasSheet = nil;
        if (response != NSAlertFirstButtonReturn) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];return;
        }
        if (begin) {
            if (workspace) owner.workspaceCalendarChanges = nil; else owner.googleCalendarChanges = nil;
        }
        owner.googleCalendarGeneration = generation;
        owner.googleCalendarEmail = remove ? @"This local profile" : email;
        owner.googleCalendarWindow = window;
        NSMutableDictionary *fields = [@{@"generation":generation, @"human_confirmed":@YES} mutableCopy];
        if (usesDay || restoreSaved) {
            fields[@"start"] = window[@"start"];
            fields[@"end"] = window[@"end"];
        }
        NSString *prefix = workspace ? @"workspace-calendar-" : @"calendar-";
        if (restoreSaved) fields[@"retained_version"] = window[@"retained_version"];
        [owner sendCanvas:[prefix stringByAppendingString:restoreSaved ? @"change-restore" : action] fields:fields];
    }];
}

- (void)reviewCalendarAvailability:(NSDictionary *)status {
    BOOL workspace = self.googleCalendarChangeWorkspace;
    NSString *phase = status[@"phase"];
    if ([@[@"disconnected", @"expired", @"consent-declined"] containsObject:phase ?: @""]) {
        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"availability-connect-required"}];
        return;
    }
    if (![phase isEqual:@"connected"] ||
        (workspace && ![status[@"granted_purposes"] containsObject:@"calendar-read"]) ||
        !self.window || self.window.attachedSheet) {
        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"availability-unavailable"}];
        return;
    }
    NSNumber *reviewedOwner = self.canvasOwner;
    NSString *reviewedRuntime = self.runtimeURL;
    PageReply *pending = self.canvasConnectReply;
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Refresh primary calendar availability for one hour?";
    alert.informativeText = [NSString stringWithFormat:
        @"%@ · %@ primary calendar\nWhile this app session runs, read the next 24 hours now and every 15 minutes for up to one hour. This reads regular events, focus time, and out of office. Only blocking intervals stay in app memory. Event titles stay in Google Calendar. You can pause anytime.",
        status[@"email"], workspace ? @"Workspace" : @"Standalone"];
    [alert addButtonWithTitle:@"Start availability refresh"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || owner.canvasConnectReply != pending) return;
        owner.canvasSheet = nil;
        if (![reviewedOwner isEqual:owner.canvasOwner] || ![reviewedRuntime isEqual:owner.runtimeURL]) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"availability-unavailable"}];
            return;
        }
        if (response != NSAlertFirstButtonReturn) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];
            return;
        }
        [owner sendCanvas:workspace ? @"workspace-calendar-availability-start" : @"calendar-availability-start"
                   fields:@{@"generation":status[@"generation"], @"email":status[@"email"], @"human_confirmed":@YES}];
    }];
}

- (void)receiveGoogleCalendarStatus:(NSDictionary *)result {
    NSString *phase = result[@"phase"], *action = self.googleCalendarAction;
    BOOL connected = [phase isEqual:@"connected"];
    NSString *email = result[@"email"] == NSNull.null ? nil : result[@"email"];
    if ([phase isEqual:@"unconfigured"]) {
        [self settleGoogleCalendarPhase:phase message:@"Google Calendar is unavailable in this release."];return;
    }
    if ([action isEqual:@"availability-start"]) {
        [self reviewCalendarAvailability:result];return;
    }
    if (googleCalendarChangeAction(action)) {
        [self reviewGoogleCalendarChanges:result savedWindow:nil];return;
    }
    BOOL dated = [action isEqual:@"read-day"];
    BOOL read = dated || [action isEqual:@"read"];
    BOOL signInPending = [@[@"awaiting-consent", @"exchanging"] containsObject:phase];
    BOOL disconnect = [action isEqual:@"disconnect"] || ([action isEqual:@"cancel-sign-in"] && signInPending);
    BOOL connect = [action isEqual:@"connect"] && [@[@"disconnected", @"consent-declined", @"expired"] containsObject:phase];
    if ((!connect && !disconnect && !read) || (read && !connected) ||
        (disconnect && [phase isEqual:@"disconnected"])) {
        if (connected) [self settleGoogleCalendarPhase:phase message:[@"Google Calendar connected as " stringByAppendingString:email]];
        else if ([phase isEqual:@"expired"]) [self settleGoogleCalendarPhase:phase message:@"Google Calendar access expired. Connect Google Calendar to sign in again."];
        else if ([phase isEqual:@"consent-declined"]) [self settleGoogleCalendarPhase:phase message:@"Google Calendar consent was declined. You can reconnect or continue without Calendar."];
        else if ([phase isEqual:@"disconnected"]) [self settleGoogleCalendarPhase:phase message:@"Google Calendar is disconnected."];
        else [self settleGoogleCalendarPhase:phase message:@"Finish Google Calendar sign-in in your browser."];
        return;
    }
    if (!self.window || self.window.attachedSheet) {
        [self canvasSettled:@"Google Calendar review is unavailable."];return;
    }
    NSDictionary *day = dated ? googleCalendarCivilDay(self.googleCalendarDay,NSTimeZone.systemTimeZone,NSDate.date) : nil;
    if (dated && !day) {
        [self settleGoogleCalendarPhase:phase message:@"Choose a valid date from today through the next six days on this Mac."];return;
    }
    BOOL workFit=self.canvasAssignment[@"assignment_work_fit_ticket"]!=nil;
    NSString *workDeadline=workFit ? self.canvasAssignment[@"deadline"] : nil;
    BOOL pendingConsent = disconnect && signInPending;
    NSAlert *alert = [NSAlert new];
    alert.messageText = workFit ? @"Read Google Calendar up to this planning deadline?" :
        dated ? @"Read this day from Google Calendar?" :
        read ? @"Read the next 24 hours from Google Calendar?" :
        (pendingConsent ? @"Cancel Google Calendar sign-in?" : disconnect ? @"Disconnect Google Calendar locally?" : @"Connect Google Calendar for reading?");
    NSString *operation = read ? @"calendar-read-primary" :
        (pendingConsent ? @"calendar-cancel-sign-in" : disconnect ? @"calendar-disconnect" : @"calendar-begin");
    NSMutableDictionary *fields = [@{@"generation":result[@"generation"], @"human_confirmed":@YES} mutableCopy];
    if (read) {
        if (self.messagesCalendarToken) {
            fields[@"messages_calendar_token"]=self.messagesCalendarToken;
            if (day) fields[@"messages_calendar_zone"]=day[@"day_zone"];
        }
        NSISO8601DateFormatter *formatter = [NSISO8601DateFormatter new];
        formatter.timeZone = [NSTimeZone timeZoneForSecondsFromGMT:0];
        NSDate *start = [NSDate date];
        fields[@"start"] = day ? day[@"start"] : [formatter stringFromDate:start];
        if (workFit && [canvasLocalMinuteDate(workDeadline) timeIntervalSinceDate:start]<=0) {
            [self canvasSettled:@"The assignment deadline has passed."];return;
        }
        fields[@"end"] = day ? day[@"end"] : (workDeadline ?: [formatter stringFromDate:[start dateByAddingTimeInterval:86400]]);
        NSString *scope=day ? [NSString stringWithFormat:@"\n%@ in this Mac’s time zone (%@).",day[@"requested_day"],day[@"day_zone"]] : @"";
        NSString *purpose=workFit ? [NSString stringWithFormat:
            @"Read one page of events to compare busy times with this Canvas assignment (course %@, assignment %@).",
            self.canvasWorkFitReceipt[@"course_id"], self.canvasWorkFitReceipt[@"assignment_id"]] :
            @"Read one page of event titles and times for this chat.";
        alert.informativeText = [NSString stringWithFormat:
            @"%@ · Primary calendar%@\n%@ to %@\n%@", email,scope,fields[@"start"],fields[@"end"],purpose];
    } else {
        alert.informativeText = pendingConsent ? @"VANCE will close the pending sign-in request." :
            disconnect ? (email ? [NSString stringWithFormat:@"Clear the Google Calendar session for %@ on this Mac.", email] :
                          @"Clear this Google Calendar session on this Mac.") :
            @"Google asks to identify the account and allow read-only access to events on calendars it owns. This build reads only the primary calendar after a separate review.";
    }
    [alert addButtonWithTitle:read ? @"Read primary calendar" : (pendingConsent ? @"Cancel sign-in" : disconnect ? @"Disconnect" : @"Open Google sign-in")];
    [alert addButtonWithTitle:pendingConsent ? @"Keep signing in" : @"Cancel"];
    NSNumber *reviewedOwner = self.canvasOwner;
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasConnectReply) return;
        owner.canvasSheet = nil;
        if (response != NSAlertFirstButtonReturn) {
            if (workFit) {
                PageReply *pending=owner.canvasConnectReply;
                owner.canvasConnectReply=nil;
                [owner canvasSettled:@"Google Calendar review canceled."];
                [pending resolve:@{@"profile":@"canvas-assignment-work-fit-status-v1", @"status":@"calendar-read-declined"}];
            } else {
                [owner canvasSettled:@"Google Calendar review canceled."];
            }
            return;
        }
        if (disconnect && ![reviewedOwner isEqual:owner.canvasOwner]) {
            [owner canvasSettled:@"The Google Calendar session changed. Review the request again."];return;
        }
        owner.googleCalendarGeneration = fields[@"generation"];
        if (read) {
            owner.googleCalendarWindow = day ?: @{@"start":fields[@"start"], @"end":fields[@"end"]};
            owner.googleCalendarEmail = email;
        }
        if (workFit) {
            fields[@"busy_only"]=@YES;
            owner.canvasWorkFitPendingRead=[fields copy];
            [owner sendCanvas:@"status" fields:@{}];
        } else [owner sendCanvas:operation fields:fields];
    }];
}

- (void)settleGmailInboxPhase:(NSString *)phase message:(NSString *)message {
    if ([self.gmailInboxAction isEqual:@"status"]) {
        [self settleIndependentAccountStatus:message result:@{@"profile":@"inbox-connection-status-v1",@"phase":phase,@"message":message}];
        return;
    }
    PageReply *reply = self.canvasConnectReply;
    self.canvasConnectReply = nil;
    [self canvasSettled:message];
    [reply resolve:@{@"profile":@"inbox-connection-status-v1", @"phase":phase, @"message":message}];
}

- (void)cancelGmailLabelReview {
    NSWindow *sheet=self.canvasSheet;
    self.canvasSheet=nil;
    if(sheet.sheetParent)[sheet.sheetParent endSheet:sheet returnCode:NSModalResponseCancel];
    if (!self.gmailLabelReview || !self.gmailInboxGeneration || !self.runtimeURL || self.failed || self.quitting) {
        [self canvasSettled:@"Gmail label review closed."];return;
    }
    NSString *operation = gmailLabelOperation(@"inbox-cancel-label", self.workspaceAction);
    if ([self.canvasOperation isEqual:operation]) return;
    self.canvasRequest=0;
    [self sendCanvas:operation fields:@{@"generation":self.gmailInboxGeneration,
        @"review":self.gmailLabelReview}];
}
- (NSPopUpButton *)gmailLabelPicker:(NSArray<NSString *> *)names {
    NSPopUpButton *choices=[[NSPopUpButton alloc] initWithFrame:NSMakeRect(0,0,270,28) pullsDown:NO];
    NSString *placeholder=@"Select a label";
    while ([names containsObject:placeholder]) placeholder=[placeholder stringByAppendingString:@"…"];
    [choices addItemWithTitle:placeholder];
    for (NSString *name in names) [choices addItemWithTitle:name];
    [choices selectItemAtIndex:0];
    return choices;
}
- (void)chooseGmailLabel:(NSDictionary *)result {
    if (!self.canvasConnectReply || !self.gmailLabelReview || !self.gmailInboxEmail ||
        !self.window || self.window.attachedSheet || ![result[@"names"] count]) {
        [self cancelGmailLabelReview];return;
    }
    NSArray *names=result[@"names"];
    NSString *requested=self.gmailRequestedLabel;
    NSUInteger preselected=requested ? [names indexOfObject:requested] : NSNotFound;
    NSString *hint=!requested ? @"" : preselected==NSNotFound ?
        @" The requested label was not returned. Choose a label or cancel." :
        @" The requested label is selected. Review it before approving.";
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Preview headers from one Gmail label?";
    alert.informativeText=[NSString stringWithFormat:
        @"%@\nChoose one label. Show up to five sender and subject headers and receipt times in this chat. No bodies or attachments. Choose a label you keep free of financial messages.%@%@",
        self.gmailInboxEmail,[result[@"limited"] boolValue]?@" Some labels are not shown.":@"",hint];
    NSPopUpButton *choices=[self gmailLabelPicker:names];
    if (preselected!=NSNotFound) [choices selectItemAtIndex:(NSInteger)preselected+1];
    alert.accessoryView=choices;
    [alert addButtonWithTitle:@"Preview selected label"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    NSString *review=self.gmailLabelReview;
    NSNumber *reviewedOwner=self.canvasOwner;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        Shell *owner=weak;
        if(!owner || owner.canvasSheet!=alert.window || !owner.canvasConnectReply ||
            ![owner.gmailLabelReview isEqual:review])return;
        owner.canvasSheet=nil;
        NSInteger index=choices.indexOfSelectedItem-1;
        if (![reviewedOwner isEqual:owner.canvasOwner]) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"account-changed"}];return;
        }
        if(response!=NSAlertFirstButtonReturn || index<0 || (NSUInteger)index>=names.count) {
            [owner cancelGmailLabelReview];return;
        }
        owner.gmailLabelName=names[(NSUInteger)index];
        [owner sendCanvas:gmailLabelOperation(@"inbox-read-label", owner.workspaceAction) fields:@{@"generation":owner.gmailInboxGeneration,
            @"review":review,@"ticket":result[@"ticket"],@"index":@(index),@"human_confirmed":@YES}];
    }];
}
- (void)confirmGmailThreadHeaders:(NSDictionary *)status {
    NSDictionary *selection=self.gmailThreadPending;
    NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[selection[@"observed"] doubleValue];
    if (!selection || !self.canvasConnectReply || !self.window || self.window.attachedSheet ||
        ![status[@"phase"] isEqual:@"connected"] || ![status[@"generation"] isEqual:selection[@"generation"]] ||
        ![status[@"email"] isEqual:selection[@"email"]] || ![self.canvasOwner isEqual:selection[@"owner"]] ||
        ([selection[@"workspace"] boolValue] && ![status[@"granted_purposes"] containsObject:@"gmail-inbox"]) ||
        age<0 || age>120) {
        [self canvasSettled:@"Review a fresh Gmail inbox preview for this account."];return;
    }
    NSDictionary *row=selection[@"row"];
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Read headers in this Gmail thread?";
    alert.informativeText=[NSString stringWithFormat:
        @"%@\n%@\n%@\n%@\nRequest sender, subject, receipt time and Gmail mailbox labels for the selected thread. Threads with more than eight messages are withheld. No message bodies, attachments or sends.",
        selection[@"email"],row[@"from_header"]==NSNull.null?@"Sender header unavailable":row[@"from_header"],
        row[@"subject_header"]==NSNull.null?@"Subject unavailable":row[@"subject_header"],row[@"internal_date"]];
    [alert addButtonWithTitle:@"Read thread headers"];
    [alert addButtonWithTitle:@"Cancel"];
    self.canvasSheet=alert.window;
    __weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner=weak;
        if (!owner || owner.canvasSheet!=alert.window || owner.gmailThreadPending!=selection || !owner.canvasConnectReply) return;
        owner.canvasSheet=nil;
        if (response!=NSAlertFirstButtonReturn || ![owner.canvasOwner isEqual:selection[@"owner"]]) {
            [owner canvasSettled:@"Gmail thread review closed."];return;
        }
        NSTimeInterval elapsed=NSProcessInfo.processInfo.systemUptime-[selection[@"observed"] doubleValue];
        if (elapsed<0 || elapsed>=120) {
            [owner canvasSettled:@"Review a fresh Gmail inbox preview for this account."];return;
        }
        owner.gmailInboxGeneration=selection[@"generation"];
        NSString *operation=[selection[@"workspace"] boolValue] ?
            @"workspace-inbox-read-thread-headers" : @"inbox-read-thread-headers";
        [owner sendCanvas:operation fields:@{@"generation":selection[@"generation"],
            @"human_confirmed":@YES,@"thread_review":selection[@"review"],@"message_id":row[@"message_id"]}];
    }];
}

- (void)publishGmailThreadHeaders:(NSDictionary *)result selection:(NSDictionary *)selection {
    NSMutableArray *rows=[NSMutableArray array];
    for (NSDictionary *row in result[@"rows"]) {
        [rows addObject:@{@"from_header":row[@"from_header"],@"subject_header":row[@"subject_header"],
            @"internal_date":row[@"internal_date"],@"mailbox_state":row[@"mailbox_state"],
            @"selected":@([row[@"message_id"] isEqual:result[@"selected_message_id"]])}];
    }
    PageReply *reply=self.canvasConnectReply;
    self.canvasConnectReply=nil;
    if ([selection[@"workspace"] boolValue]) [self settleIndependentAccountStatus:@"" result:nil];
    else [self canvasSettled:@""];
    [reply resolve:@{@"profile":@"gmail-thread-header-preview-v1",@"account_label":selection[@"email"],@"rows":rows}];
}

- (void)receiveGmailInboxStatus:(NSDictionary *)result {
    NSString *phase = result[@"phase"], *action = self.gmailInboxAction;
    if ([action isEqual:@"read-thread"]) {[self confirmGmailThreadHeaders:result];return;}
    BOOL label = [action isEqual:@"read-label"] && [phase isEqual:@"connected"];
    BOOL sent = [action isEqual:@"read-sent-for-thread"];
    BOOL readForThread = (sent || [action isEqual:@"read-for-thread"]) && [phase isEqual:@"connected"];
    BOOL read = ([action isEqual:@"read"] && [phase isEqual:@"connected"]) || readForThread;
    BOOL signInPending = [@[@"awaiting-consent", @"exchanging"] containsObject:phase];
    BOOL disconnect = ([action isEqual:@"disconnect"] && ![@[@"disconnected", @"unconfigured"] containsObject:phase]) ||
        ([action isEqual:@"cancel-sign-in"] && signInPending);
    BOOL connect = [action isEqual:@"connect"] && [@[@"disconnected", @"consent-declined", @"expired"] containsObject:phase];
    NSString *email = result[@"email"] == NSNull.null ? nil : result[@"email"];
    if (!label && !read && !disconnect && !connect) {
        NSDictionary *messages = @{@"unconfigured":@"Gmail inbox preview is unavailable in this release.",
            @"connected": email ? [@"Gmail inbox connected as " stringByAppendingString:email] : @"Gmail inbox connected.",
            @"expired":@"Gmail inbox access expired. Connect Gmail inbox to sign in again.",
            @"disconnected":@"Gmail inbox is disconnected. Connect it to preview headers.",
            @"consent-declined":@"Gmail inbox consent was declined. You can reconnect or continue without inbox access."};
        [self settleGmailInboxPhase:phase message:messages[phase] ?: @"Finish Gmail sign-in in your browser."];
        return;
    }
    if (!self.window || self.window.attachedSheet) {
        [self canvasSettled:@"Gmail inbox review is unavailable."];return;
    }
    BOOL pendingConsent = disconnect && signInPending;
    NSAlert *alert = [NSAlert new];
    alert.messageText = label ? @"List your Gmail labels?" : read ? @"Preview up to five Gmail inbox messages?" :
        (pendingConsent ? @"Cancel Gmail inbox sign-in?" : disconnect ? @"Disconnect Gmail inbox locally?" : @"Connect Gmail for inbox previews?");
    alert.informativeText = label ? [NSString stringWithFormat:
        @"%@\nRead label names so you can choose one. VANCE will not list messages until you approve a label.",email] :
        read && sent ? [NSString stringWithFormat:
        @"%@\nRead sender, subject and receipt time from up to five entries in Gmail Sent. You can separately approve a header-only read of one selected thread.",email] :
        read ? [NSString stringWithFormat:
        @"%@\nShow sender, subject and receipt time in this chat. The inbox sample can include financial senders or subjects. Message bodies stay in Gmail.%@", email,
        readForThread ? @" You can separately approve a header-only read of one selected thread from this sample." : @""] :
        (pendingConsent ? @"VANCE will close the pending sign-in request." :
        disconnect ? (email ? [NSString stringWithFormat:@"Clear the Gmail inbox session for %@ on this Mac. To remove Google’s grant, use your Google Account settings.", email] :
                            @"Clear this inbox session on this Mac. To remove Google’s grant, use your Google Account settings.") :
        @"Google asks to identify this account and allow access to mailbox metadata. VANCE reads up to five inbox headers only after your separate approval. The connection is kept for this session.");
    [alert addButtonWithTitle:label ? @"List labels" : read ? @"Preview headers" : (pendingConsent ? @"Cancel sign-in" : disconnect ? @"Disconnect" : @"Open Google sign-in")];
    [alert addButtonWithTitle:pendingConsent ? @"Keep signing in" : @"Cancel"];
    BOOL workspaceThread=[@[@"preview-inbox-thread",@"preview-sent-thread"] containsObject:self.workspaceAction ?: @""];
    NSString *readOperation=workspaceThread ? @"workspace-inbox-thread-sample" : @"inbox-read-headers";
    NSString *operation = label ? gmailLabelOperation(@"inbox-list-labels", self.workspaceAction) : read ? readOperation : (pendingConsent ? @"inbox-cancel-sign-in" : disconnect ? @"inbox-disconnect" : @"inbox-begin");
    NSNumber *reviewedOwner = self.canvasOwner;
    self.canvasSheet = alert.window;
    __weak Shell *weak = self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
        Shell *owner = weak;
        if (!owner || owner.canvasSheet != alert.window || !owner.canvasConnectReply) return;
        owner.canvasSheet = nil;
        if ((label || disconnect || readForThread) && ![reviewedOwner isEqual:owner.canvasOwner]) {
            [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"account-changed"}];return;
        }
        if (response != NSAlertFirstButtonReturn) {
            if ([owner.workspaceAction isEqual:@"preview-inbox-label"])
                [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];
            else [owner canvasSettled:@"Gmail inbox review canceled."];
            return;
        }
        owner.gmailInboxGeneration = result[@"generation"];
        owner.gmailInboxEmail = (read || label) ? email : nil;
        NSMutableDictionary *fields=[@{@"generation":result[@"generation"], @"human_confirmed":@YES} mutableCopy];
        if (label) {
            owner.gmailLabelReview=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            fields[@"review"]=owner.gmailLabelReview;
        }
        if (readForThread) {
            owner.gmailThreadReview=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            fields[@"thread_review"]=owner.gmailThreadReview;
            if (sent) fields[@"thread_folder"]=@"sent";
        }
        [owner sendCanvas:operation fields:fields];
    }];
}

- (BOOL)openGmailAuthorization:(NSURL *)url {
    return [NSWorkspace.sharedWorkspace openURL:url];
}
- (void)receiveCanvas:(NSDictionary *)packet {
    if(!keys(packet,@[@"profile",@"id",@"op",@"owner_generation",@"ok",@"result",@"reason"]) ||
       !integer(packet[@"id"]) || [packet[@"id"] compare:@1]==NSOrderedAscending ||
       [packet[@"id"] compare:@(self.sequence)]==NSOrderedDescending){[self unavailable];return;}
    if([packet[@"id"] integerValue]!=self.canvasRequest)return; // Retired request, including Stop/Close.
    NSString *op=self.canvasOperation;
    self.canvasRequest=0;self.canvasOperation=nil;
    BOOL unbound = [@[@"context", @"institutions", @"discord-begin", @"discord-check", @"discord-cancel", @"discord-install-begin", @"discord-install-check"] containsObject:op];
    id expectedOwner = unbound ? NSNull.null : (self.canvasOwner ?: NSNull.null);
    if(![packet[@"op"] isEqual:op] || ![packet[@"owner_generation"] isEqual:expectedOwner] ||
       !boolean(packet[@"ok"])){[self unavailable];return;}
    if(![packet[@"ok"] boolValue]){
        if(packet[@"result"]!=NSNull.null || ![@[@"busy",@"auth-unavailable"] containsObject:packet[@"reason"]]){[self unavailable];return;}
        if ([@[@"institutions", @"choose-institution"] containsObject:op]) {
            self.pendingInstitutionKey = nil;
            self.pendingCanvasRetentionReopen = nil;
            self.canvasOwner = nil;
            self.startButton.enabled = YES;
            [self setStatusText:@"Canvas school setup could not be confirmed. Start again to review."];
            return;
        }
        if([op isEqual:@"callback"]){[self sendCanvas:@"cancel" fields:@{@"generation":self.canvasGeneration}];return;}
        if (smsOperation(op) || ([op isEqual:@"context"] && (self.smsDraftForReview || self.smsSetupPending))) {
            [self settleSMSReply:[op isEqual:@"sms-send"] ? @"texting-outcome-unknown" : @"texting-refused"];return;
        }
        if ([op isEqual:@"gmail-send"]) {
            [self settleGmailDraft:@"outcome-unknown" message:@"Gmail send could not be confirmed. Check Sent before trying again." receipt:nil];return;
        }
        if (canvasLocalAssignmentOperation(op)) {
            [self canvasSettled:@"The saved assignment result could not be confirmed. Open the list again before retrying."];return;
        }
        if ([op isEqual:@"assignment-retention-confirm"] && self.canvasRetentionRequest) {
            [self sendCanvas:@"assignment-retention-receipt" fields:self.canvasRetentionRequest];return;
        }
        if ([op isEqual:@"assignment-retention-receipt"]) {
            [self canvasSettled:@"The assignment save could not be confirmed."];return;
        }
        if ([op isEqual:@"discover-calendar"]) { [self settleCalendar:nil preserveDraft:YES];return; }
        if ([op isEqual:@"inspect-syllabus-file"]) { [self settleSyllabusFile:nil];return; }
#ifdef CANVAS_REVIEWED_PDF
        if ([op isEqual:@"read-syllabus-pdf"]) { [self settleSyllabusFile:self.canvasPDFMetadata];return; }
#endif
        if ([op isEqual:@"gmail-recorded-outcome"]) {
            [self settleGmailDraft:@"gmail-outcome-unavailable"
                message:@"The local Gmail outcome could not be checked. Check Sent before trying again." receipt:nil];return;
        }
        if (gmailReviewOperation(op)) {
            [self settleGmailDraft:@"review-unavailable" message:@"Gmail review unavailable. Check the Canvas and Gmail connections." receipt:nil];return;
        }
        if ([op isEqual:@"messages-professor-release"] && self.messagesProfessorDraftResult) {
            NSDictionary *draftResult=self.messagesProfessorDraftResult;
            PageReply *pending=self.canvasPageReply;
            self.canvasPageReply=nil;
            [self canvasSettled:@""];
            [pending resolve:draftResult];
            return;
        }
        if ([op isEqual:@"messages-calendar-outcome"] ||
            ([op isEqual:@"context"] && [self.messagesRouteAction isEqual:@"calendar-outcome"])) {
            [self settleMessagesReview:@{@"status":@"unavailable"}];return;
        }
        if ([op isEqual:@"messages-calendar-confirm"]) {
            [self settleMessagesReview:@{@"status":@"outcome-unknown"}];return;
        }
        if ([op isEqual:@"messages-calendar-draft"] ||
            ([op isEqual:@"context"] && [self.messagesRouteAction isEqual:@"calendar-reply"])) {
            [self settleMessagesReview:@{@"status":@"refused"}];return;
        }
        if ([op hasPrefix:@"messages-voice-"] ||
            ([op isEqual:@"context"] && [self.messagesRouteAction hasPrefix:@"voice-"])) {
            [self settleMessagesReview:@{@"phase":@"unavailable"}];return;
        }
        if ([op isEqual:@"messages-professor-claim"] ||
            ([op isEqual:@"context"] && (self.messagesProfessorClaimPending || self.messagesProfessorCheckToken ||
                                        self.messagesRouteAction)) ||
            [@[@"messages-professor-check",@"messages-professor-release",@"messages-route-status",@"messages-route-resume",@"messages-route-pause",@"messages-calendar-request"] containsObject:op ?: @""]) {
            [self canvasSettled:@"No Apple Messages professor request is available to review."];return;
        }
        if (canvasStorageOperation(op)) {
            [self canvasSettled:CanvasStorageOutcomeUnconfirmed];return;
        }
        if (gmailStorageOperation(op)) {
            [self canvasSettled:[op isEqual:@"gmail-storage-status"] ? @"Saving Gmail sign-ins is unavailable in this release." :
                @"Saved Gmail sign-in outcome is unconfirmed. Check Saved Gmail before retrying."];return;
        }
        if (workspaceLabelOperation(op) || workspaceThreadOperation(op)) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-unavailable"}];return;
        }
        if ([op isEqual:@"inbox-cancel-sign-in"]) {
            [self canvasSettled:@"Gmail inbox sign-in changed or could not be canceled. Check the connection status."];return;
        }
        if (gmailInboxOperation(op)) {
            NSString *message = [op isEqual:@"inbox-read-label"] ?
                @"Gmail could not complete this label preview. Check the inbox account and choose the label again." :
                @"Gmail inbox request unavailable.";
            [self canvasSettled:message];return;
        }
        if ([@[@"discord-begin",@"discord-check",@"discord-cancel",@"discord-install-begin",@"discord-install-check"] containsObject:op]) {
            [self canvasSettled:@"Discord setup is unavailable."];return;
        }
        if ([@[@"workspace-calendar-read", @"workspace-inbox-read-headers"] containsObject:op]) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-unavailable"}];
            return;
        }
        if (googleCalendarAvailabilityOperation(op) ||
            (googleCalendarAvailabilityAction(self.googleCalendarAction) &&
             [@[@"context",@"workspace-status",@"calendar-status"] containsObject:op ?: @""])) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"availability-unavailable"}];return;
        }
        if (googleCalendarChangeOperation(op) ||
            (googleCalendarChangeAction(self.googleCalendarAction) &&
             [op isEqual:self.googleCalendarChangeWorkspace ? @"workspace-status" : @"calendar-status"])) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-unavailable"}];
            return;
        }
        if ([op isEqual:@"workspace-cancel-sign-in"]) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"sign-in-changed"}];return;
        }
        if ([op hasPrefix:@"workspace-"] || ([op isEqual:@"context"] && self.workspaceAction)) {
            [self canvasSettled:@"Google Workspace request is unavailable."];return;
        }
        if ([op isEqual:@"calendar-cancel-sign-in"]) {
            [self canvasSettled:@"Google Calendar sign-in changed or could not be canceled. Check the connection status."];return;
        }
        if (googleCalendarOperation(op)) {
            NSString *message = [op isEqual:@"calendar-read-primary"] && [self.googleCalendarAction isEqual:@"read-day"] ?
                @"Google Calendar could not complete the reviewed day read. Check the connected account, then review the date again." :
                @"Google Calendar request unavailable.";
            [self canvasSettled:message];return;
        }
        if ([op isEqual:@"gmail-cancel-sign-in"]) {
            [self canvasSettled:@"Gmail sign-in changed or could not be canceled. Check Gmail status."];return;
        }
        [self canvasSettled:gmailOperation(op) ? @"Gmail connection unavailable." : @"Canvas connection unavailable."];return;
    }
    NSDictionary *result=packet[@"result"];
#ifdef IMPERIUM_DISCORD_OAUTH
    if ([@[@"discord-begin",@"discord-check",@"discord-cancel",@"discord-install-begin",@"discord-install-check"] containsObject:op]) {
        if (packet[@"reason"] != NSNull.null) { [self unavailable];return; }
        if (![result isKindOfClass:NSDictionary.class]) { [self unavailable];return; }
        NSString *phase = result[@"phase"];
        if ([op isEqual:@"discord-begin"]) {
            if (!keys(result,@[@"phase",@"authorization_url"]) || ![phase isEqual:@"awaiting-consent"] ||
                ![result[@"authorization_url"] isKindOfClass:NSString.class]) { [self unavailable];return; }
            NSString *target = result[@"authorization_url"];
            NSURLComponents *parts = canvasPattern(target, @"\\A[!-~]+\\z", 4096) ?
                [NSURLComponents componentsWithString:target] : nil;
            NSMutableDictionary *query = [NSMutableDictionary dictionary];
            for (NSURLQueryItem *item in parts.queryItems) {
                if (!item.value || query[item.name]) break;
                query[item.name] = item.value;
            }
            NSURLComponents *callback = [NSURLComponents componentsWithString:query[@"redirect_uri"] ?: @""];
            if (![target hasPrefix:@"https://discord.com/oauth2/authorize?"] || parts.fragment ||
                parts.queryItems.count != 7 || query.count != 7 ||
                !canvasPattern(query[@"client_id"], @"\\A[1-9][0-9]{16,19}\\z", 20) ||
                !canvasPattern(query[@"state"], @"\\A[A-Za-z0-9_-]{43}\\z", 43) ||
                ![query[@"response_type"] isEqual:@"code"] || ![query[@"integration_type"] isEqual:@"1"] ||
                ![query[@"prompt"] isEqual:@"consent"] ||
                ![[query[@"scope"] stringByReplacingOccurrencesOfString:@"+" withString:@" "] isEqual:@"identify applications.commands"] ||
                ![callback.scheme isEqual:@"https"] || !callback.host.length || callback.user ||
                callback.password || callback.query || callback.fragment ||
                !canvasPattern(callback.percentEncodedPath, @"\\A/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\\z", 4096) ||
                [@[@"/discord/setup/begin", @"/discord/setup/receipt", @"/discord/setup/cancel"]
                    containsObject:callback.percentEncodedPath ?: @""]) {
                [self canvasSettled:@"Discord sign-in could not be opened."];return;
            }
            if (![self openGmailAuthorization:parts.URL]) {
                self.discordBrowserOpenFailed=YES;
                [self sendCanvas:@"discord-cancel" fields:@{}];
                return;
            }
        } else if ([op hasPrefix:@"discord-install-"]) {
            if ([op isEqual:@"discord-install-begin"] && [phase isEqual:@"awaiting-installation"] &&
                keys(result,@[@"phase",@"setup_code"]) &&
                canvasPattern(result[@"setup_code"],@"\\A[A-Za-z0-9_-]{24}\\z",24)) {
                [self settleIndependentAccountStatus:@"" result:@{@"phase":phase,@"setup_code":result[@"setup_code"]}];
                return;
            }
            BOOL verified = [op isEqual:@"discord-install-check"] && [phase isEqual:@"installation-verified"];
            if (!keys(result,@[@"phase"]) || (!verified &&
                ![@[@"awaiting-installation",@"awaiting-consent",@"disconnected",@"expired",@"declined",@"failed",
                    @"check-unavailable",@"receipt-unavailable"] containsObject:phase ?: @""])) {
                [self unavailable];return;
            }
        } else if ([op isEqual:@"discord-cancel"]) {
            if (!keys(result,@[@"phase"]) || ![phase isEqual:@"canceled"]) { [self unavailable];return; }
            if (self.discordBrowserOpenFailed) {
                [self settleIndependentAccountStatus:@"" result:@{@"phase":@"failed"}];
                return;
            }
        } else if ([phase isEqual:@"authorized"]) {
            if (!keys(result,@[@"phase",@"user_id"]) ||
                !canvasPattern(result[@"user_id"],@"\\A[1-9][0-9]{16,19}\\z",20)) { [self unavailable];return; }
        } else if (!keys(result,@[@"phase"]) || ![@[@"awaiting-consent",@"disconnected",@"declined",@"failed",@"expired",@"check-unavailable",@"receipt-unavailable"] containsObject:phase ?: @""]) {
            [self unavailable];return;
        }
        [self settleIndependentAccountStatus:@"" result:@{@"phase":phase}];
        return;
    }
#endif
    if(packet[@"reason"]!=NSNull.null || !canvasResult(result,op,self.canvasPublisher)){[self unavailable];return;}
    if (googleCalendarAvailabilityOperation(op)) {
        [self settleIndependentAccountStatus:@"" result:result];return;
    }
    if ([op isEqual:@"workspace-status"]) {
        if ([self.workspaceAction isEqual:@"read-inbox-thread"]) {
            [self confirmGmailThreadHeaders:result];return;
        }
        if ([self.googleCalendarAction isEqual:@"availability-start"]) {
            [self reviewCalendarAvailability:result];return;
        }
        if (self.googleCalendarChangeWorkspace) {
            [self reviewGoogleCalendarChanges:result savedWindow:nil];return;
        }
        NSString *phase = result[@"phase"];
        BOOL cancelSignIn = [self.workspaceAction isEqual:@"cancel-sign-in"];
        BOOL signInPending = [@[@"awaiting-consent", @"exchanging"] containsObject:phase];
        if ([self.workspaceAction isEqual:@"status"] || (cancelSignIn && !signInPending)) {
            NSMutableDictionary *view = [@{@"phase":phase, @"granted_purposes":result[@"granted_purposes"],
                                           @"requested_purposes":result[@"requested_purposes"]} mutableCopy];
            if ([phase isEqual:@"connected"]) {
                view[@"email"] = result[@"email"];
                view[@"generation"] = result[@"generation"];
            }
            [self settleIndependentAccountStatus:@"Google Workspace status checked." result:view];
            return;
        }
        NSNumber *reviewedOwner = self.canvasOwner;
        BOOL datedCalendar = [@[@"read-calendar-day", @"read-calendar-day-for-plan"] containsObject:self.workspaceAction];
        BOOL planCalendar = [@[@"read-calendar-for-plan", @"read-calendar-day-for-plan"] containsObject:self.workspaceAction];
        BOOL readCalendar = datedCalendar || planCalendar || [self.workspaceAction isEqual:@"read-calendar"];
        BOOL readLabel = [self.workspaceAction isEqual:@"preview-inbox-label"];
        BOOL sentThread = [self.workspaceAction isEqual:@"preview-sent-thread"];
        BOOL readThread = sentThread || [self.workspaceAction isEqual:@"preview-inbox-thread"];
        if (readCalendar || readLabel || readThread || [self.workspaceAction isEqual:@"preview-inbox"]) {
            NSString *purpose = readCalendar ? @"calendar-read" : @"gmail-inbox";
            if (![result[@"requested_purposes"] containsObject:purpose]) {
                if (readLabel) {
                    [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-unavailable"}];
                    return;
                }
                [self canvasSettled:readCalendar ? @"This Workspace build does not include Calendar access." :
                                                    @"This Workspace build does not include Gmail inbox access."];
                return;
            }
            if (![phase isEqual:@"connected"] || ![result[@"granted_purposes"] containsObject:purpose]) {
                [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-unavailable"}];
                return;
            }
            if (![self.workspaceExpectedAccount isEqual:result[@"email"]] ||
                ![self.workspaceExpectedGeneration isEqual:result[@"generation"]]) {
                [self settleIndependentAccountStatus:@"" result:@{@"phase":@"account-changed"}];
                return;
            }
            if (readLabel || readThread) {
                self.gmailInboxAction = readLabel ? @"read-label" : sentThread ? @"read-sent-for-thread" : @"read-for-thread";
                [self receiveGmailInboxStatus:result];
                return;
            }
            NSDictionary *window = nil;
            NSAlert *alert = [NSAlert new];
            NSString *email = result[@"email"];
            if (readCalendar) {
                if (datedCalendar) {
                    window = googleCalendarCivilDay(self.workspaceCalendarDay, NSTimeZone.systemTimeZone, NSDate.date);
                    if (!window) {
                        [self settleIndependentAccountStatus:@"" result:@{@"phase":@"invalid-day"}];
                        return;
                    }
                } else {
                    NSISO8601DateFormatter *formatter = [NSISO8601DateFormatter new];
                    formatter.timeZone = [NSTimeZone timeZoneForSecondsFromGMT:0];
                    NSDate *start = NSDate.date;
                    window = @{@"start":[formatter stringFromDate:start],
                               @"end":[formatter stringFromDate:[start dateByAddingTimeInterval:86400]]};
                }
                alert.messageText = datedCalendar ? @"Read this day from Google Calendar?" :
                    @"Read the next 24 hours from Google Calendar?";
                NSString *scope = datedCalendar ? [NSString stringWithFormat:@"\n%@ in this Mac’s time zone (%@).",
                    window[@"requested_day"], window[@"day_zone"]] : @"";
                alert.informativeText = [NSString stringWithFormat:
                    @"%@ · Primary calendar%@\n%@ to %@ (UTC)\n%@",
                    email, scope, window[@"start"], window[@"end"], planCalendar ?
                    @"Read one page of event titles, times and busy flags for a local plan review." :
                    @"Read one page of event titles and times."];
            } else {
                alert.messageText = @"Preview Gmail inbox headers?";
                alert.informativeText = [NSString stringWithFormat:
                    @"Read up to five recent inbox headers from %@. This reads sender, subject and receipt time. The sample can include financial senders or subjects. Message bodies and attachments stay in Gmail.", email];
            }
            [alert addButtonWithTitle:readCalendar ? @"Read primary calendar" : @"Preview headers"];
            [alert addButtonWithTitle:@"Cancel"];
            self.canvasSheet = alert.window;
            __weak Shell *weak = self;
            [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
                Shell *owner = weak;
                if (!owner || owner.canvasSheet != alert.window || !owner.canvasConnectReply) return;
                owner.canvasSheet = nil;
                if (response != NSAlertFirstButtonReturn) {
                    [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];return;
                }
                if (![reviewedOwner isEqual:owner.canvasOwner]) {
                    [owner settleIndependentAccountStatus:@"" result:@{@"phase":@"account-changed"}];
                    return;
                }
                owner.workspaceGeneration = result[@"generation"];
                owner.workspaceReadEmail = email;
                owner.workspaceCalendarWindow = window;
                NSMutableDictionary *fields = [@{@"generation":owner.workspaceGeneration, @"human_confirmed":@YES} mutableCopy];
                if (window) {
                    fields[@"start"] = window[@"start"];
                    fields[@"end"] = window[@"end"];
                }
                [owner sendCanvas:readCalendar ? @"workspace-calendar-read" : @"workspace-inbox-read-headers" fields:fields];
            }];
            return;
        }
        BOOL disconnect = [self.workspaceAction isEqual:@"disconnect"] || cancelSignIn;
        if (disconnect && self.workspaceExpectedGeneration && (![phase isEqual:@"connected"] ||
            ![self.workspaceExpectedGeneration isEqual:result[@"generation"]] ||
            ![self.workspaceExpectedAccount isEqual:result[@"email"]])) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"account-changed"}];return;
        }
        if (!disconnect && ![@[@"disconnected", @"consent-declined", @"expired"] containsObject:phase]) {
            [self canvasSettled:@"Check Workspace status or disconnect before starting another sign-in."];return;
        }
        NSDictionary *labels = @{@"gmail-inbox":@"Gmail inbox previews", @"gmail-send":@"Gmail sending",
                                 @"calendar-read":@"Calendar reading"};
        NSDictionary *reviews = @{@"gmail-inbox":@"Previewing Gmail inbox headers requires separate approval.",
                                  @"gmail-send":@"Sending an email requires approval of the exact message.",
                                  @"calendar-read":@"Reading Calendar requires separate approval."};
        NSMutableArray *names = [NSMutableArray array];
        NSMutableArray *reviewNotes = [NSMutableArray array];
        for (NSString *purpose in result[@"requested_purposes"]) {
            [names addObject:labels[purpose]];
            [reviewNotes addObject:reviews[purpose]];
        }
        NSAlert *alert = [NSAlert new];
        BOOL pendingConsent = disconnect && signInPending;
        alert.messageText = pendingConsent ? @"Cancel Google Workspace sign-in?" :
            disconnect ? @"Disconnect Google Workspace?" : @"Connect Google Workspace?";
        NSString *disconnectNote = pendingConsent ? @"This ends the current sign-in attempt in VANCE." :
            @"This ends this local Workspace session. Manage or revoke VANCE’s access in your Google Account.";
        if (disconnect && [result[@"email"] isKindOfClass:NSString.class]) {
            NSMutableArray *active = [NSMutableArray array];
            for (NSString *purpose in result[@"granted_purposes"]) [active addObject:labels[purpose]];
            disconnectNote = [NSString stringWithFormat:@"Account: %@\nLocal access ending: %@.\n%@",
                result[@"email"], [active componentsJoinedByString:@", "], disconnectNote];
        }
        alert.informativeText = disconnect ? disconnectNote :
            [NSString stringWithFormat:@"Google will ask for consent for %@. %@",
             [names componentsJoinedByString:@", "], [reviewNotes componentsJoinedByString:@" "]];
        [alert addButtonWithTitle:pendingConsent ? @"Cancel sign-in" : disconnect ? @"Disconnect" : @"Continue to Google"];
        [alert addButtonWithTitle:pendingConsent ? @"Keep signing in" : @"Cancel"];
        self.canvasSheet = alert.window;
        __weak Shell *weak = self;
        [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
            Shell *owner = weak;
            if (!owner || owner.canvasSheet != alert.window || !owner.canvasConnectReply) return;
            owner.canvasSheet = nil;
            if (response != NSAlertFirstButtonReturn) {
                [owner canvasSettled:@"Workspace review canceled."];return;
            }
            if (![reviewedOwner isEqual:owner.canvasOwner]) {
                [owner canvasSettled:@"The Google Workspace session changed. Review the request again."];
                return;
            }
            owner.workspaceGeneration = result[@"generation"];
            owner.workspacePurposes = result[@"requested_purposes"];
            NSString *operation = pendingConsent ? @"workspace-cancel-sign-in" :
                disconnect ? @"workspace-disconnect" : @"workspace-begin";
            [owner sendCanvas:operation fields:@{@"generation":owner.workspaceGeneration, @"human_confirmed":@YES}];
        }];
        return;
    }
    if ([op isEqual:@"workspace-calendar-read"]) {
        if (!self.workspaceReadEmail || ![result[@"generation"] isEqual:self.workspaceGeneration] ||
            ![result[@"start"] isEqual:self.workspaceCalendarWindow[@"start"]] ||
            ![result[@"end"] isEqual:self.workspaceCalendarWindow[@"end"]]) {
            [self unavailable];return;
        }
        BOOL planCalendar = [@[@"read-calendar-for-plan", @"read-calendar-day-for-plan"] containsObject:self.workspaceAction];
        NSMutableArray *rows = [NSMutableArray array];
        for (NSDictionary *row in result[@"candidates"]) {
            NSMutableDictionary *viewRow = [@{@"title":row[@"title"], @"timing":row[@"timing"],
                @"status":row[@"status"]} mutableCopy];
            if (planCalendar) viewRow[@"blocks_time"] = row[@"blocks_time"];
            [rows addObject:viewRow];
        }
        NSMutableDictionary *view = [@{@"profile":@"workspace-calendar-preview-v1", @"rows":rows,
            @"account_label":self.workspaceReadEmail, @"usable_complete":result[@"usable_complete"]} mutableCopy];
        if (planCalendar) {
            view[@"start"] = self.workspaceCalendarWindow[@"start"];
            view[@"end"] = self.workspaceCalendarWindow[@"end"];
        }
        if (self.workspaceCalendarWindow[@"requested_day"]) {
            view[@"requested_day"] = self.workspaceCalendarWindow[@"requested_day"];
            view[@"day_zone"] = self.workspaceCalendarWindow[@"day_zone"];
        }
        [self settleIndependentAccountStatus:@"" result:view];
        return;
    }
    if ([op isEqual:@"workspace-inbox-read-headers"]) {
        if (!self.workspaceReadEmail || ![result[@"generation"] isEqual:self.workspaceGeneration]) {
            [self unavailable];return;
        }
        NSMutableArray *rows = [NSMutableArray array];
        for (NSDictionary *row in result[@"rows"]) {
            [rows addObject:@{@"from_header":row[@"from_header"], @"subject_header":row[@"subject_header"],
                              @"internal_date":row[@"internal_date"]}];
        }
        [self settleIndependentAccountStatus:@"" result:@{@"profile":result[@"profile"], @"rows":rows,
            @"usable_complete":result[@"usable_complete"], @"account_label":self.workspaceReadEmail}];
        return;
    }
    if ([@[@"workspace-begin", @"workspace-disconnect", @"workspace-cancel-sign-in"] containsObject:op]) {
        if (!self.workspaceGeneration || self.workspaceGeneration.longLongValue == LLONG_MAX ||
            [result[@"generation"] longLongValue] != self.workspaceGeneration.longLongValue + 1 ||
            ![self.workspacePurposes isEqual:result[@"requested_purposes"]]) { [self unavailable];return; }
        if ([op isEqual:@"workspace-begin"]) {
            if (![self openGmailAuthorization:[NSURL URLWithString:result[@"authorization_url"]]]) {
                self.workspaceGeneration = result[@"generation"];
                self.workspaceAction = @"browser-open-failed";
                [self sendCanvas:@"workspace-cancel-sign-in" fields:@{@"generation":self.workspaceGeneration, @"human_confirmed":@YES}];
                return;
            }
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"awaiting-consent"}];
        } else if ([self.workspaceAction isEqual:@"browser-open-failed"]) {
            [self settleIndependentAccountStatus:@"" result:@{@"phase":@"browser-unavailable"}];
        } else [self settleIndependentAccountStatus:@"Google Workspace disconnected locally."
                                              result:@{@"phase":@"disconnected"}];
        return;
    }
    if ([op isEqual:@"lead-review-status"]) { [self presentLeadReview:result];return; }
    if ([op isEqual:@"lead-review-confirm"]) { [self settleLeadReview:result];return; }
    if ([op isEqual:@"messages-calendar-draft"]) { [self presentMessagesCalendarReply:result];return; }
    if ([@[@"messages-calendar-confirm",@"messages-calendar-outcome"] containsObject:op ?: @""]) {
        [self settleMessagesReview:result];return;
    }
    if ([op isEqual:@"messages-voice-review"]) { [self presentMessagesVoice:result];return; }
    if ([@[@"messages-voice-status",@"messages-voice-approve",@"messages-voice-revoke"] containsObject:op ?: @""]) {
        [self settleMessagesReview:result];return;
    }
    if ([op isEqual:@"messages-calendar-request"]) {
        PageReply *pending=self.canvasPageReply;
        self.canvasPageReply=nil;
        [self settleIndependentAccountStatus:@"" result:nil];
        [pending resolve:result];
        return;
    }
    if ([@[@"messages-route-status",@"messages-route-resume",@"messages-route-pause"] containsObject:op ?: @""]) {
        [self presentMessagesRoute:result operation:op];return;
    }
    if ([op isEqual:@"messages-professor-release"] && self.messagesProfessorDraftResult) {
        NSMutableDictionary *draftResult=[self.messagesProfessorDraftResult mutableCopy];
        if ([result[@"released"] boolValue]) draftResult[@"messages_claim_released"]=@YES;
        PageReply *pending=self.canvasPageReply;
        self.canvasPageReply=nil;
        [self canvasSettled:@""];
        [pending resolve:draftResult];
        return;
    }
    if ([@[@"messages-professor-claim",@"messages-professor-check",@"messages-professor-release"] containsObject:op ?: @""]) {
        PageReply *pending=self.canvasPageReply;
        self.canvasPageReply=nil;
        if ([op isEqual:@"messages-professor-release"] && self.messagesProfessorReadDeclined) {
            BOOL released=[result[@"released"] boolValue];
            [self canvasSettled:@"Canvas read canceled."];
            [pending resolve:@{@"status":@"canvas-read-declined", @"request_available":@(released)}];
            return;
        }
        if ([op isEqual:@"messages-professor-check"] && [result[@"current"] boolValue])
            [self settleIndependentAccountStatus:@"" result:nil];
        else [self canvasSettled:@""];
        [pending resolve:result];
        return;
    }
    if ([op isEqual:@"institutions"]) {
        [self chooseStartingInstitution:result];
        return;
    }
    if ([op isEqual:@"choose-institution"]) {
        if (![self.pendingInstitutionKey isEqual:result[@"institution_key"]]) { [self unavailable]; return; }
        self.pendingInstitutionKey = nil;
        self.canvasOwner = nil;
        [self completeReviewedStart];
        return;
    }
    if([op isEqual:@"context"]){
        self.canvasOwner=result[@"owner_generation"];self.canvasPublisher=result[@"publisher"];
        if (self.canvasSignInOrigin && ![self.canvasSignInOrigin isEqual:self.canvasPublisher[@"origin"]]) {
            [self canvasSettled:@"The selected Canvas school changed. Open Account Setup to review the current school."];
            return;
        }
#ifdef CANVAS_REVIEWED_PDF
        if(result[@"pdf_epoch"] && !self.canvasPDFMailbox){[self unavailable];return;}
        self.canvasPDFEpoch=result[@"pdf_epoch"];
#endif
        if (self.smsSetupPending) {
            if (self.canvasPageReply) [self sendCanvas:@"sms-link-status" fields:@{}];
            else [self settleSMSReply:@"texting-canceled"];
            return;
        }
        if (self.smsDraftForReview) {
            if (self.canvasPageReply) [self sendCanvas:@"sms-review" fields:@{@"draft":self.smsDraftForReview}];
            else [self settleSMSReply:@"texting-canceled"];
            return;
        }
        if (self.leadReviewPending && self.canvasPageReply) {
            [self sendCanvas:@"lead-review-status" fields:@{}];return;
        }
        if (self.messagesRouteAction && self.canvasPageReply) {
            if ([self.messagesRouteAction isEqual:@"calendar-review"])
                [self sendCanvas:@"messages-calendar-request" fields:@{}];
            else if ([self.messagesRouteAction isEqual:@"calendar-outcome"])
                [self sendCanvas:@"messages-calendar-outcome" fields:@{@"token":self.messagesCalendarToken}];
            else if ([self.messagesRouteAction isEqual:@"calendar-reply"])
                [self sendCanvas:@"messages-calendar-draft" fields:@{@"token":self.messagesCalendarToken}];
            else if ([self.messagesRouteAction isEqual:@"voice-status"])
                [self sendCanvas:@"messages-voice-status" fields:@{}];
            else if ([self.messagesRouteAction isEqual:@"voice-review"])
                [self sendCanvas:@"messages-voice-review" fields:@{@"expires":@((long long)NSDate.date.timeIntervalSince1970+86400)}];
            else if ([self.messagesRouteAction isEqual:@"voice-revoke"])
                [self sendCanvas:@"messages-voice-revoke" fields:@{@"human_confirmed":@YES}];
            else if ([self.messagesRouteAction isEqual:@"pause"])
                [self sendCanvas:@"messages-route-pause" fields:@{@"human_confirmed":@YES}];
            else [self sendCanvas:@"messages-route-status" fields:@{}];
            return;
        }
        if (self.messagesProfessorCheckToken && self.canvasPageReply && self.canvasPublisher) {
            [self sendCanvas:(self.messagesProfessorRelease ? @"messages-professor-release" : @"messages-professor-check")
            fields:@{@"messages_origin":self.messagesProfessorCheckToken}];return;
        }
        if (self.messagesProfessorClaimPending && self.canvasPageReply && self.canvasPublisher) {
            [self sendCanvas:@"messages-professor-claim" fields:@{@"human_confirmed":@YES}];return;
        }
        if (googleCalendarAvailabilityAction(self.googleCalendarAction) &&
            ![self.googleCalendarAction isEqual:@"availability-start"]) {
            NSString *prefix = self.googleCalendarChangeWorkspace ? @"workspace-calendar-" : @"calendar-";
            [self sendCanvas:[prefix stringByAppendingString:self.googleCalendarAction] fields:
                self.googleCalendarAvailabilityPlan ? @{@"calendar_plan":self.googleCalendarAvailabilityPlan} : @{}];return;
        }
        if (self.workspaceAction || self.googleCalendarChangeWorkspace) { [self sendCanvas:@"workspace-status" fields:@{}];return; }
        if (!self.canvasPublisher && !self.gmailAction && !self.googleCalendarAction && !self.gmailInboxAction) {
            [self canvasSettled:@"Canvas connection unavailable."];return;
        }
        if ([self.gmailAction isEqual:@"activity"]) {
            [self sendCanvas:@"gmail-activity" fields:@{}];return;
        }
        BOOL gmailStorage = [@[@"save", @"saved"] containsObject:self.gmailAction ?: @""];
        [self sendCanvas:self.gmailInboxAction ? @"inbox-status" : self.googleCalendarAction ? @"calendar-status" : gmailStorage ? @"gmail-storage-status" : (self.gmailAction ? @"gmail-status" : @"status") fields:@{}];return;
    }
    if (smsOperation(op)) {
        if (smsLinkOperation(op)) [self presentSMSSetup:result operation:op];
        else if ([op isEqual:@"sms-review"] && [result[@"status"] isEqual:@"texting-review"])
            [self confirmSMSReply:result];
        else [self settleSMSReply:result[@"status"]];
        return;
    }
    if ([op isEqual:@"gmail-review"]) {
        if ([result[@"status"] isEqual:@"workspace-send-unavailable"]) {
            [self settleGmailDraft:@"workspace-send-unavailable"
                message:@"Check Google Workspace and grant Gmail sending before reviewing this draft." receipt:nil];
        } else [self confirmGmailSend:result];
        return;
    }
    if ([op isEqual:@"gmail-cancel"]) {
        if (self.messagesProfessorDeclinedSendOrigin) {
            self.messagesProfessorDraftResult=@{@"profile":@"canvas-gmail-send-result-v1", @"status":@"review-cleared"};
            [self sendCanvas:@"messages-professor-release" fields:@{@"messages_origin":self.messagesProfessorDeclinedSendOrigin}];
            return;
        }
        [self settleGmailDraft:@"review-cleared" message:@"Gmail review closed." receipt:nil];return;
    }
    if ([op isEqual:@"gmail-send"] || [op isEqual:@"gmail-recorded-outcome"]) {
        NSString *status = result[@"status"];
        NSString *message = @"Gmail send could not be confirmed. Check Sent before trying again.";
        if ([status isEqual:@"gmail-journal-missing"]) message = @"No local outcome was found for this exact email and sender.";
        if ([status isEqual:@"gmail-accepted"]) message = @"Gmail accepted the email.";
        if ([status isEqual:@"gmail-already-accepted"]) message = @"Gmail previously accepted this exact email. No additional email was submitted.";
        if ([status isEqual:@"gmail-refused"]) message = @"Gmail refused the email submission.";
        if ([status isEqual:@"gmail-not-submitted"]) message = @"This approval expired or its connection changed before Gmail submission.";
        [self settleGmailDraft:status message:message receipt:result[@"receipt"]];return;
    }
    if (gmailFollowupSourceOperation(op)) {
        NSDictionary *selection=self.gmailThreadPending, *thread=self.gmailFollowupThreadResult;
        NSTimeInterval age=NSProcessInfo.processInfo.systemUptime-[selection[@"observed"] doubleValue];
        if (!self.canvasConnectReply || !thread || !selection ||
            ![selection[@"owner"] isEqual:self.canvasOwner] || age<0 || age>=120 ||
            [selection[@"workspace"] boolValue] != [op hasPrefix:@"workspace-"] || ![result[@"current"] boolValue]) {
            if ([op hasPrefix:@"workspace-"]) [self settleIndependentAccountStatus:@"" result:nil];
            else [self canvasSettled:@"Review a fresh Gmail Sent preview for this account."];
            return;
        }
        [self publishGmailThreadHeaders:thread selection:selection];
        return;
    }
    if (gmailInboxOperation(op)) {
        BOOL workspaceLabel = workspaceLabelOperation(op), workspaceThread = workspaceThreadOperation(op);
        if ([op isEqual:@"workspace-inbox-thread-sample"]) op=@"inbox-read-headers";
        else if (workspaceLabel || workspaceThread) op = [op substringFromIndex:10];
        if ([op isEqual:@"inbox-status"]) { [self receiveGmailInboxStatus:result];return; }
        BOOL label=[op isEqual:@"inbox-read-label"], list=[op isEqual:@"inbox-list-labels"];
        BOOL canceled=[op isEqual:@"inbox-cancel-label"];
        BOOL read = label || [op isEqual:@"inbox-read-headers"] || [op isEqual:@"inbox-read-thread-headers"];
        BOOL advances=!read && !list && !canceled;
        long long previous = self.gmailInboxGeneration.longLongValue;
        if (!self.gmailInboxGeneration || (advances && previous == LLONG_MAX) ||
            [result[@"generation"] longLongValue] != previous + (advances ? 1 : 0)) {
            [self unavailable];return;
        }
        if (canceled) {
            if (workspaceLabel) [self settleIndependentAccountStatus:@"" result:@{@"phase":@"preview-canceled"}];
            else [self canvasSettled:@"Gmail label review closed."];
            return;
        }
        if (list) { [self chooseGmailLabel:result];return; }
        if ([op isEqual:@"inbox-read-thread-headers"]) {
            NSDictionary *selection=self.gmailThreadPending;
            if (!selection || ![result[@"generation"] isEqual:selection[@"generation"]] ||
                ![result[@"selected_message_id"] isEqual:selection[@"row"][@"message_id"]] ||
                ![self.canvasOwner isEqual:selection[@"owner"]]) {[self unavailable];return;}
            if (result[@"followup_source_receipt"]) {
                self.gmailFollowupThreadResult=result;
                NSString *check = workspaceThread ? @"workspace-inbox-followup-source-check" : @"inbox-followup-source-check";
                [self sendCanvas:check fields:@{@"generation":selection[@"generation"],@"thread_review":selection[@"review"],
                    @"message_id":result[@"selected_message_id"],@"source_receipt":result[@"followup_source_receipt"]}];
                return;
            }
            [self publishGmailThreadHeaders:result selection:selection];
            return;
        }
        if (read) {
            BOOL sent=[self.gmailInboxAction isEqual:@"read-sent-for-thread"];
            if (sent != [result[@"profile"] isEqual:@"gmail-sent-header-preview-v1"]) {[self unavailable];return;}
            if (label && (![result[@"label_name"] isEqual:self.gmailLabelName] || !self.gmailLabelReview)) {
                [self unavailable];return;
            }
            if (!self.gmailInboxEmail) { [self unavailable];return; }
            NSMutableArray *rows = [NSMutableArray array];
            for (NSDictionary *row in result[@"rows"]) {
                [rows addObject:@{@"from_header":row[@"from_header"], @"subject_header":row[@"subject_header"],
                                  @"internal_date":row[@"internal_date"]}];
            }
            NSMutableDictionary *view = [@{@"profile":result[@"profile"], @"rows":rows,
                @"usable_complete":result[@"usable_complete"], @"account_label":self.gmailInboxEmail} mutableCopy];
            if (label) view[@"label_name"]=result[@"label_name"];
            if (workspaceLabel) [self settleIndependentAccountStatus:@"" result:view];
            else {
                PageReply *reply = self.canvasConnectReply;
                NSDictionary *offer=nil;
                if (self.gmailThreadReview && self.canvasOwner && [result[@"rows"] count]) {
                    NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
                    offer=@{@"ticket":ticket,@"review":self.gmailThreadReview,@"generation":result[@"generation"],
                        @"email":self.gmailInboxEmail,@"owner":self.canvasOwner,@"rows":result[@"rows"],
                        @"observed":@(NSProcessInfo.processInfo.systemUptime),@"workspace":@(workspaceThread)};
                    view[@"thread_ticket"]=ticket;
                }
                self.canvasConnectReply = nil;
                if (workspaceThread) [self settleIndependentAccountStatus:@"" result:nil];
                else [self canvasSettled:@""];
                self.gmailThreadOffer=offer;
                [reply resolve:view];
            }
        } else if ([op isEqual:@"inbox-begin"]) {
            if (!self.canvasConnectReply ||
                ![self openGmailAuthorization:[NSURL URLWithString:result[@"authorization_url"]]]) {
                self.gmailInboxGeneration = result[@"generation"];
                self.gmailInboxAction = @"browser-open-failed";
                [self sendCanvas:@"inbox-cancel-sign-in" fields:@{@"generation":result[@"generation"], @"human_confirmed":@YES}];
                return;
            }
            [self settleGmailInboxPhase:@"awaiting-consent" message:@"Finish Gmail inbox sign-in in your browser, then return to VANCE."];
        } else if ([self.gmailInboxAction isEqual:@"browser-open-failed"]) {
            [self settleGmailInboxPhase:@"browser-unavailable"
                message:@"Could not open Google sign-in. Choose Connect Gmail inbox to try again."];
        } else [self settleGmailInboxPhase:@"disconnected" message:[op isEqual:@"inbox-cancel-sign-in"] ?
            @"Gmail inbox sign-in canceled." : @"Gmail inbox disconnected locally."];
        return;
    }
    if (googleCalendarOperation(op)) {
        if ([op isEqual:@"calendar-plan-date-exclusion"]) {
            NSDictionary *expected=self.calendarDatePending;
            for (NSString *key in @[@"generation",@"day",@"zone",@"calendar_window",@"work_exclusion"])
                if (![expected[key] isEqual:result[key]]) { [self unavailable];return; }
            PageReply *reply=self.canvasConnectReply;
            self.canvasConnectReply=nil;
            [self canvasSettled:@""];
            [reply resolve:result];
            return;
        }
        if ([op isEqual:@"calendar-status"]) {
            if (self.canvasWorkFitCalendarView) [self finishCanvasCalendarWorkFit:result];
            else [self receiveGoogleCalendarStatus:result];
            return;
        }
        if (googleCalendarChangeOperation(op)) {
            BOOL workspace = self.googleCalendarChangeWorkspace;
            NSString *prefix = workspace ? @"workspace-calendar-" : @"calendar-";
            BOOL restoreSaved = [self.googleCalendarAction isEqual:@"change-restore-saved"];
            BOOL lookup = [self.googleCalendarAction isEqual:@"change-retained-status"] ||
                (restoreSaved && !self.googleCalendarWindow);
            NSString *control = lookup ? @"change-retained-status" :
                restoreSaved ? @"change-restore" : self.googleCalendarAction ?: @"";
            if (![op isEqual:[prefix stringByAppendingString:control]] ||
                ![result[@"generation"] isEqual:self.googleCalendarGeneration] ||
                (!lookup && !self.googleCalendarWindow) ||
                !self.googleCalendarEmail || !self.canvasOwner || !self.runtimeURL) {
                [self unavailable];return;
            }
            if ([result[@"status"] isEqual:@"busy"]) {
                [self settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-busy"}];return;
            }
            if ([self.googleCalendarAction isEqual:@"change-delete-saved"]) {
                if (workspace) self.workspaceCalendarChanges = nil; else self.googleCalendarChanges = nil;
                [self settleIndependentAccountStatus:@"" result:@{@"profile":result[@"profile"],
                    @"status":result[@"status"],@"existed":result[@"existed"],@"account_label":@"This local profile"}];return;
            }
            if (lookup && restoreSaved) {
                if (![result[@"status"] isEqual:@"retained-status"]) {
                    [self settleIndependentAccountStatus:@"" result:@{@"phase":@"change-review-unavailable"}];return;
                }
                [self reviewGoogleCalendarChanges:nil savedWindow:@{@"start":result[@"start"],@"end":result[@"end"],
                    @"retained_version":result[@"retained_version"]}];
                return;
            }
            if (lookup) {
                NSMutableDictionary *view = [result mutableCopy];
                [view removeObjectsForKeys:@[@"generation",@"retained_version"]];
                view[@"account_label"] = self.googleCalendarEmail;
                [self settleIndependentAccountStatus:@"" result:view];return;
            }
            BOOL restored = [result[@"status"] isEqual:@"restored"];
            if (restored && (![result[@"start"] isEqual:self.googleCalendarWindow[@"start"]] ||
                    ![result[@"end"] isEqual:self.googleCalendarWindow[@"end"]])) {
                [self unavailable];return;
            }
            if (restored || [result[@"status"] isEqual:@"reviewed"]) {
                NSDictionary *window = self.googleCalendarWindow;
                if (restoreSaved) window = @{@"start":window[@"start"],@"end":window[@"end"]};
                NSDictionary *saved = @{@"window":window, @"account":self.googleCalendarEmail,
                    @"owner":self.canvasOwner, @"generation":result[@"generation"], @"runtime":self.runtimeURL};
                if (workspace) self.workspaceCalendarChanges = saved; else self.googleCalendarChanges = saved;
            } else {
                NSDictionary *saved = workspace ? self.workspaceCalendarChanges : self.googleCalendarChanges;
                if ([result[@"status"] isEqual:@"cleared"] || ([result[@"status"] isEqual:@"deleted-retained"] &&
                    [saved[@"window"] isEqual:self.googleCalendarWindow])) {
                    if (workspace) self.workspaceCalendarChanges = nil; else self.googleCalendarChanges = nil;
                }
            }
            NSMutableDictionary *view = [result mutableCopy];
            [view removeObjectsForKeys:@[@"generation",@"start",@"end"]];
            if (self.googleCalendarWindow[@"requested_day"]) {
                view[@"requested_day"] = self.googleCalendarWindow[@"requested_day"];
                view[@"day_zone"] = self.googleCalendarWindow[@"day_zone"];
            } else {
                view[@"window_start"] = self.googleCalendarWindow[@"start"];
                view[@"window_end"] = self.googleCalendarWindow[@"end"];
            }
            view[@"account_label"] = self.googleCalendarEmail;
            [self settleIndependentAccountStatus:@"" result:view];return;
        }
        BOOL read = [op isEqual:@"calendar-read-primary"];
        long long previous = self.googleCalendarGeneration.longLongValue;
        if (!self.googleCalendarGeneration || (!read && previous == LLONG_MAX) ||
            [result[@"generation"] longLongValue] != previous + (read ? 0 : 1)) {
            [self unavailable];return;
        }
        if (read) {
            if (!self.googleCalendarEmail || ![result[@"start"] isEqual:self.googleCalendarWindow[@"start"]] ||
                ![result[@"end"] isEqual:self.googleCalendarWindow[@"end"]]) { [self unavailable];return; }
            PageReply *reply = self.canvasConnectReply;
            self.canvasConnectReply = nil;
            if (self.canvasAssignment[@"assignment_work_fit_ticket"]) {
                if (result[@"calendar_receipt"]) { [self unavailable]; [reply resolve:nil]; return; }
                NSMutableArray *busy=[NSMutableArray array];
                for (NSDictionary *event in result[@"candidates"]) {
                    if (event[@"title"]!=NSNull.null) { [self unavailable]; [reply resolve:nil]; return; }
                    [busy addObject:@{@"blocks_time":event[@"blocks_time"], @"timing":event[@"timing"]}];
                }
                self.canvasWorkFitCalendarObserved=NSProcessInfo.processInfo.systemUptime;
                self.canvasWorkFitCalendarView=@{
                    @"profile":result[@"profile"], @"start":result[@"start"], @"end":result[@"end"],
                    @"page_complete":result[@"page_complete"], @"usable_complete":result[@"usable_complete"],
                    @"omitted_count":result[@"omitted_count"], @"covers_other_calendars":result[@"covers_other_calendars"],
                    @"account_label":self.googleCalendarEmail, @"candidates":busy};
                self.canvasPageReply=reply;
                [self sendCanvas:@"status" fields:@{}];
                return;
            }
            NSMutableDictionary *view = [result mutableCopy];
            if (result[@"messages_reply_available"] && !self.messagesCalendarToken) {
                [self unavailable]; [reply resolve:nil]; return;
            }
            view[@"account_label"] = self.googleCalendarEmail;
            if (self.googleCalendarWindow[@"requested_day"]) {
                view[@"requested_day"]=self.googleCalendarWindow[@"requested_day"];
                view[@"day_zone"]=self.googleCalendarWindow[@"day_zone"];
            }
            NSDictionary *review=nil;
            if (self.canvasOwner && view[@"requested_day"] && view[@"calendar_receipt"]) {
                NSArray *intervals=calendarExactIntervals(result);
                if (intervals.count) review=@{@"owner":self.canvasOwner,@"account":self.googleCalendarEmail,
                    @"generation":result[@"generation"],@"calendar_receipt":result[@"calendar_receipt"],
                    @"day":view[@"requested_day"],@"zone":view[@"day_zone"],@"intervals":intervals,
                    @"calendar_window":@{@"start":result[@"start"],@"end":result[@"end"]}};
            }
            [self canvasSettled:@""];
            self.calendarDateReview=review;
            self.calendarDateReviewedAt=[self calendarDateClock];
            [reply resolve:view];
        } else if ([op isEqual:@"calendar-begin"]) {
            if (![self openGmailAuthorization:[NSURL URLWithString:result[@"authorization_url"]]]) {
                self.googleCalendarGeneration = result[@"generation"];
                self.googleCalendarAction = @"browser-open-failed";
                [self sendCanvas:@"calendar-cancel-sign-in" fields:@{@"generation":result[@"generation"], @"human_confirmed":@YES}];
                return;
            }
            [self settleGoogleCalendarPhase:@"awaiting-consent"
                message:@"Finish Google Calendar sign-in in your browser, then return to VANCE."];
        } else if ([self.googleCalendarAction isEqual:@"browser-open-failed"]) {
            [self settleGoogleCalendarPhase:@"browser-unavailable"
                message:@"Could not open Google sign-in. Choose Connect Google Calendar to try again."];
        } else {
            self.googleCalendarChanges = nil;
            [self settleGoogleCalendarPhase:@"disconnected" message:[op isEqual:@"calendar-cancel-sign-in"] ?
                @"Google Calendar sign-in canceled." : @"Google Calendar disconnected locally."];
        }
        return;
    }
    if ([op isEqual:@"gmail-activity"]) {
        [self settleIndependentAccountStatus:@"Gmail activity read." result:@{
            @"profile":result[@"profile"], @"accepted":result[@"accepted"],
            @"refused":result[@"refused"], @"unconfirmed":result[@"unconfirmed"]}];
        return;
    }
    if ([op isEqual:@"gmail-status"]) { [self receiveGmailStatus:result];return; }
    if (gmailStorageOperation(op)) {
#ifdef CANVAS_SIGNED_STORAGE
        if ([op isEqual:@"gmail-storage-status"]) { [self receiveGmailStorageStatus:result];return; }
        BOOL reconnect = [result[@"profile"] isEqual:@"gmail-saved-reconnect-v1"];
        BOOL resumed = [op isEqual:@"gmail-resume-sender"] && !reconnect;
        long long previous = self.gmailExpectedGeneration.longLongValue;
        if (!self.gmailExpectedGeneration || (resumed && previous == LLONG_MAX) ||
            [result[@"generation"] longLongValue] != previous + (resumed ? 1 : 0)) {
            [self unavailable];return;
        }
        [self canvasSettled:reconnect ? @"This saved sign-in needs a new Google sign-in. Forget it in Saved Gmail, then connect Gmail again." :
            (resumed ? [@"Gmail resumed as " stringByAppendingString:result[@"email"]] :
            ([op isEqual:@"gmail-retain-sender"] ? @"Gmail sign-in saved in Keychain on this Mac." : @"No saved Gmail sign-in remains for this account."))];
#else
        [self unavailable];
#endif
        return;
    }
    if (gmailOperation(op)) {
        long long previous = self.gmailExpectedGeneration.longLongValue;
        if (!self.gmailExpectedGeneration || previous == LLONG_MAX || [result[@"generation"] longLongValue] != previous+1) {
            [self unavailable];return;
        }
        if ([op isEqual:@"gmail-begin"]) {
            if (![self openGmailAuthorization:[NSURL URLWithString:result[@"authorization_url"]]]) {
                self.gmailExpectedGeneration = result[@"generation"];
                self.gmailAction = @"browser-open-failed";
                [self sendCanvas:@"gmail-cancel-sign-in" fields:@{@"generation":result[@"generation"], @"human_confirmed":@YES}];
                return;
            }
            [self settleGmailSenderPhase:@"awaiting-consent" message:@"Finish Gmail sign-in in your browser, then ask for Gmail status."];
        } else if ([self.gmailAction isEqual:@"browser-open-failed"]) {
            [self settleGmailSenderPhase:@"browser-unavailable" message:@"Could not open Google sign-in. Choose Connect Gmail to try again."];
        } else if ([op isEqual:@"gmail-cancel-sign-in"]) {
            [self settleGmailSenderPhase:@"disconnected" message:@"Gmail sign-in canceled."];
        } else [self settleGmailSenderPhase:@"disconnected" message:@"Gmail disconnected locally."];
        return;
    }
    if([op isEqual:@"tutor-cancel"]){[self canvasSettled:@"Canvas read canceled."];return;}
    if ([op isEqual:@"discover-calendar"]) {
        if (![result[@"course_id"] isEqual:self.canvasDraftEvidence[@"course"]] ||
            ![result[@"day"] isEqual:self.canvasAssignment[@"calendar_day"]] ||
            ![(result[@"course_time_zone"] ?: NSNull.null)
                isEqual:(self.canvasDraftEvidence[@"course_time_zone"] ?: NSNull.null)] ||
            ![(result[@"section_id"] ?: NSNull.null)
                isEqual:(self.canvasDiscoveryPending[@"section_id"] ?: NSNull.null)]) { [self unavailable];return; }
        [self settleCalendar:result preserveDraft:YES];return;
    }
    if ([op isEqual:@"inspect-syllabus-file"]) {
        if (![result[@"course_id"] isEqual:self.canvasFileEvidence[@"course"]] ||
            ![result[@"file_id"] isEqual:self.canvasAssignment[@"file_id"]] ||
            !canvasFileSelection(self.canvasFileEvidence, self.canvasDiscoveryPending,
                self.canvasAssignment[@"file_ticket"], result[@"file_id"])) { [self unavailable];return; }
#ifdef CANVAS_REVIEWED_PDF
        [self confirmSyllabusPDF:result];
#else
        [self settleSyllabusFile:result];
#endif
        return;
    }
#ifdef CANVAS_REVIEWED_PDF
    if ([op isEqual:@"read-syllabus-pdf"]) {
        CanvasPDFReviewJob *job=self.canvasPDFJob;
        if(!job.current || ![result[@"course_id"] isEqual:job.binding[@"course_id"]] ||
           ![result[@"file_id"] isEqual:job.binding[@"file_id"]] ||
           ![result[@"metadata_sha256"] isEqual:job.binding[@"metadata_sha256"]] ||
           ![result[@"content_sha256"] isEqual:job.contentDigest]){[self unavailable];return;}
        [self settleSyllabusFile:result];return;
    }
#endif
    if (canvasDiscovery(op)) {
        BOOL agenda = [op isEqual:@"discover-assignment-deadlines"];
        BOOL courses = [op isEqual:@"discover-courses"], listing=agenda || [op isEqual:@"discover-assignments"];
        NSString *expected = self.canvasAssignment[courses ? @"course_clue" :
            listing ? @"assignment_course_id" : @"syllabus_course_id"];
        if (![result[courses ? @"course_clue" : @"course_id"] isEqual:expected] ||
            (agenda && ![result[@"deadline_window"] isEqual:self.canvasAssignment[@"deadline_window"]])) { [self unavailable];return; }
        PageReply *pending = self.canvasPageReply;
        self.canvasPageReply = nil;
        NSDictionary *binding = self.canvasDiscoveryPending;
#ifdef CANVAS_REVIEWED_PDF
        BOOL pdfAvailable=[self canReviewSyllabusPDF];
#endif
        NSString *search = self.canvasAssignment[@"assignment_search"];
        BOOL instructorOnly=[self.canvasAssignment[@"instructor_only"] boolValue];
        NSDictionary *reviewOrigin = canvasProfessorOrigin(self.canvasAssignment);
        [self canvasSettled:@"Canvas discovery ready."];
        if (instructorOnly) {
            NSMutableArray *names=[NSMutableArray array];
            NSArray *sections=result[@"student_sections"];
            for (NSDictionary *teacher in result[@"teachers"]) {
                id section=teacher[@"section_id"];
                NSString *name=teacher[@"name"];
                if (!canvasDraftText(name,256,NO) || [name containsString:@"@"]) name=@"";
                [names addObject:@{@"name":name, @"section_id":section,
                    @"matches_section":@([sections containsObject:section])}];
            }
            [pending resolve:@{@"profile":@"canvas-instructor-names-v1",@"origin":result[@"origin"],
                @"course_id":result[@"course_id"],@"teachers":names,@"resource_sha256":result[@"resource_sha256"]}];
            return;
        }
        NSDictionary *pageResult = result;
        if (courses && binding) {
            NSArray *ids = [result[@"matches"] valueForKey:@"course_id"];
            NSMutableDictionary *courseChoice = [@{@"binding":binding, @"courses":ids,
                @"course_observed":@(NSProcessInfo.processInfo.systemUptime)} mutableCopy];
            if (reviewOrigin.count) {
                [courseChoice addEntriesFromDictionary:reviewOrigin];
            } else {
                NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
                courseChoice[@"navigation_ticket"] = ticket;
                if (ids.count) {
                    NSMutableDictionary *view=[result mutableCopy];
                    view[@"course_navigation_ticket"]=ticket;
                    pageResult=view;
                }
            }
            self.canvasDiscoveryChoice = [courseChoice copy];
        }
        NSArray *assignments = agenda ? [result[@"in_window"] arrayByAddingObjectsFromArray:result[@"unresolved"]] :
            result[@"matches"];
        if (listing && binding && (assignments.count || result[@"assignment_continuation"])) {
            NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            NSMutableDictionary *pageChoice=[@{@"binding":binding, @"ticket":ticket, @"course_id":result[@"course_id"],
                @"assignments":[assignments valueForKey:@"assignment_id"],
                @"observed":@(NSProcessInfo.processInfo.systemUptime)} mutableCopy];
            if (result[@"assignment_continuation"]) pageChoice[@"assignment_continuation"] = result[@"assignment_continuation"];
            if (search) pageChoice[@"assignment_search"] = search;
            if (agenda) pageChoice[@"deadline_window"] = result[@"deadline_window"];
            self.canvasDiscoveryChoice = pageChoice;
            NSMutableDictionary *view=[result mutableCopy];
            [view removeObjectForKey:@"assignment_continuation"];
            if (result[@"assignment_continuation"]) view[@"next_page_available"] = @YES;
            view[@"assignment_list_ticket"]=ticket;
            pageResult=view;
        }
        if (!courses && !listing && binding && [result[@"teachers"] count]) {
            NSString *draftTicket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            NSMutableDictionary *evidence = [@{@"binding":binding, @"teachers":result[@"teachers"],
                @"course":result[@"course_id"], @"ticket":draftTicket,
                @"student_sections":result[@"student_sections"],
                @"syllabus_summary":canvasDraftSyllabusSummary(result)} mutableCopy];
            if (result[@"course_time_zone"]) evidence[@"course_time_zone"] = result[@"course_time_zone"];
            [evidence addEntriesFromDictionary:reviewOrigin];
            self.canvasDraftEvidence = evidence;
            NSMutableDictionary *draftable = [result mutableCopy];
            draftable[@"draft_ticket"] = draftTicket;
            pageResult = draftable;
        }
        if (!courses && binding && [result[@"file_references"] count]) {
            NSString *ticket = [[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            NSMutableDictionary *evidence = [@{@"binding":binding, @"course":result[@"course_id"],
                @"files":result[@"file_references"], @"ticket":ticket} mutableCopy];
            [evidence addEntriesFromDictionary:reviewOrigin];
            self.canvasFileEvidence = [evidence copy];
            NSMutableDictionary *files = [pageResult mutableCopy];
            files[@"file_ticket"] = ticket;
#ifdef CANVAS_REVIEWED_PDF
            if(pdfAvailable)files[@"pdf_review_available"]=@YES;
#endif
            pageResult = files;
        }
        [pending resolve:pageResult];
        return;
    }
    if(canvasLocalAssignmentOperation(op)){[self receiveCanvasLocalAssignment:result operation:op];return;}
    if(canvasRetentionOperation(op)){
        NSDictionary *request=self.canvasRetentionRequest;
        for(NSString *key in @[@"ticket",@"generation",@"course_id",@"assignment_id",@"resource_sha256"]){
            if(![request[key] isEqual:result[key]]){[self unavailable];return;}
        }
        PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
        NSDictionary *preview=self.canvasPlanningReceipt;
        [self canvasSettled:@"Canvas assignment saved on this Mac."];
        self.canvasPlanningReceipt=preview;
        [pending resolve:@{@"profile":@"canvas-assignment-saved-v1",@"course_id":result[@"course_id"],
            @"assignment_id":result[@"assignment_id"],@"resource_sha256":result[@"resource_sha256"]}];
        return;
    }
    if([op isEqual:@"tutor"]){
        if(![result[@"course_id"] isEqual:self.canvasAssignment[@"course_id"]] ||
           ![result[@"assignment_id"] isEqual:self.canvasAssignment[@"assignment_id"]] ||
           (result[@"explanation"]!=nil)!=[self.canvasAssignment[@"explain"] boolValue] ||
           (result[@"planning_claims"]!=nil)!=[self.canvasAssignment[@"planning_preview"] boolValue] ||
           ![(result[@"question_number"] ?: NSNull.null) isEqual:(self.canvasAssignment[@"question_number"] ?: NSNull.null)] ||
           ![(result[@"source_lines"] ?: NSNull.null) isEqual:(self.canvasAssignment[@"source_lines"] ?: NSNull.null)] ||
           (self.canvasAssignment[@"expected_resource_sha256"] &&
            ![result[@"resource_sha256"] isEqual:self.canvasAssignment[@"expected_resource_sha256"]])){
            [self unavailable];return;
        }
        PageReply *pending=self.canvasPageReply;self.canvasPageReply=nil;
        NSDictionary *binding=self.canvasTutorBinding;
        NSString *sourceTicket=self.canvasTutorTicket;
        [self canvasSettled:result[@"explanation"]?@"Canvas explanation ready.":@"Canvas instructions read."];
        NSMutableDictionary *view=[result mutableCopy];
        if (pending && binding && !result[@"planning_claims"]) {
            NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            self.canvasAssignmentProfessorReceipt=@{@"binding":binding, @"ticket":ticket,
                @"observed":@(NSProcessInfo.processInfo.systemUptime), @"course_id":result[@"course_id"],
                @"assignment_id":result[@"assignment_id"], @"resource_sha256":result[@"resource_sha256"]};
            view[@"professor_ticket"]=ticket;
            NSString *navigation=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            NSMutableDictionary *navigationReceipt=[self.canvasAssignmentProfessorReceipt mutableCopy];
            navigationReceipt[@"ticket"]=navigation;
            self.canvasAssignmentNavigationReceipt=[navigationReceipt copy];
            view[@"assignment_navigation_ticket"]=navigation;
        }
        if (pending && binding && !result[@"explanation"]) {
            NSString *ticket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
            self.canvasPlanningReceipt=@{@"binding":binding, @"ticket":ticket,
                @"observed":@(NSProcessInfo.processInfo.systemUptime),
                @"course_id":result[@"course_id"], @"assignment_id":result[@"assignment_id"],
                @"resource_sha256":result[@"resource_sha256"]};
            view[@"planning_ticket"]=ticket;
            [view removeObjectForKey:@"retention_available"];
            if([result[@"retention_available"] boolValue] && result[@"planning_claims"] && canvasPattern(sourceTicket,@"\\A[a-f0-9]{32}\\z",32)){
                NSString *saveTicket=[[NSUUID.UUID.UUIDString lowercaseString] stringByReplacingOccurrencesOfString:@"-" withString:@""];
                NSMutableDictionary *offer=[self.canvasPlanningReceipt mutableCopy];
                offer[@"ticket"]=saveTicket;offer[@"source_ticket"]=sourceTicket;
                offer[@"title"]=result[@"planning_claims"][@"title"];
                self.canvasRetentionOffer=[offer copy];
                view[@"assignment_save_ticket"]=saveTicket;
            }
        }
        [pending resolve:view];
        return;
    }
    if(![op isEqual:@"status"]){
        long long previous=self.canvasGeneration.longLongValue, next=[result[@"generation"] longLongValue];
        BOOL advances=[op isEqual:@"begin"] || [op isEqual:@"disconnect"] || [op isEqual:@"resume-refresh"];
        if(advances?(previous==LLONG_MAX || next!=previous+1):
           (next!=previous && !([op isEqual:@"cancel"] && previous<LLONG_MAX && next==previous+1))){
            [self unavailable];return;
        }
    }
    BOOL initialCanvasConnectionStatus = self.canvasGeneration == nil;
    BOOL canvasConnectionChanged = ![self.canvasGeneration isEqual:result[@"generation"]];
    BOOL canvasAccessLost = [self.canvasPhase isEqual:@"connected"] && ![result[@"phase"] isEqual:@"connected"];
    self.canvasGeneration=result[@"generation"];
    self.canvasPhase=result[@"phase"];
    if (canvasConnectionChanged || canvasAccessLost) {
        NSString *notice = [NSString stringWithFormat:
            @"window.dispatchEvent(new CustomEvent('imperium-canvas-connection-changed',{detail:{initial:%@}}))",
            initialCanvasConnectionStatus ? @"true" : @"false"];
        [self.chat evaluateJavaScript:notice completionHandler:nil];
    }
#ifdef CANVAS_SIGNED_STORAGE
    if (canvasStorageOperation(op)) {
        BOOL forget = [op isEqual:@"forget-refresh"];
        if (![result[@"user_id"] isEqual:self.canvasStorageUser] ||
            (!forget && (![result[@"phase"] isEqual:@"connected"] ||
                ![result[@"credential_retention"] isEqual:@"access in process memory; protected refresh configured"]))) {
            [self canvasSettled:@"Canvas storage could not be confirmed."];
            return;
        }
        [self canvasSettled:forget ? @"Saved Canvas sign-in removed." :
            ([op isEqual:@"resume-refresh"] ? @"Canvas connection resumed." : @"Canvas connection saved on this Mac.")];
        return;
    }
#endif
    if([op isEqual:@"status"]){
        if (self.canvasWorkFitPendingRead) {
            [self dispatchCanvasCalendarWorkFit:result];return;
        }
        NSString *phase = result[@"phase"];
        BOOL signInAlreadyConnected = self.canvasSignInOrigin &&
            [@[@"connected", @"refresh-required"] containsObject:phase];
        if (self.canvasStatusOnly || signInAlreadyConnected) {
            NSString *host = [NSURL URLWithString:self.canvasPublisher[@"origin"]].host;
            NSString *account = [result[@"user_id"] isKindOfClass:NSString.class] ? result[@"user_id"] : nil;
            NSString *message;
            if ([phase isEqual:@"connected"] || [phase isEqual:@"refresh-required"]) {
                BOOL expired = [phase isEqual:@"refresh-required"];
                message = [NSString stringWithFormat:@"%@%@%@%@", expired ?
                    @"Canvas access expired" : @"Canvas is connected",
                    host ? [@" at " stringByAppendingString:host] : @"",
                    account ? [NSString stringWithFormat:@" (account ID %@).", account] : @".",
                    expired ? @" Choose Connect Canvas to review recovery." : @""];
            } else if ([phase isEqual:@"disconnected"]) {
                message = @"Canvas is disconnected.";
            } else if ([@[@"expired", @"declined", @"reconnect-required"] containsObject:phase]) {
                message = @"Canvas needs a new sign-in.";
            } else if ([@[@"authorizing", @"exchanging", @"refreshing"] containsObject:phase]) {
                message = @"Canvas sign-in or refresh is in progress.";
            } else {
                message = @"Canvas status is unavailable.";
            }
            if (self.canvasStatusDraftTicket) {
                NSDictionary *draft=self.canvasDraftEvidence;
                NSDictionary *binding=draft[@"binding"];
                BOOL current=[phase isEqual:@"connected"] && [self.canvasStatusDraftTicket isEqual:draft[@"ticket"]] &&
                    [binding[@"owner"] isEqual:self.canvasOwner] &&
                    [binding[@"generation"] isEqual:result[@"generation"]] &&
                    [binding[@"connection"] isEqual:result[@"connection_id"]] &&
                    [binding[@"origin"] isEqual:result[@"origin"]] &&
                    [binding[@"user"] isEqual:result[@"user_id"]];
                NSDictionary *file=self.canvasFileEvidence;
                if (!current || ![file[@"binding"] isEqual:binding] || ![file[@"course"] isEqual:draft[@"course"]]) file=nil;
                PageReply *pending=self.canvasConnectReply;
                self.canvasConnectReply=nil;
                [self canvasSettled:message];
                if (current) {
                    self.canvasDraftEvidence=draft;
                    self.canvasFileEvidence=file;
                }
                [pending resolve:@{@"profile":@"canvas-draft-status-v1",@"message":message,@"draft_current":@(current)}];
            } else [self canvasSettled:message];
            return;
        }
        if(self.canvasPageReply){
            if (self.canvasAssignment[@"saved_action"] || self.canvasAssignment[@"canvas_action"] || self.canvasAssignment[@"saved_next_ticket"])
                [self confirmCanvasLocalAssignment:result];
            else if (self.canvasAssignment[@"assignment_save_ticket"]) [self confirmCanvasRetention:result];
            else if (self.canvasAssignment[@"course_navigation_ticket"] || self.canvasAssignment[@"assignment_navigation_ticket"])
                [self confirmCanvasCourseNavigation:result];
            else if (self.canvasAssignment[@"agenda_action"]) [self confirmCanvasAgendaBriefing:result];
            else if (self.canvasAssignment[@"assignment_work_fit_ticket"]) [self confirmCanvasWorkFit:result];
            else if (self.canvasAssignment[@"assignment_plan_ticket"]) [self confirmCanvasPlanningPreview:result];
            else if (self.canvasAssignment[@"file_ticket"]) [self confirmSyllabusFile:result];
            else if (self.canvasAssignment[@"course_clue"] || self.canvasAssignment[@"syllabus_course_id"] ||
                     self.canvasAssignment[@"assignment_course_id"])
                [self confirmCanvasDiscovery:result];
            else if (self.canvasAssignment[@"calendar_day"]) [self confirmCanvasCalendar:result];
            else if (self.canvasAssignment[@"draft_ticket"]) [self confirmCanvasDraft:result];
            else [self confirmCanvasTutoring:result];
            return;
        }
        if (self.canvasConnectReply && [result[@"phase"] isEqual:@"refresh-required"]) {
            [self confirmCanvas:result];
            return;
        }
        if (self.canvasConnectReply && [result[@"phase"] isEqual:@"connected"]) {
#ifdef CANVAS_SIGNED_STORAGE
            if (self.canvasStorageOwner && self.canvasStorageChannel) {
                [self confirmCanvas:result];
                return;
            }
#endif
            [self canvasSettled:@"Canvas is already connected. Use Canvas… in the native toolbar to disconnect locally."];
            return;
        }
        if([@[@"authorizing",@"exchanging",@"refreshing",@"closed"] containsObject:result[@"phase"]])
            [self canvasSettled:@"Canvas is busy or unavailable."];
        else [self confirmCanvas:result];
    }else if([op isEqual:@"begin"])[self presentCanvasURL:[NSURL URLWithString:result[@"authorization_url"]]];
    else if([op isEqual:@"cancel"] && self.canvasLoginCanceled && [result[@"phase"] isEqual:@"disconnected"])
        [self canvasSettled:@"Canvas sign-in was canceled. Choose Connect Canvas to try again."];
    else if([op isEqual:@"cancel"] && self.canvasBrowserStartFailed && [result[@"phase"] isEqual:@"disconnected"])
        [self canvasSettled:@"Could not open Canvas sign-in. Choose Connect Canvas to try again."];
    else if([op isEqual:@"callback"] && [result[@"phase"] isEqual:@"declined"])
        [self canvasSettled:@"Canvas sign-in was declined. Choose Connect Canvas to try again."];
    else if([result[@"phase"] isEqual:@"connected"])
        [self canvasSettled:@"Canvas signed in. Course access is not enabled."];
    else [self canvasSettled:[op isEqual:@"disconnect"]?@"Canvas disconnected locally.":@"Canvas sign-in did not complete."];
}
- (void)receive:(NSData *)data {
    if(self.failed)return;
    if(!self.buffer)self.buffer=[NSMutableData data];
    const unsigned char *cursor=data.bytes;
    NSUInteger left=data.length;
    while(left && !self.failed){
        const unsigned char *newline=memchr(cursor,'\n',left);
        NSUInteger length=newline?(NSUInteger)(newline-cursor):left;
        if(length>8191-self.buffer.length){[self unavailable];return;}
        [self.buffer appendBytes:cursor length:length];
        if(!newline)return;
        cursor+=length+1;left-=length+1;
        id packet=[NSJSONSerialization JSONObjectWithData:self.buffer options:0 error:nil];
        [self.buffer setLength:0];
        if([packet isKindOfClass:NSDictionary.class] && [packet[@"profile"] isEqual:@"owned-canvas-auth-response-v1"]){[self receiveCanvas:packet];continue;}
        BOOL inspection=keys(packet,@[@"profile",@"id",@"ok",@"inspection",@"reason"]);
        BOOL maintenance=keys(packet,@[@"profile",@"id",@"ok",@"result",@"reason"]);
        BOOL reopen=keys(packet,@[@"profile",@"id",@"ok",@"status",@"reason"]);
        if((!inspection && !maintenance && !reopen && !keys(packet,@[@"id",@"ok",@"status",@"reason"])) || !integer(packet[@"id"]) || [packet[@"id"] longLongValue]<0 || [packet[@"id"] longLongValue]>2147483647){[self unavailable];return;}
        NSInteger number=[packet[@"id"] integerValue];if(number<self.latest){self.lastMaintenanceInspection=nil;self.maintenanceRequest=0;continue;}
        if(number!=self.latest){[self unavailable];return;}
        if(inspection && [self.latestCommand isEqual:@"inspect-maintenance"]){
            if(number!=self.maintenanceRequest || self.quitting || self.hasStateOwner || !validMaintenanceInspection(packet,self.setup)){[self unavailable];return;}
            self.awaiting=NO;
            self.lastMaintenanceInspection=[packet[@"ok"] boolValue]?[packet[@"inspection"] copy]:nil;
            if(self.lastMaintenanceInspection)[self confirmMaintenance:self.lastMaintenanceInspection];
            else{self.maintenanceRequest=0;[self setStatusText:(@"Recovery inspection unavailable. No state changed or service started. Refresh before another request.")];}
            continue;
        }
        if(maintenance){
            if(number!=self.maintenanceRequest || ![self.latestCommand isEqual:@"maintain"] || self.quitting || self.hasStateOwner || !validMaintenance(packet)){[self unavailable];return;}
            self.awaiting=NO;self.maintenanceRequest=0;self.lastMaintenanceInspection=nil;
            if([packet[@"ok"] boolValue])self.recoveryOutcomeUnknown=NO;
            self.lastMaintenanceOutcome=[packet[@"ok"] boolValue]?@"Retained permissions disabled; recovery still required; nothing started. A previous process may still exist.":([packet[@"reason"] isEqual:@"maintenance-outcome-unknown"]?@"Recovery action outcome unknown. Saved state may have partly changed. Nothing started here; a previous process may still exist. Review again.":@"Recovery action unavailable. No maintenance change confirmed; nothing started. Review again.");
            if([packet[@"reason"] isEqual:@"maintenance-outcome-unknown"])self.recoveryOutcomeUnknown=YES;
            [self setStatusText:@"Recovery request finished."];
            continue;
        }
        if(inspection){
            BOOL canvas=[self.latestCommand isEqual:@"inspect-canvas-retention"];
            BOOL planning=[self.latestCommand isEqual:@"inspect-reviewed-planning"];
            if(number!=self.inspectionRequest || !inspectionCommand(self.latestCommand) || self.quitting ||
               !(planning?validReviewedPlanningInspection(packet,self.setup):
                 canvas?validCanvasRetentionInspection(packet,self.setup):validInspection(packet,self.setup))){[self unavailable];return;}
            self.lastInspection=([packet[@"ok"] boolValue])?[packet[@"inspection"] copy]:nil;
            [self refreshReopenControls];
            self.awaiting=NO;self.inspectionRequest=0;self.inspectButton.enabled=[packet[@"ok"] boolValue];
            if([packet[@"ok"] boolValue]){[self setStatusText:(@"Read-only inspection complete. No start, adoption or renewed permissions.")];[self showInspection:packet[@"inspection"]];}
            else [self setStatusText:(@"Inspection unavailable. No state was adopted or recovery cleared. Refresh status before another request.")];
            continue;
        }
        if(reopen){
            BOOL memory=[self.latestCommand isEqual:@"adopt-memory"];
            BOOL canvas=[self.latestCommand isEqual:@"adopt-canvas-retention"];
            BOOL planning=[self.latestCommand isEqual:@"adopt-reviewed-planning"];
            if(number!=self.reopenRequest || (!memory && !canvas && !planning && ![self.latestCommand isEqual:@"adopt-empty"]) ||
               self.quitting || !(planning?validReviewedPlanningReopen(packet):canvas?validCanvasRetentionReopen(packet):memory?validMemoryReopen(packet):validReopen(packet))){[self unavailable];return;}
            self.reopenRequest=0;self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
            if([packet[@"ok"] boolValue]){self.reviewed=YES;self.hasStateOwner=YES;self.localPlanningOwner=planning;}
            NSMutableDictionary *normal=[packet mutableCopy];[normal removeObjectForKey:@"profile"];
            if([normal[@"reason"] isEqual:@"empty-reopen-unavailable"] || [normal[@"reason"] isEqual:@"memory-reopen-unavailable"] || [normal[@"reason"] isEqual:@"canvas-retention-reopen-unavailable"] || [normal[@"reason"] isEqual:@"reviewed-planning-reopen-unavailable"])normal[@"reason"]=@"start-unavailable";
            packet=normal;
        }
        if([self.latestCommand isEqual:@"inspect-maintenance"] || [self.latestCommand isEqual:@"maintain"] || inspectionCommand(self.latestCommand) || (( [self.latestCommand isEqual:@"adopt-empty"] || [self.latestCommand isEqual:@"adopt-memory"] || [self.latestCommand isEqual:@"adopt-canvas-retention"] || [self.latestCommand isEqual:@"adopt-reviewed-planning"]) && !reopen) || !validPacket(packet)){[self unavailable];return;}
#ifdef CANVAS_REVIEWED_PDF
        // A valid current controller status is emitted only after role adoption.
        [self finishPDFBootstrapAdoption];
#endif
        [self finishSMSBootstrapAdoption];
        self.awaiting=NO;NSDictionary *s=packet[@"status"];
        if([s[@"owned_handle"] boolValue])self.hasStateOwner=YES;
        BOOL running=[s[@"phase"] isEqual:@"running-reported"];
        NSString *url=running?s[@"url"]:nil;
        self.runtimeURL=running?url:nil;self.openButton.enabled=self.runtimeURL!=nil;
        self.canvasButton.enabled=running && !self.localPlanningOwner && !self.quitting && !self.canvasRequest && !self.canvasSession && !self.canvasSheet;
        self.startButton.enabled=![s[@"child_alive"] boolValue] && ![s[@"phase"] isEqual:@"starting"] && ![s[@"closed"] boolValue] && ![s[@"phase"] isEqual:@"cleanup-uncertain"];
        self.maintenanceButton.enabled=!self.hasStateOwner && !self.failed && !self.quitting && !self.window.attachedSheet;
        self.inspectButton.enabled=self.startButton.enabled && ![s[@"owned_handle"] boolValue];
        if(!self.inspectButton.enabled)self.lastInspection=nil;
        [self refreshReopenControls];
        [self setStatusText:([NSString stringWithFormat:@"Local process: %@. %@\nBrowser connection: not observed. Read permission: not observed. No automatic restart.",s[@"phase"],[packet[@"ok"] boolValue]?@"Child-reported address is not a health check.":@"Request unavailable; inspect status before retrying."])];
        if(!running)[self discardChat];
        if(running && number==self.openRequest){[self showChat];self.openRequest=0;}
        if(self.quitting && (![s[@"closed"] boolValue] || [s[@"owned_handle"] boolValue] || [s[@"child_alive"] boolValue])){[self unavailable];return;}
        if(self.quitting && [s[@"closed"] boolValue] && ![s[@"owned_handle"] boolValue] && ![s[@"child_alive"] boolValue]){self.approvedQuit=YES;[self.input closeFile];
#ifdef CANVAS_REVIEWED_PDF
            [self.canvasPDFMailbox closeFile];self.canvasPDFMailbox=nil;self.canvasPDFPackage=nil;
#endif
#ifdef CANVAS_SIGNED_STORAGE
            [self.canvasStorageChannel closeFile];
            self.canvasStorageChannel = nil;
            self.canvasStorageOwner = nil;
#endif
            [NSApp replyToApplicationShouldTerminate:YES];}
    }
}
- (void)send:(NSString *)command {
    if(self.failed)return;
    if(self.awaiting && [self.latestCommand isEqual:@"maintain"]){self.recoveryOutcomeUnknown=YES;[self setStatusText:(@"")];}
    self.awaiting=YES;self.openRequest=0;self.latest=++self.sequence;
    self.maintenanceRequest=0;self.lastMaintenanceInspection=nil;self.maintenanceButton.enabled=NO;
    self.reopenRequest=0;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;if(![command isEqual:@"status"])self.lastInspection=nil;
    if([command isEqual:@"inspect-maintenance"])self.maintenanceRequest=self.latest;
    self.latestCommand=command;self.inspectionRequest=inspectionCommand(command)?self.latest:0;
    NSData *raw=[NSJSONSerialization dataWithJSONObject:@{@"id":@(self.latest),@"command":command} options:0 error:nil];NSMutableData *line=[raw mutableCopy];[line appendBytes:"\n" length:1];
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)sendReopen:(NSDictionary *)acknowledgement {
    if(self.failed)return;self.awaiting=YES;self.openRequest=0;self.latest=++self.sequence;
    self.maintenanceRequest=0;self.lastMaintenanceInspection=nil;self.maintenanceButton.enabled=NO;
    self.latestCommand=@"adopt-empty";self.reopenRequest=self.latest;self.inspectionRequest=0;self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    NSData *raw=[NSJSONSerialization dataWithJSONObject:@{@"id":@(self.latest),@"command":@"adopt-empty",@"acknowledgement":acknowledgement} options:0 error:nil];
    if(!raw || raw.length+9>8192){[self unavailable];return;}
    NSMutableData *line=[NSMutableData dataWithData:[@"@reopen " dataUsingEncoding:NSASCIIStringEncoding]];[line appendData:raw];[line appendBytes:"\n" length:1];
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)sendMemoryReopen:(NSDictionary *)acknowledgement {
    if(self.failed)return;self.awaiting=YES;self.openRequest=0;self.latest=++self.sequence;
    self.maintenanceRequest=0;self.lastMaintenanceInspection=nil;self.maintenanceButton.enabled=NO;
    self.latestCommand=@"adopt-memory";self.reopenRequest=self.latest;self.inspectionRequest=0;self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    NSData *raw=[NSJSONSerialization dataWithJSONObject:@{@"id":@(self.latest),@"command":@"adopt-memory",@"acknowledgement":acknowledgement} options:0 error:nil];
    if(!raw || raw.length+9>8192){[self unavailable];return;}
    NSMutableData *line=[NSMutableData dataWithData:[@"@memory " dataUsingEncoding:NSASCIIStringEncoding]];[line appendData:raw];[line appendBytes:"\n" length:1];
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)sendCanvasRetentionReopen:(NSDictionary *)acknowledgement {
    [self sendPlanningReopen:acknowledgement canvas:YES];
}
- (void)sendPlanningReopen:(NSDictionary *)acknowledgement canvas:(BOOL)canvas {
    if(self.failed)return;
    self.awaiting=YES;self.openRequest=0;self.latest=++self.sequence;
    self.maintenanceRequest=0;self.lastMaintenanceInspection=nil;self.maintenanceButton.enabled=NO;
    self.latestCommand=canvas?@"adopt-canvas-retention":@"adopt-reviewed-planning";self.reopenRequest=self.latest;
    self.inspectionRequest=0;self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    NSData *raw=[NSJSONSerialization dataWithJSONObject:@{@"id":@(self.latest),@"command":self.latestCommand,
        @"acknowledgement":acknowledgement} options:0 error:nil];
    if(!raw || raw.length+9>8192){[self unavailable];return;}
    NSMutableData *line=[NSMutableData dataWithData:[(canvas?@"@retain ":@"@planrw ") dataUsingEncoding:NSASCIIStringEncoding]];
    [line appendData:raw];[line appendBytes:"\n" length:1];
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)sendMaintenance:(NSDictionary *)acknowledgement {
    if(self.failed)return;
    self.lastMaintenanceOutcome=nil;[self setStatusText:@"Disabling retained permissions… Recovery will remain required."];
    self.awaiting=YES;self.openRequest=0;self.latest=++self.sequence;self.latestCommand=@"maintain";self.maintenanceRequest=self.latest;
    self.inspectionRequest=0;self.reopenRequest=0;self.lastInspection=nil;self.lastMaintenanceInspection=nil;
    self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;self.maintenanceButton.enabled=NO;self.inspectButton.enabled=NO;self.startButton.enabled=NO;
    NSData *raw=[NSJSONSerialization dataWithJSONObject:@{@"id":@(self.latest),@"command":@"maintain",@"acknowledgement":acknowledgement} options:0 error:nil];
    if(!raw || raw.length+9>8192){[self unavailable];return;}
    NSMutableData *line=[NSMutableData dataWithData:[@"@quaran " dataUsingEncoding:NSASCIIStringEncoding]];[line appendData:raw];[line appendBytes:"\n" length:1];
    @try{[self.input writeData:line];}@catch(NSException *error){[self unavailable];}
}
- (void)confirmMaintenance:(NSDictionary *)value {
    if(self.failed || self.quitting || self.awaiting || self.hasStateOwner || self.window.attachedSheet || self.lastMaintenanceInspection!=value || self.maintenanceRequest!=self.latest)return;
    NSInteger ticket=self.maintenanceRequest;
    NSAlert *alert=[NSAlert new];alert.messageText=@"Disable retained permissions for this saved state?";
    alert.informativeText=@"This disables retained grants and pending task intent. Notes, receipts, sources, permit history and provider files are preserved. Recovery remains required. It does not reconcile history, renew consent or start a service. A previously started local VANCE process may still run: this action does not stop it or prove it stopped. Confirm only the exact state below.";
    alert.accessoryView=readOnlyDetails(inspectionDescription(value));[alert addButtonWithTitle:@"Disable retained permissions"];[alert addButtonWithTitle:@"Cancel"];self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;if(current)self.inspectionSheet=nil;
        if(current && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting && !self.awaiting && !self.hasStateOwner && self.latest==ticket && self.maintenanceRequest==ticket && self.lastMaintenanceInspection==value){
            NSDictionary *ack=maintenanceAcknowledgement(value,self.setup);if(ack){[self setStatusText:(@"Disabling retained permissions… Recovery will remain required.")];[self sendMaintenance:ack];}
        }else if(current){self.lastMaintenanceInspection=nil;self.maintenanceRequest=0;}
    }];
}
- (void)reviewRecovery:(id)sender {
    if(self.failed || self.quitting || self.awaiting || self.hasStateOwner || !self.maintenanceButton.enabled || self.window.attachedSheet)return;
    [self cancelInspectionUI];NSInteger ticket=self.latest;
    NSAlert *alert=[NSAlert new];alert.messageText=@"Inspect this saved state for recovery?";
    alert.informativeText=@"This reads the configured local database pair to check format, size and the current ACTIVE or quarantined state. Text is not displayed or sent to AI/accounts. This inspection changes nothing, starts nothing and does not prove a previous process stopped. A separate confirmation is required to disable retained permissions.";
    alert.accessoryView=readOnlyDetails([NSString stringWithFormat:@"Local state:\n%@\n\nRelease:\n%@\nRecord SHA-256:\n%@",self.setup[@"state"],self.setup[@"release"],self.setup[@"record_sha256"]]);
    [alert addButtonWithTitle:@"Inspect for recovery"];[alert addButtonWithTitle:@"Cancel"];self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;if(current)self.inspectionSheet=nil;
        if(current && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting && !self.awaiting && !self.hasStateOwner && self.latest==ticket){self.startButton.enabled=NO;self.inspectButton.enabled=NO;[self setStatusText:(@"Inspecting saved state for recovery…")];[self send:@"inspect-maintenance"];}
    }];
}
- (void)refreshReopenControls {
    BOOL canvas=[self.lastInspection[@"profile"] isEqual:@"owned-canvas-retention-inspection-v1"];
    BOOL eligible=!self.failed && !self.quitting && !self.hasStateOwner && self.lastInspection && ![self.lastInspection[@"recovery_required"] boolValue];
    BOOL planning=[self.lastInspection[@"profile"] isEqual:@"owned-reviewed-planning-inspection-v1"];
    self.reopenButton.enabled=eligible && !canvas && !planning;
    self.memoryButton.title=planning?@"Reopen reviewed planning":canvas?@"Reopen Canvas planning":@"Reopen local memory";
    self.memoryButton.enabled=eligible;
}
- (void)reopenCanvasRetention {
    NSDictionary *value=self.lastInspection;
    if(self.failed || self.quitting || self.awaiting || !self.memoryButton.enabled ||
       self.hasStateOwner || self.window.attachedSheet || !canvasRetentionAcknowledgement(value,self.setup))return;
    NSInteger request=self.latest;
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Reopen saved Canvas planning?";
    alert.informativeText=@"Saved assignments, previously selected sources, and local notes stay on this Mac. Canvas stays disconnected until you reconnect the account. Reopening does not grant access to Canvas or send anything.";
    alert.accessoryView=readOnlyDetails([NSString stringWithFormat:@"%@\n\nSaved assignments: %@",
        inspectionDescription(value),value[@"canvas_retention_policy"][@"retained_count"]]);
    [alert addButtonWithTitle:@"Reopen Canvas planning"];
    [alert addButtonWithTitle:@"Cancel"];
    self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;
        if(current)self.inspectionSheet=nil;
        if(current && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting &&
           !self.awaiting && self.memoryButton.enabled && !self.hasStateOwner &&
           self.latest==request && self.lastInspection==value){
            NSDictionary *ack=canvasRetentionAcknowledgement(value,self.setup);
            if(ack){
                self.startButton.enabled=NO;self.inspectButton.enabled=NO;
                self.pendingCanvasRetentionReopen=ack;
                [self sendCanvas:@"institutions" fields:@{}];
            }
        }
    }];
}
- (void)reopenReviewedPlanning {
    NSDictionary *value=self.lastInspection;
    if(self.failed || self.quitting || self.awaiting || !self.memoryButton.enabled ||
       self.hasStateOwner || self.window.attachedSheet || !reviewedPlanningAcknowledgement(value,self.setup))return;
    NSInteger request=self.latest;
    NSAlert *alert=[NSAlert new];
    alert.messageText=@"Reopen saved reviewed planning?";
    alert.informativeText=@"VANCE rechecks this exact profile before starting local planning. Previously selected sources and saved reviews stay available locally. Account and texting channels stay disconnected.";
    alert.accessoryView=readOnlyDetails(inspectionDescription(value));
    [alert addButtonWithTitle:@"Reopen reviewed planning"];
    [alert addButtonWithTitle:@"Cancel"];
    self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;
        if(current)self.inspectionSheet=nil;
        if(current && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting &&
           !self.awaiting && self.memoryButton.enabled && !self.hasStateOwner &&
           self.latest==request && self.lastInspection==value){
            NSDictionary *ack=reviewedPlanningAcknowledgement(value,self.setup);
            if(ack){
                self.startButton.enabled=NO;self.inspectButton.enabled=NO;
                [self setStatusText:@"Rechecking and reopening local planning… Stop remains available."];
                [self sendPlanningReopen:ack canvas:NO];
            }
        }
    }];
}
- (void)reopen:(id)sender {[self reopenWithMemory:NO];}
- (void)reopenMemory:(id)sender {
    if([self.lastInspection[@"profile"] isEqual:@"owned-canvas-retention-inspection-v1"])
        [self reopenCanvasRetention];
    else if([self.lastInspection[@"profile"] isEqual:@"owned-reviewed-planning-inspection-v1"])
        [self reopenReviewedPlanning];
    else [self reopenWithMemory:YES];
}
- (void)reopenWithMemory:(BOOL)memory {
    NSButton *button=memory?self.memoryButton:self.reopenButton;
    if(self.failed || self.quitting || self.awaiting || !button.enabled || self.hasStateOwner || self.window.attachedSheet)return;
    NSDictionary *value=self.lastInspection;if(!(memory?memoryAcknowledgement(value,self.setup):reopenAcknowledgement(value,self.setup)))return;
    NSInteger currentRequest=self.latest;
    NSAlert *alert=[NSAlert new];alert.messageText=memory?@"Reopen and preserve only local notes and windows?":@"Reopen only if this saved state is empty?";
    alert.informativeText=memory?@"This checks the exact saved state again. Only local statements, replacement history and explicit UTC-window preferences may contain rows. Any source, grant, task, receipt, provider outcome or other populated table makes it refuse. Recovery must not be required. All rows are preserved; the trusted service can create empty schema tables. Notes may be forged and are not verified facts. Saved text and windows do not renew AI, model, browser, account or scheduling consent. Every reuse requires a new explicit selection and the current launch proof and time. An uncertain launch can leave the state unavailable; this preview cannot clear recovery. This is not general populated-state adoption or recovery clearing. Confirm only this exact inspected state and release:":@"This checks the local application data again and starts the fixed reviewed local service ONLY if every non-metadata table in both stores is empty and recovery is not required. Any saved note, task, source, preference, grant or outcome makes it refuse. The service can create schema tables. An uncertain launch can leave this state unavailable; this preview cannot clear recovery. AI, browser and account consents are fresh and are not renewed by saved bytes. This is not populated-state adoption or recovery clearing. Confirm only this exact inspected state and release:";
    alert.accessoryView=readOnlyDetails([NSString stringWithFormat:@"%@\n\nRelease:\n%@",inspectionDescription(value),self.setup[@"release"]]);
    [alert addButtonWithTitle:memory?@"Reopen and preserve local memory":@"Reopen this empty state"];[alert addButtonWithTitle:@"Cancel"];self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;if(current)self.inspectionSheet=nil;
        if(current && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting && !self.awaiting && button.enabled && !self.hasStateOwner && self.latest==currentRequest && self.lastInspection==value){
            NSDictionary *ack=memory?memoryAcknowledgement(value,self.setup):reopenAcknowledgement(value,self.setup);if(!ack)return;
            self.startButton.enabled=NO;self.inspectButton.enabled=NO;[self setStatusText:(memory?@"Checking local notes/windows and starting reviewed service… Stop remains available.":@"Checking empty saved state and starting reviewed service… Stop remains available.")];if(memory)[self sendMemoryReopen:ack];else[self sendReopen:ack];
        }
    }];
}
- (void)inspect:(id)sender {
    if(self.failed || self.quitting || self.awaiting || !self.inspectButton.enabled || self.window.attachedSheet)return;
    self.lastInspection=nil;self.reopenButton.enabled=NO;self.memoryButton.enabled=NO;
    NSAlert *alert=[NSAlert new];alert.messageText=@"Inspect this saved local state?";
    alert.informativeText=@"This reads application data in the local database pair. Planning checks also compare saved records with their linked sources. Stored text is kept local and hidden from the inspection results. It does not start the service, adopt state, change data, clear recovery or renew permissions. Inspect only this configured state:";
    alert.accessoryView=readOnlyDetails([NSString stringWithFormat:@"Local state:\n%@\n\nRelease:\n%@\nRecord SHA-256:\n%@",self.setup[@"state"],self.setup[@"release"],self.setup[@"record_sha256"]]);
    [alert addButtonWithTitle:@"Inspect locally"];[alert addButtonWithTitle:@"Inspect Canvas planning"];
    NSMutableArray<NSString *> *commands=[NSMutableArray arrayWithArray:@[@"inspect",@"inspect-canvas-retention"]];
#ifdef IMPERIUM_REVIEWED_PLANNING
    [alert addButtonWithTitle:@"Inspect reviewed planning"];
    [commands addObject:@"inspect-reviewed-planning"];
#endif
    [alert addButtonWithTitle:@"Cancel"];self.inspectionSheet=alert.window;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        BOOL current=self.inspectionSheet==alert.window;if(current)self.inspectionSheet=nil;
        NSInteger selection=response-NSAlertFirstButtonReturn;
        if(current && selection>=0 && (NSUInteger)selection<commands.count && !self.failed && !self.quitting){
            self.inspectButton.enabled=NO;self.startButton.enabled=NO;
            [self setStatusText:@"Inspecting local saved state… Stop remains available."];
            [self send:commands[(NSUInteger)selection]];
        }
    }];
}
- (void)start:(id)sender {
    if(self.failed || self.quitting || self.window.attachedSheet)return;
    if(self.reviewed){if(self.localPlanningOwner)[self startReviewed];else [self prepareReviewedStart];return;}
    BOOL existing=[NSFileManager.defaultManager fileExistsAtPath:self.setup[@"state"]];
    NSAlert *alert=[NSAlert new];alert.messageText=existing?@"Existing state needs reviewed adoption":@"Review this local runtime";
    alert.informativeText=[NSString stringWithFormat:@"Release:\n%@\n\nReviewed record SHA-256:\n%@\n\nLocal state:\n%@\n\n%@\n\nLocal files remain after Stop/Quit. Browser/account reading, AI and login startup stay separate and disabled by this action.",self.setup[@"release"],self.setup[@"record_sha256"],self.setup[@"state"],existing?@"Use Inspect saved state to review empty state, local notes and windows, or saved Canvas planning. Each reopen has its own confirmation.":@"Start creates this fresh local directory and runs the fixed reviewed service."];
    [alert addButtonWithTitle:existing?@"Close setup":@"Start local service"];if(!existing)[alert addButtonWithTitle:@"Cancel"];
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){if(!existing && response==NSAlertFirstButtonReturn && !self.failed && !self.quitting){self.reviewed=YES;[self prepareReviewedStart];}}];
}
- (void)stop:(id)sender {[self cancelInspectionUI];self.runtimeURL=nil;self.openButton.enabled=NO;[self discardChat];[self send:@"stop"];}
- (void)refresh:(id)sender {[self cancelInspectionUI];[self send:@"status"];}
- (void)open:(id)sender {[self cancelInspectionUI];if(self.runtimeURL){[self send:@"status"];self.openRequest=self.latest;}}
- (void)quit:(id)sender {[self cancelInspectionUI];[self discardChat];[NSApp terminate:nil];}
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if(self.failed){NSAlert *alert=[NSAlert new];alert.messageText=@"Runtime cleanup is unknown";alert.informativeText=@"The preview could not confirm cleanup. Quitting this preview does not prove the local child stopped.";[alert addButtonWithTitle:@"Keep preview open"];[alert addButtonWithTitle:@"Quit with unknown cleanup"];return [alert runModal]==NSAlertSecondButtonReturn?NSTerminateNow:NSTerminateCancel;}
    [self cancelInspectionUI];[self discardChat];
    if(!self.quitting){self.quitting=YES;self.startButton.enabled=NO;[self send:@"close"];}return NSTerminateLater;
}
- (BOOL)currentPage:(WKWebView *)view frame:(WKFrameInfo *)frame {
    NSURL *base=[NSURL URLWithString:self.runtimeURL];WKSecurityOrigin *origin=frame.securityOrigin;
    return view && view==self.chat && !self.failed && !self.quitting && samePageOrigin(base,base) && [origin.protocol isEqual:base.scheme] && [origin.host isEqual:base.host] && origin.port==base.port.integerValue;
}
- (PageReply *)beginPage:(WKWebView *)view frame:(WKFrameInfo *)frame reply:(void (^)(id))callback {
    if(![self currentPage:view frame:frame] || self.pageReply || self.window.attachedSheet){callback(nil);return nil;}
    PageReply *reply=[PageReply new];reply.reply=callback;self.pageReply=reply;return reply;
}
- (void)finishPage:(PageReply *)reply view:(WKWebView *)view frame:(WKFrameInfo *)frame value:(id)value {
    BOOL current=self.pageReply==reply && [self currentPage:view frame:frame];
    if(self.pageReply==reply){self.pageReply=nil;self.pageSheet=nil;}[reply resolve:current?value:nil];
}
- (void)pageAlert:(WKWebView *)view frame:(WKFrameInfo *)frame message:(NSString *)message input:(NSString *)input kind:(NSInteger)kind reply:(void (^)(id))callback {
    PageReply *reply=[self beginPage:view frame:frame reply:callback];if(!reply)return;
    NSAlert *alert=[NSAlert new];alert.messageText=[NSString stringWithFormat:@"Local page asks — %@",self.runtimeURL];alert.informativeText=pageMessage(message);
    [alert addButtonWithTitle:@"OK"];if(kind!=0)[alert addButtonWithTitle:@"Cancel"];
    NSTextField *field=nil;if(kind==2){field=[[NSTextField alloc] initWithFrame:NSMakeRect(0,0,400,28)];field.stringValue=[input lengthOfBytesUsingEncoding:NSUTF8StringEncoding]<=4096?(input?:@""):@"";alert.accessoryView=field;}
    self.pageSheet=alert.window;__weak Shell *weak=self;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        id value=nil;if(response==NSAlertFirstButtonReturn){if(kind==1)value=@YES;else if(kind==2){NSString *text=field.stringValue;NSData *bytes=[text dataUsingEncoding:NSUTF8StringEncoding];if(bytes && bytes.length<=4096)value=text;}}
        Shell *owner=weak;if(owner)[owner finishPage:reply view:view frame:frame value:value];else[reply resolve:nil];
    }];
}
- (void)webView:(WKWebView *)view runJavaScriptAlertPanelWithMessage:(NSString *)message initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(void))handler {
    [self pageAlert:view frame:frame message:message input:nil kind:0 reply:^(id value){handler();}];
}
- (void)webView:(WKWebView *)view runJavaScriptConfirmPanelWithMessage:(NSString *)message initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(BOOL))handler {
    [self pageAlert:view frame:frame message:message input:nil kind:1 reply:^(id value){handler([value boolValue]);}];
}
- (void)webView:(WKWebView *)view runJavaScriptTextInputPanelWithPrompt:(NSString *)prompt defaultText:(NSString *)text initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSString *))handler {
    [self pageAlert:view frame:frame message:prompt input:text kind:2 reply:^(id value){handler(value);}];
}
- (void)webView:(WKWebView *)view runOpenPanelWithParameters:(WKOpenPanelParameters *)parameters initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSArray<NSURL *> *))handler {
    PageReply *reply=[self beginPage:view frame:frame reply:^(id value){handler(value);}];if(!reply)return;
    // Existing chat attachments accept files, not recursive directory authority.
    if(parameters.allowsDirectories){[self finishPage:reply view:view frame:frame value:nil];return;}
    NSOpenPanel *panel=[NSOpenPanel openPanel];panel.canChooseFiles=YES;panel.canChooseDirectories=NO;panel.resolvesAliases=NO;panel.treatsFilePackagesAsDirectories=YES;panel.allowsMultipleSelection=parameters.allowsMultipleSelection;
    panel.directoryURL=[NSURL fileURLWithPath:self.setup[@"state"] isDirectory:YES];
    panel.message=@"Choose only files to share with this local chat. Choosing a file permits WebKit to read that selection; no account or broader folder grant is created.";
    self.pageSheet=panel;__weak Shell *weak=self;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response){
        NSArray *urls=response==NSModalResponseOK?panel.URLs:nil;if(urls.count>16)urls=nil;
        for(NSURL *url in urls)if(!url.isFileURL){urls=nil;break;}
        Shell *owner=weak;if(owner)[owner finishPage:reply view:view frame:frame value:urls];else[reply resolve:nil];
    }];
}
- (WKWebView *)webView:(WKWebView *)view createWebViewWithConfiguration:(WKWebViewConfiguration *)configuration forNavigationAction:(WKNavigationAction *)action windowFeatures:(WKWindowFeatures *)features {
    if(view==self.chat && !self.failed && !self.quitting && action.navigationType==WKNavigationTypeLinkActivated && action.sourceFrame.mainFrame && samePageOrigin(action.request.URL,[NSURL URLWithString:self.runtimeURL]))[view loadRequest:action.request];
    return nil; // One chat; scripted/external popup windows are not opened.
}
- (BOOL)windowShouldClose:(NSWindow *)sender {[self quit:nil];return NO;}
#ifdef IMPERIUM_DISCORD_INSTALL_URL
- (BOOL)isReviewedDiscordInstallURL:(NSURL *)url {
    return [url.absoluteString isEqual:@IMPERIUM_DISCORD_INSTALL_URL];
}
#endif
- (void)webView:(WKWebView *)view decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))handler {
    NSURL *wanted=action.request.URL,*base=[NSURL URLWithString:self.runtimeURL];
    BOOL same=view==self.chat && base && [wanted.scheme isEqual:base.scheme] && [wanted.host isEqual:base.host] && [wanted.port isEqual:base.port] && !wanted.user && !wanted.password;
#ifdef IMPERIUM_DISCORD_INSTALL_URL
    if (!same && !self.failed && !self.quitting && view == self.chat && base &&
        action.navigationType == WKNavigationTypeLinkActivated && action.sourceFrame.mainFrame &&
        [action.sourceFrame.securityOrigin.protocol isEqual:base.scheme] &&
        [action.sourceFrame.securityOrigin.host isEqual:base.host] &&
        action.sourceFrame.securityOrigin.port == base.port.integerValue &&
        [self isReviewedDiscordInstallURL:wanted]) {
        [NSWorkspace.sharedWorkspace openURL:wanted];
    }
#endif
    handler(same?WKNavigationActionPolicyAllow:WKNavigationActionPolicyCancel);
}
@end
int main(int argc,const char **argv){@autoreleasepool{NSApplication *app=NSApplication.sharedApplication;Shell *delegate=[Shell new];app.delegate=delegate;[app setActivationPolicy:NSApplicationActivationPolicyRegular];[app run];}return 0;}
