// Diagnostic only. Sample the original main thread, with no PMU or ptrace.
#define _GNU_SOURCE
#include <errno.h>
#include <link.h>
#include <limits.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

static uintptr_t bias;
static timer_t timer;
static uint32_t seed;
static volatile sig_atomic_t pcs[65536], used;

static int image(struct dl_phdr_info *info, size_t size, void *arg) {
    (void)size;
    (void)arg;
    if (*info->dlpi_name) return 0;
    bias = info->dlpi_addr;
    return 1;
}

static void arm(void) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    struct itimerspec next = {.it_value = {.tv_nsec = 15000 + (seed & 32767)}};
    if (timer_settime(timer, 0, &next, NULL)) _exit(191);
}

static void sample(int sig, siginfo_t *si, void *arg) {
    int saved = errno;
    if (sig != SIGPROF || si->si_code != SI_TIMER || used >= 65536) _exit(192);
    uintptr_t pc = ((ucontext_t *)arg)->uc_mcontext.pc - bias;
    pcs[used++] = pc <= INT_MAX ? (int)pc : -1;
    arm();
    errno = saved;
}

__attribute__((constructor)) static void start(void) {
    if (!dl_iterate_phdr(image, NULL)) _exit(193);
    struct sigaction action = {.sa_sigaction = sample, .sa_flags = SA_SIGINFO | SA_RESTART};
    struct sigevent event = {.sigev_notify = SIGEV_THREAD_ID, .sigev_signo = SIGPROF,
                             ._sigev_un._tid = gettid()};
    seed = (uint32_t)gettid();
    if (sigemptyset(&action.sa_mask) || sigaction(SIGPROF, &action, NULL) ||
        timer_create(CLOCK_MONOTONIC, &event, &timer)) _exit(194);
    arm();
}

__attribute__((destructor)) static void finish(void) {
    sigset_t set;
    if (sigemptyset(&set) || sigaddset(&set, SIGPROF) ||
        sigprocmask(SIG_BLOCK, &set, NULL) || timer_delete(timer)) _exit(195);
    fprintf(stderr, "PC157 %lx %d", (unsigned long)bias, used);
    for (int i = 0; i < used; ++i) fprintf(stderr, " %x", (unsigned)pcs[i]);
    fputc('\n', stderr);
}
