#!/usr/bin/env python3
"""memory.py PROJECT,... SETUP,... ROUNDS [FILE]: how much memory does a full build need? The largest single process, and the most memory that all programs of the machine
had at once (AnonPages, read 50 times a second), less what they had before. Setups take turns."""
import json, multiprocessing, os, random, resource, statistics as st, sys, time
import bench
def anon(): return next(int(l.split()[1]) for l in open('/proc/meminfo') if l.startswith('AnonPages')) // 1024
def watch(stop, top):
    while not stop.is_set(): top.value = max(top.value, anon()); time.sleep(.02)
def build(q, project, setup): bench.Tree(project, setup).do('clean'); q.put(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024)  # a new process each time, as this number never falls
if __name__ == '__main__':
    P, S, n = sys.argv[1].split(','), sys.argv[2].split(','), int(sys.argv[3]); out = open(sys.argv[4], 'a') if len(sys.argv) > 4 else None; T = {}
    for i in range(n):
        for p in P:
            for s in random.Random(f'{i} {p}').sample(S, len(S)):
                a = anon(); stop, top, q = multiprocessing.Event(), multiprocessing.Value('l', 0), multiprocessing.Queue(); w = multiprocessing.Process(target=watch, args=(stop, top)); b = multiprocessing.Process(target=build, args=(q, p, s))
                w.start(); b.start(); b.join(); stop.set(); w.join(); assert b.exitcode == 0, f'{p}, {s}: the build failed'; one = q.get(); r = {'project': p, 'setup': s, 'round': i, 'largest': one, 'all': top.value - a}; T.setdefault((p, s), []).append(r)
                print(r, flush=True); out and print(json.dumps(r), file=out, flush=True)
    for (p, s), v in T.items(): print(f'{p:14} largest process {st.median(r["largest"] for r in v):6.0f} MB, all together {st.median(r["all"] for r in v):6.0f} MB  {s}')
