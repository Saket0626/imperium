#import <Foundation/Foundation.h>
// The service name and requirement come from a reviewed publisher bundle, never a web request.
@interface ImperiumPDFTextClient : NSObject
- (instancetype)initWithService:(NSString *)service requirement:(NSString *)requirement;
- (void)extract:(NSData *)content
       current:(BOOL (^)(NSString *sourceSHA256, NSString *purpose))current
         reply:(void (^)(NSData *result))reply;
- (void)cancel;
@end
