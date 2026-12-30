#!/usr/bin/env python3
"""random_errors.py CARGO RUSTC SEEDS [FIRST]: random workspaces with errors and warnings, built with and without -Zheadstart (env: FLAGS, TESTDIR).
Both have to say the same and to build the same crates, also after some errors are corrected. Without errors, everything has to build."""
import collections, json, os, pathlib, random, re, subprocess, sys, tempfile
CARGO, RUSTC = map(os.path.abspath, sys.argv[1:3]); N = int(sys.argv[3]); FIRST = int(sys.argv[4]) if len(sys.argv) > 4 else 0
SLOW = lambda n: ''.join(f'pub fn s{i}(x: u32) -> String {{ let v: Vec<u32> = (0..x).map(|y| y * {i}).filter(|y| y % 3 == 0).collect(); format!("{{v:?}} {{x}}") }}\n' for i in range(n))
# kind: text of a crate N that uses the crates D; {uses} is a sum over what they give
KINDS = {
 'good': 'pub fn v() -> u32 {{ 1 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() {gen} }}\n',
 'warns': 'pub fn v() -> u32 {{ let unused_{n} = 1; 1 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() {gen} }}\n',
 'type': 'pub fn v() -> u32 {{ let x: u32 = "no"; x {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'borrow': 'pub fn v() -> u32 {{ let s = String::new(); drop(s); s.len() as u32 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'lint': '#![deny(unused_variables)]\npub fn v() -> u32 {{ let unused_{n} = 1; 1 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'syntax': 'pub fn v() -> u32 {{ 1 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into( }}\n',
 'name': 'use nothing::here;\npub fn v() -> u32 {{ 1 {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'const': 'pub const C: u32 = [1u32, 2][5];\npub fn v() -> u32 {{ C {uses} }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'signature': 'pub fn v() -> u32 {{ 1 {uses} }}\npub fn w(x: Missing) {{}}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\n',
 'late': 'pub fn v() -> u32 {{ 1 {uses} }}\nstruct S<T>(T);\nimpl<T> S<T> {{ const A: () = assert!(std::mem::size_of::<T>() == 1); }}\npub fn g<T: Into<u32>>(t: T) -> u32 {{ t.into() }}\npub fn late() {{ S::<u64>::A }}\n'}
def said(p, d):
    """by crate: what the compiler said, and the end of each"""
    out = collections.defaultdict(collections.Counter)
    for line in p.stdout.splitlines():
        try: m = json.loads(line)
        except ValueError: out['?'][line] += 1; continue
        if m['reason'] == 'compiler-message':
            t = m['message']; places = tuple((s['file_name'], s['line_start'], s['column_start']) for s in t['spans'] if s['is_primary'])
            out[m['target']['name']][(t['level'], t['message'], places)] += 1
        elif m['reason'] == 'compiler-artifact': out[m['target']['name']]['built'] += 1
        elif m['reason'] == 'build-finished': out['end'][m['success']] += 1
    for line in p.stderr.splitlines():
        if re.match(r'error: could not compile|warning: `', line): out['cargo'][re.sub(r'\(.*?\) ', '', line)] += 1
    return out
bad = 0; seen = collections.Counter()
for seed in range(FIRST, FIRST + N):
    r = random.Random(seed); k = r.randint(3, 9); names = [f'k{i}' for i in range(k)]; r.shuffle(names)
    deps = {n: r.sample(names[:i], min(i, r.choice([0, 1, 1, 2, 2, 3]))) for i, n in enumerate(names)}
    kinds = {n: r.choice(['good'] * 4 + ['warns'] * 2 + [x for x in KINDS if x not in ('good', 'warns')]) if r.random() < .75 else 'good' for n in names}
    slow = {n: r.choice([0, 0, 150, 700]) for n in names}; app = r.random() < .6; command = r.choice(['build', 'build', 'check'])
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        d = pathlib.Path(d)
        def write(kinds):
            for n in names:
                (d/n/'src').mkdir(parents=True, exist_ok=True)
                uses = ''.join(f'+ {x}::v()' for x in deps[n]); gen = ''.join(f'+ {x}::g(1u8)' for x in deps[n])
                (d/n/'src/lib.rs').write_text(KINDS[kinds[n]].format(n=n, uses=uses, gen=gen) + SLOW(slow[n]))
                (d/n/'Cargo.toml').write_text(f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\n' + ''.join(f'{x} = {{ path = "../{x}" }}\n' for x in deps[n]))
                if app and n == names[-1]: (d/n/'src/main.rs').write_text(f'fn main() {{ println!("{{}} {{}}", {n}::v(), {n}::g(2u8)) }}\n')
        (d/'Cargo.toml').write_text('[workspace]\nresolver = "2"\nmembers = ' + json.dumps(names) + '\n'); write(kinds)
        def run(way, *more):
            opts = [] if way == 'plain' else ['-Zheadstart', '-Zcritical-path']
            return subprocess.run([CARGO, *opts, command, '--message-format=json', *more], cwd=d, text=True, capture_output=True, timeout=180,
                env={**os.environ, 'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': os.environ.get('FLAGS', ''), 'CARGO_NET_OFFLINE': 'true', 'CARGO_TARGET_DIR': str(d/way)})
        def wrong(what, *texts):
            global bad
            bad += 1; print(f'WRONG seed {seed} ({command}): {what}\n  kinds {kinds}\n  deps {deps}\n  slow {slow}'); [print('  ' + str(t)[-1200:]) for t in texts]
        try:
            for step in ('errors', 'again', 'one corrected', 'corrected'):
                now = dict(kinds)
                if step == 'one corrected':
                    broken = [n for n in names if kinds[n] not in ('good', 'warns')]
                    if len(broken) < 2: continue
                    now[r.choice(broken)] = 'good'
                if step == 'corrected': now = {n: x if x == 'warns' else 'good' for n, x in kinds.items()}
                if step != 'again': write(now)
                p, q = run('plain', '--keep-going'), run('early', '--keep-going'); a, b = said(p, d), said(q, d); seen[p.returncode] += 1
                if 'panicked' in q.stderr or q.returncode != p.returncode: wrong(f'{step}: exit {q.returncode} instead of {p.returncode}', q.stderr)
                elif a != b: wrong(f'{step}: other messages', *(f'{n}: only plain {dict(a[n] - b[n])}\n     only early {dict(b[n] - a[n])}' for n in sorted({*a, *b}) if a[n] != b[n]))
                if step == 'corrected' and p.returncode != 0: wrong('cannot be built at all', p.stderr); break
                if step == 'corrected' and command == 'build' and app and p.returncode == 0:
                    x, y = (subprocess.run([d/w/'debug'/names[-1]], capture_output=True, text=True).stdout for w in ('plain', 'early'))
                    if x != y or not x: wrong('the program', x, y)
            write(kinds); subprocess.run(['rm', '-rf', d/'early']); q = run('early'); b2 = said(q, d)
            if 'panicked' in q.stderr or q.returncode != (101 if any(x not in ('good', 'warns') for x in kinds.values()) else 0): wrong(f'not going on: exit {q.returncode}', q.stderr)
        except subprocess.TimeoutExpired as e: wrong('hangs', (e.stderr or b'')[-800:])
    if (seed - FIRST) % 20 == 19: print(f'... {seed - FIRST + 1}, {bad} wrong', flush=True)
print(f'{N} workspaces, builds by exit code {dict(seen)}, {bad} wrong'); sys.exit(bad != 0)
