#!/usr/bin/env python3
"""Does -Zparallel-parsing change anything? modules.py RUSTC [CRATES [SEED]]   (FLAGS: more options)
Makes random trees of modules in files, with all that the quick scan for modules could get wrong, and with errors and warnings in some files. Compiles each with and without the flag, and compares
the messages and their order, the list of files for Cargo, the expanded program, and the positions of tokens as numbers, which a macro reads. Fixed cases come first."""
import concurrent.futures, json, os, pathlib, random, re, subprocess, sys, tempfile
RUSTC = os.path.abspath(sys.argv[1]); CRATES, SEED = (int(a) for a in (sys.argv[2:] + ['300', '1'][len(sys.argv) - 2:])); FLAGS = [f for f in os.environ.get('FLAGS', '').split() if f != '-Zparallel-parsing' and not f.startswith('--jobs-frontend')]
ENV = {**os.environ, 'RUSTC_BOOTSTRAP': '1'}; ENV.pop('RUSTC_LOG', None)
MACRO = '''extern crate proc_macro; use proc_macro::*;
#[proc_macro] pub fn pos(_: TokenStream) -> TokenStream { format!("{:?}", format!("{:?}", Span::call_site())).parse().unwrap() }
#[proc_macro_attribute] pub fn same(_: TokenStream, i: TokenStream) -> TokenStream { i }
'''
# What can be in a file, with {n} for a number of its own. The second group makes messages.
GOOD = ['pub fn f{n}() -> &\'static str { m::pos!() }', 'pub struct S{n} { pub a: u8, b: [u8; { 3 }] }', '/// Text\npub const C{n}: &[&str] = &["mod x;", r#"mod y; "#, \'{\'.as_str_{n}()];'.replace(".as_str_{n}()", '.len_utf8_str()'), 'macro_rules! make{n} { ($($i:item)*) => { $($i)* } }',
  'pub enum E{n} { A = { mod inner { pub const X: isize = 1; } inner::X }, B }', 'pub fn g{n}<T: Into<[u8; { 1 + 1 }]>>(t: T) -> [u8; 2] { let x = |a: u8| { a }; x(1); t.into() }', '/* mod x; /* mod y; */ } */ pub static T{n}: char = \'}\';', 'pub fn größe{n}() {}',
  '#[doc = "mod z;"] #[allow(dead_code)] pub(crate) fn h{n}() { for _ in 0..1 { } }', 'pub use self::k{n}::{a{n}, b{n}}; mod k{n} { pub fn a{n}() {} pub fn b{n}() {} }', 'pub fn r#match{n}() { let r#type = 1; let _ = r#type; }', '#[m::same] mod attr{n} { pub fn x() {} }', '#[cfg(any())] fn never{n}( { } )'.replace('( { } )', '() { }')]
GOOD[2] = '/// Text\npub const C{n}: &[&str] = &["mod x;", r#"mod y; "#, "\\"{", "\\u{7b}"];'
BAD = ['fn e{n}( {', 'fn w{n}() { let unused = 1; }', 'pub fn t{n}() { let x: u8 = ""; }', 'pub fn q{n}() { if (true) { } }', 'const S{n}: &str = "\u202e";', 'fn u{n}() { let _ = 1 +; }', "const L{n}: char = 'ab';", '}', 'pub fn b{n}() { let _ = box 1; }', 'pub async gen fn a{n}() { yield 1; }', 'pub fn y{n}() { let x = 5 as usize < 4; }',
  'mod', '"unterminated', '/* unterminated', 'pub fn z{n}() { let _ = 0b12; }', 'static ⚠{n}: u8 = 1;', 'pub fn d{n}() { /// nothing\n }', 'struct P{n} { a: u8 b: u8 }', 'fn k{n}() { async move { } .await; }', 'auto trait A{n} {}', 'fn never{n}() -> ! { loop { break } }', 'use nothing{n}::x;', 'fn nested{n}() { ' + '(' * 40 + '1' + ')' * 40 + '; }', 'pub fn j{n}() { unsafe { } }', 'const N{n}: u8 = 1_u99;']
