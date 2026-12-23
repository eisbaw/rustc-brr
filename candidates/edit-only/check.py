"""Edit-only builds against stock Cargo on a copy of a ripgrep checkout. Usage: check.py RIPGREP [time|errors|refuse ...]"""
import json, os, pathlib, random, shutil, statistics as st, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; TOOL = str(HERE/'bin/edit-only'); W = pathlib.Path(tempfile.mkdtemp(prefix='edit-only-')); LOG = W/'log'
MAIN, ARGS = 'crates/core/main.rs', 'crates/core/flags/hiargs.rs'
MODES = {'stock': {}, 'stock with mold': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, 'edit-only': {'RUSTC_WRAPPER': TOOL, 'EDIT_ONLY_LOG': str(LOG)}}
class Tree:
    """One checkout and target directory per mode, so that stamps never mix."""
    def __init__(s, mode):
        s.mode = mode; s.dir = W/mode.replace(' ', '-'); shutil.copytree(sys.argv[1], s.dir, ignore=shutil.ignore_patterns('.git', 'target')); s.text = {p: (s.dir/p).read_text() for p in (MAIN, ARGS)}
        r, _ = s.build(); assert r.returncode == 0, r.stderr[-3000:]
    def build(s, *extra):
        t = time.time(); r = subprocess.run(['cargo', 'build', '--offline', *extra], cwd=s.dir, env={**os.environ, **MODES[s.mode]}, capture_output=True, text=True, timeout=60); return r, (time.time() - t) * 1000
    def edit(s, path, fn, code):
        for p, x in s.text.items():
            if p == path: a = x.index(f'fn {fn}('); b = x.index('{\n', a) + 1; x = x[:b] + code + x[b:]
            if (s.dir/p).read_text() != x: (s.dir/p).write_text(x)
    def run(s, *a, **env): r = subprocess.run([s.dir/'target/debug/rg', *a], cwd=s.dir, env={**os.environ, **env}, capture_output=True, text=True, timeout=20); return r.returncode, sorted(r.stdout.split('\n')), r.stderr
def last(): return LOG.read_text().strip().split('\n')[-1]
SHOW = 'if std::env::var_os("EDIT").is_some() {{ println!("edit {{}}", {}u32); }}'
def timing():
    trees = {m: Tree(m) for m in MODES}; print('first build:', LOG.read_text().strip()[:150]); ts = {}; random.seed(3)
    for r in range(8):
        jobs = [(m, e) for m in MODES for e in ((MAIN, 'types', ['--type-list']), (ARGS, 'matcher', ['-j1', 'fn main', 'crates']), (MAIN, 'search', ['-j1', 'fn main', 'crates']))]; random.shuffle(jobs)
        for m, (p, fn, cmd) in jobs:
            t = trees[m]; n = random.randrange(10**9); t.edit(p, fn, SHOW.format(n)); q, d = t.build(); assert q.returncode == 0, q.stderr[-2000:]
            code, out, err = t.run(*cmd, EDIT='1'); assert f'edit {n}' in out, (m, fn, 'edit is not in the program'); assert t.run(*cmd) == trees['stock'].run(*cmd), (m, fn, 'output differs')
            if m == 'edit-only': assert last().startswith('edit ['), last()
            if r: ts.setdefault((fn, m), []).append(d)
    for (fn, m), x in sorted(ts.items()): print(f'{fn:8} {m:16} {st.median(x):5.0f} ms ({min(x):.0f}-{max(x):.0f})  {st.median(ts[fn, "stock"]) / st.median(x):5.2f}x')
    print('last edit:', last()); t = trees['edit-only']
    a = t.run('-j0x', 'x')[2]; b = trees['stock'].run('-j0x', 'x')[2]; print('error text of the program is the same:', a == b)
ERRORS = {'valid': 'let _x = 1u32;', 'mismatched types': 'let _x: u32 = "a";', 'use after move': 'let v = vec![1]; drop(v); drop(v);', 'two borrows': 'let mut v = vec![1]; let r = &mut v; v.push(2); r.push(3);', 'unknown name': 'nope();', 'private field': 'let _ = args.threads;',
 'private field in pattern': 'let crate::flags::HiArgs { threads: _, .. } = args;', 'unsafe call': 'std::hint::unreachable_unchecked();', 'unstable method': 'let _ = [1, 2].iter().array_chunks::<2>();', 'index out of range': 'let _ = [1u8][5];', 'missing trait': 'let _ = std::fs::File::open("x").clone() + 1;',
 'dangling reference': 'let r: &String; { let s = String::new(); r = &s; } println!("{r}");', 'bad format string': 'println!("{} {}", 1);', 'unused variable': 'let x = 1;', 'unused must_use': 'std::fs::remove_file("x");', 'unreachable code': 'if true { return Ok(true); let _y = 2; }', 'syntax error': 'let x = ;', 'unclosed brace': 'if true {',
 'nested item': 'const _: () = assert!(false);', 'inline const': 'const { assert!(1 > 2) };', 'unknown lint': '#[allow(nope_lint)] let _x = 1;', 'conflicting closure types': 'let f = |x| x; let _ = f(1u8); let _ = f("a");', 'non-exhaustive match': 'match Some(1) { None => {} }', 'error in a const used by a generic': 'struct A<const N: usize>; impl<const N: usize> A<N> { const X: () = assert!(N > 9); } let _ = A::<3>::X;'}
