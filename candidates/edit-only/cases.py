"""Small crates, each built, edited and rebuilt, against stock Cargo. Usage: cases.py [NAME ...]"""
import concurrent.futures, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; W = pathlib.Path(tempfile.mkdtemp(prefix='edit-only-cases-')); CASES = {}
def case(name, files, *steps, **options):
    """A step is an environment and the files or replacements it changes, all relative to the first version."""
    CASES[name] = ({'src/main.rs': files} if isinstance(files, str) else files, steps, options)
def build(d, tool, env, args=(), by=None):
    e = {**os.environ, 'CARGO_BUILD_JOBS': '2', **{a: b for a, b in env.items()}}
    if tool: e |= {'RUSTC_WRAPPER': str(HERE/'bin/edit-only'), 'EDIT_ONLY_LOG': str(d.parent/'log')}
    else: e['RUSTFLAGS'] = '-Clink-arg=-fuse-ld=mold ' + e.get('RUSTFLAGS', '')
    # In the tool's tree only: without the wrapper, or with a wrapper that leaves every command alone.
    if tool and by == 'rustc': del e['RUSTC_WRAPPER']
    if tool and by == 'left alone': e['PATH'] = ':'.join(x for x in e['PATH'].split(':') if not os.path.exists(x + '/mold'))
    r = subprocess.run(['cargo', 'build', '--offline', '-q', '--color=never', *args], cwd=d, env=e, capture_output=True, text=True, timeout=60)
    # Warnings come in another order. The first one of a kind names the lint. After an error, those about other functions are missing.
    text = re.sub(r'x-[0-9a-f]{16}\.long-type-\d+|\d+\.\d+s|; \d+ warnings? emitted|\n +\|(?=\n += note: `#\[warn[^\n]*on by default\n\n)|\n += note: `#\[warn[^\n]*on by default(?=\n)', '', r.stderr.replace(str(d), '') + '\n')
    return r.returncode, '\n\n'.join(sorted(b.strip('\n') for b in text.split('\n\n') if r.returncode == 0 or not b.strip('\n').startswith('warning')))
def run(d, env):
    try: r = subprocess.run([next(p for p in (d/'target/debug/x', d/'target/release/x') if p.exists())], cwd=d, env={**os.environ, **env}, capture_output=True, text=True, timeout=10); return r.returncode, r.stdout, re.sub(r"thread '(.*?)' \(\d+\)", r'\1', r.stderr.replace(str(d), ''))
    except subprocess.TimeoutExpired: return 'HANG', '', ''
def ready(d):
    for _ in range(100):
        if list(d.glob('target/*/edit-only/*/*/socket')): return
        time.sleep(0.02)
def check(name, server):
    files, steps, o = CASES[name]; top = W/f'{name} {server}'; out = []; extra = {} if server else {'EDIT_ONLY_NO_SERVER': '1'}; trees = [(top/'stock/x', False), (top/'tool/x', True)]
    toml = '[package]\nname = "x"\nversion = "0.1.0"\nedition = "2024"\n[workspace]\n' + o.get('toml', '')
    def put(d, f): (d/f[0]).parent.mkdir(parents=True, exist_ok=True); (d/f[0]).write_text(f[1])
    for d, _ in trees:
        for f in {'Cargo.toml': toml, **files}.items(): put(d, f)
    log = top/'tool/log'; first = [build(d, t, {**o.get('env', {}), **extra}, args=o.get('args', [])) for d, t in trees]
    if first[0] != first[1] or first[0][0]: out.append(f'    first build differs or fails: {first}')
    if server and o.get('wait', True): ready(trees[1][0])
    for i, step in enumerate(steps):
        env = step.get('env', o.get('env', {})); n = len(log.read_text().split('\n')) if log.exists() else 1; got = []
        for d, t in trees:
            for f, s in files.items():
                new = step.get('files', {}).get(f, s)
                if f == 'src/main.rs':
                    for a, b in step.get('main', []): assert a in new, (name, a); new = new.replace(a, b)
                if (d/f).read_text() != new: put(d, (f, new))
            b = build(d, t, {**env, **extra}, args=o.get('args', []), by=step.get('by')); got.append((b, run(d, o.get('run', {})) if b[0] == 0 else None))
        path = log.read_text().split('\n')[n - 1:-1] if log.exists() else []; path = ('edit' if path and path[-1].startswith('edit') else path[-1].split(' |')[0][:90] if path else 'not run') + (' snapshot' if path and 'from snapshot' in path[-1] else '') + (' patch' if path and ' patch ' in path[-1] else '')
        same = got[0] == got[1]; out.append(f'    step {i}: {"same" if same else "DIFFERENT"} | {path}' + ('' if same else ''.join(f'\n      {who}: {x!r}'[:900] for who, a, b in (('stock', *got), ('tool', *got[::-1])) for x in ([a[0][0], *a[0][1].split('\n\n'), a[1]]) if x not in [b[0][0], *b[0][1].split('\n\n'), b[1]])))
    return f'{name}{"" if server else " (no background process)"}', out