class Crate:
    def __init__(s, seed, bad):
        s.r = random.Random(seed); s.bad = bad; s.n = 0; s.files = {}; s.files['src/lib.rs'] = s.file('src', None, 0, True)
    def number(s): s.n += 1; return s.n
    def file(s, folder, below, depth, root=False):
        """The text of a file whose modules are in FOLDER, or in the folder BELOW it."""
        r = s.r; out = []
        if r.random() < .05: out.append('#!/usr/bin/env nothing')
        if r.random() < .1 and not root: out.append(r.choice(['#![cfg(all())]', '#![cfg(any())]', '#![allow(unused)]', '#![cfg_attr(all(), allow(unused))]', '//! Inner', '#![cfg(not(all()))]']))
        out += s.items(folder, below, depth, root); t = '\n'.join(out) + '\n'
        if r.random() < .05: t = t.replace('\n', '\r\n')
        if r.random() < .04: t = '\ufeff' + t
        return t
    def items(s, folder, below, depth, root=False):
        r = s.r; out = []
        for _ in range(r.randint(1, 5)):
            out.append(r.choice(GOOD).replace('{n}', str(s.number())))
            if s.bad and r.random() < .07: out.append(r.choice(BAD).replace('{n}', str(s.number())))
        for _ in range(r.randint(1 + 3 * root, 6) if depth < 4 and s.n < 120 else 0): out.insert(r.randint(0, len(out)), s.module(folder, below, depth))
        return out
    def module(s, folder, below, depth):
        r = s.r; n = s.number(); name = r.choice(['a{n}', 'b{n}', 'r#type{n}', 'c{n}'] + ['größe{n}'] * s.bad).replace('{n}', str(n)); plain = name.removeprefix('r#'); inside = f'{folder}/{below}' if below else folder; visible = r.choice(['', 'pub ', 'pub(crate) ', 'pub(in crate) '])
        if r.random() < .2:  # in the same file
            path = r.random() < .2; f = f'{folder}/p{n}' if path else f'{inside}/{plain}'
            return ('#[path = "p%d"] ' % n if path else r.choice(['', '#[cfg(all())] ', '#[allow(unused)] '])) + f'{visible}mod {name} {{\n' + '\n'.join(s.items(f, None, depth + 1)) + '\n}'
        kind = r.choice(['usual'] * 8 + ['mod.rs'] * 4 + ['path', 'cfg_attr path', 'not path', 'macro', 'absent', 'absent', 'macro absent', 'attribute', 'tool', 'both', 'missing', 'twice', 'odd space', 'block'])
        if kind in ('both', 'missing', 'twice') and (not s.bad or r.random() < .7): kind = 'usual'
        f, sub = f'{inside}/{plain}.rs', plain
        if kind == 'mod.rs': f, sub = f'{inside}/{plain}/mod.rs', None
        if 'path' in kind and kind != 'not path' or kind == 'twice' or kind == 'block': f, sub = f'{folder}/q{n}.rs', None
        text = s.file(f.rsplit('/', 1)[0], sub, depth + 1)
        if kind != 'missing' and not (kind == 'absent' and r.random() < .5): s.files[f] = text
        if kind == 'both': s.files[f'{inside}/{plain}/mod.rs'] = text
        attributes = r.choice(['', '', '', '#[cfg(debug_assertions)] ', '#[cfg(not(debug_assertions))] ' if kind == 'absent' else '', '#[allow(unused)]\n', '/// A module\n', '#[cfg(not(all(any(), feature = "x")))] ', '#[cfg(any(feature = "x", target_pointer_width = "64"))] ', '#[macro_use] ', '#[cfg_attr(any(), path = "nothing.rs")] ', '#[cfg(version("1.0"))] ' if s.bad else '', '#[cfg(true)] '])
        m = f'{visible}mod {name};'; q = f'q{n}.rs'
        return {'path': f'{attributes}#[path = "{q}"] {m}', 'cfg_attr path': f'{attributes}#[cfg_attr(all(), allow(unused), path = "{q}")] {m}', 'not path': f'#[cfg_attr(any(), path = "{q}")] {attributes}{m}', 'macro': f'macro_rules! id{n} {{ ($($t:tt)*) => {{ $($t)* }} }} id{n}! {{ {m} }}',
          'absent': r.choice(['#[cfg(any())] ', '#[cfg(feature = "none")] ', '#[cfg(all(all(), not(all())))] ', '#[cfg(false)] ', '#[cfg_attr(all(), cfg(any()))] ']) + attributes + m, 'macro absent': f'macro_rules! no{n} {{ ($($t:tt)*) => {{ }} }} no{n} ! ( {m} );', 'attribute': f'#[m::same] {attributes}mod {plain}_{n} {{ pub fn x() {{}} }} {m}', 'tool': f'{attributes}#[rustfmt::skip] {m}',
          'twice': f'#[path = "{q}"] {m}\n#[path = "{q}"] mod twice{n};', 'odd space': f'{attributes}{visible}/* ; */ mod // {{\n {name}\n;', 'block': f'pub fn block{n}() {{ #[path = "{q}"] mod {name}; }}'}.get(kind, attributes + m)
