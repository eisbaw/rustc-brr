#!/usr/bin/env python3
"""What others do with the files of a build must not end up in a wrong program, and nothing that is theirs may change: others.py RUSTC CARGO WRAPPER   (env: FLAGS, CARGO_ARGS, TESTDIR as in edits.py)
A program that links an object file of its user, a program with the name of a file that the wrapper keeps, builds that are stopped while a linker runs, a rustc that goes on after its Cargo was killed, a finished program that is changed in place, a linker that remembers its command,
and object files that rustc does not delete. After each build, the program has to print what the sources say now."""
import itertools, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, time
RUSTC, CARGO, WRAPPER = (os.path.abspath(p) for p in sys.argv[1:4]); EXTRA = os.environ.get('CARGO_ARGS', '').split(); LD = '-Clink-arg=-fuse-ld=mold '
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO_PROFILE', 'CARGO_INCREMENTAL', 'BRR_', 'CARGO_ENCODED'))}; signal.signal(signal.SIGINT, signal.default_int_handler)
bad = steps = 0
class Tree:
    """app calls lib. The linker is a script that waits while the file `slow` is there."""
    def __init__(self, name, app='app', build='', main='', args=('build',), flags='', **env):
        self.w = pathlib.Path(tempfile.mkdtemp(dir=os.environ.get('TESTDIR'))); self.name, self.app, self.args, self.main = name, app, args, main or f'fn main() {{ println!("P {{}}", low::f()); }}\n'
        package = '[package]\nname = "{}"\nversion = "0.1.0"\nedition = "2021"\n'; put = self.put
        put('Cargo.toml', package.format(app) + '[dependencies]\nlow = { path = "low" }\n[workspace]\n'); put('low/Cargo.toml', package.format('low')); put('low/src/lib.rs', 'pub fn f() -> i32 { 0 }\n'); put('src/main.rs', self.main.replace('P', 'p0', 1))
        put('cc', f'#!/bin/sh\nif [ -e {self.w}/slow ]; then touch {self.w}/linking; while [ -e {self.w}/slow ]; do sleep .02; done; fi\ncc "$@" || exit\nwhile [ -n "$LINGER" ] && [ -e "$LINGER" ]; do sleep .02; done\n'); (self.w/'cc').chmod(0o755)
        if build: put('build.rs', build)
        self.env = {**ENV, 'RUSTC': RUSTC, 'RUSTC_WRAPPER': WRAPPER, 'RUSTC_BOOTSTRAP': '1', 'BRR_LOG': str(self.w/'log'), 'CARGO_TARGET_DIR': str(self.w/'target'), 'RUSTFLAGS': f'-Clinker={self.w}/cc {LD}{ENV.get("FLAGS", "")} {flags}', **env}
    def put(self, f, text): time.sleep(.02); (self.w/f).parent.mkdir(parents=True, exist_ok=True); (self.w/f).write_text(text)
    def low(self, n): self.put('low/src/lib.rs', f'pub fn f() -> i32 {{ {n} }}\n')
    def prog(self, n): self.put('src/main.rs', self.main.replace('P', f'p{n}', 1))
    def start(self, **env): (self.w/'log').write_text(''); return subprocess.Popen([CARGO, *EXTRA, *self.args, '--offline'], cwd=self.w, env={**self.env, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    def exe(self): return self.w/'target'/('release' if '--release' in self.args else 'debug')/self.app
    def check(self, what, text, same=None):
        """same: whether the wrapper must have left out the compilation of the program, or must not have."""
        global bad, steps; steps += 1; p = self.start(); err = p.communicate(timeout=120)[1]; got = subprocess.run([self.exe()], capture_output=True, text=True).stdout.strip() if p.returncode == 0 else err[-1500:]
        log = [l for l in (' '.join((word, name.rsplit('-', 1)[0])) for word, name, *_ in map(str.split, (self.w/'log').read_text().splitlines())) if l.split()[1] == self.app]; wrong = [f'the program says {got!r}, not {text!r}'] * (got != text)
        if same is not None and log != [f'same {self.app}'] and same or same is False and any(l.startswith('same') for l in log): wrong.append(f'same should be {same}: {log}')
        bad += bool(wrong); print('ok   ' if not wrong else 'WRONG', f'{self.name}: {what}', *wrong, sep='\n      ' if wrong else ' ', flush=True)
    def expect(self, what, ok, why=''): global bad, steps; steps += 1; bad += not ok; print('ok   ' if ok else 'WRONG', f'{self.name}: {what}', '' if ok else why, flush=True)
    def stop(self, sig, whole):
        """Stops a build while the linker of the program runs."""
        (self.w/'linking').unlink(missing_ok=True); (self.w/'slow').touch(); p = self.start(); end = time.time() + 60
        while not (self.w/'linking').exists(): assert time.time() < end and p.poll() is None, 'no linker has run'; time.sleep(.01)
        (os.killpg if whole else os.kill)(p.pid, sig); time.sleep(.1); (self.w/'slow').unlink(); p.communicate(); time.sleep(.3)
    def done(self): shutil.rmtree(self.w, ignore_errors=True)
# An object file of the user has the name of one that the compiler makes itself.
t = Tree('object of the user', build='fn main() { println!("cargo:rustc-link-arg={}/symbols.o", std::env::var("CARGO_MANIFEST_DIR").unwrap()); println!("cargo:rerun-if-changed=build.rs"); }\n',
    main='extern "C" { fn from_c() -> i32; } fn main() { println!("P {} {}", low::f(), unsafe { from_c() }); }\n')
t.put('s.c', 'int from_c(void) { return 42; }\n'); subprocess.run(['cc', '-c', 's.c', '-o', 'symbols.o'], cwd=t.w, check=True); mine = (t.w/'symbols.o').read_bytes(); at = (t.w/'symbols.o').stat()
t.check('first build', 'p0 0 42'); t.low(1); t.check('edit in the library', 'p0 1 42', True); t.low(2); t.check('and once more', 'p0 2 42', True)
now = (t.w/'symbols.o').stat() if (t.w/'symbols.o').exists() else None; t.expect('it is still theirs', now and (now.st_ino, now.st_mtime_ns, now.st_nlink) == (at.st_ino, at.st_mtime_ns, 1) and (t.w/'symbols.o').read_bytes() == mine, now); t.done()
for name in 'command', 'link', 'record', 'd': # what the wrapper calls its own files
    t = Tree(f'a program called {name}', app=name); t.check('first build', 'p0 0'); t.low(1); t.check('edit in the library', 'p0 1', True); t.low(0); t.check('undone', 'p0 0', True); t.done()
for (inc, args), (sig, whole) in itertools.product([('0', ('build',)), ('1', ('build',)), ('0', ('build', '--release'))], [(signal.SIGINT, True), (signal.SIGKILL, True), (signal.SIGKILL, False)]):
    t = Tree(f'{sig.name} to {"all" if whole else "Cargo"}, incremental {inc}, {args[-1]}', args=args, CARGO_INCREMENTAL=inc); t.check('first build', 'p0 0')
    t.low(1); t.stop(sig, whole); t.prog(1); t.check('stopped after an edit in the library, then one in the program', 'p1 1'); t.prog(0); t.check('that undone', 'p0 1'); t.low(0); t.check('all undone', 'p0 0')
    t.prog(2); t.stop(sig, whole); t.low(3); t.check('stopped after an edit in the program, then one in the library', 'p2 3'); t.prog(0); t.check('that undone', 'p0 3'); t.prog(2); t.check('and back', 'p2 3'); t.done()
# Only Cargo is killed. Its rustc goes on after the next one has written its object files, and before that one's linker is done. Without incremental compilation, both use the same names.
# The constant takes a few seconds, after the last message of rustc: at the next one, it would notice that Cargo is gone. The compiler warns if a loop has more turns.
SLOW = 'const SLOW: u64 = { let (mut i, mut x) = (0u64, 1u64); while i < 900_000 { i += 1; ' + 'x = x ^ (i & 7); ' * 25 + '} x }; '
for inc, args in ('0', ('build',)), ('1', ('build',)), ('0', ('build', '--release')):
    t = Tree(f'an older rustc goes on, incremental {inc}, {args[-1]}', args=args, CARGO_INCREMENTAL=inc); t.check('first build', 'p0 0'); usual, same = t.main, None if '--release' in args else True
    def read(since): return any(f.stat().st_mtime > since for f in (t.w/'target').rglob('app*.d'))
    def runs(p):
        try: os.killpg(p.pid, 0); return True
        except ProcessLookupError: return False
    t.main = SLOW + usual.replace('println!(', 'println!("{}", SLOW); println!('); t.prog(2); since = time.time(); old = t.start(); end = since + 60
    while not read(since): assert time.time() < end and old.poll() is None, 'rustc has not read the program'; time.sleep(.01)
    time.sleep(.1); old.kill(); old.wait(); t.expect('it goes on', runs(old)); (t.w/'linger').touch(); t.main = usual; t.prog(3); new = t.start(LINGER=str(t.w/'linger'))
    while runs(old): assert time.time() < end, 'the older rustc does not end'; time.sleep(.01)
    (t.w/'linger').unlink(); err = new.communicate(timeout=60)[1]; t.expect('the newer one succeeds', new.returncode == 0, err)
    t.check('the program is the newer one', 'p3 0'); t.low(1); t.check('edit in the library', 'p3 1', same); t.low(2); t.check('and once more', 'p3 2', same); t.prog(4); t.check('edit in the program', 'p4 2'); t.done()
t = Tree('no leftovers'); t.check('first build', 'p0 0'); before = {f.relative_to(t.w) for f in t.w.rglob('*.o') if '.results' not in str(f) and 'incremental' not in str(f)}; t.low(1); t.check('edit in the library', 'p0 1', True)
left = {f.relative_to(t.w) for f in t.w.rglob('*.o') if '.results' not in str(f) and 'incremental' not in str(f)} - before; t.expect('no object files beside the program', not left and not [f for f in t.w.glob('target/**/rustc??????') if '.results' not in str(f)], left); t.done()
# A linker that patches its last output has to see the same command after an edit in the program, too. Only names that change with each rustc may differ.
t = Tree('the command', CARGO_INCREMENTAL='1'); t.put('cc', f'#!/bin/sh\necho "$*" > {t.w}/told\nexec cc "$@"\n'); fixed = lambda: [re.sub(r'/rustc[0-9A-Za-z]{6}(?=/)', '/rustc', w) for w in (t.w/'told').read_text().split() if not w.endswith('.rcgu.o')]
t.check('first build', 'p0 0'); first = fixed(); t.prog(1); t.check('edit in the program', 'p1 0', False); t.expect('is the same after that', fixed() == first, (first, fixed())); t.low(1); t.check('edit in the library', 'p1 1', True); t.expect('and after that', fixed() == first, (first, fixed())); t.done()
# Foreign bytes at the end, and others in the middle, with the same length. A linker that patches may lay out the program in another way, so only the change has to be gone.
t = Tree('the program is changed in place'); t.check('first build', 'p0 0')
with t.exe().open('ab') as f: f.write(b'CHANGED')
t.prog(0); t.check('only the time of a source is new', 'p0 0'); t.expect('the change is gone', b'CHANGED' not in t.exe().read_bytes(), 'it came back')
for i in 1, 2:
    old = t.exe().read_bytes(); assert b'p0 ' in old; time.sleep(.02)
    with t.exe().open('r+b') as f: f.write(old.replace(b'p0 ', b'XX '))
    t.low(i); t.check('changed in the middle, then an edit in the library', f'p0 {i}', True)
t.done()
for (flags, llvm), inc in itertools.product([('-Csave-temps', False), ('-Csplit-debuginfo=unpacked', True), ('-Csplit-debuginfo=unpacked -Zsplit-dwarf-kind=single', True)], '01'):
    t = Tree(f'{flags}, incremental {inc}', flags=flags, CARGO_INCREMENTAL=inc, CARGO_PROFILE_DEV_DEBUG='2'); t.check('first build', 'p0 0'); t.prog(1); t.check('edit in the program', 'p1 0'); t.prog(0); t.low(1); t.check('undone, and an edit in the library', 'p0 1')
    t.prog(1); t.check('and back', 'p1 1'); t.prog(0); t.low(0); t.check('all undone', 'p0 0'); t.done()
print(f'{steps} checks, {bad} wrong'); sys.exit(bad > 0)
