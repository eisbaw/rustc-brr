#!/usr/bin/env python3
"""Does a build after a long history of edits give the program and the messages of a build from nothing? histories.py RUSTC [HISTORIES [STEPS [SEED]]]   (FLAGS: more options)
For what rustc keeps over more than one build (-Zincremental-result-files). Each step switches some of the edits below on or off, in a
program and its library, or changes the options, makes an error, stops a build, or copies the folder. Some builds also check the hash of all results."""
import concurrent.futures, os, pathlib, random, re, shutil, signal, subprocess, sys, tempfile, time
RUSTC = os.path.abspath(sys.argv[1]); HISTORIES, STEPS, SEED = (int(a) for a in (sys.argv[2:] + ['12', '60', '1'][len(sys.argv) - 2:]))
FLAGS = re.sub(r'-Zincremental-result-files=\d+', '', os.environ.get('FLAGS', '')).split()
LIB = '''/*L0*/ use std::fmt::Debug;
#[macro_export] macro_rules! sum { ($($x:expr),*) => {{ let mut s = 0u64; $( s += ($x) as u64; )* /*LM*/ s }}; }
#[macro_export] macro_rules! make { ($n:ident, $t:ty) => { #[derive(Debug, Clone, PartialEq, Default)] pub struct $n { pub a: $t, pub b: Option<Box<$t>> } impl $n { pub fn show(&self) -> String { format!("{self:?} {}", line!()) } } }; }
pub fn show<T: Debug>(t: &T) -> String { /*LG*/ format!("<{t:?}>") }
#[inline] pub fn small(x: u32) -> u32 { x /*LI*/ + 1 }
pub fn plain(x: u32) -> u32 { x /*LP*/ * 2 }
pub const TABLE: &[&str] = &["one", "two", /*LC*/];
pub static WORDS: [&[u8]; 2] = [b"alpha", b"beta"/*LS*/];
pub trait Area { const SIDES: u32; fn area(&self) -> f64; fn name(&self) -> String { format!("{}-gon", Self::SIDES) } }
make!(FromLib, u16);
'''
APP = '''/*A0*/
mod a; mod b; mod c; mod d;
fn main() { a::run(); b::run(); c::run(); d::run(); println!("{}", lib::plain(4)); }
''', '''/*B0*/
use lib::*; use std::collections::BTreeMap;
make!(Local, String); /*B1*/
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)] pub enum Kind { Tiny, Large(u8), Named { n: i32 }, /*BE*/ }
pub static TEXTS: [(&str, &[u8]); 3] = [("a", b"\\x00\\x01"), ("b", b"bytes"), ("c", b""/*BS*/)];
pub const NESTED: &[&[Option<&'static str>]] = &[&[Some("x"), None], &[/*BC*/]];
pub fn count(kinds: &[Kind]) -> BTreeMap<Kind, usize> { let mut m = BTreeMap::new(); for k in kinds { *m.entry(*k).or_default() += 1; } /*BB*/ m }
pub fn run() {
    let l = Local { a: "x".into(), b: Some(Box::new("y".into())) }; println!("{} {}", l.show(), FromLib::default().show());
    println!("{:?} {:?} {:?}", count(&[Kind::Tiny, Kind::Large(3), Kind::Tiny, Kind::Named { n: -1 }]), TEXTS, NESTED);
    println!("{} {}", sum!(1, 2, small(3)), show(&TABLE)); /*BR*/
}
''', '''/*C0*/
use std::{future::Future, pin::pin, task::{Context, Poll, Waker}};
fn block<F: Future>(f: F) -> F::Output { let mut f = pin!(f); let mut c = Context::from_waker(Waker::noop()); loop { if let Poll::Ready(x) = f.as_mut().poll(&mut c) { return x } } }
async fn step(x: u32) -> u32 { /*CS*/ let kept = [x; 3]; std::future::ready(()).await; kept[1] + 1 }
async fn all(n: u32) -> u32 { let mut s = 0; for i in 0..n { s += step(i).await; /*CA*/ } s }
fn adder(k: i64) -> impl Fn(i64) -> i64 { move |x| { let f = |y: i64| y + k; f(x) /*CC*/ } }
fn numbers(n: usize) -> impl Iterator<Item = usize> + Clone { (0..n).filter(|x| x % 2 == 0).map(|x| x * 3 /*CI*/) }
fn unused_one() -> u32 { 7 /*CU*/ }
pub fn run() { println!("{} {} {:?}", block(all(4)), adder(5)(6), numbers(9).collect::<Vec<_>>()); /*CR*/ }
''', '''/*D0*/
use lib::Area; use std::rc::Rc;
struct Square(f64); struct Tri(f64);
impl Area for Square { const SIDES: u32 = 4; fn area(&self) -> f64 { self.0 * self.0 /*DS*/ } }
impl Area for Tri { const SIDES: u32 = 3; fn area(&self) -> f64 { self.0 /*DT*/ } /*DI*/ }
trait Speak { fn speak(&self) -> String; } impl<T: Area> Speak for T { fn speak(&self) -> String { format!("{} {:.1}", self.name(), self.area()) } }
macro_rules! caught { ($e:expr) => { match std::panic::catch_unwind(|| $e) { Ok(v) => format!("{v:?}"), Err(e) => format!("panic {:?}", e.downcast_ref::<String>()) } } }
fn index(v: &[u32], i: usize) -> u32 { /*DX*/ v[i] }
pub fn run() { let all: Vec<Rc<dyn Speak>> = vec![Rc::new(Square(2.0)), Rc::new(Tri(3.0))]; for s in &all { println!("{}", s.speak()); } println!("{} {}", caught!(index(&[1, 2], 1)), caught!(index(&[1, 2], 5))); /*DR*/ }
''', '''/*E0*/
const fn fib(n: u32) -> u64 { let (mut a, mut b, mut i) = (0, 1, 0); while i < n { (a, b) = (b, a + b); i += 1; } a }
const FIBS: [u64; 5] = { let mut r = [0; 5]; let mut i = 0; while i < 5 { r[i] = fib(i as u32 * 7 /*EF*/); i += 1; } r };
static NAMES: &[(&str, fn(u32) -> u32)] = &[("small", lib::small), ("own", own) /*EN*/];
fn own(x: u32) -> u32 { x ^ 0x55 /*EO*/ }
struct Loud(&'static str); impl Drop for Loud { fn drop(&mut self) { println!("drop {}", self.0); } }
fn generic<const N: usize, T: Copy + Into<u64>>(v: [T; N]) -> u64 { v.iter().map(|&x| x.into()).sum::<u64>() * N as u64 /*EG*/ }
pub fn run() { let _l = Loud("end"); println!("{FIBS:?} {:?} {} {}", NAMES.iter().map(|(n, f)| (*n, f(9))).collect::<Vec<_>>(), generic([1u8, 2, 3]), generic([7u32])); println!("{} {}", file!(), line!()); /*ER*/ }
'''
NAMES = ['main.rs', 'a.rs', 'b.rs', 'c.rs', 'd.rs']
# what is put at a mark: new lines, other bodies, new items, warnings, new constants
MORE = {'L0': '\n\n', 'LM': 's += 1;', 'LG': 'let _n = 3; ', 'LI': '+ 7', 'LP': '+ 5', 'LC': '"three", "four"', 'LS': '', 'A0': '// a comment\n\n', 'B0': '\n', 'B1': 'make!(Another, u8); pub fn another() -> String { Another::default().show() }',
    'BE': 'More(u64),', 'BB': 'm.insert(Kind::Large(9), 77);', 'BC': 'Some("deep"), Some("deeper")', 'BR': 'let unused = sum!(4); println!("{:?}", caught());} fn caught() -> &\'static str { "caught"', 'C0': '#![allow(dead_code)]\n', 'CS': 'println!("step {x}");',
    'CA': 'if s > 3 { s += step(s).await; }', 'CC': '+ { let g = |z: i64| z * 2; g(k) }', 'CI': '+ 1', 'CU': '+ missing_docs()', 'CR': 'let x = unused_one();', 'D0': '\n\n\n', 'DS': '+ 0.5', 'DT': '* 1.5', 'DI': 'fn name(&self) -> String { "tri".into() }',
    'DX': 'if i == 1 { return 99 }', 'DR': 'println!("{}", caught!({ let v: Vec<u8> = vec![]; v[3] }));', 'E0': '//! docs\n', 'EF': '+ 1', 'EN': ', ("third", |x| x + 1000)', 'EO': '+ 3', 'EG': '+ 1', 'ER': 'let s: &\'static [&\'static str] = &["promoted", "slice"]; println!("{s:?}"); let mut m = 3;'}
