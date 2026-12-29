#!/usr/bin/env python3
"""fork.py RUSTC: procedural macros that start processes while the compiler uses a pool of memory (BRR_MEMORY, see memory.py): fork without exec, where both go on and use their memory, fork and exec, and a new process that lives longer than the compiler.
Each process needs its own memory then, although the pool is shared. After a fork, a compiler takes no more from it. Needs a compiler with jemalloc."""
import os, pathlib, struct, subprocess, sys, tempfile, time
RUSTC = str(pathlib.Path(sys.argv[1]).resolve()); FLAGS = os.environ.get('FLAGS', '').split(); bad = checks = 0
MACRO = '''extern crate proc_macro; use proc_macro::TokenStream; use std::{fs, os::unix::process::CommandExt, process::Command, thread, time::Duration};
unsafe extern "C" { fn fork() -> i32; fn waitpid(p: i32, s: *mut i32, o: i32) -> i32; fn _exit(c: i32) -> !; fn setsid() -> i32; fn close(f: i32) -> i32; }
fn work(seed: u64, n: usize) -> u64 { let mut all: Vec<Vec<u64>> = Vec::new(); let mut x = seed; for i in 0..n { x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); all.push(vec![x ^ seed; 1 + (x >> 50) as usize % 900]); if i % 3 == 0 { let k = (x >> 33) as usize % all.len(); all.swap_remove(k); } }
    all.iter().map(|v| { assert!(v.iter().all(|a| *a == v[0]), "changed by somebody else"); v[0] }).fold(0, u64::wrapping_add) }
/// Fills memory before, goes on in both processes, and looks at all of it again in both.
#[proc_macro] pub fn both(_: TokenStream) -> TokenStream { let mut mine: Vec<u64> = (0..2_000_000).collect(); let want = work(7, 20000); unsafe { let p = fork(); let me = if p == 0 { 2 } else { 3 };
    for r in 0..5 { for (i, x) in mine.iter_mut().enumerate() { *x = i as u64 * me + r } let good = work(7, 20000) == want && mine.iter().enumerate().all(|(i, x)| *x == i as u64 * me + r); if !good { if p == 0 { _exit(1) } panic!("the memory of this process has changed") } }
    if p == 0 { _exit(0) } let mut s = 0; waitpid(p, &mut s, 0); assert!(s == 0, "the new process failed: {s}"); } "1".parse().unwrap() }
#[proc_macro] pub fn exec(_: TokenStream) -> TokenStream { let mut n = 0; for i in 0..20 { let o = unsafe { Command::new("sh").arg("-c").arg(format!("echo {i}")).pre_exec(|| Ok(())) }.output().unwrap(); n += String::from_utf8(o.stdout).unwrap().trim().parse::<u32>().unwrap(); work(i, 3000); } n.to_string().parse().unwrap() }
/// The new process looks at its memory again after the compiler has ended, and says so in the file.
#[proc_macro] pub fn stays(_: TokenStream) -> TokenStream { let mine: Vec<u64> = (0..2_000_000).collect(); unsafe { if fork() == 0 { setsid(); for f in 0..3 { close(f); } let file = std::env::var("SAYS").unwrap(); for _ in 0..3000 { if fs::exists(format!("{file}.go")).unwrap() { break } thread::sleep(Duration::from_millis(20)) } let good = mine.iter().enumerate().all(|(i, x)| *x == i as u64); fs::write(file, if good { "good" } else { "changed" }).unwrap(); _exit(0) } } "1".parse().unwrap() }
'''
def check(name, good, *seen):
    global bad, checks; checks += 1
    if not good: bad += 1; print(f'WRONG {name}:', *(str(s)[-600:] for s in seen))
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    d = pathlib.Path(tmp); (d/'m.rs').write_text(MACRO); e = {k: v for k, v in os.environ.items() if not k.startswith('BRR_')}
    def rustc(*args, **more):
        try: return start(*args, **more)
        except subprocess.TimeoutExpired as e: return subprocess.CompletedProcess(args, -1, '', 'it hangs')
    def start(*args, pool=None, says=''): return subprocess.run([RUSTC, '--edition=2021', *FLAGS, *args], cwd=d, env={**e, **({'BRR_MEMORY': pool} if pool else {}), 'SAYS': str(says)}, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, start_new_session=True)
    r = rustc('--crate-type=proc-macro', 'm.rs'); assert r.returncode == 0, r.stderr
    for n in ('both', 'exec', 'stays'): (d/f'{n}.rs').write_text(f'pub const N: u32 = m::{n}!();\n' + ''.join(f'pub fn f{i}(x: &[u64]) -> Vec<String> {{ x.iter().map(|v| format!("{{v}} {i}")).collect() }}\n' for i in range(150)))
    def pool():
        """512 MB, as if all of it were in huge pages, as no other ones are used"""
        f = os.memfd_create('pool', os.MFD_CLOEXEC); os.ftruncate(f, (2 << 20) + (512 << 20)); t = os.urandom(8).hex(); os.pwrite(f, t.encode(), 0); os.pwrite(f, b'\1' * 257, 56); return f, f'/proc/{os.getpid()}/fd/{f}:{t}'
    def used(f): return struct.unpack('<Q', os.pread(f, 8, 32))[0]
    def build(n, place, out, says=''): return rustc('--crate-type=lib', '--emit=metadata,link', f'{n}.rs', '--extern', 'm=libm.so', '--out-dir', str(out), pool=place, says=says)
    for n in ('both', 'exec'):
        (d/'plain').mkdir(exist_ok=True); r = build(n, None, d/'plain'); check(f'{n}, without a pool', r.returncode == 0, r.stderr); f, place = pool()
        for i in range(5):
            (d/'out').mkdir(exist_ok=True); before = used(f); r = build(n, place, d/'out'); check(f'{n}, run {i}', r.returncode == 0 and used(f) > before, r.returncode, used(f) - before, r.stderr)
            check(f'{n}, the same files, run {i}', all((d/'out'/f'lib{n}.{x}').exists() and (d/'out'/f'lib{n}.{x}').read_bytes() == (d/'plain'/f'lib{n}.{x}').read_bytes() for x in ('rmeta', 'rlib')))
        os.close(f)
    # The new process still has its pieces when the next compilers take theirs
    f, place = pool(); (d/'out').mkdir(exist_ok=True); says = d/'says'; r = build('stays', place, d/'out', says); check('a process that stays, the compiler', r.returncode == 0 and not says.exists(), r.stderr)
    for i in range(12): r = build('exec', place, d/'out'); check('a process that stays, others', r.returncode == 0, r.stderr)
    (d/'says.go').touch(); end = time.time() + 20
    while time.time() < end and not (says.exists() and says.read_text()): time.sleep(.05)
    check('a process that stays, its memory', says.exists() and says.read_text() == 'good', says.read_text() if says.exists() else 'nothing')
print(f'fork: {checks} checks, {bad} wrong'); sys.exit(bad > 0)
