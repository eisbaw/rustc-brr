// recycle.c MB THREADS: kernel time of whole processes that touch MB of memory: new anonymous memory, or a memfd that an earlier process has filled
#define _GNU_SOURCE
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static size_t N; static int T,mode; static char*m;
static void*work(void*a){long i=(long)a;size_t n=N/T;char*p=m+i*n;
 for(size_t o=0;o<n;o+=32<<20){size_t k=n-o<32<<20?n-o:32<<20; if(mode==2)madvise(p+o,k,22); if(mode==3)madvise(p+o,k,23); if(mode==6)for(size_t q=0;q<k;q+=2<<20)p[o+q]=1; if((mode==4||mode==6)&&madvise(p+o,k,25)&&!i&&!o)perror("collapse"); for(size_t q=0;q<k;q+=4096)p[o+q]=1;}return 0;}
static void run(const char*name,int fd,int md){mode=md;struct timespec a,b;clock_gettime(CLOCK_MONOTONIC,&a);pid_t p=fork();
 if(!p){char*z=mmap(0,N+(2<<20),0,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);z=(char*)(((size_t)z+(2<<20)-1)&~(size_t)((2<<20)-1));m=mmap(z,N,3,MAP_FIXED|(fd<0?MAP_PRIVATE|MAP_ANONYMOUS:MAP_SHARED),fd,0);if(mode==5)madvise(m,N,MADV_HUGEPAGE);pthread_t t[64];for(long i=0;i<T;i++)pthread_create(t+i,0,work,(void*)i);for(int i=0;i<T;i++)pthread_join(t[i],0);_exit(0);}
 struct rusage u;wait4(p,0,0,&u);clock_gettime(CLOCK_MONOTONIC,&b);double P=N/4096.0;
 printf("%2d threads %-44s wall %.3f s, kernel %5.0f ns, user %4.0f ns a page, %ld faults\n",T,name,b.tv_sec-a.tv_sec+(b.tv_nsec-a.tv_nsec)/1e9,(u.ru_stime.tv_sec+u.ru_stime.tv_usec/1e6)/P*1e9,(u.ru_utime.tv_sec+u.ru_utime.tv_usec/1e6)/P*1e9,u.ru_minflt);fflush(stdout);}
int main(int c,char**v){N=(size_t)atol(v[1])<<20;for(int k=2;k<c;k++){T=atoi(v[k]);int fd=memfd_create("r",0);if(ftruncate(fd,N))return 1;
 run("new anonymous memory",-1,0);run("new anonymous memory, 2 MB pages",-1,5);run("memfd, first use",fd,0);run("memfd, used before, page by page",fd,0);run("memfd, turned into 2 MB pages",fd,4);run("memfd in 2 MB pages, used before",fd,0);run("memfd in 2 MB pages, again",fd,0);
 int g=memfd_create("h",0);if(ftruncate(g,N))return 1;run("new memfd, one page in each 2 MB, then turned",g,6);run("the same, used before",g,0);close(g);close(fd);}}
