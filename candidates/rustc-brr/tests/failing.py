#!/usr/bin/env python3
"""Does a build with errors end as it should? failing.py CARGO RUSTC, or failing.py BRR for all that brr switches on
With -Zheadstart, a crate starts before its dependencies are known to be correct, so Cargo holds back what it says until they are. Here crates fail while a dependency
is still compiled, and others need both. Cargo has to say each error once, nothing about crates that only follow from it, and end with 101. After the error is
corrected, the build has to succeed. Cargo visits crates in an order that depends on their numbers, so there are several that need both."""
import collections, os, pathlib, re, subprocess, sys, tempfile
CARGO, *RUSTC = map(os.path.abspath, sys.argv[1:3])
HOW = ['-Zheadstart', '-Zcritical-path', *os.environ.get('CARGO_ARGS', '').split()] if RUSTC else []
ENV = {**os.environ, **({'RUSTC': RUSTC[0], 'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': os.environ.get('FLAGS', '')} if RUSTC else {}), 'CARGO_NET_OFFLINE': 'true'}
MANY = 8
SLOW = ''.join(f'pub fn f{i}(x: u32) -> String {{ let v: Vec<u32> = (0..x).map(|y| y * {i}).filter(|y| y % 3 == 0).collect(); format!("{{v:?}} {{x}}") }}\n' for i in range(3000))
GOOD = 'pub fn {n}() -> u32 {{ a::first() }}\n'
BAD = 'pub fn {n}() -> u32 {{ let wrong_{n}: u32 = "no"; a::first() + wrong_{n} }}\n'
WARNS = '#![deny(unused_variables)]\npub fn {n}() -> u32 {{ let wrong_{n} = 1; a::first() }}\n'
# name: the crates b0 and b1, which need a; a itself; options; which crates have an error
CASES = {'a type': (BAD, GOOD, '', (), {'b0'}), 'a lint': (WARNS, GOOD, '', (), {'b0'}), 'two crates, going on': (BAD, WARNS, '', ('--keep-going',), {'b0', 'b1'}),
         'the first crate': (GOOD, GOOD, 'pub fn last() -> u32 { let wrong_a: u32 = "no"; wrong_a }\n', (), {'a'}), 'the first crate and one more': (BAD, GOOD, 'pub fn last() -> u32 { let wrong_a: u32 = "no"; wrong_a }\n', (), {'a'})}
bad = checks = 0
def expect(what, got, want, text):
    global bad, checks
    checks += 1
    if got != want: bad += 1; print(f'WRONG {what}: {got!r} instead of {want!r}\n{text[-1500:]}')
for case, (b0, b1, a, options, fail) in CASES.items():
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        d = pathlib.Path(d); names = ['a', 'b0', 'b1', *(f'c{i}' for i in range(MANY))]
        def put(n, text, deps): (d/n/'src').mkdir(parents=True, exist_ok=True); (d/n/'src/lib.rs').write_text(text); (d/n/'Cargo.toml').write_text(f'[package]\nname = "{n}"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\n' + ''.join(f'{x} = {{ path = "../{x}" }}\n' for x in deps))
        (d/'Cargo.toml').write_text(f'[workspace]\nmembers = {names}\nresolver = "2"\n'.replace("'", '"'))
        put('a', 'pub fn first() -> u32 { 1 }\n' + SLOW + a, []); put('b0', b0.format(n='b0'), ['a']); put('b1', b1.format(n='b1'), ['a'])
        for i in range(MANY): put(f'c{i}', f'pub fn third() -> u32 {{ let unused_{i} = 1; a::first() + b0::b0() + b1::b1() }}\n', ['a', 'b0', 'b1'])
        def build():
            p = subprocess.run([CARGO, *HOW, 'build', *options], cwd=d, text=True, capture_output=True, timeout=120,
                env={**ENV, 'CARGO_TARGET_DIR': str(d/'target')})
            return p.returncode, p.stderr
        code, text = build(); expect(f'{case}: exit code', code, 101, text); expect(f'{case}: panics', text.count('panicked'), 0, text)
        expect(f'{case}: crates with errors', dict(collections.Counter(re.findall(r'^error.*\n +--> (\w+)/src/lib.rs', text, re.M))), {n: 1 for n in fail}, text)
        expect(f'{case}: crates that could not be compiled', {n for n in names if f'could not compile `{n}`' in text}, fail, text)
        expect(f'{case}: warnings of crates that only follow', sum(f'unused_{i}`' in text for i in range(MANY)), 0, text)
        put('a', 'pub fn first() -> u32 { 1 }\n' + SLOW, []); put('b0', GOOD.format(n='b0'), ['a']); put('b1', GOOD.format(n='b1'), ['a'])
        code, text = build(); expect(f'{case}, corrected: exit code', code, 0, text); expect(f'{case}, corrected: warnings of the last crates', sum(f'unused_{i}`' in text for i in range(MANY)), MANY, text)
print(f'{len(CASES)} cases, {checks} checks, {bad} wrong'); sys.exit(bad != 0)
