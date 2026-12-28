#!/usr/bin/env python3
"""Is a build that leaves dependents out the same as a clean one? edits.py RUSTC CARGO WRAPPER   (FLAGS: more options for rustc)
A chain of crates that take over code from each other: generic, inline, const, macros, closures, shared instances. After
each edit in the chain, the program's output (results, panic positions, backtraces with lines) and Cargo's warnings have to be
those of a build from nothing."""
import difflib, os, pathlib, re, shutil, subprocess, sys, tempfile
RUSTC, CARGO, WRAPPER = (os.path.abspath(p) for p in sys.argv[1:4])
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO_PROFILE', 'CARGO_INCREMENTAL'))}  # these would override what is tested
FILES = {
'Cargo.toml': '[workspace]\nmembers = ["a", "b", "c", "n", "p", "app"]\nresolver = "3"\n[profile.dev]\nopt-level = OPT\ndebug = "DEBUG"\nincremental = INC\n',
**{f'{n}/Cargo.toml': f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\n{deps}' for n, deps in
   dict(a='', b='a = { path = "../a" }\n', c='a = { path = "../a" }\nb = { path = "../b" }\n', app='a = { path = "../a" }\nb = { path = "../b" }\nc = { path = "../c" }\nn = { path = "../n" }\n', n='p = { path = "../p" }\n', p='[lib]\nproc-macro = true\n').items()},
# what rustc does not tell the wrapper: a C library, and what a macro reads by itself
'n/build.rs': '''use std::{env, process::Command};
fn main() {
    let out = env::var("OUT_DIR").unwrap();
    println!("cargo:rerun-if-changed=src/x.c\\ncargo:rerun-if-changed=data");
    assert!(Command::new("cc").args(["-c", "-fPIC", "src/x.c", "-o", &format!("{out}/x.o")]).status().unwrap().success());
    let _ = std::fs::remove_file(format!("{out}/libx.a"));
    assert!(Command::new("ar").args(["crs", &format!("{out}/libx.a"), &format!("{out}/x.o")]).status().unwrap().success());
    println!("cargo:rustc-link-search=native={out}\\ncargo:rustc-link-lib=static=x\\ncargo:rustc-env=BUILD_NOTE={}", std::fs::read_to_string("data/note").unwrap().trim());
}
''',
'n/src/x.c': 'int x(void) { return 1; }\n', 'n/data/note': 'one\n',
'n/src/lib.rs': 'unsafe extern "C" { safe fn x() -> i32; }\npub fn native() -> String { format!("{} {:?}", x(), p::note!()) }\n',
'p/src/lib.rs': '''use proc_macro::TokenStream;
#[proc_macro] pub fn note(_: TokenStream) -> TokenStream {
    let file = std::fs::read_to_string(format!("{}/data/note", std::env::var("CARGO_MANIFEST_DIR").unwrap())).unwrap();
    format!("({:?}, {file:?})", std::env::var("BUILD_NOTE").unwrap()).parse().unwrap()
}
''',
'a/src/mac.rs': '''/*MACTOP*/
#[macro_export] macro_rules! make { ($n:ident) => { #[inline(never)] pub fn $n() -> u32 { $crate::trace("made"); 1 } }; }
macro_rules! private_macro { () => { 1 } } pub(crate) use private_macro;
''',
'a/src/waits.rs': '''/*WTOP*/
use std::{future::Future, pin::pin, sync::Arc, task::{Context, Poll, Wake}};
struct Quiet; impl Wake for Quiet { fn wake(self: Arc<Self>) {} }
pub fn run<F: Future>(f: F) -> F::Output { let mut f = pin!(f); let w = Arc::new(Quiet).into(); loop { if let Poll::Ready(x) = f.as_mut().poll(&mut Context::from_waker(&w)) { return x } } }
pub struct Loud(pub &'static str); impl Drop for Loud { fn drop(&mut self) { println!("drop {}", self.0); } }
pub async fn pause() { let mut done = false; std::future::poll_fn(move |c| if done { Poll::Ready(()) } else { done = true; c.waker().wake_by_ref(); Poll::Pending }).await }
pub async fn wait(x: u32) -> u32 { /*WAIT*/ let kept = [x; 4]; pause().await; crate::trace("wait"); /*AFTER*/ kept[1] }
pub struct Waiter(pub u32); impl Waiter { pub async fn method(&self, x: u32) -> u32 { /*WAITM*/ let kept = [x + self.0; 4]; let _l = Loud("method"); pause().await; crate::trace("method"); kept[2] } }
pub async fn wait_for<T: Copy>(x: T) -> T { /*WAITG*/ let kept = [x; 2]; pause().await; crate::trace("wait_for"); kept[1] }
''',
'a/src/helpers.rs': '''/*HTOP*/
macro_rules! fail { () => { unreachable!() }; } pub(crate) use fail;
macro_rules! ensure { ($c:expr) => { assert!($c) }; } pub(crate) use ensure;
''',
'a/src/tracked.rs': '''/*TRTOP*/
use std::panic::Location;
#[track_caller] #[inline(never)] pub fn tracked() -> &'static Location<'static> { Location::caller() }
pub trait Where { fn at(&self) -> &'static Location<'static>; }
pub struct Spot; impl Where for Spot { #[track_caller] #[inline(never)] fn at(&self) -> &'static Location<'static> { Location::caller() } }
''',
'a/src/lib.rs': '''mod inner; mod mac; mod helpers; mod tracked; pub mod waits;
#[allow(unused_imports)] use mac::private_macro;
pub use tracked::*;
pub fn fails<T>(_: T) -> u32 { helpers::fail!() }
pub fn ensures<T>(_: T, x: u32) -> u32 { helpers::ensure!(x > 5); x }
pub fn column<T>(_: T, v: &[u32]) -> u32 { let _s = /*WIDE*/""; v[7] }
#[derive(Default)] enum Hue { #[default] Red, Green }
pub struct Probe; pub trait Which { fn which(self) -> u32; } impl Which for &Probe { fn which(self) -> u32 { 2 } }
pub mod names { pub fn existing() -> u32 { 1 } }
#[derive(Default)] pub struct Painted { hue: Hue } pub fn painted() -> Painted { let _ = Hue::Red; Painted { hue: Hue::Green } }
impl Painted { pub fn number(&self) -> u32 { match self.hue { Hue::Red => 1, _ => 2 } } }
pub use inner::*;
use std::panic::Location;
/*TOP*/
pub fn private_body(x: u32) -> u32 { let y = x + 1; y * 2 /*BODY*/ }
fn hidden(x: u32) -> String { let s = "hidden"; format!("{s} {x}") /*HIDDEN*/ }
pub fn uses_hidden(x: u32) -> String { hidden(x) }
/*MIDDLE*/
pub fn generic<T: std::fmt::Debug>(t: T) -> String { trace("generic"); format!("{t:?}") }
#[inline] pub fn inlined(x: u32) -> u32 { trace("inlined"); x + 3 }
#[inline(never)] pub fn trace(what: &str) {
    let b = std::backtrace::Backtrace::force_capture().to_string();
    let lines: Vec<&str> = b.lines().map(str::trim).collect();
    for w in lines.windows(2) { if w[1].starts_with("at ./") || w[1].contains("/src/") && !w[1].contains("/rustc/") && !w[1].contains("library/") { println!("{what}: {} {}", w[0].split_once(": ").map_or(w[0], |x| x.1), w[1].rsplit("/w/").next().unwrap()); } }
}
#[track_caller] pub fn here() -> String { Location::caller().to_string() }
pub fn my_line() -> u32 { line!() }
pub const fn constant(x: u32) -> u32 { x + 4 }
pub trait Shape { fn area(&self) -> u32 { trace("area"); 5 } }
pub fn closure() -> impl Fn(u32) -> u32 + Clone { move |x| { trace("closure"); x + 6 } }
#[macro_export] macro_rules! check { ($e:expr) => { if !$e { println!("failed {} at {}:{}", stringify!($e), line!(), column!()); $crate::trace("macro"); } }; }
#[derive(Debug, Clone, PartialEq, Default)] pub struct Point { pub x: u32, pub name: String }
struct Wrapper<T>(T);
impl<T> Shape for Wrapper<T> { /*WRAPPER*/ }
trait Secret { fn secret(&self) -> u32 { 1 } }
impl<T> Secret for Wrapper<T> { /*SECRET*/ }
fn far(x: u32) -> u32 { x + 7 }
#[inline] pub fn wrapped<T>(t: T) -> u32 { Wrapper(t).area() /*WRAPPED*/ }
#[inline] pub fn secret<T>(t: T) -> u32 { Wrapper(t).secret() }
#[inline] pub fn calls_far<T>(_: T) -> u32 { far(1) }
/*END*/
''',
'a/src/inner.rs': '''/*INNERTOP*/
pub fn inner_private() -> u32 { 11 /*INNER*/ }
pub fn sorted<T: Ord + Clone>(v: &[T]) -> Vec<T> { let mut v = v.to_vec(); v.sort(); crate::trace("sorted"); v }
pub fn shared_instance() -> usize { sorted(&[3u16, 1, 2]).len() }
pub struct Thing; pub struct Cnt(pub u32); pub const ZERO: Cnt = Cnt(0); /*GAP*/ impl Cnt { #[inline(never)] pub fn add(&mut self) { self.0 += 1 } }
#[inline] pub fn at(v: &[u32]) -> u32 { let _s = /*WIDTH*/""; v[7] }
/*INNEREND*/
''',
'b/src/lib.rs': '''/*TOP*/
#[macro_use] extern crate a;
a::make!(made);
pub fn text() -> &'static str { stringify!(text) }
pub fn uses_private_macro() -> u32 { private_macro!() }
pub fn by_pointer() -> String { let f: fn() -> &'static std::panic::Location<'static> = a::tracked; let d: &dyn a::Where = &a::Spot; format!("{} {}", f(), d.at()) }
pub fn send<T: Send>(t: T) -> T { t }
pub async fn both_waits() -> u32 { let _l = a::waits::Loud("b"); a::waits::wait(1).await + a::waits::wait_for(2u32).await + a::waits::Waiter(1).method(2).await }
pub fn sizes() -> usize { std::mem::size_of_val(&a::waits::wait(1)) }
pub fn quotes(p: &a::Thing) { let _q = p.clone(); a::ZERO.add() }
pub fn at_generic<T>(_: T, v: &[u32]) -> u32 { a::at(v) }
pub fn unpolled() { let w = a::waits::Waiter(1); drop(send(w.method(1))); drop(send(a::waits::wait(3))) }
pub fn boom(n: u32) -> u32 { match n { 0 => a::fails(1u8), 1 => a::ensures(1u8, 1), _ => a::column(1u8, &[]) } }
pub fn size() -> usize { std::mem::size_of::<a::Painted>() + std::mem::size_of::<Option<a::Painted>>() }
pub fn wrap(x: u32) -> String { /*BODY*/ a::check!(x > 100); format!("{} {} {}", a::generic(vec![x]), a::inlined(x), a::here()) }
pub fn wrap_generic<T: std::fmt::Debug + Clone>(t: T) -> String { a::check!(1 > 2); let p = a::generic((t, 1u8)); a::trace("wrap_generic"); p }
#[inline] pub fn both(x: u32) -> u32 { a::inlined(x) + a::constant(1) }
pub struct Square; impl a::Shape for Square {}
pub fn closures(x: u32) -> u32 { let unused = 1; a::closure()(x) }
#[inline] pub fn via<T>(t: T) -> u32 { a::wrapped(t) }
#[inline] pub fn via_secret<T>(t: T) -> u32 { a::secret(t) }
pub fn sorted() -> Vec<u16> { a::sorted(&[9u16, 8]) }
/*END*/
''',
'c/src/lib.rs': '''/*TOP*/
use a::{Shape, Which, names::*};
pub fn meaning() -> String { drop(1u8); let p = a::Painted::default(); format!("{} {} {}", existing(), a::Probe.which(), p.number()) }
pub fn all() -> String { /*BODY*/
    let p = a::Point { x: 1, name: "n".into() };
    format!("{} {} {:?} {} {} {:?} {} {} {} {}", b::wrap(1), b::wrap_generic("t"), p.clone(), b::both(2), b::Square.area(), b::sorted(), b::closures(3), a::generic(p), a::my_line(), a::shared_instance())
}
pub fn waits() -> String { b::unpolled(); let f = b::send(b::both_waits()); format!("{} {} {}", std::mem::size_of_val(&f), b::sizes(), a::waits::run(f)) }
pub fn at_column() -> u32 { b::at_generic(1u8, &[]) }
pub fn indirect() -> String { format!("{} {} {}", b::via(1u8), b::via_secret(2u16), a::calls_far(1i8)) }
/*END*/
''',
'app/src/main.rs': '''fn main() {
    println!("{} {} {} {}", c::all(), c::meaning(), b::text(), c::waits()); println!("{}", c::indirect()); println!("{} {} {}", a::private_body(1), a::uses_hidden(2), a::inner_private());
    println!("{} {:?}", b::wrap_generic(1.5), a::sorted(&["b", "a"])); a::check!(false);
    println!("{} {} {} {} {} {}", n::native(), b::made(), b::uses_private_macro(), b::by_pointer(), b::size(), a::painted().number());
    std::panic::set_hook(Box::new(|i| { println!("{}", i.location().unwrap()); a::trace("hook") }));
    for i in 0..3 { let _ = std::panic::catch_unwind(|| b::boom(i)); } let _ = std::panic::catch_unwind(|| c::at_column());
}
'''}
A, I, B, C = 'a/src/lib.rs', 'a/src/inner.rs', 'b/src/lib.rs', 'c/src/lib.rs'
X, M, H, T, W = 'n/src/x.c', 'a/src/mac.rs', 'a/src/helpers.rs', 'a/src/tracked.rs', 'a/src/waits.rs'
EDITS = [  # file, old, new; each on top of the ones before
 (A, '/*BODY*/', '+ 1 /*BODY*/'), (A, 'x + 1; y', 'x + 1111; y'), (A, '"hidden"', '"a longer text"'), (A, '/*BODY*/', '+ (|| 5)() /*BODY*/'),
 (A, '/*HIDDEN*/', '; let v = vec![x; 3]; assert!(v.len() == 3); format!("{v:?}") /*HIDDEN*/'), (A, '/*MIDDLE*/', '// one line\n/*MIDDLE*/'), (A, '/*TOP*/', '\n\n/*TOP*/'),
 (I, '11', '12'), (I, '/*INNER*/', '+ [1u32, 2].iter().map(|x| x * 2).sum::<u32>() /*INNER*/'), (I, '/*INNERTOP*/', '// new\n/*INNERTOP*/'), (I, '/*INNEREND*/', 'pub fn unrelated() {}\n/*INNEREND*/'),
 (B, '/*BODY*/', 'let _z = x + 1; /*BODY*/'), (B, '/*TOP*/', '// b\n/*TOP*/'), (B, 'a::constant(1)', 'a::constant(2)'), (C, '/*BODY*/', 'println!("c");/*BODY*/'),
 (A, '/*BODY*/', '+ { let v: Vec<[u16; 5]> = Vec::with_capacity(2); v.len() as u32 } /*BODY*/'), (A, '/*BODY*/', '+ generic([1u64; 2]).len() as u32 /*BODY*/'),
 (A, '+ generic([1u64; 2]).len() as u32 ', ''), (A, 'x + 3', 'x + 33'), (A, 'x + 4', 'x + 44'), (A, 'x + 6', 'x + 66'), (A, 'println!("failed {}', 'println!("bad {}'), (A, '5 }', '55 }'),
 (A, '/*BODY*/', '+ sorted(&[1u16, 2]).len() as u32 /*BODY*/'), (I, 'sorted(&[3u16, 1, 2]).len()', '7'), (A, '+ sorted(&[1u16, 2]).len() as u32 ', ''),
 (A, 'pub x: u32,', 'pub x: u32, pub z: u8,'), (C, 'x: 1,', 'x: 1, z: 2,'), (B, 'let unused = 1; ', ''), (B, '/*END*/', 'pub fn w() { let t = 1; }\n/*END*/'), (A, 'let y = x', 'let u = 1; let y = x'),
 (A, '/*END*/', '#[deprecated] pub fn old() {}\n/*END*/'), (B, '/*END*/', 'pub fn o() { a::old() }\n/*END*/'), (A, '#[deprecated] pub fn old', 'pub fn old'), (A, 'let s = "a longer text"', 'let s = "s"'),
 # what a private type does, which only generic code of others can see
 (A, '/*WRAPPER*/', 'fn area(&self) -> u32 { 77 }'), (A, '/*SECRET*/', 'fn secret(&self) -> u32 { 88 }'), (A, '{ 88 }', '{ 89 }'),
 (A, 'trait Secret', 'impl<T> Drop for Wrapper<T> { fn drop(&mut self) { println!("dropped"); } }\ntrait Secret'), (A, 'println!("dropped")', 'println!("gone")'),
 (A, 'fn far(x: u32) -> u32 { x + 7 }', 'fn far(x: u64) -> u32 { x as u32 + 8 }'), (A, 'fn far(x: u64) -> u32', '#[track_caller] fn far(x: u64) -> u32'),
 (A, 'struct Wrapper<T>(T);', 'struct Wrapper<T>(T, u64);'.replace('(T, u64)', '(T)') + ' // same'), (A, '#[inline] pub fn wrapped<T>(t: T) -> u32 { Wrapper(t).area()', '#[inline] pub fn wrapped<T>(t: T) -> u32 { Wrapper(t).area() + 1'),
 (X, '1', '2'), ('n/data/note', 'one', 'two'), (M, '/*MACTOP*/', '// new\n/*MACTOP*/'), (M, '{ 1 }', '{ 2 }'), (H, '/*HTOP*/', '// new\n/*HTOP*/'), (H, 'macro_rules! fail', '#[collapse_debuginfo(yes)] macro_rules! fail'),
 (T, '/*TRTOP*/', '// new\n/*TRTOP*/'), (A, '/*WIDE*/', '/*WI\u00c9*/'), (A, 'Red, Green', 'Red, Green, Blue(u64)'),
 (I, '/*INNERTOP*/', '// again\n/*INNERTOP*/'), (I, '/*GAP*/', '\n/*GAP*/'), (I, '/*WIDTH*/', '/*WI\u00c9H*/'), (I, 'H*/""', '\u4e2d*/""'), (I, '\u4e2d*/""', '\u00e9H*/""'),
 # new names and impls that change what the code of others means
 (A, 'pub mod names {', 'pub mod names { pub fn drop<T>(_: T) { println!("another drop") }'), (A, 'pub struct Probe;', 'pub struct Probe; impl Which for Probe { fn which(self) -> u32 { 1 } }'),
 (A, 'pub struct Probe;', 'pub struct Probe; impl Drop for Painted { fn drop(&mut self) { println!("painted") } }'), (A, 'pub struct Probe;', 'pub struct Probe; #[macro_export] macro_rules! stringify { ($($t:tt)*) => { "mine" }; }'),
 # futures: lines, what is kept while waiting, what is dropped, and code without influence on either
 (W, '/*WTOP*/', '// new\n/*WTOP*/'), (W, '/*WAIT*/', 'let x = x + 1; /*WAIT*/'), (W, '/*WAIT*/', 'let _l = Loud("kept"); /*WAIT*/'), (W, '[x; 4]', '[x; 9]'), (W, '/*AFTER*/', 'println!("after"); /*AFTER*/'), (W, '/*WAITG*/', 'let _l = Loud("generic"); /*WAITG*/'), (W, '/*WAITM*/', 'let x = x + 1; println!("{x}"); /*WAITM*/'), (W, '/*WAITM*/', 'let _k = Loud("more"); /*WAITM*/'),
]
WARN = re.compile(r'^(\s+(Compiling|Finished|Fresh|Running|Blocking).*|)$')
bad = compiled = left = count = 0
EXTRA = os.environ.get('CARGO_ARGS', '').split()  # not for the builds from nothing
def remove(folder):
    """Bald still writes its cache when the build is over, so a folder may get new files while it is removed."""
    while folder.exists(): shutil.rmtree(folder, ignore_errors=True)
