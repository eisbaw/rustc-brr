"""Fastest dev builds stock rustc allows, ignoring generated code. Interleaved, cumulative settings. Run in a Nix shell with mold."""
import os, random, shutil, statistics, subprocess
src = open('devloop.py').read().split("for p in SITES.values(): edit(p)")[0]; exec(src)
os.environ['RUSTC_BOOTSTRAP'] = '1'
root = subprocess.run(['rustc', '--print', 'sysroot'], capture_output=True, text=True).stdout.strip()
M = '-Clink-arg=-fuse-ld=mold'
C = {'stock dev profile': {},
     'mold': {'RUSTFLAGS': M},
     'mold, no debug info': {'RUSTFLAGS': M, 'CARGO_PROFILE_DEV_DEBUG': '0'},
     '+ 8 frontend threads': {'RUSTFLAGS': M + ' -Zthreads=8', 'CARGO_PROFILE_DEV_DEBUG': '0'},
     '+ dynamic std': {'RUSTFLAGS': M + ' -Zthreads=8 -Cprefer-dynamic', 'CARGO_PROFILE_DEV_DEBUG': '0'},
     '+ no incremental': {'RUSTFLAGS': M + ' -Zthreads=8 -Cprefer-dynamic', 'CARGO_PROFILE_DEV_DEBUG': '0', 'CARGO_INCREMENTAL': '0'}}
P = SITES['top binary']; T = {n: f'/tmp/rg-f-{i}' for i, n in enumerate(C)}
clean_t, edit_t, check_t = ({n: [] for n in C} for _ in range(3)); random.seed(3)
want = None
try:
    edit(P)
    for r in range(4):
        o = list(C); random.shuffle(o)
        for n in o:
            shutil.rmtree(T[n], ignore_errors=True); d, _ = run(['cargo', 'build', '--offline'], T[n], **C[n])
            if r: clean_t[n].append(d * 1000)
    for n in C: run(['cargo', 'check', '--offline'], T[n] + 'c', **C[n])
    for r in range(11):
        o = list(C); random.shuffle(o)
        for n in o:
            edit(P); d, _ = run(['cargo', 'build', '--offline'], T[n], **C[n]); e, _ = run(['cargo', 'check', '--offline'], T[n] + 'c', **C[n])
            if r: edit_t[n].append(d * 1000); check_t[n].append(e * 1000)
    for n in C:  # every configuration must still produce a working program
        out = subprocess.run([T[n] + '/debug/rg', '-c', 'fn ', str(R/'crates/core/main.rs')], capture_output=True, text=True, env={**os.environ, 'LD_LIBRARY_PATH': f'{root}/lib:{root}/lib/rustlib/aarch64-unknown-linux-gnu/lib'})
        want = want or out.stdout; assert out.returncode == 0 and out.stdout == want, (n, out)
    med = statistics.median; b = 'stock dev profile'
    print(f'{"":24}{"clean build":>18}{"edit, build":>18}{"edit, check":>18}')
    for n in C: print(f'{n:24}' + ''.join(f'{med(t[n]):8.0f} ms {med(t[b])/med(t[n]):5.2f}x' for t in (clean_t, edit_t, check_t)))
finally: (R/P).write_text(clean[P])
