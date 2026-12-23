"""Small workspaces, built with the store and with stock, in several directories. Everything a user can see has to be the same.
Usage: cases.py [NAME...]   or   cases.py random SEED STEPS"""
import concurrent.futures, ctypes, os, threading, pathlib, random, re, shutil, signal, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; BIN = pathlib.Path(os.environ.get('REUSE_BIN', HERE/'bin')).resolve(); W = pathlib.Path(tempfile.mkdtemp(prefix='reuse-cases-')); BASE = {**os.environ, 'CARGO_BUILD_JOBS': '2', 'CARGO_TERM_COLOR': 'never'}
def package(n, more=''): return f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2024"\n' + more
def directories(program, target):
    """Where debug information says that the sources are, as far as they are in a test."""
    r = subprocess.run(['readelf', '--debug-dump=info', '--dwarf-depth=1', program], capture_output=True, text=True, errors='replace').stdout
    found = {re.sub(r'/?(/\.)+/?(?=/|$)|\.\w+(?=\.rcgu)', '', x).replace(str(target), '{target}') for x in re.findall(r'DW_AT_(?:comp_dir|GNU_dwo_name|dwo_name)\s*:.*?(/\S+)$', r, re.M)}; return sorted(x for x in found if not x.startswith(('/rustc', '/nix')))
class Place:
    """One worktree, with a target directory for stock and one for the tool."""
    def __init__(s, top, name): s.top = top; s.d = top/name/'x'; s.log = top/'log'; s.d.mkdir(parents=True); s.files = {}; s.killed = False
    def put(s, files):
        for f in set(s.files) - set(files): (s.d/f).unlink()
        for f, t in files.items():
            if s.files.get(f) != t: (s.d/f).parent.mkdir(parents=True, exist_ok=True); (s.d/f).write_text(t)
        s.files = dict(files)
    def target(s, who): return s.d.parent/f'target-{who}'
    def env(s, who, env): return {**BASE, 'CARGO_TARGET_DIR': str(s.target('tool' if who != 'stock' else 'stock')), **({'RUSTC_WRAPPER': str(BIN/'reuse'), 'REUSE_STORE': str(s.top/'store'), 'REUSE_LOG': str(s.log)} if who == 'tool' else {}), **env}
    def wait(s):
        for _ in range(500):
            if not list((s.top/'store').glob('part-*')): return
            time.sleep(0.01)
        assert s.killed, 'a result was not filed'; [shutil.rmtree(p) for p in (s.top/'store').glob('part-*')]
    def cargo(s, who, args=('build',), env={}):
        """Exit code and messages, in an order that does not depend on which crate was first."""
        r = subprocess.run(['cargo', *args, '--offline', '-q'], cwd=s.d, env=s.env(who, env), capture_output=True, text=True, errors='replace', timeout=50); t = r.stderr.replace(str(s.target('tool' if who != 'stock' else 'stock')), '{target}'); t = re.sub(r'-[0-9a-f]{16}\b|\d+\.\d+s|\(\d+\)', '', t); return r.returncode, sorted(b.strip('\n') for b in t.split('\n\n') if b.strip()), re.sub(r'\(\d+\)|\d+\.\d+s', '', r.stdout) if args[0] != 'build' else ''
    def foreign(s, program, who):
        """Directories of other tests or worktrees that a program names."""
        return sorted({re.sub(rb'/?(/\.)+/?(?=/|$)', b'', x)[:120] for x in re.findall(re.escape(str(W)).encode() + rb'/[^\0"\s:]+', program.read_bytes()) if not x.startswith((str(s.d.parent).encode() + b'/', str(s.target(who)).encode()))})
    def run(s, who, env={}):
        out = []
        for p in sorted(q for q in (s.target(who)/'debug').glob('*') if q.is_file() and os.access(q, os.X_OK) and q.suffix == ''):
            r = subprocess.run([p], cwd=s.d, env={**BASE, 'RUST_BACKTRACE': '1', **env}, capture_output=True, text=True, timeout=10); out.append((p.name, r.returncode, r.stdout.replace(str(s.target(who)), '{target}'), directories(p, s.target(who)), s.foreign(p, who), re.sub(r'\(\d+\)|0x[0-9a-f]+|/?(/\.)+/?(?=/)', '', r.stderr).replace(str(s.target(who)), '{target}').replace('./target-stock/', './target/')))
        return out
