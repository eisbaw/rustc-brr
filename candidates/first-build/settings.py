"""Clean dev builds of a Cargo project under different compiler settings, interleaved. Usage: settings.py PROJECT ROUNDS [combined | compilers | official | allocators | summary | early]"""
import os, pathlib, shutil, statistics, subprocess, sys, tempfile, time
P, N = pathlib.Path(sys.argv[1]).resolve(), int(sys.argv[2]); T = tempfile.mkdtemp(prefix='eo-settings-'); M = '-Clink-arg=-fuse-ld=mold'; D0, I0 = {'CARGO_PROFILE_DEV_DEBUG': '0'}, {'CARGO_INCREMENTAL': '0'}
os.environ['RUSTC_BOOTSTRAP'] = '1'; ok = lambda f: subprocess.run(['rustc', *f.split(), '--crate-type=lib', '--emit=metadata', '-o', T + '/x.rmeta', '-'], input='', text=True, capture_output=True).returncode == 0
J = next(f for f in ('-Zunstable-options --jobs-frontend=8', '-Zthreads=8') if ok(f)); H = '-Zhint-mostly-unused'; assert ok(H); print('threads:', J)
C = {'mold': ('build', M, {}), 'no debug info': ('build', M, D0), 'no incremental': ('build', M, I0), '8 frontend threads': ('build', f'{M} {J}', {}), 'hint-mostly-unused': ('build', f'{M} {H}', {}), 'all of these': ('build', f'{M} {J} {H}', {**D0, **I0}), 'cargo check': ('check', M, {}), 'cargo check, 8 threads': ('check', f'{M} {J}', I0)}
L = {'CARGO_PROFILE_DEV_DEBUG': 'line-tables-only'}
if 'combined' in sys.argv: C = {'stock': ('build', '', {}), 'mold': C['mold'], 'threads, no debug info': ('build', f'{M} {J}', D0), 'threads, no incremental': ('build', f'{M} {J}', I0), 'threads, no debug, no incr.': ('build', f'{M} {J}', {**D0, **I0}), 'the same with line tables': ('build', f'{M} {J}', {**L, **I0})}
if 'compilers' in sys.argv:
    O = {'RUSTC': str(pathlib.Path.home()/'topics/tenfold/official/root/bin/rustc')}; pre = lambda n: {'LD_PRELOAD': f'{os.environ[n]}'}; B = {**D0, **I0}; HUGE = {'GLIBC_TUNABLES': 'glibc.malloc.hugetlb=1'}
    C = {'mold': C['mold'], 'jemalloc': ('build', M, pre('JEMALLOC')), 'mimalloc': ('build', M, pre('MIMALLOC')), 'huge pages': ('build', M, HUGE), 'official rustc': ('build', M, O), 'best settings': ('build', f'{M} {J}', B), 'best settings, mimalloc': ('build', f'{M} {J}', {**B, **pre('MIMALLOC')}), 'best settings, official rustc': ('build', f'{M} {J}', {**B, **O})}
if 'official' in sys.argv:
    O = {'RUSTC': str(pathlib.Path.home()/'topics/tenfold/official/root/bin/rustc')}; B = {**D0, **I0, **O}; F = f'{M} {J}'
    C = {'mold': ('build', M, O), 'best settings': ('build', F, B), 'with mimalloc': ('build', F, {**B, 'LD_PRELOAD': os.environ['MIMALLOC']}), 'with huge pages': ('build', F, {**B, 'MALLOC_CONF': 'thp:always,metadata_thp:always'}), 'with line tables': ('build', F, {**L, **I0, **O}), 'cargo check, best settings': ('check', F, B)}
if 'allocators' in sys.argv:
    B = {**D0, **I0}; F = f'{M} {J}'; pre = lambda n, **k: ('build', F, {**B, 'LD_PRELOAD': os.environ[n], **k})
    C = {'best settings': ('build', F, B), 'mimalloc': pre('MIMALLOC'), 'mimalloc, huge pages': pre('MIMALLOC', MIMALLOC_ALLOW_THP='1', MIMALLOC_ARENA_EAGER_COMMIT='1'), 'jemalloc, huge pages': pre('JEMALLOC', MALLOC_CONF='thp:always,metadata_thp:always'), 'never frees, huge pages': pre('BUMP')}
if 'summary' in sys.argv:
    O = {'RUSTC': str(pathlib.Path.home()/'topics/tenfold/official/root/bin/rustc')}; H = {'MALLOC_CONF': 'thp:always,metadata_thp:always'}; F = f'{M} {J}'
    C = {'Nix rustc': ('build', '', {}), 'official rustc': ('build', '', O), '+ mold': ('build', M, O), '+ huge pages': ('build', M, {**O, **H}), '+ 8 frontend threads': ('build', F, {**O, **H}), '+ no incremental': ('build', F, {**O, **H, **I0}), '+ line tables only': ('build', F, {**O, **H, **I0, **L}), '+ no debug info': ('build', F, {**O, **H, **I0, **D0})}
if 'early' in sys.argv:
    X = str(pathlib.Path.home()/'topics/tenfold/official'); E = lambda m: {'RUSTC': X + '/early', 'EARLY': m, **I0, **L, 'LD_PRELOAD': os.environ['JEMALLOC'], 'MALLOC_CONF': 'thp:always,metadata_thp:always'}; F = f'{M} {J}'
    C = {'stock order': ('build', M, E('stock')), 'without the generics list': ('build', M, E('nomono')), 'metadata first': ('build', M, E('reorder')), 'stock order, 8 threads': ('build', F, E('stock')), 'metadata first, 8 threads': ('build', F, E('reorder')), 'check, stock order': ('check', M, E('stock')), 'check, metadata first': ('check', M, E('reorder')), 'check, only interfaces': ('check', M, E('iface'))}
t = {k: [] for k in C}; names = list(C); want = None
def go(k):
    global want
    c, f, e = C[k]; shutil.rmtree(T + '/t', ignore_errors=True); s = time.time(); r = subprocess.run(['cargo', c, '--offline', '-q'], cwd=P, env={**os.environ, 'CARGO_TARGET_DIR': T + '/t', 'RUSTFLAGS': f, **e}, capture_output=True, text=True); w = time.time() - s
    assert r.returncode == 0, (k, r.stderr[-900:])
    if c == 'build': o = subprocess.run([T + '/t/debug/rg', '-c', 'fn ', 'crates/core/main.rs'], cwd=P, capture_output=True, text=True); want = want or o.stdout; assert o.returncode == 0 and o.stdout == want, (k, o)
    return w
try:
    go(names[0])
    for i in range(N):
        for k in names[i * 3 % len(names):] + names[:i * 3 % len(names)]: t[k].append(go(k))
    b = statistics.median(t[names[0]])
    for k, x in t.items(): m = statistics.median(x); print(f'{k:26} {m:.2f} s ({min(x):.2f}-{max(x):.2f})  {b / m:.2f}x of {names[0]}', flush=True)
finally: shutil.rmtree(T, ignore_errors=True)
