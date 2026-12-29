#!/usr/bin/env python3
"""Programs that are linked with all sections (-Zlink-all-sections): sections.py RUSTC CARGO WRAPPER   (env: FLAGS with the linker, CARGO_ARGS, TESTDIR)
A section that nothing uses can need a symbol that does not exist: then the program has to be linked without it, also when the wrapper only links. Needs nm and readelf in PATH."""
import os, pathlib, re, subprocess, sys, tempfile
RUSTC, CARGO, WRAPPER = (os.path.abspath(p) for p in sys.argv[1:4]); FLAGS = os.environ['FLAGS'].split(); LINKER = [f for f in FLAGS if 'fuse-ld' in f]; wrong = 0
def check(name, ok, *said):
    global wrong; wrong += not ok; print('ok   ' if ok else 'WRONG', name, *([] if ok else said))
def run(*a, **k): return subprocess.run(a, capture_output=True, text=True, **k)
LIB = 'unsafe extern "C" { fn missing_symbol(); }\npub fn used() -> u32 { 1 }\npub fn unused() { UNUSED }\n'; BAD, GOOD = LIB.replace('UNUSED', 'unsafe { missing_symbol() }'), LIB.replace('UNUSED', 'used();')
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); (d/'m.rs').write_text('fn main() { println!("{}", l::used()) }\n')
    def link(name, lib, *flags, incremental=True, main=None):
        w = d/name; w.mkdir(exist_ok=True); (w/'l.rs').write_text(lib); env = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}
        r = run(RUSTC, '--edition=2024', '--crate-type=rlib', '-Ccodegen-units=1', '-Zcodegen-backend=cranelift', '-Adead_code', 'l.rs', cwd=w, env=env); assert r.returncode == 0, r.stderr
        if main: (w/'m.rs').write_text(main)
        r = run(RUSTC, '--edition=2024', '-Zcodegen-backend=cranelift', *LINKER, *(['-Cincremental=inc'] if incremental else []), *flags, '--extern=l=libl.rlib', '-o', 'm', 'm.rs' if main else '../m.rs', cwd=w, env=env)
        if r.returncode: return r, None, None
        p = run(w/'m'); assert (p.returncode, p.stdout) == (0, '1\n'), p
        return r, bool(re.search(r'l\w*6unused', run('nm', w/'m').stdout)), re.search(r'Build ID: (\w+)', run('readelf', '-n', w/'m').stdout)
    F = '-Zlink-all-sections'
    r, kept, a = link('a', GOOD, F); check('all sections are linked', r.returncode == 0 and kept and not r.stderr, r.stderr, kept)
    r, kept, b = link('a', GOOD, F); check('two programs never have the same build ID', bool(a and b and a[1] != b[1]) or not (a or b), a, b)
    r, kept, _ = link('b', GOOD); check('without the flag, unused sections are left out', r.returncode == 0 and not kept, r.stderr)
    r, kept, a = link('c', GOOD, F, incremental=False); _, _, b = link('c', GOOD, F, incremental=False); check('without incremental compilation, nothing changes', r.returncode == 0 and not kept and (a and a[1]) == (b and b[1]), r.stderr, kept, a, b)
    r, kept, _ = link('d', GOOD, F, '-Clink-dead-code=no'); check('-Clink-dead-code=no counts more', r.returncode == 0 and not kept, r.stderr)
    r, kept, _ = link('e', GOOD, F, '-Clink-arg=-Wl,--gc-sections'); check('so does an argument for the linker', r.returncode == 0 and not kept, r.stderr)
    r, kept, _ = link('f', BAD, F); check('an unused function that needs a missing symbol', r.returncode == 0 and not kept and not r.stderr, r.stderr[-600:], kept)
    r, _, _ = link('g', BAD, '-Clink-arg=-Wl,--no-gc-sections'); check('that would fail with all sections', r.returncode != 0 and 'missing_symbol' in r.stderr, r.stderr[-600:])
    said = [re.sub(r'rustc\w{6}|inc/\S+|m\.\w+\S*', '', link(n, BAD, *f, main='fn main() { l::unused() }\n')[0].stderr.replace(f'/{n}/', '/x/')) for n, f in (('h', [F]), ('i', []))]; check('a symbol that is really missing: the same message as without the flag', said[0] == said[1] and 'missing_symbol' in said[0], *said)
    # With Cargo: the wrapper only links when the library changes inside a function.
    w = d/'cargo'; [(w/n/'src').mkdir(parents=True) for n in 'lm']; (w/'Cargo.toml').write_text('[workspace]\nmembers = ["l", "m"]\nresolver = "2"\n'); log = d/'log'
    (w/'l/Cargo.toml').write_text('[package]\nname = "l"\nversion = "0.1.0"\nedition = "2024"\n'); (w/'m/Cargo.toml').write_text('[package]\nname = "m"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\nl = { path = "../l" }\n')
    (w/'m/src/main.rs').write_text((d/'m.rs').read_text()); env = {**os.environ, 'RUSTC': RUSTC, 'RUSTC_WRAPPER': WRAPPER, 'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': ' '.join([*(f for f in FLAGS if f != F), F]), 'BRR_LOG': str(log)}
    for order in ([BAD, BAD, GOOD, GOOD, BAD], [GOOD, GOOD, BAD, BAD, GOOD]):
        subprocess.run(['rm', '-rf', w/'target'], check=True); did = []
        for i, lib in enumerate(order):
            (w/'l/src/lib.rs').write_text(lib.replace('{ 1 }', f'{{ {i} }}')); log.unlink(missing_ok=True); r = run(CARGO, *os.environ.get('CARGO_ARGS', '').split(), 'build', cwd=w, env=env); p = run(w/'target/debug/m') if r.returncode == 0 else None
            did.append(next(iter(re.findall(r'^(\w+) m(?:-|\s|$)', log.read_text(), re.M)), 'not mentioned') if log.exists() else 'no log')  # newer versions of Cargo give programs no hash
            check(f'Cargo, version {i + 1} of the library, {"with" if lib == BAD else "without"} the missing symbol: {did[-1]}', bool(p) and p.stdout == f'{i}\n' and 'undefined' not in r.stderr, r.stderr[-900:], p)
        check('the wrapper only linked at least once', 'same' in did[1:], did)
print(f'{wrong} wrong'); sys.exit(wrong > 0)
