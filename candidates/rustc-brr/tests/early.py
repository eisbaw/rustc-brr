#!/usr/bin/env python3
"""Does -Zearly-start change what a build gives? early.py CARGO RUSTC [ROUNDS]
Two copies of a small workspace go through the same steps, one with the flag and one without. After each step, the program's output, Cargo's exit code
and its messages have to be the same, with -v also why something is built again (but not which file: if two have changed, Cargo names any of them). Then: files that are saved while Cargo plans, a Cargo that is killed,
two at the same time, copies of the workspace, and random edits. A script stands in for rustc, to stop at a chosen point and to count what is started.
If a step that should start something early does not, or a wrong process is taken over, the test fails too. With WRAPPER in the environment, Cargo calls rustc through it."""
import atexit, collections, os, pathlib, random, re, shutil, signal, subprocess, sys, tempfile, time
CARGO, RUSTC = map(os.path.abspath, sys.argv[1:3]); ROUNDS = int(sys.argv[3]) if len(sys.argv) > 3 else 40
FLAGS = [] if 'CONTROL' in os.environ else ['-Zearly-start']  # CONTROL=1: both sides without it, to see what differs by itself
SHIM = f'''#!/bin/sh
if [ "$1" = -vV ] && [ -e "$HOLD/plan" ]; then touch "$HOLD/planning"; while [ -e "$HOLD/plan" ]; do sleep .01; done; fi
case "$*" in *"--crate-name ___"*|-vV) ;; *--crate-name*) n=$(echo "$*" | sed 's/.*--crate-name \\([a-z_]*\\).*/\\1/'); echo "$n" >> "$HOLD/started"; while [ -e "$HOLD/$n" ]; do sleep .01; done;; esac
exec {RUSTC} "$@"
'''
FILES = {
  'Cargo.toml': '[workspace]\nmembers = ["app", "mid", "low", "side", "gen", "plain"]\nresolver = "3"\n',
  'app/Cargo.toml': '[package]\nname = "app"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\nmid = { path = "../mid" }\nside = { path = "../side" }\ngen = { path = "../gen" }\nplain = { path = "../plain" }\n',
  'app/src/main.rs': 'fn main() { println!("app 0 {} {} {} {}", mid::mid(), side::side(), r#gen::generated(), plain::plain()) }\n#[test] fn t() { assert!(mid::mid().len() > 0) }\n',
  'mid/Cargo.toml': '[package]\nname = "mid"\nversion = "0.1.0"\nedition = "2024"\n[features]\nmore = []\n[dependencies]\nlow = { path = "../low" }\n',
  'mid/src/lib.rs': 'pub mod part;\npub fn mid() -> String { format!("mid 0 {} {} {} {:?}", low::low(), part::part(), cfg!(feature = "more"), option_env!("COLOR")) }\n', 'mid/src/part.rs': 'pub fn part() -> u32 { 0 }\n',
  'low/Cargo.toml': '[package]\nname = "low"\nversion = "0.1.0"\nedition = "2024"\n', 'low/src/lib.rs': 'pub fn low() -> &\'static str { include_str!("text") }\n', 'low/src/text': 'low 0',
  'side/Cargo.toml': '[package]\nname = "side"\nversion = "0.1.0"\nedition = "2024"\n', 'side/src/lib.rs': 'pub fn side() -> &\'static str { "side 0" }\n',
  # Its build script does not say what it reads, so any edit in the package makes it run again.
  'plain/Cargo.toml': '[package]\nname = "plain"\nversion = "0.1.0"\nedition = "2024"\n', 'plain/build.rs': 'fn main() { println!("cargo::rustc-env=TWO=2") }\n', 'plain/src/lib.rs': 'pub fn plain() -> String { format!("plain 0 {}", env!("TWO")) }\n',
  'gen/Cargo.toml': '[package]\nname = "gen"\nversion = "0.1.0"\nedition = "2024"\n', 'gen/build.rs': 'fn main() { println!("cargo::rerun-if-changed=input"); let t = std::fs::read_to_string("input").unwrap(); std::fs::write(std::path::Path::new(&std::env::var("OUT_DIR").unwrap()).join("g.rs"), format!("pub const G: &str = {t:?};")).unwrap(); println!("cargo::rustc-env=ONE={t}") }\n',
  'gen/input': 'gen 0', 'gen/src/lib.rs': 'include!(concat!(env!("OUT_DIR"), "/g.rs"));\npub fn generated() -> String { format!("{G} {} lib 0", env!("ONE")) }\n',
}
top = pathlib.Path(tempfile.mkdtemp(prefix='early-', dir=os.environ.get('TESTDIR'))); (top/'rustc').write_text(SHIM); (top/'rustc').chmod(0o755); bad = steps = 0; early = collections.Counter()
signal.signal(signal.SIGINT, signal.default_int_handler)  # what a script starts in the background ignores it otherwise, and so would Cargo
all_ = []
@atexit.register
def end_all():
    for p in all_:
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    shutil.rmtree(top, ignore_errors=True)
class Side:
    def __init__(s, name, flags): s.d = top/name/'w'; s.hold = top/name/'hold'; s.flags = flags; s.hold.mkdir(parents=True); (top/name/'home').mkdir(); [s.write(f, t) for f, t in FILES.items()]
    def write(s, f, t): p = s.d/f; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t)
    def sub(s, f, a, b): t = (s.d/f).read_text(); n = re.sub(a, b, t); assert n != t, (f, a); s.write(f, n)
    def env(s, more): return {**{k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUST'))}, 'RUSTC': str(top/'rustc'), 'PATH': os.path.dirname(RUSTC) + ':' + os.environ['PATH'], 'HOLD': str(s.hold), 'CARGO_HOME': str(s.hold.parent/'home'), 'CARGO_LOG': 'cargo::compiler::early_start=debug', '__CARGO_TEST_CHANNEL_OVERRIDE_DO_NOT_USE_THIS': 'nightly', **({'RUSTC_WRAPPER': os.environ['WRAPPER']} if 'WRAPPER' in os.environ else {}), **more}
    def start(s, args=('build',), env={}): all_.append(subprocess.Popen([CARGO, *args, '--offline', '-v', *s.flags], cwd=s.d, env=s.env(env), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)); return all_[-1]
    def end(s, p):
        out, err = (x.replace(str(s.d.parent), '') for x in p.communicate(timeout=60)); mine = [l for l in err.split('\n') if 'compiler::early_start' in l]; s.log = [re.sub(r'.*early_start: ', '', l)[:90] for l in mine]
        lines = [re.sub(r'\d+(\.\d+)?s\b|\d+[mh]\b|\(\S* after last build at .*|\(\d+\.\d+s?, .*', '', re.sub(r'the file `(\w+)/[^`]*` (has changed|is missing)', r'a file of \1 has changed', l)).rstrip() for l in err.split('\n') if l not in mine and not l.lstrip().startswith(('Running', 'Finished'))]
        exe = s.d/'target/debug/app'; r = subprocess.run([exe], capture_output=True, text=True).stdout if p.returncode == 0 and exe.exists() else ''; return p.returncode, sorted(lines), re.sub(r'\d+\.\d+s', '', out), r
    def wait(s, what):
        end = time.time() + 60
        while not what(): assert time.time() < end, 'the test hangs'; time.sleep(.005)
    def started(s): f = s.hold/'started'; return f.read_text().split() if f.exists() else []
A, B = Side('without', []), Side('with', FLAGS); say = lambda l: 'early' if any(x.startswith('started early:') for x in l) and not any('in vain' in x for x in l) else 'in vain' if any('in vain' in x for x in l) else 'not early'
def compare(name, a, b, expect=None, program_only=False, fails=False):
    global bad, steps
    if (a[0] != 0) != fails: bad += 1; print(f'WRONG {name}: exit {a[0]} without the flag', *a[1], sep='\n    ')
    steps += 1; how = say(B.log); early[how] += 1; same = (a[0], a[3]) == (b[0], b[3]) if program_only else a == b
    if not same or FLAGS and expect and how != expect:
        bad += 1; print(f'WRONG {name}: {how}' + (f' instead of {expect}' if expect else '') + ('' if same else f'\n  without: {a}\n  with:    {b}'), *B.log, sep='\n    ')
def step(name, change=lambda s: None, expect=None, args=('build',), env={}, fails=False): [change(s) for s in (A, B)]; time.sleep(.02); compare(name, *(s.end(s.start(args, env)) for s in (A, B)), expect, fails=fails)
def edit(f, a, b): return lambda s: s.sub(f, a, b)
def both(*c): return lambda s: [x(s) for x in c]
num = iter(range(1, 10**6)); bump = {'low': lambda s, n: s.write('low/src/text', f'low {n}'), 'mid': lambda s, n: s.sub('mid/src/lib.rs', r'mid \d+', f'mid {n}'), 'part': lambda s, n: s.write('mid/src/part.rs', f'pub fn part() -> u32 {{ {n} }}\n'), 'side': lambda s, n: s.sub('side/src/lib.rs', r'side \d+', f'side {n}'),
  'app': lambda s, n: s.sub('app/src/main.rs', r'app \d+', f'app {n}'), 'gen': lambda s, n: s.sub('gen/src/lib.rs', r'lib \d+', f'lib {n}'), 'input': lambda s, n: s.write('gen/input', f'gen {n}'), 'plain': lambda s, n: s.sub('plain/src/lib.rs', r'plain \d+', f'plain {n}')}
def new(*what): n = next(num); return lambda s: [bump[w](s, n) for w in what]
step('first build', expect='not early'); step('nothing', expect='not early')
for w in ('low', 'mid', 'part', 'side', 'app', 'gen'): step(f'edit {w}', new(w), 'early')
step('two crates', new('side', 'low'), 'early'); step('a crate and one below', new('mid', 'low'), 'early'); step('all', new('low', 'mid', 'side', 'app', 'gen'), 'early')
step('input of a build script', new('input'), 'not early'); step('that and its crate', new('input', 'gen'), 'not early'); step('that and a crate above', new('input', 'app'), 'not early'); step('that and another crate', new('input', 'side'), 'early'); step('build script that names nothing', new('plain'), 'not early'); step('that and another crate', new('plain', 'low'), 'early')
step('build script', edit('gen/build.rs', 'fn main', '// 1\nfn main')); step('other crate', new('side'), 'early')
step('an error', edit('mid/src/part.rs', r'\{ \d+ \}', '{ "x" }'), 'early', fails=True); step('still', expect='early', fails=True); step('repaired', new('part')); step('and an edit', new('part'), 'early')
step('a warning', edit('side/src/lib.rs', r'\{ ', '{ let unused = 1; '), 'early'); step('shown again', expect='not early'); S = ('build', '--message-format=short'); step('same crate, other messages', new('side'), 'not early', args=S); step('again', new('side'), 'early', args=S); step('back', new('side'), 'in vain'); step('and forth', new('side'), 'in vain', args=S); step('no third time', new('side'), 'not early'); step('it would have been right', new('side'), 'early'); step('two in vain', new('side'), 'in vain', args=S); step('for a crate', new('side'), 'in vain'); step('not for others', new('mid'), 'early'); step('not this one', new('side'), 'not early'); step('without it', edit('side/src/lib.rs', 'let unused = 1; ', ''), 'early')
step('a feature', edit('app/Cargo.toml', '"../mid" }', '"../mid", features = ["more"] }'), 'not early'); step('a feature and an edit', both(edit('app/Cargo.toml', ', features = \\["more"\\]', ''), new('mid')), 'not early'); step('edit after that', new('mid'), 'early')
step('new file', both(edit('mid/src/lib.rs', '^', 'mod extra;\n'), lambda s: s.write('mid/src/extra.rs', '#[test] fn x() {}\n')), 'early'); step('edit it', edit('mid/src/extra.rs', 'x', 'y'), 'early'); step('file gone', both(edit('mid/src/lib.rs', 'mod extra;\n', ''), lambda s: (s.d/'mid/src/extra.rs').unlink()))
step('new dependency', both(edit('side/Cargo.toml', r'\Z', '\n[dependencies]\nlow = { path = "../low" }\n'), edit('side/src/lib.rs', '"side', 'low::low(); "side')), 'not early'); step('edit it', new('side'), 'early'); step('edit below', new('low'), 'early')
step('a variable', env={'COLOR': 'red'}); step('variable and edit', new('mid'), env={'COLOR': 'blue'}); step('flags', new('mid'), 'not early', env={'RUSTFLAGS': '--cfg other'}); step('flags and edit', new('mid'), 'early', env={'RUSTFLAGS': '--cfg other'}); step('without flags', new('mid'))
TESTS = 'test', '--lib', '--bins', '--tests'  # not those in the documentation, which need rustdoc
step('check', new('mid'), 'not early', args=('check',)); step('check, edit', new('mid'), 'early', args=('check',)); step('build', new('low')); step('test', new('mid'), args=TESTS); step('test, edit', new('mid'), args=TESTS); step('release', args=('build', '-r')); step('release, edit', new('low'), 'early', args=('build', '-r'))
def held(what, during, first=lambda s: None):
    """Cargo stops while it plans. Rustc is started early for WHAT, then DURING happens. FIRST: another change before that."""
    def go(s):
        first(s); s.hold.joinpath('plan').touch(); (s.d/'target/.rustc_info.json').unlink(missing_ok=True); (s.hold/'started').unlink(missing_ok=True); bump[what](s, n); time.sleep(.02); p = s.start(); s.wait((s.hold/'planning').exists)
        if s is B and FLAGS: s.wait(lambda: s.started())
        time.sleep(.3); during(s); (s.hold/'plan').unlink(); (s.hold/'planning').unlink(); return s.end(p)
    n = next(num); return [go(s) for s in (A, B)]
compare('nothing happens while Cargo plans', *held('mid', lambda s: None), 'early'); n = next(num); compare('saved while Cargo plans', *held('mid', lambda s: bump['mid'](s, n)), program_only=True); step('after that', expect='not early')
n = next(num); compare('other file saved while Cargo plans', *held('mid', lambda s: bump['part'](s, n)), program_only=True); n = next(num); compare('file below saved while Cargo plans', *held('mid', lambda s: bump['low'](s, n)), 'in vain', program_only=True); step('after that')
old = {}
def save(s): f = s.d/'mid/src/lib.rs'; s.end(s.start()); old[s] = f, f.read_text(), f.stat()
def back(s): f, text, st = old[s]; f.write_text(text); os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
def right(name, a, b): global bad; ok = b[3] == a[3]; bad += not ok; print(end='' if ok else f'WRONG {name}: {b[3]} instead of {a[3]}')
compare('changed back while Cargo plans', *held('mid', back, save), program_only=True); right('after that', *(s.end(s.start()) for s in (A, B)))  # with the flag, one more link
# What rustc reads and Cargo did not know of counts from the start of rustc on, which is earlier now. The next build has to notice.
n = next(num); held('mid', lambda s: s.write('mid/src/new.rs', f'pub const N: u32 = {n};'), lambda s: (s.write('mid/src/new.rs', 'pub const N: u32 = 0;'), s.sub('mid/src/lib.rs', r'^', 'mod new;\n'), s.sub('mid/src/lib.rs', 'part::part', 'new::N + part::part'))); right('after a new file was saved again', *(s.end(s.start()) for s in (A, B)))
def killed(sig, whole, restore, crate='mid', args=('build',)):
    """Cargo is stopped while the rustc that it started early runs. RESTORE: the file is again what it was, also its time. For `check`, the edit is one that
    its user does not compile with, and the user is edited after it."""
    n = next(num); r = []
    for s in (A, B):
        f = s.d/crate/('src/main.rs' if crate == 'app' else 'src/lib.rs'); s.end(s.start(args)); old = f.read_text(), f.stat(); (s.hold/'started').unlink(missing_ok=True); (s.hold/crate).touch(); bump[crate](s, n)
        if args == ('check',): s.sub(f.relative_to(s.d), 'fn mid', 'fn other')
        time.sleep(.02); p = s.start(args); s.wait(lambda: crate in s.started()); time.sleep(.05 if whole else 0)
        (os.killpg if whole else os.kill)(p.pid, sig); (s.hold/crate).unlink()
        if not whole: time.sleep(1.5)  # rustc lives on, and writes
        p.communicate()
        if restore: f.write_text(old[0]); os.utime(f, ns=(old[1].st_atime_ns, old[1].st_mtime_ns))
        elif args == ('check',): s.sub(f.relative_to(s.d), 'fn other', 'fn mid')
        if args == ('check',): bump['app'](s, n); time.sleep(.02)
        r.append(s.end(s.start(args)))
    compare(f'killed {sig.name} {whole} {restore} {crate} {args}', *r, program_only=True)
for sig in (signal.SIGKILL, signal.SIGINT):
    for whole in (True, False):
        for restore in (True, False): killed(sig, whole, restore); killed(sig, whole, restore, 'app'); killed(sig, whole, restore, args=('check',))
def twice():
    n = next(num); r = []
    for s in (A, B):
        s.end(s.start()); bump['mid'](s, n); time.sleep(.02); a = s.start(); b = s.start(('check',)); c = s.start(); r.append([s.end(p) for p in (a, b, c)][2])
    compare('three at once', *r, program_only=True)
for _ in range(5): twice()
def copied(name, args=('build',), **env):
    """The workspace is copied, or only its build directory if the environment names another one. What builds of the copy do must not change anything in the original."""
    global bad, steps; steps += 1; s = B; s.end(s.start(args)); s.hold.joinpath('started').unlink(missing_ok=True); own = s.d; seen = lambda: {str(f): (f.lstat().st_ino, f.lstat().st_mtime_ns, f.lstat().st_size) for f in (own/'target').rglob('*')}
    copy = own.parent/'copy'; shutil.copytree(own/'target' if env else own, copy, symlinks=True); env = {k: str(copy) for k in env}; n = next(num)
    try:
        if not env: s.d = copy
        first = s.end(s.start(args, env)); before = seen(); r = []
        for _ in range(3): bump['mid'](s, n); time.sleep(.02); r.append(s.end(s.start(args, env))); how = say(s.log); n = next(num)
        now = seen(); touched = sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k))
        ok = first[0] == 0 and all(x[0] == 0 for x in r) and not touched and (how == 'early' or not FLAGS); bad += not ok; print(end='' if ok else f'WRONG {name}: {[x[0] for x in (first, *r)]}, {how}, changed in the original: {touched[:6]}\n')
    finally: s.d = own; shutil.rmtree(copy, ignore_errors=True)
    n = next(num); [(bump['mid'](x, n), x.end(x.start())) for x in (A, B)]  # the sources of both sides are the same again
copied('a copy of the workspace'); copied('a copy of the workspace, check', ('check',)); copied('a copy of the build directory', CARGO_TARGET_DIR=True)
rnd = random.Random(int(os.environ.get('SEED', '1'))); before = early.copy()
for k in range(ROUNDS): w = rnd.sample(sorted(bump), rnd.choice((1, 1, 1, 2, 3))); a = rnd.choice((('build',),) * 5 + (('check',), ('build', '-p', 'app'))); step(f'random {k} {w} {a}', new(*w), args=a)
if FLAGS:  # each combination of settings has a plan of its own, but only the newest are kept
    for i in range(40): B.end(B.start(env={'CARGO_ANY': str(i)}))
    plans = len(list((B.d/'target/.early-start').iterdir()))
    if plans != 32: bad += 1; print(f'WRONG: {plans} plans are kept')
print(f'{steps} steps, {bad} wrong;', ', '.join(f'{c} {k}' for k, c in early.most_common()), '; in the random ones:', dict(early - before)); sys.exit(bad > 0)
