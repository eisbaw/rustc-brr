#!/usr/bin/env python3
"""The table of the README: how many times as fast as the official compiler? speedups.py FILE... (from bench.py run; if a later file has a scenario of a project, it replaces all setups there)"""
import collections, json, statistics, sys
SETUPS = {'stock-clif': 'Official + Cranelift', 'tuned': 'Tuned', 'base+clif': 'Tuned + Cranelift', 'ours+all+best+complete+path': 'Ours', 'ours+all+best+complete+single+clif+path': 'Ours + Cranelift (single-pass)'}  # we no longer use +single
SCENARIOS = {'clean': 'Full build from nothing', 'body': 'Edit inside a function of a library', 'iface': 'Change of the interface of a library'}
times = {}
for f in sys.argv[1:]:
    new = collections.defaultdict(dict)
    for r in map(json.loads, open(f)):
        if r['state'] == 'idle': new[r['project'], r['scenario'], r['setup']][r['round']] = r['seconds']  # while the GPU works, the machine is slower
        else: print('Left out:', r['project'], r['scenario'], r['setup'], f"round {r['round']}, {r['seconds']:.1f} s: {r['state']}", file=sys.stderr)
    again = {k[:2] for k in new}; times = {k: v for k, v in times.items() if k[:2] not in again} | new  # never divide times of different files. In final.jsonl, rounds from 100 on are a second series that ran right after the first
rounds = {len(v) for (p, c, s), v in times.items() if c in SCENARIOS and s in ('stock', *SETUPS)}
print(f'Rounds: {min(rounds)} to {max(rounds)}\n')
def speed(a, b): x = a / b; return f'{x:.1f}x' if round(x, 1) >= 2 else f'{x:.2f}x'
for c, name in SCENARIOS.items():
    print(f'**{name}**\n\n| Project | ' + ' | '.join(SETUPS.values()) + ' |\n| --- |' + ' ---: |' * len(SETUPS))
    for p in ('ripgrep', 'rust-analyzer', 'ruff', 'uv'):
        m = {s: statistics.median(v.values()) for s in ('stock', *SETUPS) if (v := times.get((p, c, s)))}
        if 'stock' not in m: continue
        best = min(m.values()); print(f'| {p} | ' + ' | '.join('-' if s not in m else f'**{speed(m["stock"], m[s])}**' if m[s] == best else speed(m['stock'], m[s]) for s in SETUPS) + ' |')
    print()
