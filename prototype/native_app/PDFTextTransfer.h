#import <Foundation/Foundation.h>
@class ImperiumPDFTextClient, ImperiumPDFTextPackage;

// All parameters come from a native approval, never directly from the renderer.
// A nil digest asks whether the approved source tuple is still current.
// The callback must be thread-safe, synchronous and nonblocking.
typedef BOOL (^ImperiumPDFTransferCurrent)(NSDictionary *approval, NSString *digest);

// Sends the two distinct bootstrap mailbox roles without taking ownership.
BOOL ImperiumPDFSendBootstrapChannels(int mailbox, int storage, int pdf);
// Offers and consumes one scoped socket pair off the UI thread. The mailbox
// remains borrowed. If requested, offered reports a successful descriptor send,
// not a parsed result. Canceled or timed-out work cannot reuse the pair.
BOOL ImperiumPDFRunTransfer(int mailbox, NSDictionary *approval, ImperiumPDFTransferCurrent current,
                            ImperiumPDFTextClient *client, NSTimeInterval seconds, BOOL *offered);
// Requires a verified package before offering a stream. The mailbox remains borrowed.
BOOL ImperiumPDFRunReviewedTransfer(int mailbox, NSDictionary *approval, ImperiumPDFTransferCurrent current,
                                    ImperiumPDFTextPackage *package, NSTimeInterval seconds);
