#import "PDFTextTransfer.h"
#import "PDFTextClient.h"
#import "PDFTextPackage.h"
#import <CommonCrypto/CommonDigest.h>
#import <arpa/inet.h>
#import <errno.h>
#import <fcntl.h>
#import <math.h>
#import <poll.h>
#import <sys/socket.h>
#import <time.h>
#import <unistd.h>

static double pdfNow(void) { return clock_gettime_nsec_np(CLOCK_MONOTONIC)/1e9; }
static BOOL pdfMatch(id value, NSString *pattern, NSUInteger cap) {
    return [value isKindOfClass:NSString.class] && [value length]<=cap &&
        [value rangeOfString:pattern options:NSRegularExpressionSearch].location!=NSNotFound;
}
static BOOL pdfNumber(id value, uint64_t min, uint64_t max) {
    if (![value isKindOfClass:NSNumber.class] || CFGetTypeID((__bridge CFTypeRef)value)==CFBooleanGetTypeID()) return NO;
    if (!strchr("cCsSiIlLqQ",[value objCType][0])) return NO;
    return [value longLongValue]>=0 && [value unsignedLongLongValue]>=min && [value unsignedLongLongValue]<=max;
}
static BOOL pdfApproval(NSDictionary *value) {
    NSSet *fields=[NSSet setWithArray:@[@"profile",@"epoch",@"ticket",@"sequence",@"origin",@"connection_id",@"user_id",
        @"generation",@"course_id",@"file_id",@"metadata_sha256",@"purpose"]];
    if (![value isKindOfClass:NSDictionary.class] || ![[NSSet setWithArray:value.allKeys] isEqual:fields] ||
        ![value[@"profile"] isEqual:@"canvas-native-pdf-lease-v1"] ||
        ![value[@"purpose"] isEqual:@"local-syllabus-pdf-text"] ||
        !pdfMatch(value[@"epoch"],@"\\A[a-f0-9]{32}\\z",32) || !pdfMatch(value[@"ticket"],@"\\A[a-f0-9]{32}\\z",32) ||
        !pdfMatch(value[@"metadata_sha256"],@"\\A[a-f0-9]{64}\\z",64) ||
        !pdfMatch(value[@"connection_id"],@"\\A[A-Za-z0-9_-]{32}\\z",32) ||
        !pdfMatch(value[@"origin"],@"\\Ahttps://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.])+[a-z]{2,63}\\z",261) ||
        !pdfNumber(value[@"sequence"],1,INT64_MAX) || !pdfNumber(value[@"generation"],0,INT64_MAX)) return NO;
    for (NSString *key in @[@"user_id",@"course_id",@"file_id"]) {
        NSString *number=value[key];
        if (!pdfMatch(number,@"\\A[1-9][0-9]{0,18}\\z",19) ||
            (number.length==19 && [number compare:@"9223372036854775807" options:NSLiteralSearch]==NSOrderedDescending)) return NO;
    }
    return YES;
}
// All strings here have closed ASCII grammars, with no quotes or backslashes.
static NSString *pdfApprovalJSON(NSDictionary *approval) {
    NSMutableArray *parts=[NSMutableArray array];
    for (NSString *key in [approval.allKeys sortedArrayUsingComparator:^NSComparisonResult(NSString *a, NSString *b){ return [a compare:b options:NSLiteralSearch]; }]) {
        id value=approval[key];
        [parts addObject:[value isKindOfClass:NSString.class] ? [NSString stringWithFormat:@"\"%@\":\"%@\"",key,value] :
            [NSString stringWithFormat:@"\"%@\":%@",key,[value stringValue]]];
    }
    return [NSString stringWithFormat:@"{%@}",[parts componentsJoinedByString:@","]];
}
static BOOL pdfSocket(int fd, int type) {
    struct sockaddr_storage address; socklen_t size=sizeof(address), length=sizeof(type); int actual=0;
    return fd>=3 && getsockopt(fd,SOL_SOCKET,SO_TYPE,&actual,&length)==0 && actual==type &&
        getpeername(fd,(struct sockaddr *)&address,&size)==0 && address.ss_family==AF_UNIX;
}
static BOOL pdfPrepareFD(int fd) {
    int flags=fcntl(fd,F_GETFL,0), one=1;
    return flags>=0 && fcntl(fd,F_SETFL,flags|O_NONBLOCK)==0 && fcntl(fd,F_SETFD,FD_CLOEXEC)==0 &&
        setsockopt(fd,SOL_SOCKET,SO_NOSIGPIPE,&one,sizeof(one))==0;
}
static BOOL pdfSendRights(int mailbox,NSData *data,const int *fds,size_t count) {
    if (!pdfSocket(mailbox,SOCK_DGRAM) || !data.length || data.length>2048 || (count!=1 && count!=2)) return NO;
    int one=1;
    if (setsockopt(mailbox,SOL_SOCKET,SO_NOSIGPIPE,&one,sizeof(one))) return NO;
    struct iovec iov={ (void *)data.bytes,data.length };
    union { struct cmsghdr align; unsigned char bytes[CMSG_SPACE(2*sizeof(int))]; } control={0};
    struct msghdr message={0}; message.msg_iov=&iov; message.msg_iovlen=1;
    message.msg_control=control.bytes; message.msg_controllen=CMSG_SPACE(count*sizeof(int));
    struct cmsghdr *header=CMSG_FIRSTHDR(&message);
    header->cmsg_level=SOL_SOCKET; header->cmsg_type=SCM_RIGHTS; header->cmsg_len=CMSG_LEN(count*sizeof(int));
    memcpy(CMSG_DATA(header),fds,count*sizeof(int));
    return sendmsg(mailbox,&message,MSG_DONTWAIT)==(ssize_t)data.length;
}
BOOL ImperiumPDFSendBootstrapChannels(int mailbox,int storage,int pdf) {
    if (storage==pdf || mailbox==storage || mailbox==pdf ||
        !pdfSocket(storage,SOCK_DGRAM) || !pdfSocket(pdf,SOCK_DGRAM)) return NO;
    const int fds[]={storage,pdf};
    return pdfSendRights(mailbox,[@"imperium-owned-storage-pdf-v1" dataUsingEncoding:NSASCIIStringEncoding],fds,2);
}
static BOOL pdfOfferTransfer(int mailbox, NSDictionary *approval, ImperiumPDFTransferCurrent current,
                             int pair[2]) {
    if (!pdfSocket(mailbox,SOCK_DGRAM) || !pdfApproval(approval) || !current(approval,nil)) return NO;
    NSData *data=[pdfApprovalJSON(approval) dataUsingEncoding:NSASCIIStringEncoding];
    if (socketpair(AF_UNIX,SOCK_STREAM,0,pair)!=0) return NO;
    return pair[0]>=3 && pair[1]>=3 && pdfPrepareFD(pair[0]) && pdfPrepareFD(pair[1]) &&
        current(approval,nil) && pdfSendRights(mailbox,data,&pair[1],1);
}
static BOOL pdfIO(int fd, void *bytes, size_t length, BOOL sending, double deadline, BOOL (^admitted)(void)) {
    unsigned char *next=bytes;
    while (length) {
        if (pdfNow()>=deadline || !admitted()) return NO;
        struct pollfd poller={fd,sending?POLLOUT:POLLIN,0};
        int ready=poll(&poller,1,20);
        if (ready<0 && errno==EINTR) continue;
        if (ready<0 || (poller.revents&(POLLERR|POLLNVAL))) return NO;
        if (!ready) continue;
        if (pdfNow()>=deadline || !admitted()) return NO;
        ssize_t amount=sending?send(fd,next,length,0):recv(fd,next,length,0);
        if (amount<0 && (errno==EAGAIN || errno==EINTR || errno==EWOULDBLOCK)) continue;
        if (amount<=0) return NO;
        next+=amount; length-=(size_t)amount;
    }
    return YES;
}
static BOOL pdfEOF(int fd,double deadline,BOOL (^admitted)(void)) {
    while (pdfNow()<deadline && admitted()) {
        struct pollfd poller={fd,POLLIN,0};
        int ready=poll(&poller,1,20);
        if (ready<0 && errno==EINTR) continue;
        if (ready<0 || (poller.revents&(POLLERR|POLLNVAL))) return NO;
        if (!ready) continue;
        if (pdfNow()>=deadline || !admitted()) return NO;
        unsigned char byte;
        ssize_t amount=recv(fd,&byte,1,0);
        if (amount<0 && (errno==EINTR || errno==EAGAIN || errno==EWOULDBLOCK)) continue;
        return amount==0;
    }
    return NO;
}
static NSString *pdfDigest(NSData *data) {
    unsigned char bytes[CC_SHA256_DIGEST_LENGTH]; CC_SHA256(data.bytes,(CC_LONG)data.length,bytes);
    NSMutableString *result=[NSMutableString string];
    for (NSUInteger i=0;i<sizeof(bytes);i++) [result appendFormat:@"%02x",bytes[i]];
    return result;
}
BOOL ImperiumPDFRunTransfer(int mailbox, NSDictionary *approval, ImperiumPDFTransferCurrent current,
                            ImperiumPDFTextClient *client, NSTimeInterval seconds, BOOL *offered) {
    if (offered) *offered=NO;
    if (!pdfApproval(approval) || !current || !client || !isfinite(seconds) || seconds<=0 || seconds>12) return NO;
    NSDictionary *binding=[[NSDictionary alloc] initWithDictionary:approval copyItems:YES];
    int pair[2]={-1,-1};
    @try {
        if (!pdfOfferTransfer(mailbox,binding,current,pair)) return NO;
        if (offered) *offered=YES;
        int stream=pair[0];
        double deadline=pdfNow()+seconds;
        BOOL (^before)(void)=^BOOL{ return pdfNow()<deadline && current(binding,nil) && pdfNow()<deadline; };
        uint32_t size=0;
        if (!pdfIO(stream,&size,sizeof(size),NO,deadline,before)) return NO;
        // Keep the original descriptor alive until the recipient starts using
        // its received copy. A canceled, unread offer closes both ends at exit.
        close(pair[1]); pair[1]=-1;
        size=ntohl(size);
        if (!size || size>2048) return NO;
        NSMutableData *header=[NSMutableData dataWithLength:size];
        if (!pdfIO(stream,header.mutableBytes,size,NO,deadline,before)) return NO;
        NSDictionary *metadata=[NSJSONSerialization JSONObjectWithData:header options:0 error:nil];
        if (![metadata isKindOfClass:NSDictionary.class] || metadata.count!=4 ||
            ![metadata[@"profile"] isEqual:@"canvas-native-pdf-frame-v1"] || ![metadata[@"approval"] isEqual:binding] ||
            !pdfNumber(metadata[@"content_length"],5,1048576) || !pdfMatch(metadata[@"content_sha256"],@"\\A[a-f0-9]{64}\\z",64)) return NO;
        NSString *digest=metadata[@"content_sha256"];
        NSUInteger expected=[metadata[@"content_length"] unsignedIntegerValue];
        NSString *canonical=[NSString stringWithFormat:@"{\"approval\":%@,\"content_length\":%lu,\"content_sha256\":\"%@\",\"profile\":\"canvas-native-pdf-frame-v1\"}",
            pdfApprovalJSON(binding),(unsigned long)expected,digest];
        if (![header isEqual:[canonical dataUsingEncoding:NSASCIIStringEncoding]]) return NO;
        if (!pdfIO(stream,&size,sizeof(size),NO,deadline,before) || ntohl(size)!=expected) return NO;
        NSMutableData *body=[NSMutableData dataWithLength:expected];
        if (!pdfIO(stream,body.mutableBytes,expected,NO,deadline,before) ||
            memcmp(body.bytes,"%PDF-",5) || ![pdfDigest(body) isEqual:digest] || !pdfEOF(stream,deadline,before)) return NO;
        BOOL (^admitted)(void)=^BOOL{ return pdfNow()<deadline && current(binding,digest) && pdfNow()<deadline; };
        if (!admitted()) return NO;
        NSObject *lock=[NSObject new]; dispatch_semaphore_t ready=dispatch_semaphore_create(0);
        __block NSData *result=nil; __block BOOL waiting=YES;
        [client extract:body current:^BOOL(NSString *hash,NSString *purpose){
            return [hash isEqual:digest] && [purpose isEqual:@"local-syllabus-pdf-text"] && admitted();
        } reply:^(NSData *value){
            @synchronized(lock) {
                if (!waiting) return;
                result=value; waiting=NO; dispatch_semaphore_signal(ready);
            }
        }];
        BOOL received=NO;
        while (admitted()) {
            if (!dispatch_semaphore_wait(ready,dispatch_time(DISPATCH_TIME_NOW,20*NSEC_PER_MSEC))) { received=YES;break; }
        }
        @synchronized(lock) { waiting=NO; if (!received) result=nil; }
        if (!received || !admitted()) { [client cancel]; return NO; }
        if (![result isKindOfClass:NSData.class] || !result.length || result.length>262144) return NO;
        size=htonl((uint32_t)result.length);
        return pdfIO(stream,&size,sizeof(size),YES,deadline,admitted) &&
            pdfIO(stream,(void *)result.bytes,result.length,YES,deadline,admitted) &&
            admitted() && shutdown(stream,SHUT_WR)==0;
    } @finally {
        if (pair[1]>=0) close(pair[1]);
        if (pair[0]>=0) close(pair[0]);
    }
}
BOOL ImperiumPDFRunReviewedTransfer(int mailbox, NSDictionary *approval, ImperiumPDFTransferCurrent current,
                                    ImperiumPDFTextPackage *package, NSTimeInterval seconds) {
    ImperiumPDFTextClient *client=[package makeClient];
    if (!client || !isfinite(seconds) || seconds<=0 || seconds>12) return NO;
    return ImperiumPDFRunTransfer(mailbox,approval,current,client,seconds,NULL);
}