# Known difference: a full path of a source has a tail of `/.` in it when a panic prints it.
CASES = {}
def case(name, files, *steps, **o): CASES[name] = (files, steps, o)
ONE = package('x', '[workspace]\n')
MAIN = 'fn main() { println!("{}", f()); }\n'
case('variable', {'Cargo.toml': ONE, 'src/main.rs': 'fn f() -> &\'static str { option_env!("COLOUR").unwrap_or("none") }\n' + MAIN}, {'env': {'COLOUR': 'red'}}, {'env': {'COLOUR': 'blue'}}, {}, {'env': {'COLOUR': 'red'}})
case('included file', {'Cargo.toml': ONE, 'src/a.txt': 'one', 'src/main.rs': 'fn f() -> &\'static str { include_str!("a.txt") }\n' + MAIN}, {'src/a.txt': 'two'}, {'src/a.txt': 'one'})
case('directory in the program', {'Cargo.toml': ONE, 'src/main.rs': 'fn f() -> &\'static str { concat!(env!("CARGO_MANIFEST_DIR"), " ", file!(), " ", module_path!()) }\n' + MAIN}, {'src/main.rs': 'fn f() -> &\'static str { env!("CARGO_MANIFEST_DIR") }\n' + MAIN})
GEN = 'use std::{env, fs}; fn main() { println!("cargo:rerun-if-changed=in.txt"); let t = fs::read_to_string("in.txt").unwrap(); fs::write(env::var("OUT_DIR").unwrap() + "/g.rs", format!("pub fn g(p: bool) -> &\'static str {{\\n    if p {{ panic!(\\"from generated code\\") }} \\"{}\\"\\n}}\\n", t)).unwrap(); println!("cargo:rustc-env=FROM_SCRIPT={}", t.len()); }\n'
case('build script', {'Cargo.toml': ONE, 'in.txt': 'abc', 'build.rs': GEN, 'src/main.rs': 'include!(concat!(env!("OUT_DIR"), "/g.rs"));\nfn f() -> String { format!("{} {}", g(false), env!("FROM_SCRIPT")) }\n' + MAIN}, {'in.txt': 'other'}, {'in.txt': 'abc'})
case('build script of a library', {'Cargo.toml': ONE.replace('[work', '[dependencies]\nk = { path = "k" }\n[work'), 'src/main.rs': 'fn f() -> &\'static str { k::g(false) }\n' + MAIN, 'k/Cargo.toml': package('k'), 'k/in.txt': 'abc', 'k/build.rs': GEN, 'k/src/lib.rs': 'include!(concat!(env!("OUT_DIR"), "/g.rs"));\npub const D: &str = env!("OUT_DIR");\n'}, {'k/in.txt': 'other'}, {'src/main.rs': 'fn f() -> &\'static str { k::D.rsplit(\'/\').next().unwrap(); k::g(true) }\n' + MAIN}, {'src/main.rs': 'fn f() -> &\'static str { k::D }\n' + MAIN})
LIB = {'Cargo.toml': ONE.replace('[work', '[dependencies]\nk = { path = "k" }\n[work'), 'k/Cargo.toml': package('k'), 'k/src/lib.rs': 'pub fn k(a: u32) -> u32 {\n    if a == 9 { panic!("nine") } a + 1\n}\npub fn show<T: std::fmt::Debug>(t: T) -> String { format!("{t:?} {}", std::panic::Location::caller()) }\n#[macro_export] macro_rules! two { ($a:expr) => { $a + $crate::k($a) } }\npub struct S { hidden: u8 }\n#[deprecated] pub fn old() {}\n', 'src/main.rs': 'fn f() -> u32 { k::k(1) }\n' + MAIN}
def with_f(b): return {'src/main.rs': 'fn f() -> u32 { ' + b + ' }\n' + MAIN}
case('errors that name a library', LIB, *[with_f(b) for b in ('k::k()', 'k::k("a")', 'let _ = k::S { hidden: 1 }; 1', 'k::two!("a")', 'k::nope()', 'k::old(); 2', 'k::show(|| 1).len() as u32', 'k::k(1)')])
case('panic in a library', LIB, with_f('k::k(9)'), with_f('println!("{}", k::show(k::two!(4))); k::two!(3)'), {'k/src/lib.rs': '// moved\n' + LIB['k/src/lib.rs'], **with_f('k::k(9)')})
case('warnings', LIB, with_f('let unused = 1; k::k(2)'), with_f('k::k(2)'), with_f('let unused = 1; k::k(2)'), {'k/src/lib.rs': LIB['k/src/lib.rs'] + 'fn nobody() {}\n'}, {'k/src/lib.rs': LIB['k/src/lib.rs'] + 'fn nobody() {}\n', **with_f('k::k(3)')})
case('modules', {'Cargo.toml': ONE, 'src/main.rs': 'mod a; fn f() -> u32 { a::a() }\n' + MAIN, 'src/a.rs': 'pub fn a() -> u32 { 1 }\n'}, {'src/a.rs': None, 'src/a/mod.rs': 'mod b; pub fn a() -> u32 { b::b() }\n', 'src/a/b.rs': 'pub fn b() -> u32 { 7 }\n'}, {'src/a/mod.rs': 'pub fn a() -> u32 { 2 }\n'}, {})
case('a module in two places', {'Cargo.toml': ONE, 'src/main.rs': 'mod a; fn f() -> u32 { a::a() }\n' + MAIN, 'src/a/mod.rs': 'pub fn a() -> u32 { 1 }\n'}, {'src/a.rs': 'pub fn a() -> u32 { 2 }\n'}, {'src/a/mod.rs': None, 'src/a.rs': 'pub fn a() -> u32 { 2 }\n'})
case('procedural macro', {'Cargo.toml': ONE.replace('[work', '[dependencies]\np = { path = "p" }\n[work'), 'p/Cargo.toml': package('p', '[lib]\nproc-macro = true\n'), 'p/src/lib.rs': 'use proc_macro::TokenStream; #[proc_macro] pub fn n(_: TokenStream) -> TokenStream { "5".parse().unwrap() }\n#[proc_macro] pub fn bad(_: TokenStream) -> TokenStream { panic!("no") }\n', 'src/main.rs': 'fn f() -> u32 { p::n!() }\n' + MAIN}, {'p/src/lib.rs': 'use proc_macro::TokenStream; #[proc_macro] pub fn n(_: TokenStream) -> TokenStream { "6".parse().unwrap() }\n#[proc_macro] pub fn bad(_: TokenStream) -> TokenStream { panic!("no") }\n'}, {'src/main.rs': 'fn f() -> u32 { p::bad!() }\n' + MAIN})
case('features and options', {'Cargo.toml': package('x', '[features]\nbig = []\n[workspace]\n'), 'src/main.rs': 'fn f() -> String { format!("{:?}", (cfg!(feature = "big"), cfg!(debug_assertions), cfg!(special))) }\n' + MAIN}, {'args': ('build', '--features', 'big')}, {'env': {'RUSTFLAGS': '--cfg special'}}, {'Cargo.toml': package('x', '[features]\nbig = []\n[workspace]\n[profile.dev]\ndebug-assertions = false\n')}, {})
case('other commands', LIB | {'src/main.rs': LIB['src/main.rs'] + '#[test] fn t() { assert_eq!(f(), 2); }\n'}, {'args': ('check',)}, {'args': ('test',)}, {'args': ('build', '--release')}, {'args': ('test',), 'src/main.rs': with_f('k::k(2)')['src/main.rs'] + '#[test] fn t() { assert_eq!(f(), 2); }\n'}, {'args': ('check',), **with_f('k::k("a")')})
case('files with odd names', {'Cargo.toml': ONE, 'src/main.rs': '#[path = "a b.rs"] mod a; #[path = "ü.rs"] mod u; fn f() -> u32 { a::a() + u::u() }\n' + MAIN, 'src/a b.rs': 'pub fn a() -> u32 { 1 }\n', 'src/ü.rs': 'pub fn u() -> u32 { 1 }\n'}, {'src/a b.rs': 'pub fn a() -> u32 { 5 }\n'}, {'src/ü.rs': 'pub fn u() -> u32 { 5 }\n'})
case('length of a directory', {'Cargo.toml': ONE, 'src/main.rs': 'const N: usize = env!("CARGO_MANIFEST_DIR").len(); fn f() -> usize { N }\n' + MAIN}, {})
case('odd values', {'Cargo.toml': ONE, 'src/main.rs': 'fn f() -> String { format!("{:?} {}", option_env!("V"), cfg!(special)) }\n' + MAIN}, *[{'env': {'V': v}} for v in ('{CWD}', '/', 'a\\nb', 'a\\\nb', 'a\nb', '\\')], {'env': {'NIX_RUSTFLAGS': '--cfg special'}}, {}, {'env': {'CARGO_BUILD_JOBS': '3'}})
case('directory read by a macro of a library', {**{f: LIB[f] for f in ('Cargo.toml', 'k/Cargo.toml')}, 'src/t.txt': 't', 'k/src/lib.rs': '#[macro_export] macro_rules! long { () => { env!("CARGO_MANIFEST_DIR").len() } }\n', 'src/main.rs': 'const N: usize = k::long!(); const T: &str = include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/src/t.txt")); fn f() -> usize { N + T.len() }\n' + MAIN}, {})
OUTER = {'Cargo.toml': ONE.replace('[workspace]\n', '[dependencies]\nk = { path = "k" }\n[workspace]\nexclude = ["k"]\n'), 'k/Cargo.toml': package('k'), 'k/in.txt': 'abc', 'k/build.rs': GEN.replace('FROM_SCRIPT', 'F'), 'k/src/lib.rs': 'include!(concat!(env!("OUT_DIR"), "/g.rs"));\npub fn here() -> bool { std::fs::exists(file!()).unwrap() }\n', 'src/i.rs': 'fn i() -> &\'static str { file!() }\n', 'src/main.rs': 'include!(concat!(env!("CARGO_MANIFEST_DIR"), "/src/i.rs"));\nfn f() -> String { std::panic::set_hook(Box::new(|p| println!("{}", std::fs::exists(p.location().unwrap().file()).unwrap()))); let _ = std::panic::catch_unwind(|| k::g(true)); format!("{} {}", std::fs::exists(i()).unwrap(), k::here()) }\n' + MAIN}
case('sources by their full path', OUTER, {'env': {'CARGO_INCREMENTAL': '0'}}, {'args': ('run', '--release')})
case('libraries as examples', LIB | {'Cargo.toml': LIB['Cargo.toml'] + '[[example]]\nname = "e"\ncrate-type = ["rlib"]\n', 'examples/e.rs': 'pub fn e() {}\n'}, {'args': ('build', '--examples')}, {'args': ('check', '--all-targets')})
case('odd text in a warning', {'Cargo.toml': ONE, 'src/main.rs': 'fn f() -> u32 { let x = "{TOP} {CWD}"; 1 }\n' + MAIN}, {'src/main.rs': 'fn f() -> u32 { let x = "' + str(W/'odd-text-in-a-warning/one/x') + '/y"; 1 }\n' + MAIN})
case('renamed directories', {'Cargo.toml': ONE, 'src/t.txt': 't', 'src/i.rs': 'fn g() -> &\'static str { file!() }\n', 'src/main.rs': 'include!(concat!(env!("CARGO_MANIFEST_DIR"), "/src/i.rs"));\nfn f() -> bool { g().starts_with("/src") }\n' + MAIN}, {'env': {'RUSTFLAGS': '--remap-path-prefix={here}=/src'}}, {})
def profile(t): return ONE + '[profile.dev]\n' + t + '\n'
case('kinds of debug information', {'Cargo.toml': ONE, 'src/main.rs': 'fn f() -> u32 { 1 }\n' + MAIN}, {'Cargo.toml': profile('split-debuginfo = "unpacked"')}, {'Cargo.toml': profile('split-debuginfo = "packed"')}, {'env': {'RUSTFLAGS': '-Clink-arg=-Wl,--compress-debug-sections=zlib'}}, {'Cargo.toml': profile('strip = "debuginfo"')}, {'Cargo.toml': profile('debug = "line-tables-only"')}, {'env': {'CARGO_INCREMENTAL': '0'}}, {'env': {'RUSTFLAGS': '-Cprefer-dynamic -Crpath'}})
case('example and test programs', LIB | {'examples/e.rs': 'fn main() { println!("{}", k::k(4)); }\n', 'tests/t.rs': '#[test] fn t() { assert_eq!(k::k(1), 2); }\n', 'src/lib.rs': '/// ```\n/// assert_eq!(x::y(), 1);\n/// ```\npub fn y() -> u32 { 1 }\n'}, {'args': ('run', '--example', 'e')}, {'args': ('test',)}, {'args': ('run', '--example', 'e'), 'k/src/lib.rs': LIB['k/src/lib.rs'].replace('a + 1', 'a + 2')}, {'args': ('test',), 'k/src/lib.rs': LIB['k/src/lib.rs'].replace('a + 1', 'a + 2')}, {'args': ('build', '--all-targets')})