F = 'fn main() { println!("{}", f(1)); }\n'
def body(code): return '#![allow(unused, unconditional_recursion)]\nuse std::fmt::Debug;\nfn show<T: Debug>(x: T) { println!("{x:?}"); }\n#[derive(Debug, Clone, PartialEq)] struct P { a: u8, b: String }\nfn g(x: u32) -> u32 { x + 1 }\nfn f(k: u32) -> u32 {\n    ' + code + '\n}\n' + F
def to(new): return {'main': [('k * 1000000', new)]}
# Everything a body can hold. Each step replaces the body.
case('bodies', body('k * 1000000'), *map(to, ['g(k)', 'show("text"); g(g(k))', 'let v: Vec<P> = (0..3).map(|a| P { a, b: format!("{a}-{k}") }).collect(); show(v.iter().rev().cloned().collect::<Vec<_>>()); k',
    'let t: [u64; 300] = [0xdead_beef_0000_0001; 300]; show(t.iter().fold(0u64, |a, b| a.wrapping_add(*b))); show([1u128, u128::MAX / 3]); show((1u128 << 100) as f32); show(1e30f64 as u128); k', 'match ["alpha", "beta", "größe"][k as usize] { "alpha" => 1, "beta" => 2, _ => 3 }',
    'match k * 5 { ' + ' '.join(f'{i} => {i * i + 3},' for i in range(200)) + ' _ => 0 }', 'let n: &[(&str, Option<fn(u32) -> u32>)] = &[("a", Some(f)), ("b", Some(g))]; if k > 0 { n[0].1.unwrap()(k - 1) } else { n[1].1.unwrap()(5) }', ' '.join(f'let a{i} = k + {i};' for i in range(400)) + ' a7 + a399',
    'let e: Vec<Box<dyn Debug>> = vec![Box::new(P { a: 1, b: "x".into() }), Box::new(2.5f32), Box::new(Some(k))]; for x in &e { println!("{x:#?}"); } k', 'let r: Result<u32, String> = Err(format!("e{k}")); r.expect("wanted")', "let mut n = 0; for i in 0..=255u8 { n += i as u32; } let r = 'o: loop { for j in 0.. { if j * j > 99 { break 'o j; } } }; let Ok(z) = \"12\".parse::<u32>() else { return 0 }; z + n + r",
    'let a = async { let s = String::from("ab"); std::future::ready(()).await; s.len() as u32 }; let mut a = std::pin::pin!(a); let w = std::task::Waker::noop(); let mut c = std::task::Context::from_waker(w); match a.as_mut().poll(&mut c) { std::task::Poll::Ready(x) => x + k, _ => 0 }',
    'std::thread::scope(|s| { let h: Vec<_> = (0..4u32).map(|i| s.spawn(move || i * k)).collect(); h.into_iter().map(|h| h.join().unwrap()).sum() })', 'k', 'g(k); #[cfg(debug_assertions)] show("debug"); assert_eq!(k, 1, "message {k}"); dbg!(k + 1)', 'let m: std::collections::HashMap<u32, P> = [(k, P { a: 9, b: "q".into() })].into(); show(&m[&k]); m.len() as u32', 'let c = const { 5 * 7 }; c + k', 'k * 1000000']), run={'RUST_BACKTRACE': '1'})
S = '''use std::{cell::Cell, sync::{LazyLock, atomic::{AtomicU32, Ordering::Relaxed}}};
static N: AtomicU32 = AtomicU32::new(3); static mut RAW: [u32; 4] = [1; 4]; static Z: LazyLock<String> = LazyLock::new(|| "lazy".into()); thread_local! { static D: Cell<u32> = const { Cell::new(4) }; }
static T: [(&str, fn(u32) -> u32); 2] = [("up", up), ("down", down)]; const K: u32 = 6;
struct Guard(u32);
impl Drop for Guard { fn drop(&mut self) { println!("drop {}", self.0); } }
fn up(x: u32) -> u32 { if x > 20 { x } else { down(x + 3) } }
fn down(x: u32) -> u32 { if x > 20 { x * 2 } else { up(x + 1) } }
mod a { pub fn f() -> u32 { 1000 } pub mod b { pub fn f() -> u32 { 2000 } } }
fn state() -> u32 { let _g = Guard(1); N.fetch_add(1, Relaxed); D.with(|d| d.set(d.get() + 1)); N.load(Relaxed) + D.get() + K }
#[track_caller] fn place() -> u32 { std::panic::Location::caller().line() }
fn main() {
    for (n, f) in T { println!("{n} {}", f(1)); }
    println!("{} {} {} {} {}", state(), a::f(), a::b::f(), place(), *Z);
}
'''
case('statics and items', '#![allow(dead_code)]\n' + S, {'main': [('N.fetch_add(1, Relaxed);', 'unsafe { RAW[0] += 5; RAW[3] = RAW[0]; let r = &raw const RAW; println!("{:?}", *r); } N.fetch_add(7, Relaxed);')]}, {'main': [('x + 3', 'x + 4'), ('x * 2', 'x * 3')]}, {'main': [('{ 1000 }', '{ 1000 + 1 }')]}, {'main': [('{ 2000 }', '{ 2000 + super::f() }')]},
     {'main': [('println!("drop {}", self.0);', 'println!("DROP {}", self.0 + 1);')]}, {'main': [('caller().line()', 'caller().line() + 100')]}, {'main': [('    for (n, f) in T', '\n\n    println!("moved {}", line!());\n    for (n, f) in T')]}, {'main': [('"{n} {}"', '"{n}: {}"')]}, {})
