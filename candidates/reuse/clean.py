"""Clean dev builds of a Cargo project with a store, against stock on the same cores. Usage: clean.py PROJECT ROUNDS"""
import collections, hashlib, os, pathlib, re, shutil, statistics, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; P = pathlib.Path(sys.argv[1]).resolve(); N = int(sys.argv[2]); W = pathlib.Path(tempfile.mkdtemp(prefix='reuse-')); LOG = W/'log'
MOLD = {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}
def build(tree, target, env, fresh=True):
    if fresh: shutil.rmtree(target, ignore_errors=True)
    while [p for s in W.glob('store-*') for p in s.glob('part-*')]: time.sleep(0.01)
    LOG.write_text(''); t = time.time(); r = subprocess.run(['cargo', 'build', '--offline', '-q'], cwd=tree, env={**os.environ, 'CARGO_TARGET_DIR': str(target), 'REUSE_LOG': str(LOG), **env}, capture_output=True, text=True); w = time.time() - t
    assert r.returncode == 0, r.stderr[-2000:]; l = LOG.read_text().split('\n')[:-1]; return w, collections.Counter(x.split()[0] for x in l), r.stderr
def tool(store): return {**MOLD, 'RUSTC_WRAPPER': str(HERE/'bin/reuse'), 'REUSE_STORE': str(store)}
# rustc puts a random word into the names of incremental objects, so stock libraries differ from build to build in just that.
def same(p): b = p.read_bytes(); return re.sub(rb'\.[0-9a-z]{7}\.rcgu', b'.*******.rcgu', b) if p.suffix == '.rlib' else b
def digest(target): return {str(p.relative_to(target)): hashlib.sha256(same(p)).hexdigest() for p in sorted((target/'debug').glob('*')) + sorted((target/'debug/deps').glob('*')) if p.is_file() and not p.name.endswith('.d') and p.name != '.cargo-lock'}
def show(name, x, base): m = statistics.median(x); print(f'{name:42} {m:.3f} s ({min(x):.3f}-{max(x):.3f})  {base / m:.2f}x', flush=True); return m
try:
    trees = [W/'tree-a', W/'tree-b']; [shutil.copytree(P, t, ignore=shutil.ignore_patterns('target')) for t in trees]; a, b = trees
    build(a, W/'t1', {}); times = collections.defaultdict(list); how = {}
    for i in range(N):
        s = W/f'store-{i}'; run = lambda name, *x: (lambda r: (times[name].append(r[0]), how.__setitem__(name, dict(r[1])), r)[2])(build(*x))
        run('stock', a, W/'t1', {}); run('stock with mold', a, W/'t1', MOLD); text = subprocess.run([W/'t1/debug/rg', '--help'], capture_output=True).stdout
        run('empty store', a, W/'t1', tool(s)); want = digest(W/'t1'); run('full store', a, W/'t1', tool(s)); got = digest(W/'t1'); assert got == want, [k for k in {**want, **got} if want.get(k) != got.get(k)]
        n = build(a, W/'t1', tool(s), fresh=False); assert not n[1], ('a second build compiled', n[1])
        run('full store, first build in a new target', a, W/'t2', tool(s)); run('full store, second build there', a, W/'t2', tool(s)); run('full store, first build in a new worktree', b, W/'t3', tool(s)); run('full store, second build there too', b, W/'t3', tool(s))
        assert subprocess.run([W/'t3/debug/rg', '--help'], capture_output=True).stdout == text and not any(re.search(re.escape(str(W/x).encode()), p.read_bytes()) for x in ('tree-a', 't1', 't2') for p in (W/'t3/debug/deps').glob('*'))
        size = subprocess.run(['du', '-sh', s], capture_output=True, text=True).stdout.split()[0]; shutil.rmtree(s)
    base = statistics.median(times['stock'])
    for k, x in times.items(): show(k, x, base); print(' ' * 6, how[k] or '')
    print('store after these builds', size)
finally: shutil.rmtree(W, ignore_errors=True)