def right_linker(program):
    """With -fuse-ld=mold in FLAGS, was it used? mold leaves its name in the program, Bald (under the name of mold) a folder beside it."""
    assert 'fuse-ld=mold' not in os.environ.get('FLAGS', '') or b'mold ' in program.read_bytes() or any(program.parents[1].rglob('*.bald-cache.d')), f'{program} comes from another linker'
def build(work, target, log=None, wrapper=True):
    env = {**ENV, 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'CARGO_TARGET_DIR': str(target), 'RUSTFLAGS': f'-Zinterface-hash --cap-lints=warn {os.environ.get("FLAGS", "")}', 'CARGO_TERM_COLOR': 'never'}
    if wrapper: env['RUSTC_WRAPPER'] = WRAPPER
    if log: env['BRR_LOG'] = str(log)
    r = subprocess.run([CARGO, 'build', '--offline', '-q', *(EXTRA if wrapper else [])], cwd=work, env=env, capture_output=True, text=True)
    if not r.returncode: right_linker(target / 'debug/app')
    run = subprocess.run([str(target / 'debug/app')], cwd=work, env={**os.environ, 'RUST_BACKTRACE': '1'}, capture_output=True, text=True) if not r.returncode else None
    blocks = sorted(b for b in r.stderr.split('\n\n') if b.strip())
    if r.returncode and '-v' in sys.argv: print('failed:', r.stderr[-1500:])
    return r.returncode, blocks if not r.returncode else [], run and (run.returncode, run.stdout, run.stderr)
