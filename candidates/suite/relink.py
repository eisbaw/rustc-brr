#!/usr/bin/env python3
"""relink.py PROJECT,... SETUP ROUNDS: how much faster is a build after an edit if the program is only linked again, without rustc? An upper bound: nothing checks whether that is allowed.
One build keeps the object files of the program and the linker's command line. Then builds with rustc and builds that only repeat the command take turns. Needs a copy of itself next to bench.py."""
import os, pathlib, shutil, statistics as st, subprocess, sys
if sys.argv[0].endswith('/cc'):  # called by rustc as the linker: keep what the command needs, then link
    me = pathlib.Path(sys.argv[0]).resolve().parent; keep = pathlib.Path(os.environ['RELINK_KEEP']); a = sys.argv[1:]; os.environ['PATH'] = os.environ['PATH'].replace(f'{me}:', '')
    if '-o' in a and pathlib.Path(a[a.index('-o') + 1]).name.split('-')[0] == os.environ['RELINK_PROGRAM']:
        shutil.rmtree(keep, ignore_errors=True); (keep/'files').mkdir(parents=True); out = []; real = shutil.which('cc')
        for i, x in enumerate(a):
            p = x.rsplit('=', 1)[-1].rsplit(',', 1)[-1]  # also files in -Wl,--version-script=FILE
            if os.path.isfile(p) and not p.endswith(('.rlib', '.so', '.a')) and a[i - 1] != '-o': shutil.copy(p, keep/'files'/f'{i}-{os.path.basename(p)}'); x = x.replace(p, str(keep/'files'/f'{i}-{os.path.basename(p)}'))
            out.append(x)
        (keep/'command').write_bytes(b''.join(os.fsencode(x) + b'\0' for x in [real, *out]))
    os.execvp('cc', ['cc', *a])
import bench
LINK = r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/file.h>
int main(int n, char **v) { // relink COMMAND: waits until all libraries are written, as rustc does, and links
    static char b[1 << 22], *a[1 << 16], p[1 << 13]; int f = open(v[1], O_RDONLY), k = 0; ssize_t s = read(f, b, sizeof b - 1); close(f);
    if (s <= 0 || s == sizeof b - 1) return 97;
    for (char *c = b; c < b + s; c += strlen(c) + 1) a[k++] = c;
    for (int i = 0; i < k; i++) { size_t l = strlen(a[i]); if (l < 5 || strcmp(a[i] + l - 5, ".rlib")) continue;
        snprintf(p, sizeof p, "%s.lock", a[i]); if ((f = open(p, O_RDONLY)) >= 0) { flock(f, LOCK_SH); close(f); }
        if (access(a[i], R_OK)) { fprintf(stderr, "relink: no %s\n", a[i]); return 98; } }
    execv(a[0], a); return 99; }
'''
projects, setup, rounds = sys.argv[1:]; D = bench.B/'tmp/relink'; shutil.rmtree(D, ignore_errors=True); (D/'bin').mkdir(parents=True)
shutil.copy(__file__, D/'bin/cc'); (D/'bin/cc').chmod(0o755); (D/'link.c').write_text(LINK); subprocess.run(['cc', '-O2', '-o', D/'link', D/'link.c'], check=True)
env, args = bench.SETUPS[setup]
for p in projects.split(','):
    program = bench.PROJECTS[p][1]; crate = program.replace('-', '_'); w = D/f'wrap-{p}'
    w.write_text(f'''#!/bin/sh
case "$RELINK $*" in "only "*"--crate-name {crate} "*"--crate-type bin "*) echo relinked >> {D}/log; exec {D}/link {D}/{p}/command;; esac
exec {env["RUSTC_WRAPPER"]} "$@"
'''); w.chmod(0o755); bench.SETUPS['relink'] = ({**env, 'RUSTC_WRAPPER': str(w)}, args)
    t = bench.Tree(p, 'relink'); plain = dict(t.env); t.do('clean'); t.do('first'); t.do('body')
    t.env = {**plain, 'PATH': f'{D}/bin:{plain["PATH"]}', 'RELINK_KEEP': str(D/p), 'RELINK_PROGRAM': crate}; t.do('body'); assert (D/p/'command').exists(), 'the linker was not called'
    T = {'rustc': [], 'only': []}
    for i in range(int(rounds)):
        for m in ('rustc', 'only')[::1 if i % 2 else -1]:
            t.env = {**plain, 'RELINK': m}; n = (D/'log').read_text().count('relinked') if (D/'log').exists() else 0; T[m].append(t.do('body'))
            assert ((D/'log').read_text().count('relinked') if (D/'log').exists() else 0) - n == (m == 'only'), 'the program was not made as planned'
    a, b = (st.median(T[m]) for m in ('rustc', 'only')); print(f'{p}: {a:.3f} s ({min(T["rustc"]):.2f} to {max(T["rustc"]):.2f}), only linked {b:.3f} s ({min(T["only"]):.2f} to {max(T["only"]):.2f}): {b / a - 1:+.1%}, faster in {sum(y < x for x, y in zip(*T.values()))} of {rounds}', flush=True)
    shutil.rmtree(t.target, ignore_errors=True)
