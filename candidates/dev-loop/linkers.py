"""Edit-rebuild time of the top binary under different linkers and debug info levels, interleaved."""
import os, random, shutil, statistics
src = open('devloop.py').read().split("for p in SITES.values(): edit(p)")[0]; exec(src)
P = SITES['top binary']
C = {'stock (ld.bfd)': {}, 'lld': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=lld'}, 'mold': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, 'wild': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=wild'},
     'stock, no debug info': {'CARGO_PROFILE_DEV_DEBUG': '0'}, 'mold, no debug info': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold', 'CARGO_PROFILE_DEV_DEBUG': '0'},
     'no linking (metadata only: cargo check)': None}
T = {n: '/tmp/rg-l-' + str(i) for i, n in enumerate(C)}; ts = {}
cmd = lambda n: ['cargo', 'check' if C[n] is None else 'build', '--offline']
random.seed(1)
try:
    for n in list(C):
        try: edit(P); run(cmd(n), T[n], **(C[n] or {})); ts[n] = []
        except SystemExit as e: print(n, 'unavailable:', str(e)[-300:].replace('\n', ' '))
    for r in range(11):
        o = list(ts); random.shuffle(o)
        for n in o:
            edit(P); d, _ = run(cmd(n), T[n], **(C[n] or {}))
            if r: ts[n].append(d * 1000)
    b = statistics.median(ts['stock (ld.bfd)'])
    for n, x in ts.items():
        m = statistics.median(x); print(f'{n:42} {m:5.0f} ms  ({min(x):.0f}-{max(x):.0f})  {b/m:.2f}x')
    print('binary size', os.path.getsize(T['stock (ld.bfd)'] + '/debug/rg'))
finally: (R/P).write_text(clean[P])
