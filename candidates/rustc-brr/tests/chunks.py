#!/usr/bin/env python3
"""Is metadata that was encoded in chunks (-Zmetadata-chunks) as good as metadata that was encoded in one piece?
chunks.py RUSTC [MODULES]: compiles a library with many items in one piece, and with chunks of several lengths, each on 1, 4 and 8 threads.
 * The number of threads must not change a byte.
 * The hashes for dependents (-Zinterface-hash) must be the ones of the metadata in one piece, also after an edit that moves all items to
   other chunks. Otherwise such an edit would compile dependents again.
 * The list of what the library has used of its dependencies must be the same.
 * An edit that only changes what is read for some chunks must reach a dependent when the library is compiled again with its saved state.
 * A dependent that uses modules from everywhere must give the same program and the same messages with each of them. The messages show text
   of the library, so they need its files and positions.
FLAGS: more flags for all compilations, such as those of brr."""
import os, pathlib, struct, subprocess, sys, tempfile
RUSTC, N = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 300
FLAGS = [f for f in os.environ.get('FLAGS', '').split() if not f.startswith(('--jobs-frontend', '-Zmetadata-chunk'))]
REST = 0  # the key for what is not about an item, such as the options

def module(i):
    """Items of all kinds. They refer to items of other modules, which are in other chunks."""
    j, k = i * 7 % N, i // 2
    return f'''
pub mod m{i} {{
    use std::{{collections::HashMap, fmt::Debug}};
    /// Number {i}.
    #[derive(Debug, Clone, PartialEq, Default, Hash)]
    pub struct S{i} {{ pub a: u32, pub(crate) b: Vec<u16>, c: Option<Box<super::m{k}::P>> }}
    #[derive(Debug, Clone, PartialEq, Default, Hash)] pub struct P;
    impl S{i} {{ pub fn new(a: u32) -> Self {{ S{i} {{ a, b: vec![{i}], c: None }} }} pub fn both(&self) -> u32 {{ self.a + self.b[0] as u32 }} }}
    #[derive(Debug, Clone, Copy)] #[repr(u8)] pub enum E {{ A = {i % 200}, B(u32), C {{ x: super::m{j}::Alias }} }}
    pub type Alias = u{8 << i % 4};
    pub const TEXT: &str = "text {i}";
    pub const LIST: &[&str] = &["list {i}", super::m{j}::TEXT, TEXT];
    pub static TABLE: [&'static [&'static str]; 2] = [LIST, super::m{k}::LIST];
    pub static CALL: fn(u32) -> u32 = super::m{j}::inlined;
    #[inline] pub fn inlined(a: u32) -> u32 {{ a + {i} }}
    pub const fn constant(a: usize) -> &'static str {{ LIST[a] }}
    pub fn generic<T: Debug + Clone + 'static>(t: T) -> impl Iterator<Item = String> {{
        let mut seen: HashMap<u32, T> = HashMap::new(); seen.insert({i}, t.clone());
        (0..2).map(move |n| format!("{{n}} {{:?}} {{:?}} {{}}", t, seen.values().collect::<Vec<_>>(), constant(n)))
    }}
    pub trait Shape {{ type Out: Debug; const SIDES: u32 = {i}; fn out(&self) -> Self::Out; fn sides(&self) -> u32 {{ Self::SIDES + inlined(1) }} }}
    impl Shape for super::m{j}::P {{ type Out = [u8; {i % 5}]; fn out(&self) -> Self::Out {{ [7; {i % 5}] }} }}
    impl From<super::m{j}::P> for S{i} {{ fn from(_: super::m{j}::P) -> Self {{ S{i}::new({i}) }} }}
    #[same::same] pub mod inner {{ pub fn number() -> u32 {{ {i} }} }}
    impl mac{i % 5}::Special for S{i} {{ fn one(&self) -> u32 {{ {i} }} }}
    impl<T> Extend<T> for S{i} {{ fn extend<I: IntoIterator<Item = T>>(&mut self, _: I) {{}} }}
    pub use super::m{j}::{{inlined as other, TEXT as OTHER}};
    super::make!(made{i}, {i}); mac{i % 5}::make{i % 4}!(); mac{(i + 2) % 5}::make{i % 3}!();
    fn hidden(a: &str) -> usize {{ a.len() }}
    pub fn uses_hidden() -> usize {{ hidden(TEXT) }}
    pub fn old<'a, const L: usize>(a: &'a [u8; L]) -> &'a u8 where S{i}: Clone {{ &a[{i} % L] }}
}}'''

