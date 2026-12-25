#!/usr/bin/env python3
"""Does -Zinterface-hash tell a dependent exactly when something that it read has changed?
hashes.py RUSTC [-v]: compiles a small library before and after an edit, and against the old one a dependent that uses all of
it and one that calls a single function. Each case says whether the first one has to be compiled again. -v: what the second
one does."""
import fcntl, os, pathlib, re, struct, subprocess, sys, tempfile
RUSTC = sys.argv[1]
ALL = '''use lib::Shape;
struct Mine; impl Shape for Mine { fn name(&self) -> String { "mine".into() } }
pub fn all() -> String {
    let p = lib::Point::new(1);
    format!("{} {} {} {} {} {} {:?} {} {} {:?} {} {}", lib::plain(1 as _), lib::generic(2), lib::inlined(3), lib::constant(4), lib::LIMIT, lib::TABLE[0],
        lib::opaque().collect::<Vec<_>>(), p.y() + p.x, p.name(), lib::last(), lib::twice!(3), lib::uses_inner(1u8) + Mine.area() + p.area())
}
'''
GLOB = 'use lib::*; pub fn glob() -> u32 { plain(1 as _) }\n'
ONE = 'pub fn one() -> u32 { lib::plain(1 as _) }\n'
BASE = '''//! A library.
use std::fmt::Debug;

/// Adds.
pub fn plain(a: u32) -> u32 {
    let b = a + 1;
    helper(b)
}
fn helper(a: u32) -> u32 { a * 2 }
pub fn generic<T: Debug>(t: T) -> String {
    format!("{t:?}")
}
#[inline]
pub fn inlined(a: u32) -> u32 { a + 3 }
pub const fn constant(a: u32) -> u32 { a + 4 }
pub const LIMIT: u32 = constant(1);
pub static TABLE: [u8; 3] = [1, 2, 3];
pub struct Point { pub x: u32, y: u32 }
impl Point {
    pub fn new(x: u32) -> Self { Point { x, y: 7 } }
    pub fn y(&self) -> u32 { self.y }
}
pub trait Shape { fn area(&self) -> u32 { 5 } fn name(&self) -> String; }
impl Shape for Point { fn name(&self) -> String { "point".to_string() } }
#[macro_export]
macro_rules! twice { ($e:expr) => { $e + $e }; }
pub fn opaque() -> impl Iterator<Item = u32> { (0..3).map(|x| x + 1) }
struct Inner; impl Shape for Inner { fn name(&self) -> String { String::new() } }
#[inline(never)] fn far(x: u32) { drop(x) }
pub fn uses_inner<T>(_t: T) -> u32 { far(1); Inner.area() }
pub fn last() -> Vec<u32> { vec![1, 2] }
'''
R = lambda a, b: (lambda t: (t.replace(a, b, 1) if t.count(a) >= 1 else sys.exit(f'no {a!r}')))
SAME, NEW, NAMES = 'same', 'new', 'new for glob imports'
MOVED = SAME if '-Zstable-impl-numbers' in os.environ.get('FLAGS', '') else NEW  # only because later impls get other numbers
CASES = [
 ('nothing', lambda t: t, SAME),
 ('number in a private body', R('a + 1;', 'a + 9;'), SAME),
 ('text in a trait method body of an impl', R('"point"', '"spot"'), SAME),
 ('new statement and lines in a private body', R('let b = a + 1;\n', 'let b = a + 1;\n    let c = b;\n    let b = c + 1;\n'), NEW),  # moves lines of generic code below
 ('new statement on the same line', R('let b = a + 1;', 'let c = a; let b = c + 1;'), SAME),
 ('private helper body', R('a * 2', 'a * 3'), SAME),
 ('a body at the end grows by lines', R('{ vec![1, 2] }', '{\n    let v = vec![1, 2];\n    v\n}'), SAME),
 ('comment at the end', lambda t: t + '// more\n', SAME),
 ('body of a generic function', R('"{t:?}"', '"{t:#?}"'), NEW),
 ('line of a generic function', R('pub fn generic', '\npub fn generic'), NEW),
 ('body of an inline function', R('a + 3', 'a + 5'), NEW),
 ('body of a const function', R('a + 4', 'a + 6'), NEW),
 ('value of a constant', R('constant(1)', 'constant(2)'), NEW),
 ('signature', R('plain(a: u32) -> u32 {\n    let b = a + 1;', 'plain(a: u64) -> u32 {\n    let b = a as u32 + 1;'), NEW),
 ('new public function', lambda t: t + 'pub fn more() {}\n', NAMES),
 ('private function made public', R('fn helper', 'pub fn helper'), NAMES),
 ('private field type', lambda t: t.replace('y: u32 }', 'y: u16 }').replace('u32 { self.y }', 'u32 { self.y as u32 }'), NEW),
 ('default method body', R('{ 5 }', '{ 6 }'), NEW),
 ('macro body', R('$e + $e }', '$e * 2 }'), NEW),
 ('hidden type', R('(0..3).map(|x| x + 1)', '(0..3).filter(|x| *x > 1)'), NEW),
 ('derive on a type', R('pub struct Point', '#[derive(Clone)] pub struct Point'), NEW),
 ('doc comment', R('/// Adds.', '/// Sums.'), NEW),
 ('must_use', R('pub fn last', '#[must_use] pub fn last'), NEW),
 ('deprecated', R('pub fn last', '#[deprecated] pub fn last'), NEW),
 ('new macro call in a private body', R('a * 2', '{ assert!(a < 9); println!("{a}"); a * 2 }'), SAME),
 ('new closure in a private body', R('a * 2', '(|| a * 2)()'), SAME),
 ('private function', R('fn helper', 'fn other() {} fn helper'), SAME),
 ('private type with impls', lambda t: t + '#[derive(Debug, Clone, PartialEq)] struct Hidden(u32, String); impl Hidden { fn f(&self) {} }\n', SAME),
 ('private type with derived impls before other impls', R('fn helper', '#[derive(Debug, Clone, PartialEq)] struct Hidden(u32, String); fn helper'), SAME),
 ('private type with an impl before other impls, which changes their names', R('fn helper', 'struct Hidden; impl Hidden { fn f(&self) {} } fn helper'), MOVED),
 ('private import', R('fn helper', 'use std::collections::HashMap; fn helper'), SAME),
 ('private method', R('-> u32 { self.y }', '-> u32 { self.y } fn z(&self) {}'), SAME),
 ('private module', R('fn helper', 'mod hidden { pub fn g() {} } fn helper'), SAME),
 ('test module', lambda t: t + '#[cfg(test)] mod tests { #[test] fn t() {} }\n', SAME),
 ('private trait with an impl for a public type', lambda t: t + 'trait Local { fn l(&self) {} } impl Local for Point {}\n', SAME),
 ('public trait with an impl for a public type', R('fn helper', 'pub trait Local { fn l(&self) {} } impl Local for Point {} fn helper'), MOVED),
 ('public method', R('pub fn y(&self)', 'pub fn z(&self) {} pub fn y(&self)'), NEW),
 ('impl of a public trait', R('fn helper', 'impl Default for Point { fn default() -> Self { Point::new(1) } } fn helper'), MOVED),
 ('drop', R('fn helper', 'impl Drop for Point { fn drop(&mut self) {} } fn helper'), NEW),
 ('public import', R('fn helper', 'pub use std::collections::HashMap; fn helper'), NAMES),
 ('public name in a public module', R('fn helper', 'pub mod hidden { pub fn g() {} } fn helper'), NAMES),
 ('closure in a generic function', R('format!("{t:?}")', '(|| format!("{t:?}"))()'), NEW),
 ('private type in the hidden type', R('(0..3).map(|x| x + 1)', '{ struct It(u32); impl Iterator for It { type Item = u32; fn next(&mut self) -> Option<u32> { None } } It(1) }'), NEW),
 ('field of a private type in a public one', lambda t: t.replace('y: u32 }', 'y: In }').replace('y: 7', 'y: In(7)').replace('self.y }', 'self.y.0 }') + 'struct In(u32);\n', NEW),
 ('method of an impl for a type that only a generic body uses', R('impl Shape for Inner {', 'impl Shape for Inner { fn area(&self) -> u32 { 9 }'), NEW),
 ('drop of a type that only a generic body uses', lambda t: t + 'impl Drop for Inner { fn drop(&mut self) {} }\n', NEW),
 ('private trait for a type that only a generic body uses', lambda t: t + 'trait Other { fn o(&self) {} } impl Other for Inner {}\n', SAME),
 ('signature of a private function in a generic body', R('fn far(x: u32)', 'fn far(x: u64)'), NEW),
 ('body of a private function in a generic body', R('drop(x) }', 'drop(x + 1) }'), SAME),
 ('panic in a private body', R('a * 2', 'a.checked_mul(2).unwrap()'), SAME),
 ('private body uses a new generic instance', R('a * 2', '{ let v: Vec<[u16; 7]> = Vec::with_capacity(a as usize); v.capacity() as u32 }'), SAME),
 ('private enum in a private field', lambda t: t.replace('y: u32 }', 'y: E }').replace('y: 7', 'y: E::A').replace('self.y }', 'self.y as u32 }') + '#[derive(Clone, Copy)] enum E { A, B }\n', NEW),
 ('private function made generic', lambda t: t.replace('fn helper(a: u32)', 'fn helper<T>(a: u32)').replace('helper(b)', 'helper::<u8>(b)'), SAME),
]
DUMP = '-k' in sys.argv or '-u' in sys.argv
def compile(d, name, text, opts):
    if DUMP: (d / 'dump').mkdir(exist_ok=True)
    (d / f'{name}.rs').write_text(text); o = [f'-Cincremental={d}/inc' if x == 'incremental' else x for x in opts]
    command = [RUSTC, str(d / f'{name}.rs'), f'--crate-name={name}', '--crate-type=lib', '--edition=2024', '--emit=metadata,link', '-Cdebuginfo=line-tables-only', '-Cembed-bitcode=no',
        '-Zinterface-hash', *os.environ.get('FLAGS', '').split(), '--out-dir', str(d), f'-Ldependency={d}', *(['--extern', f'lib={d}/liblib.rmeta'] if name != 'lib' else []), *o]
    env = {**os.environ, 'RUSTC_BOOTSTRAP': '1', **({'RUSTC_INTERFACE_DUMP': str(d / 'dump')} if DUMP else {})}
    if EARLY and name != 'lib': return early(d, command, env)
    if EARLY: command += ['-Zearly-metadata', *(['-Zearly-metadata-skip'] if (d / 'liblib.rmeta').exists() else [])]
    r = subprocess.run(command, capture_output=True, text=True, env=env)
    if r.returncode: sys.exit(f'{name}: {r.stderr}')
