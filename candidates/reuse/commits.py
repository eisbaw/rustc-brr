"""Clean dev builds of real commits, oldest first, each in a new worktree. The store only knows the commits before it.
Usage: commits.py REPO COUNT SKIP"""
import os, pathlib, shutil, statistics, subprocess, sys, tempfile, time
HERE = pathlib.Path(__file__).resolve().parent; P = pathlib.Path(sys.argv[1]).resolve(); N, SKIP = int(sys.argv[2]), int(sys.argv[3]); W = pathlib.Path(tempfile.mkdtemp(prefix='reuse-')); LOG = W/'log'
def git(*a, d=P): return subprocess.run(['git', *a], cwd=d, check=True, capture_output=True, text=True).stdout
def build(d, env):
    shutil.rmtree(d/'target', ignore_errors=True)
    while list((W/'store').glob('part-*')): time.sleep(0.01)
    LOG.write_text(''); t = time.time(); r = subprocess.run(['cargo', 'build', '--offline', '-q'], cwd=d, env={**os.environ, 'REUSE_LOG': str(LOG), **env}, capture_output=True, text=True); return time.time() - t, r.returncode, r.stderr
try:
    log = [l.split(' ', 1) for l in git('log', '--no-merges', f'--format=%h %s', '-n', str(N + SKIP), '--', 'crates/**/*.rs', 'crates/*.rs').splitlines()][SKIP:][::-1]
    git('clone', '-q', '--shared', str(P), str(W/'repo')); tool = {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold', 'RUSTC_WRAPPER': str(HERE/'bin/reuse'), 'REUSE_STORE': str(W/'store')}; rows = []
    for i, (h, title) in enumerate(log):
        d = W/f'tree-{i}'; git('worktree', 'add', '-q', '--detach', str(d), h, d=W/'repo'); a = build(d, {}); text = subprocess.run([d/'target/debug/rg', '--help'], capture_output=True).stdout if not a[1] else None
        if a[1]: print(f'{h} does not build here: {a[2][-200:]!r}'); continue
        b = build(d, tool); assert b[1] == 0, b[2]; assert subprocess.run([d/'target/debug/rg', '--help'], capture_output=True).stdout == text; m = [l.split()[1].rsplit('-', 1)[0].strip(',') + ('*' if 'cache with' in l else '') for l in LOG.read_text().splitlines() if l.startswith('miss')]
        if rows is not None and i: rows.append((a[0], b[0]))
        print(f'{h} stock {a[0]:.2f} s, store {b[0]:.2f} s, {a[0] / b[0]:5.1f}x, compiled: {" ".join(m) if len(m) < 12 else str(len(m)) + " crates"} | {title[:50]}', flush=True)
    r = sorted(a / b for a, b in rows); print(f'{len(r)} commits after the first: stock median {statistics.median(a for a, _ in rows):.2f} s, store median {statistics.median(b for _, b in rows):.2f} s; factor median {statistics.median(r):.1f}, from {r[0]:.1f} to {r[-1]:.1f}; {sum(x >= 10 for x in r)} of {len(r)} at least 10')
finally: shutil.rmtree(W, ignore_errors=True)
