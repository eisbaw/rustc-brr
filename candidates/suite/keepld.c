/* Stands in for mold, to see how fast a build would be if linking took no time: links a program once, keeps it next to the output, and from then on only puts that one in place.
   The program is then the old one. At its end are all marks that bench.py looks for. Build: cc -O2 -DREAL='"/path/to/mold"' keepld.c -o ld.mold */
#include <fcntl.h>
#include <libgen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int n, char **a) {
  char *out = 0, kept[8192], dir[4096]; int shared = 0;
  for (int i = 1; i < n; i++) { if (!strcmp(a[i], "-o") && i + 1 < n) out = a[++i]; else if (!strcmp(a[i], "-shared")) shared = 1; }
  if (!out || shared || strlen(out) > 4000) { a[0] = REAL; execv(REAL, a); return 127; }
  strcpy(dir, out); char *slash = strrchr(dir, '/'), *name = slash ? slash + 1 : dir; if (slash) *slash = 0;
  snprintf(kept, sizeof kept, "%s/.kept-%s", slash ? dir : ".", name);
  if (!access(kept, F_OK)) { unlink(out); return link(kept, out) ? 1 : 0; }
  pid_t p = fork(); if (!p) { a[0] = REAL; execv(REAL, a); _exit(127); }
  int s; waitpid(p, &s, 0); if (!WIFEXITED(s) || WEXITSTATUS(s)) return 1;
  char tmp[8200], b[1 << 16]; snprintf(tmp, sizeof tmp, "%s.new", kept); int f = open(out, O_RDONLY), t = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0755); ssize_t r;
  if (f < 0 || t < 0) return 1;
  while ((r = read(f, b, sizeof b)) > 0) if (write(t, b, r) != r) return 1;
  for (int i = 1; i < 5000; i++) { int l = sprintf(b, "bench-probe-%d\n", i); if (write(t, b, l) != l) return 1; }
  return close(t) || rename(tmp, kept) ? 1 : 0;
}
