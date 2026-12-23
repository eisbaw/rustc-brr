"""Clean Cargo builds of the published fiat-crypto crate, interleaved, then broken-source checks. Run in the Nix shell."""
import json, os, pathlib, random, shutil, statistics, subprocess, time
H = pathlib.Path.home()/'topics/tenfold'; S = H/'src/fiat-crypto-0.3.0'; W = str(H/'bin/body-rustc'); LOG = '/tmp/crate.log'
def go(src, env, target, args=('build', '--release')):
    shutil.rmtree(target, ignore_errors=True); t = time.time()
    r = subprocess.run(['cargo', *args, '--offline'], cwd=src, env={**os.environ, 'CARGO_TARGET_DIR': target, **env}, capture_output=True, text=True)
    return time.time() - t, r
gpu = {'RUSTC_WRAPPER': W, 'BODY_LOG': LOG}
C = {'stock': {}, 'stock, 8 frontend threads': {'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': '-Zthreads=8'}, 'GPU, cold start each build': gpu, 'same compiler on CPU': {**gpu, 'BODY_WORKER': str(H/'bin/flat')}}
if os.path.exists(LOG): os.unlink(LOG)
ts = {n: [] for n in C}; random.seed(2)
for r in range(11):
    o = list(C); random.shuffle(o)
    for n in o:
        d, p = go(S, C[n], '/tmp/t-crate')
        if p.returncode: raise SystemExit(p.stderr)
        if r: ts[n].append(d * 1000)
for n, x in ts.items():
    q = sorted(a / b for a, b in zip(ts['stock'], x))
    print(f'{n:28} median {statistics.median(x):5.0f} ms ({min(x):.0f}-{max(x):.0f})  paired speedup {statistics.median(q):.2f}x ({q[0]:.2f}-{q[-1]:.2f})')
log = open(LOG).read(); print('fallbacks during timing:', log.count('fallback'))
print('== broken sources: errors must match stock')
B = H/'broken'
cases = {'type error': ('let x5: u64 = (x1 >> 8)', None), }
f = 'src/p256_64.rs'; t = (S/f).read_text(); k = t.index('pub const fn fiat_p256_mul('); L = t[k:].split('\n')
first = next(i for i, l in enumerate(L) if 'mulx_u64(&mut' in l)
def with_line(new): m = L[:]; m[first] = new(m[first]); return t[:k] + '\n'.join(m)
import re
muts = {'undefined variable': lambda l: l.replace('&mut x', '&mut y', 1),
        'aliased &mut': lambda l: re.sub(r'\(&mut (x\d+), &mut x\d+', r'(&mut \1, &mut \1', l),
        'wrong argument type': lambda l: re.sub(r', x(\d+), ', r', (x\1 as u32), ', l, count=1),
        'index out of range': lambda l: re.sub(r'index\(\d+\)', 'index(9)', l),
        'missing argument': lambda l: re.sub(r', [^,]*\);$', ');', l),
        'literal too large': lambda l: re.sub(r'(\(&mut x\d+, &mut x\d+), [^,]*,', r'\1, 0x1ffffffffffffffff,', l)}
def errs(r): return [l for l in r.stderr.split('\n') if l.startswith('error') or l.lstrip().startswith('-->')]
for n, m in muts.items():
    shutil.rmtree(B, ignore_errors=True); shutil.copytree(S, B); (B/f).write_text(with_line(m))
    if os.path.exists(LOG): os.unlink(LOG)
    a = go(B, {}, '/tmp/t-b1')[1]; b = go(B, gpu, '/tmp/t-b2')[1]
    l = open(LOG).read().strip().split('\n')[-1][:80]
    print(f'{n}: stock rc {a.returncode}, GPU build rc {b.returncode}, same errors {errs(a) == errs(b)}, {(errs(a) or ["none"])[0][:70]} | {l}')