for opt, debug, inc in ((0, 'full', 'true'), (0, 'line-tables-only', 'false'), (1, 'full', 'false'), (1, 'line-tables-only', 'true'), (2, 'line-tables-only', 'false')):
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR'), ignore_cleanup_errors=True) as d:
        d = pathlib.Path(d); w = d / 'w'; w.mkdir()
        for f, t in FILES.items():
            p = w / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t.replace('OPT', str(opt)).replace('DEBUG', debug).replace('INC', inc) if f == 'Cargo.toml' else t)
        r = build(w, d / 't')
        if r[0]: sys.exit(subprocess.run([CARGO, 'build', '--offline', '-q'], cwd=w, env={**os.environ, 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': '--cap-lints=warn', 'CARGO_TARGET_DIR': str(d / 'e')}, capture_output=True, text=True).stderr)
        for n, (f, old, new) in enumerate(EDITS):
            if inc == 'true' and re.search('WIDE|WIDTH|H\\*/|\u4e2d', old): continue  # rustc itself has a stale column then: it compares them in bytes, but prints characters
            count += 1; p = w / f; t = p.read_text(); assert old in t, (n, old); p.write_text(t.replace(old, new, 1)); log = d / 'log'; log.unlink(missing_ok=True)
            got = build(w, d / 't', log); clean = build(w, d / f'clean', wrapper=False); remove(d / 'clean')
            lines = log.read_text().split('\n') if log.exists() else []
            same = [re.sub('-.*', '', l[5:]) for l in lines if l.startswith('same')]; did = [re.sub('-.*? because of (.*)', lambda m: '(' + re.sub('/.*/', '', m[1]) + ')', l[9:]) for l in lines if l.startswith('compiled')]
            compiled += len(did); left += len(same)
            if clean[0] and new != 'pub x: u32, pub z: u8,': bad += 1; print(f'edit {n} does not compile, so it tests nothing')
            if got != clean:
                bad += 1; print(f'WRONG opt={opt} {debug} incremental={inc} edit {n} {old!r} -> {new!r}: left out {same}')
                print('\n'.join(l for l in difflib.unified_diff(*('\n'.join(map(str, [r[0], *r[1], *(r[2] or ())])).split('\n') for r in (got, clean)), 'got', 'clean', n=0)))
            elif '-v' in sys.argv: print(f'ok opt={opt} {debug} edit {n} {old!r} -> {new!r}: left out {same}, compiled {did}')
if not left: bad += 1; print('no library was left out, so this tests nothing')
print(f'{count} edits, {bad} wrong; {compiled} libraries compiled, {left} left out'); sys.exit(bad > 0)
