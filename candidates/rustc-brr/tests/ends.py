#!/usr/bin/env python3
"""ends.py RUSTC FLAGS [N]: builds that end early or badly, without FLAGS and N times with them (8 frontend threads in both).

1. Failing or warning crates: the same diagnostics, exit code, and files? Some of them also with all threads on one core and other builds beside them.
2. Two builds of the same source: the same metadata, and is everything reused? 3. A failed link: does the next build reuse the same incremental state?
4. rustc is killed at some point after an edit: do the next builds give what a build from nothing does?"""
import collections, concurrent.futures, hashlib, os, pathlib, random, re, shutil, signal, subprocess, sys, tempfile, time
os.environ['RUSTC_BOOTSTRAP'] = '1'
rustc, flags, n = sys.argv[1], sys.argv[2].split(), int(sys.argv[3]) if len(sys.argv) > 3 else 20
BASE = ['--edition=2024', '-Zunstable-options', '--jobs-frontend=8', '-Cdebuginfo=line-tables-only', '--error-format=short']; flags = [f for f in flags if f not in BASE]  # rustc takes --jobs-frontend only once
MODS = '\n'.join(f'pub mod m{i} {{ pub fn f<T: std::fmt::Debug>(t: T) -> String {{ format!("{{t:?}} {i}") }} pub fn g(x: u64) -> u64 {{ (0..x).map(|v| v * {i}).sum() }} }}' for i in range(60))
CALLS = ' '.join(f'println!("{{}} {{}}", m{i}::f({i}), m{i}::g({i}));' for i in range(60))
CASES = {
  'warnings': ('bin', MODS + 'fn unused() {} fn main() { let x = 1; ' + CALLS + ' }'),
  'expectation': ('lib', MODS + '#[expect(unused_variables)] pub fn a() {} #[expect(dead_code)] fn b() {} pub fn c() { let y = 2; }'),
  'denied lint': ('lib', '#![deny(unused_variables)]' + MODS + 'pub fn a() { let x = 1; }'),
  'lint and collection': ('bin', '#![deny(unused_variables)]' + MODS + 'struct S<const N: usize>; impl<const N: usize> S<N> { const A: () = assert!(N > 3, "too small"); fn f() { Self::A } } fn main() { let x = 1; S::<1>::f(); }'),
  'collection': ('bin', MODS + 'struct S<const N: usize>; impl<const N: usize> S<N> { const A: () = assert!(N > 3, "too small"); fn f() { Self::A } } fn main() { let x = 1; S::<1>::f(); ' + CALLS + ' }'),
  'collection, lib': ('lib', MODS + 'struct S<const N: usize>; impl<const N: usize> S<N> { const A: () = assert!(N > 3, "too small"); fn f() { Self::A } } pub fn a() { let x = 1; S::<1>::f(); }'),
  'same symbol': ('lib', MODS + '#[unsafe(no_mangle)] pub fn twice() {} pub mod z { #[unsafe(no_mangle)] pub fn twice() {} } pub fn a() { let x = 1; }'),
  'recursion': ('bin', MODS + 'struct W<T>(T); fn r<T>(t: T, n: u32) { if n > 0 { r(W(t), n - 1) } } fn main() { let x = 1; r(1u8, 2); }'),
  'branching recursion': ('bin', MODS + 'use std::fmt::Debug; #[derive(Clone, Debug)] pub struct W<T>(T); #[derive(Clone, Debug)] pub struct V<T>(T); fn r<T: Clone + Debug>(t: &T, n: u32) { if n > 0 { r(&W(t.clone()), n - 1); r(&V(t.clone()), n - 1) } } fn main() { let x = 1; r(&1u8, 2); }'),
  'recursion of destructors': ('bin', MODS + 'struct D<T>(T); impl<T> Drop for D<T> { fn drop(&mut self) { if size_of::<T>() > 1 { f::<(u8, T)>(9); } } } fn f<T>(n: usize) { let v: Vec<D<T>> = Vec::with_capacity(n); drop(v) } fn main() { let x = 1; f::<u16>(1); }'),
  'dead code and collection': ('bin', MODS + 'fn unused() {} struct S<const N: usize>; impl<const N: usize> S<N> { const A: () = assert!(N > 3, "too small"); fn f() { Self::A } } fn main() { S::<1>::f(); }'),
  'crash in collection': ('bin', MODS + 'fn unused() {} struct S<const N: usize>; impl<const N: usize> S<N> { const A: () = assert!(N > 3, "too small"); fn f() { Self::A } } fn main() { S::<1>::f(); }', '-Ztreat-err-as-bug=1'),
  'item in an attribute': ('bin', '#[doc = { struct S; "x" }] fn f() {} fn main() {}'),
  'type': ('lib', MODS + 'pub fn a() -> u8 { "a" } pub fn b() { let x = 1; }'),
  'borrow': ('lib', MODS + 'pub fn a() -> &\'static str { let s = String::new(); &s } pub fn b() { let x = 1; }'),
  'missing item': ('lib', MODS + 'pub trait T { fn f(&self); } impl T for u8 {} pub fn b() { let x = 1; }'),
  'overlap': ('lib', MODS + 'pub trait T {} impl<X> T for X {} impl T for u8 {} pub fn b() { let x = 1; }'),
  'ill-formed': ('lib', MODS + 'pub struct R<T: Copy>(T); pub struct Q(pub R<String>); pub fn b() { let x = 1; }'),
  'privacy': ('lib', MODS + 'mod p { pub struct P { f: u8 } } pub fn a(p: p::P) -> u8 { p.f }'),
  'no such library': ('bin', MODS + '#[link(name = "surely_not_there")] unsafe extern "C" { fn missing(); } fn main() { let x = 1; unsafe { missing() } }'),
}
ENDLESS = ['branching recursion', 'recursion of destructors']  # of several endless chains of functions, any may be the first to reach the limit
AFTER_METADATA = ['collection', 'collection, lib', 'same symbol', 'recursion', *ENDLESS, 'dead code and collection', 'crash in collection', 'no such library']  # these errors come after the metadata is written, or beside that
CROWDED = ['dead code and collection', 'crash in collection', 'lint and collection']
def run(d, kind, text, extra, out='out', before=[]):
    (d/'c.rs').write_text(text); o = d/out; o.mkdir(exist_ok=True)
    try: r = subprocess.run([*before, rustc, 'c.rs', *BASE, *extra, '--crate-type', kind, '--out-dir', out, '--emit=dep-info,metadata,link', f'-Cincremental={out}-inc'], cwd=d, capture_output=True, text=True, timeout=30 if not before else 120)
    except subprocess.TimeoutExpired: r = subprocess.CompletedProcess([], 'hangs', '', '')
    return r, sorted(re.sub(r'(?<=long-type-)\d+|\.\w+(?=\.rcgu\.o$)', '*', f.name) for f in o.iterdir())  # some names have a random part
