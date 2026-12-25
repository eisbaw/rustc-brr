#!/usr/bin/env python3
"""The tables of the README: how many times as fast as the official compiler? The files are from bench.py run. Each setup is compared with the official compiler in the same file"""
import collections, json, pathlib, statistics, sys
FIRST, LATER, STATE = 'final.jsonl', 'allocators.jsonl', 'state.jsonl'
SETUPS = {'Official + Cranelift': (FIRST, 'stock-clif'), 'Tuned': (FIRST, 'tuned'), 'Tuned + Cranelift': (FIRST, 'base+clif'), 'Ours': (FIRST, 'ours+all+best+complete+path'),
    'Ours + Cranelift': (LATER, 'v-slots+all+best+complete+clif+path')}
SCENARIOS = {'clean': 'Full build from nothing', 'body': 'Edit inside a function of a library', 'iface': 'Change of the interface of a library'}
SAME = 1.1  # a setup that is in both files differs by up to 9% between them
times = collections.defaultdict(list)
for f in (FIRST, LATER, STATE):
    for r in map(json.loads, open(pathlib.Path(__file__).parent/'results'/f)):
        if r['state'] == 'idle': times[f, r['project'], r['scenario'], r['setup']].append(r['seconds'])  # while the GPU works, the machine is slower
        else: print('Left out:', r['project'], r['scenario'], r['setup'], f"round {r['round']}, {r['seconds']:.1f} s: {r['state']}", file=sys.stderr)
def median(*k): return statistics.median(times[k]) if len(times[k]) >= 3 else sys.exit('Fewer than 3 builds in {}: {}, {}, {}'.format(*k))
def show(x): return f'{x:.1f}x' if round(x, 1) >= 2 else f'{x:.2f}x'
for c, name in SCENARIOS.items():
    print(f'**{name}**\n\n| Project | ' + ' | '.join(SETUPS) + ' |\n| --- |' + ' ---: |' * len(SETUPS))
    for p in ('ripgrep', 'rust-analyzer', 'ruff', 'uv'):
        x = [median(f, p, c, 'stock') / median(f, p, c, s) for f, s in SETUPS.values()]
        print(f'| {p} | ' + ' | '.join(f'**{show(v)}**' if v >= max(x) / SAME else show(v) for v in x) + ' |')
    print()
X = 'ours+all+best+complete+clif'  # with and without CARGO_INCREMENTAL=0
print('**Full build without state for later edits**\n\n| Project | Ours + Cranelift | Time that this setup saves without the state |\n| --- | ---: | ---: |')
for p in ('rust-analyzer', 'ruff', 'uv'):
    official, ours, with_state = (median(STATE, p, 'clean', s) for s in ('stock-noinc', f'{X}+noinc+path', f'{X}+path')); print(f'| {p} | {show(official / ours)} | {1 - ours / with_state:.0%} |')
