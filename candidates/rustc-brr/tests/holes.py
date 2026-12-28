#!/usr/bin/env python3
"""Histories of builds that edits.py does not have: holes.py RUSTC CARGO WRAPPER   (env: FLAGS, CARGO_ARGS, TESTDIR as in edits.py)
A build that fails between two edits, files that change their order, and a first build where dependents start from early metadata.
After every step that builds, the program and Cargo's messages have to be those of a build from nothing with the same compiler.
Without a history in which the wrapper leaves out a library, and one in which it only links the program, the test fails: then nothing was tested."""
import os, pathlib, re, shutil, subprocess, sys, tempfile
RUSTC, CARGO, WRAPPER = (os.path.abspath(p) for p in sys.argv[1:4]); EXTRA = os.environ.get('CARGO_ARGS', '').split()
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
# Procedural macros: b is a crate of macros, a is what they call. For -Zmacros-ahead (and to show what -Zcache-proc-macros gets wrong).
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
# Programs that are linked again without rustc: after a change that matters to the linker, they have to be compiled.
A = 'a/src/lib.rs'; TEXT = '#[inline(never)] pub fn text() -> String { String::from("one") }\npub mod other;\n'; OTHER = 'pub fn unused() {}\n'
def linked(a=TEXT, b='pub fn g() -> String { a::text() }\n', main='fn main() { let x = 1; println!("{x} {}", b::g()) }\n', deps='b', other=OTHER): return {**crate('a', lib=a, other=other), **crate('b', 'a', lib=b), **crate('app', deps, main=main)}
FIRST, SECOND, THIRD = (A, '"one"', '"two"'), (A, '"two"', '"three\\n"'), (A, '"three\\n"', '"one"')
RUNS = '#[used] #[unsafe(link_section = ".init_array")] static S: extern "C" fn() = { extern "C" fn f() { println!("before main") } f };\n'
COUNT = 'pub struct C; pub static N: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);\nunsafe impl std::alloc::GlobalAlloc for C { unsafe fn alloc(&self, l: std::alloc::Layout) -> *mut u8 { N.store(true, std::sync::atomic::Ordering::Relaxed); unsafe { std::alloc::System.alloc(l) } }\n unsafe fn dealloc(&self, p: *mut u8, l: std::alloc::Layout) { unsafe { std::alloc::System.dealloc(p, l) } } }\n'
EARLY = '#[unsafe(no_mangle)] pub extern "C" fn early() -> i32 { 1 }\n'
C_LIBRARY = '''use std::{env, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=x.c"); let out = env::var("OUT_DIR").unwrap(); let run = |p: &str, a: &[&str]| assert!(Command::new(p).args(a).status().unwrap().success());
    run("cc", &["-fPIC", "-c", "x.c", "-o", &format!("{out}/x.o")]); run("ar", &["crs", &format!("{out}/libx.a"), &format!("{out}/x.o")]); println!("cargo:rustc-link-search=native={out}\\ncargo:rustc-link-lib=static=x");
}
'''
HISTORIES |= {
 'link: other code in a library': (linked(), [FIRST, SECOND, (APP, 'x = 1', 'x = 2'), THIRD, FIRST]),
 'link: a warning in the program': (linked(main='fn main() { let y = 1; println!("{}", b::g()) }\n'), [FIRST, SECOND]),
 'link: lines that move in a library': (linked(a='// x\n' + TEXT.replace('String::from("one")', 'panic!("one")'), main='fn main() { ' + HOOK + 'b::g()); }\n'), [(A, '// x', '// x\n\n'), FIRST, (A, '// x\n\n', '')]),
 'link: a static that runs code before main': (linked(), [('a/src/other.rs', OTHER, OTHER + RUNS), ('a/src/other.rs', 'before main', 'early'), FIRST, ('a/src/other.rs', RUNS.replace('before main', 'early'), ''), SECOND]),
 'link: a library that is used for the first time': (linked(b='pub fn g() -> String { String::new() }\n', other=OTHER + RUNS), [('b/src/lib.rs', 'String::new()', 'a::text()'), FIRST, ('b/src/lib.rs', 'a::text()', 'String::new()')]),
 'link: main is in a library': (linked(b='pub fn main() { println!("{}", a::text()) }\npub fn also() { println!("also") }\n', main='#![feature(imported_main)]\nuse b::main;\n'), [FIRST, ('b/src/lib.rs', '"{}"', '"<{}>"'), SECOND, (APP, 'b::main', 'b::also as main'), ('b/src/lib.rs', '"also"', '"more"')]),
 'link: the linker fails': (linked(a='#[allow(dead_code)] unsafe extern "C" { fn nowhere() -> String; }\n' + TEXT), [FIRST, (A, 'String::from("two")', 'unsafe { nowhere() }'), (A, 'unsafe { nowhere() }', 'String::from("two")'), SECOND]),  # only a body changes, so the program is not compiled before the linker fails
 'link: a library of the system': (linked(), [FIRST, (A, 'String::from("two")', '{ #[link(name = "m")] unsafe extern "C" { fn cbrt(x: f64) -> f64; } unsafe { cbrt(27.0) }.to_string() }'), (A, '27.0', '8.0')]),
 'link: another allocator': (linked(a=COUNT + TEXT, main='fn main() { println!("{} {}", b::g(), a::N.load(std::sync::atomic::Ordering::Relaxed)) }\n', deps='ab'), [FIRST, (A, 'pub struct C;', 'pub struct C; #[global_allocator] static G: C = C;'), SECOND, (A, '#[global_allocator] static G: C = C;', '')]),
 'link: a shared instance goes away': (linked(a=TEXT + 'pub fn n<T>(_: T) -> usize { size_of::<T>() }\n', b='pub fn g() -> usize { a::n(1u8) }\n', main='fn main() { println!("{} {} {}", b::g(), a::n(2u8), a::text()) }\n', deps='ab'), [('b/src/lib.rs', 'a::n(1u8)', '3'), ('b/src/lib.rs', '3', 'a::n(4u8) + 1'), FIRST]),
 # A function that the program only knows by its name in C: first another value, then another crate has it.
 'link: a function for C': (linked(main='unsafe extern "C" { safe fn early() -> i32; }\nfn main() { println!("{} {}", early(), b::g()) }\n', other=OTHER + EARLY), [('a/src/other.rs', '{ 1 }', '{ 2 }'), FIRST, [('a/src/other.rs', EARLY.replace('1', '2'), ''), ('b/src/lib.rs', 'pub fn g', EARLY.replace('1', '3') + 'pub fn g')], SECOND, ('b/src/lib.rs', '{ 3 }', '{ 4 }')]),
 # A C library that a build script makes, and an argument for the linker from the one of the program.
 'link: build scripts': ({**linked(a='unsafe extern "C" { safe fn number() -> i32; }\n' + TEXT.replace('String::from("one")', 'number().to_string() + "one"'), main='unsafe extern "C" { safe fn other_name() -> i32; }\nfn main() { println!("{} {}", other_name(), b::g()) }\n'),
    'a/build.rs': C_LIBRARY, 'a/x.c': 'int number(void) { return 1; }\n', 'app/build.rs': 'fn main() { println!("cargo:rerun-if-changed=build.rs\\ncargo:rustc-link-arg-bins=-Wl,--defsym=other_name=number"); }\n'},
   [FIRST, ('a/x.c', 'return 1', 'return 2'), SECOND, ('a/x.c', 'int number(void) { return 2; }', 'int number(void) { return 3; } int two(void) { return 5; }'), ('app/build.rs', 'name=number', 'name=two'), THIRD]),
}
UNIT = '#[test] fn works() { println!("in a test: {}", b::g()); assert_eq!(b::g().to_string().len(), 3) }\n'
for name in ['link: other code in a library', 'link: a static that runs code before main', 'link: a library that is used for the first time', 'link: the linker fails']:
    files, steps = HISTORIES[name]; HISTORIES[name + ', tests'] = ({**files, APP: files[APP] + UNIT, 'app/tests/outer.rs': UNIT, 'b/src/lib.rs': files['b/src/lib.rs'] + UNIT.replace('b::g', 'crate::g')}, steps)
