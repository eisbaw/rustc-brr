#!/usr/bin/env python3
"""Do two compilers give the linker the same command and the same lists of symbols? links.py OLD NEW   (FLAGS: more options)"""
import os, pathlib, re, subprocess, sys, tempfile
A = '''use std::fmt::Debug; pub fn show<T: Debug>(t: T) -> String { format!("{t:?}") } #[inline(never)] pub fn used() -> String { show(1u8) + &show("x") }
#[unsafe(no_mangle)] pub extern "C" fn c_name(x: i32) -> i32 { x + 1 } pub fn largest<T: Ord + Copy>(v: &[T]) -> T { *v.iter().max().unwrap() } pub static S: [u8; 3] = [1, 2, 3];
thread_local!(pub static T: std::cell::Cell<u32> = 1.into());
'''
B = '''pub fn b() -> String { a::show(vec![1u16]) + &a::used() + &format!("{}", a::largest(&[1, 2])) } #[unsafe(no_mangle)] pub extern "C" fn b_name() -> usize { b().len() } #[used] static U: u8 = 3;
'''
BODY = {'bin': 'fn main() { println!("{} {}", b::b(), a::largest(&[3u64])); a::T.with(|t| println!("{}", t.get())); }',
 'lib': 'pub fn x() -> String { b::b() + &a::largest(&[3u64]).to_string() } #[unsafe(no_mangle)] pub extern "C" fn own() -> usize { x().len() } pub fn made<T: std::fmt::Debug>(t: T) -> String { a::show(t) }',
 'proc-macro': 'extern crate proc_macro; use proc_macro::TokenStream; #[proc_macro] pub fn m(t: TokenStream) -> TokenStream { let _ = b::b(); t }'}
CASES = [('bin', ['--crate-type=bin']), ('bin', ['--crate-type=bin', '-Zexport-executable-symbols']), ('bin', ['--crate-type=bin', '-Cprefer-dynamic']), ('bin', ['--crate-type=bin', '-Zshare-generics=no']), ('bin', ['--test']), ('bin', ['--crate-type=bin', '-Copt-level=2']), ('bin', ['--crate-type=bin', '-Clink-dead-code']),
 ('lib', ['--crate-type=cdylib']), ('lib', ['--crate-type=dylib']), ('lib', ['--crate-type=dylib', '-Cprefer-dynamic']), ('lib', ['--crate-type=staticlib']), ('lib', ['--crate-type=staticlib,cdylib,rlib']), ('lib', ['--crate-type=dylib,rlib,cdylib']), ('lib', ['--crate-type=dylib', '-Zshare-generics=no']), ('lib', ['--crate-type=cdylib', '-Copt-level=2']), ('proc-macro', ['--crate-type=proc-macro'])]
LINKER = '''#!/bin/sh
{ echo "=== link"; for a in "$@"; do echo "$a"; case "$a" in *rustc??????/list) cat "${a#-Wl,--version-script=}";; esac; case "$a" in *symbols.o) nm "$a" | sed 's/^[0-9a-f]* *//' | sort;; esac; done; } >> "$LINKLOG"
exec cc "$@"
'''
def run(rustc, kind, flags, top):
    d = pathlib.Path(tempfile.mkdtemp(dir=top)); (d/'t').mkdir(); (d/'t/cc').write_text(LINKER); (d/'t/cc').chmod(0o755)
    for n, t in (('a', A), ('b', B), ('x', BODY[kind])): (d/f'{n}.rs').write_text(t)
    env = os.environ | {'RUSTC_BOOTSTRAP': '1', 'LINKLOG': str(d/'log')}; common = [rustc, '--edition=2024', *os.environ.get('FLAGS', '').split(), '-L.', '-Clinker=./t/cc', '-Clink-arg=-fuse-ld=mold']
    for a in (['--crate-type=rlib', 'a.rs'], ['--crate-type=rlib', 'b.rs', '--extern=a'], ['x.rs', '--extern=a', '--extern=b', *flags]):
        p = subprocess.run(common + a, cwd=d, env=env, capture_output=True, text=True)
        if p.returncode: return f'exit {p.returncode} {p.stderr[:600]}', ''
    out = [f.name for f in sorted(d.iterdir()) if f.suffix in ('.so', '.a') or f.name == 'x']; names = {}
    for f in out: names[f] = sorted(re.sub(r'^[0-9a-f]* *', '', l) for l in subprocess.run(['nm', '-D' if f != 'libx.a' else '-g', f], cwd=d, capture_output=True, text=True).stdout.splitlines())
    ran = subprocess.run(['./x'], cwd=d, env=env | {'LD_LIBRARY_PATH': subprocess.run([rustc, '--print=sysroot'], capture_output=True, text=True).stdout.strip() + '/lib'}, capture_output=True, text=True).stdout if (d/'x').exists() else ''
    log = (d/'log').read_text() if (d/'log').exists() else ''
    home = subprocess.run([rustc, '--print=sysroot'], capture_output=True, text=True).stdout.strip()
    return re.sub(r'rustc[A-Za-z0-9]{6}/', 'rustcTMP/', log.replace(str(d), 'DIR').replace(home, 'SYSROOT')), names, ran
bad = 0
with tempfile.TemporaryDirectory() as top:
    for kind, flags in CASES:
        old, new = (run(os.path.abspath(r), kind, flags, top) for r in sys.argv[1:3])
        same = old == new and old[1]; bad += not same; print('same' if same else 'DIFFERENT', kind, *flags, len(old[0]), 'bytes of commands and lists', '' if isinstance(old[1], str) else sum(map(len, old[1].values())))
        if not same:
            for i, (o, n) in enumerate(zip(old, new)):
                if o != n: print(i, repr(o)[:700], '\n', repr(n)[:700])
sys.exit(bad)
