"""What a build after an edit waits for. Usage: path.py PROJECT SETUP SCENARIO  (after bench.py has built the target)"""
import json, pathlib, re, subprocess, sys, os
sys.argv, (p, s, c) = sys.argv[:1], sys.argv[1:4]; sys.path.insert(0, str(pathlib.Path(__file__).parent)); import bench
t = bench.Tree(p, s)
if not (t.target/'debug'/t.program).exists(): t.cargo('build', t.target)
t.do('body'); mark = t.edit(t.top if c == 'top' else t.lib, c == 'iface'); t.args = [*t.args, '--timings']; w = t.cargo('build', t.target); t.proven(mark); t.args = t.args[:-1]
h = max((t.target/'cargo-timings').glob('*.html'), key=lambda f: f.stat().st_mtime).read_text(); U = [u for u in json.loads(re.search(r'UNIT_DATA = (\[.*?\]);\n', h, re.S).group(1)) if u['duration'] > 0]
U.sort(key=lambda u: u['start']); print(f'{p}, {s}, {c}: {w:.2f} s, {len(U)} units compiled')
for u in U:
    sec = {k: v for k, v in (u.get('sections') or [])}; m = sec.get('codegen', {}).get('start'); print(f"  {u['start']:6.2f} {' ' * int(u['start'] * 8)}{'#' * max(1, int((m or u['duration']) * 8))}{'-' * int((u['duration'] - (m or u['duration'])) * 8)} {u['name']}{u['target'] if 'bin' in u['target'] else ''} {u['duration']:.2f}" + (f' (metadata after {m:.2f})' if m else ''))
t.restore()
