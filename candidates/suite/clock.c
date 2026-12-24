// clock SECONDS [CPU [MB]]: every 2 s (once, if SECONDS is 0) on one pinned core: time of a loop of dependent additions (clock) and of a random walk through MB (256) of memory
#define _GNU_SOURCE
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
int main(int c, char **v) {
  int cpu = c > 2 ? atoi(v[2]) : 15; cpu_set_t s; CPU_ZERO(&s); CPU_SET(cpu, &s); sched_setaffinity(0, sizeof s, &s);
  size_t n = (size_t)(c > 3 ? atoi(v[3]) : 256) << 20 >> 6; uint32_t (*a)[16] = malloc(n * 64); uint32_t *p = malloc(n * 4); for (size_t i = 0; i < n; i++) p[i] = i;
  for (size_t i = n - 1; i; i--) { size_t j = (((uint64_t)rand() << 31) ^ rand()) % (i + 1); uint32_t t = p[i]; p[i] = p[j]; p[j] = t; }
  for (size_t i = 0; i < n; i++) a[p[i]][0] = p[(i + 1) % n];
  double end = now() + atof(v[1]);
  do {
    double t = now(); uint64_t x = 1; for (long i = 0; i < 200000000; i++) __asm__ volatile("add %0, %0, #1" : "+r"(x)); double w1 = now() - t;
    t = now(); uint32_t k = 0; for (int i = 0; i < 1000000; i++) k = a[k][0]; __asm__ volatile("" : : "r"(k)); double w2 = now() - t;
    time_t u = time(0); char b[16]; strftime(b, 16, "%T", localtime(&u)); printf("%s add %.2f GHz, memory %.0f ns\n", b, 0.2 / w1, w2 * 1000); fflush(stdout); if (now() < end) usleep(1500000);
  } while (now() < end);
}
