#!/usr/bin/env python3
"""Does it matter how the files of the compiler came into the page cache? place.py ORIGINAL COPY RUNS OUT
Six installations with the same content: the original and the copy as they are; a new copy; one that was evicted and read from start to end; one that was evicted and then only used; one that was written through mmap, as linkers do."""
import ctypes, ctypes.util, json, mmap, os, pathlib, random, shutil, statistics as st, subprocess, sys, time
original, copy, runs, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
base = pathlib.Path('tmp/place').resolve(); shutil.rmtree(base, ignore_errors=True); base.mkdir(parents=True)
libc = ctypes.CDLL(None, use_errno=True)
def files(d): return [f for f in d.rglob('*') if f.is_file() and not f.is_symlink()]
def cached(d):
    n = size = 0
    for f in files(d):
        if not (s := f.stat().st_size): continue
        with open(f, 'rb') as h:
            m = mmap.mmap(h.fileno(), s, mmap.MAP_PRIVATE, mmap.PROT_READ | mmap.PROT_WRITE); v = (ctypes.c_ubyte * ((s + 4095)//4096))(); a = ctypes.c_char.from_buffer(m)
            assert libc.mincore(ctypes.c_void_p(ctypes.addressof(a)), ctypes.c_size_t(s), v) == 0, os.strerror(ctypes.get_errno()); n += sum(x & 1 for x in v); size += len(v); del a; m.close()
    return n/size
def evict(d):
    for f in files(d):
        with open(f, 'rb') as h: os.fsync(h.fileno()); os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
def read(d):
    for f in files(d):
        with open(f, 'rb', buffering=0) as h:
            while h.read(1 << 20): pass
def through_mmap(d):
    for f in copy.rglob('*'):
        if f.is_dir() and not f.is_symlink(): (d/f.relative_to(copy)).mkdir(parents=True, exist_ok=True)
    for f in files(copy):
        t = d/f.relative_to(copy); t.parent.mkdir(parents=True, exist_ok=True); data = f.read_bytes()
        with open(t, 'w+b') as h:
            h.truncate(len(data))
            if data:
                m = mmap.mmap(h.fileno(), len(data)); order = list(range(0, len(data), 4096)); random.Random(1).shuffle(order)
                for i in order: m[i:i + 4096] = data[i:i + 4096]
                m.flush(); m.close()
        t.chmod(f.stat().st_mode)
    for f in copy.rglob('*'):
        if f.is_symlink(): t = d/f.relative_to(copy); t.parent.mkdir(parents=True, exist_ok=True); os.path.lexists(t) or t.symlink_to(os.readlink(f))
source = base/'small.rs'; source.write_text('#![no_std]\n' + ''.join(f'#[derive(Clone, Copy, PartialEq, Debug)] pub struct S{i} {{ pub a: u32, pub b: [u8; {i + 1}] }} impl S{i} {{ pub fn f(&self) -> usize {{ self.b.iter().map(|x| *x as usize).sum::<usize>() + self.a as usize }} }}\n' for i in range(20)))
def run(d, what):
    a = [str(d/'rustc/bin/rustc'), *(['-vV'] if what == 'start' else ['--edition=2021', '--crate-type=lib', '--emit=metadata', '-o', str(base/'small.rmeta'), str(source)])]
    b = time.perf_counter(); subprocess.run(a, check=True, stdout=subprocess.DEVNULL, env={'PATH': os.environ['PATH'], 'HOME': os.environ['HOME']}); return time.perf_counter() - b
print('in memory before', {n: f'{cached(p):.0%}' for n, p in (('original', original), ('copy', copy))}, flush=True)  # nothing here reads the original, because that would change how it is in memory
for n in ('new', 'evicted-read', 'evicted-used'): shutil.copytree(copy, base/n, symlinks=True)
through_mmap(base/'mmap'); os.sync(); d = {'original': original, 'copy': copy, **{n: base/n for n in ('new', 'evicted-read', 'evicted-used', 'mmap')}}
for n in d: assert n == 'original' or subprocess.run(['diff', '-r', copy, d[n]]).returncode == 0, n
os.sync()
for n in ('evicted-read', 'evicted-used'): evict(d[n]); print(n, 'after eviction', f'{cached(d[n]):.1%}', flush=True)
read(d['evicted-read'])
for _ in range(3): [run(p, w) for p in d.values() for w in ('start', 'check')]
print('in memory at the start', {n: f'{cached(p):.0%}' for n, p in d.items()}, flush=True)
t = {(n, w): [] for n in d for w in ('start', 'check')}
for i in range(runs):
    for w in ('start', 'check'):
        for n in random.sample(list(d), len(d)): t[n, w].append(run(d[n], w))
print('in memory at the end', {n: f'{cached(p):.0%}' for n, p in d.items()})
for w in ('start', 'check'):
    for n in d: x = t[n, w]; r = t['evicted-read', w]; print(f'{w:6}{n:14}{st.median(x)*1000:8.2f} ms  {st.median(x)/st.median(r):.3f} of evicted-read, slower in {sum(a > b for a, b in zip(x, r))} of {runs}')
with open(out, 'a') as f: f.writelines(json.dumps({'what': w, 'installation': n, 'seconds': [round(s, 5) for s in x]}) + '\n' for (n, w), x in t.items())
shutil.rmtree(base)