EARLY = '-e' in sys.argv  # dependents start on early metadata, and get the full metadata only when they ask for it
def early(d, command, env):
    full, lock = [d / 'liblib.rmeta', d / 'liblib.rlib'], open(d / 'liblib.rmeta.lock', 'w'); fcntl.flock(lock, fcntl.LOCK_EX)
    for f in full: f.rename(f.with_name('held-' + f.name))
    p = subprocess.Popen([*command, '-Zearly-metadata', '--error-format=json', '--json=artifacts'], stderr=subprocess.PIPE, text=True, env=env); seen = []
    for l in p.stderr:
        seen.append(l)
        if '"emit":"wait-metadata"' in l and lock:
            for f in full: f.with_name('held-' + f.name).rename(f)
            lock.close(); lock = None
    if p.wait() or lock: sys.exit(f'{command[2]}: did not wait or failed: {"".join(seen)}')
    (d / 'liblib.rmeta.lock').unlink()
def items(d):  # the crate hash, the hash of each item, and of the impls for each type and trait
    b = (d / 'liblib.items').read_bytes(); n = struct.unpack(f'<{len(b) // 8}Q', b); end = 2 + 2 * n[1]
    return (d / 'liblib.rmeta').read_bytes()[24:40], dict(zip(n[2:end:2], n[3:end:2])), list(zip(n[end::3], n[end + 1::3], n[end + 2::3]))
