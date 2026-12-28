#!/usr/bin/env python3
"""Does -Zread-compiler pay in a real project (H-38b1276f)? evictreal.py PROJECT ROUNDS LATER OUT, in the folder of the benchmark; BRR_WITH and BRR_WITHOUT are two installations with the same rustc.
In each round and for both: all files of the compiler leave the memory, then `cargo check` after an edit inside a function, once ("first") and LATER times more ("later")."""
import ctypes, json, os, pathlib, sys, time
import bench
project, rounds, later, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), pathlib.Path(sys.argv[4])
names = {'with': os.environ['BRR_WITH'], 'without': os.environ['BRR_WITHOUT']}
for n, d in names.items(): bench.SETUPS['read-' + n] = ({'BENCH_CARGO': str(pathlib.Path(d, 'brr').resolve())}, [])
brr = {n: pathlib.Path(d, 'brr').read_text() for n, d in names.items()}; assert '-Zread-compiler' in brr['with'] and '-Zread-compiler' not in brr['without']
driver = {n: next(pathlib.Path(d, 'rustc/lib').resolve().glob('librustc_driver-*.so')) for n, d in names.items()}; assert len({f.stat().st_ino for f in driver.values()}) == 1, 'not the same rustc'
compiler = pathlib.Path(names['with'], 'rustc').resolve(); trees = {n: bench.Tree(project, 'read-' + n) for n in names}; gpu = bench.Gpu()
libc = ctypes.CDLL(None, use_errno=True)
def cached(f):
    """Which part of a file is in memory: the system call cachestat of Linux 6.5."""
    size = f.stat().st_size; area, told = (ctypes.c_uint64 * 2)(0, size), (ctypes.c_uint64 * 5)()
    with open(f, 'rb') as x: assert libc.syscall(451, x.fileno(), ctypes.byref(area), ctypes.byref(told), 0) == 0, os.strerror(ctypes.get_errno())
    return told[0] * os.sysconf('SC_PAGESIZE') / size
def check(t, d): t.edit(t.lib, False); return t.cargo('check', d)
for n, t in trees.items(): t.restore(); d = t.target.with_name(t.target.name + '-save'); [check(t, d) for _ in range(3)]
for i in range(rounds):
    for n in list(trees)[::1 if i % 2 else -1]:
        t = trees[n]; d = t.target.with_name(t.target.name + '-save'); gpu.wait('idle', float('inf')); bench.warm(*t.inputs()[1:], d); bench.forget(compiler); gone = cached(driver[n])
        first = check(t, d); after = cached(driver[n]); rest = [check(t, d) for _ in range(later)]
        r = {'project': project, 'setup': n, 'round': i, 'before': round(gone, 3), 'after_first': round(after, 3), 'first': round(first, 4), 'later': [round(x, 4) for x in rest], 'load': os.getloadavg()[0], 'at': time.strftime('%F %T')}
        open(out, 'a').write(json.dumps(r) + '\n'); print(f"{i} {n}: in memory {gone:.0%} -> {after:.0%}; first {first:.3f} s, later {sorted(rest)[later // 2]:.3f} s", flush=True)
for t in trees.values(): t.restore()
gpu.p.kill()