for name in ['files change their order', 'expansions change their order', 'generic body behind a failed build']:
    files, steps = HISTORIES[name]; HISTORIES[name + ', optimized'] = ({**files, 'Cargo.toml': '[profile.dev]\nopt-level = 1\n'}, steps)
KINDS_OF_TESTS = ['--lib', '--bins', '--tests']  # not those in the documentation, which need rustdoc. With --keep-going, not only the first error comes
def remove(folder):
    """Bald still writes its cache when the build is over, so a folder may get new files while it is removed."""
    while folder.exists(): shutil.rmtree(folder, ignore_errors=True)
def right_linker(program):
    """With -fuse-ld=mold in FLAGS, was it used? mold leaves its name in the program, Bald (under the name of mold) a folder beside it."""
    assert 'fuse-ld=mold' not in os.environ.get('FLAGS', '') or b'mold ' in program.read_bytes() or any(program.parents[1].rglob('*.bald-cache.d')), f'{program} comes from another linker'
def build(w, target, incremental, ours=True, tests=False):
    env = {**ENV, 'BRR_LOG': str(target.parent/'log'), 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'CARGO_TARGET_DIR': str(target), 'RUSTFLAGS': f'-Zinterface-hash {os.environ.get("FLAGS", "")}', 'CARGO_INCREMENTAL': incremental, 'CARGO_TERM_COLOR': 'never', **({'RUSTC_WRAPPER': WRAPPER} if ours else {})}
    r = subprocess.run([CARGO, 'build', *([*KINDS_OF_TESTS, '--keep-going'] if tests else []), '--offline', '-q', *(EXTRA if ours else [])], cwd=w, env=env, capture_output=True, text=True)
    if tests and not r.returncode:  # they run one after the other, with a time in the last line of each
        r = subprocess.run([CARGO, 'test', '--no-fail-fast', *KINDS_OF_TESTS, '--offline', '-q', *(EXTRA if ours else []), '--', '--test-threads=1', '--nocapture'], cwd=w, env=env, capture_output=True, text=True)
        return (r.returncode, re.sub(r'finished in .*', '', r.stdout), sorted(re.sub(r'[0-9a-f]{16}|(?<= \()\d+(?=\) panicked)', '', r.stderr.replace(str(target), '')).split('\n\n')))
    if r.returncode: return ('failed', sorted(l for l in set(re.findall(r'^(?:error|thread|query).*', r.stderr, re.M)) if '(test "outer")' not in l))  # with -Zheadstart, and also without the wrapper, Cargo only sometimes starts it if the program cannot be linked
    right_linker(target / 'debug/app'); run = subprocess.run([str(target / 'debug/app')], cwd=w, capture_output=True, text=True); return (run.returncode, run.stdout, run.stderr, sorted(r.stderr.split('\n\n')))