# Things that happen around a build. Each gets a directory and returns what is wrong.
HAZARDS = {}
def hazard(f): HAZARDS[f.__name__.replace('_', ' ')] = f; return f
def same(p, env={}, note=''): return compare(p, ('build',), env, note)
MACRO = LIB | {'Cargo.toml': LIB['Cargo.toml'].replace('k = { path = "k" }', 'p = { path = "p" }'), 'p/Cargo.toml': package('p', '[lib]\nproc-macro = true\n')}; [MACRO.pop(f) for f in ('k/Cargo.toml', 'k/src/lib.rs')]
def macro(body): return 'use proc_macro::TokenStream; #[proc_macro] pub fn n(_: TokenStream) -> TokenStream { ' + body + ' }\n'
@hazard
def saved_while_it_compiles(top):
    # The macro runs after rustc has read v.rs, so it saves at just the wrong time.
    a, b = Place(top, 'one'), Place(top, 'the-second-work-tree'); bad = []; files = MACRO | {'p/src/lib.rs': macro('if let Ok(t) = std::env::var("SAVE") { std::fs::write("src/v.rs", t).unwrap(); } "v::V".parse().unwrap()'), 'src/v.rs': 'pub const V: u32 = 1;', 'src/main.rs': 'mod v; fn f() -> u32 { p::n!() }\n' + MAIN}
    for who in ('stock', 'tool'): a.put(files | {'src/v.rs': 'pub const V: u32 = 1; '}); a.put(files); a.cargo(who, env={'SAVE': 'pub const V: u32 = 2;'}); a.files['src/v.rs'] = '?'
    a.wait(); a.put(files | {'src/v.rs': 'pub const V: u32 = 2;'}); bad += same(a, note='again'); a.wait(); b.put(a.files); return bad + same(b, note='elsewhere')