# Macros of other crates: what they make has its positions in the files of those. Each module takes others, so that every chunk needs another selection.
def macros(k): return ''.join(f'''
#[macro_export] macro_rules! make{n} {{ () => {{
    pub fn from{k}_{n}(a: u32) -> u32 {{ a + {n} }}
}}; }}''' for n in range(4)) + f'''
pub trait Special {{ fn both(&self) -> u32; fn one(&self) -> u32; }}
impl<T> Special for T {{ default fn both(&self) -> u32 {{ {k} }} default fn one(&self) -> u32 {{ {k} }} }}'''
# Nothing in the module that this returns shows that it comes from a macro, except the record of what has made it.
SAME = 'extern crate proc_macro; use proc_macro::TokenStream; #[proc_macro_attribute] pub fn same(_: TokenStream, item: TokenStream) -> TokenStream { item }'
UNSTABLE = '#![allow(incomplete_features)] #![feature(specialization)] '  # an impl can only have one of another crate as its parent with this

HEAD = UNSTABLE + '''// A library with many items.
#[macro_export] macro_rules! make { ($name:ident, $n:expr) => {
    pub fn $name<T: std::fmt::Debug>(t: T) -> String { let inner = $n + 1; format!("{:?} {} {}", t, inner, $crate::helper(inner)) }
}; }
pub fn helper(a: u32) -> u32 { a * 2 }
'''

def user(picks):
    body = ''.join(f'''
    {{
        use lib::m{i}::*; use std::io::Write; let s = S{i}::new(3); let mut out = std::io::stdout().lock();
        writeln!(out, "{i} {{s:?}} {{}} {{:?}} {{:?}} {{}}", s.both(), E::B(1), E::C {{ x: 2 }}, TABLE[1][1]).unwrap();
        writeln!(out, "{{}} {{}} {{}} {{}} {{:?}}", CALL(1), inlined(2), other(3), OTHER, generic(P).collect::<Vec<_>>()).unwrap();
        writeln!(out, "{{}} {{}} {{:?}} {{}}", made{i}("x"), uses_hidden(), S{i}::from(lib::m{i * 7 % N}::P), old(&[1, 2, 3])).unwrap();
        writeln!(out, "{{:?}} {{}}", Shape::out(&lib::m{i * 7 % N}::P), <lib::m{i * 7 % N}::P as Shape>::sides(&lib::m{i * 7 % N}::P)).unwrap();
        writeln!(out, "{{}} {{}} {{}}", mac{i % 5}::Special::both(&s), mac{i % 5}::Special::one(&s), inner::number()).unwrap();
        const FOUND: &str = constant(2); match FOUND {{ TEXT => writeln!(out, "constant").unwrap(), _ => panic!() }}
    }}''' for i in picks)
    return f'lib::make!(mine, 5);\nfn main() {{ println!("{{}}", mine(1));{body}\n}}\n'

def wrong(picks):  # each line has an error whose message shows a place in the library
    twice = ''.join(f'impl Extend<Mine> for lib::m{i}::S{i} {{ fn extend<I: IntoIterator<Item = Mine>>(&mut self, _: I) {{}} }}\n' for i in picks)  # the library has these
    return 'struct Mine;\n' + twice + 'fn main() {\n' + ''.join(f'    lib::m{i}::hidden("");\n    lib::m{i}::generic(std::cell::Cell::new(&mut 1));\n    let _: u8 = lib::m{i}::S{i}::new("a");\n    lib::m{i}::made{i}(lib::m{i}::S{i}::absent);\n    lib::m{i}::from{i % 5}_{i % 4}(); lib::m{i}::from{(i + 2) % 5}_{i % 3}();\n' for i in picks) + '}\n'

def rustc(d, name, kind, flags, ok=True):
    r = subprocess.run([RUSTC, f'{name}.rs', f'--crate-name={name}', f'--crate-type={kind}', '--edition=2024', '-Cdebuginfo=line-tables-only', '-Zinterface-hash', *FLAGS, *flags],
        cwd=d, capture_output=True, text=True, env={**os.environ, 'RUSTC_BOOTSTRAP': '1'})
    if (r.returncode == 0) != ok: sys.exit(f'{name} {flags}: exit {r.returncode}\n{r.stderr[-3000:]}')
    return r.stderr

def items(path):
    b = path.read_bytes(); n = struct.unpack(f'<{len(b) // 8}Q', b); end = 2 + 2 * n[1]
    return {k: h for k, h in zip(n[2:end:2], n[3:end:2]) if k != REST}, n[end:]

def differences(a, b): return sum(a[0].get(k) != b[0].get(k) for k in a[0].keys() | b[0].keys()) + (a[1] != b[1])

MACROS = [f'--extern=mac{k}=libmac{k}.rlib' for k in range(5)] + ['--extern=same=libsame.so']
bad = 0
def check(what, ok):
    global bad
    bad += not ok
    if not ok: print('WRONG', what)

