#import "PDFTextPackage.h"
#import "PDFTextClient.h"
#import "PDFTextWorkerIdentity.h"
#import <stdlib.h>
static BOOL PDFMatch(NSString *value,NSString *pattern) {
    return [value isKindOfClass:NSString.class] && [value rangeOfString:pattern options:NSRegularExpressionSearch].location!=NSNotFound;
}
static NSString *PDFPublisher(NSString *identifier,NSString *team) {
    return [NSString stringWithFormat:@"anchor apple generic and identifier \"%@\" and certificate leaf[subject.OU] = \"%@\"",identifier,team];
}
static BOOL PDFStatic(NSURL *url,NSString *rule,NSString *digest,BOOL worker,BOOL owner) {
    SecStaticCodeRef code=NULL;SecRequirementRef requirement=NULL;CFDictionaryRef info=NULL;
    BOOL ok=SecRequirementCreateWithString((__bridge CFStringRef)rule,kSecCSDefaultFlags,&requirement)==errSecSuccess &&
        SecStaticCodeCreateWithPath((__bridge CFURLRef)url,kSecCSDefaultFlags,&code)==errSecSuccess &&
        SecStaticCodeCheckValidity(code,kSecCSStrictValidate,requirement)==errSecSuccess &&
        SecCodeCopySigningInformation(code,kSecCSSigningInformation,&info)==errSecSuccess;
    NSDictionary *details=CFBridgingRelease(info);if(code)CFRelease(code);if(requirement)CFRelease(requirement);
    if(!ok)return NO;
    if(digest){
        NSData *unique=details[(__bridge NSString *)kSecCodeInfoUnique];
        if(![unique isKindOfClass:NSData.class] || unique.length!=20)return NO;
        NSMutableString *actual=[NSMutableString string];const unsigned char *bytes=unique.bytes;
        for(NSUInteger n=0;n<unique.length;n++)[actual appendFormat:@"%02x",bytes[n]];
        if(![actual isEqual:digest])return NO;
    }
    if(owner)return YES; // Broad owner permissions are not inherited by XPC service.
    NSDictionary *entitlements=details[(__bridge NSString *)kSecCodeInfoEntitlementsDict];
    if(worker)return PDFWorkerEntitlements(entitlements);
    if(![entitlements isKindOfClass:NSDictionary.class])return NO;
    id sandbox=entitlements[@"com.apple.security.app-sandbox"];
    if(!sandbox || CFGetTypeID((__bridge CFTypeRef)sandbox)!=CFBooleanGetTypeID() || ![sandbox boolValue])return NO;
    NSSet *allowed=[NSSet setWithArray:@[@"com.apple.security.app-sandbox",@"com.apple.application-identifier",@"com.apple.developer.team-identifier"]];
    for(NSString *key in entitlements)if(![allowed containsObject:key])return NO;
    return YES;
}
static BOOL PDFCanonical(NSURL *url) {
    if(!url.isFileURL)return NO;
    NSString *path=url.path;
    if(!path.isAbsolutePath || [path.pathComponents containsObject:@".."] || [path.pathComponents containsObject:@"."])return NO;
    // Foundation deliberately aliases /private/var to /var when standardizing.
    // POSIX realpath retains the actual filesystem identity for this comparison.
    char *resolved=realpath(path.fileSystemRepresentation,NULL);if(!resolved)return NO;
    BOOL same=[path isEqual:[NSString stringWithUTF8String:resolved]];free(resolved);return same;
}
@interface ImperiumPDFTextPackage ()
@property(nonatomic,readwrite,copy) NSString *serviceIdentifier;
@property(nonatomic,readwrite,copy) NSString *serviceRequirement;
@end
@implementation ImperiumPDFTextPackage
- (ImperiumPDFTextClient *)makeClient {
    if(!self.serviceIdentifier || !self.serviceRequirement)return nil;
    return [[ImperiumPDFTextClient alloc] initWithService:self.serviceIdentifier requirement:self.serviceRequirement];
}
+ (instancetype)verifyOwnerBundle:(NSURL *)ownerBundle identifier:(NSString *)identifier
    team:(NSString *)team helperCDHash:(NSString *)helperCDHash workerCDHash:(NSString *)workerCDHash {
    if(!PDFCanonical(ownerBundle) || !PDFMatch(identifier,@"\\A[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+\\z") || identifier.length>128 ||
        !PDFMatch(team,@"\\A[A-Z0-9]{10}\\z") || !PDFMatch(helperCDHash,@"\\A[a-f0-9]{40}\\z") ||
        !PDFMatch(workerCDHash,@"\\A[a-f0-9]{40}\\z") ||
        [helperCDHash isEqual:[@"" stringByPaddingToLength:40 withString:@"0" startingAtIndex:0]] ||
        [workerCDHash isEqual:[@"" stringByPaddingToLength:40 withString:@"0" startingAtIndex:0]])return nil;
    NSString *service=[identifier stringByAppendingString:@".pdf-text"];
    NSURL *bundle=[ownerBundle URLByAppendingPathComponent:[@"Contents/XPCServices/" stringByAppendingString:[service stringByAppendingString:@".xpc"]]];
    NSURL *worker=[bundle URLByAppendingPathComponent:@"Contents/Helpers/PDFTextWorker"];
    if(!PDFCanonical(bundle) || !PDFCanonical(worker))return nil;
    // All code belongs to the same explicit publisher. Hashes are reviewed
    // distribution inputs, never inferred from a discovered local executable.
    NSString *ownerRule=PDFPublisher(identifier,team);
    NSString *helperRule=[PDFPublisher(service,team) stringByAppendingFormat:@" and cdhash H\"%@\" and entitlement[\"com.apple.security.app-sandbox\"] exists",helperCDHash];
    NSString *workerRule=[PDFPublisher([service stringByAppendingString:@".worker"],team) stringByAppendingFormat:@" and cdhash H\"%@\"",workerCDHash];
    if(!PDFStatic(ownerBundle,ownerRule,nil,NO,YES) || !PDFStatic(bundle,helperRule,helperCDHash,NO,NO) ||
        !PDFStatic(worker,workerRule,workerCDHash,YES,NO))return nil;
    NSDictionary *info=[NSDictionary dictionaryWithContentsOfURL:[bundle URLByAppendingPathComponent:@"Contents/Info.plist"]];
    if(![info[@"CFBundleIdentifier"] isEqual:service] || ![info[@"ImperiumClientRequirement"] isEqual:ownerRule] ||
        ![info[@"ImperiumWorkerRequirement"] isEqual:workerRule])return nil;
    for(NSString *name in @[@"INCOMPLETE.txt",@"SEAL-INCOMPLETE.txt"])
        if([NSFileManager.defaultManager fileExistsAtPath:[bundle URLByAppendingPathComponent:[@"Contents/Resources/" stringByAppendingString:name]].path])return nil;
    ImperiumPDFTextPackage *package=[self new];package.serviceIdentifier=service;package.serviceRequirement=helperRule;return package;
}
@end