@hazard
def files_for_the_linker(top):
    p = Place(top, 'one'); bad = []; c = lambda n: f'int foo(void) {{ return {n}; }}\n'; main = 'unsafe extern "C" { fn foo() -> i32; } fn f() -> i32 { unsafe { foo() } }\n' + MAIN
    make = 'use std::{env, process::Command}; fn main() { let o = env::var("OUT_DIR").unwrap(); println!("cargo:rerun-if-changed=foo.c"); assert!(Command::new("sh").args(["-c", &format!("cc -c foo.c -o {o}/foo.o && rm -f {o}/libfoo.a && ar crs {o}/libfoo.a {o}/foo.o")]).status().unwrap().success()); %s }\n'
    for how, say in {'search': 'println!("cargo:rustc-link-search={o}\\ncargo:rustc-link-lib=static=foo");', 'native': 'println!("cargo:rustc-link-search=native={o}\\ncargo:rustc-link-lib=static=foo");', 'object': 'println!("cargo:rustc-link-arg={o}/foo.o");'}.items():
        for n in (1, 2, 1): p.put({'Cargo.toml': ONE, 'build.rs': make % say, 'foo.c': c(n), 'src/main.rs': main}); bad += same(p, note=f'{how} {n}'); p.wait()
    # Files that only another file names: an object of a thin archive, and a script in a script.
    thin = make.replace('ar crs ', 'ar crsT ') % 'println!("cargo:rustc-link-search=native={o}/a\\ncargo:rustc-link-lib=static=foo");'; thin = thin.replace('{o}/libfoo.a && ar', '{o}/a/libfoo.a; mkdir -p {o}/a && ar').replace('crsT {o}/libfoo.a', 'crsT {o}/a/libfoo.a')
    script = 'fn main() { let o = std::env::var("CARGO_MANIFEST_DIR").unwrap(); println!("cargo:rerun-if-changed=none\\ncargo:rustc-link-arg={o}/top.ld"); }\n'
    for n in (1, 2): p.put({'Cargo.toml': ONE, 'build.rs': thin, 'foo.c': c(n), 'src/main.rs': main}); bad += same(p, note=f'thin archive {n}'); p.wait()
    for n in (1, 2): p.put({'Cargo.toml': ONE, 'build.rs': script, 'top.ld': f'INCLUDE "{p.d}/sym.ld"\n', 'sym.ld': f'value = {n};\n', 'src/main.rs': 'unsafe extern "C" { static value: u8; } fn f() -> usize { (&raw const value) as usize }\n' + MAIN}); [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]; bad += same(p, {'RUSTFLAGS': '-Crelocation-model=static'}, f'script {n}'); p.wait()
    p.put({'Cargo.toml': ONE, 'src/main.rs': '#[link(name = "foo", kind = "dylib")] ' + main}); lib = top/'lib'; lib.mkdir()
    for n in (3, 4):
        (lib/'foo.c').write_text(c(n)); subprocess.run('cc -c foo.c && rm -f libfoo.a && ar crs libfoo.a foo.o', shell=True, cwd=lib, check=True); [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]; bad += same(p, {'LIBRARY_PATH': str(lib)}, f'LIBRARY_PATH {n}'); p.wait(); [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]; bad += same(p, {'NIX_LDFLAGS': os.environ.get('NIX_LDFLAGS', '') + f' -L {lib}'}, f'NIX_LDFLAGS {n}'); p.wait()
    for n in (5, 6):
        (lib/'foo.c').write_text(c(n)); subprocess.run('cc -c foo.c', shell=True, cwd=lib, check=True); (lib/'my-gcc').write_text(f'#!/bin/sh\n# {n}\nexec cc "$@" {lib}/foo.o\n'); (lib/'my-gcc').chmod(0o755); p.put({'Cargo.toml': ONE, 'src/main.rs': main}); [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]; bad += same(p, {'RUSTFLAGS': f'-Clinker={lib}/my-gcc'}, f'linker {n}'); p.wait()
    return bad
