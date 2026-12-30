#!/usr/bin/env python3
"""Does the command brr work for more than building? commands.py OUT; needs mold in PATH
A program, a library with doc tests and a procedural macro. Runs, tests, documents and checks them, with both backends and after edits; also edits after which a test has to fail.
Then an update of rustc-brr: nothing that the old one has compiled may be used by the new one."""
import os, pathlib, shutil, subprocess, sys, tempfile
OUT = pathlib.Path(sys.argv[1]).resolve(); BRR = OUT/'brr'; bad = count = 0
def package(name, deps='', lib=''): return f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n[lib]\n{lib}\n[dependencies]\n{deps}'
FILES = {'Cargo.toml': '[workspace]\nmembers = ["a", "b", "m"]\nresolver = "2"\n', 'a/Cargo.toml': package('a'), 'm/Cargo.toml': package('m', lib='proc-macro = true'), 'b/Cargo.toml': package('b', 'a = { path = "../a" }\nm = { path = "../m" }\n'),
    'a/src/lib.rs': '/// Adds one.\n/// ```\n/// assert_eq!(a::inc(1), 2);\n/// ```\npub fn inc(x: u32) -> u32 { x + 1 }\npub fn map<T>(x: T, f: impl Fn(T) -> T) -> T { f(x) }\n',
    'm/src/lib.rs': 'extern crate proc_macro;\n#[proc_macro] pub fn three(_: proc_macro::TokenStream) -> proc_macro::TokenStream { "3".parse().unwrap() }\n',
    'b/src/lib.rs': '//! See [a::inc].\n/// ```\n/// assert_eq!(b::two(), 2);\n/// assert!(std::panic::catch_unwind(|| b::boom()).is_err());\n/// ```\npub fn two() -> u32 { a::map(1, a::inc) }\npub fn boom() { panic!("no") }\n#[test] fn t() { assert_eq!(two() + m::three!(), 5) }\n',
    'b/src/main.rs': 'fn main() { println!("{} {}", b::two(), m::three!()); assert!(std::env::var("MIMALLOC_ALLOW_THP").as_deref() != Ok("0"), "only for linkers") }\n'}
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d)
    for f, t in FILES.items(): (d/f).parent.mkdir(parents=True, exist_ok=True); (d/f).write_text(t)
    host = next(l.split()[1] for l in subprocess.run([OUT/'rustc/bin/rustc', '-vV'], capture_output=True, text=True, check=True).stdout.split('\n') if l.startswith('host: '))
    def run(what, *want, fails=False, without=(), brr=BRR, **env):
        global bad, count; count += 1
        p = subprocess.run([brr, what.split()[0], '--offline', *what.split()[1:]], cwd=d, env={**{k: v for k, v in os.environ.items() if not k.startswith(('RUST', 'BRR_', 'CARGO_'))}, 'CARGO_HOME': str(d/'home'), **env}, capture_output=True, text=True)
        out = p.stdout + p.stderr; ok = bool(p.returncode) == fails and all(w in out for w in want) and not any(w in out for w in without) and 'internal compiler error' not in out; bad += not ok; print('ok   ' if ok else 'WRONG', what, env or '', '' if ok else out[-3000:])
    def edit(old, new): f = d/'a/src/lib.rs'; t = f.read_text(); assert old in t; f.write_text(t.replace(old, new))
    DOCS = 'a/src/lib.rs - inc (line 2) ... ok', 'b/src/lib.rs - two (line 2) ... ok', 'test t ... ok'
    # A panic in the standard library does not name a file as if it were in this folder.
    (d/'s.rs').write_text('fn main() { let _ = std::thread::Builder::new().name("a\\0b".into()).spawn(|| ()); }\n'); subprocess.run([OUT/'rustc/bin/rustc', '-o', d/'s', d/'s.rs'], check=True); said = subprocess.run([d/'s'], capture_output=True, text=True).stderr
    ok = 'panicked at /rustc/' in said and '/library/std/src/' in said; bad += not ok; count += 1; print('ok   ' if ok else 'WRONG', 'a panic in the standard library:', said.strip().split('\n')[0])
    run('run', '2 3\n'); run('test', *DOCS); edit('x + 1 }', 'x + 1 + 0 }'); run('test', *DOCS); run('doc', 'Generated'); run('run', '2 3\n'); run('check')
    run('test', *DOCS, BRR_BACKEND='llvm'); run('run', '2 3\n', BRR_BACKEND='llvm'); run('run --release', '2 3\n'); run(f'test --target {host}', *DOCS)
    edit('x + 1 + 0 }', 'x + 2 }'); run('run', '3 3\n'); run('test -p b --lib', 'test t ... FAILED', fails=True); run('test -p a --doc', 'inc (line 2) ... FAILED', fails=True); run('run', '3 3\n', BRR_BACKEND='llvm')
    CLIF, LLVM = 'codegen-backend=cranelift', 'codegen-backend=llvm'; target = f' --target {host}'
    for t in '', target: run('build -v' + t, CLIF, without=[LLVM], CARGO_TARGET_DIR='t1'); run('build -v' + t, LLVM, without=[CLIF], CARGO_TARGET_DIR='t2', BRR_BACKEND='llvm')
    run('build -v --release', 'opt-level=3', without=[CLIF], CARGO_TARGET_DIR='t1'); (d/'Cargo.toml').write_text(FILES['Cargo.toml'] + '[profile.dev.package.a]\ncodegen-backend = "llvm"\n')
    run('build -v', CLIF, LLVM, CARGO_TARGET_DIR='t3'); (d/'Cargo.toml').write_text(FILES['Cargo.toml'])
    run('build', CARGO_TARGET_DIR='t4', BRR_LOG='log'); logs = [str(f.relative_to(d)) for f in d.rglob('log')]; bad += logs != ['log']; print('ok   ' if logs == ['log'] else 'WRONG', 'a log with a relative path:', *logs)
    # After cargo clean -p, the next build compiles the package again, also with the old layout of the build folder. Else nobody could get rid of what a macro has read without telling.
    for old in '0', '1':
        own = dict(CARGO_TARGET_DIR='t5' + old, __CARGO_TEMPORARY_BUILD_DIR_NEW_LAYOUT_OPT_OUT=old); run('build', **own)
        for p in 'a', 'b':
            log = d/f'again{old}{p}'; run(f'clean -p {p}', **own); run('build', BRR_LOG=str(log), **own); said = log.read_text().split('\n'); ok = any(l.startswith(f'compiled {p}') for l in said) and not any(l.startswith((f'same {p}', f'linked {p}')) for l in said)
            count += 1; bad += not ok; print('ok   ' if ok else 'WRONG', f'compiled again after clean -p {p}, old layout {old}:', *said)
    (d/'cc').write_text(f'#!/bin/sh\necho "${{MIMALLOC_ALLOW_THP-none}}" >> {d}/told; exec cc "$@"\n'); (d/'cc').chmod(0o755)  # what each linker is told about huge pages, also when the wrapper starts it
    for what, given, want in ('run', {}, 'none'), ('test --lib', {}, '0'), ('test --lib', {'MIMALLOC_ALLOW_THP': '1'}, '1'):
        ld = dict(CARGO_TARGET_DIR='t8' + want, RUSTFLAGS=f'-Clinker={d}/cc', **given); told = []; run(what, fails='test' in what, **ld)
        for old, new in ('x + 2 ', 'x + 1 + 1 '), ('x + 1 + 1 ', 'x + 2 '): edit(old, new); (d/'told').write_text(''); run(what, fails='test' in what, **ld); told += (d/'told').read_text().split()
        ok = len(told) > 1 and set(told) == {want}; bad += not ok; print('ok   ' if ok else 'WRONG', 'huge pages for the linkers of', what, given or '', *told)
    # When only a library has changed, the wrapper links. A linker that patches its last output needs the same command as from rustc, and the time that it gave the program.
    (d/'cc').write_text(f'#!/bin/sh\nfor a; do [ "$p" != -o ] || o=$a; p=$a; done; cc "$@" || exit; echo "$(stat -c %y "$o") $o $*" >> {d}/told\n')
    for what in 'build -p b --bins', 'test -p b --lib --no-run':
        ld = dict(CARGO_TARGET_DIR='t9' + what[:4], RUSTFLAGS=f'-Clinker={d}/cc', BRR_LOG=str(d/'why')); (d/'told').write_text(''); run(what, **ld); links = (d/'told').read_text().splitlines()
        for old, new in ('x + 2 ', 'x + 1 + 1 '), ('x + 1 + 1 ', 'x + 2 '):
            edit(old, new); [(d/f).write_text('') for f in ('told', 'why')]; run(what, **ld); again = (d/'told').read_text().splitlines(); why = [l for l in (d/'why').read_text().splitlines() if l.startswith('compiled b')]
            ok = len(again) == 1 and not why and again[0].split(' ', 3)[3] in [l.split(' ', 3)[3] for l in links] and subprocess.run(['stat', '-c', '%y', again[0].split()[3]], capture_output=True, text=True).stdout.strip() == ' '.join(again[0].split()[:3])
            bad += not ok; print('ok   ' if ok else 'WRONG', 'the same command and time from the wrapper:', what, '' if ok else (why, again, links))
    run('build -v', '--jobs-frontend=2', without=['--jobs-frontend=8'], CARGO_TARGET_DIR='t7', RUSTFLAGS='--jobs-frontend=2')  # rustc takes it only once
    for t in ('-Zthreads=2', '-Z threads=2'): run('build -v', t, without=['--jobs-frontend=8'], CARGO_TARGET_DIR='t7', RUSTFLAGS=t)  # and not with its older name
    run('build -v', '-Zinterface-hash', CARGO_TARGET_DIR='t5', CARGO_ENCODED_RUSTFLAGS=''); run('clippy', 'cargo clippy', fails=True); run('build', fails=True, BRR_BACKEND='LLVM')
    # What only prints something, as `cargo expand` does, changes nothing for the builds before and after it. `--print native-static-libs` compiles, too.
    P = dict(CARGO_TARGET_DIR='t11')
    for fresh in True, False:
        for what, want in ('-p a --lib -- -Zunpretty=expanded', 'pub fn inc('), ('-p b --lib -- -Zunpretty=mir', 'fn two() -> u32'), ('-p b --bin b -- -Zunpretty=expanded', 'fn main()'), ('-p m --lib -- -Zunpretty=expanded', 'pub fn three('), ('-p a --lib -- --print cfg', 'target_os="linux"'), ('-p a --lib -- --print native-static-libs', 'Finished'):
            if fresh: shutil.rmtree(d/'t11', ignore_errors=True)
            run('rustc ' + what, want, without=['error', 'wrapper:'], **P); run('run', '3 3\n', **P); edit('x + 2 }', 'x + 1 }'); run('rustc ' + what, want, without=['error', 'wrapper:'], **P); run('run', '2 3\n', **P); edit('x + 1 }', 'x + 2 }'); run('run', '3 3\n', **P)
    # Flags of the project count as with every Cargo: the first place that has some
    (d/'.cargo').mkdir(); config = d/'.cargo/config.toml'; own = '-Zinterface-hash'; T = dict(CARGO_TARGET_DIR='t10')
    config.write_text('[build]\nrustflags = ["--cfg", "from_build", "--jobs-frontend=3"]\n'); run('build -v', '--cfg from_build', '--jobs-frontend=3', own, without=['--jobs-frontend=8'], **T)
    config.write_text('[build]\nrustflags = ["--cfg", "from_build"]\n'); run('build -v', 'Compiling a ', '--cfg from_build', '--jobs-frontend=8', own, **T)
    config.write_text(config.read_text() + f'[target.{host}]\nrustflags = ["--cfg", "from_target"]\n'); run('build -v', 'Compiling a ', '--cfg from_target', own, **T); run('build -v', 'Fresh a ', without=['Compiling'], **T); run('build -v' + target, '--cfg from_target', own, **T)
    run('build -v', '--cfg from_user', own, without=['from_target', 'from_build'], RUSTFLAGS='--cfg from_user', **T); run('build -v', '--cfg from_encoded', own, without=['from_user', 'from_target'], RUSTFLAGS='--cfg from_user', CARGO_ENCODED_RUSTFLAGS='--cfg\x1ffrom_encoded', **T); shutil.rmtree(d/'.cargo')
    new = d/'new'; new.mkdir(); shutil.copy(BRR, new); [(new/n).symlink_to(OUT/n) for n in ('rustc', 'cargo')]  # the same compiler, built from other patches
    subprocess.run([OUT/'rustc/bin/rustc', '-O', '--edition=2024', '-o', new/'wrapper', pathlib.Path(__file__).parent.parent/'wrapper.rs'], env={**os.environ, 'BRR_ID': 'other'}, check=True)
    for t in '', target:
        env = dict(CARGO_TARGET_DIR='t6'); run('build -v' + t, 'Compiling m ', **env); run('build -v' + t, 'Fresh m ', 'Fresh a ', 'Fresh b ', without=['Compiling'], **env)
        run('build -v' + t, 'Compiling m ', 'Compiling a ', 'Compiling b ', without=['Fresh'], brr=new/'brr', **env); run('build -v' + t, 'Fresh b ', without=['Compiling'], brr=new/'brr', **env)
    states = {f.name.rsplit('-', 1)[1] for f in d.glob('t6/debug/incremental/a-*')}; bad += len(states) != 2; print('ok   ' if len(states) == 2 else 'WRONG', len(states), 'folders for the state of one crate after an update')
print(f'{count} commands, {bad} wrong'); sys.exit(bad > 0)
