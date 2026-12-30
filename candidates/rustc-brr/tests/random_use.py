#!/usr/bin/env python3
"""Somebody works with brr: edits, errors, corrections, interruptions, in any order. Each build has to end as the sources say, and the program has to print what they say.
random_use.py OUT SEEDS [FIRST [STEPS]]"""
import collections, copy, json, os, pathlib, random, re, signal, subprocess, sys, tempfile, time
OUT = os.path.abspath(sys.argv[1]); N = int(sys.argv[2]); FIRST = int(sys.argv[3]) if len(sys.argv) > 3 else 0; STEPS = int(sys.argv[4]) if len(sys.argv) > 4 else 14
ERRORS = {'type': 'fn e() -> u32 { "no" }', 'lint': '#[deny(unused_variables)]\npub fn e() { let wrong = 1; }', 'syntax': 'fn e( {', 'name': 'use nothing::here;', 'borrow': 'pub fn e() -> usize { let s = String::new(); drop(s); s.len() }', 'signature': 'pub fn e(x: Missing) {}'}
class Crate:
    def __init__(s, n, deps, r): s.n, s.deps, s.k, s.g, s.m, s.c, s.f, s.lines, s.error, s.warns, s.body, s.data, s.mod, s.trait = n, deps, r.randint(0, 99), r.randint(0, 99), r.randint(0, 99), r.randint(0, 99), r.randint(0, 99), 0, None, False, r.choice([0, 0, 40, 200]), r.choice([None, None, r.randint(0, 99)]), r.choice([None, r.randint(0, 99)]), r.randint(0, 99)
    def text(s):
        t = '\n' * s.lines + f'pub mod part;\npub const C: u32 = {s.c}{"".join(f" + {d}::C" for d in s.deps)};\n'
        t += f'pub fn v() -> u32 {{ {s.k}{"".join(f" + {d}::v()" for d in s.deps)} }}\n#[inline] pub fn i(x: u32) -> u32 {{ x + {s.g} }}\n'
        t += f'pub fn g<T: Into<u32>>(t: T) -> u32 {{ let x: u32 = t.into(); x + {s.g}{"".join(f" + {d}::g(1u8) + {d}::i(2)" for d in s.deps)} }}\n'
        t += f'#[macro_export] macro_rules! m_{s.n} {{ () => {{ {s.m}u32 }} }}\npub fn m() -> u32 {{ 0{"".join(f" + {d}::m_{d}!()" for d in s.deps)} }}\n'
        t += f'pub struct S {{ pub a: u32, {"pub b: u64," if s.f % 2 else ""} }}\nimpl Default for S {{ fn default() -> S {{ S {{ a: {s.f}, {"b: 1," if s.f % 2 else ""} }} }} }}\n'
        t += f'pub fn t() -> u32 {{ part::p() + S::default().a + std::mem::size_of::<S>() as u32{"".join(f" + {d}::S::default().a + std::mem::size_of::<{d}::S>() as u32" for d in s.deps)} }}\n'
        t += ''.join(f'pub fn s{i}(x: u32) -> String {{ let v: Vec<u32> = (0..x).map(|y| y * {i}).filter(|y| y % 3 == 0).collect(); format!("{{v:?}} {{x}}") }}\n' for i in range(s.body))
        t += f'pub trait T {{ const N: u32 = {s.trait}; fn n(&self) -> u32 {{ Self::N + self.o() }} fn o(&self) -> u32 {{ 1 }} }}\nimpl T for S {{ fn o(&self) -> u32 {{ self.a }} }}\nimpl<X> T for Vec<X> {{ const N: u32 = {s.g}; }}\n'
        t += f'#[derive(pm::Num)] pub struct Q; #[pm::add(3)] pub fn a() -> u32 {{ {s.k} }}\n'
        x = [f'{d}::T::n(&{d}::S::default()) + {d}::T::n(&vec![{d}::Q])' for d in s.deps] + [f'{d}::Q::NUM + {d}::a()' for d in s.deps]
        t += f'pub fn z() -> u32 {{ let mut r = Q::NUM; r += a(); {" ".join(f"r += {y};" for y in x)} {"r += extra::e();" if s.mod is not None else ""} {"r += include!(concat!(env!(" + chr(34) + "OUT_DIR" + chr(34) + "), " + chr(34) + "/n.rs" + chr(34) + ")); r += if cfg!(even) { 1000 } else { 0 };" if s.data is not None else ""} r }}\n'
        t += 'pub mod extra;\n' if s.mod is not None else ''
        t += f'#[cfg(test)] mod tests {{ #[test] fn right() {{ assert_eq!(super::z().to_string(), include_str!("../want").trim()) }} }}\n'
        if s.warns: t += f'pub fn w() {{ let unused_{s.n} = 1; }}\n'
        return t + (ERRORS[s.error] + '\n' if s.error else '')
