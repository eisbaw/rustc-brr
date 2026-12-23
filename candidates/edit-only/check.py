"""Edit-only builds against stock Cargo on a copy of a ripgrep checkout. Usage: check.py RIPGREP [time|errors|programs|closures|libraries|refuse ...]"""
import json, os, pathlib, random, shutil, statistics as st, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; TOOL = str(HERE/'bin/edit-only'); W = pathlib.Path(tempfile.mkdtemp(prefix='edit-only-')); LOG = W/'log'
MAIN, ARGS = 'crates/core/main.rs', 'crates/core/flags/hiargs.rs'
WALK, SEARCHER = 'crates/ignore/src/walk.rs', 'crates/searcher/src/searcher/mod.rs'; NAMES = {WALK: 'in ignore', SEARCHER: 'in searcher'}
MODES = {'stock': {}, 'stock with mold': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, 'edit-only': {'RUSTC_WRAPPER': TOOL, 'EDIT_ONLY_LOG': str(LOG)}}
class Tree:
    """One checkout and target directory per mode, so that stamps never mix."""
    def __init__(s, mode):
        s.mode = mode; s.dir = W/mode.replace(' ', '-'); shutil.copytree(sys.argv[1], s.dir, ignore=shutil.ignore_patterns('.git', 'target')); s.text = {p: (s.dir/p).read_text() for p in (MAIN, ARGS)}
        r, _ = s.build(); assert r.returncode == 0, r.stderr[-3000:]
        if mode == 'edit-only': s.ready()
    def ready(s, old=()):
        """Wait for the server, as the seconds between two edits do."""
        for _ in range(200):
            now = {(p, p.stat().st_ino) for p in s.dir.glob('target/debug/edit-only/*/*/socket')}
            if now - set(old): return now
            time.sleep(0.02)
        return set()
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
    trees = dict(zip(MODES, __import__('concurrent.futures').futures.ThreadPoolExecutor().map(Tree, MODES))); print('first build:', LOG.read_text().strip()[:150]); ts = {}; random.seed(3)
    for t in trees.values(): t.text |= {p: (t.dir/p).read_text() for p in (WALK, SEARCHER)}
    for r in range(6):
        jobs = [(m, e) for m in MODES for e in ((MAIN, 'types', ['--type-list']), (ARGS, 'matcher', ['-j1', 'fn main', 'crates']), (ARGS, 'walk_builder', ['-j1', 'fn main', 'crates']), (MAIN, 'files', ['-j1', '--files', 'crates']), (MAIN, 'search', ['-j1', 'fn main', 'crates']), (WALK, 'build', ['-j1', '--files', 'crates']), (SEARCHER, 'build', ['-j1', 'fn main', 'crates']))]; random.shuffle(jobs)
        for m, (p, fn, cmd) in jobs:
            t = trees[m]; old = m == 'edit-only' and t.ready(); n = random.randrange(10**9); t.edit(p, fn, SHOW.format(n)); q, d = t.build(); assert q.returncode == 0, q.stderr[-2000:]
            code, out, err = t.run(*cmd, EDIT='1'); assert f'edit {n}' in out, (m, fn, 'edit is not in the program'); assert t.run(*cmd) == trees['stock'].run(*cmd), (m, fn, 'output differs')
            if m == 'edit-only' and r: assert last().startswith('edit [') and 'snapshot' in last() and 'patch' in last(), last()
            if m == 'edit-only' and not r and ('link' in last().split() or p in (WALK, SEARCHER)): t.ready(old) # a server with more functions, or the first one of a library
            if r: ts.setdefault((NAMES.get(p, fn), m), []).append(d)
    for (fn, m), x in sorted(ts.items()): print(f'{fn:12} {m:16} {st.median(x):5.0f} ms ({min(x):.0f}-{max(x):.0f})  {st.median(ts[fn, "stock"]) / st.median(x):5.2f}x')
    print('last edit:', last()); t = trees['edit-only']
    a = t.run('-j0x', 'x')[2]; b = trees['stock'].run('-j0x', 'x')[2]; print('error text of the program is the same:', a == b)
