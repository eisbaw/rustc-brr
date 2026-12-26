#!/usr/bin/env python3
"""Does -Zparallel-lowering change anything? lowering.py RUSTC [CRATES [SEED]]   (FLAGS: more options, REPEAT: how often each is compiled with 8 threads)
Makes random crates of many items with all that lowering numbers (lifetimes without a name, constants, `?`, `for`, `async`, the same code in several items) and with errors that lowering reports.
Messages from lowering, their order and the HIR have to be those of 1 thread without the flag. Metadata has to be the same with 1 thread and in each run with 8, and a program has to print the same."""
import concurrent.futures, hashlib, os, pathlib, random, re, subprocess, sys, tempfile
RUSTC = os.path.abspath(sys.argv[1]); CRATES, SEED = (int(a) for a in (sys.argv[2:] + ['100', '1'][len(sys.argv) - 2:])); FLAGS = [f for f in os.environ.get('FLAGS', '').split() if f != '-Zparallel-lowering' and not f.startswith('--jobs-frontend')]; REPEAT = int(os.environ.get('REPEAT', '4'))
ENV = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}; ENV.pop('RUSTC_LOG', None)
START = '''#![allow(unused, async_fn_in_trait)]
use std::{fmt::{Debug, Display}, future::Future, collections::BTreeMap};
pub struct W<const N: usize>; pub struct R<'a>(pub &'a str); pub trait T0 { fn t(&self, s: &str) -> usize; }
macro_rules! many { ($($n:ident)*) => { $(pub fn $n(s: &str) -> Result<u32, Box<dyn std::error::Error>> { let mut t = 0; for c in s.split(' ') { t += c.parse::<u32>()?; } Ok(t) } )* } }
macro_rules! imp { ($($t:ty)*) => { $(impl T0 for $t { fn t(&self, s: &str) -> usize { let mut n = 0; for x in s.bytes() { n += x as usize } while let Some(_) = None::<&u8> { } n } })* } }
imp!(u8 u16 u32 i8 &str R<'_> [u8; 3]);
'''
GOOD = ['pub const B{n}: usize = 3; pub fn k{n}(a: W<B{n}>, b: &W<B{n}>) -> W<B{n}> { for _ in 0..1 { let x: W<B{n}> = W; } a }', 'pub fn f{n}(a: &str, b: &mut Vec<&u8>) -> usize { a.len() + b.len() }', 'pub fn g{n}(s: &str) -> Option<u32> { let mut t = 0; for c in s.chars() { t += c.to_digit(10)?; } Some(t) }', 'many!(m{n} o{n} p{n});', 'pub async fn a{n}(s: &str, t: &str) -> usize { b{n}(s).await + t.len() } async fn b{n}(s: &str) -> usize { s.len() }',
  'pub struct S{n}<\'a> { pub a: &\'a str, pub b: [u8; { 1 + 2 }] } impl S{n}<\'_> { pub fn new(a: &str) -> S{n}<\'_> { S{n} { a, b: [0; 3] } } pub fn cmp(&self, o: &S{n}<\'_>, f: &dyn Fn(&str) -> bool) -> bool { f(self.a) && o.a == self.a } }', 'pub fn w{n}(x: W<3>, y: W<{ 4 }>, z: &W<{ 2 + 3 }>) -> [u8; { let a = 1; a }] { [0; 1] }', 'pub fn i{n}(x: impl Fn(&str) -> &str, y: &impl Debug) -> impl Iterator<Item = u8> { x(""); (0..3).map(|a| a) }',
  'impl T0 for W<{ 100 + {n} }> { fn t(&self, s: &str) -> usize { match s.len() { 0..=3 => 1, x if let Some(y) = s.find(\'a\') => x + y, _ => 0 } } }', 'pub fn c{n}() -> impl Fn(&str) -> usize { let k = |s: &str| { for _ in s.lines() { } s.len() }; k }', 'pub fn e{n}(x: &[u8]) -> u32 { let [a, .., b] = x else { return 0 }; let (mut p, mut q); (p, q) = (*a as u32, *b as u32); p += q; p }', '#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Default)] pub struct D{n} { pub a: Vec<u8>, pub b: Option<String> }',
  'pub trait U{n} { type A<\'a> where Self: \'a; async fn x(&self, y: &str) -> usize; fn z<\'a>(&\'a self, _: &str) -> Self::A<\'a>; }', 'pub fn h{n}(f: for<\'a> fn(&\'a str, &str) -> &\'a str, g: &dyn for<\'b> Fn(&\'b u8, &u8)) { g(&1, &2); f("a", "b"); }', 'pub fn j{n}(m: &BTreeMap<&str, Vec<&u8>>) -> usize { let mut n = 0; for (k, v) in m { for x in v.iter() { if **x > 1 { n += k.len() } } } n }', 'pub const K{n}: &[&str] = &["a", "b"]; pub static V{n}: &(dyn Fn(&str) -> usize + Sync) = &|s| s.len();',
  'pub mod q{n} { pub mod r { pub fn s(x: &str) -> Result<(), std::num::ParseIntError> { x.parse::<u8>()?; Ok(()) } } pub use r::s; }', 'unsafe extern "C" { pub fn x{n}(a: *const u8, ...) -> u8; }', 'pub fn y{n}<const N: usize>(a: [u8; N]) -> W<N> { let b = const { 1 + 1 }; W::<N> }', 'pub enum Z{n}<\'a> { A = 1, B(&\'a str) = 3, C { x: fn(&str) -> &str } = 1 + 4 }'.replace('pub enum', '#[repr(u8)] pub enum')]
