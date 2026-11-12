#import <Foundation/Foundation.h>
#import <Security/Security.h>
#import <sys/resource.h>
static inline BOOL PDFWorkerProcessLimits(void) {
    struct rlimit cpu={3,3},disk={0,0},core={0,0};
    return !setrlimit(RLIMIT_CPU,&cpu) && !setrlimit(RLIMIT_FSIZE,&disk) && !setrlimit(RLIMIT_CORE,&core);
}

static inline BOOL PDFWorkerEntitlements(NSDictionary *entitlements) {
    if (![entitlements isKindOfClass:NSDictionary.class]) return NO;
    for (NSString *key in @[@"com.apple.security.app-sandbox",@"com.apple.security.inherit"]) {
        id value=entitlements[key];
        if (!value || CFGetTypeID((__bridge CFTypeRef)value)!=CFBooleanGetTypeID() || ![value boolValue])return NO;
    }
    NSSet *allowed=[NSSet setWithArray:@[@"com.apple.security.app-sandbox",@"com.apple.security.inherit",@"com.apple.application-identifier",@"com.apple.developer.team-identifier"]];
    for(NSString *key in entitlements)if(![allowed containsObject:key])return NO;
    return YES;
}
static inline BOOL PDFWorkerSelf(void) {
    SecCodeRef code=NULL;CFDictionaryRef info=NULL;
    BOOL ok=SecCodeCopySelf(kSecCSDefaultFlags,&code)==errSecSuccess &&
        SecCodeCheckValidity(code,kSecCSStrictValidate,NULL)==errSecSuccess &&
        SecCodeCopySigningInformation(code,kSecCSSigningInformation,&info)==errSecSuccess;
    NSDictionary *details=CFBridgingRelease(info);if(code)CFRelease(code);
    return ok && PDFWorkerEntitlements(details[(__bridge NSString *)kSecCodeInfoEntitlementsDict]);
}
static inline BOOL PDFWorkerAtURL(NSURL *url,NSString *rule) {
    if(!url.isFileURL || ![rule isKindOfClass:NSString.class] || !rule.length || rule.length>1024)return NO;
    SecStaticCodeRef code=NULL;SecRequirementRef requirement=NULL;CFDictionaryRef info=NULL;
    BOOL ok=SecRequirementCreateWithString((__bridge CFStringRef)rule,kSecCSDefaultFlags,&requirement)==errSecSuccess &&
        SecStaticCodeCreateWithPath((__bridge CFURLRef)url,kSecCSDefaultFlags,&code)==errSecSuccess &&
        SecStaticCodeCheckValidity(code,kSecCSStrictValidate,requirement)==errSecSuccess &&
        SecCodeCopySigningInformation(code,kSecCSSigningInformation,&info)==errSecSuccess;
    NSDictionary *details=CFBridgingRelease(info);
    if(code)CFRelease(code);if(requirement)CFRelease(requirement);
    return ok && PDFWorkerEntitlements(details[(__bridge NSString *)kSecCodeInfoEntitlementsDict]);
}
