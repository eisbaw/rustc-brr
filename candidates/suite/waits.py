#!/usr/bin/env python3
"""What waits for memory in a test build after an edit? waits.py PROJECTS SETUPS ROUNDS: what the kernel counted during each build, and how many linkers and compilers ran at once."""
import sys, os, time, threading, json, collections, statistics, pathlib
sys.argv, args = [sys.argv[0]], sys.argv[1:]
import bench
KEYS = 'allocstall_normal allocstall_movable allocstall_dma32 compact_stall compact_fail compact_success pgsteal_direct pgsteal_kswapd pgscan_direct pswpin pswpout workingset_refault_file workingset_refault_anon thp_fault_alloc thp_fault_fallback pgpgin pgpgout'.split()
def vm(): d = dict(l.split() for l in open('/proc/vmstat')); return {k: int(d.get(k, 0)) for k in KEYS}
def look():
    n = collections.Counter(); rss = collections.Counter()
    for p in os.listdir('/proc'):
        if p.isdigit():
            try: c = open(f'/proc/{p}/comm').read().strip(); m = open(f'/proc/{p}/statm').read().split()
            except (FileNotFoundError, ProcessLookupError, IndexError): continue
            c = 'mold' if 'mold' in c else c
            if c in ('mold', 'rustc', 'wrapper', 'cc', 'cargo'): n[c] += 1; rss[c] += (int(m[1]) - int(m[2])) * 4096 / 1e9  # without files
    a = next(int(l.split()[1]) for l in open('/proc/meminfo') if l.startswith('MemAvailable')) / 1e6
    return n, rss, a
class Tree(bench.Tree):
    def cargo(s, what, target):
        a = vm(); seen = []; stop = threading.Event()
        def watch():
            while not stop.is_set(): seen.append((time.time(), *look())); time.sleep(.05)
        t = threading.Thread(target=watch); t.start()
        try: w = super().cargo(what, target)
        finally: stop.set(); t.join()
        b = vm(); s.seen = {k: b[k] - a[k] for k in KEYS}; s.peak = {c: (max(n[c] for _, n, _, _ in seen), round(max(r[c] for _, _, r, _ in seen), 1)) for c in ('mold', 'rustc', 'wrapper')}; s.low = min(x[3] for x in seen); return w
trees = {(p, s): Tree(p, s) for p in args[0].split(',') for s in args[1].split(',')}
bench.forget(bench.TARGETS)
for i in range(int(args[2])):
    for (p, s), t in list(trees.items())[::1 if i % 2 else -1]:
        os.sync(); w = t.do('tests'); print(json.dumps({'project': p, 'setup': s, 'round': i, 'seconds': round(w, 2), 'cpu': round(t.cpu), 'stalls': t.stalls, 'peak': t.peak, 'low': round(t.low, 1), **{k: v for k, v in t.seen.items() if v}}), flush=True); t.leave()
for (p, s), t in trees.items():
    d = pathlib.Path(str(t.target) + '-tests')/'debug'; x = [f.stat() for f in bench.files(d) if os.access(f, os.X_OK) and not f.suffix]; x = {f.st_ino: f.st_size for f in x}.values(); print(p, s, f'{len(x)} programs, {sum(x) / 1e9:.1f} GB, largest {max(x, default=0) / 1e6:.0f} MB')