MORE['CU'] = '+ other() } fn other() -> u32 { 1'; del MORE['LS']
ERROR = {'BR': 'let e: u32 = "text";', 'CR': 'nothing();', 'DR': 'let r; { let t = 1; r = &t; } println!("{r}");'}
OPTIONS = [['-Cdebuginfo=2'], ['-Cdebuginfo=line-tables-only'], ['-Cdebuginfo=0', '-Cdebug-assertions=no']]
def write(at, on, error):
    for name, text in [('lib.rs', LIB), *zip(NAMES, APP)]:
        for mark in re.findall(r'/\*(\w\w)\*/', text): text = text.replace(f'/*{mark}*/', ERROR[mark] if mark == error else MORE[mark] if mark in on else '')
        p = at/name
        if not p.exists() or p.read_text() != text: p.write_text(text)
def clean(text):  # several threads give the messages in any order, and the first one of a kind has the note on its lint
    return '\n\n'.join(sorted(re.sub(r'\n +\|\n +\|$|\n +\|$', '', re.sub(r'(?m)^ += note: `#\[(warn|deny).* on by default\n?', '', part).rstrip()) for part in text.split('\n\n')))
def build(at, options, inc, more=(), stop=None):
    seen = []
    for source, kind in ('lib.rs', 'lib'), ('main.rs', 'bin'):
        a = [RUSTC, source, f'--crate-type={kind}', f'--crate-name={"lib" if kind == "lib" else "app"}', '--edition=2024', *FLAGS, *options, *more, *(['--extern=lib'] if kind == 'bin' else []), '-L.', '-Clink-arg=-fuse-ld=mold']
        if inc: a += [f'-Cincremental={inc}']
        p = subprocess.Popen(a, cwd=at, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=os.environ | {'RUSTC_BOOTSTRAP': '1'}, start_new_session=True)
        if stop is not None and kind == 'bin':
            time.sleep(stop)
            try: os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        err = p.communicate()[1]; seen += [p.returncode, clean(err)]
        if p.returncode: return seen
    p = subprocess.run(['./app'], cwd=at, capture_output=True, text=True, timeout=60); return seen + [p.returncode, p.stdout, p.stderr.replace(str(p.args), '')]
