#!/usr/bin/env python3
"""everyday.py OUT CARGO: commands of Cargo that other tests leave out: install, bench, fix, package, rustc, examples, features, own profiles, JSON messages, a folder with spaces and one that cannot be written to.
CARGO is an official one, with its rustc next to it. Both do the same in copies of a workspace. The exit code, what programs print, and the files and messages that others read have to be the same."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile
OUT, CARGO = (pathlib.Path(a).resolve() for a in sys.argv[1:3]); bad = checks = 0
P = lambda n, more='': f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2021"\ndescription = "x"\nlicense = "MIT"\n{more}'
FILES = {
    'Cargo.toml': '[workspace]\nresolver = "2"\nmembers = ["app", "lib one"]\n[profile.fast]\ninherits = "release"\nopt-level = 1\n[profile.slow]\ninherits = "dev"\nopt-level = 1\n',
    'lib one/Cargo.toml': P('one', '[features]\ndefault = ["std"]\nstd = []\nextra = []\n'),
    'lib one/src/lib.rs': '#![cfg_attr(not(feature = "std"), no_std)]\npub fn f() -> u32 { if cfg!(feature = "extra") { 2 } else { 1 } }\n/// ```\n/// assert!(one::f() > 0);\n/// ```\npub fn g() {}\n#[cfg(test)] mod tests { #[test] fn ok() { assert!(super::f() > 0) } #[test] #[ignore] fn slow() {} #[test] fn says() { println!("hello from a test") } }\n',
    'app/Cargo.toml': P('app', 'default-run = "app"\n[dependencies]\none = { path = "../lib one", version = "0.1.0" }\n[features]\nextra = ["one/extra"]\n[[bin]]\nname = "app"\n[[bin]]\nname = "second"\nrequired-features = ["extra"]\n[[bench]]\nname = "b"\nharness = false\n'),
    'app/src/main.rs': 'fn main() { println!("{} {} {}", one::f(), env!("CARGO_PKG_NAME"), std::env::args().skip(1).collect::<Vec<_>>().join(",")); std::process::exit(if std::env::args().any(|a| a == "fail") { 3 } else { 0 }) }\n',
    'app/src/bin/second.rs': 'fn main() { println!("second {}", one::f()) }\n', 'app/examples/ex.rs': 'fn main() { println!("example {}", one::f()) }\n', 'app/benches/b.rs': 'fn main() { println!("bench {} {}", one::f(), cfg!(debug_assertions)) }\n',
    'app/tests/it.rs': '#[test] fn runs() { let o = std::process::Command::new(env!("CARGO_BIN_EXE_app")).arg("x").output().unwrap(); assert_eq!(String::from_utf8(o.stdout).unwrap(), format!("{} app x\\n", one::f())) }\n',
    'app/src/unused.rs': '', 'fixme/Cargo.toml': P('fixme', '[workspace]\n'), 'fixme/src/lib.rs': 'pub fn f() -> u32 { let mut x = 1; x }\n', 'fixme2/Cargo.toml': P('fixme2', '[workspace]\n').replace('2021', '2018'), 'fixme2/src/lib.rs': 'pub fn g(x: &std::fmt::Debug) { let _ = x; }\n',
    'broken/Cargo.toml': '[workspace]\nresolver = "2"\nmembers = ["a", "b", "c"]\n', 'broken/a/Cargo.toml': P('a'), 'broken/a/src/lib.rs': 'pub fn f() -> u32 { "x" }\n', 'broken/b/Cargo.toml': P('b'), 'broken/b/src/lib.rs': 'pub fn f() -> u32 { 1 }\n', 'broken/c/Cargo.toml': P('c', '[dependencies]\nb = { path = "../b" }\n'), 'broken/c/src/main.rs': 'fn main() { println!("{}", b::f()) }\n'}
def clean(t, d):
    """what counts of an output"""
    t = re.sub(r'\x1b\[[0-9;]*m', '', t).replace(str(d), 'DIR'); t = re.sub(r'finished in [\d.]+s', 'T', t); t = re.sub(r'\b[0-9a-f]{16}\b', 'H', t); return re.sub(r'^\s*(Compiling|Finished|Locking|Checking|Blocking|Running|Fresh|Doc-tests|Updating|Building|Dirty|Adding).*\n', '', t, flags=re.M)
def messages(t, d):
    """the JSON messages: targets with their kinds of files, features and profiles, and the messages of rustc"""
    r = []
    for l in t.splitlines():
        if l.startswith('{'):
            m = json.loads(l)
            if m['reason'] == 'compiler-artifact': r.append((m['target']['name'], *m['target']['kind'], *sorted(m['features']), m['profile']['opt_level'], m['profile']['test'], *sorted(pathlib.Path(f).suffix for f in m['filenames'] if not f.endswith('.rmeta')), bool(m['executable'])))
            elif m['reason'] == 'compiler-message': r.append((m['target']['name'], m['message']['level'], m['message']['message'], m['message']['rendered']))
            elif m['reason'] == 'build-finished': r.append(('finished', m['success']))
    return sorted(map(str, r))
def steps(d, x):
    """yields what each command says; x runs one"""
    q = ('-q',)
    yield 'run with arguments', x(q, 'run', '-p', 'app', '--', 'a', 'b c')
    yield 'run, exit code', x(q, 'run', '-p', 'app', '--', 'fail')
    yield 'features', x(q, 'run', '-p', 'app', '--features', 'extra', '--bin', 'second')
    yield 'example', x(q, 'run', '-p', 'app', '--example', 'ex')
    yield 'no default features', x(q, 'build', '-p', 'one', '--no-default-features')
    yield 'own profile like release', x(q, 'run', '-p', 'app', '--bin', 'app', '--profile', 'fast')
    yield 'own profile like dev', x(q, 'run', '-p', 'app', '--bin', 'app', '--profile', 'slow')
    yield 'bench', x(q, 'bench', '-p', 'app', '--bench', 'b')
    yield 'tests, list', x(q, 'test', '--workspace', '--lib', '--tests', '--', '--list')
    yield 'tests, one', x(q, 'test', '-p', 'one', '--lib', '--', '--nocapture', '--test-threads=1', 'says')
    yield 'tests, ignored ones', x(q, 'test', '-p', 'one', '--lib', '--', '--include-ignored', '--test-threads=1')
    yield 'doc tests', x(q, 'test', '-p', 'one', '--doc')
    yield 'all targets, JSON', x((), 'build', '--workspace', '--all-targets', '--message-format=json', json=True)
    yield 'check, JSON', x((), 'check', '--workspace', '--all-targets', '--message-format=json', json=True)
    yield 'keeps going after an error, JSON', x((), 'build', '--keep-going', '--message-format=json', '-j1', json=True, cwd='broken')
    yield 'what was built although a crate has errors', x(q, 'run', '-p', 'c', cwd='broken')
    yield 'fix', x(q, 'fix', '--lib', '--allow-no-vcs', cwd='fixme'), (d/'fixme/src/lib.rs').read_text()
    yield 'fix for the next edition', x(q, 'fix', '--lib', '--allow-no-vcs', '--edition', cwd='fixme2'), (d/'fixme2/src/lib.rs').read_text()
    yield 'install', x(q, 'install', '--path', 'app', '--root', str(d/'root')), sorted(str(f.relative_to(d/'root')) for f in (d/'root').rglob('*') if f.is_file()), subprocess.run([d/'root/bin/app', 'installed'], capture_output=True, text=True).stdout
    yield 'install --debug', x(q, 'install', '--path', 'app', '--root', str(d/'root2'), '--debug', '--features', 'extra'), subprocess.run([d/'root2/bin/second'], capture_output=True, text=True).stdout
    yield 'package', x(q, 'package', '-p', 'one', '--allow-dirty'), sorted(f.name for f in (d/'target/package').glob('*.crate'))
    # Cranelift cannot write that
    yield 'rustc, assembler', x(q, 'rustc', '-p', 'one', '--', '--emit=asm', BRR_BACKEND='llvm'), sorted({re.sub(r'-\w{16}', '', f.name) for f in (d/'target/debug').rglob('*one*.s')})
    yield 'rustc, print', x(q, 'rustc', '-p', 'one', '--', '--print=crate-name')
    yield 'rustc, crate type', x(q, 'rustc', '-p', 'one', '--crate-type', 'staticlib'), sorted(f.name for f in (d/'target/debug').glob('*.a'))
    c, t, e = x((), 'metadata', '--format-version=1'); yield 'metadata', c, e if c else sorted(p['name'] for p in json.loads(t)['packages'])
    yield 'dep-info', re.sub(r'.*?: ', '', (d/'target/debug/app.d').read_text().replace(str(d).replace(' ', '\\ '), 'DIR'), count=1).split()
    # after an edit, the same again in part
    f = d/'lib one/src/lib.rs'; f.write_text(f.read_text().replace('{ 1 }', '{ 7 }'))
    yield 'edit: run', x(q, 'run', '-p', 'app', '--bin', 'app')
    yield 'edit: example', x(q, 'run', '-p', 'app', '--example', 'ex')
    yield 'edit: bench', x(q, 'bench', '-p', 'app', '--bench', 'b')
    yield 'edit: tests', x(q, 'test', '--workspace', '--tests', '--', '--test-threads=1')
    yield 'edit: install', x(q, 'install', '--path', 'app', '--root', str(d/'root')), subprocess.run([d/'root/bin/app'], capture_output=True, text=True).stdout
    # Another file of the same size and time takes the place of one, as with cp -p, and the crate is compiled because of another edit.
    m = d/'app/src/main.rs'; t = m.stat(); m.write_text(m.read_text().replace('"{} {} {}"', '"{}+{} {}"')); os.utime(m, ns=(t.st_atime_ns, t.st_mtime_ns)); f.write_text(f.read_text().replace('{ 7 }', '{ 8 }')); assert m.stat().st_size == t.st_size
    yield 'edit: a file that has the old time', x(q, 'run', '-p', 'app', '--bin', 'app')
    f.write_text(f.read_text() + '\n'); m.write_text(m.read_text().replace('"{}+{} {}"', '"{}-{} {}"')); os.utime(m, ns=(t.st_atime_ns, t.st_mtime_ns))
    yield 'edit: the same, and the library stays as it is', x(q, 'run', '-p', 'app', '--bin', 'app')
    for g in ['.', 'lib one', 'lib one/src', 'app', 'app/src']: os.chmod(d/g, 0o555)
    try: yield 'sources that cannot be written to', x(q, 'run', '-p', 'app', '--bin', 'app', '--target-dir', str(d.parent/(d.name + ' elsewhere')))
    finally: [os.chmod(d/g, 0o755) for g in ['.', 'lib one', 'lib one/src', 'app', 'app/src']]
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    said = []
    for name, cmd in (('brr', [OUT/'brr']), ('cargo', [CARGO])):
        d = pathlib.Path(tmp)/f'a folder of {name}, with ä'
        for f, t in FILES.items(): (d/f).parent.mkdir(parents=True, exist_ok=True); (d/f).write_text(t)
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUST'))} | {'CARGO_NET_OFFLINE': 'true', 'CARGO_HOME': str(d/'home')} | ({'RUSTC': str(CARGO.parent/'rustc'), 'RUSTDOC': str(CARGO.parent/'rustdoc')} if name == 'cargo' else {})
        def x(options, *words, json=False, cwd='.', **more):
            c = subprocess.run([*cmd, words[0], *options, *words[1:]], cwd=d/cwd, env=env | more, capture_output=True, text=True, timeout=300)
            return (c.returncode, messages(c.stdout, d)) if json else (c.returncode, clean(c.stdout, d), clean(c.stderr, d))
        said.append(list(steps(d, x)))
    for (n, *a), (_, *b) in zip(*said, strict=True):
        checks += 1; code = b[0][0] if isinstance(b[0], tuple) else 0; assert code == {'run, exit code': 3, 'keeps going after an error, JSON': 101}.get(n, 0), (n, b)  # else it says nothing
        if a != b: bad += 1; print(f'WRONG {n}:\n  brr:   {str(a)[:1500]}\n  cargo: {str(b)[:1500]}')
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