BAD = ['pub fn A{n}() { let _ = 1..=; }', 'pub fn B{n}() { let x = _; }', 'pub fn C{n}() -> Vec<fn(impl Sized)> { loop { } }', 'pub fn D{n}() { 5.await; }', 'pub fn E{n}(x: fn() -> impl Sized) { }', 'pub fn F{n}() { (_, 1..) = (1, 2); }', 'pub struct G{n} { a: impl Debug }', 'pub fn H{n}() { std::arch::asm!("", options(nomem, readonly)); }', 'pub fn I{n}() { match 1 { x @ .. => {} } }', 'pub fn J{n}() { let S = async |x: &str| { yield 1; }; }', 'pub type K{n} = dyn for<\'a> Fn(&\'a str) -> impl Sized;',
  '#[inline = "x"] pub fn L{n}() { }', '#[repr(foo)] pub struct M{n};', 'pub fn N{n}<T: ?Copy>(t: T) { }', 'pub fn O{n}() { let _: Vec<u8, _, _, impl Copy>; }', 'pub extern "nothing" fn P{n}() { }', 'pub fn Q{n}(x: &str) { let y: &(impl Debug) = &1; for a in 1..=  { } }', 'pub fn R{n}() { unknown(); let _ = 1..=; }', '#[must_use = 1] pub fn S{n}() { }', '#[deprecated(nothing)] pub fn U{n}() { }', 'pub fn V{n}() { let u = 1; let u8 = 2_u8 << 9; }']
# rustc numbers the lifetimes of these when it checks types, on many threads and in any order. So their metadata always differs a little.
LATER = [g for g in GOOD if 'async fn' in g or 'impl Fn(&str) -> &str' in g]
def crate(seed, bad):
    r = random.Random(seed); out = [START]; items = GOOD if seed % 4 else [g for g in GOOD if g not in LATER]; size = r.choice([5, 60, 300])
    for n in range(size): out.append(r.choice(items).replace('{n}', str(n)))
    for n in range(r.randint(1, 12) if bad else 0): out.insert(r.randint(1, len(out)), r.choice(BAD).replace('{n}', str(size + n)))
    calls = ''.join(f' println!("{{:?}}", {f}{n}("1 2 3").ok());' for n, t in enumerate(out[1:1 + size]) for f in 'mop' if not bad and t == f'many!(m{n} o{n} p{n});')
    return '\n'.join(out) + '\nfn main() {' + calls + ' println!("{} {}", 7u8.t("ab"), "x".t("cd")); }\n'
def compare(seed):
    text = crate(seed, seed % 2); what = []; r = {}
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        w = pathlib.Path(d); (w/'main.rs').write_text(text); base = [RUSTC, 'main.rs', '--crate-name=c', '--edition=2024', *FLAGS]; run = lambda *a: subprocess.run(a, cwd=w, env=ENV, capture_output=True, text=True, errors='replace', timeout=240)
        for name, flags in {'without, 1 thread': ['-Zthreads=1'], 'without, 8 threads': ['-Zthreads=8'], 'with, 1 thread': ['-Zparallel-lowering', '-Zthreads=1'], **{f'with, 8 threads, {i}': ['-Zparallel-lowering', '-Zthreads=8'] for i in range(REPEAT)}}.items():
            # The compiler stops after lowering here, so all messages come from there or from before
            p = run(*base, '--crate-type=lib', '-Zunpretty=hir', *flags); o = w/'o'; o.mkdir(); q = run(*base, '--crate-type=lib', '--emit=metadata', '--out-dir=o', *flags); data = next(iter(o.glob('*.rmeta')), None)
            r[name] = {'messages of lowering': (p.returncode, p.stderr), 'HIR': p.stdout, 'all messages in any order': (q.returncode, sorted(q.stderr.split('\n\n'))), **({} if seed % 4 else {'metadata': hashlib.md5(data.read_bytes()).hexdigest() if data else None})}; subprocess.run(['rm', '-r', o])
            if p.returncode not in (0, 1) or q.returncode not in (0, 1): what.append(f'{name}: exit codes {p.returncode} and {q.returncode}\n{(p.stderr + q.stderr)[-1500:]}')
            if seed % 6 == 0 and name in ('without, 8 threads', 'with, 8 threads, 0'): p = run(*base, '-o', 'p', *flags); r[name]['program'] = run(w/'p').stdout if p.returncode == 0 else p.stderr
    old, one = r['without, 1 thread'], r['with, 1 thread']
    for name, x in r.items():
        # Metadata has other numbers with the flag, but always the same
        for k in x:
            want = r['without, 8 threads'][k] if k == 'program' else one[k] if k == 'metadata' and name.startswith('with,') else old[k]
            if x[k] != want:
                a, b = (str(v[1] if isinstance(v, tuple) else v) for v in (want, x[k])); i = next((i for i, (p, q) in enumerate(zip(a, b)) if p != q), min(len(a), len(b))); what.append(f'{name}: {k}: {a[max(0, i - 80):i + 120]!r} and {b[max(0, i - 80):i + 120]!r}')
    if what and (keep := os.environ.get('KEEP')): (pathlib.Path(keep)/f'{seed}.rs').write_text(text)
    return seed, old['all messages in any order'][0], what
