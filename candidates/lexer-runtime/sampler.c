// Diagnostic only. Static executables have no dynamic loader for the existing
// sampling library. Sample only our own just-exec'd child on Linux AArch64.
#define _GNU_SOURCE
#include <asm/ptrace.h>
#include <elf.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ptrace.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static int observe(const char *exe, const char *input, unsigned *seed) {
    pid_t pid = fork();
    if (pid < 0)
        return 1;
    if (!pid) {
        cpu_set_t set;
        CPU_ZERO(&set);
        CPU_SET(6, &set);
        if (sched_setaffinity(0, sizeof(set), &set) || ptrace(PTRACE_TRACEME, 0, 0, 0))
            _exit(191);
        execl(exe, exe, input, (char *)0);
        _exit(192);
    }
    int status;
    if (waitpid(pid, &status, 0) != pid || !WIFSTOPPED(status) || WSTOPSIG(status) != SIGTRAP ||
        ptrace(PTRACE_SETOPTIONS, pid, 0, PTRACE_O_EXITKILL))
        return 2;
    for (;;) {
        if (ptrace(PTRACE_CONT, pid, 0, 0))
            return 3;
        struct timespec delay = {.tv_nsec = 15000 + rand_r(seed) % 50000};
        if (nanosleep(&delay, NULL))
            return 4;
        pid_t state = waitpid(pid, &status, WNOHANG);
        if (state < 0)
            return 5;
        if (!state) {
            if (kill(pid, SIGSTOP) || waitpid(pid, &status, 0) != pid)
                return 5;
        }
        if (WIFEXITED(status))
            return WEXITSTATUS(status);
        if (!WIFSTOPPED(status) || WSTOPSIG(status) != SIGSTOP)
            return 6;
        struct user_pt_regs regs;
        struct iovec vec = {&regs, sizeof(regs)};
        if (ptrace(PTRACE_GETREGSET, pid, NT_PRSTATUS, &vec) || vec.iov_len != sizeof(regs))
            return 7;
        fprintf(stderr, "%llx ", (unsigned long long)regs.pc);
    }
}

int main(int argc, char **argv) {
    if (argc != 3)
        return 8;
    unsigned seed = 188;
    for (int i = 0; i < 100; i++) {
        int code = observe(argv[1], argv[2], &seed);
        if (code)
            return code;
        fputc('\n', stderr);
    }
}
