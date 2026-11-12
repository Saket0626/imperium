#import "CanvasKeychainItems.h"
#import <CommonCrypto/CommonDigest.h>
#import <LocalAuthentication/LocalAuthentication.h>
#import <Security/Security.h>
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

static NSString *const CanvasRefreshService = @"org.imperium.canvas.refresh.v1";
static NSString *const GmailSenderService = @"org.imperium.gmail.sender.v1";

typedef struct {
    OSStatus (*read)(CFDictionaryRef, CFTypeRef *);
    OSStatus (*create)(CFDictionaryRef, CFTypeRef *);
    OSStatus (*update)(CFDictionaryRef, CFDictionaryRef);
    OSStatus (*remove)(CFDictionaryRef);
} CanvasKeychainAPI;

static const CanvasKeychainAPI SystemKeychain = {
    SecItemCopyMatching, SecItemAdd, SecItemUpdate, SecItemDelete,
};

static BOOL exactPattern(NSString *value, NSString *pattern, NSUInteger maxLength) {
    if (![value isKindOfClass:NSString.class] || value.length > maxLength) return NO;
    NSRange matched = [value rangeOfString:pattern options:NSRegularExpressionSearch];
    return matched.location == 0 && matched.length == value.length;
}

static BOOL validPublisher(NSString *identifier, NSString *team) {
    return exactPattern(identifier, @"[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+", 128) &&
        exactPattern(team, @"[A-Z0-9]{10}", 10);
}

static BOOL validRecord(NSData *record) {
    return [record isKindOfClass:NSData.class] && record.length > 0 && record.length <= 8192;
}

static NSData *bindingHash(NSArray *binding) {
    if (![NSJSONSerialization isValidJSONObject:binding]) return nil;
    NSData *encoded = [NSJSONSerialization dataWithJSONObject:binding
        options:NSJSONWritingWithoutEscapingSlashes error:nil];
    if (!encoded || encoded.length > 8192) return nil;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(encoded.bytes, (CC_LONG)encoded.length, digest);
    return [NSData dataWithBytes:digest length:sizeof digest];
}

static NSString *hashedLocator(NSString *prefix, NSArray *binding) {
    NSData *hash = bindingHash(binding);
    if (!hash) return nil;
    NSMutableString *locator = [prefix mutableCopy];
    const unsigned char *bytes = hash.bytes;
    for (NSUInteger i = 0; i < hash.length; i++) [locator appendFormat:@"%02x", bytes[i]];
    return locator;
}

static NSString *accountLocator(NSArray *publisher, NSString *user) {
    if (!exactPattern(user, @"[1-9][0-9]{0,18}", 19) ||
        (user.length == 19 && [user compare:@"9223372036854775807"] == NSOrderedDescending)) return nil;
    return hashedLocator(@"canvas-refresh-v1:", [publisher arrayByAddingObject:user]);
}

static NSArray *gmailPublisher(NSString *client) {
    if (!exactPattern(client, @"[A-Za-z0-9_-]{1,180}[.]apps[.]googleusercontent[.]com", 207)) return nil;
    return @[@"https://accounts.google.com", client, @[@"openid", @"https://www.googleapis.com/auth/userinfo.email",
                                                      @"https://www.googleapis.com/auth/gmail.send"]];
}

static NSString *gmailLocator(NSArray *publisher, NSString *subject) {
    if (!publisher || !exactPattern(subject, @"[A-Za-z0-9_-]{1,255}", 255)) return nil;
    return hashedLocator(@"gmail-sender-v1:", [publisher arrayByAddingObject:subject]);
}

