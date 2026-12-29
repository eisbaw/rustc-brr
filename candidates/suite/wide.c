// wide: stands before the wrapper. If the crate is one of WIDE_CRATES (separated by commas, * for all, or @outside for those from outside of the workspace, whose lints Cargo caps), the compiler gets WIDE_THREADS frontend threads instead of those of brr
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int c, char **v) {
    char *crates = getenv("WIDE_CRATES"), *n = getenv("WIDE_THREADS"), *to = getenv("WIDE_WRAPPER"), *name = 0, *log = getenv("WIDE_LOG"); static char flag[64]; int changed = 0;
    if (!to) return 2;
    for (int i = 1; i + 1 < c; i++) if (!strcmp(v[i], "--crate-name")) name = v[i + 1];
    if (name && crates && n) {
        size_t l = strlen(name); int in = !strcmp(crates, "*");
        for (int i = 1; !strcmp(crates, "@outside") && i < c; i++) in |= !strcmp(v[i], "--cap-lints") || !strncmp(v[i], "--cap-lints=", 12);
        for (char *p = crates; !in && (p = strstr(p, name)); p += l) in = (p == crates || p[-1] == ',') && (p[l] == ',' || !p[l]);
        snprintf(flag, sizeof flag, "--jobs-frontend=%s", n);
        for (int i = 1; in && i < c; i++) if (!strncmp(v[i], "--jobs-frontend=", 16)) v[i] = flag, changed++;
    }
    if (log && changed) { FILE *f = fopen(log, "a"); if (f) { fprintf(f, "%s %s %d\n", name, flag, changed); fclose(f); } }
    v[0] = to; execv(to, v); perror(to); return 127;
}