def seen(r): return tuple(sorted(l for l in re.sub(r'`[^`]*rustc-ice-[^`]*`|(?<=note: compiler flags: ).*', 'ANY', r.stderr.replace('out-inc', 'inc')).split('\n') if l.startswith(('c.rs', 'error', 'warning', 'note')) and 'linking with' not in l))
def fresh(): return pathlib.Path(tempfile.mkdtemp(prefix='ends-'))
bad = total = 0
for name, crowded in [(c, False) for c in CASES] + [(c, True) for c in CROWDED]:
    kind, text, *more = CASES[name]; d = fresh(); want = run(d, kind, text, more); shutil.rmtree(d); got = collections.Counter(); times = 5 * n if crowded else n
    def once(_):
        d = fresh(); r = run(d, kind, text, flags + more, before=['taskset', '-c', '7'] if crowded else []); shutil.rmtree(d); return r[0].returncode, seen(r[0]), tuple(r[1])
    with concurrent.futures.ThreadPoolExecutor(8 if crowded else 1) as pool: got.update(pool.map(once, range(times)))
    if crowded: name += ', one core'
    expected = (want[0].returncode, seen(want[0]), tuple(want[1])); different = [(k, c) for k, c in got.items() if k != expected]; total += times
    # Known differences: our own files, of which early metadata must not stay when a crate fails; a failing crate shows more errors, or has metadata or not if the error comes that late.
    def known(k):
        files = {f for f in set(k[2]) ^ set(expected[2]) if not f.endswith(('.items', '.used', '.symbols') + (('.early-rmeta',) if k[0] == 0 else ()))}; more = lambda x: {l for l in x if not l.startswith('error: aborting')}
        return k[0] == expected[0] and (k[1] == expected[1] or k[0] != 0 and more(k[1]) >= more(expected[1]) or name in ENDLESS and {'reached the recursion limit while instantiating' in l for l in more(k[1]) if ': error' in l} == {True}) and (not files or k[0] != 0 and files == {'libc.rmeta'} and name.removesuffix(', one core') in AFTER_METADATA)
    wrong = [(k, c) for k, c in different if not known(k)]; bad += sum(c for _, c in wrong)
    print(f'{name}: exit {expected[0]}, {len(expected[1])} lines, {sum(c for _, c in wrong)} wrong, {sum(c for k, c in different if known(k))} known differences of {times} runs', flush=True)
    for k, c in wrong[:3]: print(f'   {c}x: exit {k[0]}; only with flags {sorted(set(k[1]) - set(expected[1]))}; only without {sorted(set(expected[1]) - set(k[1]))}; files {sorted(set(k[2]) ^ set(expected[2]))}')
