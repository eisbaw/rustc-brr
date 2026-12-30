#!/usr/bin/env python3
"""profiles.py OUT: settings that projects have in [profile.dev] and [profile.release]: link-time optimization, one codegen unit, panic = "abort", stripped programs, split debug information and others.
With each, a program of three crates is built, run, and built again after an edit in a library and one in a dependency's inline function. It has to print what the sources say. (env: PROFILES, a part of the names)"""
import os, pathlib, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); bad = checks = 0; ONLY = os.environ.get('PROFILES', '')
CASES = {  # name: profile, settings, backend
    **{f'release, {s}': ('release', s, 'cranelift') for s in ('lto = "fat"', 'lto = "thin"', 'lto = "off"', 'lto = true\ncodegen-units = 1\npanic = "abort"\nstrip = true', 'opt-level = "z"\nlto = true', 'incremental = true', 'debug = true\nsplit-debuginfo = "packed"', 'debug = true\nsplit-debuginfo = "unpacked"',
        'debug-assertions = true\noverflow-checks = true', 'codegen-units = 256', 'rpath = true')},
    **{f'dev, {b}, {s}': ('dev', s, b) for b in ('cranelift', 'llvm') for s in ('panic = "abort"', 'codegen-units = 1', 'incremental = false', 'strip = true', 'strip = "debuginfo"', 'split-debuginfo = "packed"', 'split-debuginfo = "unpacked"', 'debug-assertions = false\noverflow-checks = false', 'opt-level = 1', 'opt-level = 3',
        'opt-level = "s"\n[profile.dev.package."*"]\nopt-level = 3', '[profile.dev.build-override]\nopt-level = 3', '[profile.dev.package.util]\ncodegen-units = 1\ndebug = false')},
    **{f'dev, llvm, {s}': ('dev', s, 'llvm') for s in ('lto = "thin"', 'lto = "fat"')}}
FILES = {
    'util/Cargo.toml': '[package]\nname = "util"\nversion = "0.1.0"\nedition = "2021"\n[lib]\n[workspace]\n',
    'util/src/lib.rs': '#[inline] pub fn small() -> u32 { 5 }\npub fn sum<T: Copy + Into<u64>>(v: &[T]) -> u64 { v.iter().map(|&x| x.into()).sum() }\npub static NAMES: [&str; 2] = ["a", "b"];\n',
    'Cargo.toml': '[package]\nname = "p"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\nutil = { path = "util" }\nlib = { path = "lib" }\n[workspace]\nmembers = ["lib"]\nexclude = ["util"]\n',
    'lib/Cargo.toml': '[package]\nname = "lib"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\nutil = { path = "../util" }\n',
    'lib/build.rs': 'fn main() { println!("cargo::rerun-if-changed=build.rs"); println!("cargo::rustc-env=BUILT=7") }\n',
    'lib/src/lib.rs': 'pub fn body() -> u32 { 1 }\npub fn all() -> u64 { util::sum(&[1u8, 2, 3]) + util::small() as u64 }\npub fn over(x: u8) -> u8 { x + 1 }\npub const BUILT: &str = env!("BUILT");\n',
    'src/main.rs': 'fn main() {\n    let args = std::env::args().count() as u8;\n    println!("{} {} {} {} {}", lib::body(), lib::all(), util::NAMES[1], lib::BUILT, util::sum(&[args, 10]));\n'
        '    std::panic::set_hook(Box::new(|_| {}));\n    match std::panic::catch_unwind(|| lib::over(254 + args)) { Ok(x) => println!("wraps {x}"), Err(_) => println!("caught") }\n}\n'}
def one(d, name, profile, settings, backend):
    global bad, checks
    for f, t in FILES.items(): (d/f).parent.mkdir(parents=True, exist_ok=True); (d/f).write_text(t)
    with open(d/'Cargo.toml', 'a') as f: f.write(f'[profile.{profile}]\n{settings}\n')
    env = {k: x for k, x in os.environ.items() if not k.startswith(('CARGO_', 'RUSTFLAGS'))} | {'BRR_BACKEND': backend, 'CARGO_NET_OFFLINE': 'true', 'CARGO_HOME': str(d/'home')}
    checked = 'overflow-checks = true' in settings or profile == 'dev' and 'overflow-checks = false' not in settings; body, small = 1, 5
    for f, a, b in ((None, '', ''), ('lib/src/lib.rs', 'u32 { 1 }', 'u32 { 2 }'), ('util/src/lib.rs', 'u32 { 5 }', 'u32 { 6 }')):
        if f: t = (d/f).read_text(); assert t.count(a) == 1; (d/f).write_text(t.replace(a, b)); body, small = (2, small) if 'lib/src' in f and 'util' not in f else (body, 6)
        c = subprocess.run([OUT/'brr', 'build', *(['--release'] if profile == 'release' else [])], cwd=d, env=env, capture_output=True, text=True); checks += 1
        r = subprocess.run([d/'target'/{'dev': 'debug'}.get(profile, profile)/'p'], capture_output=True, text=True) if c.returncode == 0 else None
        want = f'{body} {6 + small} b 7 11\n' + ('caught\n' if checked else 'wraps 0\n'); aborts = checked and 'panic = "abort"' in settings
        if r is None or (r.returncode == 0) == aborts or r.stdout != (want.split('\n')[0] + '\n' if aborts else want) or 'warning' in c.stderr:
            bad += 1; print(f'WRONG {name!r}, {f or "first build"}: exit {c.returncode}, {r and (r.returncode, r.stdout)}, not {want!r}\n{c.stderr[-1500:]}')
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    for i, (name, case) in enumerate(CASES.items()):
        if ONLY in name: one(pathlib.Path(tmp)/str(i), name, *case)
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