def errors():
    s, e = Tree('stock with mold'), Tree('edit-only'); good = 0
    def told(r):
        out = set()
        for l in r.stdout.split('\n'):
            m = json.loads(l) if l.startswith('{') else {}
            if m.get('reason') == 'compiler-message' and m['message']['spans']: d = m['message']; out.add((d['level'], d['message'], (d['code'] or {}).get('code'), d['rendered'].replace(str(s.dir), '').replace(str(e.dir), '')))
        return out
    for n, code in ERRORS.items():
        for t in (s, e): t.edit(MAIN, 'search', code)
        a, b = (t.build('--message-format=json')[0] for t in (s, e)); A, B = told(a), told(b); ok = A == B and a.returncode == b.returncode; good += ok
        print(f'{n:36} {"same" if ok else "DIFFERENT"}: exit {a.returncode}, {len(A)} messages | {last()[:70]}')
        if not ok: print('   only stock', [x[:3] for x in A - B][:3], '\n   only edit-only', b.returncode, [x[:3] for x in B - A][:3], b.stderr[-300:])
    print(f'{good} of {len(ERRORS)} the same'); return good == len(ERRORS)
def refuse():
    """Changes outside plain bodies, and state that went stale, must end in a full build with the right program."""
    e = Tree('edit-only'); m = e.dir/MAIN; clean = e.text[MAIN]; good = True
    def step(what, want, act):
        nonlocal good
        act(); r, _ = e.build(); l = last(); ok = r.returncode == 0 and l.startswith(want); good &= ok; print(f'{what:44} {"ok" if ok else "WRONG"} | {l[:110]}', '' if ok else r.stderr[-300:])
    step('plain edit', 'edit', lambda: e.edit(MAIN, 'types', SHOW.format(1)))
    step('second function edited as well', 'edit ["files", "types"]', lambda: m.write_text((lambda x: x[:x.index('{\n', x.index('fn files(')) + 1] + SHOW.format(2) + x[x.index('{\n', x.index('fn files(')) + 1:])(m.read_text())))
    both = 'edit 2' in e.run('-j1', '--files', 'crates', EDIT='1')[1] and 'edit 1' in e.run('--type-list', EDIT='1')[1]; good &= both; print('   both edits run:', both)
    step('first edit undone', 'edit ["files"]', lambda: m.write_text((lambda x: x[:x.index('{\n', x.index('fn files(')) + 1] + SHOW.format(3) + x[x.index('{\n', x.index('fn files(')) + 1:])(clean)))
    gone = 'edit 1' not in e.run('--type-list', EDIT='1')[1] and 'edit 3' in e.run('-j1', '--files', 'crates', EDIT='1')[1]; good &= gone; print('   undone edit is gone and the other is new:', gone)
    m.write_text(clean.replace('fn eprint_nothing_searched() {', 'fn eprint_nothing_searched( {')); r, _ = e.build(); print('   broken signature fails:', r.returncode != 0, '|', last()[:60]); good &= r.returncode != 0
    step('plain edit after the failed build', 'edit', lambda: e.edit(MAIN, 'types', SHOW.format(4)))
    step('signature changed', 'full', lambda: m.write_text(clean.replace('fn eprint_nothing_searched() {', 'fn eprint_nothing_searched() -> () {')))
    step('plain edit after that', 'edit', lambda: m.write_text(m.read_text().replace('fn eprint_nothing_searched() -> () {', 'fn eprint_nothing_searched() -> () { let _a = 1;')))
    step('new function', 'full', lambda: m.write_text(clean + '\n#[allow(dead_code)]\nfn added() {}\n'))
    step('generic function edited', 'full', lambda: m.write_text((lambda x: x[:x.index('{\n', x.index('fn print_stats<')) + 1] + ' let _q = 1; ' + x[x.index('{\n', x.index('fn print_stats<')) + 1:])(clean)))
    step('dependency edited', 'full', lambda: (e.dir/'crates/matcher/src/lib.rs').write_text((e.dir/'crates/matcher/src/lib.rs').read_text() + '\n// changed\n'))
    print('all as expected' if good else 'SOME WRONG'); return good
try:
    ok = [dict(time=timing, errors=errors, refuse=refuse)[x]() for x in (sys.argv[2:] or ['time', 'errors', 'refuse'])]; sys.exit(not all(x is not False for x in ok))
finally: shutil.rmtree(W)
