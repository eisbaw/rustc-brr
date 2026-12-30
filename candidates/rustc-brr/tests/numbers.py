#!/usr/bin/env python3
"""Do programs from Cranelift calculate like those from LLVM? numbers.py RUSTC [OTHER]; needs mold in PATH. OTHER compiles with LLVM, if RUSTC cannot
Casts from all types of numbers to integers, and arithmetic, comparisons and rounding for all but f16 and f128, at the ends of their ranges, with NaN and infinity. rustc 1.101 had one fault: casts to i128 did not saturate
if the program was linked with mold. It then takes __fixdfti from libgcc_s, which does not do that, and not the one of compiler_builtins. So both ways to link are tried.
The optimization levels are tried, too, and arithmetic with a constant on one side: Cranelift made `umin` of 0u128.saturating_sub(x), which it cannot compile."""
import os, pathlib, subprocess, sys, tempfile
RUSTC, OTHER = (pathlib.Path(sys.argv[i]).resolve() for i in (1, -1)); INTS = [s + n for s in 'iu' for n in ('8', '16', '32', '64', '128', 'size')]; WIDE = 'i64', 'u64', 'i128', 'u128'
o = ['#![feature(f16, f128)]', '#![allow(overflowing_literals)]', 'use std::hint::black_box as b;', 'fn main() {']
def each(t, values, name='{v:?}'): o.append(f'  {{ type T = {t}; for v in [{", ".join(values)}] {{ let n = format!("{t} {name}");')
def show(*what): o.extend(f'    println!("{{n}} {w.replace("{", "{{").replace("}", "}}")} = {{:?}}", {w});' for w in what)
# Every power of two at which a type ends, and what is next to it
EDGES = [f'{s}{2**p}.0' for p in (7, 8, 15, 16, 31, 32, 63, 64) for s in ('', '-')] + [f'T::powi(2.0, {p}) * {s}' for p in (127, 128) for s in ('1.0', '-1.0')]
EDGES = [w for e in EDGES for w in (e, f'T::next_up({e})', f'T::next_down({e})', f'{e} + 0.5', f'{e} - 0.5')]
SMALL = ['0.0', '-0.0', '0.5', '-0.5', '0.99', '-0.99', '1.5', '-1.5', '2.5', '126.9', '-128.9', '255.9', '1e30', '-1e30', 'T::MAX', 'T::MIN', 'T::INFINITY', 'T::NEG_INFINITY', 'T::NAN', '-T::NAN', 'T::MIN_POSITIVE', 'T::EPSILON']
for t in 'f32', 'f64':
    each(t, SMALL + EDGES); show(*(f'b(v) as {i}' for i in INTS)); o.append('    if !v.is_nan() {')  # the bits of a NaN are not specified
    show('(b(v) as f32).to_bits()', '(b(v) as f64).to_bits()', *(f'b(v).{f}().to_bits()' for f in 'round trunc ceil floor round_ties_even sqrt abs fract'.split())); o.append('    }')
    o.append(f'    for w in [0.0, 1.0, -3.5, T::NAN, T::INFINITY, T::NEG_INFINITY] {{ let n = format!("{{n}} {{w:?}}");')
    show('b(v).min(b(w)) + 0.0', 'b(v).max(b(w)) + 0.0', '(b(v) < b(w), b(v) <= b(w), b(v) > b(w), b(v) >= b(w), b(v) == b(w), b(v) != b(w))', 'b(v).partial_cmp(&b(w))', 'b(v) % b(w)', 'b(v) / b(w)', 'b(v).mul_add(b(w), 1.0)'); o.append('  } } }')
for t, values in ('f128', SMALL + [e for e in EDGES if 'powi' not in e] + [w for p in (127, 128) for e in (f'{2**p}.0', f'-{2**p}.0') for w in (e, f'T::next_up({e})', f'T::next_down({e})')]), ('f16', '0.0 -0.5 1.5 127.5 -129.0 256.0 32768.0 T::MAX T::MIN T::INFINITY T::NEG_INFINITY T::NAN'.split()):
    each(t, values, '{:x}'); o[-1] = o[-1][:-2] + ', v.to_bits());'; show(*(f'b(v) as {i}' for i in INTS)); o.append('  } }')