# The same source twice. Many functions whose lowering creates definitions, and many expansions at the same place.
SAME = '\n'.join(f'pub fn r{i}(x: &u8) -> &u8 {{ x }}' for i in range(2000)) + '\nmacro_rules! m { ($($n:ident)*) => { $(pub mod $n { #[inline(never)] pub fn f(x: Option<u32>) -> Option<u32> { let mut i = x?; while i < 9 { i += 1 } Some(i) } })* } }\nm! { ' + ' '.join(f'q{i}' for i in range(200)) + ' }'
def same(extra):
    d = fresh(); extra = [*extra, f'--remap-path-prefix={d}=/src']; run(d, 'lib', SAME, extra); a = hashlib.sha256((d/'out/libc.rmeta').read_bytes()).hexdigest()[:8]; first = objects(d); run(d, 'lib', SAME, extra); last = objects(d); shutil.rmtree(d); return a, f'{len(first & last)} of {len(last)} objects reused'
def objects(d): return {(f.name, f.stat().st_mtime_ns) for f in (d/'out-inc').glob('*/s-*/*.o')}
for what, extra in ('without the flags', []), ('with them', flags):
    got = [same(extra) for _ in range(n)]; metadata = collections.Counter(a for a, _ in got); reuse = collections.Counter(b for _, b in got); wrong = n - max(metadata.values()) + sum(c for b, c in reuse.items() if b.split()[0] != b.split()[2])
    print(f'same source, {what}: {len(metadata)} different metadata in {n} builds; {dict(reuse)}; {wrong} wrong')
    if extra: bad += wrong; total += n
# A failed link, then a fixed program: how much of the first state does the second build use?
broken = MODS + 'unsafe extern "C" { fn missing(); } fn main() { ' + CALLS + ' unsafe { missing() } }'; fixed = broken.replace(' unsafe { missing() }', '')
def history(extra, lose=False):
    d = fresh(); a, _ = run(d, 'bin', broken, extra); first = objects(d)
    if lose: shutil.rmtree(d/'out-inc')
    b, _ = run(d, 'bin', fixed, extra); last = objects(d)
    p = subprocess.run([d/'out'/'c'], capture_output=True, text=True).stdout if b.returncode == 0 else 'no program'
    shutil.rmtree(d); return a.returncode, b.returncode, f'{len(first & last)} of {len(last)} objects reused', p
