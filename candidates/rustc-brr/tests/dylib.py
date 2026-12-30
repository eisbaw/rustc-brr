#!/usr/bin/env python3
"""dylib.py OUT: Rust libraries that are linked dynamically (crate-type "dylib"), as games with bevy do it in development. A program uses engine through game_api, which pulls in
engine_dylib; everything below that is in one shared library with the standard library. After each edit, build, run and test have to give what the sources say, with and without -Cprefer-dynamic, with both backends. (env: BACKENDS)"""
import os, pathlib, re, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); bad = checks = 0
BACKENDS = os.environ.get('BACKENDS', 'cranelift llvm').split()
FILES = {
    'Cargo.toml': '[workspace]\nresolver = "2"\nmembers = ["low", "engine", "engine_dylib", "game_api", "game"]\n',
    'low/Cargo.toml': '[package]\nname = "low"\nversion = "0.1.0"\nedition = "2021"\n',
    'low/src/lib.rs': 'use std::cell::Cell;\nthread_local! { static T: Cell<u32> = const { Cell::new(0) }; }\npub static COUNT: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);\npub fn body() -> u32 { 1 }\n'
        '#[inline] pub fn inlined() -> u32 { 10 }\npub fn generic<X: Into<u32>>(x: X) -> u32 { COUNT.fetch_add(1, std::sync::atomic::Ordering::SeqCst); T.with(|t| t.set(t.get() + 1)); x.into() + 100 }\npub fn seen() -> (u32, u32) { (COUNT.load(std::sync::atomic::Ordering::SeqCst), T.with(|t| t.get())) }\n'
        'pub struct Bomb; impl Drop for Bomb { fn drop(&mut self) { COUNT.fetch_add(50, std::sync::atomic::Ordering::SeqCst); } }\npub fn explode() { let _b = Bomb; panic!("boom") }\n',
    'engine/Cargo.toml': '[package]\nname = "engine"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\nlow = { path = "../low" }\n',
    'engine/src/lib.rs': 'pub use low;\npub trait Plugin { fn run(&self) -> u32 { low::body() + 1000 } }\npub struct Basic; impl Plugin for Basic {}\npub fn all(p: &[Box<dyn Plugin>]) -> u32 { p.iter().map(|p| p.run()).sum::<u32>() + low::generic(1u8) }\n#[cfg(test)] mod tests { #[test] fn body() { assert_eq!(low::body(), include_str!("../../want").trim().parse::<u32>().unwrap()) } }\n',
    'engine_dylib/Cargo.toml': '[package]\nname = "engine_dylib"\nversion = "0.1.0"\nedition = "2021"\n[lib]\ncrate-type = ["dylib"]\n[dependencies]\nengine = { path = "../engine" }\n',
    'engine_dylib/src/lib.rs': '#[allow(unused_imports)] use engine;\n',
    'game_api/Cargo.toml': '[package]\nname = "game_api"\nversion = "0.1.0"\nedition = "2021"\n[features]\ndynamic = ["dep:engine_dylib"]\n[dependencies]\nengine = { path = "../engine" }\nengine_dylib = { path = "../engine_dylib", optional = true }\n',
    'game_api/src/lib.rs': '#[cfg(feature = "dynamic")] #[allow(unused_imports)] use engine_dylib;\npub use engine::*;\n',
    'game/Cargo.toml': '[package]\nname = "game"\nversion = "0.1.0"\nedition = "2021"\n[features]\ndynamic = ["game_api/dynamic"]\n[dependencies]\ngame_api = { path = "../game_api" }\n',
    'game/src/main.rs': 'use game_api::{low, Basic, Plugin};\nstruct Mine; impl Plugin for Mine { fn run(&self) -> u32 { low::inlined() } }\nfn main() {\n    let sum = game_api::all(&[Box::new(Basic), Box::new(Mine)]); let g = low::generic(2u16);\n'
        '    std::panic::set_hook(Box::new(|_| {})); let caught = std::panic::catch_unwind(low::explode).is_err(); println!("{} {} {} {} {:?}", low::body(), sum, g, caught, low::seen());\n}\n#[test] fn body() { assert_eq!(low::body(), include_str!("../../want").trim().parse::<u32>().unwrap()) }\n',
}
# each step: file, before, after, and what changes in what the program says
STEPS = [(None, '', '', {}), ('low/src/lib.rs', 'u32 { 1 }', 'u32 { 2 }', {'body': 2}), ('low/src/lib.rs', 'u32 { 10 }', 'u32 { 20 }', {'inlined': 20}), ('low/src/lib.rs', '+ 100 }', '+ 200 }', {'generic': 200}),
         ('engine/src/lib.rs', '+ 1000 }', '+ 3000 }', {'plugin': 3000}), ('low/src/lib.rs', 'pub fn body()', 'pub fn more() -> u64 { 5 }\npub fn body()', {}), ('low/src/lib.rs', 'fetch_add(50', 'fetch_add(70', {'drop': 70}),
         ('low/src/lib.rs', 'pub static COUNT', 'pub static OTHER: u64 = 7;\npub static COUNT', {}), ('low/src/lib.rs', 'u32 { 2 }', 'u32 { 1 }', {'body': 1}), ('game/src/main.rs', 'low::inlined()', 'low::inlined() + 1', {'mine': 1})]
def run(cmd, d, env): return subprocess.run([OUT/'brr', *cmd], cwd=d, env=env, capture_output=True, text=True, timeout=300)
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    for backend in BACKENDS:
        for name, flags in (('as bevy', ''), ('prefer-dynamic', '-Cprefer-dynamic')):
            d = pathlib.Path(tmp)/f'{backend}-{name.replace(" ", "-")}'; v = {'body': 1, 'inlined': 10, 'generic': 100, 'plugin': 1000, 'drop': 50, 'mine': 0}
            for f, t in FILES.items(): (d/f).parent.mkdir(parents=True, exist_ok=True); (d/f).write_text(t)
            env = {k: x for k, x in os.environ.items() if not k.startswith(('CARGO_', 'RUSTFLAGS'))} | {'BRR_BACKEND': backend, 'CARGO_NET_OFFLINE': 'true', 'CARGO_HOME': str(d/'home')} | ({'RUSTFLAGS': flags} if flags else {})
            for i, (f, a, b, change) in enumerate(STEPS):
                if f: t = (d/f).read_text(); assert t.count(a) == 1, (f, a); (d/f).write_text(t.replace(a, b))
                v |= change; (d/'want').write_text(f'{v["body"]}\n')
                want = f'{v["body"]} {v["body"] + v["plugin"] + v["inlined"] + v["mine"] + 1 + v["generic"]} {2 + v["generic"]} true ({2 + v["drop"]}, 2)\n'
                for cmd in (['run', '-q', '-p', 'game', '--features', 'dynamic'], ['test', '-q', '-p', 'game', '-p', 'engine', '--features', 'game/dynamic', '--lib', '--bins']) + ((['run', '-q', '-p', 'game'],) if i % 3 == 2 else ()):
                    c = run(cmd, d, env); checks += 1; good = c.returncode == 0 and (c.stdout == want if cmd[0] == 'run' else c.stdout.count('1 passed') == 2)
                    if not good: bad += 1; print(f'WRONG {backend}, {name}, step {i} {f}: {" ".join(cmd)}: exit {c.returncode}, {c.stdout!r} and not {want!r}\n{c.stderr[-1800:]}')
            so = [x for x in d.glob('target/debug/**/libengine_dylib*.so')]
            if not so: bad += 1; print(f'WRONG {backend}, {name}: no shared library')
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
