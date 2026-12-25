#!/usr/bin/env python3
"""The tables of the README (the overview comes first) and of docs/results.md: how many times as fast as the official compiler? The files are from bench.py run. Each setup is compared with the official compiler in the same file"""
import collections, json, pathlib, statistics, sys
FIRST, LATER, STATE = 'final.jsonl', 'readme.jsonl', 'state.jsonl'
SETUPS = {'Official + Cranelift': (FIRST, 'stock-clif'), 'Tuned': (LATER, 'tuned'), 'Tuned + Cranelift': (FIRST, 'base+clif'), 'Ours': (LATER, 'ours+all+best+complete+again+path'),
    'Ours + Cranelift': (LATER, 'ours+all+best+complete+clif+again+path')}
SCENARIOS = {'clean': 'Full build from nothing', 'body': 'Edit inside a function of a library', 'iface': 'Change of the interface of a library'}
SAME = 1.1  # values within this factor of the best one are bold, too
times = collections.defaultdict(list)
for f in (FIRST, LATER, STATE):
    for r in map(json.loads, open(pathlib.Path(__file__).parent/'results'/f)):
        if r['state'] == 'idle': times[f, r['project'], r['scenario'], r['setup']].append(r['seconds'])  # while the GPU works, the machine is slower
        else: print('Left out:', r['project'], r['scenario'], r['setup'], f"round {r['round']}, {r['seconds']:.1f} s: {r['state']}", file=sys.stderr)
def median(*k): return statistics.median(times[k]) if len(times[k]) >= 3 else sys.exit('Fewer than 3 builds in {}: {}, {}, {}'.format(*k))
def show(x): return f'{x:.1f}x' if round(x, 1) >= 2 else f'{x:.2f}x'
P = 'ripgrep', 'rust-analyzer', 'ruff', 'uv'
def ratio(setup, p, c): f, s = SETUPS[setup]; return median(f, p, c, 'stock') / median(f, p, c, s)
print('**Overview**\n\n| | ' + ' | '.join(P) + ' |\n| --- |' + ' ---: |' * len(P))
for c, name in {'clean': 'Full build from nothing', 'first': 'First edit after a full build', 'body': 'Later edits inside a function of a library', 'iface': 'New public function in a library'}.items():
    print(f'| **{name}** | ' + ' | '.join(f"**{show(ratio('Ours + Cranelift', p, c))}**" for p in P) + ' |')
    print('| best without our work | ' + ' | '.join(show(max(ratio(s, p, c) for s in SETUPS if not s.startswith('Ours'))) for p in P) + ' |')
print()
for c, name in SCENARIOS.items():
    print(f'**{name}**\n\n| Project | ' + ' | '.join(SETUPS) + ' |\n| --- |' + ' ---: |' * len(SETUPS))
    for p in P:
        x = [ratio(s, p, c) for s in SETUPS]
        print(f'| {p} | ' + ' | '.join(f'**{show(v)}**' if v >= max(x) / SAME else show(v) for v in x) + ' |')
    print()
X = 'ours+all+best+complete+clif'  # with and without CARGO_INCREMENTAL=0
print('**Full build without state for later edits**\n\n| Project | Ours + Cranelift | Time that this setup saves without the state |\n| --- | ---: | ---: |')
for p in ('rust-analyzer', 'ruff', 'uv'):
    official, ours, with_state = (median(STATE, p, 'clean', s) for s in ('stock-noinc', f'{X}+noinc+path', f'{X}+path')); print(f'| {p} | {show(official / ours)} | {1 - ours / with_state:.0%} |')