M = '''macro_rules! counter { ($n:expr) => {{ static C: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new($n); C.fetch_add(1, std::sync::atomic::Ordering::Relaxed) }} }
macro_rules! helper { ($n:expr) => {{ fn h() -> u32 { $n } h() }} }
macro_rules! shown { ($s:expr) => {{ struct Q; impl std::fmt::Display for Q { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { write!(f, $s) } } println!("{}", Q); }} }
macro_rules! twice { ($e:expr) => { $e * 2 } }
macro_rules! make { ($n:ident, $v:expr) => { fn $n() -> u32 { $v } } }
make!(made, 40 + 2);
fn one() -> u32 { counter!(5) }
fn two() -> u32 { helper!(5) }
fn three() -> u32 { shown!("one"); 1 }
fn four() -> u32 { twice!(4) }
fn main() { println!("{} {} {} {} {} {}", one(), one(), two(), three(), four(), made()); }
'''
case('macros that make items', M, {'main': [('counter!(5)', 'counter!(7)')]}, {'main': [('helper!(5)', 'helper!(7)')]}, {'main': [('"one"', '"two"')]}, {'main': [('twice!(4)', 'twice!(5) + helper!(3)')]}, {'main': [('twice!(4)', 'twice!(6)')]}, {'main': [('40 + 2', '40 + 3')]}, {})
case('an impl made in a body', 'macro_rules! show { ($t:ty) => { impl std::fmt::Display for $t { fn fmt(&self, f: &mut std::fmt::Formatter<\'_>) -> std::fmt::Result { write!(f, "shown") } } } }\nstruct Foo;\n#[allow(non_local_definitions)]\nfn f() -> u32 { show!(Foo); 1 }\nfn g() -> String { format!("{}", Foo) }\nfn main() { println!("{} {}", f(), g()); }\n', {'main': [('"{}", Foo', '"{}!", Foo')]})
case('signatures', '#![allow(dead_code)]\nmacro_rules! ret { () => { impl Iterator<Item = u32> } }\nconst SMALL: usize = 2; const LARGE: usize = 5;\nstruct Buf<const N: usize>([u8; N]);\nfn it() -> ret!() { (0..3).map(|x| x + 1) }\nfn make() -> Buf<{ SMALL }> { Buf([1; { SMALL }]) }\nfn both<\'a>(a: &\'a str, _b: &str) -> &\'a str where str: ToString, { a.trim() }\nfn main() { println!("{:?} {} {}", it().collect::<Vec<_>>(), make().0.len(), both(" x ", "y")); }\n',
     {'main': [('(0..3).map(|x| x + 1)', '(0..4).map(|x| [x, x * 7]).flatten()')]}, {'main': [('SMALL }', 'LARGE }')]}, {'main': [('a.trim()', 'a.trim_start()')]}, {})
O = 'fn f() -> u32 { 1 }\nfn main() { println!("{}", f()); }\n'
for n, k in {'opt-level': 'opt-level = 1', 'lto': 'lto = true', 'lto thin': 'lto = "thin"', 'split debug': 'split-debuginfo = "unpacked"', 'no debug': 'debug = 0', 'abort': 'panic = "abort"', 'units': 'codegen-units = 1', 'strip': 'strip = true'}.items(): case('profile ' + n, O, {'main': [('{ 1 }', '{ 1 + 100 }')]}, {'main': [('{ 1 }', '{ 1 + 200 }')]}, toml=f'[profile.dev]\n{k}\n')
case('flag -O', O, {'main': [('{ 1 }', '{ 1 + 100 }')]}, env={'RUSTFLAGS': '-O'})
case('identical functions folded', '#[inline(never)] fn a(x: u32) -> u32 { x.wrapping_mul(3) ^ 1 }\n#[inline(never)] fn b(x: u32) -> u32 { x.wrapping_mul(3) ^ 1 }\nfn main() { println!("{} {}", a(10), b(10)); }\n', {'main': [('b(x: u32) -> u32 { x.wrapping_mul(3) ^ 1', 'b(x: u32) -> u32 { x.wrapping_mul(5) ^ 2')]}, {'main': [('a(x: u32) -> u32 { x.wrapping_mul(3) ^ 1', 'a(x: u32) -> u32 { x.wrapping_mul(5) ^ 2')]}, env={'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold -Clink-arg=-Wl,--icf=all'})
case('function pointers', 'static P: fn(u32) -> u32 = base;\nfn base(x: u32) -> u32 { x + 1 }\nfn pick(n: u32) -> fn(u32) -> u32 { if n > 0 { base } else { pick(1) } }\nfn main() { println!("{} {}", std::ptr::fn_addr_eq(pick(0), P), pick(1)(1) + P(2)); }\n', {'main': [('x + 1', 'x + 2'), ('n > 0', 'n > 5 || n == 1')]}, {'main': [('n > 0', 'n >= 1')]}, {'main': [('x + 1', 'x + 4')]})
case('release', O, {'main': [('{ 1 }', '{ 1 + 100 }')]}, args=['--release'], wait=False)
case('a file first read by an edit', {'src/main.rs': O, 'src/d.txt': 'first'}, {'main': [('"{}", f()', '"{} {}", f(), include_str!("d.txt")')]}, {'main': [('"{}", f()', '"{} {}", f(), include_str!("d.txt")')], 'files': {'src/d.txt': 'second'}}, {'files': {'src/d.txt': 'third'}})
case('a file the crate reads', {'src/main.rs': 'const T: &str = include_str!("d.txt");\nfn f() -> u32 { 1 }\nfn main() { println!("{} {T}", f()); }\n', 'src/d.txt': 'first'}, {'main': [('{ 1 }', '{ 1 + 1 }')], 'files': {'src/d.txt': 'second'}}, {'main': [('{ 1 }', '{ 1 + 2 }')]})
case('its own source', 'fn f() -> u32 { 1 }\nfn main() { println!("{} {}", f(), include_str!("main.rs").len()); }\n', {'main': [('{ 1 }', '{ 1 + 1 }')]})
case('variables', 'const V: Option<&str> = option_env!("QA_V");\nfn f() -> u32 { 1 }\nfn main() { println!("{} {}", f(), V.unwrap_or("none")); }\n', {'main': [('{ 1 }', '{ 1 + 1 }')], 'env': {'QA_V': '2'}}, {'main': [('{ 1 }', '{ 1 + 2 }')], 'env': {}}, {'main': [('{ 1 }', '{ 1 + 3 }')], 'env': {'QA_V': '1'}}, env={'QA_V': '1'})
case('a variable first read by an edit', O, *[{'main': [('"{}", f()', '"{} {:?}", f(), option_env!("QA_NEW")')], 'env': {'QA_NEW': v}} for v in '12'])
B = {'src/main.rs': 'fn id() -> &\'static str { env!("BUILD_ID") }\nfn main() { println!("{}", id()); }\n', 'build.rs': 'fn main() { println!("cargo:rerun-if-changed=stamp"); println!("cargo:rustc-env=BUILD_ID={}", std::fs::read_to_string("stamp").unwrap()); }\n', 'stamp': 'one'}
case('a variable from a build script', B, {'main': [('"{}", id()', '"id {}", id()')], 'files': {'stamp': 'two'}}, {'files': {'stamp': 'three'}}, {})
case('one file as two modules', {'src/main.rs': '#[path = "s.rs"] mod a;\n#[path = "s.rs"] mod b;\nfn f() -> u32 { 1 }\nfn main() { println!("{} {} {}", f(), a::s(), b::s()); }\n', 'src/s.rs': 'pub fn s() -> &\'static str { module_path!() }\n'}, {'files': {'src/s.rs': 'pub fn s() -> &\'static str { concat!(module_path!(), "!") }\n'}}, {'main': [('{ 1 }', '{ 1 + 1 }')]})
case('several files', {'src/main.rs': 'mod t;\nmod u { pub mod v; }\nfn main() { println!("{} {}", t::t(), u::v::v()); }\n', 'src/t.rs': 'pub fn t() -> u32 {\n    1\n}\n', 'src/u/v.rs': '//! Doc.\npub fn v() -> u32 { 10 + crate::t::t() }\n'}, {'files': {'src/t.rs': 'pub fn t() -> u32 {\n    1 + 1\n}\n'}}, {'files': {'src/t.rs': 'pub fn t() -> u32 {\n    1 + 3\n}\n', 'src/u/v.rs': '//! Doc.\npub fn v() -> u32 { 20 + crate::t::t() }\n'}}, {'files': {'src/u/v.rs': '//! Doc.\npub fn v() -> u32 { oops }\n'}}, {})
case('attributes', '#![allow(unused_attributes)]\nstruct A;\n#[allow(dead_code)]\nimpl A {\n    #[inline] fn a(&self) -> u32 { 1 + 0 }\n    #[inline(never)] #[must_use] fn b(&self) -> u32 { 2 + 0 }\n    #[doc(hidden)] pub fn c(&self) -> u32 { 3 + 0 }\n}\nfn t() -> u32 { #![track_caller] 4 + 0 }\n#[unsafe(no_mangle)] extern "C" fn named() -> u32 { 5 + 0 }\nfn main() { println!("{} {} {} {} {}", A.a(), A.b(), A.c(), t(), named()); }\n', *[{'main': [(f'{i} + 0', f'{i} + 10')]} for i in range(1, 6)], {'main': [('A.a(), A.b()', 'A.b(), A.a()')]})
case('attribute macro on an impl', {'src/main.rs': '#[m::count] impl S { fn a(&self) -> u32 { 1 } fn b(&self) -> u32 { 2 } }\nstruct S;\nfn main() { println!("{} {} {}", S.a(), S.b(), S::SEEN); }\n', 'm/Cargo.toml': '[package]\nname = "m"\nversion = "0.1.0"\nedition = "2024"\n[lib]\nproc-macro = true\n', 'm/src/lib.rs': 'use proc_macro::TokenStream;\n#[proc_macro_attribute] pub fn count(_: TokenStream, i: TokenStream) -> TokenStream { let n = i.to_string().len(); format!("{i} impl S {{ pub const SEEN: usize = {n}; }}").parse().unwrap() }\n'},
     {'main': [('{ 1 }', '{ 1 + 1000 }')]}, {'main': [('S.a(), S.b()', 'S.b(), S.a()')]}, toml='[dependencies]\nm = { path = "m" }\n')
