#!/usr/bin/env python3
"""linkonly.py PROJECT,... SETUP ROUNDS FILE: how long does the linker take for the program after an edit in it, and what would less work give?
Builds the program once with SETUP, a version of rustc-brr, and repeats the linker's command that the wrapper has kept, in turns with the changes below. The output is a new file each time, as Cargo
removes the program before a build, or the one of the last round ("old file"). At the end, mold says for each project how long its parts take (--perf)."""
import json, os, pathlib, statistics as st, subprocess, sys, time, bench
MORE = {'now': [], 'no build id': ['-Wl,--build-id=none'], 'old file': [], 'old file, no build id': ['-Wl,--build-id=none'], 'all sections': ['-Wl,--no-gc-sections'], 'packed': ['-Wl,-z,pack-relative-relocs'],
        'no debug info': ['-Wl,--strip-debug'], 'now again': []}  # the last is a control, the one before it a limit: nobody wants that
projects, setup, rounds, out = sys.argv[1:]; gpu = bench.Gpu()
for p in projects.split(','):
    t = bench.Tree(p, setup); [t.do(c) for c in ('clean', 'top', 'top')]; crate = bench.PROJECTS[p][1].replace('-', '_')
    c = max((t.target/'debug').rglob(f'.{crate}*.results/*/command'), key=lambda f: f.stat().st_mtime).read_bytes().rstrip(b'\0').decode().split('\0'); o = c.index('-o') + 1; T = {m: [] for m in MORE}
    def link(m, *more):
        f = pathlib.Path(c[o]).with_name('linkonly-' + m.replace(' ', '-').replace(',', '')); a = [*c[:o], str(f), *c[o + 1:], *MORE[m], *more]
        if not m.startswith('old file'): f.unlink(missing_ok=True)
        os.sync(); b = time.time(); r = subprocess.Popen(a, cwd=t.dir, env=t.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, process_group=0); said = r.communicate()[0]; s = time.time() - b; assert r.returncode == 0, said[-2000:]
        try:
            while True: os.waitpid(-r.pid, 0)  # mold still gives its memory back
        except ChildProcessError: pass
        return s, b, said, f
    def right(f): r = subprocess.run([f, '--version'], capture_output=True, text=True); assert r.returncode == 0 and r.stdout, (f, r)
    for m in MORE: right(link(m)[3])
    for i in range(int(rounds)):
        for m in bench.turns(list(MORE), i, f'linkonly {p}'):
            for _ in range(6):
                gpu.wait('idle', float('inf')); s, b, _, _ = link(m); load, slow = gpu.mean(b, b + s), gpu.latency()
                if gpu.state(load, slow) == 'idle': break
            else: sys.exit('the machine is never idle')
            T[m].append(s); open(out, 'a').write(json.dumps({'project': p, 'change': m, 'round': i, 'seconds': round(s, 4), 'gpu': load, 'latency': slow}) + '\n')
    for m in MORE:
        f = link(m)[3]; right(f); a = T[m]; print(f'{p:14} {m:22} {st.median(a):.3f} s ({min(a):.3f} to {max(a):.3f}), {st.median(a) / st.median(T["now"]) - 1:+6.1%}, faster in {sum(x < y for x, y in zip(a, T["now"]))} of {len(a)}, {f.stat().st_size / 1e6:.0f} MB', flush=True)
    for m in ('now', 'old file, no build id'): print(f'{p}, {m}\n' + link(m, '-Wl,--perf')[2], flush=True)
    for m in MORE: link(m)[3].unlink()
    t.restore(); bench.shutil.rmtree(t.target)
gpu.p.kill()
