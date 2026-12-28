#!/usr/bin/env python3
"""exitwatch.py PROJECT,... SETUP ROUNDS OUT: how long do the programs of a build take to go away after their work is done? Needs exitprobe.so in tmp/."""
import collections, json, os, pathlib, select, socket, statistics as st, sys, threading, time, bench
projects, setup, rounds, out = sys.argv[1:]; probe = pathlib.Path('tmp/exitprobe.so').resolve(); path = str(pathlib.Path('tmp/exit.sock').resolve()); pathlib.Path(path).unlink(missing_ok=True)
seen = []; server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); server.bind(path); server.listen(512)
def one(c):
    pid = int(c.recv(64)); fd = os.pidfd_open(pid); a = open(f'/proc/{pid}/cmdline', 'rb').read().split(b'\0'); a = [x.decode(errors='replace') for x in a]
    hwm = next(int(l.split()[1]) for l in open(f'/proc/{pid}/status') if l.startswith('VmRSS')); crate = a[a.index('--crate-name') + 1] if '--crate-name' in a else ''
    c.send(b'x'); t = c.recv(64); p = select.poll(); p.register(fd, select.POLLIN); p.poll(); e = time.monotonic_ns(); os.close(fd); c.close()
    if t: seen.append((pathlib.Path(a[0]).name, crate, hwm // 1024, int(t), e))
def serve():
    while True: threading.Thread(target=one, args=(server.accept()[0],), daemon=True).start()
threading.Thread(target=serve, daemon=True).start()
for p in projects.split(','):
    t = bench.Tree(p, setup); t.do('clean'); [t.do(c) for c in ('body', 'save', 'body', 'save')]; t.env.update(LD_PRELOAD=str(probe), EXITPROBE=path)
    for c in ('body', 'save'):
        d = collections.defaultdict(list); total = []
        for i in range(int(rounds)):
            seen.clear(); s = t.do(c); s = s[0] if isinstance(s, tuple) else s; time.sleep(.5); total.append(s); rows = sorted(seen, key=lambda r: r[3]); end = max(r[4] for r in rows if r[0].startswith('cargo'))
            for n, crate, m, a, e in rows: d[n, crate].append(((e - a)/1e6, m, (end - a)/1e6))
            open(out, 'a').write(json.dumps({'project': p, 'scenario': c, 'round': i, 'seconds': s, 'programs': [{'name': n, 'crate': k, 'mb': m, 'ms': round((e - a)/1e6, 2), 'before_end_ms': round((end - a)/1e6, 1)} for n, k, m, a, e in rows]}) + '\n')
        print(f'{p} {c}: {st.median(total):.3f} s')
        for (n, crate), r in sorted(d.items(), key=lambda x: -st.median(y[2] for y in x[1])): print(f'   {n:10}{crate:34}{st.median(y[1] for y in r):6.0f} MB  gone after {st.median(y[0] for y in r):7.2f} ms, work done {st.median(y[2] for y in r):7.0f} ms before the end of the build, in {len(r)} builds')
        sys.stdout.flush()
    t.restore(); bench.shutil.rmtree(t.target)
