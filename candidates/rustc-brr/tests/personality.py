#!/usr/bin/env python3
"""Programs without std that bring their own `eh_personality`, and targets for which the Cranelift backend has no unwind tables.

  personality.py RUSTC

A program without std can give `rust_eh_personality` any signature. For a target other than ELF on x86_64 and aarch64, the backend cannot unwind; it has to
compile, though. Both ended in a panic of the compiler. The crates for other targets are `no_core`, so no library for the target is needed.
"""
import os, subprocess, sys, tempfile
rustc = os.path.abspath(sys.argv[1]); wrong = checks = 0
ENV = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}
OWN = '''#![feature(lang_items)] #![no_std] #![no_main] #![allow(internal_features)]
struct Loud(i32); impl Drop for Loud { fn drop(&mut self) { unsafe { putchar(self.0) }; } }
#[link(name = "c")] unsafe extern "C" { fn putchar(c: i32) -> i32; fn exit(code: i32) -> !; fn fflush(f: *mut u8) -> i32; }
#[panic_handler] fn panic(_: &core::panic::PanicInfo) -> ! { unsafe { putchar(33); putchar(10); fflush(core::ptr::null_mut()); exit(7) } }
#[lang = "eh_personality"] SIGNATURE
#[unsafe(no_mangle)] pub extern "C" fn main(n: i32, _: *const *const u8) -> i32 { let _a = Loud(65); { let _b = Loud(66); } let v = [1, 2, 3]; v[n as usize + 5] }
'''
CORE = '''#![feature(no_core, lang_items, arbitrary_self_types)] #![no_core] #![crate_type = "lib"] #![allow(internal_features)]
#[lang = "pointee_sized"] pub trait P {} #[lang = "meta_sized"] pub trait M: P {} #[lang = "sized"] pub trait S: M {} #[lang = "copy"] pub trait Copy {} impl Copy for i32 {}
#[unsafe(no_mangle)] pub extern "C" fn same(x: i32) -> i32 { x }
'''
def run(*cmd): return subprocess.run(cmd, capture_output=True, text=True, errors='replace', env=ENV, cwd=d)
def check(what, ok, r):
    global wrong, checks
    checks += 1
    if not ok:
        wrong += 1; lines = [l for l in r.stderr.splitlines() if l.strip()]
        print(f'{what}: exit {r.returncode} {r.stdout[-80:]!r}\n    ' + '\n    '.join(l[:200] for l in lines[:4]))
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    base = [rustc, '--edition', '2024', '-Zcodegen-backend=cranelift', '--out-dir', d]; f = d + '/a.rs'
    for sig in ('extern "C" fn own() {}', 'fn own() {}', 'extern "C" fn own(_: i32, _: i32, _: u64, _: *mut u8, _: *mut u8) -> i32 { 8 }', 'extern "C" fn own(_: &str) -> [u64; 9] { [0; 9] }'):
        for units in ('1', '16'):
            for panic in ('abort', 'unwind'):
                open(f, 'w').write(OWN.replace('SIGNATURE', sig))
                # -lgcc_s: core refers to _Unwind_Resume where it has landing pads
                r = run(*base, '-Cpanic=' + panic, '-Ccodegen-units=' + units, '-Clink-arg=-lgcc_s', *os.environ.get('FLAGS', '').split(), f)
                what = f'{sig}, {units} units, {panic}'; check('compile ' + what, r.returncode == 0, r)
                if r.returncode == 0: r = run(d + '/a'); check('run ' + what, (r.returncode, r.stdout) == (7, 'B!\n'), r)
    for units in ('1', '16'):  # without the lang item, as in a crate that is a panic runtime of its own
        open(f, 'w').write('#![no_std] #![crate_type = "rlib"]\n#[unsafe(no_mangle)] pub extern "C" fn rust_eh_personality() {}\npub fn other(a: &[u8]) -> u8 { a[3] }\npub mod m { pub fn third(f: fn()) { f() } }\n')
        r = run(*base, '-Cpanic=unwind', '-Ccodegen-units=' + units, f); check(f'without the lang item, {units} units', r.returncode == 0, r)
    open(f, 'w').write(CORE)
    for target in ('x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu', 'riscv64gc-unknown-linux-gnu', 's390x-unknown-linux-gnu', 'aarch64-apple-darwin', 'x86_64-apple-darwin', 'x86_64-pc-windows-msvc', 'x86_64-pc-windows-gnu'):
        r = run(*base, '--target', target, '--emit', 'obj', f); check('compile for ' + target, r.returncode == 0, r)
print(f'{wrong} of {checks} checks wrong'); sys.exit(wrong > 0)