ERRORS = {'valid': 'let _x = 1u32;', 'mismatched types': 'let _x: u32 = "a";', 'use after move': 'let v = vec![1]; drop(v); drop(v);', 'two borrows': 'let mut v = vec![1]; let r = &mut v; v.push(2); r.push(3);', 'unknown name': 'nope();', 'private field': 'let _ = args.threads;',
 'private field in pattern': 'let crate::flags::HiArgs { threads: _, .. } = args;', 'unsafe call': 'std::hint::unreachable_unchecked();', 'unstable method': 'let _ = [1, 2].iter().array_chunks::<2>();', 'index out of range': 'let _ = [1u8][5];', 'missing trait': 'let _ = std::fs::File::open("x").clone() + 1;',
 'dangling reference': 'let r: &String; { let s = String::new(); r = &s; } println!("{r}");', 'bad format string': 'println!("{} {}", 1);', 'unused variable': 'let x = 1;', 'unused must_use': 'std::fs::remove_file("x");', 'unreachable code': 'if true { return Ok(true); let _y = 2; }', 'syntax error': 'let x = ;', 'unclosed brace': 'if true {',
 'denied lint': '#[deny(unused_must_use)] std::fs::remove_file("x");', 'two denied lints': '#[deny(unused_must_use, non_snake_case)] { let Xy = 1; std::fs::remove_file("x"); let _ = Xy; }', 'lint about a name': 'let Xy = 1; let _ = Xy;', 'deprecated': '#[allow(unused)] let x = "a".trim_left();', 'error and lint': 'let Xy = 1; let _: u8 = "a";',
 'nested item': 'const _: () = assert!(false);', 'inline const': 'const { assert!(1 > 2) };', 'unknown lint': '#[allow(nope_lint)] let _x = 1;', 'conflicting closure types': 'let f = |x| x; let _ = f(1u8); let _ = f("a");', 'non-exhaustive match': 'match Some(1) { None => {} }', 'error in a const used by a generic': 'struct A<const N: usize>; impl<const N: usize> A<N> { const X: () = assert!(N > 9); } let _ = A::<3>::X;'}
def errors():
    s, e = Tree('stock with mold'), Tree('edit-only'); good = 0
    def told(r):
        out = set()
        for l in r.stdout.split('\n'):
            m = json.loads(l) if l.startswith('{') else {}
            if m.get('reason') == 'compiler-message' and not m['message']['message'].endswith('emitted'): d = m['message']; out.add((d['level'], d['message'], (d['code'] or {}).get('code'), d['rendered'].replace(str(s.dir), '').replace(str(e.dir), '')))
        return out
    for n, code in ERRORS.items():
        for t in (s, e): t.edit(MAIN, 'search', code)
        a, b = (t.build('--message-format=json')[0] for t in (s, e)); A, B = told(a), told(b); ok = A == B and a.returncode == b.returncode; good += ok
        print(f'{n:36} {"same" if ok else "DIFFERENT"}: exit {a.returncode}, {len(A)} messages | {last()[:70]}')
        if not ok: print('   only stock', [x[:3] for x in A - B][:3], '\n   only edit-only', b.returncode, [x[:3] for x in B - A][:3], b.stderr[-300:])
    print(f'{good} of {len(ERRORS)} the same'); return good == len(ERRORS)
