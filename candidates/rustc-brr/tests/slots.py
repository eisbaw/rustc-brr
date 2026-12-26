#!/usr/bin/env python3
"""slots.py RUSTC [RUNS]: does the compiler return every job slot that it got from Cargo, and does it end when there are only a few? With FLAGS from the environment.
rustc with several threads sometimes ends with a slot that it has just received. That is rare, so this takes many runs: without the fix, 1 in 20 to 1 in 200 loses one."""
import collections, concurrent.futures, os, pathlib, subprocess, sys, tempfile
RUSTC = os.path.abspath(sys.argv[1]); RUNS = int((sys.argv[2:] or ['100'])[0]); FLAGS = [f for f in os.environ.get('FLAGS', '').split() if not f.startswith('--jobs-frontend')]
GOOD = ''.join(f'pub fn f{i}(x: &[u32]) -> u32 {{ x.iter().map(|v| v + {i}).sum() }}\n' for i in range(60)); BAD = ''.join(f'pub fn e{i}() -> u32 {{ let x: impl Clone = {i}; 0 }}\n' for i in range(40))
def one(job):
    fails, slots = job
    with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as d:
        (pathlib.Path(d)/'m.rs').write_text(GOOD + BAD * fails); r, w = os.pipe(); os.write(w, b'+' * slots); [os.set_inheritable(x, True) for x in (r, w)]
        try: p = subprocess.run([RUSTC, 'm.rs', '--crate-type=lib', '--edition=2024', '-Zthreads=8', '--emit=metadata,link', '-Cincremental=inc', *FLAGS], cwd=d, env={**os.environ, 'RUSTC_BOOTSTRAP': '1', 'CARGO_MAKEFLAGS': f'-j --jobserver-fds={r},{w} --jobserver-auth={r},{w}'}, pass_fds=(r, w), capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired: return 'no end after 60 s'
        finally: os.write(w, b'.'); left = len(os.read(r, 99)) - 1; os.close(r); os.close(w)
        return f'exit code {p.returncode}: {p.stderr[-300:]}' if p.returncode != fails else f'{slots - left} of {slots} slots are gone' if left != slots else ''
jobs = [(fails, slots) for _ in range(RUNS) for fails in (False, True) for slots in (0, 1, 3)]
with concurrent.futures.ThreadPoolExecutor(max(2, (os.cpu_count() or 8) // 4)) as pool: bad = collections.Counter(x for x in pool.map(one, jobs) if x)
for what, n in bad.items(): print(f'WRONG {n} times: {what}')
print(f'{len(jobs)} compilations with 0 to 3 job slots from Cargo, {bad.total()} wrong'); sys.exit(bool(bad))
