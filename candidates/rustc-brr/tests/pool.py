#!/usr/bin/env python3
"""pool.py CARGO RUSTC: Cargo makes a pool of memory for its compilers (-Zmemory-pool), memory.py is about how they use it. Needs a compiler with jemalloc, and 2 GB of free memory.
Only builds that compile more than two units for each job for the first time have a pool, so with -j2 it takes five. The compilers get the same pool within a build and use it, build scripts do not hear of it, nothing about it is recorded, and programs started by cargo run and cargo test run without it being in memory."""
import os, pathlib, resource, shutil, subprocess, sys, tempfile
CARGO, RUSTC = (str(pathlib.Path(a).resolve()) for a in sys.argv[1:3]); FLAGS = [*os.environ.get('CARGO_ARGS', '-Zheadstart -Zearly-start').split()]; bad = checks = 0
WRAPPER = '''#!%s
import os, struct, subprocess, sys
place = os.environ.get('BRR_MEMORY', ''); served = 0
if place:  # as if all of it were in huge pages, as no other ones are used
    with open(place.rpartition(':')[0], 'r+b') as f: os.pwrite(f.fileno(), b'\\1' * (os.fstat(f.fileno()).st_size >> 21), 56)
r = subprocess.run(sys.argv[1:]).returncode
if place:
    with open(place.rpartition(':')[0], 'rb') as f: served = struct.unpack('<Q', os.pread(f.fileno(), 8, 32))[0]
if '--crate-name' in sys.argv and '___' not in sys.argv:  # Cargo's questions about the compiler do not count
    with open(os.environ['SEEN'], 'a') as f: f.write(f'{place or "none"} {served}\\n')
sys.exit(r)
''' % sys.executable
# Which descriptors of a process are the pool; and the environment
LOOK = '''fn pools(p: &str) -> usize { std::fs::read_dir(format!("/proc/{p}/fd")).unwrap().filter_map(|f| std::fs::read_link(f.unwrap().path()).ok()).filter(|l| l.to_string_lossy().contains("memory of compilers")).count() }
fn seen() -> String { let parent = std::os::unix::process::parent_id().to_string(); format!("own {} parent {} told {}", pools("self"), pools(&parent), std::env::var_os("BRR_MEMORY").is_some()) }
'''
def check(name, good, *seen):
    global bad, checks; checks += 1
    if not good: bad += 1; print(f'WRONG {name}:', *seen)
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    d = pathlib.Path(tmp); (d/'wrapper').write_text(WRAPPER); (d/'wrapper').chmod(0o755); names = [f'm{i}' for i in range(6)]
    for i, n in enumerate(names):
        p = d/n; (p/'src').mkdir(parents=True); deps = ''.join(f'{m} = {{ path = "../{m}" }}\n' for m in names[:i][-2:]); (p/'Cargo.toml').write_text(f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\n{deps}')
        (p/'src/lib.rs').write_text(''.join(f'pub fn f{k}(x: &[u64]) -> Vec<String> {{ x.iter().map(|v| format!("{{v}} {k}")).collect() }}\n' for k in range(60)))
    (d/'m5/src/main.rs').write_text(LOOK + 'fn main() { println!("{}", seen()) }\n#[test] fn t() { println!("{}", seen()) }\n'); (d/'m5/build.rs').write_text(LOOK + 'fn main() { std::fs::write(std::env::var("SCRIPT").unwrap(), seen()).unwrap(); println!("cargo::rerun-if-changed=build.rs") }\n')
    (d/'Cargo.toml').write_text('[workspace]\nresolver = "2"\nmembers = ["m*"]\n')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUSTC', 'BRR_', 'MAKEFLAGS'))} | {'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'RUSTC_WRAPPER': str(d/'wrapper'), 'SEEN': str(d/'seen'), 'SCRIPT': str(d/'script'), 'CARGO_HOME': str(d/'home'), 'CARGO_TARGET_DIR': str(d/'target')}
    def change(n, f='src/lib.rs', i=[0]): i[0] += 1; (d/n/f).write_text((d/n/f).read_text() + f'pub fn new{i[0]}() {{}}\n')
    def new(): shutil.rmtree(d/'target')
    def cargo(*args, flag=('-Zmemory-pool',), jobs='-j2', limit=None):
        (d/'seen').unlink(missing_ok=True); r = subprocess.run([CARGO, *flag, *FLAGS, args[0], jobs, '--offline', *args[1:]], cwd=d, env=env, capture_output=True, text=True, preexec_fn=limit and (lambda: resource.setrlimit(*limit))); s = [l.rsplit(' ', 1) for l in ((d/'seen').read_text().splitlines() if (d/'seen').exists() else [])]
        if r.returncode: check(f'cargo {args}', False, r.stderr[-1500:])
        return [(p, int(n)) for p, n in s if p != 'none'], [p for p, n in s if p == 'none'], r
    with_pool, without, r = cargo('build'); places = {p for p, _ in with_pool}
    check('all compilers of a build have the same pool', len(places) == 1 and len(with_pool) >= 8, places, len(with_pool)); check('they use it', max([n for _, n in with_pool] or [0]) > 50 << 20, with_pool)
    path = next(iter(places), ':').rpartition(':')[0]; check('it is gone after the build', path and not os.path.exists(path), path); check('build script', (d/'script').read_text().split()[:2] == ['own', '0'] and 'told false' in (d/'script').read_text(), (d/'script').read_text())
    said = [str(f.relative_to(d)) for f in [*(d/'target').rglob('*'), *(d/'home').rglob('*')] if f.is_file() and (b'BRR_MEMORY' in (b := f.read_bytes()) or path.encode() in b) and f.suffix in ('', '.json', '.d', '.txt') and f.name not in ('m5', 'build-script-build') and not f.name.startswith(('m5-', 'build_script_build'))]; check('nothing about it is recorded', not said, said)
    again, none, r = cargo('build'); check('nothing is compiled the second time', not again and not none, again)
    for i in range(2):  # the second time, the compiler may start early
        change('m5', 'src/main.rs'); some, none, r = cargo('build'); check('no pool for one compiler', none and not some, some)
        change('m0'); some, none, r = cargo('build'); check('no pool if all is compiled again', len(none) >= 7 and not some, some)
        new(); again, none, r = cargo('build'); check('another build has another pool', len({p for p, _ in again}) == 1 and len(again) >= 8 and not none and not places & {p for p, _ in again} and max(n for _, n in again) > 50 << 20, again, none, places)
    new(); some, none, r = cargo('build', jobs='-j20'); check('no pool for fewer compilers than jobs', len(none) >= 8 and not some, some)
    for name, limit in (('files', (resource.RLIMIT_FSIZE, (400 << 20, resource.RLIM_INFINITY))), ('addresses', (resource.RLIMIT_AS, (32 << 30, resource.RLIM_INFINITY)))): new(); some, none, r = cargo('build', limit=limit); check(f'no pool with a limit for {name}', len(none) >= 8 and not some and r.returncode == 0, some)
    new(); used, none, r = cargo('run', '-q', '-p', 'm5'); check('cargo run', used and r.stdout.startswith('own 0 ') and 'told false' in r.stdout, len(used), r.stdout)
    f = os.memfd_create('memory of compilers', 0); r = subprocess.run([d/'target/debug/m5'], env={**env, 'BRR_MEMORY': 'x'}, pass_fds=[f], capture_output=True, text=True); os.close(f); check('the program would see it', r.stdout.startswith('own 1 parent 1 told true'), r.stdout)
    new(); used, none, r = cargo('test', '-p', 'm5', '--bin', 'm5', '--', '--nocapture'); check('cargo test', used and 'own 0 parent 0 told false' in r.stdout, len(used), r.stdout[-300:])
    new(); used, none, r = cargo('build', flag=()); check('without -Zmemory-pool', none and not used, used)
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
