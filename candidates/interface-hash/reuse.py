#!/usr/bin/env python3
"""Does -Zcache-macros-of reuse what it should, and nothing else? reuse.py RUSTC CARGO   (env: FLAGS, TESTDIR)
The macros here write a line to a file whenever they run, so the runs in each build can be counted. holes.py tests that programs are right."""
import os, pathlib, subprocess, sys, tempfile
RUSTC, CARGO = (os.path.abspath(p) for p in sys.argv[1:3])
MAC = '''extern crate proc_macro; use proc_macro::*;
fn ran(what: &str) { use std::io::Write; let n = std::env::var("CARGO_MANIFEST_DIR").unwrap() + "/../ran"; writeln!(std::fs::OpenOptions::new().append(true).create(true).open(n).unwrap(), "{what}").unwrap(); let _ = a::text(); }
#[proc_macro_derive(D)] pub fn d(_: TokenStream) -> TokenStream { ran("derive"); TokenStream::new() }
#[proc_macro] pub fn m(_: TokenStream) -> TokenStream { ran("bang"); TokenStream::new() }
#[proc_macro] pub fn include(_: TokenStream) -> TokenStream { ran("include"); "const _: &str = include_str!(\\"../data.txt\\");".parse().unwrap() }
#[proc_macro_attribute] pub fn t(a: TokenStream, i: TokenStream) -> TokenStream { ran(&format!("attribute {a}")); i }
'''
FILES = {'Cargo.toml': '[workspace]\nmembers = ["a", "b", "app"]\nresolver = "3"\n', 'a/src/lib.rs': 'pub fn text() -> u32 { 1 }\n', 'b/src/lib.rs': MAC, 'app/data.txt': 'x',
         'app/src/other.rs': '#[b::t(other)] pub fn o() -> u32 { 1 }\n', 'app/src/main.rs': 'mod other;\n#[derive(b::D)] struct S;\nb::m!(1);\nb::include!();\n#[b::t(f)] fn f() -> u32 { 1 }\n#[b::t(g)] fn g() -> u32 { 1 }\nfn main() { let _ = S; println!("{}", f() + g() + other::o()) }\n'}
for n, d, more in (('a', '', ''), ('b', 'a = { path = "../a" }', '[lib]\nproc-macro = true\n'), ('app', 'b = { path = "../b" }', '')):
    FILES[f'{n}/Cargo.toml'] = f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2024"\n{more}[dependencies]\n{d}\n'
ALL = ['attribute f', 'attribute g', 'attribute other', 'bang', 'derive', 'include']
STEPS = [  # an edit, or variables; and what has to run, for macros of a listed crate
  ('first build', None, ALL), ('the body of f', ('app/src/main.rs', 'fn f() -> u32 { 1 }', 'fn f() -> u32 { 2 }'), ['attribute f', 'include']), ('a function without a macro', ('app/src/main.rs', 'let _ = S;', 'let _ = S; let _x = 1;'), ['include']),
  ('an empty line in other.rs', ('app/src/other.rs', '#[b', '\n#[b'), ['attribute other', 'include']), ('an empty line after the first macros', ('app/src/main.rs', '#[b::t(g)]', '\n#[b::t(g)]'), ['attribute g', 'include']),
  ('an empty line at the top', ('app/src/main.rs', 'mod other;', '\nmod other;'), [a for a in ALL if a != 'attribute other']), ('back', ('app/src/main.rs', '\nmod other;', 'mod other;'), [a for a in ALL if a != 'attribute other']),
  ('the function that the macros call', ('a/src/lib.rs', '1', '2'), ALL), ('a variable of the terminal', {'SHLVL': '77', 'COLOR': 'red'}, ['include']), ('a variable of Cargo', {'CARGO_X': 'red'}, ALL), ('the arguments of a macro', ('app/src/main.rs', '#[b::t(g)]', '#[b::t(h)]'), ['attribute h', 'include'])]
bad = 0
def go(name, flags, listed):
    global bad
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        w = pathlib.Path(d); env = {**os.environ, 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': f'-Zinterface-hash {os.environ.get("FLAGS", "")} {flags}', 'CARGO_INCREMENTAL': '1'}
        for f, t in FILES.items(): (w/f).parent.mkdir(parents=True, exist_ok=True); (w/f).write_text(t)
        for i, (step, change, want) in enumerate(STEPS):
            if isinstance(change, dict): env.update(change); p = w/'app/src/main.rs'; p.write_text(p.read_text() + f'// {i}\n')
            elif change: f, a, b = change; p = w/f; t = p.read_text(); assert t.count(a) == 1, step; p.write_text(t.replace(a, b))
            (w/'ran').write_text(''); subprocess.run([CARGO, 'build', '--offline', '-q'], cwd=w, env=env, check=True); got = sorted((w/'ran').read_text().split('\n')[:-1])
            want = want if listed else [('attribute h' if a == 'attribute g' and i == len(STEPS) - 1 else a) for a in ALL]
            if got != sorted(want): bad += 1; print(f'WRONG {name}, {step}: ran {got}, expected {sorted(want)}')
go('listed', '-Zcache-macros-of=x,b', True); go('another crate listed', '-Zcache-macros-of=x', False); go('without the flag', '', False)
print(f'{3 * len(STEPS)} builds, {bad} wrong'); sys.exit(bad > 0)