C = {'src/main.rs': 'unsafe extern "C" { fn n() -> i32; }\nfn f() -> i32 { unsafe { n() } }\nfn main() { println!("{}", f()); }\n', 'n.c': 'static int getpgrp(void) { return 77; } int n(void) { return 5 + (getpgrp() == 77); }\n',
     'build.rs': 'fn main() { let o = std::env::var("OUT_DIR").unwrap(); println!("cargo:rerun-if-changed=n.c"); let ok = |c: &mut std::process::Command| assert!(c.status().unwrap().success()); ok(std::process::Command::new("cc").args(["-O0", "-c", "n.c", "-o"]).arg(format!("{o}/n.o"))); let _ = std::fs::remove_file(format!("{o}/libn.a")); ok(std::process::Command::new("ar").arg("crs").arg(format!("{o}/libn.a")).arg(format!("{o}/n.o"))); println!("cargo:rustc-link-search=native={o}"); println!("cargo:rustc-link-lib=static=n"); }\n'}
case('a C library', C, {'main': [('unsafe { n() }', 'unsafe { n() + 100 }')]}, {'main': [('unsafe { n() }', 'unsafe { n() + 200 }')], 'files': {'n.c': 'int n(void) { return 6; }\n'}}, {'main': [('unsafe { n() }', 'unsafe { n() + 300 }')]})
case('a private C function of the same name', {**C, 'src/main.rs': C['src/main.rs'].replace('fn n() -> i32;', 'fn n() -> i32; safe fn getpgrp() -> i32;').replace('fn f()', '#[allow(dead_code)] fn unused() -> i32 { getpgrp() }\nfn f()')}, {'main': [('unsafe { n() }', 'unsafe { n() + (getpgrp() == 77) as i32 * 1000 }')]})
E_ = '#![allow(dead_code)]\nfn add(a: u32, b: u32) -> u32 { a + b }\n#[derive(Debug)] struct T(u8);\nfn f() -> u32 {\n    add(1, 2)\n}\nfn main() { println!("{} {:?}", f(), T(1)); }\n'
case('messages', E_, *[{'main': [('add(1, 2)\n', s)]} for s in ('add(1)\n', 'add(1, "x")\n', 'let t = T(1); drop(t); t.0 as u32\n', 'nope() + add(1, 2)\n', 'let x = 5; add(1, 2)\n', 'match T(1) { T(5) => 1 }\n', '#[deny(unused_variables)] let x = 5; add(1, 2)\n', 'add(1, 2) }\nfn g() {\n', 'add(1, 2)\n')])
case('no macros or derives', 'fn f() -> u32 { 1 }\nfn main() { std::process::exit(f() as i32) }\n', {'main': [('{ 1 }', '{ 1 + 2 }')]}, {'main': [('{ 1 }', '{ 1 + 4 }')]})
G = 'fn grow<T: Default>(_x: T, n: u32) -> u32 { if n == 0 { 0 } else { grow((T::default(), 1u8), n - 1) } }\nfn deep<const N: usize>() -> usize { N }\nfn f() -> u32 { 1 }\nfn main() { println!("{} {}", f(), deep::<3>()); }\n'
case('instantiation without end', '#![allow(dead_code, unconditional_recursion)]\n' + G, {'main': [('{ 1 }', '{ grow(1u8, 3) }')]}, {'main': [('{ 1 }', '{ deep::<4>() as u32 }')]})
case('const evaluation', '#![allow(dead_code)]\nconst fn sum(n: u64) -> u64 { let (mut i, mut s) = (0, 0); while i < n { s += i; i += 1; } s }\n#[derive(Clone, Copy)] struct A<const N: usize>([u8; N]);\nfn f() -> u64 { 1 }\nfn main() { println!("{}", f()); }\n', {'main': [('{ 1 }', '{ const { sum(1000) } }')]}, {'main': [('{ 1 }', '{ A([1; { 2 + 3 }]).0.len() as u64 }')]}, {'main': [('{ 1 }', '{ const { assert!(sum(3) == 4); 1 } }')]}, {'main': [('{ 1 }', '{ let x: [u8; 2] = [1, 2]; x[5] as u64 }')]})
L = {'src/main.rs': 'fn main() { println!("{} {}", l::a(2), l::B(3).twice()); }\n', 'l/Cargo.toml': '[package]\nname = "l"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\nk = { path = "../k" }\n', 'k/Cargo.toml': '[package]\nname = "k"\nversion = "0.1.0"\nedition = "2024"\n',
     'k/src/lib.rs': 'pub fn k(x: u32) -> u32 { x + 1 }\npub fn gen_<T: Into<u32>>(x: T) -> u32 { hidden(x.into()) }\nfn hidden(x: u32) -> u32 { x + 10 }\n', 'l/src/lib.rs': 'pub fn a(x: u32) -> u32 { k::k(x) + k::gen_(1u8) }\npub struct B(pub u32);\nimpl B { pub fn twice(&self) -> u32 { self.0 * 2 } }\n#[inline] pub fn small() -> u32 { 9 }\n'}