with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); cases = 0; body = HEAD
    for i in range(N):  # every third module has a file of its own
        text = module(i); start = f'\npub mod m{i} {{\n'; assert text.startswith(start) and text.endswith('\n}')
        if i % 3 == 1: (d / f'm{i}.rs').write_text('\n' * (i % 7) + text[len(start):-1]); text = f'\npub mod m{i};'
        body += text
    moved = body.replace('pub fn helper', '#[derive(Debug, Clone)] struct New(u32, String); impl New { fn a(&self) {} fn b(&self) {} }\npub fn helper'.replace('\n', ' ', 1))
    assert body.count('\n') == moved.count('\n')
    picks = sorted({0, 1, 2, N // 3, N // 2, N // 2 + 1, N - 2, N - 1})
    (d / 'user.rs').write_text(user(picks)); (d / 'wrong.rs').write_text(wrong(picks))
    for k in range(5): (d / f'mac{k}.rs').write_text(UNSTABLE + f'// Macro crate {k}.' + '\n' * k + macros(k)); rustc(d, f'mac{k}', 'lib', [])
    (d / 'same.rs').write_text(SAME); rustc(d, 'same', 'proc-macro', [])
    # Only the text of functions and an attribute change here, so only the chunks have read something that is different now.
    changed = moved.replace('{ a + ', '{ a + 1000 + ').replace('    pub fn uses_hidden', '    #[deprecated = "changed"] pub fn uses_hidden'); assert changed.count('1000') == changed.count('#[deprecated') > N // 2
    want = {}
    for version, text in (('before', body), ('after', moved), ('changed', changed)):
        (d / 'lib.rs').write_text(text)
        for state in ([], ['-Cincremental=inc']):
            # A length of 1 makes a chunk of each item. 100000 is more than there are, so that one is in one piece, too.
            for length in (0, 1, 7, 512, 4096, 100000):
                first = None
                for threads in ((8,) if length in (0, 100000) else (1, 4, 8)):
                    cases += 1; name = f'{version}, chunks of {length}, {threads} threads{", incremental" if state else ""}'; o = d / f'out-{cases}'; o.mkdir()
                    flags = ['-Zmetadata-chunks=1000000', f'-Zmetadata-chunk-len={length}'] if length else []
                    rustc(d, 'lib', 'lib', [*flags, *(f + f'-{length}-{threads}' for f in state), f'--jobs-frontend={threads}', '-Zunstable-options', '--emit=metadata,link', '-L.', *MACROS, f'--out-dir={o}'])
                    meta = (o / 'liblib.rmeta').read_bytes(); hashes = items(o / 'liblib.items')
                    if first is None: first = meta
                    check(f'{name}: not the bytes of 1 thread', meta == first)
                    one = want.setdefault((version, 'items'), hashes); n = differences(one, hashes); check(f'{name}: {n} of {len(hashes[0])} hashes differ', not n)
                    used = (o / 'liblib.used').read_bytes(); check(f'{name}: other items of dependencies count as used', want.setdefault((version, bool(state), 'used'), used) == used)
                    if length and threads > 1 and threads < 8: continue
                    use = ['-L.', *MACROS, f'--extern=lib={o}/liblib.rlib', f'--out-dir={o}']
                    warnings = rustc(d, 'user', 'bin', use); r = subprocess.run([o / 'user'], capture_output=True, text=True)
                    check(f'{name}: the program fails: {r.stderr[-300:]}', r.returncode == 0 and len(r.stdout.splitlines()) == 1 + 6 * len(picks))
                    check(f'{name}: the program prints something else', want.setdefault((version, 'out'), r.stdout) == r.stdout)
                    message = rustc(d, 'wrong', 'bin', use, ok=False); check(f'{name}: no text of the library in the messages', message.count('--> lib.rs') + message.count('::: lib.rs') >= len(picks) // 2 and all(f'm{i}.rs:' in message for i in picks if i % 3 == 1) and all(f'mac{k}.rs:' in message for k in {q for i in picks for q in (i % 5, (i + 2) % 5)}))
                    check(f'{name}: other messages', want.setdefault((version, 'messages'), message) == message)
                    check(f'{name}: not all impls of the library are known', message.count('conflicting implementation in crate `lib`') == len(picks))
                    check(f'{name}: other warnings', want.setdefault((version, 'warnings'), warnings) == warnings)
                    size = len(meta); print(f'{name}: {size / 1e6:.2f} MB', flush=True)
                    for f in o.iterdir(): f.unlink()
print(f'{cases} libraries of {N} modules, {bad} wrong'); sys.exit(bad > 0)
