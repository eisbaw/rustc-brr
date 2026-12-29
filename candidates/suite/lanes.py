#!/usr/bin/env python3
"""lanes.py: how many threads of a compiler run at each moment of a full build, and in which phases?
lanes.py record PROJECT SETUP CRATE,... OUT: builds PROJECT from nothing with SETUP (one of rustc-brr) and writes OUT/CRATE.json for each crate. For that, this file stands before the wrapper (LANES=OUT, LANES_CRATES).
lanes.py show FILE [STEP]: a line for each STEP seconds (0.1): running threads of the crate, busy cores of the whole machine, and the phases that take up most of the step."""
import json, os, re, subprocess, sys, threading, time
def children(pid):
    todo, seen = [pid], []
    while todo:
        p = todo.pop(); seen.append(p)
        try:
            for t in os.listdir(f'/proc/{p}/task'): todo += [int(c) for c in open(f'/proc/{p}/task/{t}/children').read().split()]
        except OSError: pass
    return seen
def busy():
    f = [int(x) for x in open('/proc/stat').readline().split()[1:9]]
    return sum(f) - f[3] - f[4], sum(f)
def wrap(real, args, out):
    began = time.time(); p = subprocess.Popen([real, *args, '-Ztime-passes'], stderr=subprocess.PIPE); samples, phases = [], []
    def sample():
        ids, n, before = [], 0, busy(); cores = os.cpu_count()
        while p.poll() is None:
            if n % 5 == 0: ids = children(p.pid)
            n += 1; running = 0
            for i in ids:
                try:
                    for t in os.listdir(f'/proc/{i}/task'):
                        with open(f'/proc/{i}/task/{t}/stat') as f: running += f.read().rsplit(')', 1)[1].split()[0] == 'R'
                except OSError: pass
            now = busy(); all_ = now[1] - before[1]; samples.append((round(time.time() - began, 3), running, round(cores * (now[0] - before[0]) / all_, 1) if all_ else None)); before = now; time.sleep(.02)
    s = threading.Thread(target=sample, daemon=True); s.start()
    for l in p.stderr:
        m = re.match(rb'time:\s+([\d.]+);.*\t(\S.*)$', l)
        if m: phases.append((round(time.time() - began, 3), float(m[1]), m[2].decode().strip()))
        else: sys.stderr.buffer.write(l); sys.stderr.buffer.flush()
    code = p.wait(); s.join(); json.dump({'args': args, 'began': began, 'samples': samples, 'phases': phases}, open(out, 'w')); sys.exit(code)
def record(project, setup, crates, out):
    import pathlib, shutil, bench
    out = pathlib.Path(out).resolve(); out.mkdir(parents=True, exist_ok=True); env, args = bench.SETUPS[setup]; brr = pathlib.Path(env['BENCH_CARGO']).resolve().parent; d = bench.B/'brr-lanes'; shutil.rmtree(d, ignore_errors=True); d.mkdir()
    for f in brr.iterdir(): (d/('real-wrapper' if f.name == 'wrapper' else f.name)).symlink_to(f.resolve())
    (d/'wrapper').write_text(f'#!/bin/sh\nn=; for a in "$@"; do [ "$l" = --crate-name ] && n=$a && break; l=$a; done\ncase "{"".join("," + c for c in crates.split(","))}," in *,"$n",*) [ -z "$n" ] || exec python3 {os.path.abspath(__file__)} wrap {d}/real-wrapper {out}/$n.json "$@";; esac\nexec {d}/real-wrapper "$@"\n'); (d/'wrapper').chmod(0o755)
    (d/'brr').unlink(); shutil.copy(brr/'brr', d/'brr'); bench.SETUPS['lanes'] = ({**env, 'BENCH_CARGO': str(d/'brr')}, args)
    t = bench.Tree(project, 'lanes'); w = t.do('clean'); t.leave(); print(f'{project}: {w:.2f} s, {t.cpu:.0f} s of processor time', flush=True)
def show(file, step=.1):
    r = json.load(open(file)); end = r['samples'][-1][0]; print(f"{file}: {end:.2f} s, on average {sum(s[1] for s in r['samples'])/len(r['samples']):.1f} running threads")
    spans = sorted((e - d, e, n) for e, d, n in r['phases']); t = 0
    while t < end:
        s = [x for x in r['samples'] if t <= x[0] < t + step]; a = sorted(((min(e, t + step) - max(b, t), b, e, n) for b, e, n in spans if min(e, t + step) - max(b, t) > step * .3 and n != 'total'), key=lambda x: x[2] - x[1])
        if s: n = sum(x[1] for x in s) / len(s); print(f"{t:6.2f}  {n:4.1f} {'#' * round(n):22} {sum(x[2] or 0 for x in s)/len(s):5.1f}  {', '.join(x[3] for x in a[:4])}")
        t += step
if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'wrap': wrap(a[1], a[3:], a[2])
    elif a[0] == 'show': show(a[1], float(a[2]) if len(a) > 2 else .1)
    else: record(*a[1:5])
