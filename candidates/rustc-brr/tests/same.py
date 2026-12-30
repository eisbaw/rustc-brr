#!/usr/bin/env python3
"""same.py RUSTC [CRATE.rs...]: Cranelift compiles functions that are the same but for names only once (CG_CLIF_SAME_CODE). A program with functions that differ in one thing
each has to give the same object files as with CG_CLIF_SAME_CODE=off, byte for byte, with one and with many threads and units, and print the same as with LLVM, if the compiler has it.
With =check, rustc compiles them all the same and stops at the first difference. The test fails if no function was the same, or if each was. Needs a compiler with Cranelift."""
import os, pathlib, re, shutil, subprocess, sys, tempfile
RUSTC = os.path.abspath(sys.argv[1]); bad = checks = 0
# Each macro line makes functions that should share their code, or that must not although they are nearly the same
PROGRAM = r'''
#![feature(f128)] #![allow(dead_code, static_mut_refs, unused_unsafe)]
use std::{any::type_name, cell::Cell, collections::BTreeMap, fmt::{Debug, Display}, hint::black_box, panic::{catch_unwind, AssertUnwindSafe}, sync::atomic::{AtomicUsize, Ordering::SeqCst}};
static DROPS: AtomicUsize = AtomicUsize::new(0);
thread_local! { static A: Cell<u32> = const { Cell::new(1) }; static B: Cell<u32> = const { Cell::new(2) }; }
static SA: u32 = 10; static SB: u32 = 20; static mut MA: [u32; 4] = [1, 2, 3, 4]; static mut MB: [u32; 4] = [5, 6, 7, 8];
// The same layout, other names: what they call, print and drop differs
macro_rules! news { ($($n:ident $s:literal),*) => { $(
    #[derive(Clone, Debug, PartialEq, PartialOrd)] struct $n(u64, String);
    impl Drop for $n { fn drop(&mut self) { DROPS.fetch_add($s, SeqCst); } }
    impl Named for $n { const NAME: &'static str = stringify!($n); const N: u64 = $s; fn new(x: u64) -> Self { $n(x, format!("{}{x}", Self::NAME)) } fn get(&self) -> u64 { self.0 + $s } }
)* } }
trait Named: Sized + Clone + Debug { const NAME: &'static str; const N: u64; fn new(x: u64) -> Self; fn get(&self) -> u64; fn twice(&self) -> u64 { self.get() * 2 } }
news!(One 1, Two 10, Three 100, Four 1000);
fn work<T: Named + 'static>(n: u64) -> String {
    let v: Vec<T> = (0..n).map(T::new).collect(); let w = v.clone(); let boxed: Box<dyn Fn(u64) -> u64> = { let t = v[0].clone(); Box::new(move |x| x + t.twice()) };
    let m: BTreeMap<u64, T> = w.into_iter().map(|t| (t.get() % 7, t)).collect();
    format!("{} {} {} {:?} {}", T::NAME, boxed(T::N), v.iter().map(T::get).sum::<u64>(), m.values().next(), type_name::<T>())
}
// Panics at the same place in other instances, and at other places in functions that are the same but for the line
fn checked<T: Named>(v: &[T], i: usize) -> u64 { v[i].get() }
macro_rules! lines { ($($n:ident)*) => { $(
    #[inline(never)] fn $n(x: Option<u32>) -> u32 {
        x.unwrap() + 1
    }
)* } }
#[inline(never)] fn line_a(x: Option<u32>) -> u32 { x.unwrap() + 1 }

#[inline(never)] fn line_b(x: Option<u32>) -> u32 { x.unwrap() + 1 }
#[inline(never)] fn line_c(x: Option<u32>) -> u32 {
    x.unwrap() + 1 }
lines!(same_a same_b);
// One thing is different: a constant, an operation, a width, a sign, an offset, a static, an order, a size on the stack, an alignment
macro_rules! nearly { ($($n:ident($($a:ident: $t:ty),*) -> $r:ty $b:block)*) => { $(#[inline(never)] fn $n($($a: $t),*) -> $r $b)* } }
#[repr(align(64))] #[derive(Clone, Copy)] struct Al([u8; 64]); #[repr(C)] #[derive(Clone, Copy)] struct P(u32, u32, u64); #[repr(C, packed)] #[derive(Clone, Copy)] struct Q(u8, u64);
nearly! {
    c1(x: u64) -> u64 { x + 1 }  c2(x: u64) -> u64 { x + 2 }  c3(x: u64) -> u64 { x + 1 }  s1(x: u64) -> u64 { x - 1 }  big1(x: u64) -> u64 { x ^ 0x1234_5678_9abc_def0 }  big2(x: u64) -> u64 { x ^ 0x1234_5678_9abc_def1 }
    w1(x: u32) -> u64 { x as u64 }  w2(x: i32) -> u64 { x as u64 }  w3(x: u16) -> u64 { x as u64 }  sh1(x: i64) -> i64 { x >> 3 }  sh2(x: u64) -> u64 { x >> 3 }
    f1(x: f64) -> f64 { x * 1.5 }  f2(x: f64) -> f64 { x * 2.5 }  f3(x: f32) -> f32 { x * 1.5 }  wide1(x: u128) -> u128 { x * 3 }  wide2(x: i128) -> i128 { x * 3 }
    p1(x: &P) -> u32 { x.0 }  p2(x: &P) -> u32 { x.1 }  q1(x: &Q) -> u64 { x.1 }  q2(x: &P) -> u64 { x.2 }
    st1() -> u32 { SA }  st2() -> u32 { SB }  mt1(i: usize) -> u32 { unsafe { MA[i] } }  mt2(i: usize) -> u32 { unsafe { MB[i] } }  tl1() -> u32 { A.get() }  tl2() -> u32 { B.get() }
    call1(x: u64) -> u64 { c1(c2(x)) }  call2(x: u64) -> u64 { c2(c1(x)) }  call3(x: u64) -> u64 { c1(c1(x)) }  call4(x: u64) -> u64 { c2(c2(x)) }
    k1(i: u8) -> u8 { let a = [i; 16]; black_box(a)[3] }  k2(i: u8) -> u8 { let a = [i; 32]; black_box(a)[3] }  al1(i: u8) -> usize { let a = Al([i; 64]); black_box(&a) as *const _ as usize % 64 }
    j1(x: u32) -> &'static str { match x { 0 => "a", 1 => "b", 2 => "c", 3 => "d", 4 => "e", _ => "f" } }  j2(x: u32) -> &'static str { match x { 0 => "a", 1 => "b", 2 => "c", 3 => "e", 4 => "d", _ => "f" } }
    // Only in the target of each case, in a sign, in the order of arguments, in whether a static is in this program
    j3(x: u32) -> u32 { match x { 0 | 2 => 10, 1 | 3 => 20, 4 | 5 => 30, _ => 40 } }  j4(x: u32) -> u32 { match x { 0 | 1 => 10, 2 | 3 => 20, 4 | 5 => 30, _ => 40 } }  o1(x: u64, y: u64) -> u64 { minus(x, y) }  o2(x: u64, y: u64) -> u64 { minus(y, x) }
    i1(f: extern "C" fn(u8) -> u8, x: u8) -> u8 { f(x) }  i2(f: extern "C" fn(i8) -> i8, x: i8) -> i8 { f(x) }  i3(f: extern "C" fn(u16) -> u16, x: u16) -> u16 { f(x) }  n1() -> bool { unsafe { environ.0.is_null() } }  n2() -> bool { unsafe { ENVIRON.0.is_null() } }
    r1() -> *const Env { &raw const environ }  r2() -> *const Env { &raw const HERE }  long1(x: &mut f128) -> () { *x = 1.5 }  long2(x: &mut f128) -> () { *x = 2.5 }
    t1() -> &'static str { "one" }  t2() -> &'static str { "two" }  t3() -> &'static str { "three" }
}
#[inline(never)] fn minus(x: u64, y: u64) -> u64 { x.wrapping_sub(y) } #[repr(transparent)] struct Env(*const u8); unsafe impl Sync for Env {} unsafe extern "C" { static environ: Env; } #[used] static ENVIRON: Env = Env(std::ptr::null()); static HERE: Env = Env(std::ptr::null());
#[inline(never)] extern "C" fn e1(x: u8) -> u8 { x } #[inline(never)] extern "C" fn e2(x: i8) -> i8 { x } #[inline(never)] extern "C" fn e3(x: u8) -> u32 { x as u32 } #[inline(never)] extern "C" fn e4(x: i8) -> i32 { x as i32 }
struct D(u32); impl Drop for D { fn drop(&mut self) { DROPS.fetch_add(self.0 as usize, SeqCst); } } struct E(u32); impl Drop for E { fn drop(&mut self) { DROPS.fetch_add(self.0 as usize * 3, SeqCst); } }
fn unwinds<T>(t: T, f: fn()) { let _t = t; f(); } fn catches(f: fn()) -> bool { catch_unwind(f).is_err() } fn does_not(f: fn()) -> bool { f(); false }
extern "C" fn c_abi(x: u64) -> u64 { x + 1 } extern "C" fn other_c(x: u64) -> u64 { x + 1 }
fn show(x: &dyn Display) -> String { format!("<{x}>") } fn generic<T: Display>(x: T) -> String { show(&x) }
async fn later<T: Named>(x: u64) -> u64 { let t = T::new(x); std::future::ready(()).await; t.get() }
fn run<F: Future>(f: F) -> F::Output { let mut f = std::pin::pin!(f); loop { if let std::task::Poll::Ready(x) = f.as_mut().poll(&mut std::task::Context::from_waker(std::task::Waker::noop())) { return x } } }
fn main() {
    std::panic::set_hook(Box::new(|i| println!("panic {} {}", i.location().unwrap(), i.payload().downcast_ref::<&str>().map(|s| s.to_string()).or(i.payload().downcast_ref::<String>().cloned()).unwrap_or_default())));
    println!("{}\n{}\n{}\n{}", work::<One>(5), work::<Two>(5), work::<Three>(5), work::<Four>(5)); println!("drops {}", DROPS.swap(0, SeqCst));
    for r in [catch_unwind(|| checked(&[One::new(1)], 1)), catch_unwind(|| checked(&[Two::new(1)], 2)), catch_unwind(|| checked(&[Three::new(1)], 0))] { println!("{:?}", r.ok()); }
    for f in [line_a, line_b, line_c, same_a, same_b] { println!("{:?} {:?}", catch_unwind(|| f(None)).ok(), f(Some(1))); }
    let x = black_box(77u64); println!("{} {} {} {} {} {}", c1(x), c2(x), c3(x), s1(x), big1(x), big2(x)); println!("{} {} {} {} {}", w1(!0), w2(-1), w3(!0), sh1(-100), sh2(!0));
    println!("{} {} {} {} {}", f1(2.0), f2(2.0), f3(2.0), wide1(1 << 100), wide2(-(1 << 100))); let p = P(1, 2, 3); println!("{} {} {} {}", p1(&p), p2(&p), q1(&Q(1, 9)), q2(&p));
    println!("{} {} {} {} {} {}", st1(), st2(), mt1(2), mt2(2), tl1(), tl2()); println!("{:?} {:?}", catch_unwind(|| mt1(4)).ok(), catch_unwind(|| mt2(5)).ok()); println!("{} {} {} {}", call1(x), call2(x), call3(x), call4(x));
    println!("{:?} {:?} {} {}", [0, 1, 2, 3, 4, 5, 6].map(j3), [0, 1, 2, 3, 4, 5, 6].map(j4), o1(9, 4), o2(4, 9)); println!("{} {} {} {} {} {}", i1(e1, 200), i2(e2, -100), e3(200), e4(-100), n1(), n2()); let (mut a, mut b) = (0f128, 0f128); long1(&mut a); long2(&mut b); println!("{:x} {:x} {} {}", a.to_bits(), b.to_bits(), r1() == &raw const environ, r2() == &raw const HERE);
    println!("{} {} {}", k1(3), k2(4), al1(5)); println!("{} {}", (0..6).map(j1).collect::<String>(), (0..6).map(j2).collect::<String>()); println!("{} {} {}", t1(), t2(), t3());
    fn bang() { panic!("bang") } fn fine() {} println!("{:?} {:?} {}", catch_unwind(|| unwinds(D(1), bang)).is_err(), catch_unwind(|| unwinds(E(1), bang)).is_err(), DROPS.swap(0, SeqCst)); println!("{} {} {}", catches(bang), catches(fine), does_not(fine));
    println!("{} {}", c_abi(1), other_c(2)); println!("{} {} {} {}", generic(1u32), generic(1i32), generic('c'), generic("s")); println!("{} {} {}", run(later::<One>(1)), run(later::<Two>(1)), run(later::<Four>(1)));
    let c = [(|x: u32| x + 1) as fn(u32) -> u32, |x: u32| x + 1, |x: u32| x + 2]; println!("{:?}", c.map(|f| f(1))); println!("{:?}", catch_unwind(AssertUnwindSafe(|| (|x: u32| x + 1)(black_box(!0)))).is_err());
    println!("{}", std::backtrace::Backtrace::force_capture().to_string().lines().filter(|l| l.contains("same.rs:")).count() > 0);
}
'''
def build(work, source, name, mode, flags, edition='2024'):
    out = work/name; out.mkdir(); env = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}; env.pop('CG_CLIF_SAME_CODE', None); env.update({'CG_CLIF_SAME_CODE': mode} if mode else {})
    r = subprocess.run([RUSTC, source, '--edition', edition, '-Csave-temps', '-Zunstable-options', '-Cdebuginfo=line-tables-only', '-Coverflow-checks=yes', '--crate-name', 'same', '-o', out/'same', *flags], capture_output=True, text=True, env=env, cwd=work)
    if r.returncode: return r.returncode, r.stderr[-1500:], {}
    return 0, r.stderr, {re.sub(r'^same\.', '', f.name): f.read_bytes() for f in out.iterdir() if f.name.endswith('.rcgu.o')}
