#!/usr/bin/env python3
"""The numbers of the README (it has a part of the overview, copied by hand) and the tables of docs/results.md: how many times as fast as the official compiler? The files are from bench.py run.
In each file, all setups took turns, so nothing here compares builds of different series."""
import collections, json, pathlib, statistics, sys
BUILD, CHECK, TESTS, STATE = 'brr.jsonl', 'brr-check.jsonl', 'brr-tests.jsonl', 'brr-state.jsonl'
SETUPS = {'Official + Cranelift': 'stock-clif', 'Tuned': 'tuned', 'Tuned + Cranelift': 'base+clif', 'rustc-brr with LLVM': 'rustc-brr+llvm', 'rustc-brr': 'rustc-brr'}
SCENARIOS = {'clean': 'Full build from nothing', 'first': 'First edit after a full build', 'lines': 'Edit that adds a line in a library', 'body': 'Edit inside a line of a library',
             'iface': 'New function at the end of a library file', 'top': 'Edit in the program itself'}
CHECKS = {'check': '`cargo check` from nothing', 'save': '`cargo check` after an edit inside a line'}
SAME = 1.1  # values within this factor of the best one are bold, too
P = 'ripgrep', 'rust-analyzer', 'ruff', 'uv'
times = collections.defaultdict(list)
for f in (BUILD, CHECK, TESTS, STATE):
    if not (path := pathlib.Path(__file__).parent/'results'/f).exists(): print('Not measured yet:', f, file=sys.stderr); continue
    for r in map(json.loads, open(path)):
        if r['state'] == 'idle': times[f, r['project'], r['scenario'], r['setup']].append(r['seconds'])  # while the GPU works, the machine is slower
        else: print('Left out:', r['project'], r['scenario'], r['setup'], f"round {r['round']}, {r['seconds']:.1f} s: {r['state']}", file=sys.stderr)
def median(*k): return statistics.median(times[k]) if len(times[k]) >= 3 else sys.exit('Fewer than 3 builds in {}: {}, {}, {}'.format(*k))
def show(x): return f'{x:.1f}x' if round(x, 1) >= 2 else f'{x:.2f}x'
def ratio(f, setup, p, c, base='stock'): return median(f, p, c, base) / median(f, p, c, setup)
def table(title, f, c, setups):
    print(f'**{title}**\n\n| Project | ' + ' | '.join(setups) + ' |\n| --- |' + ' ---: |' * len(setups))
    for p in P:
        if not times[f, p, c, 'stock']: print('Not measured:', p, c, file=sys.stderr); continue
        x = [ratio(f, s, p, c) for s in setups.values()]; print(f'| {p} | ' + ' | '.join(f'**{show(v)}**' if v >= max(x) / SAME else show(v) for v in x) + ' |')
    print()
print('**Overview**\n\n| | ' + ' | '.join(P) + ' |\n| --- |' + ' ---: |' * len(P))
for f, c, name in [(BUILD, *x) for x in SCENARIOS.items()] + [(CHECK, *x) for x in CHECKS.items()]:
    print(f'| {name}: **rustc-brr** | ' + ' | '.join(f"**{show(ratio(f, 'rustc-brr', p, c))}**" for p in P) + ' |')
    print('| tuned | ' + ' | '.join(show(ratio(f, 'tuned', p, c)) for p in P) + ' |')
print()
for c, name in SCENARIOS.items(): table(name, BUILD, c, SETUPS)
def compare(title, new, old, form):
    """One setup against another one, not against the official compiler."""
    print(f'**{title}**\n\n| | ' + ' | '.join(P) + ' |\n| --- |' + ' ---: |' * len(P))
    for c, name in SCENARIOS.items(): print(f'| {name} | ' + ' | '.join(form(ratio(BUILD, new, p, c, old)) for p in P) + ' |')
    print()
compare('Time that Cranelift saves in rustc-brr, compared with LLVM', 'rustc-brr', 'rustc-brr+llvm', lambda x: f'{round(100 * (1 - 1 / x))}%')
compare('rustc-brr against "Tuned + Cranelift"', 'rustc-brr', 'base+clif', show)
FEW = {k: SETUPS[k] for k in ('Tuned', 'rustc-brr')}
for f, c, name in (*((CHECK, *x) for x in CHECKS.items()), (TESTS, 'tests', 'Building all tests after an edit')):
    if any(k[0] == f for k in times): table(name, f, c, FEW)
if any(k[0] == STATE for k in times):
    print('**Full build without state for later edits**\n\n| Project | rustc-brr | Time that it saves without the state |\n| --- | ---: | ---: |')
    for p in P:
        if not times[STATE, p, 'clean', 'stock-noinc']: print('Not measured:', p, 'without state', file=sys.stderr)
        else: print(f"| {p} | {show(ratio(STATE, 'rustc-brr+noinc', p, 'clean', 'stock-noinc'))} | {1 - median(STATE, p, 'clean', 'rustc-brr+noinc') / median(STATE, p, 'clean', 'rustc-brr'):.0%} |")
