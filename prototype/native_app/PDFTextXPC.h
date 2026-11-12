#import <Foundation/Foundation.h>
@protocol ImperiumPDFTextProtocol
// Only a non-secret fixed-length nonce may precede the verified reply.
- (void)prepare:(NSData *)nonce reply:(void (^)(NSData *))reply;
- (void)extract:(NSData *)content nonce:(NSData *)nonce reply:(void (^)(NSData *))reply;
@end
@protocol ImperiumPDFOwnerMonitor
- (void)footprint:(int)process nonce:(NSData *)nonce reply:(void (^)(BOOL,uint64_t))reply;
- (void)finished:(NSInteger)reason peak:(uint64_t)peak nonce:(NSData *)nonce reply:(void (^)(BOOL))reply;
@end
static inline NSXPCInterface *ImperiumPDFMonitorInterface(void) {
    NSXPCInterface *interface=[NSXPCInterface interfaceWithProtocol:@protocol(ImperiumPDFOwnerMonitor)];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(footprint:nonce:reply:) argumentIndex:1 ofReply:NO];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(finished:peak:nonce:reply:) argumentIndex:2 ofReply:NO];
    return interface;
}
static inline NSXPCInterface *ImperiumPDFInterface(void) {
    NSXPCInterface *interface = [NSXPCInterface interfaceWithProtocol:@protocol(ImperiumPDFTextProtocol)];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(prepare:reply:) argumentIndex:0 ofReply:NO];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(prepare:reply:) argumentIndex:0 ofReply:YES];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(extract:nonce:reply:) argumentIndex:0 ofReply:NO];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(extract:nonce:reply:) argumentIndex:1 ofReply:NO];
    [interface setClasses:[NSSet setWithObject:NSData.class] forSelector:@selector(extract:nonce:reply:) argumentIndex:0 ofReply:YES];
    return interface;
}