kk, ll = L['k/src/lib.rs'], L['l/src/lib.rs']
case('libraries', L, {'files': {'k/src/lib.rs': kk.replace('x + 1 ', 'x + 2 ')}}, {'files': {'k/src/lib.rs': kk.replace('x + 10', 'x + 20')}}, {'files': {'k/src/lib.rs': kk.replace('x + 10', 'x + 30'), 'l/src/lib.rs': ll.replace('* 2', '* 3')}}, {'files': {'l/src/lib.rs': ll.replace('{ 9 }', '{ 8 }')}, 'main': [('l::a(2)', 'l::a(2) + l::small()')]}, {'files': {'k/src/lib.rs': kk + 'pub fn more() -> u32 { 5 }\n'}}, {'files': {'k/src/lib.rs': kk + 'pub fn more() -> u32 { 5 }\n', 'l/src/lib.rs': ll.replace('k::k(x)', 'k::more()')}}, {'files': {'k/src/lib.rs': kk.replace('hidden(x.into())', 'hidden(x.into()) * 2')}}, {}, toml='[dependencies]\nl = { path = "l" }\n')

W_ = '''use std::fmt::Write;
use std::collections::{HashMap, HashSet};
mod t;
macro_rules! never { () => {} }
struct Q { a: u32, hidden: u32 }
fn f(x: u32) -> u32 {
    x + 1
}
fn helper() -> u32 { 7 }
fn unused(x: u32, y: u32) -> u32 {
    let mut z = x;
    let n = 1; z
}
fn main() {
    let q = Q { a: 1, hidden: 2 }; let m: HashMap<u32, u32> = HashMap::new();
    println!("{} {} {}", f(q.a), m.len(), t::t());

    let late = 5;
    if (q.a == 7) { std::fs::remove_file("x"); }
}
'''
tw = 'pub fn t() -> u32 {\n    2\n}\nfn far() {}\npub fn u() { let v = vec![1]; }\n'
def ww(*r): return {'main': list(r)}
T_ = {'src/main.rs': W_, 'src/t.rs': tw}
case('warnings', T_, ww(('x + 1', 'x + 2')), ww(('x + 1', 'let k = 3;\n    x\n    + 3')), ww(('x + 1', 'x' + '\n    + 1' * 95)), ww(('let late = 5;', 'let other = 5;\n')), ww(('    let late = 5;\n', '')), {'files': {'src/t.rs': tw.replace('    2', '    1 +\n    2')}}, {'files': {'src/t.rs': tw.replace('    2', '    1 +\n    3')}, **ww(('x + 1', 'x +\n1'))}, ww(('x + 1', 'x + "a"')), {})
for n, s in {'import': ('x + 1', 'let mut s = String::new(); write!(s, "{x}").unwrap(); x'), 'part of an import': ('x + 1', 'let s: HashSet<u32> = HashSet::new(); x + s.len() as u32'), 'function': ('x + 1', 'x + helper()'), 'macro': ('x + 1', 'never!(); x'), 'field': ('q.a), m', 'q.a + q.hidden), m')}.items(): case('unused ' + n + ' now used', T_, ww(s))
case('unused function in a module now used', T_, {'files': {'src/t.rs': tw.replace('    2', '    far();\n    2')}})
case('warnings in libraries', {'src/main.rs': 'fn main() { let v = 1; println!("{}", l::a(1)); }\n', 'l/Cargo.toml': '[package]\nname = "l"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\nk = { path = "../k" }\n', 'k/Cargo.toml': '[package]\nname = "k"\nversion = "0.1.0"\nedition = "2024"\n', 'l/src/lib.rs': 'use std::fmt;\npub fn a(x: u32) -> u32 { k::k(x) }\n', 'k/src/lib.rs': 'pub fn k(x: u32) -> u32 {\n    x + 1\n}\nfn no() {}\n'},
     *[{'files': {'k/src/lib.rs': f'pub fn k(x: u32) -> u32 {{\n    {b}\n}}\nfn no() {{}}\n'}} for b in ('x + 2', 'let y = 2;\n    x + 3', 'no(); x')], toml='[dependencies]\nl = { path = "l" }\n')

