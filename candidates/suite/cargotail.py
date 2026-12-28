#!/usr/bin/env python3
"""cargotail.py PROJECT SETUP SCENARIO [N]: what does Cargo do after the last program of a build has ended? strace of a build after an edit, N times (3). The traces stay in tmp/cargotail/. SETUP is one of rustc-brr."""
import collections, os, pathlib, re, shutil, sys, bench
p, setup, scenario, *n = sys.argv[1:]; n = int(n[0]) if n else 3; D = (bench.B/'tmp/cargotail'/f'{p}-{scenario}').resolve(); shutil.rmtree(D, ignore_errors=True); D.mkdir(parents=True)
env, args = bench.SETUPS[setup]; brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent; shutil.copy(brr/'brr', D/'brr'); [(D/x).symlink_to(brr/x) for x in ('rustc', 'wrapper')]
(D/'cargo').write_text(f'#!/bin/sh\n[ -e {D}/on ] || exec {brr}/cargo "$@"\nexec strace -f -ttt -T -s 200 -o {D}/trace-$$ {brr}/cargo "$@"\n'); (D/'cargo').chmod(0o755)
bench.SETUPS['cargotail'] = ({**env, 'BENCH_CARGO': str(D/'brr')}, args); t = bench.Tree(p, 'cargotail'); t.do('clean'); [t.do(scenario) for _ in range(2)]; (D/'on').touch(); [t.do(scenario) for _ in range(n)]
for f in sorted(D.glob('trace-*'), key=lambda f: f.stat().st_mtime):
    L = [(int(a), float(b), c) for a, b, c in (l.split(None, 2) for l in f.read_text(errors='replace').splitlines())]; main = L[0][0]; end = L[-1][1]
    threads = {main}  # of Cargo: made by clone with CLONE_THREAD from one of its threads
    for pid, _, c in L:
        if pid in threads and (m := re.search(r'^(?:clone3?|<\.\.\. clone3? resumed>)\(?.*= (\d+)', c)) and ('CLONE_THREAD' in c or 'resumed' in c): threads.add(int(m[1]))
    ex = {pid for pid, _, c in L if c.startswith('execve(') and pid != main}; threads -= ex
    last = max(b for pid, b, c in L if pid not in threads and c.startswith('+++ exited')); tail = [(pid, b, c) for pid, b, c in L if b >= last and pid in threads]
    print(f'== {f.name}: {1000*(end - last):.1f} ms from the end of the last other process to the end of Cargo, {len(tail)} lines'); calls = collections.Counter(c.split('(')[0] for _, _, c in tail); print('  ', calls.most_common(14))
    before = {}; gaps = []
    for pid, b, c in tail:
        if pid in before and b - before[pid][0] > .0008: gaps.append((b - before[pid][0], before[pid][0] - last, pid == main, before[pid][1][:130], c[:130]))
        before[pid] = b, c
    for g, at, m, x, y in sorted(gaps, reverse=True)[:14]: print(f'   {1000*g:6.1f} ms at {1000*at:6.1f} {"main" if m else "    "} after {x}\n{"":28}before {y}')
shutil.rmtree(t.target, ignore_errors=True); t.restore()
