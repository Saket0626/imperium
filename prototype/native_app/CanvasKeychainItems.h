#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

typedef NS_ENUM(NSInteger, CanvasKeychainResult) {
    CanvasKeychainOK,
    CanvasKeychainAbsent,
    CanvasKeychainConflict,
    CanvasKeychainUnavailable,
};

/// Publisher-owned item driver. Call only through the exact-item coordinator
/// while it holds the shared namespace lock. The preview has no publisher identity.
@interface CanvasKeychainItems : NSObject
- (instancetype)init NS_UNAVAILABLE;
+ (instancetype)new NS_UNAVAILABLE;
+ (nullable instancetype)openForSigningIdentifier:(NSString *)identifier team:(NSString *)team;
/// Bind discovery metadata to one exact account on a dedicated worker.
- (nullable CanvasKeychainItems *)accountWorkerForPublisher:(NSArray *)publisher
                                                       user:(NSString *)user
                                                    locator:(NSString *)locator;
/// Use the Gmail-only namespace and the exact Google desktop client and subject.
- (nullable CanvasKeychainItems *)gmailAccountWorkerForClient:(NSString *)client
                                                      subject:(NSString *)subject
                                                      locator:(NSString *)locator
                                                 displayEmail:(nullable NSString *)displayEmail;
/// List only app-owned account metadata for the current publisher. Never returns secret data.
- (nullable NSArray<NSString *> *)savedAccountsForPublisher:(NSArray *)publisher;
/// List app-owned subject and display email metadata for one pinned Google client.
- (nullable NSArray<NSDictionary<NSString *, NSString *> *> *)savedGmailAccountsForClient:(NSString *)client;
- (nullable NSString *)gmailLocatorForClient:(NSString *)client subject:(NSString *)subject;
- (CanvasKeychainResult)readLocator:(NSString *)locator record:(NSData * _Nullable * _Nonnull)record;
- (CanvasKeychainResult)createLocator:(NSString *)locator record:(NSData *)record;
- (CanvasKeychainResult)updateLocator:(NSString *)locator record:(NSData *)record;
- (CanvasKeychainResult)deleteLocator:(NSString *)locator;
/// Dispatch one operation under an already admitted exact-item lease.
- (CanvasKeychainResult)performOperation:(NSString *)operation
                                  intent:(NSString *)intent
                                 locator:(NSString *)locator
                         admittedLocator:(NSString *)admittedLocator
                                   input:(nullable NSData *)input
                                  output:(NSData * _Nullable * _Nonnull)output;
/// Handle a decoded private request. Return nil when the channel must retire.
- (nullable NSDictionary *)replyToRequest:(NSDictionary *)request
                                     epoch:(NSString *)epoch
                                    intent:(NSString *)intent
                                   locator:(NSString *)locator
                                sequenceID:(NSUInteger *)sequenceID;
/// Serve one frame off the main thread. Caller owns descriptor lifetime.
- (BOOL)serveFrameOnSocket:(int)descriptor
                     epoch:(NSString *)epoch
                    intent:(NSString *)intent
                   locator:(NSString *)locator
                sequenceID:(NSUInteger *)sequenceID;
/// Send one approved lease to the owned service and return the worker endpoint.
- (int)sendLeaseOnSocket:(int)descriptor
                   epoch:(NSString *)epoch
                  intent:(NSString *)intent
                 locator:(NSString *)locator
              generation:(uint64_t)generation;
/// Consume a dedicated lease descriptor on a worker and close it on return.
- (void)serveOwnedLeaseOnSocket:(int)descriptor
                          epoch:(NSString *)epoch
                         intent:(NSString *)intent
                        locator:(NSString *)locator;
@end

NS_ASSUME_NONNULL_END
