#!/usr/bin/env python3
"""Does -Zcritical-path start the unit first that the rest waits for, and does it do no harm? order.py CARGO RUSTC
A project with one slow build script that only the program needs, and many crates that many others need. Two jobs at a time.
CARGO_ARGS=-Zheadstart does it with early metadata; RUSTC has to be able to do that."""
import os, pathlib, re, subprocess, sys, tempfile, time
CARGO, RUSTC = (os.path.abspath(p) for p in sys.argv[1:3]); bad = 0
LOG = 'use std::io::Write; std::fs::File::options().append(true).create(true).open(std::env::var("SCRIPTS").unwrap()).unwrap().write_all(format!("{} ", env!("CARGO_PKG_NAME")).as_bytes()).unwrap();'  # the scripts write down in which order they start
def crate(name, deps=(), **files): return {f'{name}/Cargo.toml': f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\n' + ''.join(f'{d} = {{ path = "../{d}" }}\n' for d in deps), **{f'{name}/{f.replace("__", "/")}.rs': t for f, t in files.items()}}
wide = [f'w{i}' for i in range(12)]; FILES = {'Cargo.toml': '[workspace]\nmembers = ["*"]\nexclude = ["target", "home", "small"]\nresolver = "2"\n', **crate('slow', input='//', build='fn main() { ' + LOG + ' let old = std::path::Path::new(&std::env::var("OUT_DIR").unwrap()).join("old"); if !old.exists() { std::thread::sleep(std::time::Duration::from_millis(2500)) } std::fs::write(old, "").unwrap(); println!("cargo:rerun-if-changed=input.rs\\ncargo:rustc-env=X=1") }', src__lib='pub fn x() -> &\'static str { env!("X") }')}
for i, n in enumerate(wide): FILES |= crate(n, wide[max(0, i - 3):i], build='fn main() { ' + LOG + ' std::thread::sleep(std::time::Duration::from_millis(250)) }', src__lib=f'pub fn f() -> u32 {{ let unused = 1; {i} }}')
FILES |= {f'small/{f}': t for f, t in crate('tiny', src__lib='').items()} | {'small/Cargo.toml': '[workspace]\nmembers = ["*"]\nresolver = "2"\n'}
FILES |= crate('app', ['slow', *wide], src__main='fn main() { println!("{} {}", slow::x(), ' + ' + '.join(f'{n}::f()' for n in wide) + ') }')
def expect(what, ok, more=''):
    global bad
    if not ok: bad += 1
    print(f'{"ok   " if ok else "WRONG"} {what} {more}')
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d); home = d/'home'; home.mkdir()
    for f, t in FILES.items(): (d/f).parent.mkdir(parents=True, exist_ok=True); (d/f).write_text(t)
    def start(target, *flags, home=home, where=d):
        return subprocess.Popen([CARGO, 'build', '--offline', '-j2', *os.environ.get('CARGO_ARGS', '').split(), *flags], cwd=where, env={**os.environ, 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'CARGO_HOME': str(home), 'CARGO_TARGET_DIR': str(d/'target'/target), 'CARGO_TERM_COLOR': 'never', 'SCRIPTS': str(d/f'scripts-{target}')}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True), d/'target'/target
    def end(p):
        p, target = p; e = p.communicate()[1]; out = subprocess.run([target/'debug/app'], capture_output=True, text=True).stdout if not p.returncode else ''
        return p.returncode, out, sorted(re.findall(r'^warning: .*', e, re.M)), e
    def run(target, *flags, **k):
        """Which script was the slow one, counted from 0? And the result."""
        log = d/f'scripts-{target}'; log.unlink(missing_ok=True); r = end(start(target, *flags, **k)); names = log.read_text().split() if log.exists() else []; return names.index('slow') if 'slow' in names else None, r
    F = '-Zcritical-path'; before, want = run('before'); expect('a build without the flag', before > 3 and want[0] == 0 and want[1] == '1 66\n' and len(want[2]) > 1, f'{before} scripts before the slow one'); expect('no file without the flag', not (home/'.unit-times').exists())
    same = lambda r: r[:3] == want[:3]
    first, r = run('first', F); expect('no times yet: same result', same(r), f'{first} before it'); times = home/'.unit-times'; expect('times are kept', times.exists() and len(times.read_text().split('\n')) > 30, f'{len(times.read_text().split(chr(10))) - 1} lines')
    later, r = run('later', F); expect('with times: same result', same(r)); expect('the slow one comes first', later < 2, f'{later} before it')
    (d/'slow/input.rs').write_text('// new'); a = time.time(); again, r = run('later', F); expect('the slow script runs again and is fast', same(r) and again == 0, f'{time.time() - a:.2f} s'); later, r = run('after', F); expect('its first time is still known', same(r) and later < 2, f'{later} before it')
    keys = lambda: {l.split()[0] for l in times.read_text().split('\n')[:-1]}; long = start('long', F); time.sleep(.7); old = keys(); start('small', F, where=d/'small')[0].communicate(); more = keys(); r = end(long); expect('a short build during a long one: its times stay', same(r) and more > old and more <= keys(), f'{len(more - old)} new')
    t = times.read_text(); again, r = run('later', F); expect('nothing to do: times stay', again is None and times.read_text() == t and r[0] == 0)
    times.write_text('no times\n\0\xff 1 1\n' + t[:len(t) // 2]); _, r = run('damaged', F); expect('damaged file', same(r)); expect('repaired', all(re.fullmatch(r'[0-9a-f]{16} \d+ \d+', l) for l in times.read_text().split('\n')[:-1]))
    times.write_bytes(b'\xff\xfe' * 100); _, r = run('binary', F); expect('not even text', same(r))
    both = [start(f'both{i}', F) for i in range(2)]; rs = [end(p) for p in both]; expect('two at once', all(map(same, rs))); expect('no leftovers', [f.name for f in home.glob('.unit-times*')] == ['.unit-times'])
    os.remove(times); times.mkdir(); _, r = run('directory', F); expect('cannot be written', same(r)); expect('no leftovers', len(list(home.glob('.unit-times*'))) == 1); times.rmdir()
    for what, make in (('a pipe', os.mkfifo), ('a link to a directory', lambda f: f.symlink_to('/')), ('a link to nothing with two dots', lambda f: f.symlink_to('none/..')), ('an endless file', lambda f: f.symlink_to('/dev/zero'))):
        make(times); p = start(re.sub(r'\W', '-', what), F)
        try: p[0].wait(60); r = end(p); expect(f'{what} instead of the file', same(r) and 'panicked' not in r[3])
        except subprocess.TimeoutExpired: p[0].kill(); p[0].communicate(); expect(f'{what} instead of the file', False, 'hangs')
        times.unlink()
    (d/'w5/src/lib.rs').write_text('pub fn f() -> u32 { "no" }'); _, a = run('fails-before'); _, b = run('fails-after', F); m = lambda r: sorted(re.findall(r'^error.*', r[3], re.M)); expect('a crate with an error', a[0] == b[0] != 0 and m(a) == m(b), str(m(b)[:1]))
print(f'{bad} wrong'); sys.exit(bad > 0)