case('an unused function edited', 'fn alone() -> u32 {\n    1 + 1\n}\nstruct S;\nimpl S {\n    fn dead1(&self) -> u32 { 1 + 1 }\n    fn dead2(&self) -> u32 { 2 + 2 }\n    fn dead3(&self) -> u32 { 3 + 3 }\n}\nfn f() -> u32 { 1 }\nfn main() { let _ = S; println!("{}", f()); }\n', {'main': [('    1 + 1\n', '    1 + 2\n')]}, {'main': [('    1 + 1\n', '    let x = 1;\n    x + 2\n'), ('{ 1 }', '{ 1 + 1 }')]}, {'main': [('{ 1 + 1 }', '{ 1 + 5 }')]}, {'main': [('{ 1 }', '{ alone() }')]})
case('an unneeded import of a trait', '#![allow(dead_code)]\nmod m { pub trait Tr { fn go(&self) -> u32 { 5 } } impl Tr for super::S {} }\n#[derive(Clone)] struct S;\nimpl S { fn go(&self) -> u32 { 1 } }\nfn f() -> u32 {\n    S.go() + 0\n}\nfn main() { println!("{}", f()); }\n', {'main': [('S.go() + 0', 'use m::Tr; S.go() + 1')]}, {'main': [('S.go() + 0', 'use m::Tr; S.go() + Tr::go(&S)')]}, {'main': [('S.go() + 0', 'S.go() + 7')]})
D_ = '''struct S(u32, u8);
#[allow(clippy::all)] enum E { A, B }
macro_rules! bee { () => { E::B } }
macro_rules! two { (a) => { 1 }; (b) => { 2 } }
const LIMIT: u32 = 5;
mod n { pub const DEEP: u32 = 6; }
fn num(e: E) -> u32 { match e { E::A => 1, E::B => 2 } }
fn r#match() -> u32 { 9 }
fn f(s: &S) -> u32 {
    s.0
}
fn main() { println!("{} {} {}", f(&S(1, 2)), num(E::A), two!(a)); }
fn never() -> E { bee!() }
'''
case('unused in the full build', D_, *[{'main': [('    s.0', '    ' + x)]} for x in ('s.0 + 3', 's.0 + 4 * 2', '{\n    s.0\n    }')])
for n, x in {'field': 's.0 + s.1 as u32', 'variant': 's.0 + num(bee!())', 'raw name': 's.0 + r#match()', 'constant': 's.0 + LIMIT', 'alias': 'use n::DEEP as D; s.0 + D', 'pattern': 'let S(a, b) = s; a + *b as u32'}.items(): case('now used, ' + n, D_, {'main': [('    s.0', '    ' + x)]})
case('now used, macro rule', '#![warn(unused_macro_rules)]\n' + D_, {'main': [('    s.0', '    s.0 + two!(b)')]})
N_ = 'fn f() -> u32 {\n    1 + 1\n}\n\nfn dead(x: u32) -> u32 {\n    let y = match x {\n        0 => 1,\n\n        1 => 2,\n        _ => 3,\n    };\n    x\n}\nstruct T { a: u32, b: u32 }\nimpl T {\n    fn one(&self) -> u32 { self.a }\n    fn g(&self) -> u32 { self.a + 1 }\n    fn two(&self) -> u32 { self.a }\n}\nfn main() { println!("{} {}", f(), T { a: 1, b: 2 }.g()); }\n'
more = [{'main': [('    1 + 1\n', '    1\n' + '    + 1\n' * n)]} for n in (2, 5, 95)] + [{'main': [('self.a + 1', 'self.a + 2')]}]
case('numbers in the margin', N_, *more)
case('short messages', N_, *more, args=['--message-format=short'])
case('code after the brace', 'fn f() -> u32 { 1 + 1 } fn dead() {}\nfn main() { println!("{}", f()); }\n', {'main': [('1 + 1', '1 + 100')]}, {'main': [('1 + 1', '1\n + 1')]})
X_ = {'src/main.rs': 'fn f() -> u32 { l::twice!(4) }\nfn main() { println!("{} {}", f(), l::show(3)); }\n', 'l/Cargo.toml': '[package]\nname = "l"\nversion = "0.1.0"\nedition = "2024"\n', 'l/src/lib.rs': '#[macro_export] macro_rules! twice { ($e:expr) => { $e * 2 } }\npub fn show(x: u32) -> String {\n    format!("{x}")\n}\n'}
case('a macro of a library', X_, *[{'files': {'l/src/lib.rs': X_['l/src/lib.rs'].replace('format!("{x}")', b)}} for b in ('format!("<{x}>")', 'format!("{:?}", (x..9).map(|i| i.pow(2)).collect::<std::collections::VecDeque<_>>())', 'let mut v = vec![x, 9, 2]; v.sort(); format!("{v:?}")')], {'main': [('4)', '5)')]}, toml='[dependencies]\nl = { path = "l" }\n')

def package(n, more=''): return f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2024"\n' + more
for kind in ('crate-type = ["rlib"]', 'crate-type = ["cdylib", "rlib"]', ''):
    main = 'fn main() { println!("{}", m::m()); }\n'
    case('a crate between, ' + (kind or 'optimized'), {'src/main.rs': main, 'm/Cargo.toml': package('m', (f'[lib]\n{kind}\n' if kind else '') + '[dependencies]\nk = { path = "../k" }\n'), 'm/src/lib.rs': 'pub fn m() -> u32 { k::k() }\n', 'k/Cargo.toml': package('k'), 'k/src/lib.rs': 'pub fn k() -> u32 { 1 }\n'},
         *[{'files': {'k/src/lib.rs': f'pub fn k() -> u32 {{ {k} }}\n'}, 'main': [('"{}"', f'"{m}{{}}"')]} for k, m in ((2, ''), (2, 'edited '), (2, 'again '), (3, 'again '), (3, 'more '), (1, ''))], toml='[dependencies]\nm = { path = "m" }\n' + ('' if kind else '[profile.dev.package.m]\nopt-level = 2\n'))
