#import "PDFTextCore.h"
#import "PDFTextWorkerIdentity.h"
#import <sys/resource.h>
#import <unistd.h>
int main(int argc,const char *argv[]) { @autoreleasepool {
    if(argc!=1 || !PDFWorkerSelf())return 1;
    if(!PDFWorkerProcessLimits())return 1;
    NSMutableData *packet=[NSMutableData data];unsigned char buffer[4096];
    for(;;){ssize_t count=read(0,buffer,sizeof(buffer));if(count<0)return 1;if(!count)break;
        if(packet.length+(NSUInteger)count>1048580)return 1;[packet appendBytes:buffer length:(NSUInteger)count];}
    if(packet.length<9)return 1;const unsigned char *header=packet.bytes;
    uint32_t length=((uint32_t)header[0]<<24)|((uint32_t)header[1]<<16)|((uint32_t)header[2]<<8)|header[3];
    if(length>1048576 || length+4!=packet.length)return 1;
    NSData *result=ImperiumPDFText([packet subdataWithRange:NSMakeRange(4,length)]);if(!result)return 1;
    uint32_t size=(uint32_t)result.length;unsigned char prefix[]={(unsigned char)(size>>24),(unsigned char)(size>>16),(unsigned char)(size>>8),(unsigned char)size};
    NSMutableData *output=[NSMutableData dataWithBytes:prefix length:4];[output appendData:result];
    NSUInteger sent=0;const unsigned char *bytes=output.bytes;
    while(sent<output.length){ssize_t count=write(1,bytes+sent,output.length-sent);if(count<=0)return 1;sent+=(NSUInteger)count;}
    return 0;
}}