def slots(extra, slow, n):
    """With few job slots from Cargo, a thread that waits for its turn must not keep the one that another needs. `slow`: a macro still runs while lowering finds errors. Returns what is wrong."""
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        w = pathlib.Path(d); lib = []; more = ['-Zparallel-lowering', '-Zthreads=8', '-Cincremental=inc', '-Zmacros-ahead']
        def build(text, few):
            (w/'main.rs').write_text(text); r, s = os.pipe(); os.write(s, b'+' * (extra if few else 20)); [os.set_inheritable(x, True) for x in (r, s)]
            p = subprocess.Popen([RUSTC, 'main.rs', '--crate-type=lib', '--crate-name=c', '--edition=2024', '--emit=metadata', *FLAGS, *more, *lib], cwd=w, env={**ENV, 'CARGO_MAKEFLAGS': f'-j --jobserver-fds={r},{s} --jobserver-auth={r},{s}'}, pass_fds=(r, s), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try: err = p.communicate(timeout=60)[1]
            except subprocess.TimeoutExpired: p.kill(); p.communicate(); return None, ''
            finally: os.write(s, b'.'); left = len(os.read(r, 99)) - 1; os.close(r); os.close(s)
            return p.returncode, err if left == (extra if few else 20) or p.returncode is None else f'{left} of {extra} slots are left'
        start = crate(2 * n + 2, False).replace('fn main()', 'fn start()')
        if slow:
            (w/'m.rs').write_text('extern crate proc_macro; #[proc_macro] pub fn slow(_: proc_macro::TokenStream) -> proc_macro::TokenStream { std::thread::sleep(std::time::Duration::from_millis(200)); "1".parse().unwrap() }')
            p = subprocess.run([RUSTC, 'm.rs', '--crate-type=proc-macro', '--edition=2024', '--crate-name=m'], cwd=w, env=ENV, capture_output=True, text=True); assert p.returncode == 0, p.stderr
            lib = ['--extern', f'm={next(w.glob("libm.*"))}']; start += ''.join(f'pub fn slow{i}() -> u32 {{ m::slow!() }}\n' for i in range(5))
        start += 'pub mod waits { pub struct W<const N: usize>; pub const B: usize = 3;\n' + ''.join(f'pub fn w{i}(_: W<B>) -> W<{{ B + {i} }}> {{ let x: [u8; B] = [0; B]; let _ = x.iter().map(|y| y + 1).count(); W }}\n' for i in range(60)) + '}\n'
        code, err = build(start, False); assert code == 0, err
        for k in range(8):  # constants in types are numbered, so also a crate without errors has to wait
            code, err = build(start + f'pub fn again{k}() {{}}\n', True)
            if code != 0 or 'slots are left' in err: return [f'{extra + 1} job slots{", a slow macro" * slow}, {n}, no errors: ' + ('no end after 60 s' if code is None else f'exit code {code}: {err[-300:]}')]
        code, err = build(start + ''.join(BAD[4].replace('{n}', str(i)) + '\n' for i in range(40)), True)
        return [] if code == 1 and err.count('error[E0562]') == 40 else [f'{extra + 1} job slots{", a slow macro" * slow}, {n}: ' + ('no end after 60 s' if code is None else f'exit code {code}: {err[-300:]}')]
bad = failing = 0
with concurrent.futures.ThreadPoolExecutor(max(2, os.cpu_count() // 6)) as pool:
    for seed, code, what in pool.map(compare, range(SEED, SEED + CRATES)):
        failing += code != 0; bad += bool(what)
        if what: print('WRONG', seed, *what, sep='\n  ', flush=True)
        elif not seed % 2 and code: print('note: crate', seed, 'was meant to compile'); bad += 1
with concurrent.futures.ThreadPoolExecutor(max(2, os.cpu_count() // 6)) as pool:
    few = [(e, slow, n) for n in range(5) for e in (0, 1, 3) for slow in (False, True)]
    for what in pool.map(lambda a: slots(*a), few): bad += bool(what); [print('WRONG', x, flush=True) for x in what]
print(f'{len(few)} builds with 1 to 4 job slots; {CRATES} crates ({failing} with errors), each compiled {REPEAT + 3} times, {bad} wrong'); sys.exit(bad > 0)
