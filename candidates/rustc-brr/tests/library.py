#!/usr/bin/env python3
"""The tests of core, alloc and std, some 6,000, compiled as a dev build: library.py CARGO SOURCE [LEVEL...]
CARGO is brr, or a Cargo with RUSTC set to another compiler for comparison. SOURCE is the source of rustc that the standard library was built from. LEVEL: opt-level, 0 1 2 3 if none is given.
Needs the crates rand 0.9 and rand_xorshift 0.4 in CARGO_HOME; nothing is downloaded. Lists the tests that failed; those in KNOWN are not counted.   (env: BRR_BACKEND, TESTDIR, LIMIT)"""
import os, pathlib, re, shutil, subprocess, sys, tempfile, time
CARGO, SOURCE = os.path.abspath(sys.argv[1]), pathlib.Path(sys.argv[2]).resolve()/'library'; bad = 0; LIMIT = int(os.environ.get('LIMIT', 1800))
# They compare the addresses of two constants with the same value. Rust does not say whether these are the same, and in several units they are not.
KNOWN = {'str::const_str_ptr', 'task::test_local_waker_will_wake_clone', 'task::test_waker_will_wake_clone',
    'num::floats::mul_add::test_f16'}  # this one with LLVM on aarch64, also with an unmodified rustc
RAND = '[dev-dependencies]\nrand = { version = "0.9.0", default-features = false, features = ["alloc"] }\nrand_xorshift = "0.4.0"\n'
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
    d = pathlib.Path(d)
    for n in ('core', 'coretests', 'alloc', 'alloctests', 'std/tests'): shutil.copytree(SOURCE/n, d/('stdtests/tests' if n == 'std/tests' else n))
    for n in ('core', 'alloc'): (d/n/'Cargo.toml').unlink()
    (d/'Cargo.toml').write_text('[workspace]\nmembers = ["coretests", "alloctests", "stdtests"]\nresolver = "2"\n'); (d/'stdtests/lib.rs').write_text('')
    own = re.findall(r'\[\[test\]\]\n(?:[a-z-]+ = .*\n?)+', (SOURCE/'std/Cargo.toml').read_text())
    (d/'stdtests/Cargo.toml').write_text('[package]\nname = "stdtests"\nversion = "0.0.0"\nedition = "2024"\n[lib]\npath = "lib.rs"\n' + RAND + '\n'.join(own))
    f = d/'stdtests/tests/sync/lib.rs'; f.write_text('#![feature(sync_poison_mod)]\n' + f.read_text())  # the build of std switches it on
    for level in sys.argv[3:] or '0123':
        t = time.time(); env = {**os.environ, 'RUSTC_BOOTSTRAP': '1', 'CARGO_PROFILE_DEV_OPT_LEVEL': level, 'CARGO_TARGET_DIR': str(d/'target')}
        p = subprocess.Popen([CARGO, 'test', '--offline', '--workspace', '--no-fail-fast', '--tests', '--', '--skip', 'max_range'], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', start_new_session=True)  # max_range: loops over usize::MAX elements without a size
        try: said = p.communicate(timeout=LIMIT)[0]
        except subprocess.TimeoutExpired: os.killpg(p.pid, 9); said = p.communicate()[0] + '\nerror: it hangs\n'
        passed = sum(map(int, re.findall(r'^test result: \w+\. (\d+) passed', said, re.M))); failed = {m for m in re.findall(r'^    (\S+)$', said, re.M) if '::' in m or re.search(rf'^test {re.escape(m)} \.\.\. FAILED', said, re.M)}
        other = [l for l in said.split('\n') if re.match(r'error(?!: (test failed|\d+ target))|.*internal compiler error|.*\(signal: ', l)]; wrong = bool(failed - KNOWN or other or passed < 6000); bad += wrong
        print(f'{"WRONG" if wrong else "ok   "} opt-level {level}: {passed} passed, {len(failed)} failed: {" ".join(sorted(failed))} {" | ".join(other[:3])} ({time.time() - t:.0f} s)', flush=True)
print(f'{bad} levels wrong'); sys.exit(bad > 0)
