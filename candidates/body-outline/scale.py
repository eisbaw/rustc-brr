"""Same compiler, same source copied N times: time without process start or device init, GPU against all CPU cores."""
import os, pathlib, shutil, statistics, struct, subprocess, sys
H = pathlib.Path.home()/'topics/tenfold'; T = pathlib.Path('/tmp/eo-scale'); shutil.rmtree(T, ignore_errors=True)
S = sorted((H/'src/fiat-crypto-0.3.0/src').glob('*_*.rs')); os.environ['CUDA_DEVICE_MAX_CONNECTIONS'] = '1'
def run(w, files, pin=None):
    fd = os.memfd_create('r'); os.ftruncate(fd, 256 << 20); r, p = os.pipe(); os.set_inheritable(fd, True); os.set_inheritable(p, True)
    c = ([] if not pin else ['taskset', '-c', pin]) + [str(H/'bin'/w), str(fd), str(p), 'probe', '9', '1', *files]
    e = subprocess.run(c, close_fds=False, capture_output=True, text=True, timeout=60); os.close(p); ok = os.read(r, 1); os.close(r)
    if not ok: os.close(fd); return e.stderr.strip()[-120:]
    h = os.pread(fd, 72, 0); os.close(fd); fns, tok = struct.unpack_from('<II', h, 4); t = struct.unpack_from('<6f', h, 32); return fns, tok, t
for n in (1, 2, 4, 8, 12):
    d = T/str(n); d.mkdir(parents=True); files = []
    for k in range(n):
        for s in S: q = d/f'c{k}{s.name}'; shutil.copy(s, q); files.append(str(q))
    size = sum(os.path.getsize(f) for f in files) / 1e6; out = []
    for name, w, pin in (('GPU', 'gpu', None), ('CPU 20', 'flat', None), ('CPU 10 fast', 'flat', '5-9,15-19'), ('CPU 1', 'flat', '7')):
        rs = [run(w, files, pin) for _ in range(2 if name == 'CPU 1' else 6)]
        if isinstance(rs[0], str): out.append(f'{name}: {rs[0]}'); continue
        work = [r[2][4] - r[2][1] for r in rs[1:]]; tot = [r[2][5] for r in rs[1:]]
        parts = [statistics.median(r[2][i] - r[2][i - 1] for r in rs[1:]) for i in (1, 2, 3, 4, 5)]
        out.append(f'{name}: compile {statistics.median(work):.1f} ms (lex {parts[1]:.1f} front {parts[2]:.1f} back {parts[3]:.1f}) init {parts[0]:.0f} total {statistics.median(tot):.0f}'); m = rs[0]
    print(f'x{n} {size:.0f} MB, {m[0]} functions, {m[1]} tokens\n   ' + '\n   '.join(out), flush=True)
shutil.rmtree(T)
