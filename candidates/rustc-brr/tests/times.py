#!/usr/bin/env python3
"""Files that get a new time but keep their content, as when a branch is checked out and left again: times.py RUSTC CARGO WRAPPER   (env: FLAGS, CARGO_ARGS, TESTDIR as in edits.py)
Says for each step which crates have to be compiled and which must not. After each step, the program has to print what the sources say now, and a second build must have nothing to do."""
import os, pathlib, shutil, subprocess, sys, tempfile, time
RUSTC, CARGO, WRAPPER = (os.path.abspath(p) for p in sys.argv[1:4]); EXTRA = os.environ.get('CARGO_ARGS', '').split()
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO_PROFILE', 'CARGO_INCREMENTAL', 'BRR_'))}
def crate(name, deps='', more='', **files):
    return {f'{name}/Cargo.toml': f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2024"\n{more}[dependencies]\n' + ''.join(f'{d} = {{ path = "../{d}" }}\n' for d in deps), **{f'{name}/{f.replace("__", "/")}.rs': t for f, t in files.items()}}
# m is a macro that calls a. s has a build script. t is a library that nothing but the program uses, and u one that only t uses.
FILES = {'Cargo.toml': '[workspace]\nmembers = ["a", "m", "b", "s", "u", "t", "app"]\nresolver = "3"\n',
  **crate('a', src__lib='mod part;\npub fn text() -> String { format!("a{}", part::number()) }\n#[inline] pub fn seen() -> u32 { 1 }\n', src__part='pub fn number() -> u32 { 1 }\n'),
  **crate('m', 'a', '[lib]\nproc-macro = true\n', src__lib='use proc_macro::*;\n#[proc_macro] pub fn m(_: TokenStream) -> TokenStream { format!("{:?}", format!("m1{}", a::text())).parse().unwrap() }\n'),
  **crate('b', 'am', src__lib='pub fn text() -> String { format!("b1{}{}{}", a::text(), a::seen(), m::m!()) + include_str!("note.txt") }\n'), 'b/src/note.txt': 'n1',
  **crate('s', src__lib='pub const S: &str = env!("NOTE");\n', build='fn main() { println!("cargo:rerun-if-changed=build.rs\\ncargo:rustc-env=NOTE=s1"); }\n'),
  **crate('u', src__lib='pub fn number() -> usize { 1 + option_env!("WORD").map_or(0, str::len) }\n'),
  **crate('t', 'u', src__lib='pub fn text() -> &\'static str { let unused = u::number(); "t1" }\n'),
  **crate('app', 'bst', src__main='fn main() { println!("p1 {} {} {}", b::text(), s::S, t::text()); }\n#[test] fn works() { assert!(b::text().starts_with("b")); }\n')}
def say(a='1', macro='1', m='1', b='1', seen='1', note='n1', s='1', t='1', p='1'): return f'p{p} b{b}a{a}{seen}m{m}a{macro}{note} s{s} t{t}'
ALL = 'a m b s u t app'.split()
class Tree:
    def __init__(self, kind):
        self.w = pathlib.Path(tempfile.mkdtemp(dir=os.environ.get('TESTDIR'))); self.kind = kind; self.log = self.w/'log'
        for f, t in FILES.items(): (self.w/f).parent.mkdir(parents=True, exist_ok=True); (self.w/f).write_text(t)
        self.env = {**ENV, 'RUSTC': RUSTC, 'RUSTC_WRAPPER': WRAPPER, 'RUSTC_BOOTSTRAP': '1', 'BRR_LOG': str(self.log), 'CARGO_TARGET_DIR': str(self.w/'target'), 'RUSTFLAGS': f'-Clink-arg=-fuse-ld=mold -Lnative={self.w}/native ' + ENV.get('FLAGS', '')}
    def touch(self, *names):
        time.sleep(.02)
        for f in FILES:
            if f.endswith(('.rs', '.txt')) and (not names or f.split('/')[0] in names or f in names): os.utime(self.w/f)
    def edit(self, f, old, new):
        time.sleep(.02); t = (self.w/f).read_text(); assert t.count(old) == 1, (f, old); (self.w/f).write_text(t.replace(old, new))
    def cargo(self):
        self.log.write_text(''); p = subprocess.run([CARGO, *EXTRA, *self.kind.split(), '--offline'], cwd=self.w, env=self.env, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr; same, made = set(), {}
        for l in self.log.read_text().splitlines():
            word, name, *why = l.split(' ', 2); name = name.rsplit('-', 1)[0]
            if word == 'same': same.add(name)
            else: made[name] = ' '.join(why)
        return same, made, p.stderr
    def step(self, what, want, text):
        """want: the crates that have to be compiled. All others must not."""
        same, made, messages = self.cargo(); bad = []
        if set(made) != set(want.split()): bad.append(f'compiled {made}, not {want or "nothing"}')
        if ' warning: unused' not in ' ' + messages and 'unused variable' not in messages: bad.append('a warning is missing:\n' + messages)
        program = self.w/'target/debug/app'
        if 'build' in self.kind:
            out = subprocess.run([program], capture_output=True, text=True).stdout.strip(); now = program.stat().st_ino, program.stat().st_mtime_ns
            if out != text: bad.append(f'the program says {out!r}, not {text!r}')
        # The file system gives times that can be a few milliseconds behind the clock. A result with a time from the clock would be newer than what is built
        # from it right afterwards, and Cargo would build that again. The last change of the file itself is always a time of the file system.
        ahead = [p.name for p in (self.w/'target/debug').rglob('lib*') if p.suffix in ('.rmeta', '.rlib', '.so') and p.stat().st_mtime_ns > p.stat().st_ctime_ns]
        if ahead: bad.append(f'newer than the file system says: {ahead}')
        again = self.cargo()
        if again[0] or again[1]: bad.append(f'the next build is not empty: {again[:2]}')
        print(f'{"ok" if not bad else "BAD"}: {self.kind}: {what}: compiled {" ".join(sorted(made)) or "nothing"}, same {" ".join(sorted(same)) or "nothing"}' + ''.join('\n  ' + b for b in bad), flush=True); return len(bad)
    def fails(self, what):
        p = subprocess.run([CARGO, *EXTRA, *self.kind.split(), '--offline'], cwd=self.w, env=self.env, capture_output=True, text=True); bad = p.returncode == 0
        print(f'{"BAD" if bad else "ok"}: {self.kind}: {what}: the build fails', flush=True); return bad
    def program(self): return self.w/'target/debug/app'
def build(kind):
    t = Tree(kind); check = 'check' in kind; bad = t.step('from nothing', ' '.join(ALL), say())
    t.touch('a', 'm', 'b', 'u', 't', 'app'); bad += t.step('all files touched, except for the build script', '', say())
    t.touch('b/src/note.txt'); bad += t.step('an included file touched', '', say())
    t.touch(); bad += t.step('all files touched: what has a build script is made again', 's', say())
    t.edit('t/src/lib.rs', 't1', 't2'); t.touch('a', 'b'); bad += t.step('an edit of the same length in one, others touched', 't', say(t='2'))
    t.edit('b/src/note.txt', 'n1', 'n2'); bad += t.step('an edit of the same length in an included file', 'b', say(t='2', note='n2'))
    # The body of a function in a that nobody sees. The macro contains it, so the macro and who calls it are made again; so is the program.
    t.edit('a/src/part.rs', '{ 1 }', '{ 2 }'); bad += t.step('a function that only a macro runs', 'a m b app', say(t='2', note='n2', a='2', macro='2'))
    t.touch('m'); bad += t.step('the macro touched', '', say(t='2', note='n2', a='2', macro='2'))
    # b was made twice since then, so its result from the start is gone
    t.edit('a/src/part.rs', '{ 2 }', '{ 1 }'); t.edit('b/src/note.txt', 'n2', 'n1'); t.edit('t/src/lib.rs', 't2', 't1'); bad += t.step('everything as at first', 'b', say())
    t.edit('app/src/main.rs', 'p1', 'p2'); t.touch('a', 'b', 't'); bad += t.step('an edit in the program, others touched', 'app', say(p='2'))
    t.edit('app/src/main.rs', 'p2', 'p1'); bad += t.step('undone', '', say())
    t.edit('t/src/lib.rs', '"t1"', '"t1" + 1'); bad += t.fails('an error'); t.edit('t/src/lib.rs', '"t1" + 1', '"t1"'); bad += t.step('without the error', '', say())
    # t stays as it is, but has to be newer than u afterwards. Otherwise, Cargo asks for it again and again.
    t.edit('u/src/lib.rs', '{ 1 +', '{ 2 +'); bad += t.step('a function body below a library that stays', 'u', say()); t.edit('u/src/lib.rs', '{ 2 +', '{ 1 +'); bad += t.step('undone', '', say())
    t.env['WORD'] = 'x'; bad += t.step('a variable that the compiler has read', 'u', say()); del t.env['WORD']; bad += t.step('without it', '', say())
    # Two branches: another module in a, which generic code of b does not see, a type in t that the program does not use, and another text in b
    branch = [('a/src/lib.rs', 'mod part;', 'mod part;\npub mod more;'), ('t/src/lib.rs', 'pub fn', 'pub struct New;\npub fn'), ('b/src/lib.rs', 'b1', 'b2'), ('a/src/part.rs', '{ 1 }', '{ super::more::ONE + 2 }')]
    (t.w/'a/src/more.rs').write_text('pub const ONE: u32 = 1;\n')
    def switch(there):
        for f, old, new in branch: t.edit(f, *((old, new) if there else (new, old)))
    switch(True); bad += t.step('the other branch', 'a m b t app', say(b='2', a='3', macro='3')); switch(False); bad += t.step('back', '', say())
    switch(True); bad += t.step('there again', '', say(b='2', a='3', macro='3')); time.sleep(.02); (t.w/'a/src/more.rs').write_text('pub const ONE: u32 = 2;\n'); bad += t.step('an edit in the file that only this branch has', 'a m b app', say(b='2', a='4', macro='4'))
    # Now the last compilation of a has read another list of files than the result that comes back.
    switch(False); bad += t.step('back, for good', 'a m b app', say()); switch(True); bad += t.step('and there', '', say(b='2', a='4', macro='4'))
    time.sleep(.02); (t.w/'a/src/more.rs').write_text('pub const ONE: u32 = 3;\n'); bad += t.step('another edit in the file that only this branch has', 'a m b app', say(b='2', a='5', macro='5'))
    if kind == 'build':
        t.touch('app'); at = os.stat(t.program()).st_ino, t.program().read_bytes(); bad += t.step('the program touched', '', say(b='2', a='5', macro='5'))
        if (os.stat(t.program()).st_ino, t.program().read_bytes()) != at: bad += 1; print('BAD: the program was linked, although nothing below it has changed')
        for p in [t.program(), *(p for p in (t.w/'target/debug/deps').glob('app-*') if not p.suffix)]: p.unlink()
        bad += t.step('the program deleted', '', say(b='2', a='5', macro='5'))
        def native(n):  # a library that neither Cargo nor rustc knows, only the linker
            (t.w/'native').mkdir(exist_ok=True); (t.w/'native/x.c').write_text(f'int x(void) {{ return {n}; }}\n')
            for c in (['cc', '-fPIC', '-c', 'x.c'], ['ar', 'crs', 'libx.a', 'x.o']): subprocess.run(c, cwd=t.w/'native', check=True)
        native(1); t.edit('app/src/main.rs', 'fn main() { ', '#[link(name = "x")] unsafe extern "C" { safe fn x() -> i32; }\nfn main() { print!("x{} ", x()); '); bad += t.step('a library from elsewhere', 'app', 'x1 ' + say(b='2', a='5', macro='5'))
        native(2); t.touch('app'); bad += t.step('that library made again', '', 'x2 ' + say(b='2', a='5', macro='5'))
    shutil.rmtree(t.w); return bad
bad = sum(build(k) for k in ('build', 'check', 'test --no-run')) if not os.environ.get('ONLY') else build(os.environ['ONLY'])
print('all right' if not bad else f'{bad} bad'); sys.exit(bad > 0)
