// preloaded: writes /proc/self/smaps to $SMAPS_OUT when a rustc process ends
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <unistd.h>
static void dump(void){static int done;if(done++)return;const char*o=getenv("SMAPS_OUT");if(!o)return;int i=open("/proc/self/smaps",O_RDONLY),f=open(o,O_WRONLY|O_CREAT|O_TRUNC,0644);static char b[65536];long n;while((n=read(i,b,65536))>0)if(write(f,b,n)<0)break;close(f);close(i);}
void _exit(int c){dump();syscall(SYS_exit_group,c);for(;;);}
void _Exit(int c){_exit(c);}
__attribute__((destructor)) static void fin(void){dump();}