def value(k, keys, of): return of[1].get(k), [i for i in of[2] if i[0] == k and i[1] in keys]
def needs(d, name, old):  # what the dependent read or linked to, as the wrapper finds it
    lines, keys = (d / f'lib{name}.used').read_bytes().split(b'\n\n', 1); at = 0
    for l in lines.decode().split('\n'):
        n = int(l.split(' ')[1])
        if l.endswith('/liblib.rmeta'): break
        at += n
    s = (d / f'lib{name}.symbols').read_bytes(); return {*struct.unpack_from(f'<{n}Q', keys, 8 * at), *(k for k in struct.unpack(f'<{len(s) // 8}Q', s) if k in old[1])}
def why(key, d):  # -k: what a key stands for, from the dump
    names = {int(m[2], 16): m[3] for f in (d / 'dump').iterdir() for m in re.finditer(r'^(\w+) ([0-9a-f]{16}) (.*)$', f.read_text(errors='replace'), re.M)}
    for n, part in enumerate(('row', 'body', 'coroutine', 'coroutine lines', 'names', 'impls for', 'impls of', 'expansion', 'file', 'symbol', 'name'), 1):
        item = key ^ (n * 0x9e3779b97f4a7c15 & (1 << 64) - 1)
        if item in names: return f'{part} {names[item][:200]}'
    return '?'