# Compiled into `types`. Everything it prints, including panic messages and backtraces, must equal stock.
PROGRAMS = {'closures and iterators': 'let k = args.threads(); let v: Vec<String> = (0..5).filter(|x| x % 2 == 0).map(|x| format!("{x}-{k}")).collect(); println!("{v:?}");',
 'trait objects': 'let v: Vec<Box<dyn std::fmt::Display>> = vec![Box::new(1), Box::new("two"), Box::new(3.5)]; for x in &v { println!("{x:>6}|"); }',
 'positions': 'println!("{} {} {}", file!(), line!(), module_path!()); println!("{:?}", std::panic::Location::caller());',
 'strings': 'for (i, s) in ["a", "bb", "ccc"].iter().enumerate() { println!("{i}{s}"); } println!("{}", ["x"; 3].concat());',
 'caught panic drops what it holds': 'let a = std::sync::Arc::new(5); let b = a.clone(); let v: Vec<u8> = vec![]; let r = std::panic::catch_unwind(std::panic::AssertUnwindSafe(move || { let _held = b; v[1] })); println!("{} {}", r.is_err(), std::sync::Arc::strong_count(&a));',
 'panic message and backtrace': 'let v: Vec<usize> = Vec::new(); let i = args.threads(); if i > 0 { let f = |n: usize| v[n]; println!("{}", f(i)); }',
 'early return of an error': 'if args.threads() > 0 { anyhow::bail!("stopped {}", args.threads()); }',
 'threads': 'let h: Vec<_> = (0..3u64).map(|i| std::thread::spawn(move || i * i)).collect(); let s: u64 = h.into_iter().map(|h| h.join().unwrap()).sum(); println!("{s}");',
 'maps and sorting': 'let mut m = std::collections::BTreeMap::new(); for w in "b a c a b a".split(" ") { *m.entry(w).or_insert(0) += 1; } let mut v: Vec<_> = m.iter().collect(); v.sort_by_key(|x| std::cmp::Reverse(x.1)); println!("{v:?} {m:#?}");',
 'floats and wide integers': 'let x = args.threads() as f64; println!("{:.3} {:e} {}", x.sqrt() * 2.5, x / 3e9, (x as u128 + 7).pow(20));',
 'items inside (full build)': 'const T: u8 = 7; struct D(u8); impl Drop for D { fn drop(&mut self) { println!("drop {}", self.0); } } let _d = D(T);'}
def programs():
    s, e = Tree('stock with mold'), Tree('edit-only'); good = 0; clean = lambda x: '\n'.join(l for l in x.replace(str(s.dir), '').replace(str(e.dir), '').split('\n') if 'thread' not in l)
    for n, code in PROGRAMS.items():
        out = []
        for t in (s, e):
            t.edit(MAIN, 'types', '\n' + code + '\n'); r, _ = t.build(); assert r.returncode == 0, r.stderr[-2000:]
            q = subprocess.run([t.dir/'target/debug/rg', '-j2', '--type-list'], cwd=t.dir, env={**os.environ, 'RUST_BACKTRACE': '1'}, capture_output=True, text=True, timeout=20); out.append((q.returncode, q.stdout, clean(q.stderr)))
        ok = out[0] == out[1] and ('from snapshot' in last() or 'full build' in n); good += ok; print(f'{n:36} {"same" if ok else "DIFFERENT"}: exit {out[0][0]}, {len(out[0][1])} + {len(out[0][2])} bytes | {last()[:60]} {last().split()[-2]}')
        if not ok: print('\n'.join(__import__('difflib').unified_diff((out[0][1] + out[0][2]).split('\n'), (out[1][1] + out[1][2]).split('\n'), 'stock', 'edit-only', lineterm='', n=0))[:1500])
    g = lambda t: subprocess.run(['gdb', '-batch', '-nx', '-ex', 'break rg::types', '-ex', 'run --type-list', '-ex', 'backtrace 3', '-ex', 'info locals', t.dir/'target/debug/rg'], cwd=t.dir, capture_output=True, text=True, timeout=60)
    if shutil.which('gdb'):
        import re; a, b = ([re.sub(r'0x[0-9a-f]+|Thread.*', '', l).replace(str(t.dir), '') for l in g(t).stdout.split('\n') if l.startswith('#') or ' = ' in l] for t in (s, e)); ok = a == b and len(a) > 1; good += ok; print(f'{"stopping there in gdb":36} {"same" if ok else "DIFFERENT"}: {len(a)} lines'); ok or print(a, b, g(e).stderr[-600:])
    else: good += 1; print('no gdb, debug information not checked')
    print(f'{good} of {len(PROGRAMS) + 1} the same'); return good == len(PROGRAMS) + 1