bad = 0; seen = collections.Counter()
for seed in range(FIRST, FIRST + N):
    r = random.Random(seed); k = r.randint(2, 7); names = [f'k{i}' for i in range(k)]; cs = {}; r.shuffle(names)
    for i, n in enumerate(names): cs[n] = Crate(n, r.sample(names[:i], min(i, r.choice([1, 1, 2, 3]))), r)
    pm = [r.randint(0, 99), 0]; top = names[-1]; parts = {n: r.randint(0, 99) for n in names}; history = []
    def zs():
        z = {}
        for n in names:
            x = cs[n]; num = lambda y: pm[0] + len(y.n); a = lambda y: y.k + 3
            z[n] = num(x) + a(x) + sum(cs[d].trait + cs[d].f + cs[d].g + 1 + num(cs[d]) + a(cs[d]) for d in x.deps) + (x.mod or 0) + ((x.data + (1000 if x.data % 2 == 0 else 0)) if x.data is not None else 0)
        return z
    def expected():
        v, c, g, t = {}, {}, {}, {}
        for n in names:
            x = cs[n]; size = lambda y: 16 if y.f % 2 else 4
            v[n] = x.k + sum(v[d] for d in x.deps); c[n] = x.c + sum(c[d] for d in x.deps); g[n] = x.g + sum(g[d] + 1 + 2 + cs[d].g for d in x.deps)
            t[n] = parts[n] + x.f + size(x) + sum(cs[d].f + size(cs[d]) for d in x.deps)
        z = zs()
        return f'{z[top]} {v[top]} {c[top]} {g[top] + 7} {sum(cs[d].m for d in cs[top].deps)} {t[top]}\n'
    def needed(n):
        """what is compiled before n"""
        s = set(); todo = [n]
        while todo:
            for d in cs[todo.pop()].deps:
                if d not in s: s.add(d); todo.append(d)
        return s
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        d = pathlib.Path(d); written = {}
        def put(f, t):
            if written.get(f) != t: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t); written[f] = t
        def write():
            z = zs()
            put(d/'pm/Cargo.toml', '[package]\nname = "pm"\nversion = "0.1.0"\nedition = "2021"\n[lib]\nproc-macro = true\n')
            put(d/'pm/src/lib.rs', '\n' * pm[1] + '''use proc_macro::{TokenStream, TokenTree};
#[proc_macro_derive(Num)] pub fn num(i: TokenStream) -> TokenStream { let mut last = String::new(); for t in i { if let TokenTree::Ident(x) = t { last = x.to_string() } } let krate = std::env::var("CARGO_PKG_NAME").unwrap(); format!("impl {last} {{ pub const NUM: u32 = %d + {}; }}", krate.len()).parse().unwrap() }
#[proc_macro_attribute] pub fn add(a: TokenStream, i: TokenStream) -> TokenStream { let mut t: Vec<TokenTree> = i.into_iter().collect(); let body = t.pop().unwrap(); let mut o: TokenStream = t.into_iter().collect(); o.extend(format!("{{ let r = {body}; r + {a} }}").parse::<TokenStream>().unwrap()); o }
''' % pm[0])
            for n in names:
                x = cs[n]; put(d/n/'want', f'{z[n]}\n')
                for f, t in (('build.rs', x.data is not None and '''fn main() { println!("cargo::rerun-if-changed=data"); println!("cargo::rustc-check-cfg=cfg(even)"); let n: u32 = std::fs::read_to_string("data").unwrap().trim().parse().unwrap(); if n % 2 == 0 { println!("cargo::rustc-cfg=even") } std::fs::write(std::env::var("OUT_DIR").unwrap() + "/n.rs", format!("{n}u32")).unwrap() }\n'''), ('data', x.data is not None and f'{x.data}\n'), ('src/extra.rs', x.mod is not None and f'pub fn e() -> u32 {{ {x.mod} }}\n')):
                    if t: put(d/n/f, t)
                    elif written.pop(d/n/f, None) is not None: (d/n/f).unlink()
            for n in names: put(d/n/'src/lib.rs', cs[n].text()); put(d/n/'src/part.rs', f'pub fn p() -> u32 {{ {parts[n]} }}\n'); put(d/n/'Cargo.toml', f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\npm = {{ path = "../pm" }}\n'.replace('{{', '{').replace('}}', '}') + ''.join(f'{x} = {{ path = "../{x}" }}\n' for x in cs[n].deps))
            put(d/top/'src/main.rs', f'fn main() {{ println!("{{}} {{}} {{}} {{}} {{}} {{}}", {top}::z(), {top}::v(), {top}::C, {top}::g(7u8), {top}::m(), {top}::t()) }}\n')
        put(d/'Cargo.toml', '[workspace]\nresolver = "2"\nmembers = ' + json.dumps(names + ['pm']) + '\n')
        env = {**{k: v for k, v in os.environ.items() if not k.startswith(('CARGO_', 'RUST'))}, 'CARGO_NET_OFFLINE': 'true', 'CARGO_HOME': os.environ.get('CARGO_HOME', str(d/'home'))}
        def start(command): return subprocess.Popen([OUT + '/brr', *command], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        def wrong(what, *texts):
            global bad
            bad += 1; print(f'WRONG seed {seed}: {what}\n  history {history}\n  deps { {n: cs[n].deps for n in names} }, top {top}'); [print('  ' + str(t)[-1500:]) for t in texts]; sys.stdout.flush()
        def build(command=('build',)):
            write(); p = start(command)
            try: out, err = p.communicate(timeout=120)
            except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); out, err = p.communicate(); wrong('hangs', err); return False
            broken = [n for n in names if cs[n].error]; seen['fails' if broken else 'succeeds'] += 1
            if 'panicked' in err or p.returncode != (101 if broken else 0): wrong(f'{" ".join(command)}: exit {p.returncode}, broken {broken}', err); return False
            # every crate that warns says so, in each build, unless something it needs is broken or the build stops before that
            if not broken:
                got = re.findall(r'^warning: unused variable: `unused_(k\d)`', err, re.M); got = sorted(set(got)) if command[0] == 'test' else sorted(got); want = sorted(n for n in names if cs[n].warns)
                if got != want: wrong(f'{" ".join(command)}: warnings {got} instead of {want}', err); return False
                if command[0] == 'test' and out.count('test tests::right ... ok') != len(names): wrong('tests', out); return False
                if command[0] in ('build', 'run'):
                    o = subprocess.run([d/('target/release' if '--release' in command else 'target/debug')/top], capture_output=True, text=True); seen['programs'] += 1
                    if o.stdout != expected(): wrong(f'{" ".join(command)}: the program says {o.stdout!r}{o.stderr[-300:]!r} {o.returncode} instead of {expected()!r}'); return False
            else:
                for n in re.findall(r'^error.*\n +--> (k\d)/src', err, re.M):
                    if n not in broken: wrong(f'an error in {n}, broken {broken}', err); return False
                if not re.search(r'^error.*\n +--> (k\d)/src', err, re.M): wrong(f'no error, broken {broken}', err); return False
            return True
        past = []
        def edit():
            past.append((copy.deepcopy(cs), dict(parts), list(pm))); del past[:-4]
            n = r.choice(names); x = cs[n]; what = r.choice(['k', 'k', 'g', 'm', 'c', 'f', 'part', 'lines', 'lines', 'error', 'error', 'warns', 'data', 'data', 'mod', 'deps', 'trait', 'macro', 'macro lines', 'undo'])
            if what == 'part': parts[n] = r.randint(0, 99)
            elif what == 'lines': x.lines = r.randint(0, 5)
            elif what == 'error': x.error = r.choice(list(ERRORS))
            elif what == 'warns': x.warns = not x.warns
            elif what in ('data', 'mod'): setattr(x, what, r.choice([None, r.randint(0, 99), r.randint(0, 99)]))
            elif what == 'macro': pm[0] = r.randint(0, 99)
            elif what == 'macro lines': pm[1] = r.randint(0, 3)
            elif what == 'deps': i = names.index(n); x.deps = r.sample(names[:i], r.randint(min(i, 1), min(i, 3)))
            elif what == 'undo':
                if past: a, b, c = r.choice(past); cs.update(copy.deepcopy(a)); parts.update(b); pm[:] = c
            else: setattr(x, what, r.randint(0, 99))
            history.append(f'{n}.{what}')
        def interrupt():
            write(); p = start(r.choice([('build',), ('build',), ('check',)])); how = r.choice(['int', 'int', 'kill all', 'kill cargo']); t = r.choice([.02, .1, .2, .4, .7]) * r.random() * 2; time.sleep(t); history.append(f'{how} after {t:.2f}')
            try:
                if how == 'int': os.killpg(p.pid, signal.SIGINT)
                elif how == 'kill all': os.killpg(p.pid, signal.SIGKILL)
                else: os.kill(p.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            seen['interrupted'] += p.poll() is None
            if r.random() < .5:
                try: p.communicate(timeout=60)
                except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); wrong('hangs after an interruption')
        good = build()
        for _ in range(STEPS):
            if not good: break
            for _ in range(r.choice([1, 1, 2])): edit()
            if r.random() < .35:
                interrupt()
                if r.random() < .5: edit()
            if r.random() < .5:
                for x in cs.values(): x.error = None
                history.append('corrected')
            c = r.choice([('build',), ('build',), ('build',), ('check',), ('test', '--workspace', '--lib'), ('build', '--release')]); history.append(c[0]); good = build(c)
        if good:
            for x in cs.values(): x.error = None
            history.append('corrected, build'); build()
    if (seed - FIRST) % 10 == 9: print(f'... {seed - FIRST + 1}, {bad} wrong', flush=True)
print(f'{N} people, {dict(seen)}, {bad} wrong'); sys.exit(bad != 0)