def check(what, right, more=''):
    global bad, checks; checks += 1
    if not right: bad += 1; print('WRONG:', what, more)
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as t:
    t = pathlib.Path(t); (t/'same.rs').write_text(PROGRAM); link = [f for f in os.environ.get('FLAGS', '').split() if f.startswith('-Clink-arg')]; clif = ['-Zcodegen-backend=cranelift', *link]; n = 0
    def say(d):
        try: return subprocess.run([t/d/'same'], capture_output=True, text=True, timeout=20, errors='replace')
        except subprocess.TimeoutExpired: return subprocess.CompletedProcess([], 1, '', 'does not end')
    # A compiler that only has Cranelift is compared with itself
    empty = subprocess.run([RUSTC, '-', '--crate-type=rlib', '-Zcodegen-backend=llvm', '-o', t/'x.rlib'], input='', capture_output=True, text=True, env={**os.environ, 'RUSTC_BOOTSTRAP': '1'}); llvm = not empty.returncode; print('compared with', 'LLVM' if llvm else 'itself, as it has no LLVM')
    e, m, _ = build(t, 'same.rs', 'first', 'off', ['-Zcodegen-backend=llvm', *link] if llvm else clif); check('the first build', not e, m)
    if e: sys.exit(1)
    want = say('first'); check('it runs', not want.returncode and want.stdout.count('\n') > 40, want.stderr)
    for kind, flags in (('one unit', ['-Ccodegen-units=1']), ('many units', ['-Ccodegen-units=64', '-Zcomplete-units', '--jobs-frontend=8']), ('incremental', ['-Zcomplete-units', '--jobs-frontend=8', 'INC']), ('optimized', ['-Copt-level=1', '-Ccodegen-units=8']), ('all debug information', ['-Cdebuginfo=2', '-Ccodegen-units=8']), ('no unwinding tables for calls', ['-Cpanic=abort', '-Ccodegen-units=8'])):
        got = {}
        for mode in ('off', None, 'check'):
            n += 1; e, m, got[mode] = build(t, 'same.rs', f'b{n}', mode, clif + [f'-Cincremental={t}/inc{n}' if f == 'INC' else f for f in flags]); check(f'{kind}, {mode}', not e, m)
            if e: continue
            # Whoever aborts at the first panic says less
            r = say(f'b{n}'); check(f'{kind}, {mode}: prints the same as the first', r.stdout == want.stdout if 'abort' not in flags[0] else want.stdout.startswith(r.stdout) and r.stdout.count('\n') > 5, r.stderr[-300:] + '\n'.join(a + ' | ' + b for a, b in zip(want.stdout.split('\n'), r.stdout.split('\n')) if a != b)[:600])
        for mode in (None, 'check'): off = {re.sub(r'\.[0-9a-z]{7}(\.rcgu\.o)$', r'\1', k): v for k, v in got['off'].items()}; new = {re.sub(r'\.[0-9a-z]{7}(\.rcgu\.o)$', r'\1', k): v for k, v in got[mode].items()}; diff = [k for k in off.keys() | new.keys() if off.get(k) != new.get(k)]; check(f'{kind}, {mode}: {len(diff)} of {len(off)} object files differ from =off', off and not diff, diff[:3])
    # Was any function the same? The profile names what ran
    def ran(mode):
        d = t/f'prof{mode}'; d.mkdir(); e, m, _ = build(t, 'same.rs', f'p{mode}', mode, [*clif, '-Ccodegen-units=1', f'-Zself-profile={d}', '-Zself-profile-events=generic-activity']); f = list(d.glob('*.mm_profdata')); return not e and b'same function as before' in f[0].read_bytes()
    check('some functions are the same', ran(None)); check('none with =off', not ran('off'))
print(f'{bad} of {checks} checks wrong'); sys.exit(bad > 0)