@hazard
def the_next_build_at_once(top):
    a, b = Place(top, 'one'), Place(top, 'the-second-work-tree'); big = ''.join(f'fn f{i}(v: &mut Vec<u64>) {{ v.push({i}); v.sort_by(|a, b| b.cmp(a)); println!("{{:?}}", v.iter().map(|x| x + {i}).collect::<Vec<_>>()); }}\n' for i in range(400)) + 'fn f() -> u32 { let mut v = vec![]; if std::env::args().count() > 5 { ' + ''.join(f'f{i}(&mut v);' for i in range(400)) + ' } '
    one = {'Cargo.toml': ONE, 'src/main.rs': 'mod a;\n' + big + 'a::A }\n' + MAIN, 'src/a.rs': 'pub const A: u32 = 1;\n'}; a.put(one); a.cargo('tool'); a.put(one | {'src/main.rs': big + '0 }\n' + MAIN}); a.cargo('tool'); a.wait(); b.put(one); bad = same(b); b.put(one | {'src/a.rs': 'pub const A: u32 = 77;\n'}); return bad + same(b)
@hazard
def a_macro_that_plain_rustc_built(top):
    p = Place(top, 'one'); bad = []; m = lambda n: {'p/src/lib.rs': macro(f'"{n}".parse().unwrap()')}; user = lambda t: {'k/Cargo.toml': package('k', '[dependencies]\np = { path = "../p" }\n'), 'k/src/lib.rs': f'pub fn k() -> u32 {{ p::n!() }}{t}\n'}
    base = MACRO | {'Cargo.toml': LIB['Cargo.toml'], 'src/main.rs': 'fn f() -> u32 { k::k() }\n' + MAIN}
    for files, plain in ((m(5) | user(''), 0), (m(5) | user('//'), 0), (m(6) | user('//'), 1), (m(6) | user(''), 0), (m(6) | user(''), 0)):
        p.put(base | files)
        if plain: p.cargo('plain')
        else: bad += same(p)
        p.wait()
    return bad
@hazard
def what_a_process_inherits(top):
    p = Place(top, 'one'); p.put(MACRO | {'p/src/lib.rs': macro('std::io::Write::write_all(&mut std::io::stderr(), b"caf\\xe9\\n").unwrap(); "7".parse().unwrap()'), 'src/main.rs': 'fn f() -> u32 { p::n!() }\n' + MAIN}); bad = same(p, note='not UTF-8 on stderr')
    for note, before in (('not UTF-8 in a variable', "export ODD=$(printf '\\377')"), ('few open files', 'ulimit -n 150')):
        shutil.rmtree(p.target('tool')); shutil.rmtree(top/'store', ignore_errors=True); r = subprocess.run(['sh', '-c', f'{before}; exec cargo build --offline -q'], cwd=p.d, env=p.env('tool', {}), capture_output=True)
        if r.returncode or p.run('stock') != p.run('tool'): bad.append(f'      {note}: exit {r.returncode} {r.stderr[-500:]}')
        p.wait()
    return bad
@hazard
def moved_and_shared_directories(top):
    gen = CASES['build script'][0] | {'src/main.rs': 'include!(concat!(env!("OUT_DIR"), "/g.rs"));\nfn f() -> String { g(true).into() }\n' + MAIN}; lib = LIB | with_f('k::k(9)'); bad = []
    a = Place(top/'moved', 'one'); a.put(lib); bad += same(a); a.wait(); a.d.parent.rename(top/'moved'/'two'); a.d = top/'moved'/'two'/'x'; a.put(lib | with_f('k::k(9) + 1')); a.cargo('tool'); a.wait(); b = Place(top/'moved', 'the-third-worktree'); b.put(a.files); bad += same(b, note='after another one was moved')
    # A target directory inside of the worktree, and one outside.
    a = Place(top/'generated', 'one'); a.put(gen); a.target = lambda who: a.d/('target' if who != 'stock' else 'target-stock'); bad += same(a, note='target inside'); a.wait(); b = Place(top/'generated', 'the-second-work-tree'); b.put(gen); bad += same(b, note='target outside')
    # Two worktrees with one target directory, whose cache comes from a third.
    c = Place(top/'shared', 'first'); c.put(lib); c.cargo('tool'); c.wait(); a, b = (Place(top/'shared', n) for n in ('one', 'the-second-work-tree')); a.target = b.target = lambda who: top/'shared'/f'target-{who}'
    for i, p in enumerate((a, b, a)): p.put(lib | with_f(f'k::k(9) + {i}')); bad += same(p, note=f'shared target {i}'); p.wait()
    return bad
