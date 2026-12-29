#!/usr/bin/env python3
"""clibs.py CARGO RUSTC: crates that are a Rust library and a C library at once. If such a crate comes from outside of the workspace and is only a dependency, Cargo leaves out the C library (-Zheadstart), and the crates above start when its interface is known.
Whoever asks for the C library still gets it: in the workspace, with -p, and as an artifact. And no build compiles anything again that is there already."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile
CARGO, RUSTC = (str(pathlib.Path(a).resolve()) for a in sys.argv[1:3]); FLAG = os.environ.get('CLIBS_FLAG', '-Zheadstart').split(); bad = checks = 0
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    d = pathlib.Path(tmp); w = d/'w'; env = {k: v for k, v in os.environ.items() if k not in ('RUSTC_WRAPPER', 'CARGO_TARGET_DIR')} | {'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'CARGO_HOME': str(d/'home')}
    def crate(folder, name, manifest, text, outside=True):
        p = folder/name; (p/'src').mkdir(parents=True); (p/'Cargo.toml').write_text(f'[package]\nname = "{name}"\nversion = "1.0.0"\nedition = "2021"\n{manifest}'); (p/'src/lib.rs').write_text(text)
        if outside: (p/'.cargo-checksum.json').write_text(json.dumps({'files': {}, 'package': '0' * 64}))
    seven = '#[no_mangle] pub extern "C" fn NAME() -> i32 { 7 } pub fn get<T: From<u8>>() -> T { static N: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(3); T::from(N.load(std::sync::atomic::Ordering::Relaxed) + low::four()) }'
    crate(d/'v', 'low', '', 'pub fn four() -> u8 { 4 }')
    for name, kinds in {'both': '"cdylib", "rlib"', 'all': '"staticlib", "lib", "cdylib"', 'shared': '"dylib", "staticlib"', 'conly': '"cdylib"'}.items(): crate(d/'v', name, f'[lib]\ncrate-type = [{kinds}]\n[dependencies]\nlow = "1"\n', seven.replace('NAME', name + '_seven'))
    crate(w, 'member', '[lib]\ncrate-type = ["cdylib", "rlib"]\n[dependencies]\nlow = "1"\n', seven.replace('NAME', 'member_seven'), outside=False)
    crate(w, 'art', '[dependencies]\nconly = { version = "1", artifact = "cdylib" }\nboth = { version = "1", artifact = "cdylib", lib = true }\n', 'pub const FILES: [&str; 2] = [env!("CARGO_CDYLIB_FILE_CONLY"), env!("CARGO_CDYLIB_FILE_BOTH")]; pub fn seven() -> i32 { both::get() }\n#[test] fn there() { for f in FILES { assert!(std::fs::metadata(f).unwrap().len() > 0, "{f}"); } assert_eq!(seven(), 7); }', outside=False)
    crate(w, 'app', '[dependencies]\nboth = "1"\nall = "1"\nmember = { path = "../member" }\n', '#[test] fn seven() { assert_eq!(both::get::<i32>() + all::get::<i32>() + member::get::<i32>(), 21); }', outside=False)
    crate(w, 'dynamic', '[dependencies]\nshared = "1"\n', '', outside=False); (w/'dynamic/src/main.rs').write_text('fn main() { println!("{}", shared::get::<i32>()) }')
    (w/'app/src/main.rs').write_text('fn main() { println!("{} {}", both::get::<i32>() + all::get::<i32>(), both::both_seven() + all::all_seven() + member::member_seven()) }')
    (w/'Cargo.toml').write_text('[workspace]\nmembers = ["member", "app", "art", "dynamic"]\nresolver = "2"\n'); (w/'.cargo').mkdir(); (w/'.cargo/config.toml').write_text(f'[source.crates-io]\nreplace-with = "v"\n[source.v]\ndirectory = "{d}/v"\n')
    def run(*args, fresh=False):
        """Gives which crates were compiled as what, and what the command printed."""
        if fresh: shutil.rmtree(w/'target', ignore_errors=True)
        r = subprocess.run([CARGO, *FLAG, '-Zbindeps', args[0], '--offline', '-v', *args[1:]], cwd=w, env=env, capture_output=True, text=True)
        if r.returncode: print(f'WRONG {args} failed:', r.stderr[-1500:]); global bad; bad += 1
        return {m[1]: ' '.join(re.findall(r'--crate-type (\S+)', m[0])) for m in re.finditer(r'Running `.*--crate-name (\w+) .*', r.stderr) if ' --test ' not in m[0]}, r.stdout.split('\n')[0]
    def check(name, good, *seen):
        global bad, checks; checks += 1
        if not good: bad += 1; print(f'WRONG {name}:', *seen)
    files = lambda name: sorted({f.suffix for f in (w/'target').rglob(f'lib{name}*') if f.suffix in ('.so', '.a', '.dylib')}); beside = lambda name: (w/f'target/debug/lib{name}.so').exists()
    c, out = run('run', '-p', 'app', fresh=True); check('only the Rust libraries of outside crates', c['both'] == 'rlib' and c['all'] == 'lib' and not files('both') and not files('all'), c, files('both'), files('all'))
    check('the program', out == '14 21', out); check('a member of the workspace', 'cdylib' in c['member'] and files('member') == ['.so'], c, files('member'))
    c, _ = run('build', '-p', 'app'); check('nothing to do', not c, c)
    c, _ = run('build', '-p', 'both'); check('asked for with -p', c.get('both') == 'cdylib rlib' and beside('both') and 'low' not in c, c)
    for p in 'app', 'both', 'app': c, _ = run('build', '-p', p); check(f'nothing to do for {p} after both', not c, c)
    c, _ = run('test', '--tests', '-p', 'app'); check('tests', 'both' not in c and 'all' not in c, c)
    c, _ = run('test', '--tests', '-p', 'art', fresh=True); check('artifacts', 'cdylib' in c['conly'], c)
    c, out = run('run', '-p', 'dynamic', fresh=True); check('a dynamic Rust library stays', out == '7' and c['shared'] == 'dylib', c, out)
    c, _ = run('build', '-p', 'app', '--release', fresh=True); check('a release build', c['both'] == 'rlib' and not files('both'), c)
    c, _ = run('check', '-p', 'app', fresh=True); check('check', 'both' in c, c)
    c, _ = run('build', '--workspace', fresh=True); check('the whole workspace', c.get('member') and beside('member') and not beside('both'), c)
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
