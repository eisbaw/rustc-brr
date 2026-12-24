#!/usr/bin/env python3
"""table.py FILE: the results of bench.py as a Markdown table: median seconds of each setup, and how many times as fast the last setup is as each
other one (median of the ratios within a round, with the lowest and highest). Only runs in the same state of the GPU are compared."""
import collections, json, math, statistics, sys
r = collections.defaultdict(dict); setups = []; left = 0; states = collections.Counter()
for l in open(sys.argv[1]):
    x = json.loads(l); setups += [x['setup']] if x['setup'] not in setups else []; states[x['state']] += 1
    if x['state'] != 'between': r[x['project'], x['scenario'], x['setup']][x['round'], x['state']] = x['seconds']
*others, best = setups; m = statistics.median; every = collections.defaultdict(list)
print('| | ' + ' | '.join(others + ['**' + best + '**']) + ' | ' + ' | '.join(f'against {o}' for o in others) + ' |\n|---|' + '---:|' * (2 * len(others) + 1))
for p, c in dict.fromkeys(k[:2] for k in r):
    row = []
    for o in others:
        q = sorted(r[p, c, o][k] / v for k, v in r[p, c, best].items() if k in r[p, c, o])
        row.append(f'{m(q):.2f}x ({q[0]:.2f}-{q[-1]:.2f})' if q else ''); every[o, c].append(m(q)) if q else None
    print(f'| {p} {c} | ' + ' | '.join(f'{m(r[p, c, s].values()):.2f}' if r[p, c, s] else '' for s in others) + f' | **{m(r[p, c, best].values()):.2f}** | ' + ' | '.join(row) + ' |')
print('\nGeometric mean over the projects:'); g = lambda q: math.exp(statistics.mean(map(math.log, q)))
for c in dict.fromkeys(k[1] for k in r): print(f'  {c:7}' + ''.join(f'  {o} {g(every[o, c]):.2f}x' for o in others if every[o, c]))
print(dict(states))
