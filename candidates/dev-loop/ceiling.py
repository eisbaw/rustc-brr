"""Optimistic speedup ceilings for ripgrep dev builds: chosen passes cost nothing, cores are unlimited.
Per-process times come from -j1 runs, so they are not inflated by contention. Build script run time is ignored (optimistic)."""
import os, re, shutil, pathlib, statistics
src = open('devloop.py').read().split("for p in SITES.values(): edit(p)")[0]; exec(src)
LOG = pathlib.Path('/tmp/passlog2')
ENV = dict(PASSLOG=str(LOG), RUSTC_WRAPPER=str(pathlib.Path('passlog.sh').resolve()), RUSTC_BOOTSTRAP='1', RUSTFLAGS='-Ztime-passes')
FRONT = ['parse_crate', 'macro_expand_crate', 'resolve_crate']          # stays on the CPU in every scenario
GPU = ['type_check_crate', 'MIR_borrow_checking', 'link_binary']        # plus all of code generation, below
def collect(kind):
    units = {}
    for f in LOG.iterdir():
        t = f.read_text(); w = re.search(r'^WALL (\d+) (\d+) (\d+) (.*)$', t, re.M); a = w[4]
        n = re.search(r'--crate-name (\S+)', a); x = re.search(r'extra-filename=(\S+)', a)
        if not n or not x: continue
        ps = {}
        for v, k in re.findall(r'time:\s+([\d.]+);.*?\t(\S+)$', t, re.M): ps[k] = max(ps.get(k, 0), float(v) * 1000)
        wall = int(w[1]) / 1000; total = ps.get('total', wall)
        gen = ps.get('codegen_crate', 0) + ps.get('finish_ongoing_codegen', 0)
        front = sum(ps.get(k, 0) for k in FRONT)
        # Everything after analysis is free too, so no crate ever waits for a dependency's code or metadata.
        late = sum(ps.get(k, 0) for k in ('generate_crate_metadata', 'incr_comp_persist_dep_graph', 'incr_comp_serialize_result_cache'))
        units[x[1]] = dict(name=n[1], deps=set(re.findall(r'--extern \S*?=\S*?(-[0-9a-f]{16})\.', a)), start=max(0, wall - total),
            gpu=max(front, wall - gen - late - sum(ps.get(k, 0) for k in GPU)), front=min(wall, max(0, wall - total) + front))
    return units
def best(runs):
    # Fastest observation of every process: optimistic, and robust against noise.
    return {k: {**runs[0][k], **{q: min(r[k][q] for r in runs if k in r) for q in ('gpu', 'front', 'start')}} for k in runs[0]}
def path(u, key):
    memo = {}
    def end(k):
        if k not in memo: memo[k] = u[k][key] + max((end(d) for d in u[k]['deps'] if d in u), default=0)
        return memo[k]
    last = max(u, key=end); chain = [last]
    while ds := [d for d in u[chain[-1]]['deps'] if d in u]: chain.append(max(ds, key=end))
    return memo[last], [u[k]['name'] for k in reversed(chain)]
def report(label, real, u, idle):
    print(f'\n{label}: stock {real:.0f} ms, {len(u)} rustc processes, cargo alone {idle:.0f} ms')
    for key, what in (('gpu', 'type+borrow check, all code generation, link free'), ('front', 'everything after name resolution free'), ('start', 'whole compiler free, only process start/exit left')):
        t, c = path(u, key); print(f'  {what:46} {t+idle:6.0f} ms  at most {real/(t+idle):5.2f}x   path: {" > ".join(c[-5:])}')
try:
    for p in SITES.values(): edit(p)
    for kind in ('build', 'check'):
        T = f'/tmp/rg-c-{kind}'; cmd = ['cargo', kind, '--offline']; ts = []
        for _ in range(3): shutil.rmtree(T, ignore_errors=True); ts.append(run(cmd, T)[0] * 1000)
        idle = statistics.median(run(cmd, T)[0] * 1000 for _ in range(5)); clean_ms = statistics.median(ts); es = []
        for _ in range(8): edit(SITES['top binary']); es.append(run(cmd, T)[0] * 1000)
        P = T + '-p'; full, inc = [], []
        for _ in range(3):
            shutil.rmtree(P, ignore_errors=True); shutil.rmtree(LOG, ignore_errors=True); LOG.mkdir(); run(cmd + ['-j1'], P, **ENV); full.append(collect(kind))
        for _ in range(7):
            shutil.rmtree(LOG); LOG.mkdir(); edit(SITES['top binary']); run(cmd + ['-j1'], P, **ENV); inc.append(collect(kind))
        report(f'clean cargo {kind}', clean_ms, best(full), idle)
        report(f'edit top binary, cargo {kind}', statistics.median(es[1:]), best(inc), idle)
finally:
    for p, s in clean.items(): (R/p).write_text(s)