def chain(k, l, by=None): return {'files': {'k/src/lib.rs': f'pub fn k() -> u32 {{ {k} }}\n', 'l/src/lib.rs': f'pub fn l() -> u32 {{ k::k() + {l} }}\n'}, 'by': by}
for by in ('rustc', 'left alone'):
    case('a library replaced, ' + by, {'src/main.rs': 'fn main() { println!("{}", m::m()); }\n', 'm/Cargo.toml': package('m', '[dependencies]\nl = { path = "../l" }\n'), 'm/src/lib.rs': 'pub fn m() -> u32 { l::l() }\n',
         'l/Cargo.toml': package('l', '[dependencies]\nk = { path = "../k" }\n'), **chain(1, 0)['files'], 'k/Cargo.toml': package('k')}, chain(2, 0), chain(1, 0, by), chain(1, 10), chain(3, 10), chain(4, 10, by), chain(4, 20), chain(4, 20, by), chain(5, 20), chain(1, 0, by), chain(1, 30), chain(1, 0), toml='[dependencies]\nm = { path = "m" }\n')
case('first use of a crate', {'src/main.rs': 'fn f() -> u32 { k::k() }\nfn main() { println!("{} {}", f(), Box::new(1)); }\n', 'k/Cargo.toml': package('k', '[dependencies]\nz = { path = "../z" }\n'), 'k/src/lib.rs': 'pub fn k() -> u32 { 1 }\n', 'z/Cargo.toml': package('z'), 'z/src/lib.rs': 'pub fn z() -> u32 { 26 }\n',
     'a/Cargo.toml': package('a'), 'a/src/lib.rs': 'use std::{alloc::{GlobalAlloc, Layout, System}, sync::atomic::{AtomicU32, Ordering::Relaxed}};\npub struct A; pub static N: AtomicU32 = AtomicU32::new(0);\nunsafe impl GlobalAlloc for A { unsafe fn alloc(&self, l: Layout) -> *mut u8 { N.fetch_add(1, Relaxed); unsafe { System.alloc(l) } } unsafe fn dealloc(&self, p: *mut u8, l: Layout) { unsafe { System.dealloc(p, l) } } }\n#[global_allocator] static G: A = A;\n#[inline] pub fn used() -> bool { N.load(Relaxed) > 0 }\n'},
     {'files': {'k/src/lib.rs': 'pub fn k() -> u32 { z::z() }\n'}}, {'files': {'k/src/lib.rs': 'pub fn k() -> u32 { z::z() }\n'}, 'main': [('k::k()', 'k::k() + 1')]}, {'main': [('{ k::k() }', '{ let b = Box::new(5); *b + a::used() as u32 }')]}, toml='[dependencies]\nk = { path = "k" }\na = { path = "a" }\n')
case('constants in a body', '#![allow(dead_code)]\nconst unsafe fn u() -> usize { 3 }\nconst fn v() -> usize { 3 }\nstruct N<const K: usize>;\nimpl<const K: usize> N<K> { fn n() -> usize { K } }\nfn f() -> usize {\n    1 + 1\n}\nfn main() { println!("{}", f()); }\n',
     *[{'main': [('1 + 1', x)]} for x in ('[0u8; v()].len()', '[0u8; u()].len()', 'N::<{ u() }>::n()', 'let c = || [0u8; u()].len(); c()', '[0u8; unsafe { v() }].len()', '[0u8; unsafe { u() }].len()', '#[must_use] let x = 2; x', '#[cold] let x = 2; x', '[0u8; 1 / 0].len()', 'std::mem::size_of::<[u8; u()]>()', 'async { [0u8; u()].len() }; 1', 'N::<{ v() + 1 }>::n()')])
case('a macro that keeps a thread', {'src/main.rs': 'const C: u32 = p::one!();\nfn f() -> u32 { C }\nfn main() { println!("{}", f()); }\n', 'p/Cargo.toml': package('p', '[lib]\nproc-macro = true\n'), 'p/src/lib.rs': 'use proc_macro::TokenStream; use std::sync::{Mutex, mpsc::{Receiver, Sender, channel}};\nstatic W: Mutex<Option<(Sender<u32>, Receiver<u32>)>> = Mutex::new(None);\n#[proc_macro] pub fn one(_: TokenStream) -> TokenStream { let mut w = W.lock().unwrap(); let (a, b) = w.get_or_insert_with(|| { let (a, x) = channel(); let (y, b) = channel(); std::thread::spawn(move || for i in x { y.send(i + 1).unwrap(); }); (a, b) }); a.send(4).unwrap(); b.recv().unwrap().to_string().parse().unwrap() }\n'},
     {'main': [('{ C }', '{ C + p::one!() }')]}, {'main': [('{ C }', '{ C + 7 }')]}, toml='[dependencies]\np = { path = "p" }\n')
case('a trait now used', '#![allow(unused_macros)]\ntrait Ext { fn go(&self) -> u32 { 5 } }\nimpl Ext for u32 {}\nstruct W(u32);\nfn f(w: &W) -> u32 {\n    1 + 1\n}\nfn main() { println!("{}", f(&W(3))); }\n', *[{'main': [('1 + 1', x)]} for x in ('1 + 2', '7u32.go()')])
case('a field now used', 'struct W(u32);\nfn f(w: &W) -> u32 {\n    1 + 1\n}\nfn main() { println!("{}", f(&W(3))); }\n', {'main': [('1 + 1', 'w.0 + 2')]})
case('an unused parameter', 'fn f(k: u32, mut m: u32) -> u32 {\n    m\n}\nfn main() { println!("{}", f(1, 2)); }\n', *[{'main': [('    m\n', f'    {b}\n')]} for b in ('m + 1', 'k + m', 'm += k; m', '7')])
case('an expected warning', '#![expect(unused_variables)]\nfn f() -> u32 {\n    1 + 1\n}\nfn main() { println!("{}", f()); }\n', {'main': [('1 + 1', 'let x = 1; 2')]})

