#!/usr/bin/env python3
"""random_c.py BRR_CC [HISTORIES [FIRST]]: C files that ask for headers in many ways, and random changes between compilations: headers appear, go, change their names or folders, or are replaced by
others of the same size and time. After each step, the object from the front end has to be the one that the compiler writes now. It must not change files that are links to an older object."""
import concurrent.futures, os, pathlib, random, shutil, subprocess, sys, tempfile
FRONT = os.path.abspath(sys.argv[1]); N = int(sys.argv[2]) if len(sys.argv) > 2 else 60; FIRST = int(sys.argv[3]) if len(sys.argv) > 3 else 0
CC = shutil.which('cc'); EMBEDS = '#error yes' in subprocess.run([CC, '-E', '-fdirectives-only', '-x', 'c', '-'], input='#ifdef __has_embed\n#error yes\n#endif', capture_output=True, text=True).stderr
PLACES = ['src', 'i', 'j', 'k', 'k/sub', 'src/deep', 'i/sub', '.']; HEADERS = ['a.h', 'b.h', 'c.h', 'sub/a.h', 'deep/a.h']; count = {'reused': 0, 'compiled': 0}
def body(r, n):
    def part():
        h = r.choice(HEADERS); once = f'I_{n}_' + h.replace('/', '_').replace('.', '_'); v = r.randrange(99999)
        return r.choice([f'#ifndef {once}\n#define {once}\n#if __has_include("{h}")\n#include "{h}"\n#endif\n#endif\n', f'#if __has_include(<{h}>)\nextern int e{v};\n#ifndef L{n}\n#define L{n}\n#include <{h}>\n#endif\n#endif\n',
            f'#define HN "{h}"\n#if __has_include(HN)\n#ifndef M{n}\n#define M{n}\n#include HN\n#endif\n#endif\n#undef HN\n', f'static int v{v} __attribute__((used)) = {v};\n', f'#if __has_include("{h}")\nstatic int h{v} __attribute__((used)) = {v};\n#endif\n',
            f'#ifdef PIC\nstatic int p{v} __attribute__((used)) = {v};\n#endif\n' if r.random() < .3 else '', f'static const char s{v}[] __attribute__((used)) = {{\n#embed "blob.bin"\n}};\n' if EMBEDS and r.random() < .3 else '',
            '#if __has_include_next("a.h")\n#ifndef NX\n#define NX\n#include_next "a.h"\n#endif\n#endif\n' if r.random() < .1 else ''])
    return ''.join(part() for _ in range(r.randrange(1, 4)))
def history(seed, tmp):
    r = random.Random(seed); d = tmp/f'h{seed}'; [(d/x).mkdir(parents=True) for x in ('i', 'j', 'k/sub', 'src/deep', 'out')]; log = []; extra = {}; linked = {}
    def put(p, text): (d/p).parent.mkdir(parents=True, exist_ok=True); (d/p).write_text(text)
    put('src/x.c', 'int f(int x) { return x; }\n' + body(r, 'x')); put('src/y.c', body(r, 'y') + 'int g; const char *file(void) { return __FILE__; }\n'); [put(f'{e}/blob.bin', 'abc') for e in ('src', '.', 'i')]
    for _ in range(r.randrange(2, 6)): put(f'{r.choice(PLACES)}/{r.choice(HEADERS)}', body(r, f'h{r.randrange(9)}'))
    folders = ' '.join(r.sample(['-Ii', '-Ij', '-Ik', '-isystem k', '-I./i', '-isystem j'], r.randrange(4))).split(); calls = d/'calls'; real = d/'cc'; real.write_text(f'#!/bin/sh\necho x >> {calls}\nexec {CC} "$@"\n'); real.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CC', 'BRR_'))} | {'BRR_CC': str(real), 'BRR_CC_DEBUG': '1', 'OUT_DIR': str(d/'out')}
    def change():
        files = [p for p in sorted(d.rglob('*')) if p.suffix in ('.h', '.c', '.bin')]; heads = [p for p in files if p.suffix == '.h']; k = r.randrange(9)
        if k < 2: p = f'{r.choice(PLACES)}/{r.choice(HEADERS)}'; put(p, body(r, f'n{r.randrange(9)}')); return f'write {p}'
        if k == 2 and heads: p = r.choice(heads); p.unlink(); return f'delete {p}'
        if k == 3 and heads: p, q = r.choice(heads), r.choice(heads); p.rename(q); return f'rename {p} {q}'
        if k == 4 and heads: p = r.choice(heads); t = p.stat().st_mtime_ns; p.write_text(p.read_text().replace('1', '2')); r.random() < .7 and os.utime(p, ns=(t, t)); return f'same size {p}, {"the same" if p.stat().st_mtime_ns == t else "a new"} time'
        if k == 5: p = r.choice(files); p.write_text(p.read_text() + ('x' if p.suffix == '.bin' else f'static int z{r.randrange(9**9)} __attribute__((used));\n')); return f'append {p}'
        if k == 6: extra.clear(); extra.update(r.choice([{}, {'CPATH': 'k/sub'}, {'CPATH': 'j'}, {'C_INCLUDE_PATH': 'k'}])); return f'env {extra}'
        if k == 7: q = r.choice(['i/sub', 'k/sub']); shutil.rmtree(d/q, ignore_errors=True); return f'remove {q}'
        q = d/r.choice('ij'); shutil.rmtree(d/'old', ignore_errors=True); q.rename(d/'old'); q.mkdir(); return f'empty {q}'
    for _ in range(14):
        for _ in range(r.choice([0, 0, 1, 1, 2])): log.append(change())
        out = f'out/o{r.randrange(3)}.o'; a = ['-O0', '-g3', '-fPIC', '-w', *folders, *r.choice([[], ['-DPIC']]), '-c', '-o', out, r.choice(['src/x.c'] * 3 + ['src/y.c', './src/x.c'])]
        if r.random() < .3: (d/out).unlink(missing_ok=True)
        if r.random() < .3 and (d/out).exists(): l = d/f'out/l{len(linked)}'; os.link(d/out, l); linked[l] = l.read_bytes()
        run = lambda *c: subprocess.run(c, cwd=d, env=env | extra, capture_output=True, text=True)
        calls.write_text(''); c = run(FRONT, *a); count['compiled' if calls.read_text() else 'reused'] += 1; log.append(f'{" ".join(a)}: {c.returncode}{"" if calls.read_text() else ", reused"}'); got = c.returncode == 0 and (d/out).read_bytes()
        def want(*more): w = run(CC, *a, *more, '-o', 'out/want'); return w.returncode == 0 and (d/'out/want').read_bytes()
        # A file that warns or fails is compiled once more as it is, with -g3.
        if got != want('-g1') and got != want(): return [f'{seed}: another object', *log, c.stderr[-300:]]
        if any(l.read_bytes() != was for l, was in linked.items()): return [f'{seed}: another file has changed', *log]
    return []
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp, concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool: wrong = [w for w in pool.map(lambda s: history(s, pathlib.Path(tmp)), range(FIRST, FIRST + N)) if w]
for w in wrong[:3]: print('WRONG', *w, sep='\n    ')
print(f'{N} histories of C files, {count["reused"]} objects reused and {count["compiled"]} compiled, {len(wrong)} wrong'); print('  wrong are', [w[0] for w in wrong]) if wrong else None; sys.exit(bool(wrong))
