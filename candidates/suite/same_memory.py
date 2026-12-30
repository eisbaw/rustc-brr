#!/usr/bin/env python3
"""same_memory.py BRR PROJECT CRATE...: peak memory of rustc for single large crates, with and without CG_CLIF_SAME_CODE=off, three times each in turns. Repeats the commands of a build from nothing."""
import os, pathlib, re, shlex, statistics, subprocess, sys, time
brr, project, crates = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), sys.argv[3:]; d = pathlib.Path('mem').resolve(); d.mkdir(exist_ok=True)
b = subprocess.run([brr, 'build', '-vv', '--target-dir', d/'target'], cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); print('build', b.returncode, flush=True)
text = re.sub(r'\x1b\[[0-9;]*m', '', b.stdout); lines = [m.group(1) for m in re.finditer(r'Running `(.*?--crate-name .*?)`$', text, re.M | re.S)]
for crate in crates:
    c = [l for l in lines if f'--crate-name {crate} ' in l and '--crate-type lib' in l]; assert len(c) == 1, (crate, len(c)); words = shlex.split(c[0]); k = next(i for i, w in enumerate(words) if '=' not in w.split('/')[0]); env = dict(w.split('=', 1) for w in words[:k]); cmd = words[k:]
    if cmd[0].endswith('/wrapper'): cmd = cmd[1:]
    peak = {}; cpu = {}
    for n in range(3):
        for name, more in (('once', {}), ('off', {'CG_CLIF_SAME_CODE': 'off'})):
            out = d/f'out-{crate}-{n}-{name}'; out.mkdir(); a = [w if not w.startswith('incremental=') else f'incremental={out}/inc' for w in cmd]; a[a.index('--out-dir') + 1] = str(out)
            p = subprocess.Popen(a, cwd=project, env={**os.environ, **env, **more}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE); err = p.stderr.read(); _, status, u = os.wait4(p.pid, 0); assert status == 0, err[-800:]
            peak.setdefault(name, []).append(u.ru_maxrss / 1024); cpu.setdefault(name, []).append(u.ru_utime + u.ru_stime)
    m = {k: statistics.median(v) for k, v in peak.items()}; print(f'{crate:24} peak MB: once {m["once"]:.0f}, off {m["off"]:.0f}, {m["once"] - m["off"]:+.0f} ({m["once"] / m["off"] - 1:+.1%});', {k: [round(x) for x in v] for k, v in peak.items()}, 'cpu', {k: [round(x, 1) for x in v] for k, v in cpu.items()}, flush=True)
