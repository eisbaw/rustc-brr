"""Stock rustc dev loop on a real workspace: clean builds, then body-only edits at three depths. Run in the Nix shell."""
import os, pathlib, re, shutil, statistics, subprocess, time
R = pathlib.Path.home()/'topics/tenfold/ripgrep'
SITES = {'top binary': 'crates/core/main.rs', 'middle crate': 'crates/searcher/src/lib.rs', 'leaf crate': 'crates/matcher/src/lib.rs'}
MARK = '\n/// Benchmark edit site.\n#[allow(dead_code)]\npub fn edited_by_benchmark(x: u32) -> u32 { x.wrapping_mul(%d) }\n'
clean = {p: re.split(r'\n(?:/// Benchmark edit site.\n)?#\[allow\(dead_code\)\]\npub fn edited_by_benchmark', (R/p).read_text())[0] for p in SITES.values()}
count = 3
def edit(p):
    global count; count += 2
    (R/p).write_text(clean[p] + MARK % count)
def run(cmd, target, **env):
    t = time.time()
    r = subprocess.run(cmd, cwd=R, env={**os.environ, 'CARGO_TARGET_DIR': target, **env}, capture_output=True, text=True)
    d = time.time() - t
    if r.returncode: raise SystemExit(r.stderr[-3000:])
    return d, r.stdout + r.stderr
for p in SITES.values(): edit(p)
print(os.getloadavg(), sum(1 for _ in R.rglob('*.rs')), 'files')
for name, cmd in {'check': ['cargo', 'check', '--offline'], 'build': ['cargo', 'build', '--offline']}.items():
    ts = []
    for i in range(3):
        shutil.rmtree(f'/tmp/rg-{name}', ignore_errors=True); ts.append(run(cmd, f'/tmp/rg-{name}')[0])
    print(f'clean {name}: {statistics.median(ts):.2f} s', flush=True)
    print(f'no change {name}: {statistics.median(run(cmd, f"/tmp/rg-{name}")[0] for _ in range(5))*1000:.0f} ms')
    for site, p in SITES.items():
        ts = []
        for i in range(8):
            edit(p); ts.append(run(cmd, f'/tmp/rg-{name}')[0])
        print(f'edit {site} then {name}: {statistics.median(ts[1:])*1000:.0f} ms (range {min(ts[1:])*1000:.0f}-{max(ts[1:])*1000:.0f})', flush=True)
# Where one incremental rebuild spends its time.
env = {'RUSTC_BOOTSTRAP': '1', 'RUSTFLAGS': '-Ztime-passes'}
run(['cargo', 'build', '--offline'], '/tmp/rg-prof', **env)
for site, p in SITES.items():
    edit(p); d, out = run(['cargo', 'build', '--offline', '-v'], '/tmp/rg-prof', **env)
    tot = {}
    for t, n in re.findall(r'time:\s+([\d.]+);.*?\t(\S+)$', out, re.M): tot[n] = tot.get(n, 0) + float(t)
    print(f'\n{site}: wall {d*1000:.0f} ms, rustc runs {out.count("Running `")}')
    print('  ' + ', '.join(f'{n} {t*1000:.0f}' for n, t in sorted(tot.items(), key=lambda x: -x[1])[:16]))
for p, s in clean.items(): (R/p).write_text(s)
