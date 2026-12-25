#!/usr/bin/env python3
"""start.py N RUSTC...: what does a process of each compiler cost that has nothing to do? They take turns. Median processor time and time, for "rustc -vV" and for an empty library."""
import os, pathlib, random, statistics as st, sys, tempfile, time
N = int(sys.argv[1]); R = sys.argv[2:]; F = '-Zunstable-options --jobs-frontend=8 -Zcodegen-backend=cranelift -Zfast-exit'.split()
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/'empty.rs').write_text('pub fn f() {}\n'); null = os.open(os.devnull, os.O_WRONLY); env = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}
    for what, args in (('-vV', ['-vV']), ('empty library', [*F, '--crate-type=lib', '--emit=dep-info,metadata,link', '--out-dir', str(d), str(d/'empty.rs')])):
        cpu = {r: [] for r in R}; wall = {r: [] for r in R}
        for i in range(N + 3):
            for r in random.Random(i).sample(R, len(R)):
                t = time.perf_counter(); p = os.posix_spawn(r, [r, *args], env, file_actions=[(os.POSIX_SPAWN_DUP2, null, 1)]); _, s, u = os.wait4(p, 0); t = time.perf_counter() - t
                assert s == 0, (r, s)
                if i >= 3: cpu[r].append(u.ru_utime + u.ru_stime); wall[r].append(t)
        for r in R: print(f'{what:14} processor {st.median(cpu[r])*1e3:6.2f} ms ({st.median(cpu[r])/st.median(cpu[R[0]]):.3f})  time {st.median(wall[r])*1e3:6.2f} ms ({st.median(wall[r])/st.median(wall[R[0]]):.3f})  {r}')
