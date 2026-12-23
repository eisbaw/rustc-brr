"""Clean dev builds with Headstart off and on, same rustc and Cargo, interleaved. Usage: headstart.py PROJECT ROUNDS RUSTC [check]
Every clean build must give a program that counts the same matches. Needs mold, so run it in nix-shell -p cargo rustc mold."""
import os, pathlib, shutil, statistics, subprocess, sys, tempfile, time
P, N, RUSTC = pathlib.Path(sys.argv[1]).resolve(), int(sys.argv[2]), str(pathlib.Path(sys.argv[3]).resolve()); H = pathlib.Path.home()/'topics/headstart/repo'; CARGO = str(H/'cargo/target/release/cargo')
O = pathlib.Path.home()/'topics/tenfold/official/root/bin/rustc'; T = tempfile.mkdtemp(prefix='eo-headstart-'); M = '-Clink-arg=-fuse-ld=mold'; J = ' -Zunstable-options --jobs-frontend=8'; WHAT = 'check' if 'check' in sys.argv else 'build'
E = {**os.environ, 'RUSTC_BOOTSTRAP': '1', 'CARGO_INCREMENTAL': '0', 'CARGO_PROFILE_DEV_DEBUG': 'line-tables-only', 'MALLOC_CONF': 'thp:always,metadata_thp:always'}
if subprocess.run([RUSTC, *J.split(), '--crate-type=lib', '--emit=metadata', '-o', T + '/x.rmeta', '-'], input='', text=True, capture_output=True, env=E).returncode: J = ' -Zthreads=8'
C = {'official rustc': (str(O), ' -Zunstable-options --jobs-frontend=8', []), 'off': (RUSTC, '', []), 'headstart': (RUSTC, '', ['-Zheadstart']), 'off, 8 threads': (RUSTC, J, []), 'headstart, 8 threads': (RUSTC, J, ['-Zheadstart'])}
t = {k: [] for k in C}; names = list(C); want = None
def go(k):
    global want
    r, f, z = C[k]; shutil.rmtree(T + '/t', ignore_errors=True); s = time.time(); p = subprocess.run([CARGO, WHAT, '--offline', '-q', *z], cwd=P, env={**E, 'RUSTC': r, 'CARGO_TARGET_DIR': T + '/t', 'RUSTFLAGS': M + f}, capture_output=True, text=True); w = time.time() - s
    assert p.returncode == 0, (k, p.stderr[-1500:])
    if WHAT == 'build': o = subprocess.run([T + '/t/debug/rg', '-c', 'fn ', 'crates/core/main.rs'], cwd=P, capture_output=True, text=True); want = want or o.stdout; assert o.returncode == 0 and o.stdout and o.stdout == want, (k, o)
    return w
try:
    go(names[0]); go('headstart')
    for i in range(N):
        for k in names[i * 2 % len(names):] + names[:i * 2 % len(names)]: t[k].append(go(k))
    m = {k: statistics.median(x) for k, x in t.items()}; print(WHAT, RUSTC)
    for k, x in t.items(): print(f'{k:22} {m[k]:.2f} s ({min(x):.2f}-{max(x):.2f})' + (f'  {100 * (1 - m[k] / m[k.replace("headstart", "off")]):.0f}% less than off' if 'headstart' in k else ''), flush=True)
finally: shutil.rmtree(T, ignore_errors=True)
