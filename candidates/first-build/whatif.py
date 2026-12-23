"""Replay one clean dev build of a Cargo project under changed costs. Usage: whatif.py PROJECT CORES"""
import collections, json, os, pathlib, re, shutil, subprocess, sys
P, CORES = pathlib.Path(sys.argv[1]).resolve(), int(sys.argv[2]); T = '/tmp/eo-whatif'
env = {**os.environ, 'RUSTC_BOOTSTRAP': '1', 'CARGO_TARGET_DIR': T, 'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}
def cargo(*a): r = subprocess.run(['cargo', 'build', '--offline', *a], cwd=P, env=env, capture_output=True, text=True); assert r.returncode == 0, r.stderr[-900:]; return r.stdout
g = json.loads(cargo('--unit-graph', '-Zunstable-options')); runs = []
for _ in range(3):
    shutil.rmtree(T, ignore_errors=True); cargo('--timings'); h = max(pathlib.Path(T, 'cargo-timings').glob('*.html'), key=lambda p: p.stat().st_mtime).read_text()
    runs.append(json.loads(re.search(r'UNIT_DATA = (\[.*?\]);\n', h, re.S).group(1)))
wall = lambda r: max(u['start'] + u['duration'] for u in r); print('walls', [round(wall(r), 2) for r in runs]); R = sorted(runs, key=wall)[1]
if '-k' in sys.argv: print({k: str(v)[:80] for k, v in R[5].items()})
def kind(u): return 'run' if u['mode'] == 'run-custom-build' else 'script' if 'custom-build' in u['target']['kind'] else 'macro' if 'proc-macro' in u['target']['kind'] else 'bin' if 'bin' in u['target']['kind'] else 'lib'
U = g['units']; pool = collections.defaultdict(list)
for u in R: pool[(u['name'], u['version'], u['target'].strip())].append(u)
def match(u):
    n = re.split('[#@/]', u['pkg_id'])[-2] if '@' in u['pkg_id'] else pathlib.Path(u['pkg_id'].split('#')[0]).name; v = re.split('[#@]', u['pkg_id'])[-1]
    k = kind(u); c = [x for key, l in pool.items() if key[1] == v and key[0].replace('_', '-') in (n.replace('_', '-'), u['target']['name'].replace('_', '-')) for x in l if (('(run)' in key[2]) == (k == 'run')) and (('build' in key[2] or 'custom' in key[2]) == (k in ('run', 'script')))]
    c = [x for x in c if not x.get('used')] ; assert c, (n, v, k, [q for q in pool if q[1] == v]); c.sort(key=lambda x: (k == 'bin') != ('bin' in x['target'])); c[0]['used'] = 1; return c[0]
M = [match(u) for u in U]; K = [kind(u) for u in U]; ws = {p for p in range(len(U)) if U[p]['pkg_id'].startswith('path+')}
D = [m['duration'] for m in M]; E = [m.get('rmeta_time') or next((s[1]['start'] for s in (m.get('sections') or []) if s[0] == 'codegen'), None) or m['duration'] for m in M]
def sim(d, e, cores, early=False):
    """List scheduling, longest remaining path first. d: whole time, e: time to metadata. early: programs start at metadata and wait before linking."""
    n = len(d); deps = [[(x['index'], (K[x['index']] == 'lib' and (K[i] == 'lib' or early))) for x in u['dependencies']] for i, u in enumerate(U)]; users = collections.defaultdict(list)
    for i, l in enumerate(deps):
        for j, _ in l: users[j].append(i)
    rank = {}
    def r(i): rank[i] = rank.get(i) or d[i] + max([r(j) for j in users[i]] or [0]); return rank[i]
    [r(i) for i in range(n)]; end, meta, ready, free, start = {}, {}, set(range(n)), [0.0] * cores, {}
    while ready:
        best = None
        for i in ready:
            if any(j not in end for j, _ in deps[i]): continue
            t = max([meta[j] if m else end[j] for j, m in deps[i]] or [0]); t = max(t, min(free)); key = (t, -rank[i])
            if best is None or key < best[0]: best = (key, i, t)
        _, i, t = best; ready.discard(i); c = free.index(min(free)); start[i] = t; f = t + d[i]
        if early and K[i] != 'lib' and deps[i]: f = max(f, max(end[j] for j, _ in deps[i]) + min(0.06, d[i]))
        end[i], meta[i] = f, t + min(e[i], d[i]); free[c] = f if d[i] else free[c]
    return max(end.values()), end, start
def S(name, d=D, e=E, cores=CORES, early=False): t = sim(d, e, cores, early)[0]; print(f'{name:74} {t:5.2f} s  {base / t:4.1f}x', flush=True)
base = sim(D, E, CORES)[0]; print(f'{len(U)} units, sum {sum(D):.1f} s of rustc time; real {wall(R):.2f} s'); S('replayed as it is')
zero = lambda f: ([0 if f(i) else x for i, x in enumerate(D)], [0 if f(i) else x for i, x in enumerate(E)])
S('as many cores as units', cores=99); S('programs start when metadata is ready', early=True)
S('build scripts and macros (and what only they need) free', *zero(lambda i: K[i] in ('run', 'script', 'macro')))
S('all crates from outside of the workspace free', *zero(lambda i: i not in ws)); S('... and programs start at metadata', *zero(lambda i: i not in ws), early=True)
for f in (0.5, 0.25): S(f'time to metadata x {f}', [d - e * (1 - f) if K[i] == 'lib' else d for i, (d, e) in enumerate(zip(D, E))], [e * f for e in E])
for f in (0.5, 0): S(f'code generation of libraries x {f}', [e + (d - e) * f if K[i] == 'lib' else d for i, (d, e) in enumerate(zip(D, E))])
S('last program free', *zero(lambda i: K[i] == 'bin'))
_, end, start = sim(D, E, 99); i = max(end, key=end.get); print('critical path without a limit on cores:')
while True:
    print(f'   {M[i]["name"]:22}{K[i]:7} starts {start[i]:.2f}  metadata after {E[i]:.2f}  whole {D[i]:.2f}'); p = [(start[j] + E[j] if K[j] == 'lib' and K[i] == 'lib' else end[j], j) for j in (x['index'] for x in U[i]['dependencies'])]
    if not p: break
    i = max(p)[1]
print('largest:', ', '.join(f'{M[i]["name"]} {K[i]} {D[i]:.2f} ({E[i]:.2f})' for i in sorted(range(len(U)), key=lambda i: -D[i])[:16])); shutil.rmtree(T, ignore_errors=True)
