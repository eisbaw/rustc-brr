#!/usr/bin/env python3
"""Histories of builds that edits.py does not have: holes.py RUSTC CARGO CUTOFF   (env: FLAGS, CARGO_ARGS, TESTDIR as in edits.py)
A build that fails between two edits, files that change their order, and a first build where dependents start from early metadata.
After every step that builds, the program and Cargo's messages have to be those of a build from nothing with the same compiler.
Without a history in which the wrapper leaves out a library, the test fails: then nothing was tested."""
import os, pathlib, re, shutil, subprocess, sys, tempfile
RUSTC, CARGO, CUTOFF = (os.path.abspath(p) for p in sys.argv[1:4]); EXTRA = os.environ.get('CARGO_ARGS', '').split()
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO_PROFILE', 'CARGO_INCREMENTAL'))}  # these would override what is tested
FILLER = 'pub mod filler { ' + ' '.join(f'pub fn f{i}(x: u64) -> String {{ let v: Vec<u64> = (0..x).map(|y| y * {i}).collect(); format!("{{v:?}}") }}' for i in range(600)) + ' }\n'  # so that dependents start before a is done
def crate(name, deps='', **files):
    return {f'{name}/Cargo.toml': f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\n' + ''.join(f'{d} = {{ path = "../{d}" }}\n' for d in deps), **{f'{name}/src/{f}.rs': t for f, t in files.items()}}
HOOK = 'std::panic::set_hook(Box::new(|i| { println!("{}", i.location().unwrap()); println!("{}", std::backtrace::Backtrace::force_capture()) })); let _ = std::panic::catch_unwind(|| '
MAC = '\n\n\n#[macro_export] #[collapse_debuginfo(no)] macro_rules! check { ($e:expr) => { if !$e {\n panic!("{}", stringify!($e)) } } }\n'
order = {**crate('a', lib='pub mod mac; pub mod plain; pub fn last<T>(_: T) {}\n' + FILLER, plain='pub fn p() {}\n', mac=MAC),
         **crate('b', 'a', lib='pub fn w<T>(_: T) { a::check!(1 > 2); }\n'), **crate('app', 'ab', main='mod other;\nfn main() { ' + HOOK + 'b::w(1u8)); a::plain::p(); other::o() }\n', other='pub fn o() {}\n')}
HISTORIES = {
 'drop glue behind a failed build': ({**crate('a', lib='pub struct P;\n'), **crate('b', 'a', lib='pub fn g<T>(_: T) { let _p = a::P; }\n'), **crate('app', 'b', main='fn main() { b::g(1u8) }\n')},
   [('a/src/lib.rs', 'struct P;', 'struct Q; impl Drop for Q { fn drop(&mut self) { println!("drop") } }'), ('a/src/lib.rs', 'Q', 'P')]),
 'generic body behind a failed build': ({**crate('a', lib='#[inline] pub fn i() -> u32 { 1 }\npub fn n<T>(_: T) -> u32 { 1 }\n'), **crate('b', 'a', lib='pub fn g<T>(t: T) -> u32 { a::i() + a::n(t) }\n'), **crate('app', 'b', main='fn main() { println!("{}", b::g(1u8)) }\n')},
   [('a/src/lib.rs', '{ 1 }', '{ 2 }'), ('a/src/lib.rs', 'fn n<T>(_: T)', 'fn m<T>(_: T)'), ('a/src/lib.rs', '{ 2 }', '{ 5 }'), ('a/src/lib.rs', 'fn m<T>(_: T)', 'fn n<T>(_: T)')]),
 'code that moves by 256 bytes in its line': ({**crate('a', lib='/*x*/ #[inline(never)] pub fn f(v: Option<u8>) -> u8 { v.unwrap() }\n'), **crate('b', 'a', lib='pub fn g() { a::f(None); }\n'), **crate('app', 'b', main='fn main() { ' + HOOK + 'b::g()); }\n')},
   [('a/src/lib.rs', '/*x', '/*x' + 'y' * 256), ('a/src/lib.rs', 'y' * 256, '')]),  # wrong in Rust 1.100.0
 'files change their order': (order, [('a/src/plain.rs', 'pub fn p() {}', 'pub fn p() {}\npub fn q<T>(_: T) {}'), ('app/src/other.rs', 'pub fn o() {}', 'pub fn o() { b::w(2u16); }'), ('app/src/main.rs', '1u8', '1u32')]),
 'first build, files in another order': ({**order, 'a/src/plain.rs': 'pub fn p() {}\npub fn q<T>(_: T) {}\n'}, [('app/src/main.rs', '1u8', '1u32')]),
 'names from a macro of another crate': ({**order, 'a/src/plain.rs': 'pub fn p() {}\npub fn q<T>(_: T) {}\n', 'a/src/mac.rs': MAC + '#[macro_export] macro_rules! item { () => {\n pub struct FromMacro;\n pub mod made { pub fn f() -> u8 { 1 } } } }\n',
    'b/src/lib.rs': 'a::item!();\npub fn w<T>(_: T) { made::f(); }\n', 'app/src/other.rs': 'pub fn o() { let _ = b::FromMacro; b::made::f(); }\n'},
   [('app/src/other.rs', 'pub fn o() {', 'pub fn o() { let _x = 1;'), ('b/src/lib.rs', 'made::f();', 'made::f(); made::f();'), ('a/src/plain.rs', 'pub fn q<T>(_: T) {}', ''), ('app/src/main.rs', '1u8', '1u32')]),
 'after a failed build, early metadata is new and the full one could be old': ({
    **crate('a', lib='macro_rules! nop { () => {} }\n//p!();\nmacro_rules! make { () => {\n #[macro_export] #[collapse_debuginfo(no)] macro_rules! exported { ($e:expr) => { if !$e {\n panic!("made") } } } } }\nmake!();\n'
      'pub fn text() -> &\'static str { "x" }\n' + ''.join(f'pub trait T{i} {{ fn a(&self) -> impl Copy; fn b(&self) -> impl Clone + use<\'_, Self> {{ {i}u8 }} }} impl T{i} for u8 {{ fn a(&self) -> impl Copy {{ {i}u16 }} }}\n' for i in range(60)) + FILLER),
    **crate('b', 'a', lib='pub fn w<T>(_: T) { ' + ''.join(f'{{ use a::T{i}; let x = 1u8; x.a(); let _ = x.b(); }} ' for i in range(60)) + 'a::exported!(1 > 2); }\n'), **crate('app', 'ab', main='fn main() { println!("{}", a::text()); ' + HOOK + 'b::w(1u8)); }\n')},
   [('a/src/lib.rs', '"x" }', '"x" + }'), [('a/src/lib.rs', '"x" + }', '"x" }'), ('a/src/lib.rs', '//p!', 'nop!'), ('b/src/lib.rs', 'pub fn w', '\npub fn w')], ('app/src/main.rs', '1u8', '1u32'),
    ('a/src/lib.rs', '"x" }', '"x" + }'), [('a/src/lib.rs', '"x" + }', '"x" }'), ('a/src/lib.rs', 'nop!', '//p!'), ('b/src/lib.rs', 'pub fn w', '\npub fn w')], ('app/src/main.rs', '1u32', '1u8')]),
 'expansions change their order': ({**crate('a', lib='pub mod mac; pub mod gen_ { pub fn z() {} }\n' + FILLER, mac='#[collapse_debuginfo(yes)] macro_rules! inner {\n () => { panic!("inner") } }\n#[collapse_debuginfo(no)] macro_rules! other {\n () => { $crate::mac::fail() } }\n#[inline] pub fn fail() { panic!("other") }\n#[inline] pub fn both(x: u8) { if x > 7 {\n other!() } else {\n inner!() } }\n#[macro_export] macro_rules! outer { ($n:ident) => { pub fn $n<T>(_: T) { $crate::mac::go() } } }\n#[track_caller] #[inline] pub fn go() { inner!() }\nouter!(made);\n'),
    **crate('b', 'a', lib='a::outer!(mine);\npub fn w<T>(t: T) { let n = std::mem::size_of_val(&t) as u8; if n < 99 { a::mac::both(n * 2) } a::mac::made(1u8); mine(t) }\n'), **crate('app', 'b', main='fn main() { ' + HOOK + 'b::w(1u8)); }\n')},
   [('a/src/lib.rs', 'pub fn z() {}', 'macro_rules! new { () => { pub fn y<T>(_: T) { println!("{}", 1) } } } new!(); pub fn z() {}'), ('app/src/main.rs', '1u8', '1u32'), ('app/src/main.rs', '1u32', '1u16')]),
}
# Procedural macros: b is a crate of macros, a is what they call. For -Zcache-macros-of=b (and to show what -Zcache-proc-macros gets wrong).
MACROS = {'b/Cargo.toml': '[package]\nname = "b"\nversion = "0.1.0"\nedition = "2024"\n[lib]\nproc-macro = true\n[dependencies]\na = { path = "../a" }\n'}
HEAD = '#![feature(proc_macro_tracked_env, proc_macro_tracked_path, proc_macro_diagnostic, proc_macro_span)]\nextern crate proc_macro; use proc_macro::*;\n'
KINDS3 = HEAD + ('fn first(i: &TokenStream) -> Span { i.clone().into_iter().next().unwrap().span() }\nfn say(i: TokenStream) -> String { WHAT }\n'
  'fn out(name: &str, i: &TokenStream, text: String) -> TokenStream { format!("fn {name}() -> &\'static str {{ let _s = line!(); {text:?} }}").parse::<TokenStream>().unwrap().into_iter().map(|mut t| { t.set_span(Span::mixed_site().located_at(first(i)).resolved_at(Span::call_site())); t }).collect() }\n'
  '#[proc_macro_derive(D)] pub fn d(i: TokenStream) -> TokenStream { out("derived", &i.clone(), say(i)) }\n#[proc_macro] pub fn m(i: TokenStream) -> TokenStream { out("made", &i.clone(), say(i)) }\n'
  '#[proc_macro_attribute] pub fn t(args: TokenStream, i: TokenStream) -> TokenStream { let mut o = out("attributed", &i, say(args)); o.extend(i); o }\n')
def user(before='', body='1'): return before + '\n#[derive(b::D)] #[allow(dead_code)] struct S { x: u8, /* c */ y: u8 }\nb::m!(one /* c */ two);\n#[b::t(three /* c */ four)] fn f() -> u32 { let unused = ' + body + '; ' + body + ' }\nfn main() { println!("{} {} {} {}", derived(), made(), attributed(), f()); }\n'
def macros(what, helper='pub fn text() -> &\'static str { "one" }\n', main=user(), **files): return {**crate('a', lib=helper), 'b/src/lib.rs': KINDS3.replace('WHAT', what), **MACROS, **crate('app', 'b', main=main), **files}
BODY = ('app/src/main.rs', 'let unused = 1; 1', 'let unused = 2; 2'); BACK = ('app/src/main.rs', 'let unused = 2; 2', 'let unused = 1; 1'); SHIFT = ('app/src/main.rs', '\n#[derive', '\n\n#[derive')
JOIN = 'let v: Vec<_> = i.into_iter().map(|t| t.span()).collect(); '
HISTORIES |= {
 'macros and edits next to them': (macros('i.to_string()'), [BODY, SHIFT, ('app/src/main.rs', 'one /*', 'uno /*'), ('app/src/main.rs', 'three /*', 'tre /*'), ('app/src/main.rs', 'x: u8', 'z: u8'), BACK]),
 'a function that macros call changes': (macros('format!("{} {}", a::text(), i.to_string().len())'), [BODY, ('a/src/lib.rs', '"one"', '"two"'), BACK, ('b/src/lib.rs', 'len()', 'len() + 1')]),
 'macros that name the file they read': ({k: v.replace('{text:?} }}")', '{{ const _: &str = include_str!(\\"../data.txt\\"); }} {text:?} }}")') for k, v in macros('let p = format!("{}/data.txt", std::env::var("CARGO_MANIFEST_DIR").unwrap()); let _ = i; std::fs::read_to_string(p).unwrap()', **{'app/data.txt': 'red'}).items()},
   [BODY, ('app/data.txt', 'red', 'blue'), BACK, ('app/data.txt', 'blue', 'green')]),
 'macros that track a file': (macros('let p = format!("{}/data.txt", std::env::var("CARGO_MANIFEST_DIR").unwrap()); let _ = i; tracked::path(&p); std::fs::read_to_string(p).unwrap()', **{'app/data.txt': 'red'}), [BODY, ('app/data.txt', 'red', 'blue'), BACK, ('app/data.txt', 'blue', 'green')]),
 'macros that track a variable': (macros('let _ = i; tracked::env_var("COLOR").unwrap()', **{'.cargo/config.toml': '[env]\nCOLOR = "red"\n'}), [BODY, ('.cargo/config.toml', 'red', 'blue'), BACK, ('.cargo/config.toml', 'blue', 'green')]),
 'macros that read the version of the package': (macros('let _ = i; std::env::var("CARGO_PKG_VERSION").unwrap()'), [BODY, ('app/Cargo.toml', '0.1.0', '0.1.1'), BACK]),
 'macros that see comments': (macros(JOIN + 'v[0].join(*v.last().unwrap()).unwrap().source_text().unwrap()'), [('app/src/main.rs', '/* c */', '/* d */'), BODY]),
 'macros that see positions': (macros('format!("{:?}", i.into_iter().next().unwrap().span())', main=user('// x')), [('app/src/main.rs', '// x', '// xyz'), BODY]),
 'macros that see lines and columns': (macros('let s = i.into_iter().next().unwrap().span(); format!("{}:{}", s.line(), s.column())', main=user('// x')), [('app/src/main.rs', '// x', '// xyz'), BODY, SHIFT, ('app/src/main.rs', 'b::m!(', 'b::m!(  ')]),
 'macros that warn': (macros('let s = i.clone().into_iter().next().unwrap().span(); Diagnostic::spanned(s, Level::Warning, "from the macro").emit(); i.to_string()'), [BODY, SHIFT, BACK]),
 'macros that panic': (macros('if i.to_string().contains("bad") { panic!("bad input") } i.to_string()'), [('app/src/main.rs', 'one /*', 'bad /*'), BODY, ('app/src/main.rs', 'bad /*', 'one /*'), ('app/src/main.rs', 'x: u8', 'bad: u8'), ('app/src/main.rs', 'bad: u8', 'x: u8')]),
 'macros in what another macro makes': (macros('i.to_string()', main='macro_rules! each { ($($n:ident)*) => { $(mod $n { #[b::t($n)] pub fn f(x: u32) -> u32 { let y = x; y + 1 } pub fn g() -> &\'static str { attributed() } })* } }\neach!(p q r);\nfn main() { println!("{} {} {} {}", p::g(), q::g(), r::g(), p::f(1)); }\n'),
   [('app/src/main.rs', 'y + 1', 'y + 2'), ('app/src/main.rs', 'p q r', 'q p r'), ('app/src/main.rs', 'y + 2', 'y + 1')]),
 'macros with letters outside of ASCII': (macros('let _: TokenStream = "fn \u00e4\u0430() {}".parse().unwrap(); i.to_string()', main='#![warn(uncommon_codepoints, mixed_script_confusables)]\n' + user()), [BODY, BACK]),
}
# Each of these went wrong once.
PLAIN = HEAD + """#[proc_macro] pub fn same(i: TokenStream) -> TokenStream { i.into_iter().collect() }
#[proc_macro] pub fn column(i: TokenStream) -> TokenStream { let s = i.into_iter().next().unwrap().span(); format!("({}, {})", s.column(), s.end().column()).parse().unwrap() }
#[proc_macro] pub fn site(_: TokenStream) -> TokenStream { let s = Span::call_site(); format!("({}, {})", s.line(), s.column()).parse().unwrap() }
#[proc_macro] pub fn tell(_: TokenStream) -> TokenStream { format!("{{ const _: Option<&str> = option_env!(\\"COLOR\\"); {:?} }}", std::env::var("COLOR").unwrap()).parse().unwrap() }
#[proc_macro] pub fn text(i: TokenStream) -> TokenStream { let _ = i; "#[allow(dead_code)] pub fn k() {} pub fn r#gen() {}".parse().unwrap() }
fn named(name: &str, i: TokenStream) -> TokenStream { let s = i.into_iter().next().unwrap().span(); let mut o: TokenStream = "#[allow(dead_code, non_snake_case, non_upper_case_globals)] pub".parse().unwrap(); o.extend([TokenTree::Ident(Ident::new("fn", Span::call_site())), TokenTree::Ident(Ident::new(name, s))]); o.extend("() {}".parse::<TokenStream>().unwrap()); o }
#[proc_macro] pub fn ligature(i: TokenStream) -> TokenStream { named("make_\ufb01", i) }
#[proc_macro] pub fn latin(i: TokenStream) -> TokenStream { named("s", i) }
"""
def plain(main, **files): return {**crate('a', lib=''), 'b/src/lib.rs': PLAIN, **MACROS, **crate('app', 'b', main=main), **files}
APP = 'app/src/main.rs'; ONE, TWO = (APP, '= 1', '= 2'), (APP, '= 2', '= 1')
HISTORIES |= {
 'macros in a line that grows by 256 bytes': (plain('/*x*/ b::same!{ pub fn f() -> u32 { let unused = 1; column!() } }\nfn main() { /*x*/ println!("{} {:?} {:?}", f(), b::column!(x), b::site!()) }\n'),
   [(APP, '/*x', '/*x' + '\u00e9' * 128), (APP, '\u00e9' * 128, 'y' * 256), (APP, 'y' * 256, 'y' * 512), (APP, 'y' * 512, '')]),
 'macros that see columns behind letters outside of ASCII': (plain('fn main() { /* ab */ println!("{:?} {:?} {:?}", b::column!((/* ab */)), b::column!(x), b::site!()) }\n'), [(APP, 'ab', '\u00e9'), (APP, '\u00e9', 'ab')]),
 'macros that make names': (plain('#![warn(uncommon_codepoints, confusable_idents, keyword_idents_2024)]\nb::ligature!(x); b::latin!(x); b::text!();\nfn main() { let \u0455 = 1; let \u043a = 1; println!("{} {}", \u0455, \u043a) }\n'), [ONE, TWO]),
 'macros that name the variable they read': (plain('fn main() { let x = 1; println!("{x} {}", b::tell!()) }\n', **{'.cargo/config.toml': '[env]\nCOLOR = "red"\n'}), [ONE, ('.cargo/config.toml', 'red', 'blue'), TWO, ('.cargo/config.toml', 'blue', 'green')]),
}
for name in ['files change their order', 'expansions change their order', 'generic body behind a failed build']:
    files, steps = HISTORIES[name]; HISTORIES[name + ', optimized'] = ({**files, 'Cargo.toml': '[profile.dev]\nopt-level = 1\n'}, steps)
def build(w, target, incremental, ours=True):
    env = {**ENV, 'CUTOFF_LOG': str(target.parent/'log'), 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'CARGO_TARGET_DIR': str(target), 'RUSTFLAGS': f'-Zinterface-hash {os.environ.get("FLAGS", "")}', 'CARGO_INCREMENTAL': incremental, 'CARGO_TERM_COLOR': 'never', **({'RUSTC_WRAPPER': CUTOFF} if ours else {})}
    r = subprocess.run([CARGO, 'build', '--offline', '-q', *(EXTRA if ours else [])], cwd=w, env=env, capture_output=True, text=True)
    if r.returncode: return ('failed', sorted(set(re.findall(r'^(?:error|thread|query).*', r.stderr, re.M))))
    run = subprocess.run([str(target / 'debug/app')], cwd=w, capture_output=True, text=True); return (run.returncode, run.stdout, run.stderr, sorted(r.stderr.split('\n\n')))
bad = count = left = compiled = 0; times = int(os.environ.get('TIMES', 3))
for incremental in '10':
    for name, (files, steps) in HISTORIES.items():
        if os.environ.get('ONLY', '') not in name: continue
        for time in range(times):  # some depend on which crate is first
            with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
                d = pathlib.Path(d); w = d / 'w'
                for f, t in {**files, 'Cargo.toml': '[workspace]\nmembers = ["a", "b", "app"]\nresolver = "3"\n' + files.get('Cargo.toml', '')}.items(): (w / f).parent.mkdir(parents=True, exist_ok=True); (w / f).write_text(t)
                for n, step in enumerate([None, *steps]):
                    for f, old, new in step if isinstance(step, list) else [step] if step else []: p = w / f; t = p.read_text(); assert old in t, step; p.write_text(t.replace(old, new))
                    got = build(w, d / 't', incremental); clean = build(w, d / 'clean', incremental, False); shutil.rmtree(d / 'clean'); count += 1
                    assert n or clean[0] != 'failed', (name, 'does not compile, so it tests nothing', clean)
                    if got != clean:
                        bad += 1; print(f'WRONG {name}, incremental={incremental}, round {time}, step {n}'); a, b = ([str(x) for x in r] for r in (got, clean))
                        for x, y in zip(a, b):
                            if x != y: print('  got:  ', *[l[:150] for l in x.split('\n') if l not in y.split('\n')][:4], sep='\n    '); print('  clean:', *[l[:150] for l in y.split('\n') if l not in x.split('\n')][:4], sep='\n    ')
                        break
                log = (d / 'log').read_text().split('\n'); same = sum(l.startswith('same') for l in log); left += same; compiled += sum(l.startswith('compiled') for l in log)
                if '-v' in sys.argv: print(f'{name}, incremental={incremental}, round {time}: {same} left out')
assert compiled, 'no history was run, or the wrapper was not used'
if not left: bad += 1; print('no library was left out, so this tests nothing')
print(f'{count} builds, {bad} wrong; {compiled} libraries compiled, {left} left out'); sys.exit(bad > 0)
