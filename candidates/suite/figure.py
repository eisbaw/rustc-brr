#!/usr/bin/env python3
"""Draws docs/speedups.svg, the figure of the README: figure.py > docs/speedups.svg
A bar is what the tables have: the median time of the official compiler, divided by that of a setup. The line over its end is the widest spread that single builds allow: from the
slowest build of the setup against the fastest of the official compiler, to the reverse. So it always contains the median, and more rounds can only make it wider."""
import collections, json, math, pathlib, statistics, sys
P = 'ripgrep', 'rust-analyzer', 'ruff', 'uv'
SCENARIOS = {'clean': 'Full build from nothing', 'first': 'First edit after a full build', 'body': 'Later edit inside a function', 'iface': 'New public function in a library'}
OLD = 'ours+all+best+complete+clif+again+path'  # rustc-brr before all parts were in one place; only the edits in ruff have a newer series
OFFICIAL = 'readme.jsonl', 'stock'
SETUPS = {'rustc-brr': ('#257de0', lambda p, c: ('macros-ruff.jsonl', 'rustc-brr') if p == 'ruff' and c != 'clean' else ('readme.jsonl', OLD)), 'tuned': ('#8c8c8c', lambda p, c: ('readme.jsonl', 'tuned'))}
INK, GRAY, GRID, FONT = '#191919', '#5f5f5f', '#e7e7e7', "system-ui, -apple-system, 'Segoe UI', sans-serif"
times = collections.defaultdict(list)
for f in {OFFICIAL[0], *(s(p, c)[0] for _, s in SETUPS.values() for p in P for c in SCENARIOS)}:
    for r in map(json.loads, open(pathlib.Path(__file__).parent/'results'/f)):
        if r['state'] == 'idle': times[f, r['setup'], r['project'], r['scenario']].append(r['seconds'])
def spread(source, p, c):
    """median, lowest and highest speed-up"""
    a, b = times[*OFFICIAL, p, c], times[*source, p, c]
    if min(len(a), len(b)) < 3: sys.exit(f'Fewer than 3 builds: {source}, {p}, {c}')
    return statistics.median(a) / statistics.median(b), min(a) / max(b), max(a) / min(b)
def show(x): return f'{x:.1f}x' if round(x, 1) >= 2 else f'{x:.2f}x'
data = {(c, p, n): spread(s(p, c), p, c) for c in SCENARIOS for p in P for n, (_, s) in SETUPS.items()}
rounds = [len(times[*s(p, c), p, c]) for c in SCENARIOS for p in P for _, s in SETUPS.values()]
most = 2 * math.ceil(max(h for _, _, h in data.values()) / 2)
W, LEFT, GAP, TOP, BAR, BAND, HEAD, FOOT = 880, 100, 16, 92, 11, 36, 40, 34  # one panel: names, bars, room for a value
panel = (W - 2 * GAP) / 2; wide = panel - LEFT - 52; high = HEAD + BAND * len(P) + FOOT; H = TOP + high * math.ceil(len(SCENARIOS) / 2) + 30
out = []; text = lambda x, y, s, size=12, fill=INK, more='': out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}"{more}>{s}</text>')
line = lambda x1, y1, x2, y2, c, w=1, more='': out.append(f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"{more}/>')
text(GAP + 8, 32, 'How many times as fast as the official Rust compiler?', 17, INK, ' font-weight="600"'); x = GAP + 8
for n, what in {'rustc-brr': 'rustc-brr', 'tuned': 'tuned: the official compiler with better settings'}.items():
    out.append(f'<rect x="{x}" y="47" width="12" height="12" rx="3" fill="{SETUPS[n][0]}"/>'); text(x + 18, 57.5, what, 12.5); x += 18 + 7 * len(what) + 16
line(x, 53, x + 20, 53, INK, 1.5); line(x, 49, x, 57, INK, 1.5); line(x + 20, 49, x + 20, 57, INK, 1.5); text(x + 27, 57.5, 'spread of single builds', 12.5)
for i, (c, title) in enumerate(SCENARIOS.items()):
    x0 = GAP + panel * (i % 2) + LEFT; y0 = TOP + high * (i // 2); X = lambda v: x0 + wide * v / most; y1 = y0 + HEAD + BAND * len(P)
    text(GAP + panel * (i % 2) + 8, y0 + 12, title, 13.5, INK, ' font-weight="600"')
    for v in range(0, most + 1, 2): line(X(v), y0 + HEAD - 4, X(v), y1, GRID); text(X(v), y1 + 14, f'{v}x' if v else '0', 11, GRAY, ' text-anchor="middle"')
    for k, p in enumerate(P):
        y = y0 + HEAD + BAND * k + (BAND - 2 * BAR - 2) / 2; text(x0 - 9, y + BAR + 5, p, 12.5, INK, ' text-anchor="end"')
        for n, (colour, _) in SETUPS.items():
            m, low, up = data[c, p, n]; e = X(m); out.append(f'<path d="M{x0:.1f} {y:.1f}H{e - 4:.1f}a4 4 0 0 1 4 4v{BAR - 8}a4 4 0 0 1 -4 4H{x0:.1f}z" fill="{colour}"/>'); z = y + BAR / 2
            line(X(low), z, X(up), z, INK, 1.3); line(X(low), z - 3, X(low), z + 3, INK, 1.3); line(X(up), z - 3, X(up), z + 3, INK, 1.3)
            text(X(up) + 6, z + 4, show(m), 11.5 if n == 'tuned' else 12.5, GRAY if n == 'tuned' else INK, '' if n == 'tuned' else ' font-weight="600"'); y += BAR + 2
    line(X(1), y0 + HEAD - 6, X(1), y1, GRAY, 1.5, ' stroke-dasharray="6 4"'); text(X(1) - 4, y0 + HEAD - 10, 'official, 1x', 11, GRAY)
text(GAP + 8, H - 14, f'Medians of {min(rounds)}' + (f' to {max(rounds)}' if max(rounds) > min(rounds) else '') + ' builds each, on a workstation with 20 Arm cores. Longer bars are better.', 11.5, GRAY)
print(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}" role="img" aria-label="Bar charts: speed-up of rustc-brr and of the tuned official compiler, for four projects and {len(SCENARIOS)} kinds of builds. The numbers are in the table of the README.">')
print(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1:.0f}" rx="10" fill="#ffffff" stroke="{GRID}"/>'); print('\n'.join(out)); print('</svg>')