def big(n): return ''.join(f'fn f{i}(v: &mut Vec<u64>) {{ v.push({i}); v.sort_by(|a, b| b.cmp(a)); println!("{{:?}}", v.iter().map(|x| x + {i}).collect::<Vec<_>>()); }}\n' for i in range(n)) + 'fn all() { let mut v = vec![]; if std::env::args().count() > 5 { ' + ''.join(f'f{i}(&mut v);' for i in range(n)) + ' } }\n'
class Late:
    """Stops the processes that file results as soon as they start, and lets them go on at the end."""
    def __init__(s, store): s.what = f'--file\0{store}'.encode(); s.pids = set(); s.on = True; s.t = threading.Thread(target=s.watch)
    def watch(s):
        while s.on:
            for p in os.listdir('/proc'):
                if p.isdigit() and int(p) > s.first and int(p) not in s.pids:
                    try:
                        if s.what in open(f'/proc/{p}/cmdline', 'rb').read(): os.kill(int(p), signal.SIGSTOP); s.pids.add(int(p))
                    except OSError: pass
    def __enter__(s): s.first = os.getpid(); s.t.start()
    def __exit__(s, *_): s.on = False; s.t.join(); [os.kill(p, signal.SIGCONT) for p in s.pids if os.path.exists(f'/proc/{p}')]
@hazard
def filed_too_late(top):
    lib = LIB | {'k/src/lib.rs': LIB['k/src/lib.rs'] + 'pub fn each<T: Copy + Into<u64>>(t: T) -> u64 { if t.into() == 77 { panic!("77") } t.into() }\n', 'src/main.rs': big(200) + 'fn f() -> u64 { all(); k::each(3u32) }\n' + MAIN}; bad = []
    # Another worktree builds in the same target directory before the cache of the first one is filed.
    a, b, c = (Place(top, n) for n in ('one', 'the-second-work-tree', 'the-third-worktree')); a.target = b.target = lambda who: top/f'target-{who}'; [p.put(lib) for p in (a, b, c)]
    with Late(top/'store'): a.cargo('tool'); b.put(lib | {'src/main.rs': lib['src/main.rs'] + '// b\n'}); b.cargo('tool')
    a.wait(); c.put(lib | {'src/main.rs': lib['src/main.rs'] + '// c\n'}); bad += same(c, note='after a shared target'); c.wait()
    # Somebody changes the program.
    d, e = Place(top/'strip', 'one'), Place(top/'strip', 'the-second-work-tree'); d.put(lib); e.put(lib)
    with Late(top/'strip/store'): d.cargo('tool'); subprocess.run(['strip', d.target('tool')/'debug/x'], check=True)
    d.wait(); return bad + same(e, note='after strip')
@hazard
def a_moved_library(top):
    # m1 gets new code from `a` after the move, which still has the old name in it. Elsewhere only m2 is different.
    main = 'fn main() { println!("{} {}", b::m1::one(), b::m2::two()); }'; files = {'Cargo.toml': ONE.replace('[work', '[dependencies]\nb = { path = "b" }\n[work'), 'src/main.rs': main, 'a/Cargo.toml': package('a'), 'a/src/lib.rs': 'pub fn show<T: std::fmt::Debug>(t: T) -> String { let v = vec![format!("{t:?}")]; v[0].clone() }\n', 'b/Cargo.toml': package('b', '[dependencies]\na = { path = "../a" }\n'), 'b/src/lib.rs': 'pub mod m1; pub mod m2;', 'b/src/m1.rs': '#[derive(Debug)] pub struct One(pub u8); pub fn one() -> String { a::show(One(1)) }\n', 'b/src/m2.rs': 'pub fn two() -> u32 { 2 }\n'}; moved = files | {'b/src/m1.rs': files['b/src/m1.rs'].replace('One(1)', '(11u8, 2u16)')}
    p = Place(top, 'one'); p.target = lambda who: p.d/'target'; p.put(files); p.cargo('tool'); p.wait(); p.d.parent.rename(top/'two'); p.d = top/'two'/'x'
    p.put(moved); p.cargo('tool'); p.wait(); q = Place(top, 'the-third-worktree'); q.target = lambda who: q.d/('target' if who != 'stock' else 'target-stock'); q.put(moved | {'b/src/m2.rs': 'pub fn two() -> u32 { 4 }\n'}); bad = same(q); q.wait(); q.put(moved); return bad + same(q)
@hazard
def tests_in_a_shared_target(top):
    # The tests need `d`, so they start while the library itself is being compiled.
    files = {'Cargo.toml': package('x', '[dev-dependencies]\nd = { path = "d" }\n[workspace]\n'), 'src/lib.rs': big(400) + '#[test] fn t() { assert_eq!(d::d(), 1); all(); }\n', 'd/Cargo.toml': package('d'), 'd/src/lib.rs': big(40).replace('fn all', 'pub fn all') + 'pub fn d() -> u32 { 1 }\n'}; a, b = Place(top, 'one'), Place(top, 'the-second-work-tree'); a.target = b.target = lambda who: top/f'target-{who}'; bad = []
    for i, p in enumerate((a, b, a, b)): p.put(files | {f: files[f] + f'// {i}\n' for f in ('src/lib.rs', 'd/src/lib.rs')}); bad += compare(p, ('test', '--no-run'), {}, f'build {i}'); p.wait()
    return bad
