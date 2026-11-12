"""Compile the real native driver and substitute all Keychain item operations."""
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest

from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.gmail_authorization import GmailProtectedSender
from imperium.native_web import CanvasProtectedItemChannel, CanvasProtectedLeaseReceiver, GmailProtectedLeaseReceiver
from tests.test_canvas_protected_refresh import CALLBACK, ORIGIN, SCOPE


ROOT = Path(__file__).resolve().parents[1]
DRIVER = r'''
#include <assert.h>

static NSString *const Group = @"ABCD123456.org.imperium.test";
static NSString *Service = @"org.imperium.canvas.refresh.v1";
static NSString *ExpectedUser = @"8", *ExpectedDisplayEmail;
static NSString *Locator;
static NSData *Record;
static id Reply, DataReply;
static NSData *Reference, *ExpectedTag;
static OSStatus DataStatus;
static OSStatus Status;
static NSUInteger Calls;

static NSDictionary *checkQuery(CFDictionaryRef query) {
    Calls++;
    NSDictionary *d = (__bridge NSDictionary *)query;
    assert([d[(__bridge NSString *)kSecClass] isEqual:(__bridge NSString *)kSecClassGenericPassword]);
    assert([d[(__bridge NSString *)kSecAttrService] isEqual:Service]);
    assert([d[(__bridge NSString *)kSecAttrAccount] isEqual:Locator]);
    assert([d[(__bridge NSString *)kSecAttrAccessGroup] isEqual:Group]);
    assert(d[(__bridge NSString *)kSecAttrSynchronizable] == (__bridge id)kCFBooleanFalse);
    assert(d[(__bridge NSString *)kSecUseDataProtectionKeychain] == (__bridge id)kCFBooleanTrue);
    LAContext *context = d[(__bridge NSString *)kSecUseAuthenticationContext];
    assert([context isKindOfClass:LAContext.class] && context.interactionNotAllowed);
    assert(!d[(__bridge NSString *)kSecUseKeychain]);
    return d;
}

static OSStatus readItem(CFDictionaryRef query, CFTypeRef *result) {
    NSDictionary *incoming = (__bridge NSDictionary *)query;
    if ([incoming[(__bridge NSString *)kSecMatchLimit] isEqual:@65]) {
        assert(incoming.count == 9);
        assert(!incoming[(__bridge NSString *)kSecAttrAccount]);
        assert(!incoming[(__bridge NSString *)kSecReturnData]);
        assert(!incoming[(__bridge NSString *)kSecReturnPersistentRef]);
        assert([incoming[(__bridge NSString *)kSecAttrGeneric] isEqual:ExpectedTag]);
        NSMutableDictionary *exact = [incoming mutableCopy];
        exact[(__bridge NSString *)kSecAttrAccount] = Locator;
        checkQuery((__bridge CFDictionaryRef)exact);
        *result = CFBridgingRetain(Reply);
        return Status;
    }
    NSDictionary *d = checkQuery(query);
    assert(d[(__bridge NSString *)kSecReturnAttributes] == (__bridge id)kCFBooleanTrue);
    if ([d[(__bridge NSString *)kSecMatchLimit] isEqual:(__bridge NSString *)kSecMatchLimitAll]) {
        assert(d.count == 10 && !d[(__bridge NSString *)kSecReturnData]);
        assert(d[(__bridge NSString *)kSecReturnPersistentRef] == (__bridge id)kCFBooleanTrue);
        *result = CFBridgingRetain(Reply);
        return Status;
    }
    assert(d.count == 11);
    assert([d[(__bridge NSString *)kSecMatchLimit] isEqual:(__bridge NSString *)kSecMatchLimitOne]);
    assert(d[(__bridge NSString *)kSecReturnData] == (__bridge id)kCFBooleanTrue);
    assert(d[(__bridge NSString *)kSecReturnPersistentRef] == (__bridge id)kCFBooleanTrue);
    *result = CFBridgingRetain(DataReply);
    return DataStatus;
}

static OSStatus addItem(CFDictionaryRef query, CFTypeRef *result) {
    NSDictionary *d = checkQuery(query);
    assert(result == NULL && d.count == (ExpectedTag ? 11 : 9) + (ExpectedDisplayEmail ? 1 : 0));
    if (ExpectedTag) {
        assert([d[(__bridge NSString *)kSecAttrGeneric] isEqual:ExpectedTag]);
        assert([d[(__bridge NSString *)kSecAttrLabel] isEqual:ExpectedUser]);
    }
    if (ExpectedDisplayEmail) assert([d[(__bridge NSString *)kSecAttrComment] isEqual:ExpectedDisplayEmail]);
    assert([d[(__bridge NSString *)kSecAttrAccessible] isEqual:
            (__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly]);
    assert([d[(__bridge NSString *)kSecValueData] isEqual:Record]);
    return Status;
}

static OSStatus updateItem(CFDictionaryRef query, CFDictionaryRef values) {
    assert(checkQuery(query).count == 7);
    NSDictionary *change = (__bridge NSDictionary *)values;
    assert(change.count == (ExpectedTag ? 3 : 1));
    assert([change[(__bridge NSString *)kSecValueData] isEqual:Record]);
    if (ExpectedTag) {
        assert([change[(__bridge NSString *)kSecAttrGeneric] isEqual:ExpectedTag]);
        assert([change[(__bridge NSString *)kSecAttrLabel] isEqual:@"8"]);
    }
    return Status;
}

static OSStatus removeItem(CFDictionaryRef query) {
    assert(checkQuery(query).count == 7);
    return Status;
}

@interface LeaseFixture : CanvasKeychainItems
@end
@implementation LeaseFixture
- (CanvasKeychainResult)readLocator:(NSString *)locator record:(NSData **)record {
    assert([locator isEqual:Locator]);
    Calls++;
    *record = Record;
    return CanvasKeychainOK;
}
- (CanvasKeychainResult)createLocator:(NSString *)locator record:(NSData *)record {
    assert([locator isEqual:Locator] && [record isEqual:Record]);
    Calls++;
    return CanvasKeychainOK;
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        Locator = [@"canvas-refresh-v1:" stringByPaddingToLength:82 withString:@"a" startingAtIndex:0];
        Record = [@"synthetic" dataUsingEncoding:NSUTF8StringEncoding];
        Reference = [@"synthetic-reference" dataUsingEncoding:NSUTF8StringEncoding];
        CanvasKeychainAPI api = {readItem, addItem, updateItem, removeItem};
        NSString *test = [NSString stringWithUTF8String:argv[1]];
        if ([test isEqual:@"read"]) {
            NSMutableDictionary *item = [@{
                (__bridge NSString *)kSecAttrService: @"org.imperium.canvas.refresh.v1",
                (__bridge NSString *)kSecAttrAccount: Locator,
                (__bridge NSString *)kSecAttrAccessGroup: Group,
                (__bridge NSString *)kSecAttrAccessible: (__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                (__bridge NSString *)kSecValuePersistentRef: Reference,
            } mutableCopy];
            NSData *data = nil;
            Reply = @[item];
            NSMutableDictionary *value = [item mutableCopy];
            value[(__bridge NSString *)kSecValueData] = Record;
            DataReply = value;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainOK && [data isEqual:Record]);
            Reply = @[item, item];
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            Reply = item;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            Reply = @[item];
            item[(__bridge NSString *)kSecAttrAccount] = @"wrong";
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            item[(__bridge NSString *)kSecAttrAccount] = Locator;
            item[(__bridge NSString *)kSecAttrSynchronizable] = @YES;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            item[(__bridge NSString *)kSecAttrSynchronizable] = @NO;
            value[(__bridge NSString *)kSecValueData] = [NSMutableData dataWithLength:8193];
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            value[(__bridge NSString *)kSecValueData] = Record;
            value[(__bridge NSString *)kSecAttrAccount] = @"wrong";
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            value[(__bridge NSString *)kSecAttrAccount] = Locator;
            value[(__bridge NSString *)kSecValuePersistentRef] = [NSData data];
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            value[(__bridge NSString *)kSecValuePersistentRef] = Reference;
            DataStatus = errSecItemNotFound;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            DataStatus = errSecSuccess;
            [item removeObjectForKey:(__bridge NSString *)kSecValuePersistentRef];
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
        } else if ([test isEqual:@"discovery"]) {
            NSArray *publisher = @[@"https://school.example.test", @"1234",
                @"https://publisher.example.test/oauth/canvas", @[@"url:GET|/api/v1/courses"]];
            Locator = accountLocator(publisher, @"8");
            assert([Locator isEqual:[NSString stringWithUTF8String:argv[2]]]);
            ExpectedTag = bindingHash(publisher);
            assert(createRecord(api, Group, Locator, Record, ExpectedTag, @"8", nil) == CanvasKeychainOK);
            assert(updateRecord(api, Group, Locator, Record, ExpectedTag, @"8") == CanvasKeychainOK);
            NSMutableDictionary *item = [@{
                (__bridge NSString *)kSecAttrService: @"org.imperium.canvas.refresh.v1",
                (__bridge NSString *)kSecAttrAccount: Locator,
                (__bridge NSString *)kSecAttrAccessGroup: Group,
                (__bridge NSString *)kSecAttrAccessible: (__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                (__bridge NSString *)kSecAttrGeneric: ExpectedTag,
                (__bridge NSString *)kSecAttrLabel: @"8",
            } mutableCopy];
            Reply = @[item];
            assert([savedAccounts(api, Group, publisher) isEqual:@[@"8"]]);
            Reply = @[item, item];
            assert(!savedAccounts(api, Group, publisher));
            Reply = @[item];
            item[(__bridge NSString *)kSecAttrLabel] = @"9";
            assert(!savedAccounts(api, Group, publisher));
            item[(__bridge NSString *)kSecAttrLabel] = @"8";
            item[(__bridge NSString *)kSecAttrGeneric] = [NSData data];
            assert(!savedAccounts(api, Group, publisher));
            Reply = nil;
            Status = errSecItemNotFound;
            assert([savedAccounts(api, Group, publisher) isEqual:@[]]);
            Status = errSecInteractionNotAllowed;
            assert(!savedAccounts(api, Group, publisher));
        } else if ([test isEqual:@"status"]) {
            NSData *data = Record;
            Status = errSecItemNotFound;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainAbsent && !data);
            Status = errSecInteractionNotAllowed;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            Status = errSecMissingEntitlement;
            assert(readRecord(api, Group, Locator, &data) == CanvasKeychainUnavailable && !data);
            Status = errSecDuplicateItem;
            assert(createRecord(api, Group, Locator, Record, nil, nil, nil) == CanvasKeychainConflict);
            Status = errSecItemNotFound;
            assert(updateRecord(api, Group, Locator, Record, nil, nil) == CanvasKeychainConflict);
            assert(deleteRecord(api, Group, Locator) == CanvasKeychainConflict);
            Status = errSecSuccess;
            assert(createRecord(api, Group, Locator, Record, nil, nil, nil) == CanvasKeychainOK);
            assert(updateRecord(api, Group, Locator, Record, nil, nil) == CanvasKeychainOK);
            assert(deleteRecord(api, Group, Locator) == CanvasKeychainOK);
        } else if ([test isEqual:@"send-lease"]) {
            assert(argc == 3);
            int descriptor = atoi(argv[2]);
            assert(fcntl(descriptor, F_SETFL, O_NONBLOCK) == 0);
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            NSString *epoch = [@"" stringByPaddingToLength:32 withString:@"a" startingAtIndex:0];
            assert([owner sendLeaseOnSocket:descriptor epoch:@"bad" intent:@"rotate-refresh"
                                    locator:Locator generation:7] == -1);
            int worker = [owner sendLeaseOnSocket:descriptor epoch:epoch intent:@"rotate-refresh"
                                           locator:Locator generation:7];
            assert(worker >= 3 && (fcntl(worker, F_GETFD) & FD_CLOEXEC));
            // The native launch owner keeps the datagram channel alive through lease retirement.
            [owner serveOwnedLeaseOnSocket:worker epoch:epoch intent:@"rotate-refresh" locator:Locator];
            close(descriptor);
            assert(Calls == 1);
        } else if ([test isEqual:@"gmail-sender"]) {
            assert(argc == 3);
            NSString *canvas = Locator;
            Locator = [NSString stringWithUTF8String:argv[2]];
            NSString *client = @"test-client.apps.googleusercontent.com";
            Service = @"org.imperium.gmail.sender.v1";
            assert([gmailLocator(gmailPublisher(client), @"google-subject") isEqual:Locator]);
            assert([itemQuery(Group, Locator)[(__bridge NSString *)kSecAttrService] isEqual:Service]);
            assert([itemQuery(Group, canvas)[(__bridge NSString *)kSecAttrService]
                    isEqual:@"org.imperium.canvas.refresh.v1"]);
            CanvasKeychainItems *owner = [[CanvasKeychainItems alloc] initWithGroup:Group];
            CanvasKeychainItems *worker = [owner gmailAccountWorkerForClient:client subject:@"google-subject" locator:Locator displayEmail:nil];
            assert(worker && [worker acceptsLocator:Locator]);
            assert(![owner acceptsLocator:Locator] && ![worker acceptsLocator:canvas]);
            assert(![worker savedAccountsForPublisher:@[]] && ![worker savedGmailAccountsForClient:client]);
            assert(![owner gmailAccountWorkerForClient:client subject:@"another-subject" locator:Locator displayEmail:nil]);
            assert(![owner gmailAccountWorkerForClient:@"other.apps.googleusercontent.com" subject:@"google-subject" locator:Locator displayEmail:nil]);
            NSData *output = nil;
            assert([worker performOperation:@"read" intent:@"rotate-refresh" locator:Locator
                          admittedLocator:Locator input:nil output:&output] == CanvasKeychainUnavailable);
            assert([worker performOperation:@"delete" intent:@"resume-sender" locator:Locator
                          admittedLocator:Locator input:nil output:&output] == CanvasKeychainUnavailable);
            assert([worker performOperation:@"read" intent:@"resume-sender" locator:canvas
                          admittedLocator:canvas input:nil output:&output] == CanvasKeychainUnavailable);
            ExpectedTag = bindingHash(gmailPublisher(client));
            ExpectedUser = @"google-subject";
            ExpectedDisplayEmail = @"student@example.test";
            Status = errSecSuccess;
            assert(createRecord(api, Group, Locator, Record, ExpectedTag, ExpectedUser, ExpectedDisplayEmail) == CanvasKeychainOK);
            NSMutableDictionary *item = [@{
                (__bridge NSString *)kSecAttrService: Service,
                (__bridge NSString *)kSecAttrAccount: Locator,
                (__bridge NSString *)kSecAttrAccessGroup: Group,
                (__bridge NSString *)kSecAttrAccessible: (__bridge NSString *)kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                (__bridge NSString *)kSecAttrGeneric: ExpectedTag,
                (__bridge NSString *)kSecAttrLabel: ExpectedUser,
                (__bridge NSString *)kSecAttrComment: ExpectedDisplayEmail,
            } mutableCopy];
            Reply = @[item];
            NSArray *visible = savedAccountMetadata(api, Group, gmailPublisher(client), YES);
            assert(visible.count == 1 && [visible[0][@"email"] isEqual:ExpectedDisplayEmail]);
            item[(__bridge NSString *)kSecValueData] = Record;
            assert(!savedAccountMetadata(api, Group, gmailPublisher(client), YES));
        } else if ([test isEqual:@"send-gmail-lease"]) {
            assert(argc == 4);
            Locator = [NSString stringWithUTF8String:argv[3]];
            int descriptor = atoi(argv[2]);
            assert(fcntl(descriptor, F_SETFL, O_NONBLOCK) == 0);
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            owner.gmailWorker = YES;
            owner.discoveryLocator = Locator;
            NSString *epoch = [@"" stringByPaddingToLength:32 withString:@"a" startingAtIndex:0];
            int worker = [owner sendLeaseOnSocket:descriptor epoch:epoch intent:@"resume-sender"
                                          locator:Locator generation:7];
            assert(worker >= 3);
            [owner serveOwnedLeaseOnSocket:worker epoch:epoch intent:@"resume-sender" locator:Locator];
            close(descriptor);
            assert(Calls == 1);
        } else if ([test isEqual:@"inherited"]) {
            assert(argc == 3);
            int descriptor = atoi(argv[2]);
            assert(fcntl(descriptor, F_SETFL, O_NONBLOCK) == 0);
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            NSString *epoch = [@"" stringByPaddingToLength:32 withString:@"a" startingAtIndex:0];
            [owner serveOwnedLeaseOnSocket:descriptor epoch:epoch intent:@"rotate-refresh" locator:Locator];
            assert(Calls == 2);
            assert(fcntl(descriptor, F_GETFD) == -1 && errno == EBADF);
        } else if ([test isEqual:@"frame"]) {
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            NSString *epoch = [@"" stringByPaddingToLength:32 withString:@"a" startingAtIndex:0];
            NSDictionary *packet = @{@"profile":@"canvas-protected-item-request-v1",
                @"epoch":epoch, @"id":@1, @"locator":Locator, @"intent":@"rotate-refresh",
                @"op":@"read", @"data":NSNull.null};
            int peers[2];
            assert(socketpair(AF_UNIX, SOCK_STREAM, 0, peers) == 0);
            assert(fcntl(peers[0], F_SETFL, O_NONBLOCK) == 0);
            NSData *body = [NSJSONSerialization dataWithJSONObject:packet options:0 error:nil];
            uint32_t header = htonl((uint32_t)body.length);
            assert(send(peers[1], &header, sizeof(header), 0) == sizeof(header));
            assert(send(peers[1], body.bytes, body.length, 0) == (ssize_t)body.length);
            NSUInteger sequence = 0;
            assert([owner serveFrameOnSocket:peers[0] epoch:epoch intent:@"rotate-refresh"
                                     locator:Locator sequenceID:&sequence]);
            assert(recv(peers[1], &header, sizeof(header), MSG_WAITALL) == sizeof(header));
            assert(ntohl(header) > 0 && ntohl(header) <= 16384);
            NSMutableData *replyBytes = [NSMutableData dataWithLength:ntohl(header)];
            assert(recv(peers[1], replyBytes.mutableBytes, replyBytes.length, MSG_WAITALL) == (ssize_t)replyBytes.length);
            NSDictionary *reply = [NSJSONSerialization JSONObjectWithData:replyBytes options:0 error:nil];
            assert([reply[@"status"] isEqual:@"ok"] && [reply[@"id"] isEqual:@1]);
            assert([reply[@"data"] isEqual:[Record base64EncodedStringWithOptions:0]]);
            header = htonl(16385);
            assert(send(peers[1], &header, sizeof(header), 0) == sizeof(header));
            assert(![owner serveFrameOnSocket:peers[0] epoch:epoch intent:@"rotate-refresh"
                                      locator:Locator sequenceID:&sequence]);
            assert(sequence == 1 && Calls == 1);
            close(peers[0]);
            close(peers[1]);
        } else if ([test isEqual:@"packet"]) {
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            NSString *epoch = [@"" stringByPaddingToLength:32 withString:@"a" startingAtIndex:0];
            NSMutableDictionary *packet = [@{@"profile":@"canvas-protected-item-request-v1",
                @"epoch":epoch, @"id":@1, @"locator":Locator, @"intent":@"rotate-refresh",
                @"op":@"read", @"data":NSNull.null} mutableCopy];
            NSUInteger sequence = 0;
            packet[@"id"] = @YES;
            assert(![owner replyToRequest:packet epoch:epoch intent:@"rotate-refresh" locator:Locator sequenceID:&sequence]);
            packet[@"id"] = @1;
            assert(![owner replyToRequest:packet epoch:epoch intent:@"forget-refresh" locator:Locator sequenceID:&sequence]);
            assert(!sequence && !Calls);
            NSDictionary *reply = [owner replyToRequest:packet epoch:epoch intent:@"rotate-refresh"
                                               locator:Locator sequenceID:&sequence];
            assert([reply[@"status"] isEqual:@"ok"] && [reply[@"id"] isEqual:@1]);
            assert([reply[@"data"] isEqual:[Record base64EncodedStringWithOptions:0]]);
            assert(![owner replyToRequest:packet epoch:epoch intent:@"rotate-refresh" locator:Locator sequenceID:&sequence]);
            packet[@"id"] = @2;
            packet[@"op"] = @"update";
            packet[@"data"] = @"bad-encoding";
            assert(![owner replyToRequest:packet epoch:epoch intent:@"rotate-refresh" locator:Locator sequenceID:&sequence]);
            assert(sequence == 1 && Calls == 1);
        } else if ([test isEqual:@"lease"]) {
            LeaseFixture *owner = [[LeaseFixture alloc] initWithGroup:Group];
            NSData *data = nil;
            assert([owner performOperation:@"read" intent:@"rotate-refresh" locator:Locator
                          admittedLocator:Locator input:nil output:&data] == CanvasKeychainOK);
            assert([data isEqual:Record]);
            assert([owner performOperation:@"read" intent:@"rotate-refresh" locator:Locator
                          admittedLocator:@"other" input:nil output:&data] == CanvasKeychainUnavailable);
            assert(!data && Calls == 1);
            assert([owner performOperation:@"delete" intent:@"rotate-refresh" locator:Locator
                          admittedLocator:Locator input:nil output:&data] == CanvasKeychainUnavailable);
            assert([owner performOperation:@"create" intent:@"retain-refresh" locator:Locator
                          admittedLocator:Locator input:Record output:&data] == CanvasKeychainOK);
            assert(!data && Calls == 2);
        } else if ([test isEqual:@"reject"]) {
            NSData *data = Record;
            assert(readRecord(api, Group, @"bad", &data) == CanvasKeychainUnavailable && !data);
            assert(createRecord(api, Group, Locator, [NSData data], nil, nil, nil) == CanvasKeychainUnavailable);
            assert(updateRecord(api, Group, Locator, [NSMutableData dataWithLength:8193], nil, nil) == CanvasKeychainUnavailable);
            assert(deleteRecord(api, Group, [Locator stringByAppendingString:@"0"]) == CanvasKeychainUnavailable);
            assert(Calls == 0);
            assert(![CanvasKeychainItems openForSigningIdentifier:@"org.imperium.test" team:@"ABCD123456"]);
            assert(!validPublisher(@"org.imperium.test \"bad\"", @"ABCD123456"));
        } else {
            return 2;
        }
        return 0;
    }
}
'''


class NativeCanvasKeychainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix='imperium-keychain-fixture-')
        cls.addClassCleanup(temp.cleanup)
        source = Path(temp.name)/'driver.m'
        cls.driver = Path(temp.name)/'driver'
        source.write_text('#include '+json.dumps(str(ROOT/'native_app/CanvasKeychainItems.m'))+'\n'+DRIVER)
        subprocess.run(['/usr/bin/xcrun', 'clang', '-fobjc-arc', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-framework', 'Foundation', '-framework', 'Security',
                        '-framework', 'LocalAuthentication', str(source), '-o', str(cls.driver)],
                       check=True, capture_output=True, timeout=30)

    def run_driver(self, case, *arguments):
        result = subprocess.run([str(self.driver), case, *arguments], capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))

    def test_read_requires_one_exact_bounded_item(self):
        self.run_driver('read')

    def test_discovery_is_publisher_scoped_and_attributes_only(self):
        from imperium.canvas_connection_setup import CanvasProtectedRefresh
        publisher = CanvasPublicClient('https://school.example.test', '1234',
                                       'https://publisher.example.test/oauth/canvas',
                                       ('url:GET|/api/v1/courses',))
        self.run_driver('discovery', CanvasProtectedRefresh.item_locator(publisher, '8'))

    def test_refusals_are_distinct_from_absence_and_conflict(self):
        self.run_driver('status')

    def test_invalid_input_and_unprovisioned_executable_refuse(self):
        self.run_driver('reject')

    def test_operation_lease_is_scoped_to_intent_and_exact_item(self):
        self.run_driver('lease')

    def test_gmail_slot_uses_the_same_binding_in_python_and_native(self):
        locator = GmailProtectedSender.item_locator('test-client.apps.googleusercontent.com', 'google-subject')
        self.run_driver('gmail-sender', locator)

    def test_compiled_gmail_owner_uses_distinct_lease_and_store(self):
        locator = GmailProtectedSender.item_locator('test-client.apps.googleusercontent.com', 'google-subject')
        left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with left, right, tempfile.TemporaryDirectory() as path:
            descriptor = right.fileno()
            with subprocess.Popen([str(self.driver), 'send-gmail-lease', str(descriptor), locator],
                                  pass_fds=(descriptor,), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as owner:
                right.close()
                receiver = GmailProtectedLeaseReceiver(left, str(Path(path).resolve()))
                with receiver(locator, 'resume-sender', 7, 'a'*32) as store:
                    self.assertEqual(store.read(locator), b'synthetic')
                    self.assertEqual((Path(path)/'gmail-sender.lock').read_bytes(), b'')
                    self.assertFalse((Path(path)/'canvas-refresh.lock').exists())
                    with self.assertRaises(ValueError):
                        store.read('canvas-refresh-v1:'+'a'*64)
                output, errors = owner.communicate(timeout=5)
                self.assertEqual((owner.returncode, output, errors), (0, b'', b''))

    def test_private_packet_requires_the_current_lease_and_next_sequence(self):
        self.run_driver('packet')

    def test_private_frame_round_trip_and_oversize_refusal(self):
        self.run_driver('frame')

    def test_python_channel_round_trip_to_compiled_inherited_owner(self):
        left, right = socket.socketpair()
        with left, right:
            descriptor = right.fileno()
            with subprocess.Popen([str(self.driver), 'inherited', str(descriptor)],
                                  pass_fds=(descriptor,), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as owner:
                right.close()
                publisher = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
                locator = 'canvas-refresh-v1:' + 'a'*64
                channel = CanvasProtectedItemChannel(left, 'a'*32, publisher, locator,
                                                     'rotate-refresh', threading.Event())
                self.assertEqual(channel.read(locator), b'synthetic')
                self.assertEqual(channel.read(locator), b'synthetic')
                left.shutdown(socket.SHUT_WR)
                left.settimeout(2)
                self.assertEqual(left.recv(1), b'')
                output, errors = owner.communicate(timeout=5)
                self.assertEqual((owner.returncode, output, errors), (0, b'', b''))

    def test_compiled_owner_sends_lease_to_python_service_receiver(self):
        left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with left, right, tempfile.TemporaryDirectory() as path:
            descriptor = right.fileno()
            with subprocess.Popen([str(self.driver), 'send-lease', str(descriptor)],
                                  pass_fds=(descriptor,), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as owner:
                right.close()
                publisher = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
                receiver = CanvasProtectedLeaseReceiver(left, publisher, str(Path(path).resolve()))
                locator = 'canvas-refresh-v1:' + 'a'*64
                with receiver(locator, 'rotate-refresh', 7, 'a'*32) as store:
                    self.assertEqual(store.read(locator), b'synthetic')
                output, errors = owner.communicate(timeout=5)
                self.assertEqual((owner.returncode, output, errors), (0, b'', b''))