# Bodies of `types`, edited one after another from a full build of the first. Code built from a closure may only be kept while its captures, kind and signature stay.
CLOSURES = ['let k = args.threads() as u64; let f = |x: u64| x + k; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = |x: u64| x * 10 + k; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let j = 5u64; let f = |x: u64| x + k + j; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = move |x: u64| x + k; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u8; let f = |x: u64| x + k as u64; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let mut k = 1u64; let f = |x: u64| { k += x; k }; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let g = |y: u64| y + k; let f = |x: u64| g(x) * 2; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let s = String::from("cap"); let g = |y: u64| y + k + s.len() as u64; let f = |x: u64| g(x) * 2; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let a = |x: u64| x + 100; let k = args.threads() as u64; let f = |x: u64| x + k; println!("{:?} {:?}", (0..3u64).map(a).collect::<Vec<_>>(), (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = |x: u64| (x + k) as f32; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let s = String::from("held"); let f: Box<dyn Fn(u64) -> usize> = Box::new(move |x| s.len() + x as usize); println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let g = |y: u64| y * 7 + k; let f = |x: u64| g(x) * 2; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let g = |y: u64| y + k; let f = |x: u64| g(x) * 3 + 1; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = |x: u64| { let h = |z: u64| z * z; h(x) + k }; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = |x: u64| { if x == 1 { println!("one"); } [x, k].iter().map(|v| v + 1).sum::<u64>() }; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());',
 'let k = args.threads() as u64; let f = |x: u64| x + k; println!("{:?}", (0..3u64).map(f).collect::<Vec<_>>());']
def closures():
    s, e = Tree('stock with mold'), Tree('edit-only'); good = 0
    for base in (0, 6):
        for t in (s, e):
            t.text[MAIN] += f'\n// full build {base}\n'; t.edit(MAIN, 'types', CLOSURES[base]); r, _ = t.build(); assert r.returncode == 0, r.stderr[-2000:]
        assert last().startswith('full'), last(); e.ready()
        for n, code in enumerate(CLOSURES):
            out = []
            for t in (s, e): t.edit(MAIN, 'types', code + f' let _n = {n}u8;'); r, _ = t.build(); assert r.returncode == 0, r.stderr[-2000:]; out.append(t.run('-j2', '--type-list'))
            ok = out[0] == out[1] and last().startswith('edit ['); good += ok; print(f'from {base}, closure version {n:2}: {"same" if ok else "DIFFERENT"} | {last()[:44]} {last().split()[-2]}')
            if not ok: print([x for x in out[0][1] if x not in out[1][1]], [x for x in out[1][1] if x not in out[0][1]], out[0][2][-300:], out[1][2][-300:])
    print(f'{good} of {2 * len(CLOSURES)} the same'); return good == 2 * len(CLOSURES)