def pid(seen): return [re.sub(r"thread 'main' \(\d+\)", "thread 'main'", s) if isinstance(s, str) else s for s in seen]
def history(number):
    rng = random.Random(f'{SEED} {number}'); top = pathlib.Path(tempfile.mkdtemp(prefix='hist', dir=os.environ.get('TESTDIR'))); at = top/'w'; at.mkdir(); ref = top/'r'; bad = []; most = 0; added = 0
    limit = rng.choice([2, 3, 6, 40]); on = set(); options = OPTIONS[0]; log = []
    for step in range(STEPS):
        kind = rng.choices(['edit', 'same', 'options', 'error', 'stop', 'copy', 'big'], [30, 2, 1, 3, 3, 2, 2])[0]; error = None
        if kind in ('edit', 'stop'): on ^= set(rng.sample(sorted(MORE), rng.choice([1, 1, 1, 2, 3])))
        if kind == 'big': on = {m for m in MORE if rng.random() < .5}
        if kind == 'options': options = rng.choice(OPTIONS)
        if kind == 'error': error = rng.choice(sorted(ERROR))
        write(at, on, error); more = [f'-Zincremental-result-files={limit}'] + ['-Zincremental-verify-ich'] * (rng.random() < .3)
        if kind == 'copy' and (at/'inc').exists(): shutil.copytree(at/'inc', at/'inc2', symlinks=True); shutil.rmtree(at/'inc'); (at/'inc2').rename(at/'inc')  # no hard links any more, as from a CI cache
        if kind == 'stop': build(at, options, 'inc', more, rng.random() * .6)
        got = build(at, options, 'inc', more); log.append(f'{kind} {error or ""} {" ".join(sorted(on))} {" ".join(options + more)}')
        shutil.rmtree(ref, ignore_errors=True); ref.mkdir(); write(ref, on, error); want = build(ref, options, None)
        files = len(list(at.glob('inc/app-*/s-*[!g]/query-cache-*.bin'))); most = max(most, files); added += files > 0
        if pid(got) != pid(want): bad.append(f'history {number}, step {step}, limit {limit}: {log[-1]}\n  wanted {want}\n  got    {got}'); break
    shutil.rmtree(top) if not bad else print('kept', top)
    return bad, len(log), added, most
def alone(mark):  # is the edit valid, and does the compiler or the program say something else because of it?
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        write(pathlib.Path(d), {mark}, mark if mark in ERROR and mark not in MORE else None); return pid(build(pathlib.Path(d), OPTIONS[0], None))
with concurrent.futures.ThreadPoolExecutor(8) as pool: marks = dict(zip(['', *MORE], pool.map(alone, ['', *MORE])))
wrong = [f'the edit {m!r} is not valid: {seen}' for m, seen in marks.items() if any(seen[:3:2])]
if wrong: sys.exit('\n'.join(wrong))
print('no effect on the output:', *(m for m, seen in marks.items() if m and seen == marks['']))
with concurrent.futures.ThreadPoolExecutor(int(os.environ.get('JOBS', '6'))) as pool: results = list(pool.map(history, range(HISTORIES)))
for bad, *_ in results: print(*bad, sep='\n', end='\n' * bool(bad))
wrong, used = sum(bool(r[0]) for r in results), sum(r[2] for r in results)
print(f'{sum(r[1] for r in results)} builds in {HISTORIES} histories, {used} of them left older files as they are, up to {max(r[3] for r in results)} files: {wrong} histories wrong'); sys.exit(bool(wrong) or not used)
