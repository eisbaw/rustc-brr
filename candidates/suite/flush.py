"""flush.py PROJECT,... SETUP ROUNDS [FILE]: full builds with and without a helper that makes the kernel write files to the disk early. They take turns (H-9518d1a1: it makes them slower)."""
import json, multiprocessing, os, pathlib, random, sys, time
import bench
def vm(): return {k: int(v) for k, v in (l.split() for l in open('/proc/vmstat')) if k in ('nr_dirtied', 'nr_written')}
def helper(stop):
    f = os.open(bench.TARGETS, os.O_RDONLY); import ctypes; c = ctypes.CDLL(None)
    while not stop.is_set(): c.syncfs(f); time.sleep(.3)
if __name__ == '__main__':
    G = bench.Gpu(); trees = {p: bench.Tree(p, sys.argv[2]) for p in sys.argv[1].split(',')}; out = open(sys.argv[4], 'a') if len(sys.argv) > 4 else None
    for i in range(int(sys.argv[3])):
        for p, t in trees.items():
            for early in random.Random(f'flush {i} {p}').sample([False, True], 2):
                os.sync(); G.wait('idle', float('inf')); a = vm(); stop = multiprocessing.Event(); h = multiprocessing.Process(target=helper, args=(stop,))
                if early: h.start()
                w = t.do('clean'); b = vm()
                if early: stop.set(); h.join()
                r = {'project': p, 'round': i, 'early': early, 'seconds': round(w, 2), 'cpu': round(t.cpu, 1), 'stalls': t.stalls, 'gpu': G.mean(*t.window), 'dirtied': (b['nr_dirtied'] - a['nr_dirtied']) * 4096 // 10**6, 'written': (b['nr_written'] - a['nr_written']) * 4096 // 10**6}
                print(r, flush=True); out and print(json.dumps(r), file=out, flush=True); t.leave()