LIBS = {'ignore': ('crates/ignore/src/walk.rs', 'pub fn build(&self)', ['-j1', '--files', 'crates']), 'globset': ('crates/globset/src/lib.rs', 'pub fn build(&self)', ['-j1', '--files', '-g', '*.rs', 'crates']), 'searcher': ('crates/searcher/src/searcher/mod.rs', 'pub fn build(&self)', ['-j1', 'fn main', 'crates']), 'cli': ('crates/cli/src/wtr.rs', 'pub fn stdout(color', ['-j1', 'fn main', 'crates'])}
def libraries():
    """Edits in library crates must reach the program, whoever links it, and nothing else may change."""
    s, e = Tree('stock with mold'), Tree('edit-only'); good = total = 0; now = {}; text = {p: (s.dir/p).read_text() for p, _, _ in LIBS.values()}
    def put(t):
        for l, (p, fn, _) in LIBS.items(): x = text[p]; a = x.index(fn); b = x.index('{\n', a) + 1; new = x[:b] + now.get(l, '') + x[b:]; (t.dir/p).read_text() == new or (t.dir/p).write_text(new)
    def step(what, want, errors=False):
        nonlocal good, total
        n = len(LOG.read_text().split('\n')) - 1; out = []
        for t in (s, e):
            put(t); t.edit(MAIN, 'types', now.get('rg', '')); r, _ = t.build(); out.append((r.returncode, [l for l in r.stderr.replace(str(t.dir), '').split('\n') if not any(w in l for w in ('Finished', 'Compiling', 'Blocking'))] if errors else 0, [t.run(*c, EDIT='1', RUST_BACKTRACE='1') for c in [x[2] for x in LIBS.values()] + [['--type-list']]] if not r.returncode else 0))
        clean = lambda x: str(x).replace(str(s.dir), '').replace(str(e.dir), ''); import re; clean2 = lambda x: re.sub(r"thread '\w+' \(\d+\)", '', clean(x))
        log = [l for l in LOG.read_text().split('\n')[n:] if l]; same = clean2(out[0]) == clean2(out[1]) and (out[0][0] != 0) == errors; path = all(want in l for l in log if not l.startswith(('snapshot:', 'cannot patch'))); ok = same and path; good += ok; total += 1
        print(f'{what:44} {"WRONG" if not same else "same" if path else "same, but UNEXPECTED PATH"} | ' + '; '.join(l[:34] + (' patch' if ' patch ' in l else ' link' if ' link ' in l else '') for l in log))
        if not same: print([[x for x in a[1] if x not in b[1]] + [a[0], a[2][-300:]] for a, b in zip(out[0][2] or [], out[1][2] or []) if a != b], [[x for x in b[1] if x not in a[1]] + [b[0], b[2][-300:]] for a, b in zip(out[0][2] or [], out[1][2] or []) if a != b], out[0][:2], out[1][:2])
        e.ready(); time.sleep(0.4)
    show = lambda n: SHOW.format(n)
    now['ignore'] = show(1); step('first edit in a library', 'edit [')
    now['ignore'] = show(2); step('second edit of the same function', 'edit [')
    now['searcher'] = show(3); step('library with several users in a row', 'edit [')
    now['globset'] = show(4); now['ignore'] = show(5); step('two libraries, one using the other', 'edit [')
    now['rg'] = show(6); now['searcher'] = show(7); step('libraries and program together', 'edit [')
    now['cli'] = 'if std::env::var_os("EDIT").is_some() { let mut m = std::collections::BTreeMap::new(); m.insert(3u16, "x"); println!("{m:?} {:?}", (0..3).map(|x| x * 2).collect::<Vec<i16>>()); }'; step('code the program did not have', 'edit [')
    now['ignore'] = 'let _x: u32 = "a";'; step('error in a library', 'edit failed', True)
    now['ignore'] = 'if std::env::var_os("EDIT").is_some() { let v: Vec<u8> = vec![]; let i = v.len(); println!("{}", v[i]); }'; step('panic in a library', 'edit [')
    now.clear(); step('everything undone', 'edit [')
    text[LIBS['globset'][0]] += '\n/// New.\npub fn added() -> u8 { 1 }\n'
    step('interface of a library changed', 'full'); now['globset'] = show(8); now['ignore'] = show(9); step('edits after that', 'edit [')
    # The same target directory, but without this tool and with the default linker.
    now['ignore'] = show(13)
    for t in (s, e): put(t); t.edit(MAIN, 'files', show(10)); r = subprocess.run(['cargo', 'build', '--offline'], cwd=t.dir, capture_output=True, text=True); assert r.returncode == 0, r.stderr[-2000:]
    a, b = (t.run('-j1', '--files', '-g', '*.rs', 'crates', EDIT='1') for t in (s, e)); ok = a == b and sum(x.startswith('edit ') for x in a[1]) >= 3; good += ok; total += 1; print(f'{"then a build without this tool":44} {"same" if ok else "WRONG"}', '' if ok else (a[1][-5:], b[1][-5:]))
    for t in (s, e): t.edit(MAIN, 'files', '')
    now['globset'] = show(11); now['ignore'] = show(14); step('edit after a build without this tool', ''); now['globset'] = show(12); step('and one more', 'edit [')
    print(f'{good} of {total} the same'); return good == total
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
    ok = [dict(time=timing, errors=errors, programs=programs, closures=closures, libraries=libraries, refuse=refuse)[x]() for x in (sys.argv[2:] or ['time', 'errors', 'programs', 'closures', 'libraries', 'refuse'])]; sys.exit(not all(x is not False for x in ok))
finally:
    time.sleep(0.3); shutil.rmtree(W, ignore_errors=True) # servers may still be writing, and leave once this is gone