want = history([]); lost = history(flags, lose=True); got = collections.Counter(history(flags) for _ in range(n)); total += n; wrong = [(k, c) for k, c in got.items() if k != want]; bad += sum(c for _, c in wrong)
print(f'failed link: exit {want[0]}, then {want[1]}, {want[2]} (without the state: {lost[2]}); {sum(c for _, c in wrong)} wrong of {n} runs')
for k, c in wrong[:3]: print(f'   {c}x: {k[:3]}, output {"same" if k[3] == want[3] else "differs"}')
if not want[0] or want[1] or want[3] == 'no program': print('without the flags, the broken program links or the fixed one does not, so this test says nothing'); bad += 1
if lost[2] == want[2]: print('the control shows no difference, so this test says nothing'); bad += 1
# Killed after an edit, mostly late, when the library, the program and the state are written. After that the same source is built, and then another edit.
def source(k): return '\n'.join(f'pub mod k{i} {{ #[inline(never)] pub fn f(x: u64) -> u64 {{ (0..x).map(|v| v ^ {i + (k if i % 7 == 0 else 0)}).sum() }} }}' for i in range(700)) + '\npub fn all() -> u64 { ' + ' + '.join(f'k{i}::f(9)' for i in range(700)) + ' }'
def command(d, kind, extra): return [rustc, 'c.rs', *BASE, *extra, f'--remap-path-prefix={d}=/src', '--crate-type', kind, '--out-dir', 'out', '--emit=dep-info,metadata,link', '-Cincremental=out-inc']
def build(d, k, kind, extra):
    (d/'out').mkdir(exist_ok=True); (d/'c.rs').write_text(source(k) + (' fn main() { println!("{}", all()) }' if kind == 'bin' else '')); r = subprocess.run(command(d, kind, extra), cwd=d, capture_output=True, text=True)
    made = subprocess.run([d/'out/c'], capture_output=True, text=True).stdout if kind == 'bin' and r.returncode == 0 else ''; return r.returncode, seen(r), made, kind == 'lib' and hashlib.sha256((d/'out/libc.rmeta').read_bytes()).hexdigest()
def kill(kind, extra, right, took, part):
    d = fresh(); build(d, 0, kind, extra); out = d/'out'/('c' if kind == 'bin' else 'libc.rlib'); before = out.stat().st_mtime_ns; out = lambda f=out: f.exists() and f.stat().st_mtime_ns != before
    (d/'c.rs').write_text(source(1) + (' fn main() { println!("{}", all()) }' if kind == 'bin' else '')); p = subprocess.Popen(command(d, kind, extra), cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(took * part); over = p.poll() is not None
    if not over: os.killpg(p.pid, signal.SIGKILL)
    p.wait(); when = 'too late' if over else 'output written, state not published' if out() and list((d/'out-inc').glob('*/s-*-working')) else 'state published' if out() else 'before the output'
    ok = all(build(d, k, kind, extra) == right[k] for k in (1, 2)); shutil.rmtree(d); return when, ok
for kind in ('lib', 'bin'):
    d = fresh(); right = {}
    for k in (1, 2): right[k] = build(d, k, kind, flags); shutil.rmtree(d/'out'); shutil.rmtree(d/'out-inc')
    build(d, 0, kind, flags); start = time.time(); build(d, 1, kind, flags); took = time.time() - start; shutil.rmtree(d); assert right[1][0] == 0 and right[1] != right[2], right
    rnd = random.Random(1); got = collections.Counter(kill(kind, flags, right, took, rnd.uniform(.5, 1.05)) for _ in range(5 * n)); wrong = sum(c for (_, ok), c in got.items() if not ok); total += 5 * n; bad += wrong
    print(f'killed, {kind}: {wrong} wrong of {5 * n};', ', '.join(f'{c} {w}' for w, c in collections.Counter({w: sum(c for (x, _), c in got.items() if x == w) for w, _ in got}).most_common()))
    if '-Zlink-beside-save' in flags and not any(w.startswith('output written') for w, _ in got): print('no build was killed between the output and the state, so this test says nothing'); bad += 1
print(f'{total} builds, {bad} wrong'); sys.exit(bad > 0)