def fixed():
    """A list of (name, files)."""
    a = 'pub fn f() -> &\'static str { m::pos!() }\n'; deep = {'src/lib.rs': 'mod a;\n' + a}
    for i in range(30): deep['src/a' + '/a' * i + '.rs'] = 'pub mod a;\n' * (i < 29) + a
    return [('many files', {'src/lib.rs': ''.join(f'mod x{i};\n' for i in range(400)), **{f'src/x{i}.rs': a * (i % 7) + '\n' * i for i in range(400)}}), ('thirty deep', deep), ('contains itself', {'src/lib.rs': 'mod a;', 'src/a.rs': a + '#[path = "a.rs"] mod b;'}),
      ('contains the root', {'src/lib.rs': '#[path = "lib.rs"] mod a;'}), ('not UTF-8', {'src/lib.rs': 'mod a; mod b;', 'src/a.rs': b'fn a() { "\xff" }', 'src/b.rs': a}), ('a folder', {'src/lib.rs': 'mod a; mod b;', 'src/a.rs/x': '', 'src/b.rs': a}), ('empty files', {'src/lib.rs': 'mod a; mod b; mod c;', 'src/a.rs': '', 'src/b.rs': '\ufeff', 'src/c.rs': a}),
      ('errors in all', {'src/lib.rs': ''.join(f'mod x{i};\n' for i in range(40)), **{f'src/x{i}.rs': f'pub fn a{i}() {{ let x{i}: u8 = ""; }}\nfn b{i}() {{ let _ = 1 + ; }}\n' for i in range(40)}}), ('gates in all', {'src/lib.rs': ''.join(f'mod x{i};\n' for i in range(40)), **{f'src/x{i}.rs': f'pub fn a{i}() {{ let _: ! = loop {{}}; }}\npub auto trait B{i} {{}}\npub fn c{i}() {{ let _ = do yeet 1; }}' for i in range(40)}}),
      ('lints in all', {'src/lib.rs': '#![warn(keyword_idents, non_ascii_idents, confusable_idents, uncommon_codepoints)]\n' + ''.join(f'mod x{i};\n' for i in range(40)), **{f'src/x{i}.rs': f'pub fn gen{i}() {{ let gen = {i}; let _ = gen; }} pub fn о{i}() {{}} pub fn o{i}() {{}} pub const S: &str = "\u202e{i}";' for i in range(40)}})]
