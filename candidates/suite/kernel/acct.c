// stands for rustc: runs the real one and writes what it cost. ACCT_LOG, ACCT_RUSTC
#define _GNU_SOURCE
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char**environ;
int main(int c,char**v){const char*r=getenv("ACCT_RUSTC"),*n="-",*k="-";for(int i=1;i<c-1;i++){if(!strcmp(v[i],"--crate-name"))n=v[i+1];if(!strcmp(v[i],"--crate-type"))k=v[i+1];}
 v[0]=(char*)r;struct timespec a,b;clock_gettime(CLOCK_MONOTONIC,&a);pid_t p;if(posix_spawn(&p,r,0,0,v,environ)){perror("acct");return 127;}int s;struct rusage u;while(wait4(p,&s,0,&u)<0);clock_gettime(CLOCK_MONOTONIC,&b);
 char l[600];int m=snprintf(l,600,"%s %s %.3f %.3f %.3f %ld %ld %ld %ld %ld %ld %ld\n",n,k,b.tv_sec-a.tv_sec+(b.tv_nsec-a.tv_nsec)/1e9,u.ru_utime.tv_sec+u.ru_utime.tv_usec/1e6,u.ru_stime.tv_sec+u.ru_stime.tv_usec/1e6,u.ru_minflt,u.ru_majflt,u.ru_nvcsw,u.ru_nivcsw,u.ru_inblock,u.ru_oublock,u.ru_maxrss);
 int f=open(getenv("ACCT_LOG"),O_WRONLY|O_APPEND|O_CREAT,0644);if(write(f,l,m)<0)return 126;close(f);if(WIFSIGNALED(s)){signal(WTERMSIG(s),SIG_DFL);raise(WTERMSIG(s));}return WEXITSTATUS(s);}
