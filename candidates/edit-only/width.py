"""Is a clean dev build short of cores? Wall time by core count, and how many rustc processes and threads are ready to run."""
import collections, glob, os, pathlib, resource, shutil, statistics, subprocess, threading, time
R = pathlib.Path.home()/'topics/tenfold/ripgrep'; T = '/tmp/eo-width'
def state(pid):
    n = 0
    for s in glob.glob(f'/proc/{pid}/task/*/stat'):
        try: n += open(s).read().rsplit(')', 1)[1].split()[0] == 'R'
        except OSError: pass
    return n
def go(cores, watch=False):
    shutil.rmtree(T, ignore_errors=True); a = resource.getrusage(resource.RUSAGE_CHILDREN); t = time.time()
    p = subprocess.Popen(['taskset', '-c', cores, 'cargo', 'build', '--offline'], cwd=R, env={**os.environ, 'CARGO_TARGET_DIR': T, 'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); seen = []
    while watch and p.poll() is None:
        k = [d for d in os.listdir('/proc') if d.isdigit()]; c = 0; run = 0
        for d in k:
            try:
                if open(f'/proc/{d}/comm').read().strip() in ('rustc', 'ld', 'mold', 'cc1', 'cc', 'build-script-bu'): c += 1; run += state(d)
            except OSError: pass
        seen.append((c, run)); time.sleep(0.02)
    assert p.wait() == 0; w = time.time() - t; b = resource.getrusage(resource.RUSAGE_CHILDREN)
    return w, b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime, seen
go('0-19')
for name, c in (('20 cores', '0-19'), ('10 fast', '5-9,15-19'), ('5 fast', '5-9'), ('2 fast', '5,6')):
    x = [go(c) for _ in range(3 if c != '5,6' else 1)]; w = statistics.median(i[0] for i in x); cpu = statistics.median(i[1] for i in x)
    print(f'{name:9} wall {w:5.2f} s  CPU {cpu:5.1f} s  average cores busy {cpu / w:4.1f}', flush=True)
w, cpu, s = go('0-19', True); n = len(s)
print(f'sampled build {w:.2f} s: share of time with at most N threads ready:', ' '.join(f'{k}:{100*sum(r <= k for _, r in s)/n:.0f}%' for k in (1, 2, 4, 8, 16, 20, 32)), '| compiler processes alive, median', statistics.median(c for c, _ in s), 'max', max(c for c, _ in s))
shutil.rmtree(T)