def run(w, *a): p = subprocess.run([RUSTC, *a], cwd=w, env=ENV, capture_output=True, text=True, errors='replace', timeout=240); return p.returncode, p.stdout, p.stderr
def unordered(line):
    """Messages about types come in any order with several threads, also without the flag, and the first of a kind has one more note."""
    if not line.startswith('{'): return line
    m = json.loads(line); m['children'] = [c for c in m['children'] if 'on by default' not in c['message']]; del m['rendered']; return json.dumps(m)
def compare(name, files, library):
    """Returns the number of files that came from other threads, and what differs."""
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        w = pathlib.Path(d)
        for f, t in files.items(): (w/f).parent.mkdir(parents=True, exist_ok=True); (w/f).write_bytes(t if isinstance(t, bytes) else t.encode())
        base = ['src/lib.rs', '--crate-type=lib', '--edition=2021', '--extern', f'm={library}', *FLAGS, '-Zspan-debug', '-Zincremental-info', '--error-format=json', '--json=diagnostic-rendered-ansi']; r = []; ahead = 0
        for flag in (['-Zthreads=8'], ['-Zthreads=8', '-Zparallel-parsing']):
            o = w/f'o{len(r)}'; o.mkdir(); got = []
            for more in (['--emit=metadata,dep-info', '--out-dir', 'OUT'], ['-Zunpretty=expanded'], ['-Zunpretty=ast-tree']):
                code, out, err = run(w, *base, *flag, *(o.name if m == 'OUT' else m for m in more)); lines = [l for l in err.splitlines() if not l.startswith('[incremental]')]
                if (m := re.search(r'files of modules: (\d+) of', err)): ahead = max(ahead, int(m[1]))
                if more[0].startswith('--emit'): lines = sorted(map(unordered, lines))
                got.append((code, re.sub(r'NodeId\(\d+\)|AttrId\(\d+\)|id: \d+', 'ID', out), lines))
            got.append([(f.name, f.read_text().replace(o.name, 'o')) for f in sorted(o.glob('*.d'))]); r.append(got)
        what = [n for n, a, b in zip(('metadata', 'expanded', 'syntax tree', 'list of files'), *r) if a != b]; crash = [n for n, a in zip('12', r) if any(x[0] not in (0, 1) for x in a[:3])]
        if what:
            i = next(i for i, (a, b) in enumerate(zip(*r)) if a != b); a, b = (str(x[i]) for x in r); k = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))); what.append(f'\n    without: ...{a[max(0, k - 200):k + 200]}\n    with:    ...{b[max(0, k - 200):k + 200]}')
            if keep := os.environ.get('KEEP'): subprocess.run(['cp', '-r', w, f'{keep}/{re.sub(chr(32), "-", name)}'])
        return ahead, r[0][0][0], what, crash
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    (pathlib.Path(d)/'m.rs').write_text(MACRO); p = run(d, '--crate-type=proc-macro', '--edition=2021', 'm.rs', '--crate-name=m'); assert p[0] == 0, p[2]; library = next(pathlib.Path(d).glob('libm.*'))
    cases = fixed() + [(f'random {SEED + i}', Crate(SEED + i, i % 2).files) for i in range(CRATES)]; bad = taken = total = failing = 0
    with concurrent.futures.ThreadPoolExecutor(max(2, os.cpu_count() // 4)) as pool:
        for (name, files), (ahead, code, what, crash) in zip(cases, pool.map(lambda c: compare(*c, library), cases)):
            taken += ahead; total += len(files) - 1; failing += code != 0; bad += bool(what or crash)
            if what or crash: print('WRONG', name, *what, *(f'crash in {c}' for c in crash), flush=True)
            elif not name.startswith('random'): print(f'{name}: same, {ahead} of {len(files) - 1} files from other threads')
print(f'{len(cases)} crates ({failing} with errors), {taken} of {total} files from other threads, {bad} wrong'); sys.exit(bad > 0 or taken < total // 4)
