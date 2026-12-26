#!/usr/bin/env python3
"""phases.py PROJECT,... SETUP SCENARIO ROUNDS [MIN]: what does each rustc of a build after an edit do, and when? Prints the medians of ROUNDS edits: begin and length in seconds, for
phases of at least MIN seconds. Phases of -Ztime-passes contain each other and run side by side, so they do not add up. SCENARIO is one of bench.py's edits. SETUP needs a compiler of its own (RUSTC), so not stock or tuned.
With WRAPPER=FILE, a rustc-brr setup uses that wrapper. What it writes into BRR_LOG stays in tmp/phases.log.
Called as "rustc" (it copies itself to tmp/phases/bin), it runs the real one with -Ztime-passes and keeps the times. The folder next to it has the libraries of the
real one: without them, the wrapper does not know the compiler and leaves out nothing."""
import os, re, subprocess, sys, time
if sys.argv[0].endswith('/bin/rustc'):
    real, out = open(os.path.join(os.path.dirname(sys.argv[0]), 'real')).read().split('\n')[:2]; a = sys.argv[1:]
    if '--crate-name' not in a or '___' in a or not os.path.exists(out): os.execv(real, [real, *a])
    began = time.time(); p = subprocess.Popen([real, *a, '-Ztime-passes'], stderr=subprocess.PIPE, text=True); lines = []
    for l in p.stderr:
        if m := re.match(r'time:\s+([\d.]+)(?:; rss:\s*\S+\s*->\s*\S+\s*\(.*?\))?\s+(\S.*)', l): lines.append(f'{time.time() - float(m[1]):.4f} {m[1]} {m[2]}\n')  # a line comes at the end of a phase
        else: sys.stderr.write(l); sys.stderr.flush()
    code = p.wait(); name = a[a.index('--crate-name') + 1] + (' (program)' if 'bin' in a else '')
    with open(f'{out}/{os.getpid()}', 'w') as f: f.write(f'{began:.4f} {time.time() - began:.4f} {name}\n' + ''.join(lines))
    sys.exit(code)
import collections, pathlib, shutil, statistics as st
import bench
projects, setup, scenario, rounds, *least = sys.argv[1:]; least = float(least[0]) if least else 0.02; D = bench.B/'tmp/phases'; shutil.rmtree(D, ignore_errors=True); (D/'bin').mkdir(parents=True)
env, args = bench.SETUPS[setup]; real = pathlib.Path(env['RUSTC']).resolve(); shutil.copy(__file__, D/'bin/rustc'); (D/'bin/rustc').chmod(0o755)
(D/'lib').symlink_to(real.parent.parent/'lib'); (D/'bin/real').write_text(f'{real}\n{D}/out\n'); env = {**env, 'RUSTC': str(D/'bin/rustc')}
if 'brr' in setup:  # brr takes the compiler next to it
    brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent; log = bench.B/'tmp/phases.log'; log.unlink(missing_ok=True); env |= {'BENCH_CARGO': str(D/'brr'), 'BRR_LOG': str(log)}
    (D/'rustc').symlink_to(D); shutil.copy(brr/'brr', D/'brr'); (D/'cargo').symlink_to(brr/'cargo'); shutil.copy(os.environ.get('WRAPPER', brr/'wrapper'), D/'wrapper')
bench.SETUPS['phases'] = (env, args)
for p in projects.split(','):
    t = bench.Tree(p, 'phases'); t.do('clean'); t.do('first'); T = collections.defaultdict(list); walls = []
    for i in range(int(rounds)):
        (D/'out').mkdir(); walls.append(t.do(scenario)); began = t.window[0]
        for f in (D/'out').iterdir():
            (_, _, crate), *phases = (l.split(' ', 2) for l in f.read_text().split('\n')[:-1]); phases = [(*f.read_text().split(' ', 2)[:2], 'all'), *phases]
            if float(phases[0][0]) < began: continue  # from the build before, which does not count
            for b, s, n in phases: T[crate, n].append((float(b) - began, float(s)))
        shutil.rmtree(D/'out')
    print(f'\n{p}, {setup}, {scenario}: {st.median(walls):.2f} s ({min(walls):.2f} to {max(walls):.2f})'); R = {k: (st.median(x[0] for x in v), st.median(x[1] for x in v), len(v)) for k, v in T.items()}
    for c in sorted({k[0] for k in R}, key=lambda c: R[c, 'all'][0]):
        for (k, n), (b, s, m) in sorted(((k, v) for k, v in R.items() if k[0] == c), key=lambda x: (x[0][1] != 'all', x[1][0])):
            if n == 'all' or s >= least: print(f'{b:6.2f} {s:6.2f}  ' + (f'{c}, {m} times' if n == 'all' else f'    {n}'))
shutil.rmtree(bench.TARGETS/'phases', ignore_errors=True); shutil.rmtree(bench.WORK/'phases', ignore_errors=True)