for where, text in {'crate': '#![expect(unused_variables)]\nfn f() -> u32 {\n    let x = 1; 2\n}\n', 'module': '#[expect(unused_variables)] mod m { pub fn f() -> u32 {\n    let x = 1; 2\n} }\nuse m::f;\n', 'impl': 'struct S;\n#[expect(unused_variables)] impl S { fn f() -> u32 {\n    let x = 1; 2\n} }\nfn f() -> u32 { S::f() }\n',
                    'function': '#[expect(unused_variables)] fn f() -> u32 {\n    let x = 1; 2\n}\n', 'body': 'fn f() -> u32 {\n    #[expect(unused_variables)] let x = 1; 2\n}\n'}.items():
    case('an expectation no longer met, ' + where, text + 'fn main() { println!("{}", f()); }\n', {'main': [('x = 1; 2', 'x = 1; 3')]}, {'main': [('x = 1; 2', 'x = 1; x')]}, {'main': [('x = 1; 2', 'x = 1; x + 1')]}, {'main': [('x = 1; 2', 'x = 1; 4')]})

def interrupted():
    """A build that is stopped must not replace the program of a later one."""
    d = W/'interrupted/x'; text = 'const fn s(n: u64) -> u64 { let mut i = 0; while i < n { i += 1; } 111 }\nfn f() -> u64 { 1 }\nfn main() { println!("{}", f()); s(1); }\n'; (d/'src').mkdir(parents=True); m = d/'src/main.rs'; m.write_text(text); (d/'Cargo.toml').write_text('[package]\nname = "x"\nversion = "0.1.0"\nedition = "2024"\n[workspace]\n[lints.rust]\nlong_running_const_eval = "allow"\n'); build(d, True, {}); ready(d); out = []
    m.write_text(text.replace('{ 1 }', '{ const { s(100_000_000_000) } }')); e = {**os.environ, 'RUSTC_WRAPPER': str(HERE/'bin/edit-only')}
    p = subprocess.Popen(['cargo', 'build', '--offline', '-q'], cwd=d, env=e, start_new_session=True, stderr=subprocess.DEVNULL, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)); time.sleep(0.4); running = p.poll() is None; os.killpg(p.pid, signal.SIGINT); p.wait()
    t = time.time(); m.write_text(text.replace('{ 1 }', '{ 222 }')); build(d, True, {}); a = run(d, {})[1]; took = time.time() - t; time.sleep(1); build(d, True, {}); b = run(d, {})[1]; ok = running and a == b == '222\n' and took < 5; return 'an interrupted build', [f'    {"same" if ok else "DIFFERENT"} | stopped while running: {running}, then {a.strip()}, later {b.strip()}']
def inherited():
    """The background process must not keep files of the caller open."""
    d = W/'inherited/x'; (d/'src').mkdir(parents=True); (d/'src/main.rs').write_text(O); (d/'Cargo.toml').write_text('[package]\nname = "x"\nversion = "0.1.0"\nedition = "2024"\n[workspace]\n'); t = time.time()
    r, w = os.pipe(); p = subprocess.Popen(['cargo', 'build', '--offline', '-q'], cwd=d, env={**os.environ, 'RUSTC_WRAPPER': str(HERE/'bin/edit-only')}, pass_fds=[w]); os.close(w); p.wait(); done = time.time(); ready(d); os.set_blocking(r, False)
    try: closed = os.read(r, 1) == b''
    except BlockingIOError: closed = False
    return 'files of the caller', [f'    {"same" if closed else "DIFFERENT"} | closed: {closed}']
def restarted():
    """A background process that died is replaced."""
    d = W/'restarted/x'; (d/'src').mkdir(parents=True); m = d/'src/main.rs'; m.write_text(O); (d/'Cargo.toml').write_text('[package]\nname = "x"\nversion = "0.1.0"\nedition = "2024"\n[workspace]\n'); build(d, True, {}); ready(d); s = next(d.glob('target/debug/edit-only/*/*/socket')); subprocess.run(['pkill', '-f', '--', f'--serve {d}/']); time.sleep(0.2); out = []
    for i in range(3): m.write_text(O.replace('{ 1 }', f'{{ 1 + {i} }}')); build(d, True, {}); out.append(run(d, {})[1].strip()); time.sleep(0.7)
    l = (d.parent/'log').read_text().split('\n')[-2]; ok = out == ['1', '2', '3'] and 'from snapshot' in l; return 'a background process that died', [f'    {"same" if ok else "DIFFERENT"} | {out} {l[:60]}']
try:
    jobs = [lambda n=n, s=s: check(n, s) for n in CASES for s in (True, False) if not sys.argv[1:] or n in sys.argv[1:]] + [f for f in (interrupted, inherited, restarted) if not sys.argv[1:] or f.__name__ in sys.argv[1:]]; bad = steps = 0
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for name, lines in pool.map(lambda j: j(), jobs):
            wrong = sum('DIFFERENT' in l or 'differs' in l for l in lines); bad += wrong; steps += len(lines); paths = {}
            for l in lines: paths[l.split('| ')[-1].split('\n')[0]] = paths.get(l.split('| ')[-1].split('\n')[0], 0) + 1
            print(f'{name:48} {"ok" if not wrong else "WRONG"} | ' + ', '.join(f'{n} {p[:90]}' for p, n in paths.items())); [print(l) for l in lines if 'DIFFERENT' in l or 'differs' in l]
    print(f'{steps - bad} of {steps} the same'); sys.exit(bad > 0)
finally: time.sleep(0.3); shutil.rmtree(W, ignore_errors=True)
