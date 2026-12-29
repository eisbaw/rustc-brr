// LD_PRELOAD: at its end, each program writes its name and what it cost to PROGS_LOG. What the kernel does after that (taking the memory back) is missing: it is in the sum of the parent only
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
static int done;
static void note(void){if(__sync_lock_test_and_set(&done,1))return;const char*f=getenv("PROGS_LOG");if(!f)return;struct rusage u;getrusage(RUSAGE_SELF,&u);char l[300];
 int m=snprintf(l,300,"%s %d %.4f %.4f %ld %ld %ld %ld\n",program_invocation_short_name,(int)getpid(),u.ru_utime.tv_sec+u.ru_utime.tv_usec/1e6,u.ru_stime.tv_sec+u.ru_stime.tv_usec/1e6,u.ru_minflt,u.ru_nvcsw,u.ru_oublock,u.ru_maxrss);int o=open(f,O_WRONLY|O_APPEND|O_CREAT|O_CLOEXEC,0644);if(o>=0){if(write(o,l,m)<0){}close(o);}}
__attribute__((destructor)) static void end(void){note();}
void _exit(int c){note();syscall(SYS_exit_group,c);__builtin_unreachable();}
void _Exit(int c){_exit(c);}
