#import <Foundation/Foundation.h>
@class ImperiumPDFTextClient;
// Read-only distribution gate. Does not launch, register, grant or transmit.
@interface ImperiumPDFTextPackage : NSObject
@property(nonatomic,readonly,copy) NSString *serviceIdentifier;
@property(nonatomic,readonly,copy) NSString *serviceRequirement;
+ (instancetype)verifyOwnerBundle:(NSURL *)ownerBundle identifier:(NSString *)identifier
    team:(NSString *)team helperCDHash:(NSString *)helperCDHash workerCDHash:(NSString *)workerCDHash;
// Creates an inert client only. No connection until an independently admitted extract.
- (ImperiumPDFTextClient *)makeClient;
@end