bad = count = left = compiled = linked_only = 0; times = int(os.environ.get('TIMES', 3))
for incremental in '10':
    for name, (files, steps) in HISTORIES.items():
        if os.environ.get('ONLY', '') not in name: continue
        for time in range(times):  # some depend on which crate is first
            with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR'), ignore_cleanup_errors=True) as d:
                d = pathlib.Path(d); w = d / 'w'
                for f, t in {**files, 'Cargo.toml': '[workspace]\nmembers = ["a", "b", "app"]\nresolver = "3"\n' + files.get('Cargo.toml', '')}.items(): (w / f).parent.mkdir(parents=True, exist_ok=True); (w / f).write_text(t)
                for n, step in enumerate([None, *steps]):
                    for f, old, new in step if isinstance(step, list) else [step] if step else []: p = w / f; t = p.read_text(); assert old in t, step; p.write_text(t.replace(old, new))
                    tests = name.endswith(', tests'); got = build(w, d / 't', incremental, True, tests); clean = build(w, d / 'clean', incremental, False, tests); remove(d / 'clean'); count += 1
                    assert n or clean[0] != 'failed', (name, 'does not compile, so it tests nothing', clean)
                    if got != clean:
                        bad += 1; print(f'WRONG {name}, incremental={incremental}, round {time}, step {n}'); a, b = ([str(x) for x in r] for r in (got, clean))
                        for x, y in zip(a, b):
                            if x != y: print('  got:  ', *[l[:150] for l in x.split('\n') if l not in y.split('\n')][:4], sep='\n    '); print('  clean:', *[l[:150] for l in y.split('\n') if l not in x.split('\n')][:4], sep='\n    ')
                        break
                log = (d / 'log').read_text().split('\n'); same = sum(l.startswith('same') for l in log); left += same; linked = sum(bool(re.match(r'same (app|outer)\b', l)) for l in log); linked_only += linked; compiled += sum(l.startswith('compiled') for l in log)
                wanted = sum(all(f == 'a/src/lib.rs' for f, _, _ in (s if isinstance(s, list) else [s])) for s in steps)
                if name == 'link: other code in a library' and linked < wanted: bad += 1; print(f'WRONG {name}, incremental={incremental}, round {time}: the program was compiled {wanted - linked} times although nothing that it uses has changed. The results are right, but this takes longer')
                if '-v' in sys.argv: print(f'{name}, incremental={incremental}, round {time}: {same} left out')
assert compiled, 'no history was run, or the wrapper was not used'
if not left: bad += 1; print('no library was left out, so this tests nothing')
if not linked_only and 'link' in os.environ.get('ONLY', 'link'): bad += 1; print('no program was only linked, so this tests nothing')
print(f'{count} builds, {bad} wrong; {compiled} compiled, {left} left out, {linked_only} of them programs that were linked'); sys.exit(bad > 0)