static NSMutableDictionary *serviceQuery(NSString *group, NSString *service) {
    LAContext *context = [LAContext new];
    context.interactionNotAllowed = YES;
    return [@{
        (__bridge NSString *)kSecClass: (__bridge NSString *)kSecClassGenericPassword,
        (__bridge NSString *)kSecAttrService: service,
        (__bridge NSString *)kSecAttrAccessGroup: group,
        (__bridge NSString *)kSecAttrSynchronizable: @NO,
        (__bridge NSString *)kSecUseDataProtectionKeychain: @YES,
        (__bridge NSString *)kSecUseAuthenticationContext: context,
    } mutableCopy];
}

static NSMutableDictionary *itemQuery(NSString *group, NSString *locator) {
    NSString *service = exactPattern(locator, @"canvas-refresh-v1:[a-f0-9]{64}", 82) ? CanvasRefreshService :
        exactPattern(locator, @"gmail-sender-v1:[a-f0-9]{64}", 80) ? GmailSenderService : nil;
    if (!service) return nil;
    NSMutableDictionary *query = serviceQuery(group, service);
    query[(__bridge NSString *)kSecAttrAccount] = locator;
    return query;
}

static BOOL exactItemAttributes(NSDictionary *query, id item) {
    if (![item isKindOfClass:NSDictionary.class]) return NO;
    for (NSString *key in @[(__bridge NSString *)kSecAttrService, (__bridge NSString *)kSecAttrAccount,
                           (__bridge NSString *)kSecAttrAccessGroup]) {
        if (![query[key] isEqual:item[key]]) return NO;
    }
    id sync = item[(__bridge NSString *)kSecAttrSynchronizable];
    return (!sync || sync == (__bridge id)kCFBooleanFalse) &&
        [(__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            isEqual:item[(__bridge NSString *)kSecAttrAccessible]];
}

static NSArray<NSDictionary<NSString *, NSString *> *> *savedAccountMetadata(
        CanvasKeychainAPI api, NSString *group, NSArray *publisher, BOOL gmail) {
    if (publisher.count != (gmail ? 3 : 4)) return nil;
    NSData *tag = bindingHash(publisher);
    if (!tag) return nil;
    NSMutableDictionary *query = serviceQuery(group, gmail ? GmailSenderService : CanvasRefreshService);
    query[(__bridge NSString *)kSecAttrGeneric] = tag;
    query[(__bridge NSString *)kSecReturnAttributes] = @YES;
    query[(__bridge NSString *)kSecMatchLimit] = @65;

    CFTypeRef raw = NULL;
    OSStatus status = api.read((__bridge CFDictionaryRef)query, &raw);
    id response = CFBridgingRelease(raw);
    if (status == errSecItemNotFound && !response) return @[];
    if (status != errSecSuccess || ![response isKindOfClass:NSArray.class] ||
        [response count] == 0 || [response count] > 64) return nil;
    NSMutableSet<NSString *> *users = [NSMutableSet set];
    NSMutableArray<NSDictionary<NSString *, NSString *> *> *accounts = [NSMutableArray array];
    for (id item in response) {
        if (![item isKindOfClass:NSDictionary.class] || item[(__bridge NSString *)kSecValueData] ||
            ![tag isEqual:item[(__bridge NSString *)kSecAttrGeneric]]) return nil;
        NSString *user = item[(__bridge NSString *)kSecAttrLabel];
        NSString *locator = gmail ? gmailLocator(publisher, user) : accountLocator(publisher, user);
        if (!locator || [users containsObject:user]) return nil;
        query[(__bridge NSString *)kSecAttrAccount] = locator;
        if (!exactItemAttributes(query, item)) return nil;
        [users addObject:user];
        NSString *displayEmail = gmail ? item[(__bridge NSString *)kSecAttrComment] : nil;
        if (displayEmail && !exactPattern(displayEmail, @"[!-~]+@[!-~]+", 254)) return nil;
        [accounts addObject:displayEmail ? @{@"subject":user, @"email":displayEmail} : @{@"subject":user}];
    }
    return [accounts sortedArrayUsingComparator:^NSComparisonResult(NSDictionary *a, NSDictionary *b) {
        return [a[@"subject"] compare:b[@"subject"]];
    }];
}

static NSArray<NSString *> *savedAccounts(CanvasKeychainAPI api, NSString *group, NSArray *publisher) {
    return [savedAccountMetadata(api, group, publisher, NO) valueForKey:@"subject"];
}

static CanvasKeychainResult readRecord(CanvasKeychainAPI api, NSString *group, NSString *locator, NSData **record) {
    *record = nil;
    NSMutableDictionary *query = itemQuery(group, locator);
    if (!query) return CanvasKeychainUnavailable;
    // Password queries cannot combine a data return with an all-matches search.
    query[(__bridge NSString *)kSecMatchLimit] = (__bridge NSString *)kSecMatchLimitAll;
    query[(__bridge NSString *)kSecReturnAttributes] = @YES;
    query[(__bridge NSString *)kSecReturnPersistentRef] = @YES;

    CFTypeRef raw = NULL;
    OSStatus status = api.read((__bridge CFDictionaryRef)query, &raw);
    id response = CFBridgingRelease(raw);
    if (status == errSecItemNotFound && !response) return CanvasKeychainAbsent;
    if (status != errSecSuccess || ![response isKindOfClass:NSArray.class] || [response count] != 1)
        return CanvasKeychainUnavailable;
    NSDictionary *item = [response firstObject];
    if (!exactItemAttributes(query, item)) return CanvasKeychainUnavailable;
    NSData *reference = item[(__bridge NSString *)kSecValuePersistentRef];
    if (![reference isKindOfClass:NSData.class] || reference.length == 0 || reference.length > 1024)
        return CanvasKeychainUnavailable;

    // Compare the reference again after fetching the one exact slot.
    query[(__bridge NSString *)kSecMatchLimit] = (__bridge NSString *)kSecMatchLimitOne;
    query[(__bridge NSString *)kSecReturnData] = @YES;
    raw = NULL;
    status = api.read((__bridge CFDictionaryRef)query, &raw);
    item = CFBridgingRelease(raw);
    if (status != errSecSuccess || !exactItemAttributes(query, item) ||
        ![reference isEqual:item[(__bridge NSString *)kSecValuePersistentRef]])
        return CanvasKeychainUnavailable;
    NSData *data = item[(__bridge NSString *)kSecValueData];
    if (!validRecord(data)) return CanvasKeychainUnavailable;
    *record = [data copy];
    return CanvasKeychainOK;
}

static CanvasKeychainResult mutationResult(OSStatus status, OSStatus conflict) {
    if (status == errSecSuccess) return CanvasKeychainOK;
    if (status == conflict) return CanvasKeychainConflict;
    return CanvasKeychainUnavailable;
}

static CanvasKeychainResult createRecord(CanvasKeychainAPI api, NSString *group, NSString *locator,
                                         NSData *record, NSData *tag, NSString *user, NSString *displayEmail) {
    NSMutableDictionary *query = itemQuery(group, locator);
    if (!query || !validRecord(record)) return CanvasKeychainUnavailable;
    query[(__bridge NSString *)kSecAttrAccessible] = (__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly;
    query[(__bridge NSString *)kSecValueData] = [record copy];
    if (tag && user) {
        query[(__bridge NSString *)kSecAttrGeneric] = tag;
        query[(__bridge NSString *)kSecAttrLabel] = user;
    }
    if (displayEmail) query[(__bridge NSString *)kSecAttrComment] = displayEmail;
    return mutationResult(api.create((__bridge CFDictionaryRef)query, NULL), errSecDuplicateItem);
}

static CanvasKeychainResult updateRecord(CanvasKeychainAPI api, NSString *group, NSString *locator,
                                         NSData *record, NSData *tag, NSString *user) {
    NSDictionary *query = itemQuery(group, locator);
    if (!query || !validRecord(record)) return CanvasKeychainUnavailable;
    NSMutableDictionary *change = [@{(__bridge NSString *)kSecValueData: [record copy]} mutableCopy];
    if (tag && user) {
        change[(__bridge NSString *)kSecAttrGeneric] = tag;
        change[(__bridge NSString *)kSecAttrLabel] = user;
    }
    return mutationResult(api.update((__bridge CFDictionaryRef)query, (__bridge CFDictionaryRef)change), errSecItemNotFound);
}

static CanvasKeychainResult deleteRecord(CanvasKeychainAPI api, NSString *group, NSString *locator) {
    NSDictionary *query = itemQuery(group, locator);
    if (!query) return CanvasKeychainUnavailable;
    return mutationResult(api.remove((__bridge CFDictionaryRef)query), errSecItemNotFound);
}

static const NSUInteger CanvasItemFrameLimit = 16384;

static BOOL frameTransfer(int descriptor, void *buffer, size_t length, BOOL writing,
                          NSTimeInterval deadline) {
    uint8_t *bytes = buffer;
    while (length) {
        NSTimeInterval remaining = deadline - NSProcessInfo.processInfo.systemUptime;
        if (remaining <= 0) return NO;
        struct pollfd entry = {descriptor, writing ? POLLOUT : POLLIN, 0};
        int ready = poll(&entry, 1, (int)(remaining * 1000) + 1);
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0 || NSProcessInfo.processInfo.systemUptime >= deadline) return NO;
        ssize_t count = writing ? send(descriptor, bytes, length, 0) : recv(descriptor, bytes, length, 0);
        if (count < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) continue;
        if (count <= 0) return NO;
        bytes += count;
        length -= (size_t)count;
    }
    return YES;
}

@interface CanvasKeychainItems ()
@property(nonatomic, copy, readonly) NSString *group;
@property(nonatomic, copy) NSData *discoveryTag;
@property(nonatomic, copy) NSString *discoveryUser;
@property(nonatomic, copy) NSString *discoveryLocator;
@property(nonatomic, copy) NSString *discoveryEmail;
@property(nonatomic) BOOL gmailWorker;
- (instancetype)initWithGroup:(NSString *)group;
@end

@implementation CanvasKeychainItems
+ (instancetype)openForSigningIdentifier:(NSString *)identifier team:(NSString *)team {
    if (!validPublisher(identifier, team)) return nil;
    NSString *group = [NSString stringWithFormat:@"%@.%@", team, identifier];
    // Values come from publisher policy. Check the actual running executable
    // against the required distribution identity before enabling any item call.
    NSString *rule = [NSString stringWithFormat:
        @"anchor apple generic and identifier \"%@\" and certificate leaf[subject.OU] = \"%@\"", identifier, team];
    SecRequirementRef requirement = NULL;
    SecCodeRef executable = NULL;
    BOOL signedOwner = SecRequirementCreateWithString((__bridge CFStringRef)rule, kSecCSDefaultFlags, &requirement) == errSecSuccess &&
        SecCodeCopySelf(kSecCSDefaultFlags, &executable) == errSecSuccess &&
        SecCodeCheckValidity(executable, kSecCSDefaultFlags, requirement) == errSecSuccess;
    if (executable) CFRelease(executable);
    if (requirement) CFRelease(requirement);
    if (!signedOwner) return nil;

    SecTaskRef task = SecTaskCreateFromSelf(NULL);
    if (!task) return nil;
    id applicationID = CFBridgingRelease(SecTaskCopyValueForEntitlement(task, CFSTR("com.apple.application-identifier"), NULL));
    id groups = CFBridgingRelease(SecTaskCopyValueForEntitlement(task, CFSTR("keychain-access-groups"), NULL));
    CFRelease(task);
    if (![group isEqual:applicationID] || ![groups isKindOfClass:NSArray.class] || ![groups containsObject:group])
        return nil;
    return [[self alloc] initWithGroup:group];
}

- (instancetype)initWithGroup:(NSString *)group {
    self = [super init];
    if (self) _group = [group copy];
    return self;
}

- (CanvasKeychainItems *)accountWorkerForPublisher:(NSArray *)publisher
                                               user:(NSString *)user
                                            locator:(NSString *)locator {
    if (self.gmailWorker || publisher.count != 4 || ![locator isEqual:accountLocator(publisher, user)]) return nil;
    NSData *tag = bindingHash(publisher);
    if (!tag) return nil;
    CanvasKeychainItems *worker = [[CanvasKeychainItems alloc] initWithGroup:self.group];
    worker.discoveryTag = tag;
    worker.discoveryUser = user;
    worker.discoveryLocator = locator;
    return worker;
}

- (NSArray<NSString *> *)savedAccountsForPublisher:(NSArray *)publisher {
    if (self.gmailWorker) return nil;
    return savedAccounts(SystemKeychain, self.group, publisher);
}

- (NSArray<NSDictionary<NSString *, NSString *> *> *)savedGmailAccountsForClient:(NSString *)client {
    if (self.gmailWorker || self.discoveryLocator) return nil;
    return savedAccountMetadata(SystemKeychain, self.group, gmailPublisher(client), YES);
}

- (NSString *)gmailLocatorForClient:(NSString *)client subject:(NSString *)subject {
    return gmailLocator(gmailPublisher(client), subject);
}

- (CanvasKeychainItems *)gmailAccountWorkerForClient:(NSString *)client
                                              subject:(NSString *)subject
                                              locator:(NSString *)locator
                                         displayEmail:(NSString *)displayEmail {
    NSArray *publisher = gmailPublisher(client);
    if (self.gmailWorker || self.discoveryLocator || ![locator isEqual:gmailLocator(publisher, subject)] ||
        (displayEmail && !exactPattern(displayEmail, @"[!-~]+@[!-~]+", 254))) return nil;
    NSData *tag = bindingHash(publisher);
    if (!tag) return nil;
    CanvasKeychainItems *worker = [[CanvasKeychainItems alloc] initWithGroup:self.group];
    worker.gmailWorker = YES;
    worker.discoveryTag = tag;
    worker.discoveryUser = subject;
    worker.discoveryLocator = locator;
    worker.discoveryEmail = displayEmail;
    return worker;
}

- (BOOL)acceptsLocator:(NSString *)locator {
    if (self.discoveryLocator && ![locator isEqual:self.discoveryLocator]) return NO;
    return self.gmailWorker ? exactPattern(locator, @"gmail-sender-v1:[a-f0-9]{64}", 80) :
        exactPattern(locator, @"canvas-refresh-v1:[a-f0-9]{64}", 82);
}

- (CanvasKeychainResult)readLocator:(NSString *)locator record:(NSData **)record {
    if (![self acceptsLocator:locator]) { *record = nil; return CanvasKeychainUnavailable; }
    return readRecord(SystemKeychain, self.group, locator, record);
}

- (CanvasKeychainResult)createLocator:(NSString *)locator record:(NSData *)record {
    if (![self acceptsLocator:locator]) return CanvasKeychainUnavailable;
    return createRecord(SystemKeychain, self.group, locator, record, self.discoveryTag, self.discoveryUser, self.discoveryEmail);
}

- (CanvasKeychainResult)updateLocator:(NSString *)locator record:(NSData *)record {
    if (![self acceptsLocator:locator]) return CanvasKeychainUnavailable;
    return updateRecord(SystemKeychain, self.group, locator, record, self.discoveryTag, self.discoveryUser);
}

- (CanvasKeychainResult)deleteLocator:(NSString *)locator {
    if (![self acceptsLocator:locator]) return CanvasKeychainUnavailable;
    return deleteRecord(SystemKeychain, self.group, locator);
}
- (CanvasKeychainResult)performOperation:(NSString *)operation
                                  intent:(NSString *)intent
                                 locator:(NSString *)locator
                         admittedLocator:(NSString *)admittedLocator
                                   input:(NSData *)input
                                  output:(NSData **)output {
    *output = nil;
    if (![self acceptsLocator:locator] || ![locator isEqual:admittedLocator]) return CanvasKeychainUnavailable;
    NSString *retain = self.gmailWorker ? @"retain-sender" : @"retain-refresh";
    NSString *resume = self.gmailWorker ? @"resume-sender" : @"rotate-refresh";
    NSString *forget = self.gmailWorker ? @"forget-sender" : @"forget-refresh";

    // The transport owner supplies intent and admittedLocator from trusted state.
    // CAS coordination is external and uses one publisher namespace lock.
    if ([operation isEqual:@"read"] && !input &&
        [@[retain, resume, forget] containsObject:intent ?: @""]) {
        return [self readLocator:locator record:output];
    }
    if ([intent isEqual:retain] && [operation isEqual:@"create"] && validRecord(input)) {
        return [self createLocator:locator record:input];
    }
    if ([intent isEqual:resume] && [operation isEqual:@"update"] && validRecord(input)) {
        return [self updateLocator:locator record:input];
    }
    if ([intent isEqual:forget] && [operation isEqual:@"delete"] && !input) {
        return [self deleteLocator:locator];
    }
    return CanvasKeychainUnavailable;
}
- (NSDictionary *)replyToRequest:(NSDictionary *)request
                           epoch:(NSString *)epoch
                          intent:(NSString *)intent
                         locator:(NSString *)locator
                      sequenceID:(NSUInteger *)sequenceID {
    if (![request isKindOfClass:NSDictionary.class] || request.count != 7 ||
        ![request[@"profile"] isEqual:(self.gmailWorker ? @"gmail-protected-item-request-v1" :
                                                          @"canvas-protected-item-request-v1")] ||
        !exactPattern(epoch, @"[a-f0-9]{32}", 32) || ![request[@"epoch"] isEqual:epoch] ||
        ![request[@"intent"] isEqual:intent] || ![request[@"locator"] isEqual:locator] ||
        *sequenceID >= INT32_MAX) return nil;

    NSNumber *number = request[@"id"];
    if (![number isKindOfClass:NSNumber.class] || CFGetTypeID((__bridge CFTypeRef)number) != CFNumberGetTypeID() ||
        CFNumberIsFloatType((__bridge CFNumberRef)number) ||
        ![number isEqualToNumber:@(*sequenceID + 1)]) return nil;

    NSString *operation = request[@"op"];
    if (![operation isKindOfClass:NSString.class]) return nil;
    id payload = request[@"data"];
    NSData *input = nil;
    if ([operation isEqual:@"create"] || [operation isEqual:@"update"]) {
        if (![payload isKindOfClass:NSString.class] || [payload length] > 10924) return nil;
        input = [[NSData alloc] initWithBase64EncodedString:payload options:0];
        if (!validRecord(input) || ![[input base64EncodedStringWithOptions:0] isEqual:payload]) return nil;
    } else if (payload != NSNull.null) return nil;

    *sequenceID += 1;
    NSData *output = nil;
    CanvasKeychainResult result = [self performOperation:operation intent:intent locator:locator
                                        admittedLocator:locator input:input output:&output];
    NSString *status = @"unavailable";
    id data = NSNull.null;
    switch (result) {
        case CanvasKeychainOK:
            if ([operation isEqual:@"read"]) {
                if (!validRecord(output)) return nil;
                data = [output base64EncodedStringWithOptions:0];
            }
            status = @"ok";
            break;
        case CanvasKeychainAbsent:
            if (![operation isEqual:@"read"]) return nil;
            status = @"absent";
            break;
        case CanvasKeychainConflict:
            if ([operation isEqual:@"read"]) return nil;
            status = @"conflict";
            break;
        case CanvasKeychainUnavailable:
            break;
    }
    return @{@"profile":self.gmailWorker ? @"gmail-protected-item-reply-v1" : @"canvas-protected-item-reply-v1", @"epoch":epoch,
             @"id":number, @"status":status, @"data":data};
}
- (BOOL)serveFrameOnSocket:(int)descriptor
                     epoch:(NSString *)epoch
                    intent:(NSString *)intent
                   locator:(NSString *)locator
                sequenceID:(NSUInteger *)sequenceID
                 readUntil:(NSTimeInterval)readUntil {
    struct sockaddr_storage peer;
    socklen_t peerSize = sizeof(peer);
    int flags = fcntl(descriptor, F_GETFL);
    int kind = 0;
    socklen_t kindSize = sizeof(kind);
    int suppressSignal = 1;
    if (descriptor < 3 || flags < 0 || !(flags & O_NONBLOCK) ||
        getpeername(descriptor, (struct sockaddr *)&peer, &peerSize) != 0 || peer.ss_family != AF_UNIX ||
        getsockopt(descriptor, SOL_SOCKET, SO_TYPE, &kind, &kindSize) != 0 || kind != SOCK_STREAM ||
        setsockopt(descriptor, SOL_SOCKET, SO_NOSIGPIPE, &suppressSignal, sizeof(suppressSignal)) != 0)
        return NO;

    uint32_t size = 0;
    if (!frameTransfer(descriptor, &size, 1, NO, readUntil)) return NO;
    NSTimeInterval deadline = MIN(readUntil, NSProcessInfo.processInfo.systemUptime + 2);
    if (!frameTransfer(descriptor, (uint8_t *)&size + 1, sizeof(size) - 1, NO, deadline)) return NO;
    size = ntohl(size);
    if (!size || size > CanvasItemFrameLimit) return NO;
    NSMutableData *body = [NSMutableData dataWithLength:size];
    if (!frameTransfer(descriptor, body.mutableBytes, size, NO, deadline)) return NO;
    NSDictionary *request = [NSJSONSerialization JSONObjectWithData:body options:0 error:nil];
    if (NSProcessInfo.processInfo.systemUptime >= readUntil) return NO;
    NSDictionary *reply = [self replyToRequest:request epoch:epoch intent:intent locator:locator
                                    sequenceID:sequenceID];
    if (!reply) return NO;
    NSData *response = [NSJSONSerialization dataWithJSONObject:reply options:0 error:nil];
    if (!response.length || response.length > CanvasItemFrameLimit) return NO;
    uint32_t header = htonl((uint32_t)response.length);
    deadline = NSProcessInfo.processInfo.systemUptime + 2;
    return frameTransfer(descriptor, &header, sizeof(header), YES, deadline) &&
        frameTransfer(descriptor, (void *)response.bytes, response.length, YES, deadline);
}
- (BOOL)serveFrameOnSocket:(int)descriptor
                     epoch:(NSString *)epoch
                    intent:(NSString *)intent
                   locator:(NSString *)locator
                sequenceID:(NSUInteger *)sequenceID {
    return [self serveFrameOnSocket:descriptor epoch:epoch intent:intent locator:locator
                         sequenceID:sequenceID readUntil:NSProcessInfo.processInfo.systemUptime + 2];
}

- (int)sendLeaseOnSocket:(int)descriptor
                   epoch:(NSString *)epoch
                  intent:(NSString *)intent
                 locator:(NSString *)locator
              generation:(uint64_t)generation {
    NSArray *intents = self.gmailWorker ? @[@"retain-sender", @"resume-sender", @"forget-sender"] :
        @[@"retain-refresh", @"rotate-refresh", @"forget-refresh"];
    if (descriptor < 3 || generation > INT64_MAX ||
        !exactPattern(epoch, @"[a-f0-9]{32}", 32) ||
        ![self acceptsLocator:locator] || ![intents containsObject:intent ?: @""]) return -1;
    struct sockaddr_storage peer;
    socklen_t peerSize = sizeof(peer);
    int kind = 0;
    socklen_t kindSize = sizeof(kind);
    int flags = fcntl(descriptor, F_GETFL);
    int suppressSignal = 1;
    if (flags < 0 || !(flags & O_NONBLOCK) ||
        getpeername(descriptor, (struct sockaddr *)&peer, &peerSize) != 0 || peer.ss_family != AF_UNIX ||
        getsockopt(descriptor, SOL_SOCKET, SO_TYPE, &kind, &kindSize) != 0 || kind != SOCK_DGRAM ||
        setsockopt(descriptor, SOL_SOCKET, SO_NOSIGPIPE, &suppressSignal, sizeof(suppressSignal)) != 0)
        return -1;
    NSDictionary *approval = @{@"profile":self.gmailWorker ? @"gmail-protected-lease-v1" : @"canvas-protected-lease-v1", @"epoch":epoch,
        @"intent":intent, @"locator":locator, @"generation":@(generation)};
    NSData *body = [NSJSONSerialization dataWithJSONObject:approval options:0 error:nil];
    if (!body.length || body.length > 1024) return -1;

    int peers[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, peers) != 0) return -1;
    BOOL sent = NO;
    if (peers[0] >= 3 && peers[1] >= 3 &&
        fcntl(peers[0], F_SETFD, FD_CLOEXEC) == 0 && fcntl(peers[1], F_SETFD, FD_CLOEXEC) == 0 &&
        fcntl(peers[0], F_SETFL, O_NONBLOCK) == 0) {
        union {
            struct cmsghdr alignment;
            unsigned char bytes[CMSG_SPACE(sizeof(int))];
        } control = {0};
        struct iovec payload = {(void *)body.bytes, body.length};
        struct msghdr message = {0};
        message.msg_iov = &payload;
        message.msg_iovlen = 1;
        message.msg_control = control.bytes;
        message.msg_controllen = sizeof(control.bytes);
        struct cmsghdr *header = CMSG_FIRSTHDR(&message);
        header->cmsg_len = CMSG_LEN(sizeof(int));
        header->cmsg_level = SOL_SOCKET;
        header->cmsg_type = SCM_RIGHTS;
        memcpy(CMSG_DATA(header), &peers[1], sizeof(int));
        sent = sendmsg(descriptor, &message, 0) == (ssize_t)body.length;
    }
    close(peers[1]);
    if (sent) return peers[0];
    close(peers[0]);
    return -1;
}