@hazard
def options_in_a_file(top):
    p = Place(top, 'one'); p.put(CASES['odd values'][0]); f = top/'options'; bad = []
    for t in ('--cfg\nspecial\n', '--cfg\nplain\n'): f.write_text(t); [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]; bad += same(p, {'RUSTFLAGS': f'@{f}'}, t); p.wait()
    return bad
@hazard
def a_damaged_store(top):
    a, b = Place(top, 'one'), Place(top, 'the-second-work-tree'); bad = []; files = LIB | {'Cargo.toml': LIB['Cargo.toml'] + '[profile.dev]\ndebug = false\n'}; a.put(files); bad += same(a); a.wait(); b.put(files)
    for how in (lambda t: t[:len(t) // 2], lambda t: b'', None):
        for f in [f for d in ('results', 'keys', 'caches') for f in (top/'store'/d).rglob('*') if f.is_file()]:
            if how: t = how(f.read_bytes()); f.unlink(); f.write_bytes(t)
            elif not f.name.isdigit(): f.unlink()
        for w in ('stock', 'tool'): shutil.rmtree(b.target(w), ignore_errors=True)
        bad += same(b); b.wait(); n = b.log.read_text().count('hit'); shutil.rmtree(b.target('tool')); bad += same(b, note='again'); b.wait()
        if b.log.read_text().count('hit') == n: bad.append('      the store was not repaired')
    return bad
@hazard
def two_kinds_of_library(top):
    p = Place(top, 'one'); bad = []; k = {'k/Cargo.toml': package('k', '[dependencies]\nj = { path = "../j" }\n'), 'k/src/lib.rs': 'pub fn k() -> u32 { j::j() }\n', 'j/Cargo.toml': package('j')}
    for n in (1, 2, 1):
        p.put(k | {'Cargo.toml': package('x', '[lib]\ncrate-type = ["lib", "cdylib"]\n[dependencies]\nk = { path = "k" }\n[workspace]\n'), 'src/lib.rs': '#[unsafe(no_mangle)] pub extern "C" fn val() -> u32 { k::k() }\n', 'j/src/lib.rs': f'pub fn j() -> u32 {{ {n} }}\n'}); bad += same(p); p.wait(); copy = top/f'{len(os.listdir(top))}.so'; shutil.copy(p.target('tool')/'debug/libx.so', copy); got = ctypes.CDLL(str(copy)).val(); shutil.rmtree(p.target('tool'))
        if got != n: bad.append(f'      cdylib: {got}, not {n}')
    return bad
def compare(p, args, env, note):
    env = {k: v.replace('{here}', str(p.d)) for k, v in env.items()}; out = []; a, b = p.cargo('stock', args, env), p.cargo('tool', args, env)
    if note == 'round 0 step 0' and a[0]: out.append(f'      the first version does not build: {a[1]}')
    if a != b: out.append(f'      {note}\n        stock {str([x for x in a if x not in b])[:900]}\n        tool  {str([x for x in b if x not in a])[:900]}')
    if a[0] == b[0] == 0 and args[0] == 'build' and '--release' not in args:
        a, b = p.run('stock'), p.run('tool')
        if a != b: out.append(f'      {note}: program\n        stock {str(a)[:700]}\n        tool  {str(b)[:700]}')
    return out
def check(name):
    if name in HAZARDS: top = W/name.replace(' ', '-'); top.mkdir(); bad = HAZARDS[name](top); l = [x for f in top.rglob('log') for x in f.read_text().split('\n')]; return name, max(1, len(bad)), bad, f'{sum(x.startswith("hit") for x in l)} hits, {sum(x.startswith("miss") for x in l)} misses, {sum("cache with" in x for x in l)} with a cache'
    files, steps, o = CASES[name]; top = W/name.replace(' ', '-'); a = Place(top, 'one'); b = Place(top, 'the-second-work-tree'); bad = []; n = 0
    # Each version in the first worktree, then all of them in the second one, then in the first one from nothing.
    for r, p in enumerate((a, b, a)):
        for i, s in enumerate(({},) + steps):
            now = {f: t for f, t in {**files, **{k: v for k, v in s.items() if k not in ('env', 'args')}}.items() if t is not None}; p.put(now)
            if r == 2: [shutil.rmtree(p.target(w), ignore_errors=True) for w in ('stock', 'tool')]
            bad += compare(p, s.get('args', ('build',)), s.get('env', {}), f'round {r} step {i}'); n += 1; p.wait()
    l = a.log.read_text().split('\n'); bad += [] if any(x.startswith('hit') for x in l) else ['      nothing was reused, so this tests nothing']; return name, n, bad, f'{sum(x.startswith("hit") for x in l)} hits, {sum(x.startswith("miss") for x in l)} misses, {sum("cache with" in x for x in l)} with a cache'
def fuzz(seed, steps):
    R = random.Random(seed); top = W/f'random-{seed}'; places = [Place(top, n) for n in ('one', 'the-second-work-tree')]; bad = []; how = {}; end = time.time() + 100
    deps = {'k': [], 'k2': [], 'l1': ['k'], 'l2': ['k', 'k2'], 'top': ['l1', 'l2'], 'a': ['l1'], 'b': ['l2', 'k'], 'c': ['top']}; bins = 'abc'; st = {c: dict(v=0, priv=0, pad=0, gen=0, warn=0, iface=0) for c in deps}; hist = [{c: dict(s) for c, s in st.items()}]
    def source(c):
        s = st[c]; calls = ''.join(f', {d}::f(), {d}::g({s["gen"]}u8)' for d in deps[c]); body = '    let _p = 0;\n' * s['pad'] + ('    let unused = 1;\n' if s['warn'] else '') + f'    format!("{c}{s["v"]}:{{}}[{" ".join("{}/{}" for _ in deps[c])}]", p(){calls})\n'
        return f'{"// moved" if s["iface"] % 2 else ""}\nfn p() -> u32 {{ {s["priv"]} }}\n' + (f'fn f() -> String {{\n{body}}}\nfn main() {{ println!("{{}}", f()); }}\n' if c in bins else f'pub fn f() -> String {{\n{body}}}\npub fn g<T: Into<u32>>(x: T) -> u32 {{ x.into() + p() * 10 + {s["gen"]} }}\npub struct I{s["iface"]};\n')
    def value(c): s = st[c]; return f'{c}{s["v"]}:{s["priv"]}[' + ' '.join(f'{value(d)}/{s["gen"] + st[d]["priv"] * 10 + st[d]["gen"]}' for d in deps[c]) + ']'
    base = {'Cargo.toml': '[workspace]\nresolver = "3"\nmembers = [' + ', '.join(f'"{c}"' for c in deps) + ']\n'} | {f'{c}/Cargo.toml': package(c, '[dependencies]\n' + ''.join(f'{d} = {{ path = "../{d}" }}\n' for d in ds)) for c, ds in deps.items()}
    for i in range(steps):
        if time.time() > end: break
        p = R.choice(places); r = R.random()
        if r < 0.2: st.update({c: dict(s) for c, s in R.choice(hist).items()})
        else:
            for c in R.sample(list(deps), R.choice([0, 1, 1, 2, 3])): k = R.choice(['v', 'v', 'priv', 'priv', 'pad', 'gen', 'warn', 'iface']); st[c][k] = R.randrange(2 if k == 'warn' else 4)
        hist.append({c: dict(s) for c, s in st.items()}); p.put({**base, **{f'{c}/src/{"main" if c in bins else "lib"}.rs': source(c) for c in deps}}); what = []
        if R.random() < 0.3: shutil.rmtree(p.target('tool'), ignore_errors=True); what.append('clean')
        elif R.random() < 0.15: shutil.rmtree(p.target('tool')/'debug/incremental', ignore_errors=True); what.append('no incremental')
        if R.random() < 0.15: p.cargo('plain'); what.append('plain rustc first') if R.random() < 0.5 else (st[R.choice(list(deps))].update(v=R.randrange(9)), p.put({**base, **{f'{c}/src/{"main" if c in bins else "lib"}.rs': source(c) for c in deps}}), what.append('plain rustc, then an edit'))
        if R.random() < 0.15: q = subprocess.Popen(['cargo', 'build', '--offline', '-q'], cwd=p.d, env=p.env('tool', {}), start_new_session=True, stderr=subprocess.DEVNULL); places[0].killed = places[1].killed = True; time.sleep(R.random() * 0.4); os.killpg(q.pid, R.choice([signal.SIGINT, signal.SIGKILL])); q.wait(); what.append('interrupted')
        if R.random() < 0.3: args = ('build', '-p', R.choice(list(deps)))
        else: args = ('build',)
        code, messages, _ = p.cargo('tool', args); shutil.rmtree(p.target('stock'), ignore_errors=True) if i % 8 == 0 else None
        want = {c: value(c) for c in bins if args == ('build',) or c == args[2]}; got = {c: subprocess.run([p.target('tool')/'debug'/c], capture_output=True, text=True).stdout.strip() for c in want} if code == 0 else {}; other = str(next(q.d.parent for q in places if q is not p)).encode(); foreign = [c for c in got if other in (p.target('tool')/'debug'/c).read_bytes()]
        warns = lambda m: sorted(set(re.findall(r'--> (\S+?):\d+', '\n'.join(m)))); expect = sorted({f'{c}/src/{"main" if c in bins else "lib"}.rs' for c in deps if st[c]['warn']}) if args == ('build',) else None
        if code or foreign or want != got or expect is not None and warns(messages) != expect: bad.append(f'      step {i} in {p.d.parent.name} {what} {args}: exit {code} {foreign}\n        want {want} {expect}\n        got  {got} {warns(messages)} {str(messages)[:500] if code else ""}')
    for p in places: p.wait()
    l = places[0].log.read_text().split('\n'); return f'random {seed}', i + 1, bad, f'{sum(x.startswith("hit") for x in l)} hits, {sum(x.startswith("miss") for x in l)} misses, {sum("cache with" in x for x in l)} with a cache, {sum("not kept" in x or "could not" in x for x in l)} not kept'
T = time.time(); signal.signal(signal.SIGHUP, signal.SIG_IGN) # the kernel sends it to a stopped process whose parent ends
try:
    a = sys.argv[1:]; jobs = [lambda s=s: fuzz(int(a[1]) + s, int(a[2])) for s in range(4)] if a[:1] == ['random'] else [lambda n=n: check(n) for n in [*HAZARDS, *CASES] if not a or n in a]; wrong = total = 0
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for name, n, bad, info in pool.map(lambda j: j(), jobs): print(f'{name:28} {"ok   " if not bad else "WRONG"} {n} builds, {info}'); [print(b) for b in bad[:int(os.environ.get('SHOW', '1'))]]; wrong += len(bad); total += n
    print(f'{total - wrong} of {total} the same, {time.time() - T:.0f} s'); sys.exit(wrong > 0)
finally: shutil.rmtree(W, ignore_errors=True)
