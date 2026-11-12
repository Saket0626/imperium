#import "PDFTextSupervisor.h"
#import "PDFTextWorkerIdentity.h"
#import <spawn.h>
#import <fcntl.h>
#import <signal.h>
#import <sys/resource.h>
#import <sys/select.h>
#import <sys/wait.h>
#import <libproc.h>
#import <unistd.h>
#import <mach/mach_time.h>
#import <math.h>
static double PDFNow(void) { static mach_timebase_info_data_t timebase;static dispatch_once_t once;
    dispatch_once(&once,^{mach_timebase_info(&timebase);});return mach_absolute_time()*(double)timebase.numer/timebase.denom/1e9; }
static void PDFClose(int *fd) { if(*fd>=0){close(*fd);*fd=-1;} }
static NSData *PDFExited(int descriptor,int status,NSUInteger sent,NSUInteger expected,NSMutableData *received,BOOL eof,PDFSupervisionReason *failure) {
if(!eof){ // Drain any buffered final bytes, bounded below.
                    unsigned char buffer[4096];for(;;){ssize_t count=read(descriptor,buffer,sizeof(buffer));if(count>0){[received appendBytes:buffer length:(NSUInteger)count];if(received.length>262148)break;}else{eof=count==0;break;}}}
                if(WIFEXITED(status) && WEXITSTATUS(status)==0 && sent==expected && eof && received.length>=4 && received.length<=262148){
                    const unsigned char *header=received.bytes;uint32_t declared=((uint32_t)header[0]<<24)|((uint32_t)header[1]<<16)|((uint32_t)header[2]<<8)|header[3];
                    if(declared && declared<=262144 && declared+4==received.length){*failure=PDFSupervisionOK;return [received subdataWithRange:NSMakeRange(4,declared)];}}
    *failure=PDFSupervisionExit;return nil;
}
NSData *ImperiumSupervisePDFWithMeter(NSData *content,NSURL *worker,NSString *requirement,
    PDFSupervisionLimits limits,BOOL (^cancelled)(void),BOOL (^meter)(pid_t,uint64_t *),PDFSupervisionReason *reason,uint64_t *peak) {
    PDFSupervisionReason failure=PDFSupervisionInvalid;NSData *result=nil;uint64_t high=0;double deadline=0;
    int input[2]={-1,-1},output[2]={-1,-1};pid_t pid=-1;BOOL owned=NO;
    if(![content isKindOfClass:NSData.class] || content.length<5 || content.length>1048576 || memcmp(content.bytes,"%PDF-",5) || !cancelled || !meter ||
       !isfinite(limits.seconds) || limits.seconds<=0 || limits.seconds>5 || limits.footprint<1048576 || limits.footprint>1073741824)goto done;
    if(cancelled()){failure=PDFSupervisionCancelled;goto done;}
    if(!PDFWorkerAtURL(worker,requirement)){failure=PDFSupervisionWorker;goto done;}
    {struct sigaction disposition;if(sigaction(SIGCHLD,NULL,&disposition) || disposition.sa_handler!=SIG_DFL || (disposition.sa_flags&SA_NOCLDWAIT)){
        failure=PDFSupervisionOwnership;goto done;}}
    if(pipe(input) || pipe(output)){failure=PDFSupervisionSpawn;goto done;}
    {
        posix_spawn_file_actions_t actions;posix_spawnattr_t attributes;
        if(posix_spawn_file_actions_init(&actions)){failure=PDFSupervisionSpawn;goto done;}
        if(posix_spawnattr_init(&attributes)){posix_spawn_file_actions_destroy(&actions);failure=PDFSupervisionSpawn;goto done;}
        int error=posix_spawn_file_actions_adddup2(&actions,input[0],0);
        error=error ?: posix_spawn_file_actions_adddup2(&actions,output[1],1);
        error=error ?: posix_spawn_file_actions_addopen(&actions,2,"/dev/null",O_WRONLY,0);
        error=error ?: posix_spawnattr_setflags(&attributes,POSIX_SPAWN_CLOEXEC_DEFAULT|POSIX_SPAWN_SETPGROUP);
        error=error ?: posix_spawnattr_setpgroup(&attributes,0);
        const char *path=worker.fileSystemRepresentation;char *argv[]={(char *)path,NULL};char *environment[]={NULL};
        deadline=PDFNow()+limits.seconds;
        if(!error && !cancelled())error=posix_spawn(&pid,path,&actions,&attributes,argv,environment);else error=error ?: ECANCELED;
        posix_spawn_file_actions_destroy(&actions);posix_spawnattr_destroy(&attributes);
        if(error){failure=error==ECANCELED?PDFSupervisionCancelled:PDFSupervisionSpawn;goto done;}
        owned=YES;PDFClose(&input[0]);PDFClose(&output[1]);
        if(input[1]>=FD_SETSIZE || output[0]>=FD_SETSIZE){failure=PDFSupervisionSpawn;goto done;}
        if(fcntl(input[1],F_SETFL,O_NONBLOCK) || fcntl(output[0],F_SETFL,O_NONBLOCK)){failure=PDFSupervisionSpawn;goto done;}
        int noSignal=1;if(fcntl(input[1],F_SETNOSIGPIPE,noSignal)){failure=PDFSupervisionSpawn;goto done;}
        uint32_t size=(uint32_t)content.length;unsigned char prefix[]={(unsigned char)(size>>24),(unsigned char)(size>>16),(unsigned char)(size>>8),(unsigned char)size};
        NSMutableData *packet=[NSMutableData dataWithBytes:prefix length:4];[packet appendData:content];
        NSMutableData *received=[NSMutableData data];NSUInteger sent=0;BOOL eof=NO;int status=0;unsigned missing=0;
        for(;;){
            if(cancelled()){failure=PDFSupervisionCancelled;break;}
            if(PDFNow()>=deadline){failure=PDFSupervisionTimeout;break;}
            pid_t observed=waitpid(pid,&status,WNOHANG);
            if(observed==pid){owned=NO;result=PDFExited(output[0],status,sent,packet.length,received,eof,&failure);break;}
            if(observed<0){if(errno==EINTR)continue;owned=NO;failure=PDFSupervisionOwnership;break;}
            uint64_t footprint=0;
            if(!meter(pid,&footprint)){
                // A child can exit while the owner is taking its observation.
                // Recheck owned exit before treating an unavailable metric as failure.
                pid_t ended=waitpid(pid,&status,WNOHANG);
                if(ended==pid){owned=NO;result=PDFExited(output[0],status,sent,packet.length,received,eof,&failure);break;}
                if(ended<0 && errno==EINTR)continue;
                if(ended<0){owned=NO;failure=PDFSupervisionOwnership;break;}
                if(++missing<3){struct timeval grace={0,10000};select(0,NULL,NULL,NULL,&grace);continue;}
                failure=PDFSupervisionMeasurement;break;
            }
            missing=0;high=MAX(high,footprint);
            if(high>limits.footprint){failure=PDFSupervisionMemory;break;}
            fd_set reads,writes;FD_ZERO(&reads);FD_ZERO(&writes);int maximum=-1;
            if(!eof){FD_SET(output[0],&reads);maximum=output[0];}
            if(input[1]>=0){FD_SET(input[1],&writes);maximum=MAX(maximum,input[1]);}
            struct timeval timeout={0,10000};int ready=select(maximum+1,&reads,&writes,NULL,&timeout);
            if(ready<0){if(errno==EINTR)continue;failure=PDFSupervisionOutput;break;}
            if(cancelled()){failure=PDFSupervisionCancelled;break;}
            if(PDFNow()>=deadline){failure=PDFSupervisionTimeout;break;}
            if(input[1]>=0 && FD_ISSET(input[1],&writes)){
                ssize_t count=write(input[1],(const unsigned char *)packet.bytes+sent,packet.length-sent);
                if(count>0){sent+=(NSUInteger)count;if(sent==packet.length)PDFClose(&input[1]);}
                else if(count<0 && errno!=EINTR && errno!=EAGAIN){failure=PDFSupervisionOutput;break;}}
            if(!eof && FD_ISSET(output[0],&reads)){
                unsigned char buffer[4096];ssize_t count=read(output[0],buffer,sizeof(buffer));
                if(count>0){[received appendBytes:buffer length:(NSUInteger)count];
                    if(received.length>262148){failure=PDFSupervisionOutput;break;}
                    if(received.length>=4){const unsigned char *h=received.bytes;uint32_t declared=((uint32_t)h[0]<<24)|((uint32_t)h[1]<<16)|((uint32_t)h[2]<<8)|h[3];if(!declared || declared>262144){failure=PDFSupervisionOutput;break;}}}
                else if(!count)eof=YES;else if(errno!=EINTR && errno!=EAGAIN){failure=PDFSupervisionOutput;break;}}
        }
    }
done:
    PDFClose(&input[0]);PDFClose(&input[1]);PDFClose(&output[0]);PDFClose(&output[1]);
    if(owned){ // This function is the sole waiter. Never signal a reaped/reused PID.
        kill(-pid,SIGKILL);kill(pid,SIGKILL);
        while(waitpid(pid,NULL,0)<0 && errno==EINTR){}
    }
    if(result && cancelled()){result=nil;failure=PDFSupervisionCancelled;}
    if(result && PDFNow()>=deadline){result=nil;failure=PDFSupervisionTimeout;}
    if(reason)*reason=failure;if(peak)*peak=high;return result;
}

NSData *ImperiumSupervisePDF(NSData *content,NSURL *worker,NSString *requirement,
    PDFSupervisionLimits limits,BOOL (^cancelled)(void),PDFSupervisionReason *reason,uint64_t *peak) {
    return ImperiumSupervisePDFWithMeter(content,worker,requirement,limits,cancelled,^BOOL(pid_t child,uint64_t *bytes){
        struct rusage_info_v4 usage={0};if(proc_pid_rusage(child,RUSAGE_INFO_V4,(rusage_info_t *)&usage))return NO;
        *bytes=usage.ri_phys_footprint;return YES;
    },reason,peak);
}