for t in INTS:
    each(t, ['0', '1', '2', '7', '63', '100', 'T::MAX', 'T::MAX - 1', 'T::MAX / 2', 'T::MAX / 2 + 1', 'T::MIN', 'T::MIN + 1', 'T::MAX / 3 * 2', '(0 as T).wrapping_sub(5)'])
    show(*(f'b(v) as {i}' for i in INTS), '(b(v) as f32).to_bits()', '(b(v) as f64).to_bits()', '(b(v).count_ones(), b(v).leading_zeros(), b(v).trailing_zeros(), b(v).swap_bytes(), b(v).reverse_bits())')
    o.append('    for w in [0, 1, 3, 7, 8, T::MAX, T::MIN, (0 as T).wrapping_sub(1), T::MAX / 5] { let n = format!("{n} {w:?}");')
    show(*(f'b(v).overflowing_{f}(b(w))' for f in ('add', 'sub', 'mul')), *(f'b(v).checked_{f}(b(w))' for f in ('div', 'rem')), *(f'b(v).saturating_{f}(b(w))' for f in ('add', 'sub', 'mul')),
         *(f'b(v).checked_{f}(b(w) as u32)' for f in ('shl', 'shr')), *(f'b(v).rotate_{f}(b(w) as u32 & 127)' for f in ('left', 'right')), 'b(v).cmp(&b(w))'); o.append('    }')
    for c in ('0', '1', 'T::MAX', 'T::MIN', '!0', 'T::MAX / 3'):  # not through black_box, so Cranelift sees the constant
        both = [e.replace('L', l).replace('R', r) for e in ('T::saturating_add(L, R)', 'T::saturating_sub(L, R)', 'T::saturating_mul(L, R)', 'T::overflowing_add(L, R)', 'T::overflowing_sub(L, R)', 'T::min(L, R)', 'T::max(L, R)', 'T::abs_diff(L, R)', 'T::checked_add(L, R)', 'T::checked_sub(L, R)',
            'if L < R { L } else { R }', 'if L <= R { R } else { L }', '(L < R, L == R, L > R)', 'L & R | !L') for l, r in ((c, 'b(v)'), ('b(v)', c))]
        show(*both)
    o.append('  } }')
o.append('}'); bad = 0
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); (d/'n.rs').write_text('\n'.join(o))
    def run(name, rustc, *flags):
        subprocess.run([rustc, '--edition', '2024', '--cap-lints', 'allow', *flags, '-o', d/name, d/'n.rs'], env={**os.environ, 'RUSTC_BOOTSTRAP': '1'}, cwd=d, check=True)
        return subprocess.run([d/name], capture_output=True, text=True, check=True).stdout.splitlines()
    want = run('llvm', OTHER, '-Zcodegen-backend=llvm'); assert len(want) > 10000
    for name, *flags in ('as rustc links', ), ('mold', '-Clink-arg=-fuse-ld=mold'), *((f'opt-level {n}', f'-Copt-level={n}', '-Clink-arg=-fuse-ld=mold') for n in '123s'):
        try: got = run('clif', RUSTC, '-Zcodegen-backend=cranelift', *flags)
        except subprocess.CalledProcessError as e: bad += 1; print(f'WRONG {name}: {"the compiler" if str(RUSTC) in map(str, e.cmd) else "the program"} fails, exit {e.returncode}'); continue
        wrong = [(a, b) for a, b in zip(want, got, strict=True) if a != b]; bad += bool(wrong)
        print('WRONG' if wrong else 'ok   ', f'{name}: {len(wrong)} of {len(want)} results differ from LLVM', *(f'\n  {a}, not {b.rpartition(" = ")[2]}' for a, b in wrong[:20]))
print(f'{bad} wrong'); sys.exit(bad > 0)
