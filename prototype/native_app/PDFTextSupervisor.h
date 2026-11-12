#import <Foundation/Foundation.h>
typedef NS_ENUM(NSInteger, PDFSupervisionReason) {
    PDFSupervisionOK,PDFSupervisionInvalid,PDFSupervisionWorker,PDFSupervisionSpawn,
    PDFSupervisionTimeout,PDFSupervisionMemory,PDFSupervisionMeasurement,PDFSupervisionCancelled,
    PDFSupervisionOutput,PDFSupervisionExit,PDFSupervisionOwnership
};
typedef struct { double seconds; uint64_t footprint; } PDFSupervisionLimits;
// Limits and executable identity are trusted owner policy, never PDF/XPC request fields.
NSData *ImperiumSupervisePDF(NSData *content,NSURL *worker,NSString *requirement,
    PDFSupervisionLimits limits,BOOL (^cancelled)(void),PDFSupervisionReason *reason,uint64_t *peak);

// The broader reviewed owner supplies these read-only observations. The narrow
// service cannot query another process's footprint in App Sandbox on this host.
NSData *ImperiumSupervisePDFWithMeter(NSData *content,NSURL *worker,NSString *requirement,
    PDFSupervisionLimits limits,BOOL (^cancelled)(void),BOOL (^meter)(pid_t,uint64_t *),
    PDFSupervisionReason *reason,uint64_t *peak);
