"""Clean dev build of ripgrep: stock, stock with mold, and the edit-only wrapper, in rotating order on the same cores."""
import os, pathlib, shutil, statistics, subprocess, sys, time
H = pathlib.Path.home()/'topics/tenfold'; R = H/'ripgrep'; T = '/tmp/eo-clean'; N = int(sys.argv[1]); TOOL = H/'lib/edit-only/bin/edit-only'
KINDS = {'stock': {}, 'stock with mold': {'RUSTFLAGS': '-Clink-arg=-fuse-ld=mold'}, 'edit-only': {'RUSTC_WRAPPER': str(TOOL)}}
def go(kind):
    shutil.rmtree(T, ignore_errors=True); t = time.time(); r = subprocess.run(['cargo', 'build', '--offline', '-q'], cwd=R, env={**os.environ, 'CARGO_TARGET_DIR': T, **KINDS[kind]}, capture_output=True, text=True); w = time.time() - t
    assert r.returncode == 0, r.stderr[-800:]; assert subprocess.run([T + '/debug/rg', '--version'], capture_output=True).returncode == 0
    assert (kind == 'edit-only') == os.path.isdir(T + '/debug/edit-only'); return w
names = list(KINDS); times = {k: [] for k in names}; go('stock')
for i in range(N):
    for k in names[i % 3:] + names[:i % 3]: times[k].append(go(k))
s = statistics.median(times['stock'])
for k in names: print(f'{k:16} {statistics.median(times[k]):.2f} s ({min(times[k]):.2f}-{max(times[k]):.2f})  {s / statistics.median(times[k]):.2f}x')
shutil.rmtree(T, ignore_errors=True)