ONLY = [a for a in sys.argv[2:] if not a.startswith('-')]; bad = count = 0
unknown = set(ONLY) - {c[0] for c in CASES}
if unknown: sys.exit(f'no such case: {unknown}')
for opts in ([], ['incremental'], ['-O']):
    base = BASE
    if '-O' in opts:  # small functions are inlined into dependents otherwise
        for f in ('pub fn plain', 'fn name(&self) -> String {'): base = base.replace(f, '#[inline(never)] ' + f)
        base = base.replace('a * 2', '{ std::hint::black_box(vec![a]); a * 2 }')
    for name, change, want in CASES:
        if ONLY and name not in ONLY: continue
        count += 1
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d); compile(d, 'lib', base, opts); old = items(d); users = {}
            for u, text in (('all', ALL), ('one', ONE), ('glob', GLOB)): compile(d, u, text, opts); users[u] = needs(d, u, old)
            compile(d, 'lib', change(base), opts); new = items(d)
            got = {u: SAME if old[0] == new[0] and all(value(k, ks, old) == value(k, ks, new) for k in ks) else NEW for u, ks in users.items()}
            if '-u' in sys.argv: [print(u, *sorted(why(k, d) for k in ks), sep='\n   ') for u, ks in users.items()]
            if '-k' in sys.argv and got['all'] == NEW: print(name, 'crate hash' if old[0] != new[0] else '', *(f'{k:016x} {why(k, d)} {"gone" if k not in new[1] else "new" if k not in old[1] else "changed"}' for k in users['all'] if value(k, users['all'], old) != value(k, users['all'], new)), sep='\n   ')
            if (got['all'], got['glob'] if want == NAMES else '') != ((SAME, NEW) if want == NAMES else (want, '')): bad += 1; print(f'WRONG {" ".join(opts) or "plain":12} {name}: {got["all"]}, expected {want}' + (', crate hash' if old[0] != new[0] else ''))
            if '-v' in sys.argv: print(f'      {" ".join(opts) or "plain":12} {name}: {got["all"]}, one: {got["one"]}')
print(f'{count} cases, {bad} wrong'); sys.exit(bad > 0)
