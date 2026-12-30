#!/usr/bin/env python3
"""fuzz.py RUSTC [OTHER] [PROGRAMS [FIRST]]: random integer arithmetic, most of it with 128 bits and with constants, which Cranelift simplifies by many rules at higher optimization levels. Each program is compiled with Cranelift at
levels 0 to 3. The compiler must not panic, and the program has to print the same as with LLVM (from OTHER, if RUSTC has none)."""
import concurrent.futures, os, pathlib, random, subprocess, sys, tempfile
RUSTC = sys.argv[1]; OTHER = sys.argv[2] if len(sys.argv) > 2 else RUSTC; N = int(sys.argv[3]) if len(sys.argv) > 3 else 20; FIRST = int(sys.argv[4]) if len(sys.argv) > 4 else 0
INTS = ['u128', 'i128'] * 4 + ['u8', 'i8', 'u16', 'i16', 'u32', 'i32', 'u64', 'i64', 'usize']
bits = lambda t: 64 if t == 'usize' else int(t[1:])
def constant(r, t):
    b = bits(t); x = r.choice([0, 0, 1, 1, 2, 3, 5, 7, 8, 10, 255, 256, 1 << r.randrange(b), (1 << r.randrange(b)) - 1, (1 << b) - 1, (1 << b) - 2, 1 << (b - 1), (1 << (b - 1)) - 1, r.getrandbits(b), ((1 << b) - 1) ^ ((1 << r.randrange(b)) - 1)]) % (1 << b)
    return f'({x if t[0] == "u" or x < 1 << (b - 1) else x - (1 << b)}{t})'.replace(f'(-{1 << (b - 1)}{t})', f'{t}::MIN')
def value(r, t, depth, names):
    """an expression of type t"""
    v = lambda t=t: value(r, t, depth - 1, names)
    if depth <= 0 or r.random() < .08:
        own = [n for n, u in names if u == t]; return r.choice(own) if own and r.random() < .65 else constant(r, t)
    k = r.random(); signed = t[0] == 'i'; b = bits(t)
    if k < .3: return f'{v()}.wrapping_{r.choice(["add", "sub", "mul", "add", "sub"])}({v()})'
    if k < .42: return f'({v()} {r.choice("&|^")} {v()})'
    if k < .5: return f'{v()}.wrapping_{r.choice(["shl", "shr"])}({r.choice([v("u32"), constant(r, "u32"), str(r.randrange(b)) + "u32"])})'
    if k < .54: return f'{v()}.rotate_{r.choice(["left", "right"])}({v("u32")} & 127)'
    if k < .62: return f'{v()}.{r.choice(["min", "max"])}({v()})'
    if k < .68: return f'{v()}.saturating_{r.choice(["add", "sub", "mul"])}({v()})'
    if k < .74: o = r.choice(['add', 'sub', 'mul']); return f'{{ let (x, o) = {v()}.overflowing_{o}({v()}); if o {{ x ^ {constant(r, t)} }} else {{ x }} }}'
    if k < .79: return f'{v()}.wrapping_{r.choice(["div", "rem"])}({v()} | 1)'
    if k < .87: return f'(if {test(r, depth - 1, names)} {{ {v()} }} else {{ {v()} }})'
    if k < .95: u = r.choice(INTS); return f'({v(u)} as {t})'
    if k < .97: return f'(!{v()})'
    if signed: return r.choice([f'{v()}.wrapping_neg()', f'{v()}.wrapping_abs()', f'{v()}.signum()'])
    return r.choice([f'({v()}.{f}() as {t})' for f in ('count_ones', 'leading_zeros', 'trailing_zeros')] + [f'{v()}.swap_bytes()', f'{v()}.reverse_bits()', f'{v()}.abs_diff({v()})', f'{v()}.wrapping_neg()'])
def test(r, depth, names):
    t = r.choice(INTS); v = lambda: value(r, t, depth - 1, names)
    return r.choice([f'{v()} {r.choice(["<", "<=", ">", ">=", "==", "!="])} {v()}'] * 5 + [f'{v()}.checked_{r.choice(["add", "sub", "mul"])}({v()}).is_none()', f'({v()} & {constant(r, t)}) != 0']).replace(' < ', ' < ', 1) if depth > 0 else f'{v()} {r.choice(["<", "==", ">="])} {v()}'
def program(seed):
    r = random.Random(seed); o = ['#![allow(warnings)]', 'use std::hint::black_box as b;']; calls = []
    for i in range(40):
        ts = [r.choice(INTS) for _ in range(3)]; t = r.choice(INTS); names = [(f'a{j}', u) for j, u in enumerate(ts)]
        o.append(f'#[inline(never)] fn f{i}({", ".join(f"{n}: {u}" for n, u in names)}) -> {t} {{ let mut a3 = {value(r, t, 3, names)}; for i in 0..{r.choice([0, 1, 1, 3])}u32 {{ a3 = {value(r, t, r.choice([2, 3, 4]), names + [("a3", t), ("i", "u32")])}; }} {value(r, t, 3, names + [("a3", t)])} }}')
        calls += [f'println!("{i} {{}}", f{i}({", ".join(f"b({constant(r, u)})" for u in ts)}));' for _ in range(12)]
    return '\n'.join(o + ['fn main() {'] + calls + ['}'])
def one(seed, d):
    f = d/f'p{seed}.rs'; f.write_text(program(seed)); wrong = []
    def run(name, rustc, *flags):
        c = subprocess.run([rustc, '--edition=2024', '-Clink-arg=-fuse-ld=mold', *flags, '-o', d/f'{name}{seed}', f], env={**os.environ, 'RUSTC_BOOTSTRAP': '1'}, cwd=d, capture_output=True, text=True)
        if c.returncode: return 'compiler: ' + '\n'.join([l for l in c.stderr.splitlines() if l.startswith(('error', 'Error'))][:3] or [c.stderr[-700:]])[:700]
        p = subprocess.run([d/f'{name}{seed}'], capture_output=True, text=True); (d/f'{name}{seed}').unlink(); return p.stdout + (f'exit {p.returncode}: {p.stderr[-300:]}' if p.returncode else '')
    want = run('llvm', OTHER, '-Zcodegen-backend=llvm', '-Coverflow-checks=off')
    if want.startswith('compiler'): return [f'program {seed}: not even LLVM: {want}']
    for level in '0123':
        got = run(f'c{level}-', RUSTC, '-Zcodegen-backend=cranelift', f'-Copt-level={level}', '-Coverflow-checks=off')
        if got != want: x = next((f'{a!r}, with LLVM {b!r}' for a, b in zip(got.splitlines(), want.splitlines()) if a != b), ''); wrong.append(f'program {seed}, level {level}: ' + (got if got.startswith('compiler') else x))
    return wrong
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp, concurrent.futures.ThreadPoolExecutor(int(os.environ.get('JOBS', os.cpu_count()))) as pool:
    bad = [w for ws in pool.map(lambda s: one(s, pathlib.Path(tmp)), range(FIRST, FIRST + N)) for w in ws]
for w in bad[:20]: print('WRONG', w)
print(f'{N} programs at 4 levels, {len(bad)} wrong'); sys.exit(bool(bad))