- (void)serveOwnedLeaseOnSocket:(int)descriptor
                          epoch:(NSString *)epoch
                         intent:(NSString *)intent
                        locator:(NSString *)locator {
    if (descriptor < 3) return;
    @try {
        // Keep the lease private to the worker and its one approved operation.
        if (fcntl(descriptor, F_SETFD, FD_CLOEXEC) != 0 ||
            !exactPattern(epoch, @"[a-f0-9]{32}", 32) ||
            ![self acceptsLocator:locator]) return;
        NSDictionary *frameBudgets = self.gmailWorker ?
            @{@"retain-sender":@2, @"resume-sender":@5, @"forget-sender":@3} :
            @{@"retain-refresh":@2, @"rotate-refresh":@5, @"forget-refresh":@3};
        NSUInteger budget = [frameBudgets[intent ?: @""] unsignedIntegerValue];
        NSTimeInterval deadline = NSProcessInfo.processInfo.systemUptime + 34;
        NSUInteger sequence = 0;
        while (sequence < budget) {
            @autoreleasepool {
                if (![self serveFrameOnSocket:descriptor epoch:epoch intent:intent locator:locator
                                    sequenceID:&sequence readUntil:deadline]) break;
            }
        }
    } @finally {
        close(descriptor);
    }
}
@end
