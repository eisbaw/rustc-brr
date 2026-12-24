#!/usr/bin/env python3
"""Does a flag of rustc change what comes out? same.py RUSTC CARGO PROJECT FLAG: builds the project twice in the same place, the second
time with the flag passed behind Cargo's back, and compares all metadata, libraries and the program."""
import hashlib, os, pathlib, shutil, subprocess, sys
sys.argv, (rustc, cargo, project, flag) = sys.argv[:1], sys.argv[1:]; import bench
t = bench.Tree(project, 'tuned'); d = bench.B/'targets/same'; s = bench.B/'tmp/same-rustc'; s.parent.mkdir(exist_ok=True); seen = []
for f in ('', '', flag):  # twice without, to see what differs anyway
    s.write_text(f'#!/bin/sh\nexec {rustc} "$@" {f}\n'); s.chmod(0o755); os.utime(s, (1, 1)); shutil.rmtree(d, ignore_errors=True)
    env = {**t.env, 'RUSTC': str(s), 'BENCH_CARGO': cargo, 'RUSTFLAGS': t.env['RUSTFLAGS'] + ' -Zinterface-hash -Zstable-impl-numbers', 'CARGO_INCREMENTAL': '0'}; t.env, old = env, t.env; w = t.cargo('build', d); t.env = old
    seen.append({p.relative_to(d): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob('*') if p.is_file() and (p.suffix in ('.rmeta', '.rlib', '.items', '.used', '.symbols') or p.name == t.program)}); print(f'{f or "no flag"}: {w:.1f} s, {len(seen[-1])} files', flush=True)
a, b, c = seen; noise = {p for p in a if a[p] != b.get(p)}; new = [p for p in a if a[p] != c.get(p) and p not in noise] + [p for p in c if p not in a]
print(f'differ anyway: {len(noise)}', *sorted(map(str, noise))[:5]); print(f'differ with {flag}: {len(new)}', *sorted(map(str, new))[:10]); shutil.rmtree(d); sys.exit(bool(new) or not a)
