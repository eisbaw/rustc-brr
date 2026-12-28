// Emulates a rustc that stops using huge pages when the kernel runs out of free blocks of 2 MB: a thread looks every THP_MS milliseconds. LD_PRELOAD, only acts in rustc.
// THP_MIN: stop below so many free blocks. THP_LOG: a file for when that was.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
static long least = 64, ms = 10;
static long blocks(int f) {
    char b[8192]; ssize_t n = pread(f, b, sizeof b - 1, 0); if (n <= 0) return -1; b[n] = 0; long sum = 0; char *save, *line = strtok_r(b, "\n", &save);
    for (; line; line = strtok_r(NULL, "\n", &save)) { char *p = strstr(line, "Normal"), *q; if (!p) continue; p += 6;  // the kernel keeps the other zones back
        for (int i = 0;; i++) { long v = strtol(p, &q, 10); if (q == p) break; p = q; if (i >= 9) sum += v << (i - 9); } }
    return sum;
}
static void *watch(void *x) {
    (void)x; int f = open("/proc/buddyinfo", O_RDONLY | O_CLOEXEC); if (f < 0) return NULL; long first = blocks(f), now; struct timespec t = {ms / 1000, ms % 1000 * 1000000}; int turns = 0;
    while ((now = blocks(f)) >= least) { nanosleep(&t, NULL); turns++; }
    prctl(PR_SET_THP_DISABLE, 1, 0, 0, 0); close(f); const char *l = getenv("THP_LOG"); FILE *o = l ? fopen(l, "a") : NULL;
    if (o) { struct rusage u; getrusage(RUSAGE_SELF, &u); fprintf(o, "%d: %ld blocks at the start, stopped after %d looks at %ld MB\n", getpid(), first, turns, u.ru_maxrss / 1024); fclose(o); }
    return NULL;
}
__attribute__((constructor)) static void start(void) {
    if (strcmp(program_invocation_short_name, "rustc") || !getenv("MALLOC_CONF") || !*getenv("MALLOC_CONF")) return;
    char *v; if ((v = getenv("THP_MIN"))) least = atol(v); if ((v = getenv("THP_MS"))) ms = atol(v);
    pthread_attr_t a; pthread_t t; sigset_t all, old; sigfillset(&all); pthread_sigmask(SIG_SETMASK, &all, &old); pthread_attr_init(&a); pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED); pthread_attr_setstacksize(&a, 65536); pthread_create(&t, &a, watch, NULL); pthread_sigmask(SIG_SETMASK, &old, NULL);
}
