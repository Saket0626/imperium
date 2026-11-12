#import "PDFTextCore.h"
#import <PDFKit/PDFKit.h>
#import <CommonCrypto/CommonDigest.h>
NSData *ImperiumPDFText(NSData *data) {
    @try {
        if (![data isKindOfClass:NSData.class] || data.length < 5 || data.length > 1048576 || memcmp(data.bytes,"%PDF-",5)) return nil;
        PDFDocument *document = [[PDFDocument alloc] initWithData:data];
        if (!document || document.isEncrypted || document.isLocked || !document.allowsCopying ||
            document.pageCount < 1 || document.pageCount > 20) return nil;
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256(data.bytes,(CC_LONG)data.length,digest);
        NSMutableString *hash = [NSMutableString string];
        for (NSUInteger i=0; i<sizeof(digest); ++i) [hash appendFormat:@"%02x",digest[i]];
        NSMutableArray *pages = [NSMutableArray array];
        NSUInteger total = 0; BOOL gaps = NO;
        for (NSUInteger i=0; i<document.pageCount; ++i) {
            PDFPage *page = [document pageAtIndex:i]; if (!page) return nil;
            NSString *text = page.string ?: @"";
            NSUInteger size = [text lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
            if (size > 16384 || total+size > 32768) return nil;
            total += size;
            BOOL empty = [text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet].length == 0;
            gaps |= empty;
            [pages addObject:@{@"page":@(i+1),@"text":text,@"native_text_present":empty ? @NO : @YES}];
        }
        NSDictionary *value = @{@"profile":@"canvas-pdf-native-text-candidate-v1",@"content_sha256":hash,
            @"mode":@"PDFKit native text; no OCR",@"page_count":@(document.pageCount),@"pages":pages,
            @"has_text_gaps":gaps ? @YES : @NO,@"reading_order_verified":@NO,@"recipient_verified":@NO};
        NSData *result = [NSJSONSerialization dataWithJSONObject:value options:NSJSONWritingSortedKeys error:nil];
        return result.length <= 262144 ? result : nil;
    } @catch (NSException *exception) { return nil; }
}
